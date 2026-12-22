"""Measure the companion-light indexing error without changing any exporter.

The exact event-plane change is companion_flux/total_flux times the vector
from the planet used by the writer to the actual companion star. All inputs
come from saved Gulls epochs. No magnification is recomputed or fitted.
"""

import argparse
import hashlib
import json
import time
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.parquet as pq
from catalog_render import ROOT, RangeFile, connect
from moving import ZERO_MJD, parallax_ecliptic_position, roman_observer
from sky_astrometry import BANDS, usable_astrometry

OUT = Path(__file__).with_name("companion_astrometry_impact")
COLS = [
    "name",
    "Simulation_time",
    "filt",
    "sigma_astrometric_mas",
    "fractional_total_source_flux",
    "flux_uJy",
    "flux_err_uJy",
    "saturation_flag",
    "Source_mu",
    "Source2_mu",
    "Source_x_thE",
    "Source_y_thE",
    "Source2_x_thE",
    "Source2_y_thE",
]
COLS += [f"lens{i}_{a}_thE" for i in range(4) for a in ("x", "y")]
FP = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()


class ColumnsFile(RangeFile):
    """Cache only requested column chunks, coalescing nearby HTTP ranges."""

    def __init__(self, service):
        super().__init__(service)
        self.blocks = []

    def prefetch_columns(self, group, names):
        spans = []
        for i in range(group.num_columns):
            c = group.column(i)
            if c.path_in_schema not in names:
                continue
            start = min(x for x in (c.dictionary_page_offset, c.data_page_offset) if x is not None and x >= 0)
            spans.append((start, start + c.total_compressed_size))
        merged = []
        for start, end in sorted(spans):
            if merged and start - merged[-1][1] <= 256 * 1024:
                merged[-1] = (merged[-1][0], max(merged[-1][1], end))
            else:
                merged.append((start, end))
        self.blocks = [(a, self.fetch(a, b - a)) for a, b in merged]

    def read(self, n=-1):
        if n < 0:
            raise ValueError("unbounded read")
        for start, data in self.blocks:
            if start <= self.pos and self.pos + n <= start + len(data):
                offset = self.pos - start
                self.pos += n
                return data[offset : offset + n]
        return super().read(n)


def flux_weights(row, d):
    source_mag = np.array([row["Source_" + BANDS[b]] for b in d.filt])
    f0 = 10.0 ** (-0.4 * (np.array([row["Lens_" + BANDS[b]] for b in d.filt]) - source_mag))
    fc = 10.0 ** (-0.4 * (np.array([row["Lens2_" + BANDS[b]] for b in d.filt]) - source_mag))
    return fc / (d.fractional_total_source_flux.to_numpy() + f0 + fc)


def discrepancy(row, d):
    star = next(i + 1 for i in range(int(row.NLens) - 1) if row[f"Planet_{i}_orbtype"] == -1)
    actual = d[[f"lens{star}_x_thE", f"lens{star}_y_thE"]].to_numpy()
    wrong = d[["lens1_x_thE", "lens1_y_thE"]].to_numpy()
    weight = flux_weights(row, d)
    return row.thetaE * weight[:, None] * (actual - wrong), weight, actual


def residual_after_fit(delta, sigma, design, parallax):
    """Remove specified linear freedoms; return residual and fitted coefficients.

    Each parallax coefficient is shared by both sky axes. The other
    columns have one coefficient per axis. This is a diagnostic projection of
    the bug alone, not a fit of the observations or proof of parameter accuracy.
    """
    x = np.asarray(design) / sigma[:, None]
    y = delta / sigma[:, None]
    coef = np.linalg.lstsq(x, y, rcond=None)[0]
    r = y - x @ coef
    if parallax is not None:
        parallax = np.asarray(parallax)
        if parallax.ndim == 2:
            parallax = parallax[:, :, None]
        p = parallax / sigma[:, None, None]
        pc = np.linalg.lstsq(x, p.reshape(len(p), -1), rcond=None)[0]
        pr = (p.reshape(len(p), -1) - x @ pc).reshape(p.shape)
        pi = np.linalg.lstsq(pr.reshape(-1, p.shape[-1]), r.reshape(-1), rcond=None)[0]
        r -= np.einsum("nik,k->ni", pr, pi)
        coef -= np.einsum("aik,k->ai", pc.reshape(len(coef), 2, -1), pi)
        pi = pi.tolist()
    else:
        pi = []
    return r * sigma[:, None], coef, pi


