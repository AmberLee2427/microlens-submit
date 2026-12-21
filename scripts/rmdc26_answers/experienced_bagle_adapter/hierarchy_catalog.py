"""Resumable independent general-lens predictions; one isolated worker per event."""

import argparse
import hashlib
import importlib.metadata
import json
import os
import subprocess
import sys
import time
import traceback
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.parquet as pq
import VBMicrolensing
from catalog_render import FILE, ROOT, SIZE, RangeFile, stats
from gdrive.auth import connect
from hierarchy_epoch_control import COLS as GEO
from hierarchy_epoch_control import predict
from hierarchy_physics_control import COLS as PHYS

COLS = list(dict.fromkeys(GEO + PHYS))
OUT = Path("hierarchy_catalog_results")
CACHE = Path("hierarchy_catalog_cache")
FP = hashlib.sha256(
    b"".join(
        Path(p).read_bytes()
        for p in ("hierarchy_catalog.py", "hierarchy_epoch_control.py", "hierarchy.py", "moving.py")
    )
).hexdigest()


def save(p, obj):
    t = p.with_suffix(".tmp")
    t.write_text(json.dumps(obj, indent=2, allow_nan=False) + "\n")
    os.replace(t, p)


def backend_fingerprint(backend):
    if backend == "gulls":
        from native_multilens import source_hash

        version = source_hash() + hashlib.sha256(Path("native_multilens.py").read_bytes()).hexdigest()
    else:
        version = importlib.metadata.version("VBMicrolensing")
    return hashlib.sha256((FP + backend + version).encode()).hexdigest()


