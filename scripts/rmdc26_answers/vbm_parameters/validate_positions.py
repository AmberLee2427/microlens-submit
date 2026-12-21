"""Check relative_flux_from_positions on locally cached events (native true_relative_flux)."""

import glob
import sys
from multiprocessing import Pool
from pathlib import Path

import numpy as np
import pandas as pd
import vbm_example as v

H = Path(__file__).resolve().parent
P = pd.read_parquet(H / "output/RMDC26_Experienced_VBM_parameters.parquet").set_index("name", drop=False)


def run(f):
    d = pd.read_parquet(f).sort_values("Simulation_time")
    n = d.name.iloc[0]
    k = np.argsort(-np.abs(d.true_relative_flux.to_numpy() - 1))[:1500]
    d = d.iloc[np.unique(np.r_[k, np.arange(0, len(d), 40)])]
    e = P.loc[n]
    g = v.relative_flux_from_positions(e, d)
    r = np.abs(g / d.true_relative_flux.to_numpy() - 1) * 1e6
    return n, e.n_lenses, e.n_sources, len(d), r.max(), np.sort(r)[-3], d.Simulation_time.iloc[r.argmax()]


if __name__ == "__main__":
    with Pool(9) as p:
        r = pd.DataFrame(
            p.map(run, sys.argv[1:], 1), columns=["name", "nl", "ns", "epochs", "max_ppm", "third", "time"]
        ).sort_values("max_ppm", ascending=False)
    print(r.to_string(index=False))
