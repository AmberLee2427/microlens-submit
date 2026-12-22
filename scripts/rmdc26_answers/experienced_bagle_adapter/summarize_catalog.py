"""Combine the inventory, original header diagnostics and per-event checkpoints."""

import glob
import json
from pathlib import Path

import pandas as pd

inv = pd.read_csv("catalog_inventory.csv")
headers = pd.read_csv("native_headers.tsv", sep="\t", names=["name", "native_header"])
headers["native_last_vbm_function"] = headers.native_header.str.extract(r"name=(\w+)")
inv = inv.merge(headers[["name", "native_last_vbm_function"]], on="name", how="left", validate="one_to_one")
metrics = [
    "fractional_flux_ppm",
    "flux_sigma_original",
    "magnification",
    "centroid_vector_mas",
    "centroid_vector_sigma_final_per_axis",
]
for path in glob.glob("catalog_results/*.json"):
    r = json.load(open(path))
    mask = inv.name == r["name"]
    inv.loc[mask, "status"] = r["status"]
    inv.loc[mask, "reason"] = r.get("reason", "full native epochs compared")
    if r["status"] == "rendered":
        inv.loc[mask, "epochs"] = r["epochs"]
        for k in metrics:
            for field in ("max_abs", "rms", "valid", "invalid", "worst_time", "worst_filter"):
                inv.loc[mask, k + "_" + field] = r[k][field]
inv.to_csv("catalog_status.csv", index=False)
summary = {
    "total": len(inv),
    "status": inv.status.value_counts().to_dict(),
    "unsupported_reasons": inv[inv.status == "unsupported"].reason.value_counts().to_dict(),
    "native_last_vbm_function": inv.native_last_vbm_function.value_counts(dropna=False).to_dict(),
    "rankings": {},
}
for k in metrics:
    cols = [
        "name",
        "runname",
        "epochs",
        k + "_max_abs",
        k + "_rms",
        k + "_valid",
        k + "_invalid",
        k + "_worst_time",
        k + "_worst_filter",
    ]
    top = inv[inv.status == "rendered"].nlargest(10, k + "_max_abs")[cols]
    summary["rankings"][k] = top.where(pd.notnull(top), None).to_dict("records")
Path("catalog_summary.json").write_text(json.dumps(summary, indent=2, allow_nan=False) + "\n")
print("total", len(inv), "status", summary["status"])
print("header functions", summary["native_last_vbm_function"])
for k in metrics:
    print(k, [(x["name"], x[k + "_max_abs"]) for x in summary["rankings"][k][:3]])
