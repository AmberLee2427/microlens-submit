"""Evaluate remaining epochs separately after a documented backend crash."""

import argparse
import json
import subprocess
import sys
from pathlib import Path

import pandas as pd
from hierarchy_catalog import CACHE

ap = argparse.ArgumentParser()
ap.add_argument("name")
ap.add_argument("--worker", action="store_true")
a = ap.parse_args()
root = Path("hierarchy_crash_recovery")
out = root / "results"
cache = root / "cache"
out.mkdir(parents=True, exist_ok=True)
cache.mkdir(parents=True, exist_ok=True)
probe = json.loads(Path("hierarchy_catalog_results", a.name + "_crash_probe.json").read_text())
if a.worker:
    import hierarchy_catalog as h

    h.OUT = out
    h.CACHE = cache
    h.worker(a.name, 1000)
    sys.exit(0)
d = pd.read_parquet(CACHE / (a.name + ".parquet")).sort_values("Simulation_time").reset_index(drop=True)
i = probe["index"]
excluded = d.iloc[i]
d.drop(index=i).to_parquet(cache / (a.name + ".parquet"), index=False)
try:
    proc = subprocess.run([sys.executable, __file__, a.name, "--worker"], capture_output=True, text=True, timeout=300)
    status = {"returncode": proc.returncode, "stderr": proc.stderr[-3000:]}
except subprocess.TimeoutExpired:
    status = {"status": "timeout", "seconds": 300}
status.update(
    name=a.name,
    excluded_index=i,
    excluded_time=float(excluded.Simulation_time),
    excluded_filter=excluded.filt,
    native_epochs=len(d),
    purpose="Separate partial recovery excluding one documented Nopoly crash; original failure checkpoint is preserved.",
)
Path(out, a.name + "_recovery_status.json").write_text(json.dumps(status, indent=2) + "\n")
print(json.dumps(status), flush=True)
