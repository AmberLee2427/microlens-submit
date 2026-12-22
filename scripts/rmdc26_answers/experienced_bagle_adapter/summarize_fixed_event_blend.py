"""Summarize the real, flux-weighted blend-only fits; no event parameters fit."""

import json
from pathlib import Path

import numpy as np
import pandas as pd
from fixed_event_blend import BASE, FP, OUT


def main():
    results = [json.loads(p.read_text()) for p in sorted((OUT / "results").glob("*.json"))]
    assert len(results) == 188 and all(r["implementation_sha256"] == FP for r in results)
    good = {r["name"]: r for r in results if r["status"] == "measured"}
    raw = pd.read_parquet(BASE / "binned_1000/bins.parquet")
    new = pd.concat([pd.read_parquet(OUT / "bins" / (n + ".parquet")) for n in good], ignore_index=True)
    keys = ["name", "filt", "count", "time_start", "time_end", "time_mean"]
    merged = raw.merge(new, on=keys, validate="one_to_one", how="inner")
    assert len(merged) == len(new)
    assert (
        merged[
            [
                "raw_mean_vector_over_stacked_sigma",
                "fixed_event_blend_mean_vector_over_stacked_sigma",
                "correct_index_control_mean_vector_over_stacked_sigma",
            ]
        ]
        .notna()
        .all()
        .all()
    )
    merged.to_parquet(OUT / "binned_comparison.parquet", index=False)
    entries = []
    for minimum in [100, 500]:
        for (name, band), g in merged[merged["count"] >= minimum].groupby(["name", "filt"]):
            fit = good[name]
            row = {
                "name": name,
                "filt": band,
                "minimum_bin_count": minimum,
                "bins": len(g),
                "observations": int(g["count"].sum()),
                "min_count": int(g["count"].min()),
                "max_count": int(g["count"].max()),
                "median_bin_duration_days": float((g.time_end - g.time_start).median()),
                "source_lens_parameters_fixed": True,
                "blend_flux_source1_units": fit["blend_flux_by_band"][band]["flux_in_source1_units"],
                "blend_absolute_parallax_mas": fit["blend_astrometry_by_band"][band]["blend_absolute_parallax_mas"],
                "blend_parallax_at_zero_bound": fit["blend_astrometry_by_band"][band]["parallax_at_zero_bound"],
                "photometry_max_absolute_change": fit["photometry_max_absolute_change"],
                **{
                    f"blend_{a}_at_tref_mas": fit["blend_astrometry_by_band"][band][
                        "blend_position_at_tref_event_anchor_mas"
                    ][i]
                    for i, a in enumerate(["x", "y"])
                },
                **{
                    f"blend_absolute_mu_{a}_mas_per_year": fit["blend_astrometry_by_band"][band][
                        "blend_absolute_mu_mas_per_year"
                    ][i]
                    for i, a in enumerate(["x", "y"])
                },
            }
            for mode in ["raw", "fixed_event_blend", "correct_index_control"]:
                col = mode + "_mean_vector_over_stacked_sigma"
                worst = g.loc[g[col].idxmax()]
                row[mode + "_max_stacked_ratio"] = float(worst[col])
                row[mode + "_bins_above_stacked_sigma"] = int((g[col] > 1).sum())
                row[mode + "_worst_time"] = float(worst.time_mean)
            row["original_bug_above_stacked_noise"] = row["raw_max_stacked_ratio"] > 1
            row["fixed_event_blend_above_stacked_noise"] = row["fixed_event_blend_max_stacked_ratio"] > 1
            row["correct_index_control_above_stacked_noise"] = row["correct_index_control_max_stacked_ratio"] > 1
            entries.append(row)
    table = pd.DataFrame(entries)
    table.to_csv(OUT / "events_by_filter.csv", index=False)
    primary = table[(table.filt == "F146") & (table.minimum_bin_count == 500)].copy()
    cautions = primary[primary.original_bug_above_stacked_noise].copy()
    cautions.insert(
        2,
        "warning_group",
        np.where(
            ~cautions.fixed_event_blend_above_stacked_noise,
            "below_uncertainty_after_blend_fit",
            "above_uncertainty_after_blend_fit",
        ),
    )
    pub = OUT / "publishing"
    pub.mkdir(exist_ok=True)
    # The separate corrected-centroid comparison mixes two centroid definitions.
    # Retain its numbers privately, without assigning them a causal category.
    public_cautions = cautions.drop(columns=[c for c in cautions if c.startswith("correct_index_control_")])
    public_table = table.drop(columns=[c for c in table if c.startswith("correct_index_control_")])
    public_cautions.sort_values(["warning_group", "name"]).to_csv(
        pub / "RMDC26_Experienced_companion_astrometry_stacking_cautions.csv", index=False
    )
    public_table.to_csv(pub / "RMDC26_Experienced_fixed_event_blend_filters.csv", index=False)
    counts = {
        "events_attempted": len(results),
        "events_measured": len(good),
        "unresolved": [{k: r[k] for k in ["name", "reason"]} for r in results if r["status"] != "measured"],
        "F146_events_with_near1000_bins": len(primary),
        "originally_flagged_F146": len(cautions),
        "originally_flagged_now_below_stacked_noise": int((~cautions.fixed_event_blend_above_stacked_noise).sum()),
        "originally_flagged_still_above_stacked_noise": int(cautions.fixed_event_blend_above_stacked_noise.sum()),
        "remaining_also_fails_correct_index_control": int(
            (cautions.fixed_event_blend_above_stacked_noise & cautions.correct_index_control_above_stacked_noise).sum()
        ),
        "remaining_passes_correct_index_control": int(
            (cautions.fixed_event_blend_above_stacked_noise & ~cautions.correct_index_control_above_stacked_noise).sum()
        ),
        "other_F146_above_stacked_noise": int(
            (~primary.original_bug_above_stacked_noise & primary.fixed_event_blend_above_stacked_noise).sum()
        ),
        "max_photometric_curve_change": max(r["photometry_max_absolute_change"] for r in good.values()),
        "max_saved_centroid_reconstruction_error_mas": max(r["saved_centroid_control_max_mas"] for r in good.values()),
        "implementation_sha256": FP,
    }
    (OUT / "summary.json").write_text(json.dumps(counts, indent=2) + "\n")
    print(json.dumps(counts, indent=2))


if __name__ == "__main__":
    main()
