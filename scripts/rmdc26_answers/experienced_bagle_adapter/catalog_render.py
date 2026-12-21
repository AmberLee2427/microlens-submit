"""Resumable catalog comparison, using one checked range per event and a shared footer."""

import argparse
import hashlib
import io
import json
import sys
import time
from pathlib import Path

import drive_ipv4
import numpy as np
import pandas as pd
import pyarrow.parquet as pq

sys.path.append(str(Path(__file__).resolve().parents[4] / "gdrive/src"))
from gdrive.auth import connect
from high_level import source_centroid, to_vbm
from moving import ZERO_MJD, ecliptic_position, kepler_axis, make_model, parallax_ecliptic_position, roman_observer

FILE = "1ARYuEkTCTjCG_vfw_6sKd_2B13wjFhMy"
SIZE = 47615951668
from paths import ROOT

IMPLEMENTATION = hashlib.sha256(
    b"".join(
        Path(__file__).with_name(n).read_bytes()
        for n in ("experienced.py", "moving.py", "high_level.py", "catalog_render.py")
    )
).hexdigest()
COLS = [
    "name",
    "Simulation_time",
    "filt",
    "Source_mu",
    "fs1",
    "true_relative_flux",
    "measured_relative_flux_error",
    "lensed_Source_x_thE",
    "lensed_Source_y_thE",
    "sigma_astrometric_mas",
]


class RangeFile(io.RawIOBase):
    def __init__(self, service):
        self.pos = 0
        self.service = service
        self.total = 0
        self.cache = None

    def readable(self):
        return True

    def seekable(self):
        return True

    def tell(self):
        return self.pos

    def seek(self, offset, whence=0):
        self.pos = (0 if whence == 0 else self.pos if whence == 1 else SIZE) + offset
        if not 0 <= self.pos <= SIZE:
            raise ValueError("range outside file")
        return self.pos

    def fetch(self, start, n):
        if n <= 0 or n > 64 * 1024 * 1024 or start < 0 or start + n > SIZE:
            raise ValueError("invalid bounded range")
        end = start + n - 1
        req = self.service.files().get_media(fileId=FILE)
        response, content = self.service._http.request(req.uri, "GET", headers={"Range": f"bytes={start}-{end}"})
        if (
            int(response.status) != 206
            or len(content) != n
            or response.get("content-range") != f"bytes {start}-{end}/{SIZE}"
        ):
            raise RuntimeError(
                f"invalid HTTP range response: status={response.status}, size={len(content)}, expected={n}"
            )
        self.total += n
        return content

    def read(self, n=-1):
        if n < 0:
            raise ValueError("unbounded read")
        n = min(n, SIZE - self.pos)
        if not n:
            return b""
        if self.cache and self.cache[0] <= self.pos and self.pos + n <= self.cache[0] + len(self.cache[1]):
            start, data = self.cache
            b = data[self.pos - start : self.pos - start + n]
        else:
            b = self.fetch(self.pos, n)
        self.pos += n
        return b

    def prefetch(self, rg):
        starts = [
            min(
                x
                for x in (rg.column(i).dictionary_page_offset, rg.column(i).data_page_offset)
                if x is not None and x >= 0
            )
            for i in range(rg.num_columns)
        ]
        start = min(starts)
        end = max(starts[i] + rg.column(i).total_compressed_size for i in range(rg.num_columns))
        self.cache = (start, self.fetch(start, end - start))


def stats(x, t, f, valid):
    a = np.abs(x)
    good = valid & np.isfinite(a)
    n = int(good.sum())
    if not n:
        return {"valid": 0, "invalid": len(x), "max_abs": None, "rms": None, "worst_time": None, "worst_filter": None}
    ix = np.flatnonzero(good)[np.argmax(a[good])]
    return {
        "valid": n,
        "invalid": int(len(x) - n),
        "max_abs": float(a[ix]),
        "rms": float(np.sqrt(np.mean(a[good] ** 2))),
        "worst_time": float(t[ix]),
        "worst_filter": str(f[ix]),
    }


