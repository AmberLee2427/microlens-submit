"""Plot one saved-geometry method control with a standalone caption."""

import json
import textwrap

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

j = json.load(open("RMDC26_000243_multilens_epoch_control.json"))
ref = j["full_pass_worst"]["saved_magnification"]
methods = j["fresh_engine_methods"]
names = list(methods)
values = [methods[k] for k in names]
fig, ax = plt.subplots(1, 2, figsize=(10, 5.8))
ax[0].scatter(names, values, s=45)
ax[0].axhline(ref, color="black", lw=1, label="Saved original")
ax[0].set_yscale("log")
ax[0].set_ylabel("Magnification")
ax[0].legend()
ax[1].scatter(names, [abs(v - ref) for v in values], s=45)
ax[1].set_yscale("log")
ax[1].set_ylabel("|VBM − saved| magnification")
caption = "Event RMDC26_000243: VBM method control at simulation day 429.3900849532156 for the first of two sources. Each point is a fresh VBMicrolensing 5.3.5 engine evaluated at the saved source and three-lens positions, with the saved uniform-source radius, Tol=10⁻⁴ and RelTol=10⁻⁶. The black line is the original saved component magnification. The left panel shows magnification; the right panel shows absolute difference from the saved value. Both vertical axes are logarithmic. Nopoly reproduces the extreme result in three fresh engines; Singlepoly and Multipoly return values near the saved result. This uses saved geometry and does not validate the BAGLE adapter or authenticate the original executable."
fig.subplots_adjust(bottom=0.34, wspace=0.4)
fig.text(0.08, 0.025, "\n".join(textwrap.wrap(caption, 113)), fontsize=8, va="bottom")
fig.savefig("multilens_methods_RMDC26_000243.png", dpi=170)
