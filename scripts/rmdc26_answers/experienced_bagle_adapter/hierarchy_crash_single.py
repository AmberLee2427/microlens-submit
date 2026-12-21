"""Try one recorded crash-probe input in a fresh VBM process."""

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
import VBMicrolensing

ap = argparse.ArgumentParser()
ap.add_argument("name")
ap.add_argument("--method", required=True)
ap.add_argument("--geometry", choices=["parameter", "saved"], required=True)
a = ap.parse_args()
d = json.loads(Path("hierarchy_catalog_results", a.name + "_crash_probe.json").read_text())
ls = np.array(d["lens"])
ss = np.array(d["source_position"])
q = np.array(d["q"])
rho = d["rho"]
if a.geometry == "saved":
    x = (
        pd.read_parquet("hierarchy_catalog_cache/" + a.name + ".parquet")
        .sort_values("Simulation_time")
        .iloc[d["index"]]
    )
    ls = np.array([[x[f"lens{i}_x_thE"], x[f"lens{i}_y_thE"]] for i in range(len(q))])
    suf = "" if d["source"] == 1 else "2"
    ss = np.array([x[f"Source{suf}_x_thE"], x[f"Source{suf}_y_thE"]])
v = VBMicrolensing.VBMicrolensing()
v.SetMethod(getattr(VBMicrolensing.VBMicrolensing.Method, a.method))
v.Tol = 1e-4
v.RelTol = 1e-6
v.a1 = 0
v.astrometry = True
v.SetLensGeometry(np.column_stack((ls, q)).ravel().tolist())
mag = v.MultiMag2(*ss, rho)
print(
    json.dumps({"method": a.method, "geometry": a.geometry, "magnification": mag, "centroid": [v.astrox1, v.astrox2]}),
    flush=True,
)
