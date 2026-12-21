from pathlib import Path

import numpy as np
import pandas as pd
from moving import *
from paths import ROOT as root

r = pd.read_parquet(root / "truth_export/RMDC26_Experienced_Gulls_truth.parquet").set_index("name").loc["RMDC26_000189"]
d = pd.read_parquet("event189_truth.parquet")
ref = ZERO_MJD + r.tref
m = make_model(r, r.Source_W146, roman_observer(ref, *ecliptic_position(r.ra_deg, r.dec_deg)), kepler_axis(r))
for i in [0, 10000, 20000, 30000, 49487, int(np.argmin(abs(d.Simulation_time - r.tref)))]:
    z = d.iloc[i]
    t = np.array([ZERO_MJD + z.Simulation_time])
    src, l1, l2 = m.get_complex_pos(t)
    obs = m.observer_ne(t)[0]
    pn, pe = m.pi_ne
    dt = -pn * obs[0] - pe * obs[1]
    du = -pe * obs[0] + pn * obs[1]
    a = magnification(m, t)[0]
    c = source_centroid_relative_primary(m, t, r.thetaE)[0] / r.thetaE
    print(
        "\ntime",
        z.Simulation_time,
        "par",
        np.array([dt, du]),
        "truth",
        np.array([z.parallax_shift_t, z.parallax_shift_u]),
    )
    print(
        "source relative",
        src[0] - l1[0],
        "truth",
        complex(z.Source_x_thE - z.lens0_x_thE, z.Source_y_thE - z.lens0_y_thE),
    )
    print("axis", l2[0] - l1[0], "truth", complex(z.lens1_x_thE - z.lens0_x_thE, z.lens1_y_thE - z.lens0_y_thE))
    print(
        "A",
        a,
        z.Source_mu,
        "centroid",
        c,
        "truth",
        [z.lensed_Source_x_thE - z.lens0_x_thE, z.lensed_Source_y_thE - z.lens0_y_thE],
    )
