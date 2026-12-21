"""Report all catalog rows, including missing, partial, and failed events."""

import json
from pathlib import Path

import pandas as pd
from catalog_render import ROOT

rows = pd.read_parquet(ROOT / "truth_export/RMDC26_Experienced_Gulls_truth.parquet").set_index("name")
rows = rows[rows.NLens > 2].sort_index()
out = []
metrics = [
    "geometry_lens_thE",
    "geometry_source_thE",
    "magnification",
    "fractional_flux_ppm",
    "flux_sigma_original",
    "centroid_vector_mas",
]
for name, row in rows.iterrows():
    p = Path("hierarchy_catalog_results") / (name + ".json")
    d = json.loads(p.read_text()) if p.exists() else {}
    rp = Path("hierarchy_crash_recovery/results") / (name + ".json")
    rec = json.loads(rp.read_text()) if rp.exists() else {}
    x = {
        "recovery_epochs_completed": rec.get("epochs_completed", 0),
        "recovery_status": rec.get("status"),
        "name": name,
        "nlens": int(row.NLens),
        "nsource": int(row.NSource),
        "status": d.get("status", "not_started"),
        "epochs_total": d.get("epochs_total"),
        "epochs_completed": d.get("epochs_completed", 0),
        "classification": d.get("hierarchy", {}).get("classification"),
        "invalid_backend_epochs": d.get("invalid_backend_epochs"),
        "reason": d.get("reason"),
    }
    for m in metrics:
        for k in ("max_abs", "valid", "invalid", "worst_time", "worst_filter"):
            x[m + "_" + k] = d.get(m, {}).get(k)
    out.append(x)
df = pd.DataFrame(out)
df.to_csv("hierarchy_catalog_coverage.csv", index=False)
summary = {
    "scope": "Independent low-level VBM predictions using parameter-derived positions; not a high-level BAGLE model. Partial events remain partial. Finite numerical catastrophes are retained.",
    "events_total": len(df),
    "status_counts": df.status.value_counts().to_dict(),
    "epochs_completed": int(df.epochs_completed.sum()),
    "epochs_in_completed_events": int(df.loc[df.status == "completed", "epochs_completed"].sum()),
    "invalid_backend_epochs_observed": int(df.invalid_backend_epochs.fillna(0).sum()),
    "recovery_epochs_completed_separate": int(df.recovery_epochs_completed.sum()),
    "recovery_note": "Recovery epochs are separately reported and can overlap an original partial checkpoint; they are not included in completed-event rankings.",
    "rankings": {},
}
summary["events_with_full_geometry_statistics"] = int(df.geometry_lens_thE_valid.notna().sum())
summary["geometry_epochs_checked"] = int(
    df.geometry_lens_thE_valid.fillna(0).sum() + df.geometry_lens_thE_invalid.fillna(0).sum()
)
summary["geometry_note"] = (
    "Geometry rankings include all events with full coordinate statistics, including events whose backend failed."
)
summary["completed_events_with_flux_over_1ppm"] = int(
    ((df.status == "completed") & (df.fractional_flux_ppm_max_abs > 1)).sum()
)
summary["completed_events_with_flux_over_1e6ppm"] = int(
    ((df.status == "completed") & (df.fractional_flux_ppm_max_abs > 1e6)).sum()
)
summary["finite_value_note"] = (
    "Validity counts mean finite positive backend magnification, not scientific accuracy; extreme finite discrepancies remain in the rankings."
)
for m in metrics:
    a = (
        df[df[m + "_max_abs"].notna() if m.startswith("geometry_") else df.status == "completed"]
        .sort_values(m + "_max_abs", ascending=False)
        .head(20)
    )
    summary["rankings"][m] = (
        a[["name", m + "_max_abs", m + "_worst_time", m + "_worst_filter"]].where(pd.notna(a), None).to_dict("records")
    )
Path("hierarchy_catalog_summary.json").write_text(json.dumps(summary, indent=2, allow_nan=False) + "\n")
print(json.dumps({k: v for k, v in summary.items() if k != "rankings"}, indent=2))
print("top five flux:")
print(
    df[df.status == "completed"]
    .sort_values("fractional_flux_ppm_max_abs", ascending=False)[["name", "fractional_flux_ppm_max_abs"]]
    .head()
    .to_string(index=False)
)
