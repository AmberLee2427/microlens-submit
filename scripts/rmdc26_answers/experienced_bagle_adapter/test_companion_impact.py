"""Controls for the private impact calculation; no exporter changes."""

from pathlib import Path

import numpy as np
import pandas as pd
from quantify_companion_astrometry import BANDS, ROOT, discrepancy, residual_after_fit


def test_projection_removes_known_blend_and_two_shared_parallaxes():
    rng = np.random.default_rng(315)
    t = np.linspace(-2, 2, 300)
    band = np.arange(len(t)) % 3
    weight = 0.2 + 0.08 * np.sin(3 * t)
    design = np.column_stack([band == b for b in range(3)] + [t, weight, weight * t])
    observer = np.column_stack((np.sin(2 * np.pi * t), 0.4 * np.cos(2 * np.pi * t)))
    parallax = np.stack((observer, weight[:, None] * observer), axis=2)
    coefficients = rng.normal(size=(design.shape[1], 2))
    pi = np.array([0.3, -0.7])
    delta = design @ coefficients + np.einsum("nik,k->ni", parallax, pi)
    sigma = rng.uniform(0.1, 2.0, len(t))
    residual, fitted, fitted_pi = residual_after_fit(delta, sigma, design, parallax)
    np.testing.assert_allclose(residual, 0, atol=1e-12)
    np.testing.assert_allclose(fitted, coefficients, atol=1e-11)
    np.testing.assert_allclose(fitted_pi, pi, atol=1e-11)
    # Compare the weighted projection to an independently assembled 2-axis fit.
    delta += rng.normal(0, 0.01, delta.shape)
    residual, _, _ = residual_after_fit(delta, sigma, design, parallax)
    joint = np.zeros((len(t), 2, 2 * design.shape[1] + 2))
    joint[:, 0, : design.shape[1]] = design
    joint[:, 1, design.shape[1] : 2 * design.shape[1]] = design
    joint[:, :, -2:] = parallax
    a = (joint / sigma[:, None, None]).reshape(-1, joint.shape[-1])
    y = (delta / sigma[:, None]).reshape(-1)
    expected = (y - a @ np.linalg.lstsq(a, y, rcond=None)[0]).reshape(-1, 2) * sigma[:, None]
    np.testing.assert_allclose(residual, expected, atol=1e-12)


def test_centroid_difference_matches_independent_saved_flux_sum():
    rows = pd.read_parquet(ROOT / "truth_export/RMDC26_Experienced_Gulls_truth.parquet").set_index("name")
    for name in ["RMDC26_000219", "RMDC26_001267"]:
        row = rows.loc[name]
        d = pd.read_parquet(Path(__file__).with_name("sky_astrometry_checks") / (name + ".parquet")).iloc[::211]
        delta, _, actual = discrepancy(row, d)
        smag = np.array([row["Source_" + BANDS[b]] for b in d.filt])
        f0 = 10 ** (-0.4 * (np.array([row["Lens_" + BANDS[b]] for b in d.filt]) - smag))
        fc = 10 ** (-0.4 * (np.array([row["Lens2_" + BANDS[b]] for b in d.filt]) - smag))
        fs = d.fractional_total_source_flux.to_numpy()
        source = d[["blended_sources_only_x_thetaE", "blended_sources_only_y_thetaE"]].to_numpy()
        host = d[["lens0_x_thE", "lens0_y_thE"]].to_numpy()
        planet = d[["lens1_x_thE", "lens1_y_thE"]].to_numpy()
        saved = d[["blended_sources_lensed_x_thetaE", "blended_sources_lensed_y_thetaE"]].to_numpy()
        wrong = (fs[:, None] * source + f0[:, None] * host + fc[:, None] * planet) / (fs + f0 + fc)[:, None]
        correct = (fs[:, None] * source + f0[:, None] * host + fc[:, None] * actual) / (fs + f0 + fc)[:, None]
        np.testing.assert_allclose(wrong, saved, atol=2e-8, rtol=2e-10)
        np.testing.assert_allclose((correct - wrong) * row.thetaE, delta, atol=1e-9, rtol=1e-12)
