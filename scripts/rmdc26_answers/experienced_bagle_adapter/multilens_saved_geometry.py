"""Sample native saved geometry with VBM's general lens API, not an adapter test."""

import argparse
import hashlib
import inspect
import json
import time
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.parquet as pq
import VBMicrolensing
from catalog_render import FILE, ROOT, SIZE, RangeFile
from gdrive.auth import connect

COLS = [
    "name",
    "Simulation_time",
    "filt",
    "Source_x_thE",
    "Source_y_thE",
    "Source_mu",
    "Source2_x_thE",
    "Source2_y_thE",
    "Source2_mu",
] + [f"lens{i}_{axis}_thE" for i in range(4) for axis in ("x", "y")]


def evaluate(row, df, all_epochs=False):
    # The native fallback tests unnormalized mass ratios, matching the inspected source.
    n = int(row.NLens)
    ns = int(row.NSource)
    q = np.array([1.0] + [row[f"Planet_{i}_q"] for i in range(n - 1)], float)
    if not np.isfinite(q).all() or (q <= 0).any():
        raise ValueError("missing native lens mass ratios")
    k = (
        np.arange(len(df))
        if all_epochs
        else np.unique(np.r_[np.linspace(0, len(df) - 1, 7, dtype=int), np.nanargmax(df.Source_mu.to_numpy())])
    )
    d = df.iloc[k]
    eng = VBMicrolensing.VBMicrolensing()
    eng.SetMethod(VBMicrolensing.VBMicrolensing.Method.Nopoly)
    eng.Tol = 1e-4
    eng.RelTol = 1e-6
    eng.a1 = 0.0
    records = []
    for _, x in d.iterrows():
        lens = np.array([[x[f"lens{i}_x_thE"], x[f"lens{i}_y_thE"]] for i in range(n)])
        eng.SetLensGeometry(np.column_stack((lens, q)).ravel().tolist())
        for j in range(ns):
            suffix = "" if j == 0 else "2"
            source = np.array([x[f"Source{suffix}_x_thE"], x[f"Source{suffix}_y_thE"]])
            rho = float(row.rho if j == 0 else row.Source2_rho)
            dist = np.linalg.norm(lens - source, axis=1) / np.sqrt(q)
            imin = np.argmin(dist)
            filt = {"F146": "W146", "F087": "Z087", "F213": "K213"}[x.filt]
            mag = row[f"Source{suffix}_{filt}"]
            if dist[imin] < 10 and mag < 40:
                value = eng.MultiMag2(*source, rho)
                method = "MultiMag2"
            else:
                value = eng.ESPLMag2(float(dist[imin]), rho / np.sqrt(q[imin]))
                method = "ESPLMag2"
            truth = x[f"Source{suffix}_mu"]
            records.append(
                {
                    "time": float(x.Simulation_time),
                    "source": j + 1,
                    "method": method,
                    "magnification": float(value),
                    "saved_magnification": float(truth),
                    "difference": float(value - truth),
                }
            )
    return records


def evaluate_full(row, df):
    """Evaluate every source/epoch; avoid setting unused lens geometry in fallback."""
    n = int(row.NLens)
    ns = int(row.NSource)
    q = np.array([1.0] + [row[f"Planet_{i}_q"] for i in range(n - 1)], float)
    if not np.isfinite(q).all() or (q <= 0).any():
        raise ValueError("missing lens mass ratios")
    lens = np.stack([df[[f"lens{i}_x_thE", f"lens{i}_y_thE"]].to_numpy() for i in range(n)], axis=1)
    eng = VBMicrolensing.VBMicrolensing()
    eng.SetMethod(VBMicrolensing.VBMicrolensing.Method.Nopoly)
    eng.Tol = 1e-4
    eng.RelTol = 1e-6
    eng.a1 = 0.0
    total = valid = 0
    worst = None
    for j in range(ns):
        suffix = "" if j == 0 else "2"
        src = df[[f"Source{suffix}_x_thE", f"Source{suffix}_y_thE"]].to_numpy()
        rho = float(row.rho if j == 0 else row.Source2_rho)
        dist = np.linalg.norm(lens - src[:, None, :], axis=2) / np.sqrt(q)
        ix = np.argmin(dist, axis=1)
        u = dist[np.arange(len(df)), ix]
        filters = df.filt.to_numpy()
        mag = np.array([row[f"Source{suffix}_{f}"] for f in ("W146", "Z087", "K213")])
        codes = pd.Series(filters).map({"F146": 0, "F087": 1, "F213": 2}).to_numpy()
        if not np.isfinite(codes).all():
            raise ValueError("unknown filter")
        use_multi = (u < 10) & (mag[codes.astype(int)] < 40)
        pred = np.empty(len(df))
        for i in np.flatnonzero(~use_multi):
            pred[i] = eng.ESPLMag2(float(u[i]), rho / np.sqrt(q[ix[i]]))
        for i in np.flatnonzero(use_multi):
            eng.SetLensGeometry(np.column_stack((lens[i], q)).ravel().tolist())
            pred[i] = eng.MultiMag2(*src[i], rho)
        truth = df[f"Source{suffix}_mu"].to_numpy()
        delta = pred - truth
        good = np.isfinite(delta)
        total += len(df)
        valid += int(good.sum())
        if good.any():
            k = np.flatnonzero(good)[np.argmax(abs(delta[good]))]
            candidate = {
                "time": float(df.Simulation_time.iloc[k]),
                "source": j + 1,
                "method": "MultiMag2" if use_multi[k] else "ESPLMag2",
                "magnification": float(pred[k]),
                "saved_magnification": float(truth[k]),
                "difference": float(delta[k]),
            }
            if worst is None or abs(candidate["difference"]) > abs(worst["difference"]):
                worst = candidate
    return {"component_evaluations": total, "valid": valid, "invalid": total - valid, "worst": worst}


