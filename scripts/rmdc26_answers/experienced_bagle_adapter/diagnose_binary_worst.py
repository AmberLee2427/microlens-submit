"""Compare reconstructed and saved component geometry at a binary-source worst epoch."""

import json
import sys

import numpy as np
import pandas as pd
import pyarrow.parquet as pq
from binary_sources import evaluate_components, make_binary_source_model, source_offsets
from catalog_render import ROOT, RangeFile
from gdrive.auth import connect
from moving import ZERO_MJD, parallax_ecliptic_position, roman_observer

name = sys.argv[1] if len(sys.argv) > 1 else "RMDC26_000726"
metric = sys.argv[2] if len(sys.argv) > 2 else "centroid_vector_mas"
r = pd.read_parquet(ROOT / "truth_export/RMDC26_Experienced_Gulls_truth.parquet").set_index("name").loc[name]
checkpoint = json.load(open("binary_source_results/" + name + ".json"))
service, _ = connect()
f = RangeFile(service)
pf = pq.ParquetFile(f)
rg = checkpoint["row_group"]
f.prefetch(pf.metadata.row_group(rg))
cols = [
    "Simulation_time",
    "filt",
    "Source_x_thE",
    "Source_y_thE",
    "Source2_x_thE",
    "Source2_y_thE",
    "Source_mu",
    "Source2_mu",
    "Source_relative_flux",
    "Source2_relative_flux",
    "fs1",
    "blended_sources_only_x_thetaE",
    "blended_sources_only_y_thetaE",
    "lensed_Source_x_thE",
    "lensed_Source_y_thE",
    "lensed_Source2_x_thE",
    "lensed_Source2_y_thE",
]
d = pf.read_row_group(rg, columns=cols, use_threads=False).to_pandas()
d = d[(d.Simulation_time == checkpoint[metric]["worst_time"]) & (d.filt == checkpoint[metric]["worst_filter"])].iloc[:1]
if len(d) != 1:
    raise ValueError("worst epoch not found")
t = ZERO_MJD + d.Simulation_time.to_numpy()
obs = roman_observer(ZERO_MJD + r.tref, *parallax_ecliptic_position(r.galactic_l, r.galactic_b))
m, o, q = make_binary_source_model(r, obs)
z, l1, l2 = m.get_complex_pos(t)
offsets = source_offsets(m, o, q, t)
center = (l1 + (m.m2 / m.m1) * l2) / (1 + m.m2 / m.m1)
src = np.stack([np.column_stack(((z - center).real, (z - center).imag)) + offsets[j] for j in range(2)], axis=1)
saved = np.stack(
    [d[["Source_x_thE", "Source_y_thE"]].to_numpy(), d[["Source2_x_thE", "Source2_y_thE"]].to_numpy()], axis=1
)
a, c = evaluate_components(m, o, q, r.Source2_rho, t)
truthc = np.stack(
    [
        d[["lensed_Source_x_thE", "lensed_Source_y_thE"]].to_numpy(),
        d[["lensed_Source2_x_thE", "lensed_Source2_y_thE"]].to_numpy(),
    ],
    axis=1,
)
out = {
    "name": name,
    "metric": metric,
    "simulation_time": float(d.Simulation_time.iloc[0]),
    "filter": str(d.filt.iloc[0]),
    "component_magnification_model_minus_saved": (a - np.column_stack((d.Source_mu, d.Source2_mu)))[0].tolist(),
    "component_centroid_model_minus_saved_mas": ((c - truthc) * r.thetaE)[0].tolist(),
    "fs1_saved": float(d.fs1.iloc[0]),
    "primary_fraction_from_flux": float((d.Source_relative_flux / d.Source_mu).iloc[0]),
    "secondary_fraction_from_flux": float((d.Source2_relative_flux / d.Source2_mu).iloc[0]),
    "saved_blended_centroid_thetaE": d[["blended_sources_only_x_thetaE", "blended_sources_only_y_thetaE"]]
    .to_numpy()[0]
    .tolist(),
    "saved_component_centroids_thetaE": truthc[0].tolist(),
    "note": "One saved epoch; no fitted offsets. Component centroid comparisons use saved event axes. Native saved source coordinates and binary magnification inputs have different historical centering and are not compared here.",
}
print(json.dumps(out, indent=2))
open(name + "_" + metric + "_binary_diagnostic.json", "w").write(json.dumps(out, indent=2) + "\n")
