"""Check a binary-source orbit against saved component coordinates at selected epochs."""

import json
import sys

import numpy as np
import pandas as pd
import pyarrow.parquet as pq
from binary_sources import evaluate_components, make_binary_source_model, source_offsets
from catalog_render import ROOT, RangeFile
from gdrive.auth import connect
from moving import ZERO_MJD, parallax_ecliptic_position, roman_observer

name = sys.argv[1] if len(sys.argv) > 1 else "RMDC26_000194"
rows = pd.read_parquet(ROOT / "truth_export/RMDC26_Experienced_Gulls_truth.parquet").set_index("name")
r = rows.loc[name]
service, _ = connect()
f = RangeFile(service)
pf = pq.ParquetFile(f)
idx = pf.schema_arrow.names.index("name")
rg = next(i for i in range(pf.num_row_groups) if pf.metadata.row_group(i).column(idx).statistics.min == name)
f.prefetch(pf.metadata.row_group(rg))
cols = [
    "Simulation_time",
    "Source_x_thE",
    "Source_y_thE",
    "Source2_x_thE",
    "Source2_y_thE",
    "Source_mu",
    "Source2_mu",
    "lensed_Source_x_thE",
    "lensed_Source_y_thE",
    "lensed_Source2_x_thE",
    "lensed_Source2_y_thE",
]
d = pf.read_row_group(rg, columns=cols, use_threads=False).to_pandas().sort_values("Simulation_time")
d = d.iloc[np.linspace(0, len(d) - 1, 32, dtype=int)]
d.to_parquet(name + "_binary_source_sample.parquet", index=False)
t = ZERO_MJD + d.Simulation_time.to_numpy()
obs = roman_observer(ZERO_MJD + r.tref, *parallax_ecliptic_position(r.galactic_l, r.galactic_b))
m, o, q = make_binary_source_model(r, obs)
a, b = source_offsets(m, o, q, t)
saved = np.column_stack((d.Source2_x_thE - d.Source_x_thE, d.Source2_y_thE - d.Source_y_thE))
error = b - a - saved
mag, cent = evaluate_components(m, o, q, r.Source2_rho, t)
truth = np.column_stack((d.Source_mu, d.Source2_mu))
ct = np.stack(
    (
        np.column_stack((d.lensed_Source_x_thE, d.lensed_Source_y_thE)),
        np.column_stack((d.lensed_Source2_x_thE, d.lensed_Source2_y_thE)),
    ),
    axis=1,
)
out = {
    "name": name,
    "epochs": len(t),
    "source_separation_max_error_thetaE": float(np.linalg.norm(error, axis=1).max()),
    "component_magnification_max_errors": np.max(abs(mag - truth), axis=0).tolist(),
    "component_centroid_max_errors_mas": (r.thetaE * np.max(np.linalg.norm(cent - ct, axis=2), axis=0)).tolist(),
    "note": "32 selected saved epochs; explicit per-epoch VBM BinaryMag2, not high-level VBM validation",
}
print(json.dumps(out, indent=2))
open(name + "_binary_source_control.json", "w").write(json.dumps(out, indent=2) + "\n")
