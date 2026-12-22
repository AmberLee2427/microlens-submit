"""Make small review tables from completed, unchanged epoch calculations."""

import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

BASE = Path(__file__).with_name("companion_astrometry_impact")
PUB = BASE / "publishing"
MODES = ["raw", "band_position_shared_pm_parallax", "free_blend_with_parallax"]
SHORT = ["raw", "tied_lens_light", "independent_blend"]


def main():
    rows = [json.loads(p.read_text()) for p in sorted(BASE.glob("RMDC*.json"))]
    fp = hashlib.sha256(Path(__file__).with_name("quantify_companion_astrometry.py").read_bytes()).hexdigest()
    assert len(rows) == 188 and all(r["implementation_sha256"] == fp for r in rows)
    events, bands, flagged = [], [], []
    for r in rows:
        common = {
            k: r[k]
            for k in [
                "name",
                "NLens",
                "NSource",
                "usable_epochs",
                "dark_companion_all_bands",
                "max_companion_flux_fraction",
                "companion_source_separation_arcsec_min",
                "companion_source_separation_arcsec_max",
                "epochs_star_source_beyond_aperture_diameter",
            ]
        }
        out = common.copy()
        for mode, short in zip(MODES, SHORT):
            out.update({short + "_" + k: v for k, v in r["metrics"][mode].items()})
        out["projection_status"] = "unconstrained_diagnostic_not_joint_physical_fit"
        out["diagnostic_tied_projection_Q_above_1"] = out["tied_lens_light_sum_squared_over_axis_sigma"] > 1
        out["diagnostic_blend_projection_Q_above_1"] = out["independent_blend_sum_squared_over_axis_sigma"] > 1
        events.append(out)
        for band, metrics in r["bands"].items():
            entry = {"name": r["name"], "filt": band, "dark_companion_all_bands": r["dark_companion_all_bands"]}
            for mode, short in zip(MODES, SHORT):
                entry.update({short + "_" + k: v for k, v in metrics[mode].items()})
            entry["projection_status"] = "unconstrained_diagnostic_not_joint_physical_fit"
            entry["diagnostic_tied_projection_Q_above_1"] = entry["tied_lens_light_sum_squared_over_axis_sigma"] > 1
            entry["diagnostic_blend_projection_Q_above_1"] = entry["independent_blend_sum_squared_over_axis_sigma"] > 1
            bands.append(entry)
        if r["metrics"]["free_blend_with_parallax"]["epochs_above_1_sigma"]:
            d = pd.read_parquet(BASE / "epochs" / (r["name"] + ".parquet"))
            z = np.hypot(d.free_blend_with_parallax_x_mas, d.free_blend_with_parallax_y_mas) / d.sigma_axis_mas
            take = d.loc[
                z > 1,
                [
                    "Simulation_time",
                    "filt",
                    "sigma_axis_mas",
                    "companion_source_separation_arcsec",
                    "reference_aperture_radius_arcsec",
                ],
            ].copy()
            take.insert(0, "name", r["name"])
            take["residual_vector_over_axis_sigma"] = z[z > 1]
            take["projection_status"] = "unconstrained_diagnostic_not_joint_physical_fit"
            flagged.append(take)
    ev = pd.DataFrame(events)
    ba = pd.DataFrame(bands)
    ev.to_csv(PUB / "RMDC26_Experienced_companion_astrometry_events.csv", index=False)
    ba.to_csv(PUB / "RMDC26_Experienced_companion_astrometry_filters.csv", index=False)
    pd.concat(flagged).to_csv(PUB / "RMDC26_Experienced_companion_astrometry_epoch_review.csv", index=False)
    summary = {
        "events": len(ev),
        "luminous_events": int((~ev.dark_companion_all_bands).sum()),
        "usable_epochs": int(ev.usable_epochs.sum()),
        "event_filter_pairs": len(ba),
        "implementation_sha256": fp,
    }
    for short in SHORT:
        summary[short] = {
            "events_Q_above_1": int((ev[short + "_sum_squared_over_axis_sigma"] > 1).sum()),
            "filters_Q_above_1": int((ba[short + "_sum_squared_over_axis_sigma"] > 1).sum()),
            "events_Q_above_25": int((ev[short + "_sum_squared_over_axis_sigma"] > 25).sum()),
            "epochs_vector_above_axis_sigma": int(ev[short + "_epochs_above_1_sigma"].sum()),
        }
    summary["projection_status"] = "unconstrained_diagnostic_not_joint_physical_fit"
    summary["diagnostic_blend_projection_event_ids"] = ev.loc[ev.diagnostic_blend_projection_Q_above_1, "name"].tolist()
    summary["diagnostic_tied_projection_event_ids"] = ev.loc[ev.diagnostic_tied_projection_Q_above_1, "name"].tolist()
    (BASE / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps({k: v for k, v in summary.items() if not k.endswith("ids")}, indent=2))


if __name__ == "__main__":
    main()
