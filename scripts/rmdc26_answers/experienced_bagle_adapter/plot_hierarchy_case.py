"""Fine-grid independent prediction and original observables around one ranked epoch."""

import argparse
import json
import textwrap
from pathlib import Path

import matplotlib
import numpy as np
import pandas as pd

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import VBMicrolensing
from catalog_render import ROOT
from hierarchy_epoch_control import predict

ap = argparse.ArgumentParser()
ap.add_argument("name")
ap.add_argument(
    "--metric", choices=["fractional_flux_ppm", "centroid_vector_mas", "magnification"], default="fractional_flux_ppm"
)
ap.add_argument("--half-width", type=float, default=0.5)
ap.add_argument("--note", default="")
a = ap.parse_args()
res = json.loads((Path("hierarchy_catalog_results") / (a.name + ".json")).read_text())
t0 = res[a.metric]["worst_time"]
filt = res[a.metric]["worst_filter"]
r = pd.read_parquet(ROOT / "truth_export/RMDC26_Experienced_Gulls_truth.parquet").set_index("name").loc[a.name]
d = pd.read_parquet("hierarchy_catalog_cache/" + a.name + ".parquet")
d = d[(d.filt == filt) & (abs(d.Simulation_time - t0) <= a.half_width)].sort_values("Simulation_time")
tn = d.Simulation_time.to_numpy()
t = np.unique(np.r_[tn, np.linspace(t0 - a.half_width, t0 + a.half_width, 501)])
lens, src, _ = predict(r, t)
n = int(r.NLens)
ns = int(r.NSource)
q = np.array([1.0] + [r[f"Planet_{i}_q"] for i in range(n - 1)])
band, b = {"F146": ("W146", 0), "F087": ("Z087", 1), "F213": ("K213", 2)}[filt]
w = np.array([r[f"Obs_{b}_fs" + ("2" if j else "")] for j in range(ns)])
m = np.empty((len(t), ns))
c = np.empty((len(t), ns, 2))
v = VBMicrolensing.VBMicrolensing()
v.SetMethod(VBMicrolensing.VBMicrolensing.Method.Nopoly)
v.Tol = 1e-4
v.RelTol = 1e-6
v.a1 = 0
v.astrometry = True
for k in range(len(t)):
    for j in range(ns):
        suf = "" if j == 0 else "2"
        rho = float(r.rho if j == 0 else r.Source2_rho)
        dist = np.linalg.norm(lens[k] - src[k, j], axis=1) / np.sqrt(q)
        i = np.argmin(dist)
        if dist[i] < 10 and r[f"Source{suf}_{band}"] < 40:
            v.SetLensGeometry(np.column_stack((lens[k], q)).ravel().tolist())
            m[k, j] = v.MultiMag2(*src[k, j], rho)
            c[k, j] = [v.astrox1, v.astrox2]
        else:
            m[k, j] = v.ESPLMag2(float(dist[i]), rho / np.sqrt(q[i]))
            delta = src[k, j] - lens[k, i]
            c[k, j] = lens[k, i] + v.astrox1 * np.sqrt(q[i]) * delta / np.linalg.norm(delta)
