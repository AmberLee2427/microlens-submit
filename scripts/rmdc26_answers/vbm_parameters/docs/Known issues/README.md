# Known issues

Two Gulls bugs affect the Experienced data. They are part of the released data, so fits to it can be offset from the Gulls truth. The Beginner tier is not affected.

## 1. Shifted source track in two-lens events

All 835 two-lens events. Gulls converted from the primary lens to the center of mass twice, moving the source by a constant `-q/(1+q)` times the lens separation vector at `tref`. This changes both magnification and centroids.

`two_lens_offsets.csv` gives the offset for each event, and the `t0` and `u0` that match the released curve. Keep the original `tref` for the parallax and the orbits. `RMDC26_Experienced_VBM_parameters.parquet` already includes the offset. Do not apply it twice.

The saved `Source_x_thE`, `Source_y_thE` and their `Source2` equivalents do not include it.

## 2. Misplaced companion light in the astrometry

188 events with a planet and a stellar companion. The companion's light was put at the planet's position when computing the source-plus-lens centroid. Photometry and the source-only centroids are correct. In 63 of these events the companion is dark, so the effect is negligible.

| File | |
|---|---|
| `companion_light_events.csv` | All 188 events, with the lens index that was used and the correct one |
| `companion_light_significant.csv` | The 100 events where the shift exceeds the averaged F146 noise |
| `companion_light_blend_test.csv` | Whether an unrelated blended star could mimic the shift, by event and filter |
| `companion_light_plots.html` | Interactive plots of that test. Open in a browser |

In `companion_light_significant.csv`, the shift is averaged over bins of 500 to 1,000 observations. For 41 of the 100 events a blended star could absorb it, and for 59 it could not. Treat the astrometry of those 59 with the most care.
