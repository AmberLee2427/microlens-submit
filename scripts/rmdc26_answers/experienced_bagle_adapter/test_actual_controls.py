"""Actual saved-epoch controls for the observer path and binary-source geometry."""

from pathlib import Path

import numpy as np
import pandas as pd
from binary_sources import make_binary_source_model, source_offsets
from moving import ZERO_MJD, parallax_ecliptic_position, roman_observer
from paths import ROOT

ROWS = pd.read_parquet(ROOT / "truth_export/RMDC26_Experienced_Gulls_truth.parquet").set_index("name")


def test_native_lb_projection_against_event1457_saved_shifts():
    r = ROWS.loc["RMDC26_001457"]
    d = pd.read_parquet("RMDC26_001457_observer_sample.parquet")
    t = ZERO_MJD + d.Simulation_time.to_numpy()
    obs = roman_observer(ZERO_MJD + r.tref, *parallax_ecliptic_position(r.galactic_l, r.galactic_b))
    ne = obs(t)
    tau = -r.piEN * ne[:, 0] - r.piEE * ne[:, 1]
    u = -r.piEE * ne[:, 0] + r.piEN * ne[:, 1]
    assert np.max(abs(tau - d.parallax_shift_t)) < 3e-8
    assert np.max(abs(u - d.parallax_shift_u)) < 1e-8


def test_binary_source_orbit_against_event194_saved_separation():
    r = ROWS.loc["RMDC26_000194"]
    d = pd.read_parquet("RMDC26_000194_binary_source_sample.parquet")
    t = ZERO_MJD + d.Simulation_time.to_numpy()
    obs = roman_observer(ZERO_MJD + r.tref, *parallax_ecliptic_position(r.galactic_l, r.galactic_b))
    m, o, q = make_binary_source_model(r, obs)
    a, b = source_offsets(m, o, q, t)
    truth = np.column_stack((d.Source2_x_thE - d.Source_x_thE, d.Source2_y_thE - d.Source_y_thE))
    np.testing.assert_allclose(b - a, truth, atol=2e-11)


def test_event726_full_precision_source_fraction():
    import json

    r = ROWS.loc["RMDC26_000726"]
    d = json.loads(Path("RMDC26_000726_centroid_vector_mas_binary_diagnostic.json").read_text())
    assert abs(r.Obs_2_fs - d["primary_fraction_from_flux"]) < 1e-13
    assert abs(r.Obs_2_fs - d["fs1_saved"]) > 3e-8
    assert abs(r.Obs_2_fs2 - d["secondary_fraction_from_flux"]) < 1e-13