def summarize(delta, sigma):
    a = np.linalg.norm(delta, axis=1)
    z = a / sigma
    return {
        "epochs": len(a),
        "max_mas": float(a.max()),
        "rms_mas": float(np.sqrt(np.mean(a * a))),
        "max_over_axis_sigma": float(z.max()),
        "rms_over_axis_sigma": float(np.sqrt(np.mean(z * z))),
        "sum_squared_over_axis_sigma": float(z @ z),
        **{f"epochs_above_{s:g}_sigma": int(np.sum(z > s)) for s in (0.01, 0.1, 1.0, 3.0)},
    }


def evaluate(row, d):
    d = d.sort_values("Simulation_time").reset_index(drop=True)
    if len(d) != 49488 or not (d.name == row.name).all():
        raise ValueError("wrong saved event identity or epoch count")
    delta, weight, actual = discrepancy(row, d)
    sigma = d.sigma_astrometric_mas.to_numpy()
    valid = usable_astrometry(d) & np.isfinite(delta).all(axis=1) & np.isfinite(sigma) & (sigma > 0)
    if not valid.any():
        return {"name": row.name, "status": "no_usable_epochs", "total_epochs": len(d)}, None
    t = d.Simulation_time.to_numpy()
    band = d.filt.to_numpy()
    indices = np.flatnonzero(valid)
    dt = (t[valid] - np.average(t[valid], weights=1 / sigma[valid] ** 2)) / 365.25
    onehot = np.column_stack([band[valid] == b for b in BANDS]).astype(float)
    obs = roman_observer(ZERO_MJD + row.tref, *parallax_ecliptic_position(row.galactic_l, row.galactic_b))(
        ZERO_MJD + t[valid]
    )
    # Event coordinates are written as x=N, y=E. The sign of a nuisance
    # parallax coefficient does not affect which pattern can be removed.
    designs = {
        "band_position": (onehot, None),
        "band_position_shared_pm_parallax": (np.column_stack((onehot, dt)), obs),
        "free_linear_blend": (np.column_stack((onehot, dt, weight[valid], weight[valid] * dt)), obs),
        "free_blend_with_parallax": (
            np.column_stack((onehot, dt, weight[valid], weight[valid] * dt)),
            np.stack((obs, weight[valid, None] * obs), axis=2),
        ),
    }
    series = {"raw": delta[valid]}
    fits = {}
    for mode, (design, para) in designs.items():
        residual, coef, pi = residual_after_fit(delta[valid], sigma[valid], design, para)
        series[mode] = residual
        fits[mode] = {"coefficients_mas_or_mas_per_year": coef.tolist(), "parallax_coefficients_mas": pi}
    source = d[["Source_x_thE", "Source_y_thE"]].to_numpy()
    star_source_sep = np.linalg.norm(actual - source, axis=1) * row.thetaE / 1000
    host = d[["lens0_x_thE", "lens0_y_thE"]].to_numpy()
    star_host_sep = np.linalg.norm(actual - host, axis=1) * row.thetaE / 1000
    wrong_star_sep = np.linalg.norm(actual - d[["lens1_x_thE", "lens1_y_thE"]].to_numpy(), axis=1) * row.thetaE / 1000
    radii = pd.Series(band).map({"F146": 0.20, "F087": 0.20, "F213": 0.32}).to_numpy()
    result = {
        "name": row.name,
        "runname": row.runname,
        "NLens": int(row.NLens),
        "NSource": int(row.NSource),
        "implementation_sha256": FP,
        "status": "measured",
        "total_epochs": len(d),
        "usable_epochs": int(valid.sum()),
        "dark_companion_all_bands": bool(min(row.Lens2_W146, row.Lens2_Z087, row.Lens2_K213) >= 99),
        "max_companion_flux_fraction": float(weight[valid].max()),
        "companion_source_separation_arcsec_min": float(star_source_sep[valid].min()),
        "companion_source_separation_arcsec_max": float(star_source_sep[valid].max()),
        "companion_host_separation_arcsec_min": float(star_host_sep[valid].min()),
        "companion_host_separation_arcsec_max": float(star_host_sep[valid].max()),
        "epochs_star_source_beyond_aperture_radius": int((star_source_sep[valid] > radii[valid]).sum()),
        "epochs_star_source_beyond_aperture_diameter": int((star_source_sep[valid] > 2 * radii[valid]).sum()),
        "fits": fits,
        "metrics": {m: summarize(x, sigma[valid]) for m, x in series.items()},
    }
    result["bands"] = {}
    for b in BANDS:
        take = band[valid] == b
        if take.any():
            result["bands"][b] = {mode: summarize(x[take], sigma[valid][take]) for mode, x in series.items()}
    epochs = pd.DataFrame(
        {
            "Simulation_time": t,
            "filt": band,
            "usable_astrometry": valid,
            "sigma_axis_mas": sigma,
            "companion_flux_fraction": weight,
            "companion_source_separation_arcsec": star_source_sep,
            "companion_host_separation_arcsec": star_host_sep,
            "wrong_to_actual_companion_separation_arcsec": wrong_star_sep,
            "reference_aperture_radius_arcsec": radii,
        }
    )
    for mode, x in series.items():
        for j, axis in enumerate(("x", "y")):
            v = np.full(len(d), np.nan)
            v[indices] = x[:, j]
            epochs[mode + "_" + axis + "_mas"] = v
    return result, epochs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--name", action="append")
    ap.add_argument("--shards", type=int, default=1)
    ap.add_argument("--shard", type=int, default=0)
    args = ap.parse_args()
    OUT.mkdir(exist_ok=True)
    cache = OUT / "inputs"
    cache.mkdir(exist_ok=True)
    (OUT / "epochs").mkdir(exist_ok=True)
    rows = pd.read_parquet(ROOT / "truth_export/RMDC26_Experienced_Gulls_truth.parquet").set_index("name")
    rows = rows[rows.LensCompanions > 0].sort_index()
    if args.name:
        rows = rows.loc[args.name]
    if not 0 <= args.shard < args.shards:
        raise ValueError("invalid shard")
    rows = rows.iloc[args.shard :: args.shards]
    pf = f = None
    count = 0
    started = time.monotonic()
    for name, row in rows.iterrows():
        output = OUT / (name + ".json")
        if output.exists() and json.loads(output.read_text()).get("implementation_sha256") == FP:
            continue
        path = cache / (name + ".parquet")
        local = Path(__file__).with_name("sky_astrometry_checks") / (name + ".parquet")
        if path.exists():
            d = pd.read_parquet(path)
        elif local.exists() and set(COLS) <= set(pq.ParquetFile(local).schema_arrow.names):
            d = pd.read_parquet(local, columns=COLS)
            d.to_parquet(path, index=False)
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
                        raise ValueError("unexpected row-group identities")
                    mapping[s.min] = i
            f.prefetch_columns(pf.metadata.row_group(mapping[name]), COLS)
            d = pf.read_row_group(mapping[name], columns=COLS, use_threads=False).to_pandas()
            f.blocks = []
            d.to_parquet(path, index=False)
        result, epochs = evaluate(row, d)
        if epochs is not None:
            epochs.to_parquet(OUT / "epochs" / (name + ".parquet"), index=False)
        output.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n")
        count += 1
        if count <= 3 or count % 20 == 0:
            print(
                name,
                "completed",
                count,
                "seconds",
                round(time.monotonic() - started, 1),
                "downloaded_MB",
                round((f.total if f else 0) / 1e6, 1),
                flush=True,
            )
        if args.limit and count >= args.limit:
            break
    print("done", count, "seconds", round(time.monotonic() - started, 1), flush=True)


if __name__ == "__main__":
    main()
