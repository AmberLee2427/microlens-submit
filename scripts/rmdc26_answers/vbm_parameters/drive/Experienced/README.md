# Experienced answers

2,079 events with two to four lenses and one or two sources. The lenses orbit, and so do binary sources. Some sources are variable, and some lenses are luminous.

| File | |
|---|---|
| `RMDC26_Experienced_Gulls_truth.parquet` | Parameters given to Gulls |
| `RMDC26_Experienced_VBM_parameters.parquet` | The same models for VBMicrolensing |
| `RMDC26_Experienced_Gulls_lightcurve_truth.parquet` | 103 million observations, 47.6 GB |
| `RMDC26_Experienced_lightcurve_columns.md` | Light-curve column definitions |

## Read one event

This reads one event without loading the whole file.

```python
import pandas as pd

name = "RMDC26_002067"
truth = pd.read_parquet("RMDC26_Experienced_Gulls_truth.parquet").set_index("name").loc[name]
curve = pd.read_parquet("RMDC26_Experienced_Gulls_lightcurve_truth.parquet",
                        filters=[("name", "==", name)])
```

## Which flux to use

| To compare with | Use |
|---|---|
| The challenge data | `flux_uJy`, `flux_err_uJy` |
| The final noiseless model | `true_relative_flux_replay`, which includes variability and lens light |
| A microlensing model, such as the VBM parameters | `true_relative_flux`, before variability and any later lens light |

Drop saturated points (`saturation_flag == 1`). For astrometry, also drop points with `flux_uJy / flux_err_uJy < 5`.

## VBM parameters

| Events | | How to model them |
|---:|---|---|
| 491 | Two lenses, one source | `BinaryLightCurveKepler`, with every parameter in the table |
| 344 | Two lenses, two sources | From saved positions |
| 1,244 | Three or four lenses | From saved positions |

VBM has no single light-curve function for the last two groups, so `vbm_function` is empty. The light-curve table does have the source and lens positions at every observation. `relative_flux_from_positions` in `vbm_example.py` combines them with the masses, source sizes and fluxes in the VBM table:

```python
from vbm_example import relative_flux_from_positions

vbm = pd.read_parquet("RMDC26_Experienced_VBM_parameters.parquet").set_index("name").loc[name]
flux = relative_flux_from_positions(vbm, curve)
```

## Before you use these

- **Two-lens events (835).** Gulls shifted the source track by a constant offset. The VBM parameters include it, so they reproduce the released curves. `t0lens1` and `u0lens1` in the Gulls truth do not.
- **Astrometry with a stellar companion (188).** The companion's light was placed at a planet's position in the source-plus-lens centroid. Photometry is unaffected.
- **Lens light.** Where it was added after the simulation, the fraction falling inside the aperture is approximate.
- **`Planet_i` columns** can describe a stellar companion, so a mass ratio above 1 is not an error.
- In the Gulls truth, `alpha` is in degrees from ecliptic north toward ecliptic east.

`Known issues/` lists the affected events for the first two.
