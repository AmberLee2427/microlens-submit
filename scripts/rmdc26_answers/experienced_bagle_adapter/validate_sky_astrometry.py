"""Check usable absolute astrometry without rerunning the whole catalog.

Saved-image controls isolate blending and sky transforms at every epoch.
Separate, parameter-derived VBM evaluations also check the complete chain at
sampled usable epochs in each filter. No source/lens position is read by those
predictions. The three/four-lens calculations still bypass BAGLE.
"""

import argparse
import importlib.metadata
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.parquet as pq
import VBMicrolensing
from binary_sources import evaluate_components, make_binary_source_model
from catalog_render import ROOT, RangeFile, connect
from hierarchy_epoch_control import predict
from high_level import source_centroid, to_vbm
from moving import ZERO_MJD, kepler_axis, make_model, parallax_ecliptic_position, roman_observer
from sky_astrometry import BANDS, blend, sky_coordinates, tangent_residual_mas, usable_astrometry

OUT = Path(__file__).with_name("sky_astrometry_checks")
COLS = [
    "name",
    "Simulation_time",
    "filt",
    "saturation_flag",
    "flux_uJy",
    "flux_err_uJy",
    "ecliptic_lambda_noiseless_deg",
    "ecliptic_beta_noiseless_deg",
    "true_RA_deg",
    "true_Dec_deg",
    "blended_sources_only_x_thetaE",
    "blended_sources_only_y_thetaE",
    "blended_sources_lensed_x_thetaE",
    "blended_sources_lensed_y_thetaE",
    "fractional_total_source_flux",
]
COLS += [f"{s}_{k}" for s in ("Source", "Source2") for k in ("mu", "x_thE", "y_thE")]
COLS += [f"lensed_{s}_{a}_thE" for s in ("Source", "Source2") for a in ("x", "y")]
COLS += [f"lens{i}_{a}_thE" for i in range(4) for a in ("x", "y")]


def vectors(d, prefix):
    return d[[prefix + "_x_thE", prefix + "_y_thE"]].to_numpy()


def metrics(delta, mask):
    a = np.linalg.norm(delta[mask], axis=1)
    return {"epochs": len(a), "max_mas": float(a.max()), "rms_mas": float(np.sqrt(np.mean(a * a)))}


def independent(row, data):
    """Return lens positions, magnifications and image centroids from parameters."""
    t = ZERO_MJD + data.Simulation_time.to_numpy()
    obs = roman_observer(ZERO_MJD + row.tref, *parallax_ecliptic_position(row.galactic_l, row.galactic_b))
    if row.NLens == 2:
        orbit = kepler_axis(row)
        axis = orbit(t)
        q = row.Planet_0_q
        lenses = np.stack((-q / (1 + q) * axis, axis / (1 + q)), axis=1)
        if row.NSource == 1:
            model = make_model(row, row.Source_W146, obs, orbit, centering="archived")
            engine, pars = to_vbm(model, t)
            mag, centroid = source_centroid(model, engine, pars, t, row.thetaE)
            return lenses, mag[:, None], centroid[:, None, :] / row.thetaE, "BAGLE to stock high-level VBM"
        model, source_orbit, source_q = make_binary_source_model(row, obs)
        mag, centroid = evaluate_components(model, source_orbit, source_q, row.Source2_rho, t)
        return lenses, mag, centroid, "BAGLE lens trajectory with private binary-source composition"
    lenses, sources, _ = predict(row, data.Simulation_time.to_numpy())
    ns, nl = int(row.NSource), int(row.NLens)
    mass = np.array([1.0] + [row[f"Planet_{i}_q"] for i in range(nl - 1)])
    mag = np.empty((len(data), ns))
    cent = np.empty((len(data), ns, 2))
    v = VBMicrolensing.VBMicrolensing()
    v.SetMethod(VBMicrolensing.VBMicrolensing.Method.Nopoly)
    v.Tol, v.RelTol, v.a1, v.astrometry = 1e-4, 1e-6, 0.0, True
    for k, band in enumerate(data.filt):
        for j in range(ns):
            rho = row.rho if j == 0 else row.Source2_rho
            dist = np.linalg.norm(lenses[k] - sources[k, j], axis=1) / np.sqrt(mass)
            i = int(np.argmin(dist))
            if dist[i] < 10 and row[f"Source" + ("2" if j else "") + "_" + BANDS[band]] < 40:
                v.SetLensGeometry(np.column_stack((lenses[k], mass)).ravel().tolist())
                mag[k, j] = v.MultiMag2(*sources[k, j], rho)
                cent[k, j] = [v.astrox1, v.astrox2]
            else:
                mag[k, j] = v.ESPLMag2(float(dist[i]), rho / np.sqrt(mass[i]))
                delta = sources[k, j] - lenses[k, i]
                cent[k, j] = lenses[k, i] + v.astrox1 * np.sqrt(mass[i]) * delta / np.linalg.norm(delta)
    if not np.isfinite(mag).all() or not np.isfinite(cent).all() or np.any(mag <= 0):
        raise ValueError("invalid VBM output")
    return lenses, mag, cent, "independent hierarchy and low-level VBM; not BAGLE"


