"""Experienced FSBL extension and per-epoch binary VBM conversion.

Coordinates inside this photometric model are native event-plane axes and
Einstein radii. Its observer and orbit are explicit inputs, not Earth defaults.
"""

import numpy as np
from bagle import model_jax as model
from bagle.gulls_model import GullsFSBL_Phot
from bagle.gulls_orbit import roman_orbit5
from experienced import ZERO_MJD, reference_snapshot


class ExperiencedFSBL(model.FSBL_Phot_noPar_Param1):
    """BAGLE FSBL with a reference-subtracted observer and moving lenses.

    ``observer_ne`` returns the observer's reference-subtracted north/east
    displacement in AU. ``axis`` returns lens 2 minus lens 1 in Einstein
    radii. The latter must describe the intended orbit, including its frame.
    """

    parallax_convention = "gulls_experienced"

    def configure(self, reference_mjd, pi_ne, observer_ne, axis, centering="physical"):
        if centering not in ("physical", "archived"):
            raise ValueError("centering must be physical or archived")
        self.centering = centering
        self.reference_mjd = float(reference_mjd)
        self.pi_ne = np.asarray(pi_ne, dtype=float)
        self.observer_ne = observer_ne
        self.axis = axis
        self.orbitFlag = True
        return self

    def get_u(self, t, filt_idx=0):
        t = np.asarray(t, dtype=float)
        ne = np.asarray(self.observer_ne(t), dtype=float)
        if ne.shape != (len(t), 2) or not np.all(np.isfinite(ne)):
            raise ValueError("observer must return finite N/E displacement for each epoch")
        pn, pe = self.pi_ne
        dtau = -(pn * ne[:, 0] + pe * ne[:, 1])
        du = -pe * ne[:, 0] + pn * ne[:, 1]
        motion = np.asarray(self.muRel_hat)
        right = np.array([motion[1], -motion[0]])
        offset = np.zeros(2)
        if self.centering == "archived":
            q = self.m2 / self.m1
            offset = -q / (1 + q) * np.asarray(self.axis(np.array([self.reference_mjd]))[0])
        return self.u0 + offset + ((t - self.t0) / self.tE + dtau)[:, None] * motion + du[:, None] * right

    def get_resolved_lens_astrometry(self, t, filt_idx=0):
        t = np.asarray(t, dtype=float)
        axis = np.asarray(self.axis(t), dtype=float)
        if axis.shape != (len(t), 2) or not np.all(np.isfinite(axis)):
            raise ValueError("orbit must return finite primary-to-secondary axes")
        # The source's BAGLE origin is the reference geometric midpoint;
        # the native source origin follows the fixed reference primary.
        q = self.m2 / self.m1
        initial = np.asarray(self.xL2_over_theta) - np.asarray(self.xL1_over_theta)
        midpoint = (axis - initial) / 2 + q / (1 + q) * (initial - axis)
        return np.stack((midpoint - axis / 2, midpoint + axis / 2), axis=1)

    get_complex_pos = GullsFSBL_Phot.get_complex_pos

    def _contour_frame(self, t, filt_idx=0):
        # BAGLE's photometry-only contour path assumes a stationary midpoint.
        # Our source uses the reference midpoint, so translate it to the
        # instantaneous midpoint and translate the returned centroid back.
        zeta, z1, z2, m1, m2, rho, _ = super()._contour_frame(t, filt_idx)
        lenses = self.get_resolved_lens_astrometry(np.atleast_1d(t), filt_idx)
        midpoint = (lenses[:, 0, :] + lenses[:, 1, :]) / 2
        shift = midpoint[:, 0] + 1j * midpoint[:, 1]
        return zeta - shift, z1, z2, m1, m2, rho, shift


def make_model(row, source_magnitude, observer_ne, axis, *, centering="physical"):
    """Translate one supported truth row into an Experienced BAGLE model."""
    base = reference_snapshot(row, source_magnitude)
    pi_ne = np.array([row["piEN"], row["piEE"]], dtype=float)
    pi_amplitude = np.linalg.norm(pi_ne)
    if not np.isfinite(pi_amplitude) or pi_amplitude <= 0:
        raise ValueError("a finite nonzero parallax vector is required")
    m = ExperiencedFSBL(
        base.t0,
        base.u0_amp,
        base.tE,
        *(pi_amplitude * base.muRel_hat),
        base.m2 / base.m1,
        base.sep,
        base.phi,
        base.radiusS,
        base.b_sff,
        base.mag_src,
    )
    return m.configure(ZERO_MJD + float(row["tref"]), pi_ne, observer_ne, axis, centering)


