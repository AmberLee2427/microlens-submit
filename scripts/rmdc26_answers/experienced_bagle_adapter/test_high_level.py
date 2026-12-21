"""Actual-event controls for the stock VBM Kepler export."""

from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from high_level import to_vbm
from moving import ZERO_MJD, ecliptic_position, kepler_axis, make_model, roman_observer, to_vbm_epochs
from paths import ROOT


@pytest.mark.parametrize("event", [189, 244])
def test_high_level_orbit_and_saved_curve(event):
    r = (
        pd.read_parquet(ROOT / "truth_export/RMDC26_Experienced_Gulls_truth.parquet")
        .set_index("name")
        .loc[f"RMDC26_{event:06d}"]
    )
    data = (
        pd.read_parquet(Path(__file__).with_name(f"event{event}_truth.parquet"))
        .sort_values("Simulation_time")
        .reset_index(drop=True)
    )
    indices = np.unique([0, 10000, 20000, 30000, len(data) - 1, np.argmin(abs(data.Simulation_time - r.tref))])
    d = data.iloc[indices]
    t = ZERO_MJD + d.Simulation_time.to_numpy()
    ref = ZERO_MJD + r.tref
    obs = roman_observer(ref, *ecliptic_position(r.ra_deg, r.dec_deg))
    orbit = kepler_axis(r)
    m = make_model(r, r.Source_W146, obs, orbit, centering="archived")
    physical = make_model(r, r.Source_W146, obs, orbit, centering="physical")
    expected_offset = -m.m2 / (m.m1 + m.m2) * orbit(np.array([ref]))[0]
    np.testing.assert_allclose(
        m.get_u(t) - physical.get_u(t), np.broadcast_to(expected_offset, (len(t), 2)), atol=1e-14
    )
    vbm, pars = to_vbm(m, t)
    result = np.asarray(vbm.BinaryLightCurveKepler(pars, (t - 49999.5).tolist()))
    low = to_vbm_epochs(m, t)[1]
    np.testing.assert_allclose(result[1:], low[:, [2, 3, 0]].T, atol=2e-9, rtol=0)
    np.testing.assert_allclose(result[0], d.Source_mu, atol=5e-9, rtol=0)
    astro = pars + [-r.thetaE / m.tE * 365.25, 0.0, -np.linalg.norm(m.pi_ne) * r.thetaE, r.thetaE]
    result = np.asarray(vbm.BinaryAstroLightCurveKepler(astro, (t - 49999.5).tolist()))
    centroid = (result[1] + 1j * result[2]) * (-complex(*m.muRel_hat))
    saved = (d.lensed_Source_x_thE.to_numpy() + 1j * d.lensed_Source_y_thE.to_numpy()) * r.thetaE
    np.testing.assert_allclose(centroid, saved, atol=5e-7, rtol=0)
    assert not vbm.parallaxextrapolation
