import json
from pathlib import Path

import matplotlib
import numpy as np
import pandas as pd

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from moving import *
from paths import ROOT

r = pd.read_parquet(ROOT / "truth_export/RMDC26_Experienced_Gulls_truth.parquet").set_index("name").loc["RMDC26_000189"]
d = pd.read_parquet("event189_truth.parquet").sort_values("Simulation_time").reset_index(drop=True)
# Compare every saved epoch at its native observation time.
t = ZERO_MJD + d.Simulation_time.to_numpy()
ref = ZERO_MJD + r.tref
m = make_model(r, r.Source_W146, roman_observer(ref, *ecliptic_position(r.ra_deg, r.dec_deg)), kepler_axis(r))
engine, params = to_vbm_epochs(m, t)
engine.astrometry = True
src, l1, l2 = m.get_complex_pos(t)
axis = l2 - l1
direction = axis / abs(axis)
q = float(m.m2 / m.m1)
# The native source is barycentric; the generator adds the reference primary
# offset once more before BinaryMag2 and returns the centroid about the COM.
ref_axis = kepler_axis(r)(np.array([ref]))[0]
delta = -q / (1 + q) * complex(*ref_axis)
shift = delta * np.conj(direction)
correct_amp = np.empty(len(t))
native_amp = np.empty(len(t))
correct_c = np.empty(len(t), complex)
native_c = np.empty(len(t), complex)
for k, p in enumerate(params):
    correct_amp[k] = engine.BinaryMag2(*p)
    correct_c[k] = (l1[k] + q * l2[k]) / (1 + q) + direction[k] * complex(engine.astrox1, engine.astrox2) - l1[k]
    pp = p.copy()
    pp[2] += shift[k].real
    pp[3] += shift[k].imag
    native_amp[k] = engine.BinaryMag2(*pp)
    native_c[k] = direction[k] * complex(engine.astrox1, engine.astrox2)
d["model_A"] = correct_amp
d["native_calculation_A"] = native_amp
# Saved lensed centroid is about COM. Correct adapter centroid is about primary.
truth_c = (d.lensed_Source_x_thE.to_numpy() + 1j * d.lensed_Source_y_thE.to_numpy()) - (
    d.lens0_x_thE.to_numpy() + 1j * d.lens0_y_thE.to_numpy()
)
native_rel = native_c - (d.lens0_x_thE.to_numpy() + 1j * d.lens0_y_thE.to_numpy())
d["centroid_dx_mas"] = (correct_c - truth_c).real * r.thetaE
d["centroid_dy_mas"] = (correct_c - truth_c).imag * r.thetaE
d["native_dx_mas"] = (native_rel - truth_c).real * r.thetaE
d["native_dy_mas"] = (native_rel - truth_c).imag * r.thetaE
fs = d.fs1.to_numpy()
d["model_flux"] = 1 + fs * (correct_amp - 1)
d["native_flux"] = 1 + fs * (native_amp - 1)
d["model_final_flux"] = (
    d.model_flux + (d.photometric_base_true_relative_flux - d.true_relative_flux) + d.variability_truth_delta
)
source_rel = src - l1
truth_source = (d.Source_x_thE - d.lens0_x_thE).to_numpy() + 1j * (d.Source_y_thE - d.lens0_y_thE).to_numpy()
truth_axis = (d.lens1_x_thE - d.lens0_x_thE).to_numpy() + 1j * (d.lens1_y_thE - d.lens0_y_thE).to_numpy()
obs = m.observer_ne(t)
pn, pe = m.pi_ne
shifts = np.column_stack((-pn * obs[:, 0] - pe * obs[:, 1], -pe * obs[:, 0] + pn * obs[:, 1]))
ts = d[["parallax_shift_t", "parallax_shift_u"]].to_numpy()


