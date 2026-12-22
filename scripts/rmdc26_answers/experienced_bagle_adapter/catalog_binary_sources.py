"""Checkpoint full-epoch binary-source comparisons using per-epoch VBM geometry."""

import argparse
import hashlib
import inspect
import json
import time
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.parquet as pq
from binary_sources import evaluate_components, make_binary_source_model
from catalog_render import FILE, ROOT, SIZE, RangeFile, stats
from gdrive.auth import connect
from moving import ZERO_MJD, parallax_ecliptic_position, roman_observer

VERSION = "binary_sources_epoch_v4_catalog_source_weights"
COLS = [
    "name",
    "Simulation_time",
    "filt",
    "Source_mu",
    "Source2_mu",
    "Source2_relative_flux",
    "fs1",
    "true_relative_flux",
    "measured_relative_flux_error",
    "blended_sources_only_x_thetaE",
    "blended_sources_only_y_thetaE",
    "sigma_astrometric_mas",
]


def evaluate(r, d):
    d = d.sort_values("Simulation_time").reset_index(drop=True)
    t = ZERO_MJD + d.Simulation_time.to_numpy()
    obs = roman_observer(ZERO_MJD + r.tref, *parallax_ecliptic_position(r.galactic_l, r.galactic_b))
    m, o, q = make_binary_source_model(r, obs)
    a, c = evaluate_components(m, o, q, r.Source2_rho, t)
    tc = d.Simulation_time.to_numpy()
    fil = d.filt.to_numpy()
    labels = {"F146": 0, "F087": 1, "F213": 2}
    codes = np.array([labels[x] for x in fil])
    fs2 = np.array([r[f"Obs_{i}_fs2"] for i in codes])
    fs = np.array([r[f"Obs_{i}_fs"] for i in codes])
    flux = d.true_relative_flux.to_numpy()
    err = d.measured_relative_flux_error.to_numpy()
    sig = d.sigma_astrometric_mas.to_numpy()
    pred = 1 + fs * (a[:, 0] - 1) + fs2 * (a[:, 1] - 1)
    weights = np.stack((fs * a[:, 0], fs2 * a[:, 1]), axis=1)
    centroid = (c * weights[:, :, None]).sum(axis=1) / weights.sum(axis=1)[:, None] * r.thetaE
    truthc = d[["blended_sources_only_x_thetaE", "blended_sources_only_y_thetaE"]].to_numpy() * r.thetaE
    cerr = np.linalg.norm(centroid - truthc, axis=1)
    valid = (
        np.isfinite(pred) & np.isfinite(flux) & (flux > 0) & np.isfinite(fs) & np.isfinite(fs2) & (fs >= 0) & (fs2 >= 0)
    )
    with np.errstate(invalid="ignore", divide="ignore"):
        result = {
            "epochs": len(d),
            "primary_magnification": stats(
                a[:, 0] - d.Source_mu.to_numpy(), tc, fil, np.isfinite(d.Source_mu) & (d.Source_mu > 0)
            ),
            "secondary_magnification": stats(
                a[:, 1] - d.Source2_mu.to_numpy(), tc, fil, np.isfinite(d.Source2_mu) & (d.Source2_mu > 0)
            ),
            "fractional_flux_ppm": stats((pred / flux - 1) * 1e6, tc, fil, valid),
            "flux_sigma_original": stats((pred - flux) / err, tc, fil, valid & np.isfinite(err) & (err > 0)),
            "centroid_vector_mas": stats(cerr, tc, fil, np.isfinite(cerr)),
            "centroid_vector_sigma_final_per_axis": stats(
                cerr / sig, tc, fil, np.isfinite(cerr) & np.isfinite(sig) & (sig > 0)
            ),
            "source2_flux_fraction_control_max_abs": float(
                np.nanmax(abs(fs2 - d.Source2_relative_flux.to_numpy() / d.Source2_mu.to_numpy()))
            ),
        }
    return result


# Checkpoints written before fingerprinting used these exact equations.
LEGACY_V4_FINGERPRINT = "749d80f8c39d57828791c22f2161ba4b56df0e6d34af5f49b56056b4282c8da9"
FINGERPRINT = hashlib.sha256(
    b"".join(Path(f).read_bytes() for f in ("experienced.py", "moving.py", "binary_sources.py"))
    + inspect.getsource(evaluate).encode()
).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--name")
    args = ap.parse_args()
    rows = pd.read_parquet(ROOT / "truth_export/RMDC26_Experienced_Gulls_truth.parquet").set_index("name")
    selected = rows[(rows.NSource == 2) & (rows.NLens == 2) & (rows.NPlanets == 1)]
    service, _ = connect()
    f = RangeFile(service)
    pf = pq.ParquetFile(f)
    idx = pf.schema_arrow.names.index("name")
    mapping = {}
    for i in range(pf.num_row_groups):
        s = pf.metadata.row_group(i).column(idx).statistics
        if not s or not s.has_min_max or s.min != s.max or s.min in mapping:
            raise ValueError("invalid row-group identity")
        mapping[s.min] = i
    if set(mapping) != set(rows.index):
        raise ValueError("row groups do not match catalog")
    outdir = Path("binary_source_results")
    outdir.mkdir(exist_ok=True)
    count = 0
    for name, r in selected.sort_index().iterrows():
        if args.name and name != args.name:
            continue
        path = outdir / (name + ".json")
        if path.exists():
            previous = json.loads(path.read_text())
            if (
                previous.get("implementation") == VERSION
                and previous.get("status") == "rendered_epoch_extension"
                and previous.get("implementation_sha256", LEGACY_V4_FINGERPRINT) == FINGERPRINT
            ):
                continue
            archive = outdir / "previous_implementations"
            archive.mkdir(exist_ok=True)
            path.replace(
                archive
                / (
                    name
                    + "."
                    + previous.get("implementation", "unknown")
                    + "."
                    + previous.get("implementation_sha256", "legacy")
                    + ".json"
                )
            )
        start = time.monotonic()
        res = {
            "name": name,
            "implementation": VERSION,
            "implementation_sha256": FINGERPRINT,
            "method": "BAGLE FSBL geometry plus explicit per-epoch VBM BinaryMag2, two moving sources",
            "row_group": mapping[name],
            "file_id": FILE,
            "remote_size": SIZE,
            "settings": {"centering": "archived", "VBM": "5.3.5", "Tol": 1e-4, "RelTol": 1e-6, "minannuli": 1, "a1": 0},
        }
        try:
            before = f.total
            f.prefetch(pf.metadata.row_group(mapping[name]))
            d = pf.read_row_group(mapping[name], columns=COLS, use_threads=False).to_pandas()
            f.cache = None
            res["range_bytes"] = f.total - before
            if not len(d) or not (d.name == name).all():
                raise ValueError("row group identity mismatch")
            res.update(evaluate(r, d))
            res["status"] = "rendered_epoch_extension"
        except Exception as e:
            res.update(status="error", reason=f"{type(e).__name__}: {e}")
        res["seconds"] = time.monotonic() - start
        path.write_text(json.dumps(res, indent=2, allow_nan=False) + "\n")
        print(name, res["status"], round(res["seconds"], 1), res.get("reason", ""), flush=True)
        count += 1
        if res["status"] == "error" or (args.limit and count >= args.limit):
            break


if __name__ == "__main__":
    main()
