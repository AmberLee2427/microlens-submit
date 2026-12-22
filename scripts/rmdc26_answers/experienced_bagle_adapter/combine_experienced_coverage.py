"""Join existing two-lens coverage with independent general-lens checkpoints."""

import pandas as pd

old = pd.read_csv("all_event_coverage.csv")
new = pd.read_csv("hierarchy_catalog_coverage.csv")
out = old.merge(new, on="name", how="left", validate="one_to_one", suffixes=("", "_independent_multilens"))
out["comparison_family"] = (
    out["coverage"]
    .map(
        {
            "high_level_current_projection": "stock high-level two-lens VBM",
            "binary_source_epoch_current_projection": "two-lens binary-source low-level extension",
        }
    )
    .fillna("see existing coverage")
)
out.loc[out.NLens > 2, "comparison_family"] = "independent general-lens low-level VBM"
out["comparison_status"] = out["status"].fillna("completed")
out.to_csv("experienced_combined_coverage.csv", index=False)
print("events", len(out), "multi-lens", int((out.NLens > 2).sum()), "two-lens", int((out.NLens == 2).sum()))
print(out.groupby(["NLens", "comparison_family"], dropna=False).size().to_string())
