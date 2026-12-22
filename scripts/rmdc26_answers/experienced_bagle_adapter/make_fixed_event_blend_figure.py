"""Plot the corrected physical blend-only test, using compact offline data."""

import base64
import gzip
import json
import re
from pathlib import Path

import numpy as np
import pandas as pd
from fixed_event_blend import BASE, OUT


def main():
    bins = pd.read_parquet(OUT / "binned_comparison.parquet")
    meta = pd.read_csv(BASE / "publishing/RMDC26_Experienced_companion_astrometry_events.csv").set_index("name")
    bands = ["F146", "F087", "F213"]
    payload = {"events": [], "counts": {}}
    for minimum in [100, 500]:
        for band in bands:
            sel = bins[(bins["count"] >= minimum) & (bins.filt == band)]
            original = set(sel.loc[sel.raw_mean_vector_over_stacked_sigma > 1, "name"])
            model = set(sel.loc[sel.fixed_event_blend_mean_vector_over_stacked_sigma > 1, "name"])
            payload["counts"][band + str(minimum)] = {
                "events": int(sel.name.nunique()),
                "raw": len(original),
                "fixed_event_blend": len(model),
                "rawRemain": len(original & model),
            }
    for name, info in meta.iterrows():
        if info.dark_companion_all_bands:
            continue
        group = bins[(bins.name == name) & (bins["count"] >= 100)]
        if not len(group):
            continue
        wide = info.epochs_star_source_beyond_aperture_diameter
        color = 0 if wide == 0 else 2 if wide == info.usable_epochs else 1
        rows = []
        for _, b in group.iterrows():
            row = [
                bands.index(b.filt),
                int(b["count"]),
                b.time_start,
                b.time_end,
                b.time_mean,
                b.raw_sigma_mean_axis_mas,
            ]
            for mode in ["raw", "fixed_event_blend"]:
                row.extend(
                    [
                        b[mode + "_mean_x_mas"] / b[mode + "_sigma_mean_axis_mas"],
                        b[mode + "_mean_y_mas"] / b[mode + "_sigma_mean_axis_mas"],
                    ]
                )
            rows.append([float(f"{v:.9g}") if isinstance(v, (float, np.floating)) else v for v in row])
        payload["events"].append({"id": name, "color": color, "bins": rows})
    encoded = base64.b64encode(gzip.compress(json.dumps(payload, separators=(",", ":")).encode())).decode()
    text = Path(__file__).with_name("binned_companion_template.html").read_text()
    text = re.sub(r"<p><strong>Interpretation withdrawn:</strong>.*?</p>", "", text, count=1)
    text = re.sub(r'<option value="tied_lens_light">.*?</option>', "", text, count=1)
    text = text.replace(
        "const modes={raw:6,tied_lens_light:8,independent_blend:10};", "const modes={raw:6,fixed_event_blend:8};"
    )
    text = text.replace("independent_blend", "fixed_event_blend")
    text = text.replace(
        "Does the companion-light error survive averaging about 1,000 epochs?",
        "Can unrelated blend light explain the astrometry with the event model fixed?",
    )
    text = text.replace("Original bug — no fit", "Companion-light indexing displacement")
    text = text.replace(
        '<option value="fixed_event_blend">After independent-blend fit</option>',
        '<option value="fixed_event_blend" selected>Model with unrelated blend minus saved Gulls</option>',
    )
    text = text.replace(
        "Largest remainder after blend fit / uncertainty", "Largest model–Gulls difference / uncertainty"
    )
    text = text.replace(
        "Largest original mean shift / uncertainty of mean (log scale)",
        "Largest original indexing shift / uncertainty of mean (log scale)",
    )
    text = text.replace(
        "Above the averaged uncertainty: ${c.raw} before any fit; ${c.fixed_event_blend} after the independent-blend fit.",
        "${c.raw} exceed the averaged uncertainty when companion light moves to the star; ${c.rawRemain} of those still exceed it after fitting unrelated blend astrometry.",
    )
    text = text.replace("after blend fit ${f(e.blend)} ×.", "model minus saved Gulls ${f(e.blend)} ×.")
    begin = text.index('<p class="muted">This figure tests')
    end = text.index("<script>", begin)
    caption = """<p class="muted">This figure tests whether unrelated blend light can reproduce the saved Experienced astrometry when the model places companion light at the star instead of the planet. The fit holds all source and lens positions, motions, parallaxes, orbits, magnifications and stellar fluxes fixed. It fits only the unrelated blend’s position, proper motion and nonnegative absolute parallax, separately in each filter. The blend uses the remaining constant photometric light, so the fit preserves the non-variable light curve to input precision.</p>
<p class="muted">Each dot in the upper panel represents one event. Its horizontal position shows the largest binned displacement from moving the companion’s light to the star. Its vertical position shows the largest binned difference between the model with unrelated blend light and the saved Gulls noiseless centroid. These maxima can occur in different bins. The lower panel shows the selected event over time, with a choice of those two comparisons. Both differences subtract the saved Gulls centroid. The colors show whether the source and stellar companion centers remain within one reference aperture diameter; they do not measure how much light enters the aperture.</p>
<p class="muted">The fit uses every usable observation in each filter before binning. Each bin averages signed x/y differences, then takes their vector length, so opposite shifts can cancel. Bins contain at most 1,000 observations and never cross gaps longer than one day. The default shows bins of 500–1,000 observations, typically about nine days in F146. The smaller-bin option includes 100–499 observations. Horizontal marks span the contributing observations. The uncertainty of each averaged coordinate is √Σσᵢ²/N, assuming independent random errors. Dashed lines mark a vector length equal to that uncertainty; they do not mark a formal detection threshold.</p>
<p class="muted">The blend model includes ambient light in both the centroid numerator and denominator, while Gulls omits it from both. The model–Gulls differences therefore do not measure the indexing bug alone. Gulls also includes all component light without calculating aperture losses and omits source variability from its centroid. The plot excludes effectively dark companions and bins below 100 observations; the tables retain all systems.</p>
"""
    text = text[:begin] + caption + text[end:]
    text = text.replace("__PAYLOAD__", encoded)
    path = OUT / "RMDC26_Experienced_fixed_event_blend.html"
    path.write_text(text)
    print(path, len(text), "bytes")


if __name__ == "__main__":
    main()
