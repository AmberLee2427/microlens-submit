"""Saved-coordinate and method diagnostics for an event's centroid worst epoch."""

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import VBMicrolensing
from catalog_render import ROOT
from hierarchy_epoch_control import predict

name = sys.argv[1]
r = pd.read_parquet(ROOT / "truth_export/RMDC26_Experienced_Gulls_truth.parquet").set_index("name").loc[name]
d = (
    pd.read_parquet("hierarchy_catalog_cache/" + name + ".parquet")
    .sort_values("Simulation_time")
    .reset_index(drop=True)
)
res = json.loads(Path("hierarchy_catalog_results", name + ".json").read_text())
t = res["centroid_vector_mas"]["worst_time"]
x = d.iloc[np.argmin(abs(d.Simulation_time.to_numpy() - t))]
n = int(r.NLens)
ns = int(r.NSource)
q = np.array([1.0] + [r[f"Planet_{i}_q"] for i in range(n - 1)])
lens, src, _ = predict(r, [t])
savedlens = np.array([[x[f"lens{i}_x_thE"], x[f"lens{i}_y_thE"]] for i in range(n)])
band, b = {"F146": ("W146", 0), "F087": ("Z087", 1), "F213": ("K213", 2)}[x.filt]
w = np.array([r[f"Obs_{b}_fs" + ("2" if j else "")] for j in range(ns)])
suffixes = ["", "2"][:ns]
tm = np.array([x[f"Source{s}_mu"] for s in suffixes])
tc = np.array([[x[f"lensed_Source{s}_x_thE"], x[f"lensed_Source{s}_y_thE"]] for s in suffixes])
truth = np.sum(tc * (w * tm)[:, None], axis=0) / np.sum(w * tm)
records = []
for geometry, ls in [("parameter", lens[0]), ("saved", savedlens)]:
    for method in ("Nopoly", "Singlepoly", "Multipoly"):
        mags = []
        cent = []
        routines = []
        for j, s in enumerate(suffixes):
            ss = src[0, j] if geometry == "parameter" else np.array([x[f"Source{s}_x_thE"], x[f"Source{s}_y_thE"]])
            rho = float(r.rho if not j else r.Source2_rho)
            dist = np.linalg.norm(ls - ss, axis=1) / np.sqrt(q)
            i = int(np.argmin(dist))
            v = VBMicrolensing.VBMicrolensing()
            v.SetMethod(getattr(VBMicrolensing.VBMicrolensing.Method, method))
            v.Tol = 1e-4
            v.RelTol = 1e-6
            v.a1 = 0
            v.astrometry = True
            if dist[i] < 10 and r[f"Source{s}_{band}"] < 40:
                v.SetLensGeometry(np.column_stack((ls, q)).ravel().tolist())
                mag = v.MultiMag2(*ss, rho)
                c = np.array([v.astrox1, v.astrox2])
                routine = "MultiMag2"
            else:
                mag = v.ESPLMag2(float(dist[i]), rho / np.sqrt(q[i]))
                delta = ss - ls[i]
                c = ls[i] + v.astrox1 * np.sqrt(q[i]) * delta / np.linalg.norm(delta)
                routine = "ESPLMag2"
            mags.append(mag)
            cent.append(c)
            routines.append(routine)
        mags = np.array(mags)
        cent = np.array(cent)
        model = np.sum(cent * (w * mags)[:, None], axis=0) / np.sum(w * mags)
        records.append(
            {
                "geometry": geometry,
                "method": method,
                "routines": routines,
                "magnifications": mags.tolist(),
                "saved_magnifications": tm.tolist(),
                "centroid_mas": (model * r.thetaE).tolist(),
                "saved_centroid_mas": (truth * r.thetaE).tolist(),
                "vector_difference_mas": float(np.linalg.norm(model - truth) * r.thetaE),
            }
        )
Path("hierarchy_catalog_results", name + "_centroid_control.json").write_text(
    json.dumps({"name": name, "time": t, "filter": x.filt, "records": records}, indent=2) + "\n"
)
print(json.dumps(records, indent=2))
