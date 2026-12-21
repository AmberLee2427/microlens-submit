"""Private checks of the released Experienced astrometry conventions.

These functions reproduce the released full-light centroid definition. They
do not model an aperture, ambient-star positions, source variability, or noise.
The event arrays use the archived x=N, y=E mapping when written to the sky.
This is a release-reproduction convention, not a new physical frame assertion.
"""

import numpy as np
from moving import ZERO_MJD, ecliptic_position, parallax_ecliptic_position, roman_observer

BANDS = {"F146": "W146", "F087": "Z087", "F213": "K213"}
CODES = {"F146": 0, "F087": 1, "F213": 2}


def blend(row, bands, magnifications, image_centroids, lenses, *, companion_index=1):
    """Return source-only and source-plus-lens event centroids, in theta_E.

    Inputs contain one column per source, and lens positions are barycentric.
    Source weights use the answer table's full-precision per-band fractions.
    The inspected photometry.cpp adds companion-star light at lens index 1.
    ``companion_index`` makes that archived choice explicit for diagnosis.
    """
    bands = np.asarray(bands)
    mags = np.asarray(magnifications)
    weights = np.stack(
        [np.array([row[f"Obs_{CODES[b]}_fs" + ("2" if j else "")] for b in bands]) for j in range(mags.shape[1])],
        axis=1,
    )
    weights /= weights[:, :1].copy()
    source_flux = weights * mags
    numerator = np.sum(source_flux[:, :, None] * image_centroids, axis=1)
    flux = source_flux.sum(axis=1)
    source_only = numerator / flux[:, None]
    source_mag = np.array([row["Source_" + BANDS[b]] for b in bands])
    lens1_flux = 10.0 ** (-0.4 * (np.array([row["Lens_" + BANDS[b]] for b in bands]) - source_mag))
    numerator += lens1_flux[:, None] * lenses[:, 0]
    flux += lens1_flux
    if row.LensCompanions > 0:
        lens2_flux = 10.0 ** (-0.4 * (np.array([row["Lens2_" + BANDS[b]] for b in bands]) - source_mag))
        numerator += lens2_flux[:, None] * lenses[:, companion_index]
        flux += lens2_flux
    return source_only, numerator / flux[:, None]


def sky_coordinates(row, simulation_times, event_centroid):
    """Return ecliptic lon/lat and RA/Dec in degrees using the archived writer.

    The absolute anchor combines the catalog direction, lens reference proper
    motion and reference-subtracted observer displacement divided by lens
    distance. Event centroids include source-image deflections and orbital
    offsets already, so neither is added a second time.
    """
    t = ZERO_MJD + np.asarray(simulation_times)
    ref = ZERO_MJD + row.tref
    obs = roman_observer(ref, *parallax_ecliptic_position(row.galactic_l, row.galactic_b))(t)
    lon, lat = np.deg2rad(ecliptic_position(row.ra_deg, row.dec_deg))
    dt = (t - ref) / 365.25
    north = event_centroid[:, 0] * row.thetaE + row.mu_lens_ref_beta * dt - obs[:, 0] / row.Lens_Dist
    east = event_centroid[:, 1] * row.thetaE + row.mu_lens_ref_lambda * dt - obs[:, 1] / row.Lens_Dist
    l = lon + np.deg2rad(east / 3.6e6) / np.cos(lat)
    b = lat + np.deg2rad(north / 3.6e6)
    # Use the exact obliquity constants in coords.h, not an epoch-dependent
    # astropy coordinate transform or a separately rounded obliquity.
    ce, se = 0.9174821430652419, 0.39777696911260596
    x = np.cos(b) * np.cos(l)
    y = ce * np.cos(b) * np.sin(l) - se * np.sin(b)
    z = se * np.cos(b) * np.sin(l) + ce * np.sin(b)
    eq = np.rad2deg(np.column_stack((np.arctan2(y, x) % (2 * np.pi), np.arctan2(z, np.hypot(x, y)))))
    return np.rad2deg(np.column_stack((l % (2 * np.pi), b))), eq


def tangent_residual_mas(model, truth):
    """Longitude*cos(latitude), latitude differences in mas, with wrapping."""
    delta = np.asarray(model) - np.asarray(truth)
    delta[:, 0] = (delta[:, 0] + 180.0) % 360.0 - 180.0
    delta[:, 0] *= np.cos(np.deg2rad(np.asarray(truth)[:, 1]))
    return delta * 3.6e6


def usable_astrometry(data):
    """Apply the HF card's SNR>=5 and unsaturated cuts to each observation."""
    flux = data.flux_uJy.to_numpy()
    error = data.flux_err_uJy.to_numpy()
    with np.errstate(divide="ignore", invalid="ignore"):
        snr = flux / error
    return (data.saturation_flag.to_numpy() == 0) & np.isfinite(flux) & np.isfinite(error) & (error > 0) & (snr >= 5.0)
