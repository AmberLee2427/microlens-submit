"""Run each crash method/geometry control in its own timed process."""

import argparse
import json
import subprocess
import sys
from pathlib import Path

ap = argparse.ArgumentParser()
ap.add_argument("name")
a = ap.parse_args()
rows = []
for geometry in ("parameter", "saved"):
    for method in ("Nopoly", "Singlepoly", "Multipoly"):
        try:
            p = subprocess.run(
                [sys.executable, "hierarchy_crash_single.py", a.name, "--geometry", geometry, "--method", method],
                capture_output=True,
                text=True,
                timeout=30,
            )
            row = {
                "geometry": geometry,
                "method": method,
                "returncode": p.returncode,
                "stdout": p.stdout[-1000:],
                "stderr": p.stderr[-1000:],
            }
        except subprocess.TimeoutExpired:
            row = {"geometry": geometry, "method": method, "status": "timeout"}
        rows.append(row)
        print(row, flush=True)
Path("hierarchy_catalog_results", a.name + "_crash_controls.json").write_text(json.dumps(rows, indent=2) + "\n")
