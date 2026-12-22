from pathlib import Path

import numpy as np
import pandas as pd
from experienced import ZERO_MJD, reference_snapshot
from paths import ROOT


def test_actual_truth_reference_geometry():
    data = pd.read_parquet(ROOT / "truth_export/RMDC26_Experienced_Gulls_truth.parquet")
    row = data.set_index("name").loc["RMDC26_000189"]
    m = reference_snapshot(row, row["Source_W146"])
    t = ZERO_MJD + row["tref"]
    zs, z1, z2 = m.get_complex_pos(np.array([t]))
    a = np.deg2rad(row["alpha"])
    source = row["u0lens1"] * np.array([np.sin(a), -np.cos(a)])
    np.testing.assert_allclose([np.real(zs[0] - z1[0]), np.imag(zs[0] - z1[0])], source, atol=2e-11)
    np.testing.assert_allclose(
        [np.real(z2[0] - z1[0]), np.imag(z2[0] - z1[0])], [row["Planet_0_x0"], row["Planet_0_y0"]], atol=2e-11
    )
    assert m.radiusS == row["rho"]
    np.testing.assert_allclose(m.m2 / m.m1, row["Planet_0_q"])
