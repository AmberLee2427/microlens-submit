"""Actual-event regressions for the centering and sky-coordinate documentation."""

from pathlib import Path

import numpy as np
import pandas as pd
from centering_correction import corrected_trajectory
from high_level import to_vbm
from moving import ZERO_MJD, kepler_axis, make_model, parallax_ecliptic_position, roman_observer
from paths import ROOT
from validate_sky_astrometry import check


def test_corrected_parameters_preserve_archived_model_with_fixed_reference():
    row = (
        pd.read_parquet(ROOT / "truth_export/RMDC26_Experienced_Gulls_truth.parquet")
        .set_index("name")
        .loc["RMDC26_000189"]
    )
    observer = roman_observer(ZERO_MJD + row.tref, *parallax_ecliptic_position(row.galactic_l, row.galactic_b))
    orbit = kepler_axis(row)
    archived = make_model(row, row.Source_W146, observer, orbit, centering="archived")
    corrected = make_model(row, row.Source_W146, observer, orbit, centering="physical")
    t0, u0, _ = corrected_trajectory(row)
    corrected.t0 += t0 - row.t0lens1
    motion = np.asarray(corrected.muRel_hat)
    corrected.u0 += (u0 - row.u0lens1) * np.array([motion[1], -motion[0]])
    data = pd.read_parquet(Path(__file__).with_name("event189_truth.parquet"))
    t = ZERO_MJD + data.Simulation_time.to_numpy()[[0, 10000, 20000, 30000, 49487]]
    # The source trajectory and actual high-level parameter export agree.
    # The orbit and parallax keep their original reference epoch. Resetting
    # tref to the corrected t0 would change the event and invalidate this test.
    assert corrected.reference_mjd == archived.reference_mjd
    np.testing.assert_allclose(corrected.get_u(t), archived.get_u(t), atol=2e-11, rtol=0)
    a = to_vbm(archived, t)[1]
    b = to_vbm(corrected, t)[1]
    np.testing.assert_allclose(a, b, atol=2e-9, rtol=0)


def test_actual_event_absolute_sky_and_lens_light():
    row = (
        pd.read_parquet(ROOT / "truth_export/RMDC26_Experienced_Gulls_truth.parquet")
        .set_index("name")
        .loc["RMDC26_000189"]
    )
    data = pd.read_parquet(Path(__file__).with_name("event189_truth.parquet"))
    result = check(row, data)
    # VBM supplies the finite-source centroid at Tol=1e-4, RelTol=1e-6,
    # a1=0. The reference is Gulls' saved noiseless source-plus-lens RA/Dec.
    # This tests the released full-light convention, without ambient-star
    # positions, aperture losses, random astrometric noise, or variability.
    assert result["usable_epochs"] == 49488
    assert result["independent_with_lens_light"]["max_mas"] < 1e-7
    assert result["independent_radec"]["max_mas"] < 2e-4
