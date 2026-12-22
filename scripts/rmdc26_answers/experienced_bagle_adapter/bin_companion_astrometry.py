"""Average the signed companion-light bug over contiguous, same-filter epochs.

This reads existing diagnostic vectors. It changes no predictions, exports,
fits, or published recommendations. The error on an arithmetic mean assumes
independent per-epoch errors: sqrt(sum(sigma_i**2))/N in each coordinate.
"""

import json
from pathlib import Path

import numpy as np
import pandas as pd

BASE = Path(__file__).with_name("companion_astrometry_impact")
OUT = BASE / "binned_1000"
MODES = {
    "raw": "raw",
    "tied_lens_light": "band_position_shared_pm_parallax",
    "independent_blend": "free_blend_with_parallax",
}


def split_bins(times, target=1000, gap_days=1.0):
    """Balanced consecutive bins of at most target; never cross a >1-day gap."""
    times = np.asarray(times)
    if len(times) == 0:
        return []
    if np.any(np.diff(times) < 0) or target < 1:
        raise ValueError("times must be sorted and target must be positive")
    stretches = np.split(np.arange(len(times)), np.flatnonzero(np.diff(times) > gap_days) + 1)
    return [b for s in stretches for b in np.array_split(s, int(np.ceil(len(s) / target)))]


def average_vectors(vectors, sigma):
    vectors, sigma = np.asarray(vectors), np.asarray(sigma)
    n = len(sigma)
    mean = vectors.mean(axis=0)
    sigma_mean = np.sqrt(np.sum(sigma * sigma)) / n
    length = np.linalg.norm(mean)
    return {
        "mean_x_mas": float(mean[0]),
        "mean_y_mas": float(mean[1]),
        "mean_vector_length_mas": float(length),
        "sigma_mean_axis_mas": float(sigma_mean),
        "mean_vector_over_stacked_sigma": float(length / sigma_mean),
        "mean_vector_over_mean_single_sigma": float(length / np.mean(sigma)),
        "mean_single_vector_length_mas": float(np.linalg.norm(vectors, axis=1).mean()),
    }


def write_cautions():
    """Name events above the noise of a near-1,000-observation F146 mean."""
    d = pd.read_csv(OUT / "events_by_filter.csv")
    d = d[(d.minimum_bin_count == 500) & (d.filt == "F146")].copy()
    raw = d.raw_max_stacked_ratio > 1
    d = d.loc[raw].copy()
    # Earlier residual projections did not enforce a joint physical model.
    # Their 22/36/42 split must not classify events as recoverable or inconsistent.
    d = d.drop(columns=[c for c in d if c.startswith(("tied_lens_light_", "independent_blend_"))])
    d.insert(2, "warning_group", "raw_centroid_difference_above_stacked_noise")
    d.insert(3, "joint_photometric_astrometric_fit_status", "not_tested")
    assert len(d) == 100
    destination = OUT / "publishing"
    destination.mkdir(exist_ok=True)
    path = destination / "RMDC26_Experienced_companion_astrometry_stacking_cautions.csv"
    d.sort_values(["warning_group", "name"]).to_csv(path, index=False)
    print("Saved stacking cautions:", path, flush=True)


def main():
    OUT.mkdir(exist_ok=True)
    records = []
    metadata = pd.read_csv(BASE / "publishing/RMDC26_Experienced_companion_astrometry_events.csv").set_index("name")
    for k, (name, meta) in enumerate(metadata.iterrows()):
        columns = [
            "Simulation_time",
            "filt",
            "usable_astrometry",
            "sigma_axis_mas",
            "companion_source_separation_arcsec",
            "reference_aperture_radius_arcsec",
        ]
        columns += [m + "_" + a + "_mas" for m in MODES.values() for a in ["x", "y"]]
        d = pd.read_parquet(BASE / "epochs" / (name + ".parquet"), columns=columns)
        d = d.loc[d.usable_astrometry]
        for band, g in d.groupby("filt"):
            g = g.sort_values("Simulation_time").reset_index(drop=True)
            t = g.Simulation_time.to_numpy()
            for i, take in enumerate(split_bins(t)):
                group = g.iloc[take]
                entry = {
                    "name": name,
                    "filt": band,
                    "bin": i,
                    "count": len(take),
                    "time_start": float(t[take[0]]),
                    "time_end": float(t[take[-1]]),
                    "time_mean": float(t[take].mean()),
                    "duration_days": float(t[take[-1]] - t[take[0]]),
                    "mean_single_sigma_axis_mas": float(group.sigma_axis_mas.mean()),
                    "fraction_outside_aperture_diameter": float(
                        np.mean(group.companion_source_separation_arcsec > 2 * group.reference_aperture_radius_arcsec)
                    ),
                }
                for short, mode in MODES.items():
                    for key, value in average_vectors(
                        group[[mode + "_x_mas", mode + "_y_mas"]].to_numpy(), group.sigma_axis_mas.to_numpy()
                    ).items():
                        entry[short + "_" + key] = value
                records.append(entry)
        if (k + 1) % 50 == 0:
            print("Binned", k + 1, "events", flush=True)
    bins = pd.DataFrame(records)
    bins.to_parquet(OUT / "bins.parquet", index=False)
    bins.to_csv(OUT / "bins.csv", index=False)
    summaries = []
    for minimum in [1, 500]:
        selected = bins.loc[bins["count"] >= minimum]
        for (name, band), group in selected.groupby(["name", "filt"]):
            row = {
                "name": name,
                "filt": band,
                "minimum_bin_count": minimum,
                "bins": len(group),
                "observations": int(group["count"].sum()),
                "min_count": int(group["count"].min()),
                "max_count": int(group["count"].max()),
                "median_duration_days": float(group.duration_days.median()),
            }
            for short in MODES:
                column = short + "_mean_vector_over_stacked_sigma"
                worst = group.loc[group[column].idxmax()]
                row.update(
                    {
                        short + "_max_stacked_ratio": float(worst[column]),
                        short + "_bins_above_stacked_sigma": int((group[column] > 1).sum()),
                        short + "_worst_bin_time": float(worst.time_mean),
                        short + "_worst_bin_count": int(worst["count"]),
                    }
                )
            summaries.append(row)
    result = pd.DataFrame(summaries)
    result.to_csv(OUT / "events_by_filter.csv", index=False)
    counts = {}
    for minimum in [1, 500]:
        for band in ["F146", "F087", "F213", "all"]:
            selected = bins.loc[(bins["count"] >= minimum) & ((bins.filt == band) if band != "all" else True)]
            counts[f"{band}_minimum_{minimum}"] = {
                "events_with_bins": int(selected.name.nunique()),
                "bins": len(selected),
                "observations": int(selected["count"].sum()),
                "median_duration_days": float(selected.duration_days.median()) if len(selected) else None,
                **{
                    mode
                    + "_events_above_stacked_sigma": int(
                        selected.loc[selected[mode + "_mean_vector_over_stacked_sigma"] > 1, "name"].nunique()
                    )
                    for mode in MODES
                },
            }
    (OUT / "counts.json").write_text(json.dumps(counts, indent=2) + "\n")
    write_cautions()
    print(json.dumps(counts, indent=2))


if __name__ == "__main__":
    main()
