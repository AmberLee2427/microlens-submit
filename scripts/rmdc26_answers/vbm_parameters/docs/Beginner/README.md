# Beginner answers

188 binary-lens events, 117 of them with two sources. The lenses do not orbit, sources have uniform brightness, and there is no lens light. Photometry only: the centroid columns are all zero.

| File | |
|---|---|
| `RMDC26_Beginner_Gulls_truth.parquet` | Parameters given to Gulls |
| `RMDC26_Beginner_VBM_parameters.parquet` | The same models for VBMicrolensing |
| `RMDC26_Beginner_Gulls_lightcurve_truth.parquet` | 9.2 million observations, 670 MB |
| `RMDC26_Beginner_lightcurve_columns.md` | Light-curve column definitions |

## Read one event

```python
import pandas as pd

name = "RMDC26_000028"
truth = pd.read_parquet("RMDC26_Beginner_Gulls_truth.parquet").set_index("name").loc[name]
curve = pd.read_parquet("RMDC26_Beginner_Gulls_lightcurve_truth.parquet",
                        filters=[("name", "==", name)])
```

Compare models with `true_relative_flux` (no noise) or `measured_relative_flux`. Both include blending and have a baseline of 1.

## VBM parameters

These cover every event. Rebuilt light curves agree with `true_relative_flux` to better than 0.02% at every observation. With two sources, call the function once per source, as `vbm_example.py` does.

In the Gulls truth, `alpha` is in degrees from the primary-to-secondary lens axis.
