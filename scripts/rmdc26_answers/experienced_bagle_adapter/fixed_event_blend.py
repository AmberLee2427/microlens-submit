"""Fit unrelated blend light while keeping the physical event fixed.

Source image positions/magnifications, lens orbits, absolute lens proper
motion/parallax, and individual stellar fluxes never become fit parameters.
One effective, unlensed star uses the remaining constant photometric flux.
Each filter is tested separately; multiple ambient stars can produce a
color-dependent blended position, so one common sky position is not imposed.
"""

import argparse
import hashlib
import json
import time
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.parquet as pq
from bin_companion_astrometry import average_vectors, split_bins
from catalog_render import ROOT, connect
from moving import ZERO_MJD, parallax_ecliptic_position, roman_observer
from quantify_companion_astrometry import ColumnsFile
from sky_astrometry import BANDS, CODES

BASE = Path(__file__).with_name("companion_astrometry_impact")
OUT = BASE / "fixed_event_blend"
EXTRA = [
    "name",
    "Simulation_time",
    "filt",
    "blended_sources_only_x_thetaE",
    "blended_sources_only_y_thetaE",
    "blended_sources_lensed_x_thetaE",
    "blended_sources_lensed_y_thetaE",
    "photometric_base_true_relative_flux",
]
FP = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()


def fit_star(target, fraction, years, observer, sigma, lens_parallax):
    """Fit an actual flux-weighted star; its absolute parallax is >= 0.

    Star position relative to the FIXED lens sky anchor is a + v*t + c*P(t).
    Because that anchor contains -pi_lens*P(t), c=pi_lens-pi_blend.
    Thus c<=pi_lens; v is the star's motion relative to the fixed anchor.
    The input target is saved_centroid - fixed_component_first_moment/total.
    No unweighted position, drift or parallax columns are present.
    """
    n = len(years)
    a = np.zeros((n, 2, 5))
    a[:, 0, 0] = fraction
    a[:, 1, 1] = fraction
    a[:, 0, 2] = fraction * years
    a[:, 1, 3] = fraction * years
    a[:, :, 4] = fraction[:, None] * observer
    aw = (a / sigma[:, None, None]).reshape(-1, 5)
    yw = (target / sigma[:, None]).reshape(-1)
    scale = np.linalg.norm(aw, axis=0)
    scale[scale == 0] = 1.0
    coeff = np.linalg.lstsq(aw / scale, yw, rcond=None)[0] / scale
    at_bound = bool(coeff[4] > lens_parallax)
    if at_bound:
        # One bound: optimize the other four columns on its boundary.
        coeff[4] = lens_parallax
        coeff[:4] = np.linalg.lstsq(aw[:, :4] / scale[:4], yw - aw[:, 4] * coeff[4], rcond=None)[0] / scale[:4]
    contribution = np.einsum("nik,k->ni", a, coeff)
    return contribution - target, coeff, at_bound


