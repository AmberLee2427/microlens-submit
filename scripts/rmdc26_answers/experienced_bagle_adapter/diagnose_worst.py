import json
import sys

import numpy as np
import pandas as pd
import pyarrow.parquet as pq
from catalog_render import FILE, ROOT, SIZE, RangeFile
from gdrive.auth import connect
from high_level import source_centroid, to_vbm
from moving import ZERO_MJD, ecliptic_position, kepler_axis, make_model, roman_observer, to_vbm_epochs

name = sys.argv[1] if len(sys.argv) > 1 else "RMDC26_000656"
checkpoint = json.load(open("catalog_results/" + name + ".json"))
i = checkpoint["row_group"]
metric = sys.argv[2] if len(sys.argv) > 2 else "fractional_flux_ppm"
worst = checkpoint[metric]["worst_time"]
service, _ = connect()
f = RangeFile(service)
pf = pq.ParquetFile(f)
f.prefetch(pf.metadata.row_group(i))
d = pf.read_row_group(
    i,
    columns=[
        "Simulation_time",
        "Source_mu",
        "Source_x_thE",
        "Source_y_thE",
        "lens0_x_thE",
        "lens0_y_thE",
        "lens1_x_thE",
        "lens1_y_thE",
    ],
    use_threads=False,
).to_pandas()
ix = np.argmin(abs(d.Simulation_time - worst))
d = d.iloc[[ix]]
r = pd.read_parquet(ROOT / "truth_export/RMDC26_Experienced_Gulls_truth.parquet").set_index("name").loc[name]
t = ZERO_MJD + d.Simulation_time.to_numpy()
ref = ZERO_MJD + r.tref
m = make_model(
    r, r.Source_W146, roman_observer(ref, *ecliptic_position(r.ra_deg, r.dec_deg)), kepler_axis(r), centering="archived"
)
v, p = to_vbm(m, t)
mag, cen = source_centroid(m, v, p, t, r.thetaE)
engine, pars = to_vbm_epochs(m, t)
z, l1, l2 = m.get_complex_pos(t)
saved = (d.Source_x_thE - d.lens0_x_thE).to_numpy() + 1j * (d.Source_y_thE - d.lens0_y_thE).to_numpy()
offset = -m.m2 / (m.m1 + m.m2) * complex(*m.axis(np.array([ref]))[0])
orbit = (d.lens1_x_thE - d.lens0_x_thE).to_numpy() + 1j * (d.lens1_y_thE - d.lens0_y_thE).to_numpy()
result = {
    "time": float(d.Simulation_time.iloc[0]),
    "saved_magnification": float(d.Source_mu.iloc[0]),
    "high_level_astrometric_magnification": float(mag[0]),
    "high_level_photometric_magnification": float(v.BinaryLightCurveKepler(p, (t - 49999.5).tolist())[0][0]),
    "source_relative_primary_error_thetaE_after_removing_extra_offset": float(abs((z - l1 - offset) - saved)[0]),
    "lens_axis_error_thetaE": float(abs((l2 - l1) - orbit)[0]),
    "binary_parameters": pars[0].tolist(),
    "low_level_magnifications": {},
}
saved_axis = orbit[0]
direction = saved_axis / abs(saved_axis)
saved_com = (saved[0] + offset - m.m2 / (m.m1 + m.m2) * saved_axis) * np.conj(direction)
savedpars = pars[0].copy()
savedpars[0] = abs(saved_axis)
savedpars[2:4] = [saved_com.real, saved_com.imag]
engine.Tol = 1e-4
engine.RelTol = 1e-6
result["diagnostic_direct_saved_geometry_magnification"] = float(engine.BinaryMag2(*savedpars))
for tol in [1e-4, 1e-6, 1e-8]:
    engine.Tol = tol
    engine.RelTol = tol / 100
    result["low_level_magnifications"][str(tol)] = float(engine.BinaryMag2(*pars[0]))
open(name + "_" + metric + "_diagnostic.json", "w").write(json.dumps(result, indent=2) + "\n")
print(json.dumps(result, indent=2))
