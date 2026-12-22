"""Plot a captioned full-epoch binary-source checkpoint near its worst epoch."""

import json
import sys
import textwrap

import matplotlib
import numpy as np
import pandas as pd
import pyarrow.parquet as pq

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from binary_sources import evaluate_components, make_binary_source_model
from catalog_render import ROOT, RangeFile
from gdrive.auth import connect
from moving import ZERO_MJD, parallax_ecliptic_position, roman_observer

name = sys.argv[1]
kind = sys.argv[2]
result = json.load(open("binary_source_results/" + name + ".json"))
key = "fractional_flux_ppm" if kind == "photometry" else "centroid_vector_mas"
metric_label = "fractional flux" if kind == "photometry" else "source-centroid vector"
tm = result[key]["worst_time"]
filt = result[key]["worst_filter"]
r = pd.read_parquet(ROOT / "truth_export/RMDC26_Experienced_Gulls_truth.parquet").set_index("name").loc[name]
service, _ = connect()
f = RangeFile(service)
pf = pq.ParquetFile(f)
i = result["row_group"]
f.prefetch(pf.metadata.row_group(i))
cols = [
    "Simulation_time",
    "filt",
    "fs1",
    "true_relative_flux",
    "blended_sources_only_x_thetaE",
    "blended_sources_only_y_thetaE",
]
d = pf.read_row_group(i, columns=cols, use_threads=False).to_pandas().sort_values("Simulation_time")
d = d[(abs(d.Simulation_time - tm) < 20) & (d.filt == filt)].reset_index(drop=True)
t = d.Simulation_time.to_numpy()
obs = roman_observer(ZERO_MJD + r.tref, *parallax_ecliptic_position(r.galactic_l, r.galactic_b))
m, o, q = make_binary_source_model(r, obs)
a, c = evaluate_components(m, o, q, r.Source2_rho, ZERO_MJD + t)
code = {"F146": 0, "F087": 1, "F213": 2}[filt]
fs2 = float(r[f"Obs_{code}_fs2"])
fs = float(r[f"Obs_{code}_fs"])
fig, ax = plt.subplots(2, 1, figsize=(10, 7), sharex=True, gridspec_kw={"height_ratios": [2, 1]})
if kind == "photometry":
    pred = 1 + fs * (a[:, 0] - 1) + fs2 * (a[:, 1] - 1)
    truth = d.true_relative_flux.to_numpy()
    ax[0].plot(t, truth, ".", ms=3, label="Saved original Gulls")
    ax[0].plot(t, pred, ".", ms=2, label="BAGLE geometry + VBM")
    ax[0].set_ylabel("Relative flux")
    ax[1].plot(t, 1e6 * (pred / truth - 1), ".", ms=3)
    ax[1].set_ylabel("Model / saved − 1 (ppm)")
    explain = "The residual is 10⁶ × (model / saved − 1). Each source uses its own finite radius and baseline fraction in the selected filter; flux excludes later variability and lens-light processing."
else:
    weights = np.column_stack((fs * a[:, 0], fs2 * a[:, 1]))
    pred = (c * weights[:, :, None]).sum(axis=1) / weights.sum(axis=1)[:, None] * r.thetaE
    truth = d[["blended_sources_only_x_thetaE", "blended_sources_only_y_thetaE"]].to_numpy() * r.thetaE
    for j, label in enumerate(("x", "y")):
        ax[0].plot(t, truth[:, j], ".", ms=3, label="Saved " + label)
        ax[0].plot(t, pred[:, j], ".", ms=1, label="Model " + label)
        ax[1].plot(t, pred[:, j] - truth[:, j], ".", ms=3, label=label)
    ax[0].set_ylabel("Source-only centroid (mas)")
    ax[1].set_ylabel("Model − saved (mas)")
    ax[1].legend()
    explain = "The residual is model minus saved in each event axis. Centroids contain source light only, weighted by magnified component flux, and exclude lens and ambient light."
ax[0].legend(ncol=2)
ax[1].axhline(0, color="k", lw=0.5)
ax[1].set_xlabel("Simulation day")
caption = f"{name}, {filt}: comparison of a two-source, two-lens event around the epoch with the largest {metric_label} difference over all recorded epochs. Points use recorded epochs within 20 days of that epoch, with no lines across gaps. The BAGLE lens geometry and two Kepler source positions are evaluated by separate per-epoch VBM 5.3.5 BinaryMag2 calls, with a uniform source, Tol=10⁻⁴ and RelTol=10⁻⁶. {explain} No parameters were fitted."
fig.subplots_adjust(bottom=0.25, hspace=0.25)
fig.text(0.08, 0.02, "\n".join(textwrap.wrap(caption, 120)), fontsize=8, va="bottom")
fig.savefig(f"binary_source_{kind}_{name}.png", dpi=170)
print(name, kind, len(d))
