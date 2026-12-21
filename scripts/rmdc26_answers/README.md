# RMDC26 answer scripts

The scripts behind the [RMDC26 Answers](https://drive.google.com/drive/folders/1o8XTabtu-kY8b5wzIi4pAaFu4gF4q9JF) Drive folder. They are here as a public record of how the conversions were made, and are not part of the `microlens-submit` package.

**To plot an event from the answers**, you only need [`vbm_parameters/vbm_example.py`](vbm_parameters/vbm_example.py) and the files on Drive.

The rest is for rebuilding or checking the answers:

| Folder | Contents |
|---|---|
| `vbm_parameters/` | Converts the Gulls truth to VBMicrolensing parameters and checks the result. `docs/` has copies of the Drive READMEs and column guides. |
| `experienced_bagle_adapter/` | Models Experienced events in BAGLE and VBMicrolensing and compares them with the Gulls light curves. |

## Setup

- **Truth tables:** put the two `*_Gulls_truth.parquet` files from Drive in a folder called `truth_export/`, and set `RMDC26_DATA` to the folder that contains it.
- **BAGLE:** use the [`gulls-beginner-parameterization`](https://github.com/MovingUniverseLab/BAGLE_Microlensing/pull/47) branch, and set `BAGLE_SRC` to its `src/` folder. Put that folder on `PYTHONPATH` for the scripts in `experienced_bagle_adapter/`.
- **Drive access:** scripts that read light curves from Drive use a private `gdrive` helper that is not included here. The same light curves can be downloaded from the Drive folder.

## Rebuild the VBM tables

From `vbm_parameters/`:

```sh
python build.py                  # writes output/
python validate_beginner.py      # needs the Beginner light curves
python validate_experienced.py   # needs the Experienced light curves
python validate_drive.py         # samples released curves from Drive
```

## Finding your way around `experienced_bagle_adapter/`

| Files | Purpose |
|---|---|
| `moving.py`, `high_level.py` | The BAGLE model and its conversion to VBMicrolensing. Start with `example_high_level.py`. |
| `binary_sources.py`, `hierarchy.py` | Two-source events, and events with three or four lenses. |
| `catalog_*.py`, `hierarchy_catalog.py`, `multilens_saved_geometry.py` | Comparisons across the full catalog. |
| `*_companion_*.py`, `fixed_event_blend.py`, `sky_astrometry.py` | The companion-light problem described in `Known issues` on Drive. |
| `diagnose_*.py`, `*_control.py`, `hierarchy_crash_*.py`, `plot_*.py` | One-off investigations of individual events. Most need results from the catalog scripts. |
| `vbm_issue/` | Test cases for [VBMicrolensing issue 88](https://github.com/valboz/VBMicrolensing/issues/88). |
| `test_*.py` | Tests. These also need cached light curves, so the package's CI skips them. |