def components(row, d):
    """Fixed first moment, archived target, and measured photometric budget."""
    bands = d.filt.to_numpy()
    smag = np.array([row["Source_" + BANDS[b]] for b in bands])
    f0 = 10 ** (-0.4 * (np.array([row["Lens_" + BANDS[b]] for b in bands]) - smag))
    fc = 10 ** (-0.4 * (np.array([row["Lens2_" + BANDS[b]] for b in bands]) - smag))
    fs = d.fractional_total_source_flux.to_numpy()
    star = next(i + 1 for i in range(int(row.NLens) - 1) if row[f"Planet_{i}_orbtype"] == -1)
    source = d[["blended_sources_only_x_thetaE", "blended_sources_only_y_thetaE"]].to_numpy() * row.thetaE
    host = d[["lens0_x_thE", "lens0_y_thE"]].to_numpy() * row.thetaE
    companion = d[[f"lens{star}_x_thE", f"lens{star}_y_thE"]].to_numpy() * row.thetaE
    planet = d[["lens1_x_thE", "lens1_y_thE"]].to_numpy() * row.thetaE
    fixed_first_moment = fs[:, None] * source + f0[:, None] * host + fc[:, None] * companion
    fixed_flux = fs + f0 + fc
    archived = d[["blended_sources_lensed_x_thetaE", "blended_sources_lensed_y_thetaE"]].to_numpy() * row.thetaE
    archived_rebuilt = (fs[:, None] * source + f0[:, None] * host + fc[:, None] * planet) / fixed_flux[:, None]
    error = float(np.max(np.linalg.norm(archived_rebuilt - archived, axis=1)))
    if error > 1e-5:
        raise ValueError(f"archived centroid control failed: {error} mas")
    source_fraction = np.array([row[f"Obs_{CODES[b]}_fs"] for b in bands])
    # The base flux is the final, non-variable repaired photometric curve.
    # Avoid variable truth because variability never entered saved centroids.
    photometric_total = d.photometric_base_true_relative_flux.to_numpy() / source_fraction
    leftover = photometric_total - fixed_flux
    budget = np.zeros(len(d))
    by_band = {}
    for band in BANDS:
        take = bands == band
        vals = leftover[take]
        value = float(np.median(vals))
        spread = float(np.max(np.abs(vals - value)))
        tolerance = max(1e-5, abs(value) * 1e-6)
        if spread > tolerance:
            raise ValueError(f"nonconstant remaining flux in {band}: {spread} vs {tolerance}")
        if value < -tolerance:
            raise ValueError(f"negative blend budget in {band}: {value}")
        budget[take] = max(value, 0.0)
        by_band[band] = {
            "flux_in_source1_units": max(value, 0.0),
            "max_nonconstant_flux": spread,
            "source_fraction": float(source_fraction[take][0]),
        }
    total = fixed_flux + budget
    # This confirms the blend has not changed the photometric curve.
    phot_error = np.max(np.abs(total * source_fraction - d.photometric_base_true_relative_flux.to_numpy()))
    return (
        fixed_first_moment,
        total,
        budget,
        archived,
        fixed_first_moment / fixed_flux[:, None],
        by_band,
        error,
        float(phot_error),
    )


