"""Two moving sources behind a Kepler binary lens.

The lens trajectory is the Experienced BAGLE FSBL geometry. Source offsets
follow the two-component barycentric orbit, evaluated independently. This is a
per-epoch BinaryMag2 extension, not a VBM high-level parameter export.
"""

import numpy as np
from moving import ZERO_MJD, kepler_axis, make_model, to_vbm_epochs


def make_binary_source_model(row, observer_ne):
    if (int(row.NSource), int(row.NLens), int(row.NPlanets)) != (2, 2, 1):
        raise ValueError("expected two sources and one planet around a single lens star")
    primary = row.copy()
    primary["NSource"] = 1
    model = make_model(primary, row.Source_W146, observer_ne, kepler_axis(row), centering="archived")
    source_row = row.copy()
    for field in ("e", "I", "L0", "w", "O", "dL"):
        source_row["Planet_0_" + field] = row["Source2_" + field]
    source_row["Planet_0_a"] = row.Source2_acomb
    source_row["rE"] = row.rE * row.Source_Dist / row.Lens_Dist
    source_orbit = kepler_axis(source_row)
    q = float(row.Source2_Mass / row.Source_Mass)
    if not np.isfinite(q) or q <= 0 or row.Source2_rho <= 0:
        raise ValueError("invalid binary source masses or radius")
    return model, source_orbit, q


def source_offsets(model, orbit, q, times_mjd):
    axis = orbit(times_mjd)
    initial = orbit(np.array([model.reference_mjd]))[0]
    return (-q / (1 + q) * (axis - initial), (axis + q * initial) / (1 + q))


def evaluate_components(model, orbit, q, rho2, times_mjd):
    """Return per-source magnifications and source-only centroids in event axes."""
    times = np.asarray(times_mjd, float)
    engine, params = to_vbm_epochs(model, times)
    engine.astrometry = True
    z, l1, l2 = model.get_complex_pos(times)
    axis = l2 - l1
    direction = axis / abs(axis)
    center = (l1 + (model.m2 / model.m1) * l2) / (1 + model.m2 / model.m1)
    offsets = source_offsets(model, orbit, q, times)
    mags = np.empty((len(times), 2))
    centroids = np.empty((len(times), 2, 2))
    for i, p in enumerate(params):
        for j in range(2):
            rotated = complex(*offsets[j][i]) / direction[i]
            pp = p.copy()
            pp[2] += rotated.real
            pp[3] += rotated.imag
            if j:
                pp[4] = rho2
            mags[i, j] = engine.BinaryMag2(*pp)
            centroid = direction[i] * complex(engine.astrox1, engine.astrox2)
            centroids[i, j] = [centroid.real, centroid.imag]
    if not np.isfinite(mags).all() or (mags <= 0).any() or not np.isfinite(centroids).all():
        raise ValueError("VBM returned invalid component results")
    return mags, centroids