def stats(x):
    x = np.asarray(x)
    return {
        "rms": float(np.sqrt(np.mean(x * x))),
        "max_abs": float(np.max(abs(x))),
        "p95_abs": float(np.percentile(abs(x), 95)),
    }


metrics = {
    "sample_epochs": len(d),
    "total_epochs": 49488,
    "reference_primary_offset_thetaE": [delta.real, delta.imag],
    "source_geometry_thetaE": stats(abs(source_rel - truth_source)),
    "axis_thetaE": stats(abs(axis - truth_axis)),
    "parallax_shift_thetaE": stats(shifts - ts),
    "physical_A_minus_saved": stats(correct_amp - d.Source_mu),
    "native_calculation_A_minus_saved": stats(native_amp - d.Source_mu),
    "physical_flux_minus_original": stats(d.model_flux - d.true_relative_flux),
    "native_flux_minus_original": stats(d.native_flux - d.true_relative_flux),
    "physical_final_flux_minus_saved": stats(d.model_final_flux - d.true_relative_flux_replay),
    "centroid_vector_error_mas": stats(abs(correct_c - truth_c) * r.thetaE),
    "native_centroid_vector_error_mas": stats(abs(native_rel - truth_c) * r.thetaE),
    "saved_source_centroid_agreement_thetaE": stats(
        abs(
            (d.blended_sources_only_x_thetaE - d.lensed_Source_x_thE)
            + 1j * (d.blended_sources_only_y_thetaE - d.lensed_Source_y_thE)
        )
    ),
    "time_range_simulation_day": [float(d.Simulation_time.min()), float(d.Simulation_time.max())],
}
Path("validation_metrics.json").write_text(json.dumps(metrics, indent=2) + "\n")
print(json.dumps(metrics, indent=2), flush=True)
d.to_parquet("event189_comparison.parquet", index=False)
fig, axs = plt.subplots(2, 1, figsize=(10, 7), sharex=True, gridspec_kw={"height_ratios": [2, 1]})
x = d.Simulation_time - r.tref
axs[0].plot(x, d.true_relative_flux, ".", ms=2, label="Saved original Gulls")
axs[0].plot(x, d.model_flux, ".", ms=1, label="Adapter / VBM")
axs[0].set_ylabel("Relative flux")
axs[0].legend()
axs[1].plot(x, d.model_flux - d.true_relative_flux, ".", ms=2, label="Adapter − saved")
axs[1].plot(x, d.native_flux - d.true_relative_flux, ".", ms=1, label="Native offset − saved")
axs[1].axhline(0, color="k", lw=0.5)
axs[1].set_ylabel("Flux difference")
axs[1].set_xlabel("Simulation day − reference day")
axs[1].legend()
fig.tight_layout()
fig.savefig("event189_photometry.png", dpi=170)
plt.close(fig)
fig, axs = plt.subplots(2, 2, figsize=(10, 7))
axs[0, 0].plot(truth_c.real * r.thetaE, truth_c.imag * r.thetaE, ".", ms=2, label="Saved source centroid")
axs[0, 0].plot(correct_c.real * r.thetaE, correct_c.imag * r.thetaE, ".", ms=1, label="Adapter / VBM")
axs[0, 0].set_xlabel("Event x relative to primary (mas)")
axs[0, 0].set_ylabel("Event y relative to primary (mas)")
axs[0, 0].legend()
for j, (component, label) in enumerate([("x", "x"), ("y", "y")]):
    ax = axs.flat[j + 1]
    ax.plot(x, d["centroid_d" + component + "_mas"], ".", ms=2, label="Adapter − saved")
    ax.plot(x, d["native_d" + component + "_mas"], ".", ms=1, label="Native offset − saved")
    ax.axhline(0, color="k", lw=0.5)
    ax.set_xlabel("Simulation day − reference day")
    ax.set_ylabel(label + " difference (mas)")
    ax.legend()
axs[1, 1].axis("off")
fig.tight_layout()
fig.savefig("event189_astrometry.png", dpi=170)
