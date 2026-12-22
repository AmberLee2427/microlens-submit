"""Reference controls use saved diagnostics only as assertions, never inputs."""

import numpy as np
import pandas as pd
import pytest
from catalog_render import ROOT
from hierarchy import lens_hierarchy
from moving import ZERO_MJD


@pytest.mark.parametrize("name", ["RMDC26_000190", "RMDC26_000217", "RMDC26_000201"])
def test_reference_vectors_and_motion(name):
    row = pd.read_parquet(ROOT / "truth_export/RMDC26_Experienced_Gulls_truth.parquet").set_index("name").loc[name]
    position, _ = lens_hierarchy(row)
    t = ZERO_MJD + row.tref
    p = position([t, t + 1 / 1440])
    delta = p[:, 1:] - p[:, 0, None, :]
    expected = np.array([[row[f"Planet_{i}_{a}0"] for a in ("x", "y")] for i in range(int(row.NLens) - 1)])
    motion = np.array([[row[f"Planet_{i}_d{a}dt"] for a in ("x", "y")] for i in range(int(row.NLens) - 1)])
    np.testing.assert_allclose(delta[0], expected, atol=1e-8, rtol=0)
    np.testing.assert_allclose((delta[1] - delta[0]) * 1440, motion, atol=1e-8, rtol=0)