def roman_observer(reference_mjd, longitude_deg, latitude_deg):
    """ORBIT5 displacement projected on ecliptic north/east, in AU."""
    lon, lat = np.deg2rad([longitude_deg, latitude_deg])
    north = np.array([-np.sin(lat) * np.cos(lon), -np.sin(lat) * np.sin(lon), np.cos(lat)])
    east = np.array([-np.sin(lon), np.cos(lon), 0.0])
    ref = reference_mjd + 2400000.5
    _, origin, velocity = roman_orbit5(np.array([ref]), ref)

    def displacement(t):
        jd = np.asarray(t) + 2400000.5
        xyz, _, _ = roman_orbit5(jd, ref)
        d = xyz - origin - (jd - ref)[:, None] * velocity
        return np.column_stack((d @ north, d @ east))

    return displacement


def linear_axis(row):
    """Return an explicitly local first-order orbit approximation, not Kepler motion."""
    ref = ZERO_MJD + float(row["tref"])
    initial = np.array([row["Planet_0_x0"], row["Planet_0_y0"]], float)
    velocity = np.array([row["Planet_0_dxdt"], row["Planet_0_dydt"]], float)
    return lambda t: initial + (np.asarray(t) - ref)[:, None] * velocity


def to_vbm_epochs(m, times_mjd, *, tolerance=1e-4, relative_tolerance=1e-6):
    """Convert BAGLE geometry at each epoch into stock VBM BinaryMag2 inputs.

    This explicit extension handles arbitrary lens motion and observer paths;
    it returns (VBM engine, array of [s, q, y1, y2, rho]). VBM uses the
    binary barycenter as origin, with lens 2 on the positive x axis.
    """
    import VBMicrolensing

    t = np.asarray(times_mjd, dtype=float)
    if t.ndim != 1 or not np.all(np.isfinite(t)):
        raise ValueError("times must be finite one-dimensional MJD")
    source, lens1, lens2 = m.get_complex_pos(t)
    axis = lens2 - lens1
    separation = np.abs(axis)
    if np.any(separation <= 0):
        raise ValueError("coincident lenses have no binary axis")
    q = float(m.m2 / m.m1)
    center = (lens1 + q * lens2) / (1 + q)
    rotated = (source - center) * np.conj(axis) / separation
    params = np.column_stack((separation, np.full(len(t), q), rotated.real, rotated.imag, np.full(len(t), m.radiusS)))
    engine = VBMicrolensing.VBMicrolensing()
    engine.Tol, engine.RelTol, engine.minannuli, engine.a1 = tolerance, relative_tolerance, 1, 0.0
    return engine, params


def magnification(m, times_mjd, **kwargs):
    engine, params = to_vbm_epochs(m, times_mjd, **kwargs)
    return np.array([engine.BinaryMag2(*p) for p in params])


def ecliptic_position(ra_deg, dec_deg):
    """Convert the saved event equatorial direction to ecliptic longitude/latitude."""
    from bagle.gulls import NATIVE_ECLIPTIC_OBLIQUITY_DEG

    ra, dec, eps = np.deg2rad([ra_deg, dec_deg, NATIVE_ECLIPTIC_OBLIQUITY_DEG])
    xyz = np.array(
        [
            np.cos(dec) * np.cos(ra),
            np.cos(dec) * np.sin(ra) * np.cos(eps) + np.sin(dec) * np.sin(eps),
            -np.cos(dec) * np.sin(ra) * np.sin(eps) + np.sin(dec) * np.cos(eps),
        ]
    )
    return np.rad2deg([np.arctan2(xyz[1], xyz[0]), np.arcsin(xyz[2])])


