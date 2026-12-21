"""Focused regressions against saved native orbit diagnostics and BAGLE."""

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
    to_vbm_epochs,
)
from paths import ROOT


def event():
    return (
        pd.read_parquet(ROOT / "truth_export/RMDC26_Experienced_Gulls_truth.parquet")
        .set_index("name")
        .loc["RMDC26_000189"]
    )


def test_kepler_matches_native_saved_position_and_minute_difference():
    r = event()
    ref = ZERO_MJD + r.tref
    orbit = kepler_axis(r)
    positions = orbit(np.array([ref, ref + 1 / 1440]))
    np.testing.assert_allclose(positions[0], [r.Planet_0_x0, r.Planet_0_y0], atol=1e-10)
    np.testing.assert_allclose((positions[1] - positions[0]) * 1440, [r.Planet_0_dxdt, r.Planet_0_dydt], atol=2e-8)
    assert np.linalg.norm(orbit(np.array([ref + 30]))[0] - positions[0]) > 0.1


def test_observer_motion_and_vbm_against_bagle_integrator():
    r = event()
    ref = ZERO_MJD + r.tref
    obs = roman_observer(ref, *ecliptic_position(r.ra_deg, r.dec_deg))
    np.testing.assert_allclose(obs(np.array([ref])), 0, atol=1e-14)
    m = make_model(r, r.Source_W146, obs, kepler_axis(r))
    t = ref + np.array([-1.0, 0.0, 1.0])
    params = to_vbm_epochs(m, t)[1]
    assert params[1, 2] < 0  # A signed source coordinate is retained.
    assert np.ptp(params[:, 0]) > 0.01
    vbm = magnification(m, t)
    bagle = np.asarray(m.get_amplification(t))
    np.testing.assert_allclose(vbm, bagle, rtol=5e-4)
    centroid = source_centroid_relative_primary(m, t, r.thetaE)
    assert centroid.shape == (3, 2) and np.all(np.isfinite(centroid))


def test_general_parallax_sign_with_controlled_observer():
    r = event()
    ref = ZERO_MJD + r.tref
    displacement = np.array([0.23, -0.31])
    observer = lambda t: np.tile(displacement, (len(t), 1))
    zero = lambda t: np.zeros((len(t), 2))
    a = make_model(r, r.Source_W146, observer, kepler_axis(r))
    b = make_model(r, r.Source_W146, zero, kepler_axis(r))
    observed = a.get_u(np.array([ref]))[0] - b.get_u(np.array([ref]))[0]
    alpha = np.deg2rad(r.alpha)
    tau = -r.piEN * displacement[0] - r.piEE * displacement[1]
    impact = -r.piEE * displacement[0] + r.piEN * displacement[1]
    expected = tau * np.array([np.cos(alpha), np.sin(alpha)]) + impact * np.array([np.sin(alpha), -np.cos(alpha)])
    np.testing.assert_allclose(observed, expected, atol=1e-14)


def test_saved_truth_controls():
    from pathlib import Path

    import pandas as pd

    saved = pd.read_parquet(Path(__file__).with_name("event189_truth.parquet"))
    r = event()
    ref = ZERO_MJD + r.tref
    m = make_model(r, r.Source_W146, roman_observer(ref, *ecliptic_position(r.ra_deg, r.dec_deg)), kepler_axis(r))
    indices = [0, 10000, 20000, 30000, int(np.argmin(abs(saved.Simulation_time - r.tref)))]
    d = saved.iloc[indices]
    t = ZERO_MJD + d.Simulation_time.to_numpy()
    src, l1, l2 = m.get_complex_pos(t)
    source = (d.Source_x_thE - d.lens0_x_thE).to_numpy() + 1j * (d.Source_y_thE - d.lens0_y_thE).to_numpy()
    axis = (d.lens1_x_thE - d.lens0_x_thE).to_numpy() + 1j * (d.lens1_y_thE - d.lens0_y_thE).to_numpy()
    np.testing.assert_allclose(src - l1, source, atol=3e-6, rtol=0)
    np.testing.assert_allclose(l2 - l1, axis, atol=6e-11, rtol=0)
    engine, params = to_vbm_epochs(m, t)
    engine.astrometry = True
    direction = (l2 - l1) / abs(l2 - l1)
    q = m.m2 / m.m1
    a = kepler_axis(r)(np.array([ref]))[0]
    delta = -q / (1 + q) * complex(*a)
    output = []
    centroid = []
    for p, rotation in zip(params, direction):
        p = p.copy()
        shift = delta * np.conj(rotation)
        p[2:4] += [shift.real, shift.imag]
        output.append(engine.BinaryMag2(*p))
        centroid.append(rotation * complex(engine.astrox1, engine.astrox2))
    np.testing.assert_allclose(output, d.Source_mu, atol=5e-9, rtol=0)
    truth_centroid = d.lensed_Source_x_thE.to_numpy() + 1j * d.lensed_Source_y_thE.to_numpy()
    np.testing.assert_allclose(centroid, truth_centroid, atol=3e-6, rtol=0)
