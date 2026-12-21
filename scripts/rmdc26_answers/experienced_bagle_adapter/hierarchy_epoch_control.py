"""Compare parameter-derived lens and source positions with saved epochs."""

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.parquet as pq
from catalog_render import FILE, ROOT, SIZE, RangeFile
from gdrive.auth import connect
from hierarchy import lens_hierarchy
from moving import ZERO_MJD, kepler_axis, parallax_ecliptic_position, roman_observer

COLS = ["name", "Simulation_time", "Source_x_thE", "Source_y_thE", "Source2_x_thE", "Source2_y_thE"] + [
    f"lens{i}_{a}_thE" for i in range(4) for a in ("x", "y")
]
FINGERPRINT = hashlib.sha256(
    b"".join(Path(f).read_bytes() for f in ("hierarchy.py", "moving.py", "hierarchy_epoch_control.py"))
).hexdigest()


def predict(row, times):
    t = ZERO_MJD + np.asarray(times)
    ref = ZERO_MJD + row.tref
    pos, info = lens_hierarchy(row)
    lens = pos(t)
    primary = pos(np.array([ref]))[0, 0]
    alpha = np.deg2rad(row.alpha)
    direction = np.array([np.cos(alpha), np.sin(alpha)])
    right = np.array([direction[1], -direction[0]])
    obs = roman_observer(ref, *parallax_ecliptic_position(row.galactic_l, row.galactic_b))(t)
    pn, pe = row.piEN, row.piEE
    tau = (t - ref) / row.tE_ref - pn * obs[:, 0] - pe * obs[:, 1]
    u = row.u0lens1 - pe * obs[:, 0] + pn * obs[:, 1]
    source = tau[:, None] * direction + u[:, None] * right + primary
    sources = [source]
    if row.NSource == 2:
        rr = row.copy()
        for k in ("e", "I", "L0", "w", "O", "dL"):
            rr["Planet_0_" + k] = row["Source2_" + k]
        rr["Planet_0_a"] = row.Source2_acomb
        rr["rE"] = row.rE * row.Source_Dist / row.Lens_Dist
        orbit = kepler_axis(rr)
        q = row.Source2_Mass / row.Source_Mass
        axis = orbit(t)
        initial = orbit(np.array([ref]))[0]
        sources = [source - q / (1 + q) * (axis - initial), source + (axis + q * initial) / (1 + q)]
    return lens, np.stack(sources, axis=1), info


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--name", action="append")
    ap.add_argument("--limit", type=int, default=2)
    args = ap.parse_args()
    rows = pd.read_parquet(ROOT / "truth_export/RMDC26_Experienced_Gulls_truth.parquet").set_index("name")
    rows = rows[rows.NLens > 2]
    if args.name:
        rows = rows.loc[args.name]
    service, _ = connect()
    f = RangeFile(service)
    pf = pq.ParquetFile(f)
    idx = pf.schema_arrow.names.index("name")
    mapping = {}
    for i in range(pf.num_row_groups):
        s = pf.metadata.row_group(i).column(idx).statistics
        if not s or not s.has_min_max or s.min != s.max or s.min in mapping:
            raise ValueError("invalid row group identity")
        mapping[s.min] = i
    if set(mapping) != set(
        pd.read_parquet(ROOT / "truth_export/RMDC26_Experienced_Gulls_truth.parquet", columns=["name"]).name
    ):
        raise ValueError("catalog mismatch")
    out = Path("hierarchy_epoch_results")
    out.mkdir(exist_ok=True)
    count = 0
    for name, row in rows.sort_index().iterrows():
        path = out / (name + ".json")
        if path.exists():
            prior = json.loads(path.read_text())
            if prior.get("implementation_sha256") == FINGERPRINT and prior.get("status") == "compared":
                continue
            archive = out / "previous_implementations"
            archive.mkdir(exist_ok=True)
            path.replace(archive / (name + "." + prior.get("implementation_sha256", "unknown") + ".json"))
        result = {
            "name": name,
            "implementation_sha256": FINGERPRINT,
            "file_id": FILE,
            "remote_size": SIZE,
            "row_group": mapping[name],
            "coverage": "sampled saved epochs; parameter-derived geometry, not finite-source BAGLE validation",
        }
        try:
            before = f.total
            f.prefetch(pf.metadata.row_group(mapping[name]))
            d = (
                pf.read_row_group(mapping[name], columns=COLS, use_threads=False)
                .to_pandas()
                .sort_values("Simulation_time")
            )
            f.cache = None
            if not len(d) or not (d.name == name).all():
                raise ValueError("row group identity mismatch")
            ix = np.unique(
                np.r_[np.linspace(0, len(d) - 1, 9, dtype=int), np.argmin(abs(d.Simulation_time.to_numpy() - row.tref))]
            )
            d = d.iloc[ix]
            lens, src, info = predict(row, d.Simulation_time.to_numpy())
            truthlens = np.stack(
                [d[[f"lens{i}_x_thE", f"lens{i}_y_thE"]].to_numpy() for i in range(int(row.NLens))], axis=1
            )
            truthsrc = np.stack(
                [
                    d[[f"Source{s}_x_thE", f"Source{s}_y_thE"]].to_numpy()
                    for s in (["", "2"] if row.NSource == 2 else [""])
                ],
                axis=1,
            )
            dl = lens - truthlens
            ds = src - truthsrc
            result.update(
                status="compared",
                range_bytes=f.total - before,
                epochs=len(d),
                times=d.Simulation_time.tolist(),
                hierarchy=info,
                lens_max_component_error=float(np.max(abs(dl))),
                lens_max_vector_error=float(np.max(np.linalg.norm(dl, axis=2))),
                source_max_vector_error=float(np.max(np.linalg.norm(ds, axis=2))),
                lens_component_errors=np.max(abs(dl), axis=(0, 2)).tolist(),
                source_component_errors=np.max(abs(ds), axis=(0, 2)).tolist(),
            )
        except Exception as e:
            result.update(status="error", reason=f"{type(e).__name__}: {e}")
        path.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n")
        print(
            name,
            result["status"],
            result.get("lens_max_vector_error"),
            result.get("source_max_vector_error"),
            result.get("reason", ""),
            flush=True,
        )
        count += 1
        if args.limit and count >= args.limit:
            break


if __name__ == "__main__":
    main()
