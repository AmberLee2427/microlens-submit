"""Run the independent multi-lens catalog comparison with two stock VBM versions.

Each event row group is fetched once and cached; one `hierarchy_catalog.py`
worker per version then evaluates every native epoch with epoch diagnostics.
Caches fetched by this run are deleted after both workers finish; pre-existing ones are kept. Resumable: completed events
whose fingerprint matches are skipped.

    PY=python
    $PY hierarchy_dual_catalog.py --jobs 3 [--name RMDC26_001267 ...] [--limit N]
"""

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pandas as pd
import pyarrow.parquet as pq

HERE = Path(__file__).resolve().parent
VERSIONS = {"5.5": HERE / "vbm_55", "5.6.1": HERE / "vbm_561"}
OUT = {v: HERE / f'hierarchy_dual_{v.replace(".", "")}_results' for v in VERSIONS}
CACHE = HERE / "hierarchy_catalog_cache"


def fingerprint(version):
    env = dict(os.environ, PYTHONPATH=str(VERSIONS[version]))
    code = (
        "import hierarchy_catalog as h, importlib.metadata as m;"
        'print(m.version("VBMicrolensing"), h.backend_fingerprint("installed"))'
    )
    out = subprocess.run(
        [sys.executable, "-c", code], cwd=HERE, env=env, capture_output=True, text=True, check=True
    ).stdout.split()
    if out[0] != version:
        raise RuntimeError(f"expected VBM {version}, imported {out[0]}")
    return out[1]


def done(version, name, fp):
    p = OUT[version] / (name + ".json")
    if not p.exists():
        return False
    s = json.loads(p.read_text())
    return (
        s.get("implementation_sha256") == fp and s.get("status") in ("completed", "error", "timeout") and "seconds" in s
    )


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--name", action="append")
    ap.add_argument("--jobs", type=int, default=3)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--timeout", type=int, default=1200)
    ap.add_argument("--fetch-only", action="store_true", help="only populate the cache (kept afterwards)")
    a = ap.parse_args()
    os.chdir(HERE)
    sys.path.insert(0, str(HERE))
    from catalog_render import ROOT, RangeFile
    from gdrive.auth import connect
    from hierarchy_catalog import COLS

    for o in OUT.values():
        o.mkdir(exist_ok=True)
    CACHE.mkdir(exist_ok=True)
    fps = {v: fingerprint(v) for v in VERSIONS}
    truth = pd.read_parquet(ROOT / "truth_export/RMDC26_Experienced_Gulls_truth.parquet", columns=["name", "NLens"])
    names = sorted(truth[truth.NLens > 2].name)
    if a.name:
        names = [n for n in names if n in a.name]
    todo = names if a.fetch_only else [n for n in names if not all(done(v, n, fps[v]) for v in VERSIONS)]
    if a.limit:
        todo = todo[: a.limit]
    print(f"{len(names)} events, {len(todo)} to run; fingerprints {fps}", flush=True)
    if not todo:
        return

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

    running = []  # (name, [(version, proc, start, errfile)])
    created = set()  # caches this run fetched; pre-existing caches are kept

    def finish(name, procs):
        for version, proc, start, errfile in procs:
            timed_out = proc.poll() is None
            if timed_out:
                proc.kill()
                proc.wait()
            errfile.close()
            p = OUT[version] / (name + ".json")
            err = OUT[version] / (name + ".stderr")
            reason = err.read_text()[-3000:]
            state = (
                json.loads(p.read_text())
                if p.exists()
                else {"name": name, "implementation_sha256": fps[version], "epochs_completed": 0}
            )
            if timed_out or proc.returncode:
                state.update(
                    status="timeout" if timed_out else "error",
                    reason=(
                        f"worker exceeded {a.timeout} s" if timed_out else f"worker exit {proc.returncode}: {reason}"
                    ),
                )
            state.update(seconds=time.monotonic() - start, row_group=mapping[name], vbm_version=version)
            t = p.with_suffix(".tmp")
            t.write_text(json.dumps(state, indent=2) + "\n")
            os.replace(t, p)
            if not reason:
                err.unlink(missing_ok=True)
            print(name, version, state["status"], state.get("epochs_completed"), round(state["seconds"], 1), flush=True)
        if name in created:
            (CACHE / (name + ".parquet")).unlink(missing_ok=True)

    def reap(block):
        while running:
            for item in running[:]:
                name, procs = item
                over = any(time.monotonic() - s > a.timeout for _, _, s, _ in procs)
                if all(p.poll() is not None for _, p, _, _ in procs) or over:
                    finish(name, procs)
                    running.remove(item)
            if not block or len(running) < a.jobs:
                return
            time.sleep(0.5)

    for name in todo:
        reap(True)
        cache = CACHE / (name + ".parquet")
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
                if not a.fetch_only:
                    created.add(name)
        except Exception as e:
            print(name, "fetch error", f"{type(e).__name__}: {e}", flush=True)
            continue
        if a.fetch_only:
            continue
        procs = []
        for version, path in VERSIONS.items():
            if done(version, name, fps[version]):
                continue
            env = dict(os.environ, PYTHONPATH=str(path))
            err = open(OUT[version] / (name + ".stderr"), "w")
            cmd = [
                sys.executable,
                "hierarchy_catalog.py",
                "--worker",
                name,
                "--output",
                str(OUT[version]),
                "--epoch-diagnostics",
            ]
            procs.append(
                (
                    version,
                    subprocess.Popen(cmd, cwd=HERE, env=env, stdout=subprocess.DEVNULL, stderr=err),
                    time.monotonic(),
                    err,
                )
            )
        running.append((name, procs))
    while running:
        reap(False)
        if running:
            time.sleep(0.5)


if __name__ == "__main__":
    main()
