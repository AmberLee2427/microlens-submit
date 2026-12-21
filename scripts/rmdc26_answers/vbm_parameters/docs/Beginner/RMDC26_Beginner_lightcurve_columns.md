# Beginner light-curve columns

One row per observation. Most work needs only the first table. Fluxes are relative to the unlensed baseline and include blending.

| Column | Unit | |
|---|---|---|
| `name` | | Event ID |
| `bjd` | day | Observation date. `BJD` is an identical copy |
| `filt` | | `F146`, `F087` or `F213` |
| `measured_relative_flux` | | Measurement, with noise |
| `measured_relative_flux_error` | | Its 1-sigma uncertainty |
| `true_relative_flux` | | Noiseless model |
| `saturation_flag` | | 1 if saturated |

| Model detail | Unit | |
|---|---|---|
| `Simulation_time` | day | `bjd` - 2461406.5, at higher precision |
| `source1_relative_flux`, `source2_relative_flux` | | Contribution of each magnified source |
| `best_single_lens_fit` | | Best single-lens model |
| `source_x`, `source_y`, `source2_x`, `source2_y` | Einstein radii | Source positions |
| `lens1_x`, `lens1_y`, `lens2_x`, `lens2_y` | Einstein radii | Lens positions |
| `parallax_shift_t`, `parallax_shift_u` | Einstein radii | Parallax shift along and across the source track |
| `parallax_shift_x`, `parallax_shift_y`, `parallax_shift_z` | au | Observer position, ecliptic |

| Bookkeeping | |
|---|---|
| `observatory_code` | 0 = F146, 1 = F087, 2 = F213 |
| `runname`, `field`, `subrun`, `event` | Gulls run and event numbers |
| `source_archive`, `source_archive_member`, `source_file` | Original Gulls output file |

Ignore `true_relative_flux_error`, which repeats the measurement error, and the eight `*_centroid*` columns, which are zero.
