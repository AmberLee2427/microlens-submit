"""Compare stock VBM's Kepler light curve and astrometry with saved Gulls."""

import json
from pathlib import Path

import matplotlib
import numpy as np
import pandas as pd

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from high_level import to_vbm
from moving import ZERO_MJD, ecliptic_position, kepler_axis, make_model, roman_observer, to_vbm_epochs
from paths import ROOT


def compare(event):
    r = (
        pd.read_parquet(ROOT / "truth_export/RMDC26_Experienced_Gulls_truth.parquet")
        .set_index("name")
        .loc[f"RMDC26_{event:06d}"]
    )
    d = pd.read_parquet(f"event{event}_truth.parquet").sort_values("Simulation_time").reset_index(drop=True)
    t = ZERO_MJD + d.Simulation_time.to_numpy()
    ref = ZERO_MJD + r.tref
    m = make_model(
        r,
        r.Source_W146,
        roman_observer(ref, *ecliptic_position(r.ra_deg, r.dec_deg)),
        kepler_axis(r),
        centering="archived",
    )
    vbm, p = to_vbm(m, t)
    # The astrometric routine reads four additional inputs and mutates pai2 by
    # 1.01e-10 per epoch. Short independent calls limit this stock VBM drift.
    ap = p + [-r.thetaE / m.tE * 365.25, 0.0, -np.linalg.norm(m.pi_ne) * r.thetaE, r.thetaE]
    result = np.concatenate(
        [
            np.asarray(vbm.BinaryAstroLightCurveKepler(ap, (t[i : i + 32] - 49999.5).tolist()))
            for i in range(0, len(t), 32)
        ],
        axis=1,
    )
    if vbm.parallaxextrapolation or not np.isfinite(result).all():
        raise ValueError("invalid VBM output or observer extrapolation")
    _, low = to_vbm_epochs(m, t)
    geo = result[[5, 6, 7]] - low[:, [2, 3, 0]].T
    c = (result[1] + 1j * result[2]) * (-complex(*m.muRel_hat))
    truth_c = (d.lensed_Source_x_thE.to_numpy() + 1j * d.lensed_Source_y_thE.to_numpy()) * r.thetaE
    error = c - truth_c
    flux = 1 + d.fs1.to_numpy() * (result[0] - 1)
    frac = flux / d.true_relative_flux.to_numpy() - 1

    def stats(x):
        return {"rms": float(np.sqrt(np.mean(np.abs(x) ** 2))), "max_abs": float(np.max(np.abs(x)))}

    out = {
        "event": event,
        "epochs": len(t),
        "source_and_separation_error_thetaE": stats(geo),
        "magnification_minus_saved": stats(result[0] - d.Source_mu.to_numpy()),
        "fractional_flux_residual": stats(frac),
        "centroid_vector_error_mas_relative_barycenter": stats(error),
    }
    Path(f"event{event}_high_level_metrics.json").write_text(json.dumps(out, indent=2) + "\n")
    print(json.dumps(out, indent=2), flush=True)
    if event == 189:
        x = d.Simulation_time.to_numpy() - r.tref
        fig, ax = plt.subplots(4, 1, figsize=(10, 10), sharex=True, gridspec_kw={"height_ratios": [2, 1, 2, 1]})
        ax[0].plot(x, d.true_relative_flux, ".", ms=1, label="Saved Gulls")
        ax[0].plot(x, flux, ".", ms=0.7, label="BAGLE → stock VBM")
        ax[0].set_ylabel("Relative flux")
        ax[0].legend()
        ax[1].plot(x, frac * 1e6, ".", ms=1)
        ax[1].set_ylabel("Flux residual (ppm)")
        ax[2].plot(x, truth_c.real, ".", ms=1, label="Saved x")
        ax[2].plot(x, truth_c.imag, ".", ms=1, label="Saved y")
        ax[2].plot(x, c.real, ".", ms=0.7, label="VBM x")
        ax[2].plot(x, c.imag, ".", ms=0.7, label="VBM y")
        ax[2].set_ylabel("Centroid (mas)")
        ax[2].legend(ncol=2)
        ax[3].plot(x, error.real, ".", ms=1, label="x")
        ax[3].plot(x, error.imag, ".", ms=1, label="y")
        ax[3].set_ylabel("Centroid residual (mas)")
        ax[3].set_xlabel("Simulation day − reference day")
        ax[3].legend()
        fig.tight_layout(rect=(0, 0.13, 1, 1))
        fig.text(
            0.06,
            0.015,
            "Event 189: validation of the BAGLE-to-VBM Kepler conversion against saved Gulls. Points show all 49,488 epochs;\nno parameters were fitted. Flux residual = (VBM / saved − 1) × 10⁶. Centroids are source-only relative to the lens\nbarycenter in event x/y; residual = VBM − saved. VBM 5.3.5 uses BinaryAstroLightCurveKepler, Tol=1e−4,\nRelTol=1e−6, minannuli=1 and uniform brightness. Archived centering includes an extra reference-primary offset.",
            fontsize=8,
        )
        fig.savefig("event189_high_level.png", dpi=170)
        plt.close(fig)
    return out


if __name__ == "__main__":
    import sys

    compare(int(sys.argv[1]) if len(sys.argv) > 1 else 189)
