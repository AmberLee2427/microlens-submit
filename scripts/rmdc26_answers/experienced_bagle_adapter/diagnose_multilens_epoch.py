"""Re-evaluate the worst saved-geometry epoch with fresh VBM engines."""

import json
import sys

import numpy as np
import pandas as pd
import pyarrow.parquet as pq
import VBMicrolensing
from catalog_render import ROOT, RangeFile
from gdrive.auth import connect
from multilens_saved_geometry import COLS, evaluate

name = sys.argv[1] if len(sys.argv) > 1 else "RMDC26_000243"
checkpoint = json.load(open("multilens_saved_geometry_full_results/" + name + ".json"))
worst = checkpoint["worst"]
row = pd.read_parquet(ROOT / "truth_export/RMDC26_Experienced_Gulls_truth.parquet").set_index("name").loc[name]
service, _ = connect()
f = RangeFile(service)
pf = pq.ParquetFile(f)
rg = checkpoint["row_group"]
f.prefetch(pf.metadata.row_group(rg))
df = pf.read_row_group(rg, columns=COLS, use_threads=False).to_pandas()
d = df[df.Simulation_time == worst["time"]].iloc[:1]
if len(d) != 1:
    raise ValueError("worst epoch not found")
trials = [evaluate(row, d) for _ in range(3)]
x = d.iloc[0]
n = int(row.NLens)
q = np.array([1.0] + [row[f"Planet_{i}_q"] for i in range(n - 1)], float)
lens = np.array([[x[f"lens{i}_x_thE"], x[f"lens{i}_y_thE"]] for i in range(n)])
source = np.array([x.Source_x_thE, x.Source_y_thE])
methods = {}
for method in ("Nopoly", "Singlepoly", "Multipoly"):
    eng = VBMicrolensing.VBMicrolensing()
    eng.SetMethod(getattr(VBMicrolensing.VBMicrolensing.Method, method))
    eng.Tol = 1e-4
    eng.RelTol = 1e-6
    eng.a1 = 0.0
    eng.SetLensGeometry(np.column_stack((lens, q)).ravel().tolist())
    methods[method] = float(eng.MultiMag2(*source, float(row.rho)))
out = {
    "lens_positions_thetaE": lens.tolist(),
    "unnormalized_mass_ratios": q.tolist(),
    "source_position_thetaE": source.tolist(),
    "source_radius_thetaE": float(row.rho),
    "fresh_engine_methods": methods,
    "name": name,
    "full_pass_worst": worst,
    "fresh_engine_trials": trials,
    "note": "Saved geometry, single epoch, three fresh engines; not an adapter validation.",
}
print(json.dumps(out, indent=2, allow_nan=False))
open(name + "_multilens_epoch_control.json", "w").write(json.dumps(out, indent=2, allow_nan=False) + "\n")
