"""Compare reconstructed ORBIT5 coordinates and reference velocity with saved epochs."""

import json
import sys

import numpy as np
import pandas as pd
import pyarrow.parquet as pq
from bagle.gulls_orbit import _orbit5_component, roman_orbit5
from catalog_render import ROOT, RangeFile
from gdrive.auth import connect
from moving import ZERO_MJD, ecliptic_position, roman_observer

name = sys.argv[1] if len(sys.argv) > 1 else "RMDC26_001457"
r = pd.read_parquet(ROOT / "truth_export/RMDC26_Experienced_Gulls_truth.parquet").set_index("name").loc[name]
service, _ = connect()
f = RangeFile(service)
pf = pq.ParquetFile(f)
idx = pf.schema_arrow.names.index("name")
rg = next(i for i in range(pf.num_row_groups) if pf.metadata.row_group(i).column(idx).statistics.min == name)
f.prefetch(pf.metadata.row_group(rg))
cols = ["Simulation_time", "obs_x", "obs_y", "obs_z", "parallax_shift_t", "parallax_shift_u"]
d = pf.read_row_group(rg, columns=cols, use_threads=False).to_pandas().sort_values("Simulation_time")
d = d.iloc[np.linspace(0, len(d) - 1, 40, dtype=int)]
d.to_parquet(name + "_observer_sample.parquet", index=False)
t = ZERO_MJD + d.Simulation_time.to_numpy() + 2400000.5
ref = ZERO_MJD + float(r.tref) + 2400000.5
lon, lat = np.deg2rad(ecliptic_position(r.ra_deg, r.dec_deg))
north = np.array([-np.sin(lat) * np.cos(lon), -np.sin(lat) * np.sin(lon), np.cos(lat)])
east = np.array([-np.sin(lon), np.cos(lon), 0.0])
basis = np.stack((north, east), axis=1)
xyz, origin, velocity = roman_orbit5(t, ref)
saved = d[["obs_x", "obs_y", "obs_z"]].to_numpy()
vproj = np.zeros(2)
for j, rate in enumerate((359.9937244981, 738.7078652)):
    step = 1e-6 * 365.25 * 360 / rate
    vproj += ((_orbit5_component(ref + step, j) @ basis) - (_orbit5_component(ref - step, j) @ basis)) / (2 * step)


def shifts(v):
    ne = (xyz @ basis - origin @ basis) - (t - ref)[:, None] * v
    return np.column_stack((-r.piEN * ne[:, 0] - r.piEE * ne[:, 1], -r.piEE * ne[:, 0] + r.piEN * ne[:, 1]))


oldbasis = basis.copy()
lb = np.deg2rad([r.galactic_l, r.galactic_b])
gal = np.array([np.cos(lb[1]) * np.cos(lb[0]), np.cos(lb[1]) * np.sin(lb[0]), np.sin(lb[1])])
matrix = np.array(
    [
        [-0.0548765273295172, -0.873436658110768, -0.483835685968435],
        [0.49411066572488, -0.444830355306367, 0.746980993744103],
        [-0.867665382947348, -0.198076649977489, 0.455985113757595],
    ]
)
eq = matrix.T @ gal
ra = np.rad2deg(np.arctan2(eq[1], eq[0]))
dec = np.rad2deg(np.arcsin(eq[2]))
lon2, lat2 = np.deg2rad(ecliptic_position(ra, dec))
basis_lb = np.stack(
    ([-np.sin(lat2) * np.cos(lon2), -np.sin(lat2) * np.sin(lon2), np.cos(lat2)], [-np.sin(lon2), np.cos(lon2), 0]),
    axis=1,
)
truth = d[["parallax_shift_t", "parallax_shift_u"]].to_numpy()
base = shifts(velocity @ basis)
projected = shifts(vproj)
basis = basis_lb
projected_lb = shifts(velocity @ basis)
basis = oldbasis
out = {
    "name": name,
    "lb_path_radec_deg": [ra, dec],
    "saved_radec_deg": [float(r.ra_deg), float(r.dec_deg)],
    "max_parallax_residual_thetaE_lb_path": np.max(abs(projected_lb - truth), axis=0).tolist(),
    "n_epochs": len(t),
    "max_observer_xyz_error_au": float(np.max(np.abs(xyz - saved))),
    "cartesian_velocity_projected_au_per_day": (velocity @ basis).tolist(),
    "projected_finite_difference_velocity_au_per_day": vproj.tolist(),
    "max_parallax_residual_thetaE_cartesian": np.max(abs(base - truth), axis=0).tolist(),
    "max_parallax_residual_thetaE_projected": np.max(abs(projected - truth), axis=0).tolist(),
    "note": "Saved observer coordinates are rounded output; no fitted offsets.",
}
print(json.dumps(out, indent=2))
open(name + "_observer_control.json", "w").write(json.dumps(out, indent=2) + "\n")
