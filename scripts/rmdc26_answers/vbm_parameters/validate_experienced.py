"""Compare vbm_example.relative_flux with the per-event Kepler export (high_level.py).

That export matched the released curves to 1.33 ppm in flux. Epochs are the
released ones: every epoch within 3 tE of the peak and every 20th elsewhere.
"""

import warnings
from multiprocessing import Pool

warnings.filterwarnings("ignore")
import numpy as np
import pandas as pd
import pyarrow.compute as pc
import pyarrow.parquet as pq
from vbm_example import relative_flux

from build import HERE, ROOT, experienced_model

P = pd.read_parquet(HERE / "output/RMDC26_Experienced_VBM_parameters.parquet").set_index("name", drop=False)
P = P[P.vbm_function.notna()]
T = pd.read_parquet(ROOT / "truth_export/RMDC26_Experienced_Gulls_truth.parquet").set_index("name", drop=False)
DATA = ROOT / "RMDC26_Experienced_Data_replay_hf.parquet"


def group(i):
    import pyarrow as pa
    from high_level import to_vbm

    d = pq.ParquetFile(DATA).read_row_group(i, columns=["name", "bjd", "filt"], use_threads=False)
    d = d.filter(pc.is_in(d["name"], pa.array(P.index.tolist(), d["name"].type))).to_pandas()
    out = []
    for n, g in d.groupby("name", observed=True):
        e = P.loc[n]
        m = experienced_model(T.loc[n])
        peak = e.t0 + 2450000
        te = np.exp(e.ln_tE)
        for b, h in g.groupby("filt", observed=True):
            t = np.sort(h.bjd.to_numpy())
            keep = (abs(t - peak) < 3 * te) | (np.arange(len(t)) % 20 == 0)
            t = t[keep]
            v, p = to_vbm(m, t - 2400000.5)
            ref = 1 + e[f"fs1_{b}"] * (np.array(v.BinaryLightCurveKepler(p, (t - 2450000).tolist())[0]) - 1)
            f = relative_flux(e, t, b, HERE / "output/roman_ephemeris.txt")
            k = np.abs(f / ref - 1)
            j = np.argmax(k)
            out.append((n, b, len(t), k[j] * 1e6, ref[j], t[j], e.piEN, te))
    return out


if __name__ == "__main__":
    with Pool(9) as p:
        r = [x for y in p.imap_unordered(group, range(pq.ParquetFile(DATA).num_row_groups)) for x in y]
    r = pd.DataFrame(r, columns=["name", "band", "epochs", "max_ppm", "flux_there", "bjd", "piEN", "tE"]).sort_values(
        "max_ppm", ascending=False
    )
    r.to_csv(HERE / "validation_experienced.csv", index=False)
    print(r.name.nunique(), r.epochs.sum(), "epochs")
    print(r.head(12).to_string(index=False))
    print(r.max_ppm.describe(percentiles=[0.5, 0.9, 0.99]))
