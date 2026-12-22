"""Experienced BAGLE to stock VBMicrolensing Kepler conversion.

The virtual satellite encodes only the model's observer displacement. Its
coordinates are a rotated/reflected tangent-plane basis in AU, not a sky orbit.
"""

import tempfile
from pathlib import Path

import numpy as np


def to_vbm(model, times_mjd):
    """Return (VBM engine, 14 parameters) for BinaryLightCurveKepler.

    Times are MJD. VBM query times are MJD - 49999.5. The observer table
    includes the query times; make a new export for a different grid.
    """
    import VBMicrolensing

    t = np.asarray(times_mjd, float)
    if t.ndim != 1 or not len(t) or not np.isfinite(t).all():
        raise ValueError("times_mjd must be a nonempty finite vector")
    if not hasattr(model.axis, "state") or not hasattr(model.axis, "semimajor"):
        raise ValueError("the model must represent a 3D Kepler orbit")
    q = float(model.m2 / model.m1)
    motion = np.asarray(model.muRel_hat)
    left = np.array([-motion[1], motion[0]])
    initial = np.asarray(model.xL2_over_theta) - np.asarray(model.xL1_over_theta)
    center = (np.asarray(model.xL1_over_theta) + q * np.asarray(model.xL2_over_theta)) / (1 + q)
    offset = (
        -q / (1 + q) * np.asarray(model.axis(np.array([model.reference_mjd]))[0])
        if model.centering == "archived"
        else 0.0
    )
    base = np.asarray(model.u0) + offset - center
    t0 = model.t0 - model.tE * (base @ motion)
    u0 = base @ left
    if getattr(model.axis, "eccentricity", 0.0) <= 1e-12:
        raise ValueError("stock VBM Kepler code is singular for a circular orbit")
    pos, vel = model.axis.state(np.array([t0]))
    pos, vel = pos[0], vel[0]
    s = np.linalg.norm(pos[:2])
    if not np.isfinite(s) or s <= 1e-12:
        raise ValueError("VBM requires nonzero projected separation at its orbit anchor")
    unit = pos[:2] / s
    perp = np.array([-unit[1], unit[0]])
    alpha = np.arctan2(motion @ perp, motion @ unit) + np.pi
    # VBM applies alpha + psi when rotating source coordinates, so its
    # orbital y coordinate has the opposite orientation to model event axes.
    v = np.array([vel[:2] @ unit, -vel[:2] @ perp, vel[2]]) / s
    sz = pos[2] / s
    ar = model.axis.semimajor / np.linalg.norm(pos) - 1e-8
    if ar <= 0.5 or np.linalg.norm(np.cross([1.0, 0.0, sz], v)) < 1e-14:
        raise ValueError("VBM requires a nondegenerate bound Kepler orbit")
    pi = float(np.linalg.norm(model.pi_ne))
    pars = [np.log(s), np.log(q), u0, alpha, np.log(model.radiusS), np.log(model.tE), t0 - 49999.5, pi, 0.0, *v, sz, ar]
    grid = np.unique(np.r_[t, t0, model.reference_mjd])
    grid = np.r_[grid[0] - 0.01, grid, grid[-1] + 0.01]
    ne = model.observer_ne(grid)
    pn, pe = model.pi_ne
    tau = -pn * ne[:, 0] - pe * ne[:, 1]
    right = -pe * ne[:, 0] + pn * ne[:, 1]
    # For target RA=Dec=0 VBM's south and west basis is -z and -y.
    xyz = np.column_stack((np.zeros(len(grid)), right / pi, -tau / pi))
    dist = np.linalg.norm(xyz, axis=1)
    ra = np.rad2deg(np.arctan2(xyz[:, 1], xyz[:, 0])) % 360
    dec = np.rad2deg(np.arctan2(xyz[:, 2], np.hypot(xyz[:, 0], xyz[:, 1])))
    engine = VBMicrolensing.VBMicrolensing()
    with tempfile.TemporaryDirectory(prefix="bagle_vbm_") as tmp:
        path = Path(tmp)
        with (path / "satellite1.txt").open("w") as f:
            f.write("$$SOE\n")
            np.savetxt(f, np.c_[grid + 2400000.5, ra, dec, dist, np.zeros(len(grid))], fmt="%.15f")
            f.write("$$EOE\n")
        (path / "coordinates.txt").write_text("00:00:00 +00:00:00\n")
        with (path / "sun.txt").open("w") as f:
            f.write("$$SOE\n")
            for epoch in np.arange(np.floor((grid[0] + 2400000.5) / 1000) * 1000 - 1000, grid[-1] + 2403000.5, 1000):
                f.write(f"{epoch:.1f} 0 0 0 0\n")
            f.write("$$EOE\n")
        engine.LoadSunTable(str(path / "sun.txt"))
        engine.SetObjectCoordinates(str(path / "coordinates.txt"), str(path))
        if engine.nsat != 1:
            raise ValueError("VBM could not load the virtual observer")
    engine.satellite, engine.parallaxsystem = 1, 1
    engine.parallaxephemeris, engine.t_in_HJD = True, False
    engine.t0_par_fixed, engine.t0_par = 1, float(pars[6])
    engine.Tol, engine.RelTol, engine.minannuli, engine.a1 = 1e-4, 1e-6, 1, 0.0
    return engine, list(map(float, pars))


def source_centroid(model, engine, parameters, times_mjd, theta_e_mas, *, chunk_size=32):
    """Run stock VBM Kepler astrometry; return magnification and event x/y in mas.

    The centroid is source light only, relative to the lens barycenter. This
    constructs the extra four astrometric inputs needed by VBM, chooses a
    stationary barycenter in the virtual sky, and rotates its result to the
    model's event axes. Small chunks limit an in-place VBM parallax mutation.
    """
    t = np.asarray(times_mjd, float)
    if len(parameters) != 14 or t.ndim != 1 or not len(t) or not np.isfinite(t).all():
        raise ValueError("expected 14 orbital parameters and nonempty finite times")
    if not np.isfinite(theta_e_mas) or theta_e_mas <= 0 or not isinstance(chunk_size, int) or not 1 <= chunk_size <= 32:
        raise ValueError("theta_e_mas must be positive and chunk_size between 1 and 32")
    extra = [-theta_e_mas / model.tE * 365.25, 0.0, -np.linalg.norm(model.pi_ne) * theta_e_mas, theta_e_mas]
    pieces = []
    for i in range(0, len(t), chunk_size):
        a = np.asarray(
            engine.BinaryAstroLightCurveKepler(parameters + extra, (t[i : i + chunk_size] - 49999.5).tolist())
        )
        if a.shape != (8, min(chunk_size, len(t) - i)) or not np.isfinite(a).all() or engine.parallaxextrapolation:
            raise ValueError("invalid or extrapolated VBM astrometry")
        pieces.append(a)
    result = np.concatenate(pieces, axis=1)
    z = (result[1] + 1j * result[2]) * (-complex(*model.muRel_hat))
    return result[0], np.column_stack((z.real, z.imag))
