import json
import sys

import numpy as np
import pandas as pd
import pyarrow.parquet as pq
from catalog_render import ROOT, RangeFile
from gdrive.auth import connect
from moving import ZERO_MJD, ecliptic_position, kepler_axis, make_model, roman_observer

name = sys.argv[1]
metric = sys.argv[2]
res = json.load(open("catalog_results/" + name + ".json"))
service, _ = connect()
f = RangeFile(service)
pf = pq.ParquetFile(f)
i = res["row_group"]
f.prefetch(pf.metadata.row_group(i))
cols = [
    "Simulation_time",
    "parallax_shift_t",
    "parallax_shift_u",
    "Source_x_thE",
    "Source_y_thE",
    "lens0_x_thE",
    "lens0_y_thE",
]
d = pf.read_row_group(i, columns=cols, use_threads=False).to_pandas()
ix = np.unique(
    np.r_[np.linspace(0, len(d) - 1, 8, dtype=int), np.argmin(abs(d.Simulation_time - res[metric]["worst_time"]))]
)
d = d.iloc[ix]
r = pd.read_parquet(ROOT / "truth_export/RMDC26_Experienced_Gulls_truth.parquet").set_index("name").loc[name]
ref = ZERO_MJD + r.tref
obs = roman_observer(ref, *ecliptic_position(r.ra_deg, r.dec_deg))
m = make_model(r, r.Source_W146, obs, kepler_axis(r), centering="physical")
t = ZERO_MJD + d.Simulation_time.to_numpy()
z, l1, l2 = m.get_complex_pos(t)
saved = (d.Source_x_thE - d.lens0_x_thE).to_numpy() + 1j * (d.Source_y_thE - d.lens0_y_thE).to_numpy()
motion = np.asarray(m.muRel_hat)
right = np.array([motion[1], -motion[0]])
ne = obs(t)
pn, pe = m.pi_ne
tau = -pn * ne[:, 0] - pe * ne[:, 1]
u = -pe * ne[:, 0] + pn * ne[:, 1]
err = z - l1 - saved
out = [
    {
        "time": float(ti - ZERO_MJD),
        "source_error_thetaE": [float(e.real), float(e.imag)],
        "pred_minus_saved_tau": float(a - b),
        "pred_minus_saved_u": float(c - dd),
    }
    for ti, e, a, b, c, dd in zip(t, err, tau, d.parallax_shift_t, u, d.parallax_shift_u)
]
print(json.dumps(out, indent=2))
open(name + "_trajectory_diagnostic.json", "w").write(json.dumps(out, indent=2) + "\n")
