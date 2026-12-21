"""Before publishing: rebuild released Experienced curves of every type from Drive.

validate_drive.py I N checks shard I of N, so shards can run side by side (about
1 GB each). Finished events are kept in validation_drive.csv and skipped.
"""

import sys

import drive  # noqa: puts gdrive on the path
import numpy as np
import pandas as pd
import pyarrow.parquet as pq

sys.path.append(str(drive.Path(__file__).resolve().parent.parent / "experienced_bagle_adapter"))
from catalog_render import RangeFile
from vbm_example import relative_flux, relative_flux_from_positions

POS = [f"{a}_{x}_thE" for a in ("Source", "Source2", "lens0", "lens1", "lens2", "lens3") for x in "xy"]
OUT = drive.Path("validation_drive.csv")


def main(shard=0, shards=1, per_type=12):
    P = pd.read_parquet("output/RMDC26_Experienced_VBM_parameters.parquet").set_index("name", drop=False)
    f = RangeFile(drive.connect()[0])
    pf = pq.ParquetFile(f)
    j = pf.schema_arrow.names.index("name")
    group = {pf.metadata.row_group(i).column(j).statistics.min: i for i in range(pf.num_row_groups)}
    assert set(group) == set(P.index)
    pick = pd.concat(g.sample(min(per_type, len(g)), random_state=1) for _, g in P.groupby(["n_lenses", "n_sources"]))
    done = set(pd.read_csv(OUT, header=None)[0]) if OUT.exists() else set()
    pick = pick.iloc[shard::shards]
    pick = pick[~pick.index.isin(done)]
    for n, e in pick.iterrows():
        f.prefetch(pf.metadata.row_group(group[n]))
        d = pf.read_row_group(
            group[n], columns=["name", "filt", "Simulation_time", "true_relative_flux"] + POS, use_threads=False
        ).to_pandas()
        f.cache = None
        assert (d.name == n).all()
        d = d.sort_values("Simulation_time")
        k = np.argsort(-np.abs(d.true_relative_flux.to_numpy() - 1))[:300]
        s = d.iloc[np.unique(np.r_[k, np.arange(0, len(d), 250)])]
        ppm = lambda m, t: np.max(np.abs(m / t - 1)) * 1e6
        a = ppm(relative_flux_from_positions(e, s), s.true_relative_flux.to_numpy())
        b = np.nan
        if pd.notna(e.vbm_function):
            b = max(
                ppm(
                    relative_flux(e, 2461406.5 + g.Simulation_time.to_numpy(), x, "output/roman_ephemeris.txt"),
                    g.true_relative_flux.to_numpy(),
                )
                for x, g in d.groupby("filt")
            )
        with OUT.open("a") as o:
            o.write(f"{n},{e.n_lenses},{e.n_sources},{a},{b}\n")
        print(n, e.n_lenses, e.n_sources, a, b, flush=True)


if __name__ == "__main__":
    main(*map(int, sys.argv[1:]))
