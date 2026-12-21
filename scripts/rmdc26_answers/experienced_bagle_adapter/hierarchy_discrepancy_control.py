"""Same-epoch geometry and VBM-method controls; never used as predictions."""

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
import VBMicrolensing
from catalog_render import ROOT
from hierarchy_epoch_control import predict


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("name")
    a = ap.parse_args()
    r = pd.read_parquet(ROOT / "truth_export/RMDC26_Experienced_Gulls_truth.parquet").set_index("name").loc[a.name]
    d = (
        pd.read_parquet(Path("hierarchy_catalog_cache") / (a.name + ".parquet"))
        .sort_values("Simulation_time")
        .reset_index(drop=True)
    )
    result = json.loads((Path("hierarchy_catalog_results") / (a.name + ".json")).read_text())
    times = sorted(
        set(
            result[k]["worst_time"]
            for k in ("magnification", "fractional_flux_ppm", "flux_sigma_original", "centroid_vector_mas")
            if result[k]["worst_time"] is not None
        )
    )
    n = int(r.NLens)
    ns = int(r.NSource)
    q = np.array([1.0] + [r[f"Planet_{i}_q"] for i in range(n - 1)])
    records = []
    for t in times:
        x = d.iloc[np.argmin(abs(d.Simulation_time.to_numpy() - t))]
        lens, src, _ = predict(r, [t])
        savedlens = np.array([[x[f"lens{i}_x_thE"], x[f"lens{i}_y_thE"]] for i in range(n)])
        filt = {"F146": "W146", "F087": "Z087", "F213": "K213"}[x.filt]
        for j in range(ns):
            suff = "" if j == 0 else "2"
            savedsrc = np.array([x[f"Source{suff}_x_thE"], x[f"Source{suff}_y_thE"]])
            rho = float(r.rho if j == 0 else r.Source2_rho)
            for label, ls, ss in [("parameter", lens[0], src[0, j]), ("saved", savedlens, savedsrc)]:
                dist = np.linalg.norm(ls - ss, axis=1) / np.sqrt(q)
                idx = int(np.argmin(dist))
                multi = dist[idx] < 10 and r[f"Source{suff}_{filt}"] < 40
                for method in ("Nopoly", "Singlepoly", "Multipoly"):
                    v = VBMicrolensing.VBMicrolensing()
                    v.SetMethod(getattr(VBMicrolensing.VBMicrolensing.Method, method))
                    v.Tol = 1e-4
                    v.RelTol = 1e-6
                    v.a1 = 0
                    v.astrometry = True
                    if multi:
                        v.SetLensGeometry(np.column_stack((ls, q)).ravel().tolist())
                        mag = v.MultiMag2(*ss, rho)
                    else:
                        mag = v.ESPLMag2(float(dist[idx]), rho / np.sqrt(q[idx]))
                    records.append(
                        {
                            "time": float(t),
                            "filter": str(x.filt),
                            "source": j + 1,
                            "geometry": label,
                            "method": method,
                            "routine": "MultiMag2" if multi else "ESPLMag2",
                            "magnification": float(mag),
                            "saved_magnification": float(x[f"Source{suff}_mu"]),
                        }
                    )
    out = {
        "name": a.name,
        "purpose": "Same-input method controls and saved-coordinate diagnostic; saved positions are not prediction inputs.",
        "records": records,
    }
    Path("hierarchy_catalog_results", a.name + "_control.json").write_text(
        json.dumps(out, indent=2, allow_nan=False) + "\n"
    )


if __name__ == "__main__":
    main()