LEGACY_FINGERPRINT = "788cce1f876cdb4e22f4730b75b1b49843e545473a249d07e6fd6a6c53c8b15d"
FINGERPRINT = hashlib.sha256(
    (repr(COLS) + inspect.getsource(evaluate) + inspect.getsource(evaluate_full)).encode()
).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=1)
    ap.add_argument("--name")
    ap.add_argument("--all-epochs", action="store_true")
    args = ap.parse_args()
    rows = pd.read_parquet(ROOT / "truth_export/RMDC26_Experienced_Gulls_truth.parquet").set_index("name")
    rows = rows[rows.NLens > 2]
    service, _ = connect()
    f = RangeFile(service)
    pf = pq.ParquetFile(f)
    idx = pf.schema_arrow.names.index("name")
    mapping = {}
    for i in range(pf.num_row_groups):
        st = pf.metadata.row_group(i).column(idx).statistics
        if not st or not st.has_min_max or st.min != st.max or st.min in mapping:
            raise ValueError("invalid row group identity")
        mapping[st.min] = i
    outdir = Path("multilens_saved_geometry_full_results" if args.all_epochs else "multilens_saved_geometry_results")
    outdir.mkdir(exist_ok=True)
    count = 0
    for name, r in rows.sort_index().iterrows():
        if args.name and args.name != name:
            continue
        path = outdir / (name + ".json")
        if path.exists():
            previous = json.loads(path.read_text())
            if (
                previous.get("status") in ("sampled", "full_saved_geometry")
                and previous.get("implementation_sha256", LEGACY_FINGERPRINT) == FINGERPRINT
            ):
                continue
            archive = outdir / "previous_implementations"
            archive.mkdir(exist_ok=True)
            path.replace(archive / (name + "." + previous.get("implementation_sha256", "legacy") + ".json"))
        start = time.monotonic()
        result = {
            "name": name,
            "implementation_sha256": FINGERPRINT,
            "diagnostic": ("all epochs" if args.all_epochs else "sampled epochs")
            + " using saved source and lens coordinates directly in VBM; not BAGLE validation",
            "file_id": FILE,
            "remote_size": SIZE,
            "row_group": mapping[name],
        }
        try:
            f.prefetch(pf.metadata.row_group(mapping[name]))
            d = (
                pf.read_row_group(mapping[name], columns=COLS, use_threads=False)
                .to_pandas()
                .sort_values("Simulation_time")
            )
            f.cache = None
            if not len(d) or not (d.name == name).all():
                raise ValueError("row group identity mismatch")
            result["total_epochs"] = len(d)
            if args.all_epochs:
                result.update(evaluate_full(r, d))
                result["status"] = "full_saved_geometry"
            else:
                result["samples"] = evaluate(r, d)
                result["status"] = "sampled"
        except Exception as e:
            result.update(status="error", reason=f"{type(e).__name__}: {e}")
        result["seconds"] = time.monotonic() - start
        path.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n")
        print(name, result["status"], result.get("reason", ""), flush=True)
        count += 1
        if result["status"] == "error" or args.limit and count >= args.limit:
            break


if __name__ == "__main__":
    main()
