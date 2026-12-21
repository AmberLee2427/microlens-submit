"""Physical first-moment and fixed-budget controls for the blend-only test."""

from pathlib import Path

import numpy as np
import pandas as pd
from fixed_event_blend import BASE, OUT, ROOT, components, evaluate, fit_star


def test_recovers_only_blend_astrometry_in_a_fixed_flux_weighted_centroid():
    t = np.linspace(-2, 2, 500)
    obs = np.column_stack((np.cos(2 * np.pi * t), 0.4 * np.sin(2 * np.pi * t)))
    source_flux = 2 + 10 * np.exp(-t * t / 0.01)
    lens_flux = 3.0
    blend_flux = 1.5
    source_position = np.column_stack((t + 1.0, 0.1 * np.sin(4 * t)))
    lens_position = np.column_stack((0.2 * np.cos(3 * t), 0.2 * np.sin(3 * t)))
    fixed_moment = source_flux[:, None] * source_position + lens_flux * lens_position
    total = source_flux + lens_flux + blend_flux
    pi_lens = 0.5
    # Includes the fixed lens anchor: the fitted c is pi_lens-pi_blend.
    known = np.array([2.0, -3.0, 1.5, -0.2, 0.1])
    blend_relative = known[:2] + t[:, None] * known[2:4] + known[4] * obs
    saved = (fixed_moment + blend_flux * blend_relative) / total[:, None]
    before = fixed_moment.copy(), total.copy(), source_position.copy(), lens_position.copy()
    residual, fit, bound = fit_star(
        saved - fixed_moment / total[:, None], blend_flux / total, t, obs, np.ones(len(t)), pi_lens
    )
    np.testing.assert_allclose(fit, known, atol=1e-12)
    np.testing.assert_allclose(residual, 0, atol=1e-12)
    assert not bound
    for old, new in zip(before, [fixed_moment, total, source_position, lens_position]):
        np.testing.assert_array_equal(old, new)
    # An unweighted offset cannot be silently absorbed as a blend displacement
    # when magnification changes the blend's share of total light.
    residual, _, _ = fit_star(np.tile([1.0, -0.5], (len(t), 1)), blend_flux / total, t, obs, np.ones(len(t)), pi_lens)
    assert np.max(np.linalg.norm(residual, axis=1)) > 0.1


def test_blend_parallax_cannot_be_negative():
    t = np.linspace(-1, 1, 200)
    obs = np.column_stack((np.cos(2 * np.pi * t), np.sin(2 * np.pi * t)))
    w = np.full(len(t), 0.2)
    residual, coef, bound = fit_star(w[:, None] * obs, w, t, obs, np.ones(len(t)), 0.3)
    assert bound and coef[4] == 0.3
    assert np.linalg.norm(residual) > 0.1


def test_saved_flux_budget_and_centroid_identity():
    rows = pd.read_parquet(ROOT / "truth_export/RMDC26_Experienced_Gulls_truth.parquet").set_index("name")
    for name in ["RMDC26_001116", "RMDC26_001267", "RMDC26_000523"]:
        d = (
            pd.read_parquet(BASE / "inputs" / (name + ".parquet"))
            .sort_values(["Simulation_time", "filt"])
            .reset_index(drop=True)
        )
        extra = (
            pd.read_parquet(OUT / "inputs" / (name + ".parquet"))
            .sort_values(["Simulation_time", "filt"])
            .reset_index(drop=True)
        )
        for c in extra:
            if c not in d:
                d[c] = extra[c]
        _, total, budget, _, _, _, control, phot_error = components(rows.loc[name], d)
        assert np.all(budget >= 0) and np.all(total > budget)
        assert control < 1e-8 and phot_error < 1e-9


def test_full_evaluation_changes_only_blend_astrometry():
    name = "RMDC26_001116"
    row = pd.read_parquet(ROOT / "truth_export/RMDC26_Experienced_Gulls_truth.parquet").set_index("name").loc[name]
    old_row = row.copy(deep=True)
    d = (
        pd.read_parquet(BASE / "inputs" / (name + ".parquet"))
        .sort_values(["Simulation_time", "filt"])
        .reset_index(drop=True)
    )
    extra = (
        pd.read_parquet(OUT / "inputs" / (name + ".parquet"))
        .sort_values(["Simulation_time", "filt"])
        .reset_index(drop=True)
    )
    for c in extra:
        if c not in d:
            d[c] = extra[c]
    old_data = d.copy(deep=True)
    diag = (
        pd.read_parquet(BASE / "epochs" / (name + ".parquet"))
        .sort_values(["Simulation_time", "filt"])
        .reset_index(drop=True)
    )
    result, epochs, bins = evaluate(row, d, diag)
    pd.testing.assert_series_equal(row, old_row)
    pd.testing.assert_frame_equal(d, old_data)
    assert result["source_lens_parameters_fixed"]
    assert result["photometry_max_absolute_change"] < 1e-9
    assert set(result["blend_astrometry_by_band"]) == {"F146", "F087", "F213"}
    assert all(v["blend_absolute_parallax_mas"] >= 0 for v in result["blend_astrometry_by_band"].values())
    assert int(bins["count"].sum()) == int(diag.usable_astrometry.sum())
    assert np.isfinite(epochs.loc[epochs.usable_astrometry, "fixed_event_blend_x_mas"]).all()
