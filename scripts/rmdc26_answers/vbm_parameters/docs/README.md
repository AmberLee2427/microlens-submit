# RMDC26 answers

The simulated truth behind the Roman microlensing data challenge, made with Gulls. There are 188 Beginner events and 2,079 Experienced events. `name` (e.g. `RMDC26_000028`) matches the challenge data and links every table here.

| In each tier folder | |
|---|---|
| `README.md` | What is particular to that tier |
| `*_Gulls_truth.parquet` | One row per event: the parameters given to Gulls |
| `*_VBM_parameters.parquet` | One row per event: the same model, ready for VBMicrolensing |
| `*_Gulls_lightcurve_truth.parquet` | One row per observation: data and noiseless model |
| `*_lightcurve_columns.md` | Definitions of the light-curve columns |

| Shared | |
|---|---|
| `vbm_example.py` | Turns a row of VBM parameters into a light curve |
| `roman_ephemeris.txt` | Roman's orbit in the simulations, needed for the parallax |
| `Known issues/` | Two simulator bugs that affect some Experienced events |

## Plot an event

Keep `roman_ephemeris.txt` next to `vbm_example.py`, then:

```sh
pip install "VBMicrolensing>=5.7" pandas pyarrow matplotlib
python vbm_example.py Beginner/RMDC26_Beginner_VBM_parameters.parquet RMDC26_000028
```

In Python, `relative_flux(event, bjd, band)` returns flux relative to the unlensed baseline, blending included.

## VBM parameters

These follow VBM's order and units. `ln` is the natural log. Lengths are in Einstein radii of the total lens mass. Times are BJD - 2450000.

| Column | |
|---|---|
| `vbm_function` | VBM function to call. Empty if no single function covers the event |
| `ln_s`, `ln_q`, `u0`, `alpha`, `ln_rho`, `ln_tE`, `t0` | Usual binary-lens parameters, about the center of mass. `alpha` in radians, `tE` in days |
| `piEN`, `piEE` | Parallax toward equatorial North and East, lens motion relative to source |
| `t0_par` | Parallax reference time. The reference frame is Roman's, not Earth's |
| `w1`, `w2`, `w3`, `szs`, `ar` | Lens orbit at `t0`, for `BinaryLightCurveKepler` |
| `u0_2`, `ln_rho_2`, `t0_2` | Second source |
| `ln_q_3`, `ln_q_4` | Third and fourth lens masses, relative to the first |
| `fs1_*`, `fs2_*` | Fraction of the baseline flux from each source, by filter |
| `ra_deg`, `dec_deg` | Event direction used for the parallax |
| `shift_x`, `shift_y` | Offset to add to saved source positions. See the Experienced README |

`flux = 1 + fs1*(A1 - 1) + fs2*(A2 - 1)`

## Using the Gulls truth directly

Gulls has its own conventions, so its values cannot be passed straight to another code.

- `t0lens1`, `tref` and `tcroin` count days from JD 2461406.5. The `bjd` columns are already absolute.
- `t0lens1` and `u0lens1` are closest approach to the primary lens, not the center of mass.
- `piEN` and `piEE` are ecliptic, not equatorial.
- Parallax is relative to Roman's position and velocity at the reference time.
- `alpha` is defined differently in the two tiers. See each README.
