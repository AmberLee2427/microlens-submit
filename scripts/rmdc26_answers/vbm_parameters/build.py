"""Build the VBM parameter tables and Roman ephemeris for both RMDC26 tiers.

Both tiers share one schema. Parameters are in VBM's own order and units, in
total-lens-mass Einstein radii, with BJD - 2450000 times and equatorial piE.
The parallax reference is Roman's position and velocity at t0_par, which VBM
reproduces when Roman's orbit is loaded as the reference ephemeris.
"""

import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path[:0] = [
    str(HERE.parent / "experienced_bagle_adapter"),
    os.environ.get("BAGLE_SRC", str(HERE.parents[3] / "BAGLE_GullsBT" / "src")),
]
from bagle.gulls import JD_ZERO, NATIVE_ECLIPTIC_OBLIQUITY_DEG, GullsBeginner, _galactic_to_event_radec, _sky_rotation
from bagle.gulls_orbit import roman_orbit5
from paths import ROOT

ZERO = JD_ZERO - 2450000
BANDS = ("F146", "F087", "F213")
STATIC = ["ln_s", "ln_q", "u0", "alpha", "ln_rho", "ln_tE", "t0", "piEN", "piEE"]
KEPLER = STATIC + ["w1", "w2", "w3", "szs", "ar"]
SOURCE2 = ["u0_2", "ln_rho_2", "t0_2"]
COLUMNS = (
    ["name", "n_lenses", "n_sources", "vbm_function", "ra_deg", "dec_deg", "t0_par"]
    + KEPLER
    + SOURCE2
    + ["ln_q_3", "ln_q_4", "shift_x", "shift_y"]
    + [f"fs1_{b}" for b in BANDS]
    + [f"fs2_{b}" for b in BANDS]
)


def write_ephemeris(path, start=2461000.5, stop=2463800.5, step=0.0625):
    """Roman's orbit in the Gulls runs, as VBM's reference-ephemeris table.

    VBM adds light travel time and Gulls did not. Distances in units of 1e6 AU
    (with piE scaled by the same factor when calling VBM) remove that term.
    """
    jd = np.arange(start, stop + step / 2, step)
    x, y, z = roman_orbit5(jd, jd[0])[0].T
    eps = np.deg2rad(NATIVE_ECLIPTIC_OBLIQUITY_DEG)
    sun = -np.column_stack((x, np.cos(eps) * y - np.sin(eps) * z, np.sin(eps) * y + np.cos(eps) * z))
    r = np.linalg.norm(sun, axis=1)
    ra = np.degrees(np.arctan2(sun[:, 1], sun[:, 0])) % 360
    dec = np.degrees(np.arcsin(sun[:, 2] / r))
    with open(path, "w") as f:
        f.write(
            "Sun as seen from Roman in the RMDC26 Gulls simulations.\n"
            "Columns: BJD, RA (deg), Dec (deg), distance (units of 1e6 AU), unused.\n"
            "Multiply piEN and piEE by 1e6 to match. This turns off the light travel time\n"
            "correction in VBM, which Gulls did not apply. vbm_example.py does it for you.\n$$SOE\n"
        )
        np.savetxt(f, np.column_stack((jd, ra, dec, r / 1e6, 0 * r)), fmt=["%.4f", "%.10f", "%.10f", "%.13e", "%d"])
        f.write("$$EOE\n")


def beginner_row(r):
    e = GullsBeginner(r)
    s, q, a = r["Planet_s"], r["Planet_q"], np.deg2rad(r["alpha"])
    ra, dec = e.event_radec
    pe, pn = _sky_rotation(ra, dec, NATIVE_ECLIPTIC_OBLIQUITY_DEG) @ [r["piEE"], r["piEN"]]
    c = s * q / (1 + q)
    t0 = r["t0lens1"] + c * r["tE_ref"] * np.cos(a)
    u0 = r["u0lens1"] + c * np.sin(a)
    out = dict(
        name=r["name"],
        n_lenses=2,
        n_sources=1 + e.has_secondary_source,
        vbm_function="BinaryLightCurveParallax",
        ra_deg=ra,
        dec_deg=dec,
        t0_par=ZERO + r["tcroin"],
        ln_s=np.log(s),
        ln_q=np.log(q),
        u0=u0,
        alpha=(a + np.pi) % (2 * np.pi),
        ln_rho=np.log(r["rho"]),
        ln_tE=np.log(r["tE_ref"]),
        t0=ZERO + t0,
        piEN=pn,
        piEE=pe,
    )
    for i, b in enumerate(BANDS):
        out[f"fs1_{b}"] = r[f"Obs_{i}_fs"]
    if e.has_secondary_source:
        phase, inc, node = np.deg2rad([r["Source2_phase"], r["Source2_inc"], r["Source2_alpha"]])
        along = r["Source2_s"] * np.cos(phase)
        across = r["Source2_s"] * np.sin(phase) * np.cos(inc)
        dx = along * np.cos(node) - across * np.sin(node)
        dy = along * np.sin(node) + across * np.cos(node)
        out["u0_2"] = u0 - dx * np.sin(a) + dy * np.cos(a)
        out["t0_2"] = ZERO + t0 - (dx * np.cos(a) + dy * np.sin(a)) * r["tE_ref"]
        out["ln_rho_2"] = np.log(r["Source2_rho"])
        for i, b in enumerate(BANDS):
            out[f"fs2_{b}"] = r[f"Obs_{i}_fs2ofs1"]
    return out


