"""Plot an RMDC26 event from its VBM parameters.  pip install "VBMicrolensing>=5.7"

    python vbm_example.py RMDC26_Beginner_VBM_parameters.parquet RMDC26_000028
"""

import sys
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd
import VBMicrolensing

HERE = Path(__file__).resolve().parent
PARAMETERS = ["ln_s", "ln_q", "u0", "alpha", "ln_rho", "ln_tE", "t0", "piEN", "piEE"]
ORBIT = ["w1", "w2", "w3", "szs", "ar"]


def relative_flux(event, bjd, band="F146", ephemeris=HERE / "roman_ephemeris.txt"):
    """Noiseless flux relative to baseline, blending included, for one table row."""
    if pd.isna(event.vbm_function):
        raise ValueError(f'{event["name"]} has no single VBM light-curve function, see the README')
    vbm = VBMicrolensing.VBMicrolensing()
    vbm.LoadRefEphemeris(str(ephemeris))
    with tempfile.TemporaryDirectory() as d:  # VBM reads coordinates from a file
        path = Path(d) / "coordinates.txt"
        path.write_text(sexagesimal(event.ra_deg, event.dec_deg))
        vbm.SetObjectCoordinates(str(path), d)
    vbm.parallaxsystem = 1  # piE is North, East
    vbm.t_in_BJD = True
    vbm.t0_par_fixed, vbm.t0_par = 1, event.t0_par
    vbm.Tol, vbm.RelTol, vbm.minannuli, vbm.a1 = 1e-4, 1e-6, 1, 0  # as Gulls

    kepler = event.vbm_function == "BinaryLightCurveKepler"
    function = getattr(vbm, event.vbm_function)
    times = (np.asarray(bjd, float) - 2450000).tolist()
    first = event[PARAMETERS + ORBIT * kepler].astype(float)
    first[["piEN", "piEE"]] *= 1e6  # roman_ephemeris.txt is in units of 1e6 AU
    flux = 1 + event[f"fs1_{band}"] * (np.array(function(first.tolist(), times)[0]) - 1)
    if event.n_sources == 2:
        second = first.copy()
        second[["u0", "ln_rho", "t0"]] = event[["u0_2", "ln_rho_2", "t0_2"]].astype(float).to_numpy()
        flux += event[f"fs2_{band}"] * (np.array(function(second.tolist(), times)[0]) - 1)
    return flux


def relative_flux_from_positions(event, epochs):
    """The same flux from the source and lens positions saved in the Experienced
    light-curve table. Works for every Experienced event; epochs is a DataFrame
    with filt, Source_x_thE, lens0_x_thE and the other *_thE position columns.
    """
    vbm = VBMicrolensing.VBMicrolensing()
    vbm.Tol, vbm.RelTol, vbm.minannuli, vbm.a1 = 1e-4, 1e-6, 1, 0
    # The default method can fail at isolated epochs. Check outliers against Source_mu,
    # or try vbm.SetMethod(vbm.Method.Multipoly) here.
    masses = np.exp([0, event.ln_q, event.ln_q_3, event.ln_q_4][: event.n_lenses])
    lenses = np.stack([epochs[[f"lens{i}_x_thE", f"lens{i}_y_thE"]] for i in range(event.n_lenses)], axis=1)
    flux = np.ones(len(epochs))
    for j, (source, ln_rho) in enumerate([("Source", "ln_rho"), ("Source2", "ln_rho_2")][: event.n_sources], 1):
        xy = epochs[[f"{source}_x_thE", f"{source}_y_thE"]].to_numpy() + [event.shift_x, event.shift_y]
        fs = epochs.filt.map(lambda band: event[f"fs{j}_{band}"]).to_numpy(float)
        rho = np.exp(event[ln_rho])
        for i in range(len(epochs)):
            vbm.SetLensGeometry(np.column_stack((lenses[i], masses)).ravel().tolist())
            flux[i] += fs[i] * (vbm.MultiMag2(*xy[i], rho) - 1)
    return flux


def sexagesimal(ra, dec):
    def split(x):
        minutes, seconds = divmod(x * 3600, 60)
        return "{:02d}:{:02d}:{:.9f}".format(*map(int, divmod(minutes, 60)), seconds)

    return f'{split(ra/15)} {"-" if dec < 0 else "+"}{split(abs(dec))}\n'


if __name__ == "__main__":
    import matplotlib.pyplot as plt

    events = pd.read_parquet(sys.argv[1]).set_index("name", drop=False)
    event = events.loc[sys.argv[2]]
    t0, width = event.t0 + 2450000, 3 * np.exp(event.ln_tE)
    bjd = np.linspace(t0 - width, t0 + width, 5000)
    plt.plot(bjd - t0, relative_flux(event, bjd))
    plt.xlabel(f"BJD - {t0:.3f}")
    plt.ylabel("F146 flux / baseline")
    plt.title(event["name"])
    plt.show()