def evaluate(r, d, full=True):
    d = d.sort_values("Simulation_time").reset_index(drop=True)
    t = ZERO_MJD + d.Simulation_time.to_numpy()
    ref = ZERO_MJD + r.tref
    m = make_model(
        r,
        r.Source_W146,
        roman_observer(ref, *parallax_ecliptic_position(r.galactic_l, r.galactic_b)),
        kepler_axis(r),
        centering="archived",
    )

    def calc(indices, centering="archived"):
        mm = m if centering == "archived" else make_model(r, r.Source_W146, m.observer_ne, m.axis, centering="physical")
        tt = t[indices]
        v, p = to_vbm(mm, tt)
        return source_centroid(mm, v, p, tt, r.thetaE)

    ix = np.unique(np.r_[np.linspace(0, len(d) - 1, 21, dtype=int), np.argmin(abs(t - ref))])
    a, c = calc(ix)
    truth = d.Source_mu.to_numpy()
    ct = np.column_stack((d.lensed_Source_x_thE, d.lensed_Source_y_thE)) * r.thetaE
    ap, cp = calc(ix, "physical")
    control = {
        "sample_epochs": len(ix),
        "archived_max_mu": float(np.max(abs(a - truth[ix]))),
        "physical_max_mu": float(np.max(abs(ap - truth[ix]))),
        "archived_max_centroid_mas": float(np.max(np.linalg.norm(c - ct[ix], axis=1))),
        "physical_max_centroid_mas": float(np.max(np.linalg.norm(cp - ct[ix], axis=1))),
    }
    if control["archived_max_mu"] > 1e-3 or control["archived_max_centroid_mas"] > 1e-3:
        raise RuntimeError("sample discrepancy exceeds diagnostic threshold: " + json.dumps(control))
    if not full:
        return {"control": control}
    a, c = calc(np.arange(len(t)))
    tc = d.Simulation_time.to_numpy()
    filt = d.filt.to_numpy()
    fs = np.array([r[f"Obs_{i}_fs"] for i in pd.Series(filt).map({"F146": 0, "F087": 1, "F213": 2})])
    flux = d.true_relative_flux.to_numpy()
    fmodel = 1 + fs * (a - 1)
    ferr = d.measured_relative_flux_error.to_numpy()
    sig = d.sigma_astrometric_mas.to_numpy()
    cerr = np.linalg.norm(c - ct, axis=1)
    valid = np.isfinite(flux) & (flux > 0) & np.isfinite(fs) & (fs >= 0) & (fs <= 1) & np.isfinite(a) & (a > 0)
    with np.errstate(divide="ignore", invalid="ignore"):
        out = {
            "epochs": len(t),
            "control": control,
            "magnification": stats(a - truth, tc, filt, np.isfinite(truth) & (truth > 0) & np.isfinite(a) & (a > 0)),
            "fractional_flux_ppm": stats((fmodel / flux - 1) * 1e6, tc, filt, valid),
            "flux_sigma_original": stats((fmodel - flux) / ferr, tc, filt, valid & np.isfinite(ferr) & (ferr > 0)),
            "centroid_vector_mas": stats(cerr, tc, filt, np.isfinite(c).all(axis=1) & np.isfinite(ct).all(axis=1)),
            "centroid_vector_sigma_final_per_axis": stats(
                cerr / sig, tc, filt, np.isfinite(cerr) & np.isfinite(sig) & (sig > 0)
            ),
        }
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--name")
    args = ap.parse_args()
    inv = pd.read_csv("catalog_inventory.csv")
    rows = pd.read_parquet(ROOT / "truth_export/RMDC26_Experienced_Gulls_truth.parquet").set_index("name")
    service, _ = connect()
    f = RangeFile(service)
    pf = pq.ParquetFile(f)
    idx = pf.schema_arrow.names.index("name")
    mapping = {}
    for i in range(pf.num_row_groups):
        s = pf.metadata.row_group(i).column(idx).statistics
        if not s or not s.has_min_max or s.min != s.max or s.min in mapping:
            raise RuntimeError("expected unique per-event row groups")
        mapping[s.min] = i
    if set(mapping) != set(rows.index):
        raise RuntimeError("truth catalog and epoch groups differ")
    print("groups", len(mapping), "footer bytes", f.total, flush=True)
    outdir = Path("catalog_results")
    outdir.mkdir(exist_ok=True)
    count = 0
    start = time.monotonic()
    for _, record in inv[inv.status == "awaiting_epoch_comparison"].sort_values(["runname", "name"]).iterrows():
        name = record["name"]
        path = outdir / (name + ".json")
        if args.name and name != args.name:
            continue
        if path.exists():
            previous = json.loads(path.read_text())
            if previous.get("implementation_sha256") == IMPLEMENTATION and previous.get("status") == "rendered":
                continue
            archive = outdir / "previous_implementations"
            archive.mkdir(exist_ok=True)
            old_hash = previous.get("implementation_sha256", "legacy")
            path.replace(archive / (name + "." + old_hash + ".json"))
        begin = time.monotonic()
        result = {
            "implementation_sha256": IMPLEMENTATION,
            "name": name,
            "runname": record.runname,
            "row_group": mapping[name],
            "file_id": FILE,
            "remote_size": SIZE,
            "remote_md5": "834cc02478e69e67b96dd4e53815bf97",
            "settings": {
                "centering": "archived",
                "VBM": "5.3.5",
                "Tol": 1e-4,
                "RelTol": 1e-6,
                "minannuli": 1,
                "a1": 0,
                "astrometry_chunk": 32,
            },
        }
        try:
            local = Path("event" + str(int(name.split("_")[1])) + "_truth.parquet")
            if local.exists():
                d = pd.read_parquet(local)
                if any(k not in d.columns for k in COLS):
                    local = None
            else:
                local = None
            if local is None:
                before = f.total
                f.prefetch(pf.metadata.row_group(mapping[name]))
                d = pf.read_row_group(mapping[name], columns=COLS, use_threads=False).to_pandas()
                result["range_bytes"] = f.total - before
                f.cache = None
            if len(d) == 0 or not (d.name == name).all():
                raise ValueError("row group identity mismatch")
            result.update(evaluate(rows.loc[name], d))
            result["status"] = "rendered"
        except Exception as e:
            result.update(status="error", reason=f"{type(e).__name__}: {e}")
        result["seconds"] = time.monotonic() - begin
        path.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n")
        print(name, result["status"], round(result["seconds"], 2), result.get("reason", ""), flush=True)
        count += 1
        if result["status"] == "error" and "sample discrepancy" in result["reason"]:
            print("Stopped for diagnosis", flush=True)
            break
        if args.limit and count >= args.limit:
            break
    print("processed", count, "seconds", round(time.monotonic() - start, 1), "range_bytes", f.total, flush=True)


if __name__ == "__main__":
    main()
