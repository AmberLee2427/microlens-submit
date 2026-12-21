"""Write cases.json and cases_1267_scan.json from the cached catalog rows.
Run from the parent directory: python vbm_issue/extract_cases.py"""

import json
from pathlib import Path

import numpy as np
import pandas as pd
from catalog_render import ROOT
from hierarchy_epoch_control import predict

truth = pd.read_parquet(ROOT / "truth_export/RMDC26_Experienced_Gulls_truth.parquet").set_index("name")
cases = []
for n in ["RMDC26_000667", "RMDC26_000901", "RMDC26_001587", "RMDC26_001954"]:
    d = json.loads(Path("hierarchy_catalog_results", n + "_crash_probe.json").read_text())
    x = pd.read_parquet("hierarchy_catalog_cache/" + n + ".parquet").sort_values("Simulation_time").iloc[d["index"]]
    assert abs(x.Simulation_time - d["time"]) < 1e-9
    suf = "" if d["source"] == 1 else "2"
    base = dict(
        event=n, sim_day=d["time"], filter=d["filter"], source=d["source"], call="MultiMag2", q=d["q"], rho=d["rho"]
    )
    cases.append(
        dict(base, id=n[-4:] + "_param", geometry="parameter-derived", lens=d["lens"], source_xy=d["source_position"])
    )
    cases.append(
        dict(
            base,
            id=n[-4:] + "_saved",
            geometry="saved Gulls",
            lens=[[float(x[f"lens{i}_x_thE"]), float(x[f"lens{i}_y_thE"])] for i in range(len(d["q"]))],
            source_xy=[float(x[f"Source{suf}_x_thE"]), float(x[f"Source{suf}_y_thE"])],
        )
    )
n = "RMDC26_001267"
row = truth.loc[n]
q = [1.0] + [float(row[f"Planet_{i}_q"]) for i in range(int(row.NLens) - 1)]
for t in [1323.161473843513, 1323.159973843513, 1323.096973843513]:
    L, S, _ = predict(row, [t])
    cases.append(
        dict(
            id=f"1267_{t:.6f}",
            event=n,
            sim_day=t,
            filter="F146",
            source=1,
            call="MultiMag2",
            q=q,
            rho=float(row.rho),
            geometry="parameter-derived",
            lens=L[0].tolist(),
            source_xy=S[0, 0].tolist(),
            thetaE_mas=float(row.thetaE),
        )
    )
Path("vbm_issue/cases.json").write_text(json.dumps(cases, indent=1) + "\n")
ts = np.linspace(1323.150, 1323.172, 441)
L, S, _ = predict(row, ts)
Path("vbm_issue/cases_1267_scan.json").write_text(
    json.dumps(
        [
            dict(
                id=f"{t:.7f}", sim_day=float(t), q=q, rho=float(row.rho), lens=L[k].tolist(), source_xy=S[k, 0].tolist()
            )
            for k, t in enumerate(ts)
        ]
    )
    + "\n"
)
