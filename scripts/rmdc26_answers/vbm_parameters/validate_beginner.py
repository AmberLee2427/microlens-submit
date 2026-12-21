"""Compare vbm_example.relative_flux with every saved Beginner epoch."""

import sys
from multiprocessing import Pool
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.parquet as pq
from vbm_example import relative_flux

HERE = Path(__file__).resolve().parent
CURVES = HERE.parent / "beginner_lightcurve_parquet/output/RMDC26_Beginner_Gulls_lightcurve_truth.parquet"
P = pd.read_parquet(HERE / "output/RMDC26_Beginner_VBM_parameters.parquet").set_index("name", drop=False)
EPH = HERE / "output/roman_ephemeris.txt"


def run(i):
    d = (
        pq.ParquetFile(CURVES)
        .read_row_group(
            i, columns=["name", "filt", "Simulation_time", "true_relative_flux", "measured_relative_flux_error"]
        )
        .to_pandas()
    )
    n = d.name.iloc[0]
    assert (d.name == n).all()
    res = []
    for b, g in d.groupby("filt"):
        g = g.sort_values("Simulation_time")
        f = relative_flux(P.loc[n], 2461406.5 + g.Simulation_time.to_numpy(), b, EPH)
        t = g.true_relative_flux.to_numpy()
        k = np.abs(f / t - 1)
        s = np.abs(f - t) / g.measured_relative_flux_error.to_numpy()
        j = np.argmax(k)
        res.append((n, b, len(g), k[j] * 1e6, np.nanmax(s), t[j], g.Simulation_time.iloc[j]))
    return res


if __name__ == "__main__":
    n = pq.ParquetFile(CURVES).num_row_groups
    with Pool(9) as p:
        r = [x for y in p.imap_unordered(run, range(n)) for x in y]
    r = pd.DataFrame(
        r, columns=["name", "band", "epochs", "max_ppm", "max_sigma", "flux_there", "sim_time"]
    ).sort_values("max_ppm", ascending=False)
    r.to_csv(HERE / "validation_beginner.csv", index=False)
    print(r.name.nunique(), r.epochs.sum(), "epochs")
    print(r.head(12).to_string(index=False))
    print(r.max_ppm.describe(percentiles=[0.5, 0.9, 0.99]))
    print("max sigma", r.max_sigma.max())
