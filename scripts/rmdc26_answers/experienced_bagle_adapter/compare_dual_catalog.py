"""Compare the 5.5 and 5.6.1 multi-lens catalog runs epoch by epoch.

For each event: status of each version, the max version-to-version difference in
predicted flux (ppm) and combined source centroid (mas), how many epochs differ
by more than the thresholds, and each version's max residual against the released
Gulls data. Writes hierarchy_dual_comparison.csv and hierarchy_dual_summary.json.

    PY=python
    $PY compare_dual_catalog.py
"""

import json
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
A, B = "5.5", "5.6.1"
DIRS = {A: HERE / "hierarchy_dual_55_results", B: HERE / "hierarchy_dual_561_results"}
FLUX_PPM = 1.0  # version disagreement threshold in predicted flux
CENT_MAS = 1e-3  # version disagreement threshold in combined source centroid


def load(version, name):
    s = json.loads((DIRS[version] / (name + ".json")).read_text())
    p = DIRS[version] / (name + "_epochs.parquet")
    e = pd.read_parquet(p) if p.exists() else None
    return s, e


def main():
    from catalog_render import ROOT

    truth = pd.read_parquet(
        ROOT / "truth_export/RMDC26_Experienced_Gulls_truth.parquet", columns=["name", "thetaE", "NLens", "NSource"]
    ).set_index("name")
    cov = pd.read_csv(HERE / "hierarchy_catalog_coverage.csv").set_index("name")
    names = sorted(
        set(p.stem for p in DIRS[A].glob("RMDC26_*.json")) & set(p.stem for p in DIRS[B].glob("RMDC26_*.json"))
    )
    rows = []
    for name in names:
        (sa, ea), (sb, eb) = load(A, name), load(B, name)
        r = dict(
            name=name,
            classification=cov.classification.get(name),
            nlens=int(truth.NLens[name]),
            nsource=int(truth.NSource[name]),
            status_55=sa.get("status"),
            status_561=sb.get("status"),
            epochs_55=sa.get("epochs_completed"),
            epochs_561=sb.get("epochs_completed"),
            resid_flux_ppm_55=(sa.get("fractional_flux_ppm") or {}).get("max_abs"),
            resid_flux_ppm_561=(sb.get("fractional_flux_ppm") or {}).get("max_abs"),
            resid_centroid_mas_55=(sa.get("centroid_vector_mas") or {}).get("max_abs"),
            resid_centroid_mas_561=(sb.get("centroid_vector_mas") or {}).get("max_abs"),
        )
        if ea is not None and eb is not None:
            m = ea.merge(eb, on=["Simulation_time", "filt"], suffixes=("_55", "_561"))
            dflux = (m.predicted_flux_561 / m.predicted_flux_55 - 1) * 1e6
            dcen = (
                np.hypot(m.centroid_x_thE_561 - m.centroid_x_thE_55, m.centroid_y_thE_561 - m.centroid_y_thE_55)
                * truth.thetaE[name]
            )
            ok = np.isfinite(dflux) & np.isfinite(dcen)
            bad = ok & ((dflux.abs() > FLUX_PPM) | (dcen > CENT_MAS))
            r.update(
                compared_epochs=int(ok.sum()),
                nonfinite_epochs=int((~ok).sum()),
                version_flux_ppm_max=float(dflux[ok].abs().max()) if ok.any() else None,
                version_centroid_mas_max=float(dcen[ok].max()) if ok.any() else None,
                disagreeing_epochs=int(bad.sum()),
            )
            if bad.any():
                k = (dflux.abs().where(ok, 0) / FLUX_PPM + dcen.where(ok, 0) / CENT_MAS).idxmax()
                r.update(
                    worst_time=float(m.Simulation_time[k]),
                    worst_filter=m.filt[k],
                    worst_flux_ppm=float(dflux[k]),
                    worst_centroid_mas=float(dcen[k]),
                    worst_resid_ppm_55=float(m.fractional_flux_ppm_55[k]),
                    worst_resid_ppm_561=float(m.fractional_flux_ppm_561[k]),
                    worst_resid_mas_55=float(m.centroid_vector_mas_55[k]),
                    worst_resid_mas_561=float(m.centroid_vector_mas_561[k]),
                )
        rows.append(r)
    df = pd.DataFrame(rows)
    df.to_csv(HERE / "hierarchy_dual_comparison.csv", index=False)
    dis = df[df.disagreeing_epochs.fillna(0) > 0]
    summary = dict(
        events=len(df),
        thresholds=dict(flux_ppm=FLUX_PPM, centroid_mas=CENT_MAS),
        status_55=df.status_55.value_counts().to_dict(),
        status_561=df.status_561.value_counts().to_dict(),
        compared_epochs=int(df.compared_epochs.fillna(0).sum()),
        events_with_disagreement=len(dis),
        disagreeing_epochs=int(dis.disagreeing_epochs.sum()),
        disagreement_by_class=dis.classification.value_counts().to_dict(),
        errors={
            v: df.loc[df[f"status_{s}"].isin(["error", "timeout"]), "name"].tolist() for v, s in ((A, "55"), (B, "561"))
        },
        in_progress=df.loc[(df.status_55 == "partial") | (df.status_561 == "partial"), "name"].tolist(),
        top_disagreements=dis.sort_values("version_centroid_mas_max", ascending=False)
        .head(15)[
            [
                "name",
                "classification",
                "disagreeing_epochs",
                "version_flux_ppm_max",
                "version_centroid_mas_max",
                "worst_resid_ppm_55",
                "worst_resid_ppm_561",
            ]
        ]
        .to_dict("records"),
        worst_residual_55=df.sort_values("resid_flux_ppm_55", ascending=False)
        .head(5)[["name", "resid_flux_ppm_55", "resid_centroid_mas_55"]]
        .to_dict("records"),
        worst_residual_561=df.sort_values("resid_flux_ppm_561", ascending=False)
        .head(5)[["name", "resid_flux_ppm_561", "resid_centroid_mas_561"]]
        .to_dict("records"),
    )
    (HERE / "hierarchy_dual_summary.json").write_text(json.dumps(summary, indent=1, default=float) + "\n")
    print(
        json.dumps(
            {
                k: summary[k]
                for k in (
                    "events",
                    "status_55",
                    "status_561",
                    "compared_epochs",
                    "events_with_disagreement",
                    "disagreeing_epochs",
                    "disagreement_by_class",
                    "errors",
                )
            },
            indent=1,
        )
    )
    print(dis.sort_values("version_centroid_mas_max", ascending=False).head(15).to_string())


if __name__ == "__main__":
    main()
