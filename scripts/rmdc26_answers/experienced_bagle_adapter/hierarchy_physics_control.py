"""Sample parameter-derived multi-lens photometry and source-only centroid."""

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.parquet as pq
import VBMicrolensing
from catalog_render import FILE, ROOT, SIZE, RangeFile
from gdrive.auth import connect
from hierarchy_epoch_control import predict

COLS = [
    "name",
    "Simulation_time",
    "filt",
    "true_relative_flux",
    "measured_relative_flux_error",
    "Source_mu",
    "Source2_mu",
    "lensed_Source_x_thE",
    "lensed_Source_y_thE",
    "lensed_Source2_x_thE",
    "lensed_Source2_y_thE",
]
FP = hashlib.sha256(
    b"".join(
        Path(p).read_bytes()
        for p in ("hierarchy_physics_control.py", "hierarchy_epoch_control.py", "hierarchy.py", "moving.py")
    )
).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--name", required=True)
    args = ap.parse_args()
    r = pd.read_parquet(ROOT / "truth_export/RMDC26_Experienced_Gulls_truth.parquet").set_index("name").loc[args.name]
    service, _ = connect()
    f = RangeFile(service)
    pf = pq.ParquetFile(f)
    idx = pf.schema_arrow.names.index("name")
    matches = [
        i
        for i in range(pf.num_row_groups)
        if (s := pf.metadata.row_group(i).column(idx).statistics) and s.has_min_max and s.min == s.max == args.name
    ]
    if len(matches) != 1:
        raise ValueError("row group identity mismatch")
    f.prefetch(pf.metadata.row_group(matches[0]))
    d = pf.read_row_group(matches[0], columns=COLS, use_threads=False).to_pandas().sort_values("Simulation_time")
    f.cache = None
    if not (d.name == args.name).all():
        raise ValueError("row identity mismatch")
    ix = np.unique(
        np.r_[
            np.linspace(0, len(d) - 1, 15, dtype=int),
            np.nanargmax(d.Source_mu.to_numpy()),
            np.argmin(abs(d.Simulation_time.to_numpy() - r.tref)),
        ]
    )
    d = d.iloc[ix]
    lens, src, info = predict(r, d.Simulation_time.to_numpy())
    n = int(r.NLens)
    ns = int(r.NSource)
    q = np.array([1] + [r[f"Planet_{i}_q"] for i in range(n - 1)])
    records = []
    for k, (_, x) in enumerate(d.iterrows()):
        band = {"F146": ("W146", 0), "F087": ("Z087", 1), "F213": ("K213", 2)}[x.filt]
        mags = []
        cent = []
        methods = []
        for j in range(ns):
            suff = "" if j == 0 else "2"
            rho = float(r.rho if not j else r.Source2_rho)
            v = VBMicrolensing.VBMicrolensing()
            v.SetMethod(VBMicrolensing.VBMicrolensing.Method.Nopoly)
            v.Tol = 1e-4
            v.RelTol = 1e-6
            v.a1 = 0
            v.astrometry = True
            dist = np.linalg.norm(lens[k] - src[k, j], axis=1) / np.sqrt(q)
            i = int(np.argmin(dist))
            v.SetLensGeometry(np.column_stack((lens[k], q)).ravel().tolist())
            if dist[i] < 10 and r[f"Source{suff}_{band[0]}"] < 40:
                mag = v.MultiMag2(*src[k, j], rho)
                c = np.array([v.astrox1, v.astrox2])
                method = "MultiMag2"
            else:
                mag = v.ESPLMag2(dist[i], rho / np.sqrt(q[i]))
                delta = src[k, j] - lens[k, i]
                c = lens[k, i] + v.astrox1 * np.sqrt(q[i]) * delta / np.linalg.norm(delta)
                method = "ESPLMag2"
            mags.append(float(mag))
            cent.append(c)
            methods.append(method)
        weights = np.array([r[f"Obs_{band[1]}_fs"]] + ([r[f"Obs_{band[1]}_fs2"]] if ns == 2 else []))
        mags = np.array(mags)
        flux = 1 + np.sum(weights * (mags - 1))
        c = np.sum(np.array(cent) * (weights * mags)[:, None], axis=0) / np.sum(weights * mags)
        truthc = np.array(
            [[x[f"lensed_Source{s}_x_thE"], x[f"lensed_Source{s}_y_thE"]] for s in (["", "2"] if ns == 2 else [""])]
        )
        truthm = np.array([x.Source_mu] + ([x.Source2_mu] if ns == 2 else []))
        ct = np.sum(truthc * (weights * truthm)[:, None], axis=0) / np.sum(weights * truthm)
        records.append(
            {
                "simulation_day": float(x.Simulation_time),
                "filter": x.filt,
                "methods": methods,
                "magnifications": mags.tolist(),
                "saved_magnifications": truthm.tolist(),
                "flux_fractional_ppm": float((flux / x.true_relative_flux - 1) * 1e6),
                "flux_saved_error_units": float((flux - x.true_relative_flux) / x.measured_relative_flux_error),
                "centroid_vector_mas": float(np.linalg.norm(c - ct) * r.thetaE),
                "finite": bool(np.isfinite(mags).all() and (mags > 0).all() and np.isfinite(c).all()),
            }
        )
    out = {
        "name": args.name,
        "implementation_sha256": FP,
        "row_group": matches[0],
        "file_id": FILE,
        "remote_size": SIZE,
        "coverage": "sampled independent geometry with VBM low-level Nopoly; not stock BAGLE high-level model",
        "settings": "Tol=1e-4, RelTol=1e-6, a1=0, fresh engine per source and epoch; MultiMag2 versus ESPLMag2 uses inspected source criterion",
        "records": records,
        "hierarchy": info,
    }
    Path("hierarchy_physics_" + args.name + ".json").write_text(json.dumps(out, indent=2, allow_nan=False) + "\n")
    print(
        args.name,
        "samples",
        len(records),
        "max ppm",
        max(abs(x["flux_fractional_ppm"]) for x in records),
        "max error units",
        max(abs(x["flux_saved_error_units"]) for x in records),
        "max centroid mas",
        max(x["centroid_vector_mas"] for x in records),
        "invalid",
        sum(not x["finite"] for x in records),
    )


if __name__ == "__main__":
    main()
