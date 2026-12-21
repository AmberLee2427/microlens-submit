# Experienced light-curve columns

One row per observation, 49,488 per event. Most work needs only the first two tables. Relative fluxes include blending, and `_replay` marks the final version of a quantity.

**Data, as given to challenge participants**

| Column | Unit | |
|---|---|---|
| `name` | | Event ID |
| `bjd` | day | Observation date |
| `filt` | | `F146`, `F087` or `F213` |
| `flux_uJy`, `flux_err_uJy` | µJy | Measured flux and 1-sigma uncertainty. Can be negative |
| `saturation_flag` | | 1 if saturated. The flux is not capped |
| `measured_ra_deg`, `measured_dec_deg` | deg | Measured centroid, ICRS |
| `measured_ra_err_deg`, `measured_dec_err_deg` | deg | Uncertainties in each coordinate. RA includes the cos(Dec) factor |
| `extinction` | mag | Extinction in this filter |
| `obs_x`, `obs_y`, `obs_z` | au | Observer position, ecliptic |
| `l_deg`, `b_deg`, `ra_deg`, `dec_deg` | deg | Event position, Galactic and ICRS |

**Noiseless model**

| Column | Unit | |
|---|---|---|
| `true_relative_flux_replay` | | Final flux, with variability and lens light |
| `true_relative_flux` | | Flux before variability and any later lens light. Matches the VBM parameters |
| `true_mag` | AB mag | `true_relative_flux_replay` as a magnitude |
| `true_RA_deg`, `true_Dec_deg` | deg | Centroid, ICRS |
| `ecliptic_lambda_noiseless_deg`, `ecliptic_beta_noiseless_deg` | deg | Centroid, ecliptic |
| `best_single_lens_fit` | | Best single-lens model |

**Sources and lenses.** Positions are in Einstein radii, with x toward ecliptic East and y toward ecliptic North.

| Column | |
|---|---|
| `Source_x_thE`, `Source_y_thE` | Source position without lensing |
| `lensed_Source_x_thE`, `lensed_Source_y_thE` | Centroid of its images |
| `Source_mu`, `Source_relative_flux`, `Source_nimages` | Magnification, flux contribution and number of images |
| `Source2_*`, `lensed_Source2_*` | The same for the second source |
| `lens0_x_thE`, `lens0_y_thE`, up to `lens3_*` | Lens positions |
| `blended_sources_only_x_thetaE`, `blended_sources_only_y_thetaE` | Centroid of all source images |
| `blended_sources_lensed_x_thetaE`, `blended_sources_lensed_y_thetaE` | The same with lens light included |
| `parallax_shift_t`, `parallax_shift_u` | Parallax shift along and across the source track |
| `fractional_total_source_flux` | Total magnified source flux over the baseline flux of source 1 |
| `vbm_astrox1_Source_thE`, `vbm_astrox2_Source_thE`, and `Source2` versions | Image centroids in VBM's internal frame |

**Other forms of the photometry and astrometry**

| Column | Unit | |
|---|---|---|
| `measured_relative_flux_replay`, `measured_relative_flux_error_replay` | | `flux_uJy` and its error in relative flux |
| `mag`, `mag_err` | AB mag | Measurement as a magnitude. Prefer flux when faint |
| `sigma_astrometric_mas` | mas | Astrometric uncertainty per axis |
| `m0` | AB mag | Magnitude of a relative flux of 1 |
| `Simulation_time` | day | `bjd` - 2461406.5 |
| `observatory_code` | | 0 or 3 = F146, 1 or 4 = F087, 2 or 5 = F213 |

**Event values, repeated on every row.** For full precision and definitions, use the Gulls truth table.

| Column | Unit | |
|---|---|---|
| `t0`, `u0`, `tE`, `alpha`, `piE`, `rho`, `s`, `q` | day, deg | Gulls parameters. `t0` is in days from JD 2461406.5 |
| `thetaE`, `murel` | mas, mas/yr | Einstein radius, relative proper motion |
| `fs1` | | Source 1's fraction of the baseline flux |
| `mag_source1`, `mag_source2`, `mag_lens`, `mag_ambient` | AB mag | Component magnitudes |
| `label` | | `1S` or `2S`: number of sources |
| `usevar` | | True if the source is variable |
| `delta_chi2_pspl` | | Chi-squared improvement over a point-source, point-lens fit |
| `is_low_significance` | | Low chi-squared for the event against a flat light curve (below 500) |
| `is_out_of_season` | | True if `t0` falls outside the observing seasons |
| `is_glitched` | | True if any observation is saturated |

**How the final photometry was made.** Lens light was missing from two of the three simulation runs and was added afterward, followed by source variability. These columns record the steps. They are not needed for fitting.

| Column | |
|---|---|
| `measured_relative_flux`, `measured_relative_flux_error`, `true_relative_flux_error` | Original Gulls output. The last repeats the measurement error |
| `photometric_base_true_relative_flux`, `photometric_base_measured_relative_flux`, `photometric_base_measured_relative_flux_error` | After adding lens light, before variability |
| `variability_truth_delta` | Variability signal added to the flux |
| `variability_flux` | Variability relative to the source flux |
| `variability_noise_scale` | Final uncertainty over the uncertainty before variability |
| `true_relative_flux_var`, `measured_relative_flux_var`, `measured_relative_flux_var_error`, `var_flux_signal` | Variability as first applied, without the added lens light |
| `mag_novar`, `mag_err_novar`, `true_mag_novar` | Original magnitudes without variability |
| `saturation_flag_replay` | Same as `saturation_flag` |
| `saturation_flag_pre_replay` | Saturation flag before variability |
| `measured_ra_deg_pre_replay`, `measured_dec_deg_pre_replay`, their `_err_` versions, `sigma_astrometric_mas_pre_replay` | Astrometry before the lens-light correction |
| `photometric_fastap_alpha`, `photometric_fastap_beta`, `photometric_fastap_systematic` | Noise model: variance = `beta + alpha*F + (systematic*F)^2` |

Events 765, 786, 789, 970, 1221, 1385, 2105 and 2157 were too saturated to release and are not in any table.
