"""Audit all released rows; construction is not validation against epochs."""

import json
from pathlib import Path

import numpy as np
import pandas as pd
from high_level import to_vbm
from moving import ZERO_MJD, ecliptic_position, kepler_axis, make_model, roman_observer
from paths import ROOT

d = pd.read_parquet(ROOT / "truth_export/RMDC26_Experienced_Gulls_truth.parquet")
records = []
for _, r in d.iterrows():
    out = {k: r[k] for k in ("name", "runname", "NSource", "NLens", "NPlanets", "source_header_id")}
    reasons = []
    if r.NSource != 1:
        reasons.append("multiple sources not implemented")
    if r.NLens != 2:
        reasons.append("lens count other than two not implemented")
    if r.NPlanets != 1:
        reasons.append("lens configuration other than one planet not implemented")
    if r.LDgamma != 0:
        reasons.append("nonuniform source not implemented")
    if reasons:
        out.update(status="unsupported", reason="; ".join(reasons))
    else:
        try:
            ref = ZERO_MJD + float(r.tref)
            orbit = kepler_axis(r)
            actual = orbit(np.array([ref]))[0]
            expected = np.array([r.Planet_0_x0, r.Planet_0_y0], float)
            diff = float(np.linalg.norm(actual - expected))
            out["orbit_reference_error_thetaE"] = diff
            if diff > 1e-7:
                raise ValueError(f"orbit reference position mismatch {diff:.6g} thetaE")
            model = make_model(
                r,
                r.Source_W146,
                roman_observer(ref, *ecliptic_position(r.ra_deg, r.dec_deg)),
                orbit,
                centering="archived",
            )
            engine, p = to_vbm(model, np.array([ref - 1, ref, ref + 1]))
            a = np.asarray(engine.BinaryLightCurveKepler(p, (np.array([ref - 1, ref, ref + 1]) - 49999.5).tolist()))
            if a.shape != (4, 3) or not np.isfinite(a).all() or engine.parallaxextrapolation or np.any(a[0] <= 0):
                raise ValueError("invalid sample model output")
            out.update(
                status="awaiting_epoch_comparison", reason="three model epochs computed; saved truth not yet compared"
            )
        except Exception as e:
            out.update(status="error", reason=f"{type(e).__name__}: {e}")
    records.append(out)
result = pd.DataFrame(records)
result.to_csv("catalog_inventory.csv", index=False)
summary = {
    "total": len(d),
    "unique_names": int(d.name.nunique()),
    "columns": len(d.columns),
    "dtypes": {str(k): int(v) for k, v in d.dtypes.astype(str).value_counts().items()},
    "status": result.status.value_counts().to_dict(),
    "reasons": result.groupby(["status", "reason"]).size().sort_values(ascending=False).to_dict(),
    "types": d.groupby(["NSource", "NLens", "NPlanets"]).size().to_dict(),
}
summary["reasons"] = {f"{k[0]}: {k[1]}": int(v) for k, v in summary["reasons"].items()}
summary["types"] = {str(k): int(v) for k, v in summary["types"].items()}
Path("catalog_inventory_summary.json").write_text(json.dumps(summary, indent=2) + "\n")
print(json.dumps(summary, indent=2))
