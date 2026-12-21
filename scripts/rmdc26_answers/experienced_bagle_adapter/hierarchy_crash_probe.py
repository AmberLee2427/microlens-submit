"""Isolated replay of a partial event's backend calls; reports the last attempted input."""

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
import VBMicrolensing
from catalog_render import ROOT
from hierarchy_epoch_control import predict

ap = argparse.ArgumentParser()
ap.add_argument("name")
ap.add_argument("--start", type=int, required=True)
ap.add_argument("--end", type=int, required=True)
a = ap.parse_args()
r = pd.read_parquet(ROOT / "truth_export/RMDC26_Experienced_Gulls_truth.parquet").set_index("name").loc[a.name]
d = (
    pd.read_parquet("hierarchy_catalog_cache/" + a.name + ".parquet")
    .sort_values("Simulation_time")
    .reset_index(drop=True)
)
d = d.iloc[a.start : a.end]
lens, src, _ = predict(r, d.Simulation_time.to_numpy())
n = int(r.NLens)
ns = int(r.NSource)
q = np.array([1.0] + [r[f"Planet_{i}_q"] for i in range(n - 1)])
bands = {"F146": "W146", "F087": "Z087", "F213": "K213"}
v = VBMicrolensing.VBMicrolensing()
v.SetMethod(VBMicrolensing.VBMicrolensing.Method.Nopoly)
v.Tol = 1e-4
v.RelTol = 1e-6
v.a1 = 0
v.astrometry = True
for k, (_, x) in enumerate(d.iterrows()):
    for j in range(ns):
        suf = "" if j == 0 else "2"
        rho = float(r.rho if j == 0 else r.Source2_rho)
        dist = np.linalg.norm(lens[k] - src[k, j], axis=1) / np.sqrt(q)
        i = int(np.argmin(dist))
        multi = dist[i] < 10 and r[f"Source{suf}_{bands[x.filt]}"] < 40
        if multi:
            v.SetLensGeometry(np.column_stack((lens[k], q)).ravel().tolist())
        Path("hierarchy_catalog_results", a.name + "_crash_probe.json").write_text(
            json.dumps(
                {
                    "index": a.start + k,
                    "time": float(x.Simulation_time),
                    "filter": x.filt,
                    "source": j + 1,
                    "routine": "MultiMag2" if multi else "ESPLMag2",
                    "lens": lens[k].tolist(),
                    "source_position": src[k, j].tolist(),
                    "rho": rho,
                    "q": q.tolist(),
                },
                indent=2,
            )
            + "\n"
        )
        if multi:
            v.MultiMag2(*src[k, j], rho)
        else:
            v.ESPLMag2(float(dist[i]), rho / np.sqrt(q[i]))
print("finished", a.name, a.start, a.end, flush=True)