def evaluate(row, d, diagnostic):
    moment, total, budget, archived, correct, fluxes, control, phot_error = components(row, d)
    usable = diagnostic.usable_astrometry.to_numpy()
    t = d.Simulation_time.to_numpy()
    sigma = diagnostic.sigma_axis_mas.to_numpy()
    years = (t - row.tref) / 365.25
    obs = roman_observer(ZERO_MJD + row.tref, *parallax_ecliptic_position(row.galactic_l, row.galactic_b))(ZERO_MJD + t)
    fraction = budget / total
    fixed_part = moment / total[:, None]
    target = archived - fixed_part
    lens_pi = 1 / row.Lens_Dist
    residual = np.full((len(d), 2), np.nan)
    control_residual = residual.copy()
    fits = {}
    for band in BANDS:
        take = usable & (d.filt.to_numpy() == band)
        if not take.any():
            continue
        rr, coef, bound = fit_star(target[take], fraction[take], years[take], obs[take], sigma[take], lens_pi)
        residual[take] = rr
        # A correctly indexed target controls the existing ambient-light
        # centroid convention, which omits that flux from its denominator.
        cr, control_coef, control_bound = fit_star(
            (correct - fixed_part)[take], fraction[take], years[take], obs[take], sigma[take], lens_pi
        )
        control_residual[take] = cr
        fits[band] = {
            "blend_position_at_tref_event_anchor_mas": coef[:2].tolist(),
            "blend_absolute_mu_mas_per_year": (coef[2:4] + [row.mu_lens_ref_beta, row.mu_lens_ref_lambda]).tolist(),
            "blend_absolute_parallax_mas": float(lens_pi - coef[4]),
            "parallax_at_zero_bound": bound,
            "control_blend_absolute_parallax_mas": float(lens_pi - control_coef[4]),
            "control_parallax_at_zero_bound": control_bound,
        }
    result = {
        "name": row.name,
        "implementation_sha256": FP,
        "status": "measured",
        "usable_epochs": int(usable.sum()),
        "photometry_max_absolute_change": phot_error,
        "saved_centroid_control_max_mas": control,
        "blend_flux_by_band": fluxes,
        "source_lens_parameters_fixed": True,
        "fit_scope": "per_filter_one_effective_unlensed_blend",
        "blend_astrometry_by_band": fits,
    }
    ep = diagnostic[["Simulation_time", "filt", "usable_astrometry", "sigma_axis_mas"]].copy()
    for label, vec in [("fixed_event_blend", residual), ("correct_index_control", control_residual)]:
        for j, axis in enumerate(["x", "y"]):
            ep[label + "_" + axis + "_mas"] = np.nan
            ep.loc[usable, label + "_" + axis + "_mas"] = vec[usable, j]
    bin_rows = []
    for band, g in ep[ep.usable_astrometry].groupby("filt"):
        g = g.sort_values("Simulation_time").reset_index(drop=True)
        for ix in split_bins(g.Simulation_time.to_numpy()):
            b = g.iloc[ix]
            entry = {
                "name": row.name,
                "filt": band,
                "count": len(ix),
                "time_start": float(b.Simulation_time.iloc[0]),
                "time_end": float(b.Simulation_time.iloc[-1]),
                "time_mean": float(b.Simulation_time.mean()),
            }
            for label in ["fixed_event_blend", "correct_index_control"]:
                avg = average_vectors(b[[label + "_x_mas", label + "_y_mas"]].to_numpy(), b.sigma_axis_mas.to_numpy())
                entry.update({label + "_" + k: v for k, v in avg.items()})
            bin_rows.append(entry)
    return result, ep, pd.DataFrame(bin_rows)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--name", action="append")
    args = ap.parse_args()
    OUT.mkdir(exist_ok=True)
    for folder in ["inputs", "epochs", "results", "bins"]:
        (OUT / folder).mkdir(exist_ok=True)
    rows = pd.read_parquet(ROOT / "truth_export/RMDC26_Experienced_Gulls_truth.parquet").set_index("name")
    rows = rows[rows.LensCompanions > 0].sort_index()
    if args.name:
        rows = rows.loc[args.name]
    pf = f = None
    count = 0
    started = time.monotonic()
    for name, row in rows.iterrows():
        output = OUT / "results" / (name + ".json")
        if output.exists() and json.loads(output.read_text()).get("implementation_sha256") == FP:
            continue
        path = OUT / "inputs" / (name + ".parquet")
        if path.exists():
            extra = pd.read_parquet(path)
        else:
            if pf is None:
                service, _ = connect()
                f = ColumnsFile(service)
                pf = pq.ParquetFile(f)
                k = pf.schema_arrow.names.index("name")
                mapping = {}
                for i in range(pf.num_row_groups):
                    s = pf.metadata.row_group(i).column(k).statistics
                    if not s or s.min != s.max or s.min in mapping:
                        raise ValueError("row group identity mismatch")
                    mapping[s.min] = i
            f.prefetch_columns(pf.metadata.row_group(mapping[name]), EXTRA)
            extra = pf.read_row_group(mapping[name], columns=EXTRA, use_threads=False).to_pandas()
            f.blocks = []
            extra.to_parquet(path, index=False)
        cached = (
            pd.read_parquet(BASE / "inputs" / (name + ".parquet"))
            .sort_values(["Simulation_time", "filt"])
            .reset_index(drop=True)
        )
        extra = extra.sort_values(["Simulation_time", "filt"]).reset_index(drop=True)
        if len(extra) != 49488 or not (extra.name == name).all():
            raise ValueError("wrong event")
        if not np.array_equal(
            extra[["Simulation_time", "filt"]].to_numpy(), cached[["Simulation_time", "filt"]].to_numpy()
        ):
            raise ValueError("epoch join mismatch")
        d = cached.copy()
        for c in EXTRA:
            if c not in d:
                d[c] = extra[c]
        diagnostic = (
            pd.read_parquet(BASE / "epochs" / (name + ".parquet"))
            .sort_values(["Simulation_time", "filt"])
            .reset_index(drop=True)
        )
        try:
            result, ep, bins = evaluate(row, d, diagnostic)
            ep.to_parquet(OUT / "epochs" / (name + ".parquet"), index=False)
            bins.to_parquet(OUT / "bins" / (name + ".parquet"), index=False)
        except Exception as error:
            result = {
                "name": name,
                "implementation_sha256": FP,
                "status": "unresolved",
                "reason": f"{type(error).__name__}: {error}",
            }
        output.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n")
        count += 1
        print(
            name,
            result["status"],
            result.get("reason", ""),
            round(time.monotonic() - started, 1),
            "seconds",
            flush=True,
        )
        if args.limit and count >= args.limit:
            break


if __name__ == "__main__":
    main()
