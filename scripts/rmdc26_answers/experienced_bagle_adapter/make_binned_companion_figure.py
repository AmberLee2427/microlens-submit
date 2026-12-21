"""Make an offline plot of the existing binned centroid differences."""

import base64
import gzip
import json
from pathlib import Path

import numpy as np
import pandas as pd

BASE = Path(__file__).with_name("companion_astrometry_impact")
OUT = BASE / "binned_1000"
MODES = ["raw", "tied_lens_light", "independent_blend"]
BANDS = ["F146", "F087", "F213"]


def main():
    bins = pd.read_parquet(OUT / "bins.parquet")
    meta = pd.read_csv(BASE / "publishing/RMDC26_Experienced_companion_astrometry_events.csv").set_index("name")
    payload = {"events": [], "counts": {}}
    for minimum in [100, 500]:
        for band in BANDS:
            selected = bins[(bins["count"] >= minimum) & (bins.filt == band)]
            payload["counts"][band + str(minimum)] = {
                "events": int(selected.name.nunique()),
                **{
                    m: int(selected.loc[selected[m + "_mean_vector_over_stacked_sigma"] > 1, "name"].nunique())
                    for m in MODES
                },
            }
    for name, info in meta.iterrows():
        if info.dark_companion_all_bands:
            continue
        group = bins[(bins.name == name) & (bins["count"] >= 100)]
        wide = info.epochs_star_source_beyond_aperture_diameter
        color = 0 if wide == 0 else 2 if wide == info.usable_epochs else 1
        rows = []
        for _, b in group.iterrows():
            row = [
                BANDS.index(b.filt),
                int(b["count"]),
                b.time_start,
                b.time_end,
                b.time_mean,
                b.raw_sigma_mean_axis_mas,
            ]
            for mode in MODES:
                row.extend(
                    [
                        b[mode + "_mean_x_mas"] / b[mode + "_sigma_mean_axis_mas"],
                        b[mode + "_mean_y_mas"] / b[mode + "_sigma_mean_axis_mas"],
                    ]
                )
            rows.append([float(f"{v:.9g}") if isinstance(v, (float, np.floating)) else v for v in row])
        payload["events"].append({"id": name, "color": color, "bins": rows})
    encoded = base64.b64encode(gzip.compress(json.dumps(payload, separators=(",", ":")).encode())).decode()
    template = Path(__file__).with_name("binned_companion_template.html").read_text()
    html = template.replace("__PAYLOAD__", encoded)
    path = OUT / "RMDC26_Experienced_companion_astrometry_binned_1000.html"
    path.write_text(html)
    print(path, len(html), "bytes")


if __name__ == "__main__":
    main()