def kepler_axis(row):
    """Project the saved single-planet Kepler orbit into native event axes.

    The source evaluates the orbit from J2000 and views it from the antipode.
    The result is secondary minus primary in total-Einstein-radius units. The
    caller must establish that lens orbital motion was enabled in the run.
    """
    a, e, inc, longitude, peri, node, rate = [
        float(row["Planet_0_" + k]) for k in ("a", "e", "I", "L0", "w", "O", "dL")
    ]
    re = float(row["rE"])
    if not np.all(np.isfinite([a, e, inc, longitude, peri, node, rate, re])) or a <= 0 or re <= 0 or not 0 <= e < 1:
        raise ValueError("invalid elliptic orbit elements")
    lon, lat = np.deg2rad(ecliptic_position(row["ra_deg"], row["dec_deg"]))
    # At the antipode, the north basis is unchanged and east changes sign.
    north = np.array([-np.sin(lat) * np.cos(lon), -np.sin(lat) * np.sin(lon), np.cos(lat)])
    east = np.array([-np.sin(lon), np.cos(lon), 0.0])
    inc, node, w = np.deg2rad([inc, node, peri - node])
    cw, sw, cn, sn, ci, si = np.cos(w), np.sin(w), np.cos(node), np.sin(node), np.cos(inc), np.sin(inc)
    p = np.array([cw * cn - sw * sn * ci, cw * sn + sw * cn * ci, sw * si])
    v = np.array([-sw * cn - cw * sn * ci, -sw * sn + cw * cn * ci, cw * si])
    line = np.cross(north, -east)

    class Orbit:
        def state(self, t):
            jd = np.atleast_1d(np.asarray(t, float)) + 2400000.5
            mean = np.deg2rad(longitude + (jd - 2451545.0) / 365.25 * rate - peri)
            mean = (mean + np.pi) % (2 * np.pi) - np.pi
            ecc = mean.copy()
            for _ in range(40):
                step = (ecc - e * np.sin(ecc) - mean) / (1 - e * np.cos(ecc))
                ecc -= step
                if np.max(np.abs(step), initial=0.0) < 1e-13:
                    break
            else:
                raise ValueError("Kepler equation did not converge")
            xyz = (a / re) * ((np.cos(ecc) - e)[:, None] * p + (np.sqrt(1 - e * e) * np.sin(ecc))[:, None] * v)
            velocity = (a / re) * (np.deg2rad(rate) / 365.25) / (1 - e * np.cos(ecc))
            vel = velocity[:, None] * (-np.sin(ecc)[:, None] * p + (np.sqrt(1 - e * e) * np.cos(ecc))[:, None] * v)
            return (
                np.column_stack((xyz @ north, -xyz @ east, xyz @ line)),
                np.column_stack((vel @ north, -vel @ east, vel @ line)),
            )

        def __call__(self, t):
            return self.state(t)[0][:, :2]

    orbit = Orbit()
    orbit.semimajor = a / re
    orbit.eccentricity = e
    return orbit


def source_centroid_relative_primary(m, times_mjd, theta_e_mas, **kwargs):
    """VBM source-only image centroid relative to lens 1 in native axes, mas.

    This excludes lens light and is not an absolute sky position. VBM computes
    the centroid in its binary-axis barycentric frame; the conversion rotates
    and translates it using BAGLE's time-dependent lens positions.
    """
    t = np.asarray(times_mjd, float)
    engine, params = to_vbm_epochs(m, t, **kwargs)
    engine.astrometry = True
    _, l1, l2 = m.get_complex_pos(t)
    q = float(m.m2 / m.m1)
    center = (l1 + q * l2) / (1 + q)
    direction = (l2 - l1) / np.abs(l2 - l1)
    result = []
    for p, c, primary, angle in zip(params, center, l1, direction):
        engine.BinaryMag2(*p)
        value = c + angle * complex(engine.astrox1, engine.astrox2) - primary
        result.append([value.real * theta_e_mas, value.imag * theta_e_mas])
    return np.asarray(result)


def parallax_ecliptic_position(galactic_l, galactic_b):
    """Native parallax projection direction from Galactic longitude/latitude.

    Gulls parallax::set_lb uses coords::lb2ad, whose matrix differs from the
    eq2gal path that wrote event RA/Dec. Lens and source orbit projections
    still use the saved event RA/Dec and must not use this direction.
    """
    l, b = np.deg2rad([galactic_l, galactic_b])
    if not np.isfinite([l, b]).all():
        raise ValueError("Galactic coordinates must be finite")
    gal = np.array([np.cos(b) * np.cos(l), np.cos(b) * np.sin(l), np.sin(b)])
    matrix = np.array(
        [
            [-0.0548765273295172, -0.873436658110768, -0.483835685968435],
            [0.49411066572488, -0.444830355306367, 0.746980993744103],
            [-0.867665382947348, -0.198076649977489, 0.455985113757595],
        ]
    )
    eq = matrix.T @ gal
    ra = np.rad2deg(np.arctan2(eq[1], eq[0]))
    dec = np.rad2deg(np.arcsin(eq[2]))
    return ecliptic_position(ra, dec)
