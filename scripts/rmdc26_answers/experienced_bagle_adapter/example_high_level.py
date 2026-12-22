"""Evaluate a saved event's BAGLE model with stock VBM Kepler routines."""

from pathlib import Path

import numpy as np
import pandas as pd
from high_level import source_centroid, to_vbm
from moving import ZERO_MJD, ecliptic_position, kepler_axis, make_model, roman_observer
from paths import ROOT as root

r = pd.read_parquet(root / "truth_export/RMDC26_Experienced_Gulls_truth.parquet").set_index("name").loc["RMDC26_000189"]
ref = ZERO_MJD + r.tref
m = make_model(
    r, r.Source_W146, roman_observer(ref, *ecliptic_position(r.ra_deg, r.dec_deg)), kepler_axis(r), centering="archived"
)
t = ref + np.array([-1.0, 0.0, 1.0])
vbm, parameters = to_vbm(m, t)
lightcurve = np.asarray(vbm.BinaryLightCurveKepler(parameters, (t - 49999.5).tolist()))
amplification, centroid = source_centroid(m, vbm, parameters, t, r.thetaE)
print("MJD:", t)
print("Magnification:", lightcurve[0])
print("Source-only centroid relative to barycenter, event x/y (mas):", centroid)
np.testing.assert_allclose(amplification, lightcurve[0], rtol=1e-8)