def worker(name, chunk, epoch_diagnostics=False, backend="installed"):
    row = pd.read_parquet(ROOT / "truth_export/RMDC26_Experienced_Gulls_truth.parquet").set_index("name").loc[name]
    d = pd.read_parquet(CACHE / (name + ".parquet")).sort_values("Simulation_time").reset_index(drop=True)
    n = int(row.NLens)
    ns = int(row.NSource)
    lens, src, info = predict(row, d.Simulation_time.to_numpy())
    tl = np.stack([d[[f"lens{i}_x_thE", f"lens{i}_y_thE"]].to_numpy() for i in range(n)], axis=1)
    ts = np.stack(
        [d[[f"Source{s}_x_thE", f"Source{s}_y_thE"]].to_numpy() for s in (["", "2"] if ns == 2 else [""])], axis=1
    )
    times = d.Simulation_time.to_numpy()
    filt = d.filt.to_numpy()
    codes = pd.Series(filt).map({"F146": 0, "F087": 1, "F213": 2}).to_numpy()
    q = np.array([1.0] + [row[f"Planet_{i}_q"] for i in range(n - 1)])
    bands = ["W146", "Z087", "K213"]
    if not np.isfinite(codes).all() or not np.isfinite(q).all() or np.any(q <= 0):
        raise ValueError("invalid filter or mass ratio")
    codes = codes.astype(int)
    mags = np.full((len(d), ns), np.nan)
    cent = np.full((len(d), ns, 2), np.nan)
    methods = np.zeros((len(d), ns), bool)
    if backend == "gulls":
        from native_multilens import METADATA, GullsVBM, source_hash

        eng = GullsVBM()
        backend_info = json.loads(METADATA.read_text())
        backend_info["backend"] = "custom Gulls VBM"
        backend_hash = source_hash()
    else:
        eng = VBMicrolensing.VBMicrolensing()
        backend_info = {"backend": "installed Python VBM", "version": importlib.metadata.version("VBMicrolensing")}
        backend_hash = backend_info["version"]
    eng.SetMethod(VBMicrolensing.VBMicrolensing.Method.Nopoly)
    eng.Tol = 1e-4
    eng.RelTol = 1e-6
    eng.a1 = 0
    eng.astrometry = True
    out = {
        "name": name,
        "implementation_sha256": FP,
        "file_id": FILE,
        "remote_size": SIZE,
        "coverage": "independent parameter-derived geometry and low-level VBM, all native epochs",
        "hierarchy": info,
        "epochs_total": len(d),
        "epochs_completed": 0,
        "status": "partial",
        "geometry_lens_thE": stats(
            np.linalg.norm(lens - tl, axis=2).max(axis=1),
            times,
            filt,
            np.isfinite(lens).all(axis=(1, 2)) & np.isfinite(tl).all(axis=(1, 2)),
        ),
        "geometry_source_thE": stats(
            np.linalg.norm(src - ts, axis=2).max(axis=1),
            times,
            filt,
            np.isfinite(src).all(axis=(1, 2)) & np.isfinite(ts).all(axis=(1, 2)),
        ),
        "settings": {"method": "Nopoly", "Tol": 1e-4, "RelTol": 1e-6, "a1": 0, "astrometry": True},
    }
    out["backend"] = backend_info
    out["implementation_sha256"] = backend_fingerprint(backend)
    path = OUT / (name + ".json")
    save(path, out)
    for start in range(0, len(d), chunk):
        end = min(start + chunk, len(d))
        for k in range(start, end):
            for j in range(ns):
                suffix = "" if j == 0 else "2"
                rho = float(row.rho if j == 0 else row.Source2_rho)
                dist = np.linalg.norm(lens[k] - src[k, j], axis=1) / np.sqrt(q)
                i = int(np.argmin(dist))
                methods[k, j] = dist[i] < 10 and row[f"Source{suffix}_{bands[codes[k]]}"] < 40
                if methods[k, j]:
                    eng.SetLensGeometry(np.column_stack((lens[k], q)).ravel().tolist())
                    mags[k, j] = eng.MultiMag2(*src[k, j], rho)
                    cent[k, j] = [eng.astrox1, eng.astrox2]
                else:
                    mags[k, j] = eng.ESPLMag2(float(dist[i]), rho / np.sqrt(q[i]))
                    delta = src[k, j] - lens[k, i]
                    cent[k, j] = lens[k, i] + eng.astrox1 * np.sqrt(q[i]) * delta / np.linalg.norm(delta)
        sl = slice(0, end)
        tt = times[sl]
        ff = filt[sl]
        mm = mags[sl]
        cc = cent[sl]
        w = np.stack(
            [np.array([row[f"Obs_{b}_fs" + ("2" if j else "")] for b in codes[sl]]) for j in range(ns)], axis=1
        )
        truthm = np.stack([d[f"Source{s}_mu"].to_numpy()[sl] for s in (["", "2"] if ns == 2 else [""])], axis=1)
        truthc = np.stack(
            [
                d[[f"lensed_Source{s}_x_thE", f"lensed_Source{s}_y_thE"]].to_numpy()[sl]
                for s in (["", "2"] if ns == 2 else [""])
            ],
            axis=1,
        )
        flux = 1 + np.sum(w * (mm - 1), axis=1)
        tf = d.true_relative_flux.to_numpy()[sl]
        err = d.measured_relative_flux_error.to_numpy()[sl]
        with np.errstate(divide="ignore", invalid="ignore", over="ignore"):
            c = np.sum(cc * (w * mm)[:, :, None], axis=1) / np.sum(w * mm, axis=1)[:, None]
            tc = np.sum(truthc * (w * truthm)[:, :, None], axis=1) / np.sum(w * truthm, axis=1)[:, None]
            valid = np.isfinite(mm).all(axis=1) & (mm > 0).all(axis=1)
            cm = np.linalg.norm(c - tc, axis=1) * row.thetaE
            out.update(
                epochs_completed=end,
                invalid_backend_epochs=int((~valid).sum()),
                multi_component_calls=int(methods[sl].sum()),
                magnification=stats(np.max(abs(mm - truthm), axis=1), tt, ff, valid & np.isfinite(truthm).all(axis=1)),
                fractional_flux_ppm=stats((flux / tf - 1) * 1e6, tt, ff, valid & np.isfinite(tf) & (tf > 0)),
                flux_sigma_original=stats((flux - tf) / err, tt, ff, valid & np.isfinite(err) & (err > 0)),
                centroid_vector_mas=stats(cm, tt, ff, valid & np.isfinite(cm)),
            )
            if epoch_diagnostics:
                # This is the previous display cutoff applied to individual epochs. It is
                # not a test of VBM accuracy and does not identify every numerical glitch.
                ppm = (flux / tf - 1) * 1e6
                keep = valid & np.isfinite(ppm) & (np.abs(ppm) <= 1e6) & np.isfinite(tf) & (tf > 0)
                out["epoch_display_cut"] = {
                    "absolute_fractional_flux_ppm_limit": 1e6,
                    "excluded_epochs": int((valid & np.isfinite(ppm) & (np.abs(ppm) > 1e6)).sum()),
                    "note": "Only individual epochs above the display cutoff are omitted from these additional statistics. All outputs remain in the raw statistics and epoch table. This is not a glitch classifier.",
                    "magnification": stats(
                        np.max(abs(mm - truthm), axis=1), tt, ff, keep & np.isfinite(truthm).all(axis=1)
                    ),
                    "fractional_flux_ppm": stats(ppm, tt, ff, keep),
                    "flux_sigma_original": stats((flux - tf) / err, tt, ff, keep & np.isfinite(err) & (err > 0)),
                    "centroid_vector_mas": stats(cm, tt, ff, keep & np.isfinite(cm)),
                }
                table = pd.DataFrame(
                    {
                        "Simulation_time": tt,
                        "filt": ff,
                        "fractional_flux_ppm": ppm,
                        "flux_sigma_original": (flux - tf) / err,
                        "magnification_difference": np.max(abs(mm - truthm), axis=1),
                        "centroid_vector_mas": cm,
                        "finite_positive_magnification": valid,
                        "included_in_additional_statistics": keep,
                        "predicted_flux": flux,
                        "centroid_x_thE": c[:, 0],
                        "centroid_y_thE": c[:, 1],
                        **{f"magnification_source{j+1}": mm[:, j] for j in range(ns)},
                    }
                )
                epoch_path = OUT / (name + "_epochs.parquet")
                epoch_tmp = epoch_path.with_suffix(".tmp")
                table.to_parquet(epoch_tmp, index=False)
                os.replace(epoch_tmp, epoch_path)
        save(path, out)
    out["status"] = "completed"
    save(path, out)