def check(row, d):
    d = d.sort_values("Simulation_time").reset_index(drop=True)
    mask = usable_astrometry(d)
    if not mask.any():
        raise ValueError("no usable astrometry")
    ns, nl = int(row.NSource), int(row.NLens)
    lenses = np.stack([vectors(d, f"lens{i}") for i in range(nl)], axis=1)
    sources = ("Source",) if ns == 1 else ("Source", "Source2")
    mags = np.column_stack([d[s + "_mu"] for s in sources])
    cent = np.stack([vectors(d, "lensed_" + s) for s in sources], axis=1)
    source, blended = blend(row, d.filt, mags, cent, lenses)
    saved_source = d[["blended_sources_only_x_thetaE", "blended_sources_only_y_thetaE"]].to_numpy()
    saved_blend = d[["blended_sources_lensed_x_thetaE", "blended_sources_lensed_y_thetaE"]].to_numpy()
    ecl, eq = sky_coordinates(row, d.Simulation_time.to_numpy(), blended)
    truth_ecl = d[["ecliptic_lambda_noiseless_deg", "ecliptic_beta_noiseless_deg"]].to_numpy()
    truth_eq = d[["true_RA_deg", "true_Dec_deg"]].to_numpy()
    result = {
        "name": row.name,
        "total_epochs": len(d),
        "usable_epochs": int(mask.sum()),
        "excluded_saturated": int((d.saturation_flag != 0).sum()),
        "excluded_low_snr_or_invalid_error": int((~mask & (d.saturation_flag == 0)).sum()),
        "saved_image_control_source_blend": metrics((source - saved_source) * row.thetaE, mask),
        "saved_image_control_with_lens_light": metrics((blended - saved_blend) * row.thetaE, mask),
        "saved_image_control_ecliptic": metrics(tangent_residual_mas(ecl, truth_ecl), mask),
        "saved_image_control_radec": metrics(tangent_residual_mas(eq, truth_eq), mask),
    }
    if row.LensCompanions > 0:
        slot = next(i + 1 for i in range(nl - 1) if row[f"Planet_{i}_orbtype"] == -1)
        _, physically_placed = blend(row, d.filt, mags, cent, lenses, companion_index=slot)
        result["companion_lens_index_from_orbit_type"] = slot
        result["correct_companion_placement_vs_saved_mas"] = metrics(
            (physically_placed - saved_blend) * row.thetaE, mask
        )
        result["sky_comparison_purpose"] = (
            "diagnose the archived wrong placement of companion-star light; not a physical-centroid validation"
        )
    else:
        result["sky_comparison_purpose"] = "validate the released full-light sky centroid without an aperture model"
    # Each filter is represented across the campaign, at peak magnification,
    # near tref, and where the saved-image sky control differs the most.
    indices = []
    delta = np.linalg.norm(tangent_residual_mas(eq, truth_eq), axis=1)
    for band in BANDS:
        ix = np.flatnonzero(mask & (d.filt.to_numpy() == band))
        if len(ix):
            indices.extend(ix[np.linspace(0, len(ix) - 1, 11, dtype=int)])
            indices += [
                ix[np.argmax(mags[ix].max(axis=1))],
                ix[np.argmin(abs(d.Simulation_time.to_numpy()[ix] - row.tref))],
                ix[np.argmax(delta[ix])],
            ]
    ix = np.unique(indices)
    sample = d.iloc[ix]
    ll, mm, cc, path = independent(row, sample)
    ss, bb = blend(row, sample.filt, mm, cc, ll)
    ee, qq = sky_coordinates(row, sample.Simulation_time.to_numpy(), bb)
    all_sample = np.ones(len(ix), bool)
    result.update(
        independent_path=path,
        independent_epochs=len(ix),
        independent_source_only=metrics((ss - saved_source[ix]) * row.thetaE, all_sample),
        independent_with_lens_light=metrics((bb - saved_blend[ix]) * row.thetaE, all_sample),
        independent_ecliptic=metrics(tangent_residual_mas(ee, truth_ecl[ix]), all_sample),
        independent_radec=metrics(tangent_residual_mas(qq, truth_eq[ix]), all_sample),
    )
    out = pd.DataFrame({"Simulation_time": sample.Simulation_time.to_numpy(), "filt": sample.filt.to_numpy()})
    out[["model_ra_deg", "model_dec_deg"]] = qq
    out[["truth_ra_deg", "truth_dec_deg"]] = truth_eq[ix]
    out[["dra_cosdec_mas", "ddec_mas"]] = tangent_residual_mas(qq, truth_eq[ix])
    out.to_csv(OUT / (row.name + "_samples.csv"), index=False)
    return result


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--name", action="append")
    args = ap.parse_args()
    names = args.name or ["RMDC26_000189", "RMDC26_000244", "RMDC26_000726", "RMDC26_000219", "RMDC26_001267"]
    OUT.mkdir(exist_ok=True)
    rows = pd.read_parquet(ROOT / "truth_export/RMDC26_Experienced_Gulls_truth.parquet").set_index("name")
    service = f = pf = None
    results = []
    for name in names:
        path = OUT / (name + ".parquet")
        local = Path(f'event{int(name.split("_")[1])}_truth.parquet')
        if not path.exists():
            if local.exists() and set(COLS) <= set(pq.ParquetFile(local).schema_arrow.names):
                d = pd.read_parquet(local, columns=COLS)
            else:
                if pf is None:
                    service, _ = connect()
                    f = RangeFile(service)
                    pf = pq.ParquetFile(f)
                k = pf.schema_arrow.names.index("name")
                groups = [
                    i
                    for i in range(pf.num_row_groups)
                    if (s := pf.metadata.row_group(i).column(k).statistics) and s.min == s.max == name
                ]
                if len(groups) != 1:
                    raise ValueError("row-group identity mismatch")
                f.prefetch(pf.metadata.row_group(groups[0]))
                d = pf.read_row_group(groups[0], columns=COLS, use_threads=False).to_pandas()
                f.cache = None
            if len(d) != 49488 or not (d.name == name).all():
                raise ValueError("unexpected event data")
            d.to_parquet(path, index=False)
        else:
            d = pd.read_parquet(path)
        result = check(rows.loc[name], d)
        (OUT / (name + ".json")).write_text(json.dumps(result, indent=2, allow_nan=False) + "\n")
        results.append(result)
        print(json.dumps(result), flush=True)
    (OUT / "summary.json").write_text(
        json.dumps(
            {
                "VBM_version": importlib.metadata.version("VBMicrolensing"),
                "hf_card": "https://huggingface.co/datasets/RGES-PIT/Experienced/blob/main/README.md",
                "mask": "unsaturated and final per-epoch photometric flux/error >=5",
                "scope": "saved-image controls at every usable epoch; parameter-derived predictions at sampled usable epochs",
                "events": results,
            },
            indent=2,
        )
        + "\n"
    )


if __name__ == "__main__":
    main()
