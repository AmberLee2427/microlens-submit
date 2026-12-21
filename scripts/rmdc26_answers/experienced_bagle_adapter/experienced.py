"""Experimental reference-epoch geometry for Experienced single-source binaries.

This deliberately does not implement an observer or orbital motion.  The model
is a local tangent-plane snapshot, not an Experienced light-curve prediction.
"""

import numpy as np
from bagle import model_jax as model

ZERO_MJD = 61406.0


def reference_snapshot(row, source_magnitude):
    """Build a BAGLE FSBL model at the native reference epoch.

    Only 1-source, 2-lens, 1-planet, uniform-source rows are accepted.  The
    axes are the generator's x/y plane, not certified equatorial E/N. The lens
    geometry and the reference trajectory are frozen: evaluating the model at
    other times omits parallax and orbital motion. ``source_magnitude`` is the
    extincted source magnitude in the selected filter; ``Obs_0_fs`` must refer
    to that same filter. It sets the photometric scale, not the geometry.
    """
    if (int(row["NSource"]), int(row["NLens"]), int(row["NPlanets"])) != (1, 2, 1):
        raise ValueError("Only one source and two lenses are supported")
    if float(row["LDgamma"]) != 0:
        raise ValueError("Only uniform sources are supported")
    if abs(float(row["tref"]) - float(row["t0lens1"])) > 1e-7:
        raise ValueError("Expected tref == t0lens1")
    a = np.deg2rad(float(row["alpha"]))
    motion = np.array([np.cos(a), np.sin(a)])
    axis = np.array([float(row["Planet_0_x0"]), float(row["Planet_0_y0"])])
    separation = np.linalg.norm(axis)
    q = float(row["Planet_0_q"])
    rho = float(row["rho"])
    te = float(row["tE_ref"])
    fs = float(row["Obs_0_fs"])
    if (
        not np.all(np.isfinite([*axis, q, rho, te, fs, source_magnitude]))
        or min(separation, q, rho, te, fs) <= 0
        or fs > 1
    ):
        raise ValueError("Invalid binary geometry, source fraction, or magnitude")
    # Native u0 lies to the right of motion, relative to lens 1.
    source = float(row["u0lens1"]) * np.array([motion[1], -motion[0]])
    midpoint_source = source - axis / 2
    t0 = ZERO_MJD + float(row["tref"]) - te * (midpoint_source @ motion)
    perpendicular = midpoint_source - (midpoint_source @ motion) * motion
    u0 = float(perpendicular @ model.u0_hat_from_thetaE_hat(motion, 1.0))
    lens1_direction = -axis / separation
    phi = np.rad2deg(np.arctan2(lens1_direction[0], lens1_direction[1]) - np.arctan2(motion[0], motion[1]))
    # A nonzero vector supplies the direction; its amplitude is irrelevant to
    # this no-parallax snapshot. It is not the native sky parallax vector.
    instance = model.FSBL_Phot_noPar_Param1(t0, u0, te, *motion, q, separation, phi, rho, [fs], [source_magnitude])
    return instance
