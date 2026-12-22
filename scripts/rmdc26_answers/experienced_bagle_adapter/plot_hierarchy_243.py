"""Event 243 Nopoly failure in independent predictions, with native observations."""

from pathlib import Path

import matplotlib
import numpy as np
import pandas as pd

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import VBMicrolensing
from catalog_render import ROOT
from hierarchy_epoch_control import predict

name = "RMDC26_000243"
t0 = 429.3900849532156
r = pd.read_parquet(ROOT / "truth_export/RMDC26_Experienced_Gulls_truth.parquet").set_index("name").loc[name]
d = pd.read_parquet("hierarchy_catalog_cache/" + name + ".parquet")
d = d[(d.filt == "F146") & (abs(d.Simulation_time - t0) < 0.15)].sort_values("Simulation_time")
tn = d.Simulation_time.to_numpy()
t = np.unique(np.r_[tn, np.linspace(t0 - 0.15, t0 + 0.15, 301)])
lens, src, _ = predict(r, t)
q = np.array([1.0] + [r[f"Planet_{i}_q"] for i in range(int(r.NLens) - 1)])
w = np.array([r.Obs_0_fs, r.Obs_0_fs2])
m = np.empty((len(t), 2))
c = np.empty((len(t), 2, 2))
v = VBMicrolensing.VBMicrolensing()
v.SetMethod(VBMicrolensing.VBMicrolensing.Method.Nopoly)
v.Tol = 1e-4
v.RelTol = 1e-6
v.a1 = 0
v.astrometry = True
for k in range(len(t)):
    for j in range(2):
        suf = "" if j == 0 else "2"
        rho = float(r.rho if j == 0 else r.Source2_rho)
        dist = np.linalg.norm(lens[k] - src[k, j], axis=1) / np.sqrt(q)
        i = np.argmin(dist)
        if dist[i] < 10 and r[f"Source{suf}_W146"] < 40:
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
truthm = np.stack([d.Source_mu, d.Source2_mu], axis=1)
truthc = np.stack(
    [
        d[["lensed_Source_x_thE", "lensed_Source_y_thE"]].to_numpy(),
        d[["lensed_Source2_x_thE", "lensed_Source2_y_thE"]].to_numpy(),
    ],
    axis=1,
)
ct = np.sum(truthc * (w * truthm)[:, :, None], axis=1) / np.sum(w * truthm, axis=1)[:, None] * r.thetaE
cap = (
    "Test: Does the parameter-derived hierarchy reproduce the original native event 243 near the Nopoly failure? "
    "F146 original noiseless relative flux is compared with 1 + Σ fs,j (Aj − 1); "
    "the source-only centroid is Σ(fs,j Aj cj)/Σ(fs,j Aj), in barycentric event axes. "
    "The full-precision source fractions include baseline blending; the centroid excludes lens light. The comparison excludes released variability. "
    "VBMicrolensing 5.3.5 MultiMag2/ESPLMag2 uses the inspected selection, Nopoly, Tol=1e−4, RelTol=1e−6, a1=0. "
    "The finite Nopoly failure at day 429.390084953 is shown as a point, with a break in the model line. Lines evaluate an additional 301 times; points mark native F146 epochs and the isolated backend failure."
)
import textwrap

for kind in ("flux", "centroid"):
    fig, (ax, ar) = plt.subplots(2, 1, figsize=(10, 7), sharex=True, gridspec_kw={"height_ratios": [2, 1]})
    fig.subplots_adjust(bottom=0.30, hspace=0.08)
    if kind == "flux":
        ax.plot(t, np.where(flux > 1e10, np.nan, flux), color="C0", lw=0.8, label="Independent Nopoly")
        ax.scatter(t[flux > 1e10], flux[flux > 1e10], s=20, color="C0", label="Nopoly failure")
        ax.scatter(tn, d.true_relative_flux, s=12, color="black", label="Original native")
        ax.set_yscale("symlog", linthresh=2)
        ax.set_yticks([0, 1, 1e10, 1e25, 1e40])
        ax.set_ylabel("Relative flux")
        ar.scatter(tn, (flux[ix] / d.true_relative_flux.to_numpy() - 1) * 1e6, s=12)
        ar.set_yscale("symlog", linthresh=1e-3)
        ar.set_yticks([0, 1e-3, 1e10, 1e30, 1e50])
        ar.set_ylabel("Residual (ppm)")
    else:
        for j, label in enumerate(("x", "y")):
            ax.plot(t, np.where(flux > 1e10, np.nan, cent[:, j]), lw=0.8, label="Independent " + label)
            ax.scatter(t[flux > 1e10], cent[flux > 1e10, j], s=15)
            ax.scatter(tn, ct[:, j], s=10, marker=".", label="Native " + label)
        ax.set_yscale("symlog", linthresh=1)
        ax.set_ylabel("Source centroid (mas)")
        ar.scatter(tn, np.linalg.norm(cent[ix] - ct, axis=1), s=12)
        ar.set_yscale("symlog", linthresh=1e-7)
        ar.set_yticks([0, 1e-7, 1e-4, 1, 1e4])
        ar.set_ylabel("Vector residual (mas)")
    ax.legend(fontsize=8, ncol=2)
    ar.set_xlabel("Simulation day")
    fig.text(0.08, 0.02, "\n".join(textwrap.wrap(cap, 145)), fontsize=8, va="bottom")
    fig.savefig("hierarchy_243_" + kind + ".png", dpi=160)
    plt.close(fig)
Path("hierarchy_243_captions.md").write_text(cap + "\n")
