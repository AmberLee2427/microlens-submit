"""Compare reconstructed reference geometry to independently recorded diagnostics."""

import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd
from catalog_render import ROOT
from hierarchy import lens_hierarchy
from moving import ZERO_MJD

rows = pd.read_parquet(ROOT / "truth_export/RMDC26_Experienced_Gulls_truth.parquet")
rows = rows[rows.NLens > 2]
records = []
for _, row in rows.iterrows():
    rec = {"name": row["name"], "nlens": int(row.NLens)}
    try:
        position, info = lens_hierarchy(row)
        t = ZERO_MJD + float(row.tref)
        p = position(np.array([t, t + 1 / 1440]))
        relative = p[:, 1:, :] - p[:, 0:1, :]
        expected = np.array([[row[f"Planet_{i}_{a}0"] for a in ("x", "y")] for i in range(int(row.NLens) - 1)])
        motion = np.array([[row[f"Planet_{i}_d{a}dt"] for a in ("x", "y")] for i in range(int(row.NLens) - 1)])
        rec.update(
            info,
            max_reference_position_error=float(np.max(np.abs(relative[0] - expected))),
            max_reference_motion_error_per_day=float(np.max(np.abs((relative[1] - relative[0]) * 1440 - motion))),
            status="compared",
        )
    except Exception as e:
        rec.update(status="error", reason=f"{type(e).__name__}: {e}")
    records.append(rec)
fingerprint = hashlib.sha256(
    b"".join(Path(f).read_bytes() for f in ("hierarchy.py", "moving.py", "hierarchy_reference_audit.py"))
).hexdigest()
out = {
    "implementation_sha256": fingerprint,
    "meaning": "Reference PARAMETER diagnostics only; not saved epoch comparison or BAGLE validation.",
    "events": records,
}
Path("hierarchy_reference_audit.json").write_text(json.dumps(out, indent=2, allow_nan=False) + "\n")
print(pd.DataFrame(records).groupby(["status", "classification"], dropna=False).size())
print(
    pd.DataFrame(records)
    .sort_values("max_reference_position_error", ascending=False)[
        ["name", "max_reference_position_error", "max_reference_motion_error_per_day"]
    ]
    .head(10)
    .to_string(index=False)
)
