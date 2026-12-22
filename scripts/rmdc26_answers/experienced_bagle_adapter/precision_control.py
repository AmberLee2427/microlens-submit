"""Compare numeric time grids for sampled observer shifts, without fitting."""

import json
import sys

import numpy as np
import pandas as pd
from catalog_render import ROOT
from moving import ZERO_MJD, parallax_ecliptic_position, roman_observer

name = sys.argv[1] if len(sys.argv) > 1 else "RMDC26_001457"
r = pd.read_parquet(ROOT / "truth_export/RMDC26_Experienced_Gulls_truth.parquet").set_index("name").loc[name]
d = pd.read_parquet(name + "_observer_sample.parquet")
t = ZERO_MJD + d.Simulation_time.to_numpy()
ref = ZERO_MJD + r.tref
lon, lat = parallax_ecliptic_position(r.galactic_l, r.galactic_b)


def shifts(ts, reference):
    ne = roman_observer(reference, lon, lat)(ts)
    return np.column_stack((-r.piEN * ne[:, 0] - r.piEE * ne[:, 1], -r.piEE * ne[:, 0] + r.piEN * ne[:, 1]))


a = shifts(t, ref)
rounded = shifts(np.round(t + 2400000.5, 7) - 2400000.5, ref)
# These are mathematically identical reference epochs, but add the large JD first in the second path.
ref_alt = (2400000.5 + ZERO_MJD + r.tref) - 2400000.5
alt = shifts(t, ref_alt)
out = {
    "name": name,
    "sample_epochs": len(t),
    "printed_jd_grid_days": 1e-7,
    "max_abs_shift_change_rounded_jd_thetaE": np.max(np.abs(rounded - a), axis=0).tolist(),
    "reference_mjd_alt_minus_standard_days": float(ref_alt - ref),
    "max_abs_shift_change_reference_rounding_thetaE": np.max(np.abs(alt - a), axis=0).tolist(),
    "note": "Controls change only numeric time representation; they do not infer an offset or authenticate the historical executable.",
}
print(json.dumps(out, indent=2))
open(name + "_time_precision_control.json", "w").write(json.dumps(out, indent=2) + "\n")
