"""Inspect the BAGLE geometry at one Experienced reference epoch."""

from pathlib import Path

import numpy as np
import pandas as pd
from experienced import ZERO_MJD, reference_snapshot
from paths import ROOT as root

row = (
    pd.read_parquet(root / "truth_export/RMDC26_Experienced_Gulls_truth.parquet").set_index("name").loc["RMDC26_000189"]
)
# This catalog magnitude is used only to initialize the example's flux scale.
m = reference_snapshot(row, row["Source_W146"])
t = np.array([ZERO_MJD + row["tref"]])
s, l1, l2 = m.get_complex_pos(t)
print("Event RMDC26_000189; reference MJD:", t[0])
print("BAGLE class:", type(m).__name__)
print("source minus primary, event x/y:", [float((s - l1)[0].real), float((s - l1)[0].imag)])
print("secondary minus primary, event x/y:", [float((l2 - l1)[0].real), float((l2 - l1)[0].imag)])
print("q, separation, rho:", m.m2 / m.m1, m.sep, m.radiusS)
print("This reference snapshot does not predict the Experienced light curve.")