def main():
    global OUT
    ap = argparse.ArgumentParser()
    ap.add_argument("--worker")
    ap.add_argument("--name", action="append")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--timeout", type=int, default=600)
    ap.add_argument("--chunk", type=int, default=1000)
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--output", type=Path)
    ap.add_argument("--epoch-diagnostics", action="store_true")
    ap.add_argument("--backend", choices=["gulls", "installed"], default="installed")
    a = ap.parse_args()
    OUT = a.output or (Path("hierarchy_gulls_catalog_results") if a.backend == "gulls" else OUT)
    OUT.mkdir(exist_ok=True)
    CACHE.mkdir(exist_ok=True)
    if a.worker:
        worker(a.worker, a.chunk, a.epoch_diagnostics, a.backend)
        return
    expected = backend_fingerprint(a.backend)
    rows = pd.read_parquet(ROOT / "truth_export/RMDC26_Experienced_Gulls_truth.parquet").set_index("name")
    rows = rows[rows.NLens > 2].sort_index()
    if a.name:
        rows = rows.loc[a.name]
    service, _ = connect()
    f = RangeFile(service)
    pf = pq.ParquetFile(f)
    idx = pf.schema_arrow.names.index("name")
    mapping = {}
    for i in range(pf.num_row_groups):
        s = pf.metadata.row_group(i).column(idx).statistics
        if not s or not s.has_min_max or s.min != s.max or s.min in mapping:
            raise ValueError("invalid row group identity")
        mapping[s.min] = i
    allnames = set(pd.read_parquet(ROOT / "truth_export/RMDC26_Experienced_Gulls_truth.parquet", columns=["name"]).name)
    if set(mapping) != allnames:
        raise ValueError("catalog mismatch")
    pending = []
    count = 0

    def finish(item, timed_out=False):
        name, proc, start, errfile = item
        p = OUT / (name + ".json")
        cache = CACHE / (name + ".parquet")
        if timed_out:
            proc.kill()
            proc.wait()
        errfile.close()
        reason = Path(OUT / (name + ".stderr")).read_text()[-3000:]
        if timed_out or proc.returncode:
            state = (
                json.loads(p.read_text())
                if p.exists()
                else {"name": name, "implementation_sha256": expected, "epochs_completed": 0}
            )
            state.update(
                status="timeout" if timed_out else "error",
                reason=(
                    ("worker exceeded " + str(a.timeout) + " seconds")
                    if timed_out
                    else ("worker exit " + str(proc.returncode) + ": " + reason)
                ),
            )
            save(p, state)
        state = json.loads(p.read_text())
        state.update(seconds=time.monotonic() - start, row_group=mapping[name])
        save(p, state)
        if (
            state["status"] == "completed"
            and state["fractional_flux_ppm"]["max_abs"] is not None
            and state["fractional_flux_ppm"]["max_abs"] < 1
            and state["centroid_vector_mas"]["max_abs"] < 0.001
            and state["invalid_backend_epochs"] == 0
        ):
            cache.unlink(missing_ok=True)
        if not reason:
            Path(OUT / (name + ".stderr")).unlink(missing_ok=True)
        print(
            name,
            state["status"],
            state.get("epochs_completed"),
            round(state["seconds"], 1),
            state.get("reason", ""),
            flush=True,
        )

    def reap(block=False):
        while pending:
            for item in pending[:]:
                name, proc, start, errfile = item
                timeout = time.monotonic() - start > a.timeout
                if proc.poll() is not None or timeout:
                    finish(item, timeout and proc.poll() is None)
                    pending.remove(item)
            if not block or len(pending) < a.jobs:
                return
            time.sleep(0.5)

    for name, row in rows.iterrows():
        reap(True)
        p = OUT / (name + ".json")
        cache = CACHE / (name + ".parquet")
        if p.exists():
            prev = json.loads(p.read_text())
            if prev.get("implementation_sha256") == expected and prev.get("status") == "completed":
                continue
            if prev.get("implementation_sha256") != expected:
                archive = OUT / "previous_implementations"
                archive.mkdir(exist_ok=True)
                p.replace(archive / (name + "." + prev.get("implementation_sha256", "unknown") + ".json"))
        start = time.monotonic()
        try:
            if not cache.exists():
                f.prefetch(pf.metadata.row_group(mapping[name]))
                d = pf.read_row_group(mapping[name], columns=COLS, use_threads=False).to_pandas()
                f.cache = None
                if not len(d) or not (d.name == name).all():
                    raise ValueError("row identity mismatch")
                tmp = cache.with_suffix(".tmp")
                d.to_parquet(tmp, index=False)
                os.replace(tmp, cache)
            command = [
                sys.executable,
                __file__,
                "--worker",
                name,
                "--chunk",
                str(a.chunk),
                "--output",
                str(OUT),
                "--backend",
                a.backend,
            ]
            if a.epoch_diagnostics:
                command.append("--epoch-diagnostics")
            errfile = open(OUT / (name + ".stderr"), "w")
            proc = subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=errfile)
            pending.append((name, proc, time.monotonic(), errfile))
        except Exception as e:
            state = {
                "name": name,
                "implementation_sha256": expected,
                "epochs_completed": 0,
                "status": "error",
                "reason": f"{type(e).__name__}: {e}",
                "seconds": time.monotonic() - start,
                "row_group": mapping[name],
            }
            save(p, state)
            print(name, "error", state["reason"], flush=True)
        count += 1
        if a.limit and count >= a.limit:
            break
    while pending:
        reap(False)
        if pending:
            time.sleep(0.5)


if __name__ == "__main__":
    main()
