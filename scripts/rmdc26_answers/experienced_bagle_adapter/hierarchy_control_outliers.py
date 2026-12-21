"""Diagnose completed large-discrepancy events in isolated, timed processes."""

import glob
import json
import subprocess
import sys
from pathlib import Path

for p in sorted(glob.glob("hierarchy_catalog_results/RMDC26_*.json")):
    if len(Path(p).stem) != 13:
        continue
    d = json.loads(Path(p).read_text())
    name = d["name"]
    target = Path("hierarchy_catalog_results") / (name + "_control.json")
    if d.get("status") != "completed" or target.exists():
        continue
    flux = d.get("fractional_flux_ppm", {}).get("max_abs")
    cent = d.get("centroid_vector_mas", {}).get("max_abs")
    if not ((flux is not None and flux >= 1) or (cent is not None and cent >= 0.001)):
        continue
    try:
        proc = subprocess.run(
            [sys.executable, "hierarchy_discrepancy_control.py", name], capture_output=True, text=True, timeout=60
        )
        if proc.returncode:
            (target.with_name(name + "_control_failure.json")).write_text(
                json.dumps({"status": "error", "reason": proc.stderr[-1000:], "returncode": proc.returncode}, indent=2)
                + "\n"
            )
            print(name, "error", proc.stderr[-1000:], flush=True)
        else:
            print(name, "controlled", flush=True)
    except subprocess.TimeoutExpired:
        (target.with_name(name + "_control_failure.json")).write_text(
            json.dumps({"status": "timeout", "seconds": 60}, indent=2) + "\n"
        )
        print(name, "control timeout", flush=True)