flux = 1 + np.sum(w * (m - 1), axis=1)
cent = np.sum(c * (w * m)[:, :, None], axis=1) / np.sum(w * m, axis=1)[:, None] * r.thetaE
ix = np.searchsorted(t, tn)
suffixes = ["", "2"][:ns]
truthm = np.stack([d[f"Source{s}_mu"] for s in suffixes], axis=1)
truthc = np.stack([d[[f"lensed_Source{s}_x_thE", f"lensed_Source{s}_y_thE"]].to_numpy() for s in suffixes], axis=1)
ct = np.sum(truthc * (w * truthm)[:, :, None], axis=1) / np.sum(w * truthm, axis=1)[:, None] * r.thetaE
catastrophic = flux > 1e10
metric_label = {
    "fractional_flux_ppm": "fractional flux",
    "centroid_vector_mas": "centroid vector",
    "magnification": "magnification",
}[a.metric]
cap = (
    f"Test: Does the parameter-derived hierarchy reproduce the original native {a.name} near its largest {metric_label} difference? "
    f"{filt} original noiseless relative flux is compared with 1 + Σ fs,j (Aj − 1); the source-only centroid is Σ(fs,j Aj cj)/Σ(fs,j Aj), in barycentric event axes. "
    "The full-precision source fractions include baseline blending; the centroid excludes lens light. The comparison excludes released variability. "
    "VBMicrolensing 5.3.5 MultiMag2/ESPLMag2 uses the inspected selection, Nopoly, Tol=1e−4, RelTol=1e−6, a1=0. "
    "The solid lines evaluate 501 additional times and the dots show native epochs; residuals are independent minus native. "
    + (
        "Extreme finite values are shown as points with breaks in the model lines; method controls identify a Nopoly failure."
        if catastrophic.any()
        else "The local plot alone does not establish the cause of any difference."
    )
    + (" " + a.note if a.note else "")
)
for kind in ("flux", "centroid"):
    fig, (ax, ar) = plt.subplots(2, 1, figsize=(10, 7), sharex=True, gridspec_kw={"height_ratios": [2, 1]})
    fig.subplots_adjust(bottom=0.30, hspace=0.08)
    if kind == "flux":
        ax.plot(t, np.where(catastrophic, np.nan, flux), lw=1, label="Independent Nopoly")
        (
            ax.scatter(t[catastrophic], flux[catastrophic], s=18, label="Extreme Nopoly value")
            if catastrophic.any()
            else None
        )
        ax.scatter(tn, d.true_relative_flux, s=12, color="black", label="Original native")
        ax.set_ylabel("Relative flux")
        ax.set_yscale("symlog", linthresh=2) if catastrophic.any() else None
        ar.scatter(tn, (flux[ix] / d.true_relative_flux.to_numpy() - 1) * 1e6, s=12)
        ar.set_ylabel("Residual (ppm)")
        ar.set_yscale("symlog", linthresh=1e-3) if catastrophic.any() else None
    else:
        for j, label in enumerate(("x", "y")):
            ax.plot(t, np.where(catastrophic, np.nan, cent[:, j]), lw=1, label="Independent " + label)
            ax.scatter(t[catastrophic], cent[catastrophic, j], s=18)
            ax.scatter(tn, ct[:, j], s=10, marker=".", label="Native " + label)
        ax.set_ylabel("Source centroid (mas)")
        ax.set_yscale("symlog", linthresh=1) if catastrophic.any() else None
        ar.scatter(tn, np.linalg.norm(cent[ix] - ct, axis=1), s=12)
        ar.set_ylabel("Vector residual (mas)")
        ar.set_yscale("symlog", linthresh=1e-7) if catastrophic.any() else None

    if catastrophic.any():
        from matplotlib.ticker import SymmetricalLogLocator

        al = SymmetricalLogLocator(base=10, linthresh=2 if kind == "flux" else 1)
        al.set_params(numticks=5)
        ax.yaxis.set_major_locator(al)
        rl = SymmetricalLogLocator(base=10, linthresh=1e-3 if kind == "flux" else 1e-7)
        rl.set_params(numticks=5)
        ar.yaxis.set_major_locator(rl)
    ax.axvline(t0, color="grey", alpha=0.4, ls=":")
    ax.legend(fontsize=8, ncol=2)
    ar.set_xlabel("Simulation day")
    fig.text(0.08, 0.02, "\n".join(textwrap.wrap(cap, 145)), fontsize=8, va="bottom")
    fig.savefig(f"hierarchy_{a.name}_{a.metric}_{kind}.png", dpi=160)
    plt.close(fig)
Path(f"hierarchy_{a.name}_{a.metric}_captions.md").write_text(cap + "\n")
