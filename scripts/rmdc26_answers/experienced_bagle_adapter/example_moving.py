"""Compare fixed-parameter BAGLE and VBM evaluations at three epochs."""

from pathlib import Path

import numpy as np
import pandas as pd
from moving import (
    ZERO_MJD,
    ecliptic_position,
    kepler_axis,
    magnification,
    make_model,
    roman_observer,
    source_centroid_relative_primary,
)
from paths import ROOT as root

r = pd.read_parquet(root / "truth_export/RMDC26_Experienced_Gulls_truth.parquet").set_index("name").loc["RMDC26_000189"]
ref = ZERO_MJD + r.tref
observer = roman_observer(ref, *ecliptic_position(r.ra_deg, r.dec_deg))
m = make_model(r, r.Source_W146, observer, kepler_axis(r))
t = ref + np.array([-1.0, 0.0, 1.0])
print("MJD:", t)
print("Moving lens axes:", m.axis(t))
amp = magnification(m, t)
print("VBM magnification:", amp)
print("VBM original-baseline relative flux:", 1 + m.b_sff[0] * (amp - 1))
print(
    "VBM source-only centroid relative to primary, event axes [mas]:", source_centroid_relative_primary(m, t, r.thetaE)
)
print("BAGLE finite-source magnification:", m.get_amplification(t))
print("The catalog magnitude only initializes the model; no flux calibration or fit is claimed.")
