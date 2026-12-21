"""Summarize projection versions and distinguish high-level from epoch extensions."""

import json
from pathlib import Path

import pandas as pd
from catalog_binary_sources import FINGERPRINT, LEGACY_V4_FINGERPRINT
from catalog_render import IMPLEMENTATION
from multilens_saved_geometry import FINGERPRINT as MULTI_FINGERPRINT
from multilens_saved_geometry import LEGACY_FINGERPRINT as MULTI_LEGACY

inv = (
    pd.read_csv("catalog_inventory.csv")
    .set_index("name")
    .rename(columns={"status": "initial_inventory_status", "reason": "initial_inventory_reason"})
)
inv["coverage"] = "not_compared"
inv["coverage_reason"] = "no full-epoch comparison"
inv["saved_geometry_diagnostic"] = "not_sampled"
inv["saved_geometry_sample_max_abs"] = float("nan")
inv["saved_geometry_full"] = "not_run"
inv["saved_geometry_full_max_abs"] = float("nan")
inv.loc[inv.NLens == 3, "coverage_reason"] = (
    "Finite-source triple-lens adapter and native hierarchy mapping not implemented; BAGLE point-source triple-lens families and VBM general-lens API exist"
)
inv.loc[inv.NLens == 4, "coverage_reason"] = (
    "Finite-source four-lens BAGLE family and native hierarchy mapping not established; VBM general-lens API exists"
)
metrics = [
    "fractional_flux_ppm",
    "flux_sigma_original",
    "centroid_vector_mas",
    "primary_magnification",
    "secondary_magnification",
    "magnification",
]
for directory in ("catalog_results", "binary_source_results"):
    for path in Path(directory).glob("*.json"):
        try:
            r = json.loads(path.read_text())
        except (FileNotFoundError, json.JSONDecodeError):
            continue
        name = r["name"]
        if directory == "catalog_results":
            status = (
                (
                    "high_level_current_projection"
                    if r.get("implementation_sha256") == IMPLEMENTATION
                    else "high_level_previous_implementation"
                )
                if r["status"] == "rendered"
                else "high_level_error"
            )
        else:
            status = (
                (
                    "binary_source_epoch_current_projection"
                    if r.get("implementation") == "binary_sources_epoch_v4_catalog_source_weights"
                    and r.get("implementation_sha256", LEGACY_V4_FINGERPRINT) == FINGERPRINT
                    else "binary_source_epoch_previous_implementation"
                )
                if r["status"] == "rendered_epoch_extension"
                else "binary_source_epoch_error"
            )
        inv.loc[name, "coverage"] = status
        inv.loc[name, "coverage_reason"] = r.get("reason", r.get("method", "stock high-level VBM"))
        inv.loc[name, "epochs"] = r.get("epochs", 0)
        for k in metrics:
            if k in r:
                for field in ("max_abs", "rms", "valid", "invalid", "worst_time", "worst_filter"):
                    inv.loc[name, k + "_" + field] = r[k][field]
pending = (inv.NLens == 2) & (inv.coverage == "not_compared")
inv.loc[pending, "coverage"] = "two_lens_checkpoint_missing_or_in_progress"
inv.loc[pending, "coverage_reason"] = (
    "Checkpoint is archived or being recomputed; resume the corresponding catalog script"
)
for path in Path("multilens_saved_geometry_results").glob("*.json"):
    try:
        r = json.loads(path.read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        continue
    name = r["name"]
    inv.loc[name, "saved_geometry_diagnostic"] = (
        r["status"] if r.get("implementation_sha256", MULTI_LEGACY) == MULTI_FINGERPRINT else "previous_implementation"
    )
    if inv.loc[name, "saved_geometry_diagnostic"] == "sampled":
        inv.loc[name, "saved_geometry_sample_max_abs"] = max(abs(s["difference"]) for s in r["samples"])
for path in Path("multilens_saved_geometry_full_results").glob("*.json"):
    try:
        r = json.loads(path.read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        continue
    name = r["name"]
    inv.loc[name, "saved_geometry_full"] = (
        r["status"] if r.get("implementation_sha256", MULTI_LEGACY) == MULTI_FINGERPRINT else "previous_implementation"
    )
    if inv.loc[name, "saved_geometry_full"] == "full_saved_geometry" and r["worst"] is not None:
        inv.loc[name, "saved_geometry_full_max_abs"] = abs(r["worst"]["difference"])
inv.reset_index().to_csv("all_event_coverage.csv", index=False)
out = {
    "total_events": len(inv),
    "coverage": inv.coverage.value_counts().to_dict(),
    "high_level_implementation_sha256": IMPLEMENTATION,
    "saved_geometry_diagnostic": inv.saved_geometry_diagnostic.value_counts().to_dict(),
    "saved_geometry_full": inv.saved_geometry_full.value_counts().to_dict(),
    "rankings": {},
}
full = (
    inv[inv.saved_geometry_full == "full_saved_geometry"]
    .nlargest(10, "saved_geometry_full_max_abs")[["runname", "saved_geometry_full_max_abs"]]
    .reset_index()
)
out["rankings"]["multilens_saved_geometry_full"] = full.to_dict("records")
samples = (
    inv[inv.saved_geometry_diagnostic == "sampled"]
    .nlargest(10, "saved_geometry_sample_max_abs")[["runname", "saved_geometry_sample_max_abs"]]
    .reset_index()
)
out["rankings"]["multilens_saved_geometry_samples"] = samples.to_dict("records")
for status in [
    "high_level_current_projection",
    "high_level_previous_implementation",
    "binary_source_epoch_current_projection",
    "binary_source_epoch_previous_implementation",
]:
    group = inv[inv.coverage == status]
    out["rankings"][status] = {}
    for k in metrics:
        column = k + "_max_abs"
        if column not in group:
            continue
        cols = ["runname", "epochs"] + [
            k + "_" + x for x in ["max_abs", "rms", "valid", "invalid", "worst_time", "worst_filter"]
        ]
        top = group.dropna(subset=[column]).nlargest(10, column)[cols].reset_index()
        out["rankings"][status][k] = top.astype(object).where(pd.notna(top), None).to_dict("records")
Path("all_event_coverage_summary.json").write_text(json.dumps(out, indent=2, allow_nan=False) + "\n")
print(json.dumps(out["coverage"], indent=2))