def experienced_model(r):
    from moving import ZERO_MJD, kepler_axis, make_model, parallax_ecliptic_position, roman_observer

    observer = roman_observer(ZERO_MJD + r.tref, *parallax_ecliptic_position(r.galactic_l, r.galactic_b))
    return make_model(r, r.Source_W146, observer, kepler_axis(r), centering="archived")


def experienced_row(r):
    ra, dec = _galactic_to_event_radec(r.galactic_l, r.galactic_b)
    pe, pn = _sky_rotation(ra, dec, NATIVE_ECLIPTIC_OBLIQUITY_DEG) @ [r.piEE, r.piEN]
    out = dict(
        name=r["name"],
        n_lenses=int(r.NLens),
        n_sources=int(r.NSource),
        vbm_function=None,
        ra_deg=ra,
        dec_deg=dec,
        t0_par=ZERO + r.tref,
        ln_q=np.log(r.Planet_0_q),
        ln_rho=np.log(r.rho),
        ln_tE=np.log(r.tE_ref),
        piEN=pn,
        piEE=pe,
    )
    for i in range(1, out["n_lenses"] - 1):
        out[f"ln_q_{i+2}"] = np.log(r[f"Planet_{i}_q"])
    if out["n_sources"] == 2:
        out["ln_rho_2"] = np.log(r.Source2_rho)
    for i, b in enumerate(BANDS):
        out[f"fs1_{b}"] = r[f"Obs_{i}_fs"]
        if r.NSource == 2:
            out[f"fs2_{b}"] = r[f"Obs_{i}_fs2"]
    out["shift_x"] = out["shift_y"] = 0.0
    if out["n_lenses"] == 2:
        # Gulls centred two-lens events twice. ln_s...t0 already include this
        # offset; the saved source positions need it added.
        from moving import ZERO_MJD, kepler_axis

        q = r.Planet_0_q
        out["shift_x"], out["shift_y"] = -q / (1 + q) * kepler_axis(r)([ZERO_MJD + r.tref])[0]
    if (out["n_lenses"], out["n_sources"]) == (2, 1):
        from high_level import to_vbm

        m = experienced_model(r)
        _, p = to_vbm(m, [m.t0])
        p[7:9] = pn, pe
        p[3] %= 2 * np.pi
        out.update(zip(KEPLER, p), vbm_function="BinaryLightCurveKepler")
    return out


def table(rows):
    d = pd.DataFrame(rows).reindex(columns=COLUMNS).sort_values("name", ignore_index=True)
    d["vbm_function"] = d.vbm_function.astype("string")
    return d.astype({c: float for c in COLUMNS[4:]})


if __name__ == "__main__":
    out = HERE / "output"
    out.mkdir(exist_ok=True)
    write_ephemeris(out / "roman_ephemeris.txt")
    b = pd.read_parquet(ROOT / "truth_export/RMDC26_Beginner_Gulls_truth.parquet")
    x = pd.read_parquet(ROOT / "truth_export/RMDC26_Experienced_Gulls_truth.parquet")
    b = b.astype(object).where(b.notna(), None)
    for tier, rows in (
        ("Beginner", [beginner_row(r) for r in b.to_dict("records")]),
        ("Experienced", [experienced_row(r) for _, r in x.iterrows()]),
    ):
        d = table(rows)
        d.to_parquet(out / f"RMDC26_{tier}_VBM_parameters.parquet", index=False)
        print(tier, len(d), d.groupby(["n_lenses", "n_sources"]).vbm_function.agg(["size", "count"]).to_string())
