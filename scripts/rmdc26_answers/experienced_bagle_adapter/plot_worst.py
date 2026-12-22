"""Create captioned, observation-time comparisons for ranked event checkpoints."""

import json
import sys

import matplotlib
import numpy as np
import pandas as pd
import pyarrow.parquet as pq

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from catalog_render import ROOT, RangeFile
from gdrive.auth import connect
from high_level import source_centroid, to_vbm
from moving import ZERO_MJD, kepler_axis, make_model, parallax_ecliptic_position, roman_observer

name = sys.argv[1]
kind = sys.argv[2]
res = json.load(open("catalog_results/" + name + ".json"))
key = "fractional_flux_ppm" if kind == "photometry" else "centroid_vector_mas"
tm = res[key]["worst_time"]
filt = res[key]["worst_filter"]
service, _ = connect()
f = RangeFile(service)
pf = pq.ParquetFile(f)
i = res["row_group"]
f.prefetch(pf.metadata.row_group(i))
cols = [
    "name",
    "Simulation_time",
    "filt",
    "Source_mu",
    "fs1",
    "true_relative_flux",
    "lensed_Source_x_thE",
    "lensed_Source_y_thE",
]
d = (
    pf.read_row_group(i, columns=cols, use_threads=False)
    .to_pandas()
    .sort_values("Simulation_time")
    .reset_index(drop=True)
)
r = pd.read_parquet(ROOT / "truth_export/RMDC26_Experienced_Gulls_truth.parquet").set_index("name").loc[name]
ref = ZERO_MJD + r.tref
m = make_model(
    r,
    r.Source_W146,
    roman_observer(ref, *parallax_ecliptic_position(r.galactic_l, r.galactic_b)),
    kepler_axis(r),
    centering="archived",
)
# Window follows the season containing the worst epoch, without joining gaps.
t = d.Simulation_time.to_numpy()
if kind == "astrometry":
    d = d[(t >= tm - 20) & (t <= tm + 20)].reset_index(drop=True)
else:
    gaps = np.flatnonzero(np.diff(t) > 0.5)
    bounds = np.r_[0, gaps + 1, len(t)]
    j = np.searchsorted(bounds, np.searchsorted(t, tm), side="right") - 1
    lo, hi = bounds[j], bounds[j + 1]
    d = d.iloc[lo:hi].reset_index(drop=True)
t = d.Simulation_time.to_numpy()
bounds = np.r_[0, np.flatnonzero(np.diff(t) > 0.5) + 1, len(t)]
grids = [np.linspace(t[lo], t[hi - 1], max(10, 3 * (hi - lo))) for lo, hi in zip(bounds[:-1], bounds[1:])]
grid = np.concatenate(grids)
all_t = np.r_[ZERO_MJD + t, ZERO_MJD + grid]
v, p = to_vbm(m, all_t)
a, c = source_centroid(m, v, p, all_t, r.thetaE)
aobs, agrid = a[: len(t)], a[len(t) :]
cobs, cgrid = c[: len(t)], c[len(t) :]
truth = np.column_stack((d.lensed_Source_x_thE, d.lensed_Source_y_thE)) * r.thetaE
if kind == "photometry":
    mask = d.filt.to_numpy() == filt
    fs = float(r["Obs_" + str({"F146": 0, "F087": 1, "F213": 2}[filt]) + "_fs"])
    baseline = fs
    pred = 1 + fs * (aobs[mask] - 1)
    saved = d.true_relative_flux.to_numpy()[mask]
    err = (pred / saved - 1) * 1e6
    fig, ax = plt.subplots(2, 1, figsize=(10, 7), sharex=True, gridspec_kw={"height_ratios": [2, 1]})
    ax[0].plot(grid, 1 + baseline * (agrid - 1), color="C1", lw=1, label="BAGLE → VBM, fine grid")
    ax[0].plot(t[mask], saved, ".", ms=2, color="C0", label="Saved original Gulls")
    ax[0].set_ylabel("Relative flux")
    ax[0].legend()
    ax[1].plot(t[mask], err, ".", ms=2)
    ax[1].axhline(0, c="k", lw=0.5)
    ax[1].set_ylabel("Residual (ppm)")
    ax[1].set_xlabel("Simulation day")
    caption = f"{name}: a flux comparison after correcting the observer projection, in {filt}. Points are saved original noiseless flux; the line is the BAGLE-to-VBM prediction on a fine grid in the observing season containing the worst epoch. The lower panel is 10⁶ × (model / saved − 1) at observation times. Flux uses the full-precision saved {filt} baseline source fraction; the original baseline precedes variability and any later lens-light repair. VBM 5.3.5 uses archived centering, a uniform source, Tol=10⁻⁴, RelTol=10⁻⁶ and 32-epoch astrometry calls. No parameters were fitted."
else:
    err = cobs - truth
    fig, ax = plt.subplots(2, 1, figsize=(10, 8), gridspec_kw={"height_ratios": [2, 1]})
    offset = 0
    for segment in grids:
        cg = cgrid[offset : offset + len(segment)]
        ax[0].plot(cg[:, 0], cg[:, 1], color="C1", lw=1, label="BAGLE → VBM, fine grid" if offset == 0 else None)
        offset += len(segment)
    ax[0].plot(truth[:, 0], truth[:, 1], ".", color="C0", ms=1, label="Saved Gulls")
    ax[0].set_xlabel("Event x (mas)")
    ax[0].set_ylabel("Event y (mas)")
    ax[0].legend()
    ax[1].plot(t, err[:, 0], ".", ms=3, label="x")
    ax[1].plot(t, err[:, 1], ".", ms=3, label="y")
    ax[1].plot(t, np.linalg.norm(err, axis=1), ".", ms=3, label="vector norm")
    ax[1].axhline(0, c="k", lw=0.5)
    ax[1].set_xlabel("Simulation day")
    ax[1].set_ylabel("Model − saved (mas)")
    ax[1].legend(ncol=3)
    caption = f"{name}: a source-centroid comparison after correcting the observer projection. The upper panel compares the saved source-image centroid (points) with the BAGLE-to-VBM path (fine-grid line) within 20 days of the worst epoch; gaps longer than 0.5 day are not joined. The lower panel gives model minus saved components and their nonnegative vector norm at observation times. Both centroids are source light only, relative to the lens barycenter; lens light and ambient blends are excluded. Event axes are retained without asserting sky-axis labels. VBM 5.3.5 uses archived centering, a uniform source, Tol=10⁻⁴, RelTol=10⁻⁶ and 32-epoch calls. No parameters were fitted."
import textwrap

fig.subplots_adjust(bottom=0.24, hspace=0.3)
fig.text(0.08, 0.025, "\n".join(textwrap.wrap(caption, 125)), fontsize=8, va="bottom")
fig.savefig(f"{kind}_corrected_{name}.png", dpi=170)
plt.close(fig)
print("saved", kind, name, "season epochs", len(t), "filter", filt)
