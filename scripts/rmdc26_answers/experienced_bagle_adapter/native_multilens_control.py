"""Compare the custom Gulls VBM library with saved multi-lens observables."""

import argparse
import hashlib
import json
import subprocess
from pathlib import Path

import numpy as np
import pandas as pd
from catalog_render import ROOT
from hierarchy_epoch_control import predict


def main():
    parser = argparse.ArgumentParser(__doc__)
    parser.add_argument(
        "names", nargs="*", default=["RMDC26_000686", "RMDC26_000957", "RMDC26_001898", "RMDC26_001267"]
    )
    args = parser.parse_args()
    rows = pd.read_parquet(ROOT / "truth_export/RMDC26_Experienced_Gulls_truth.parquet").set_index("name")
    driver = Path(__file__).resolve().with_name("native_multilens_driver")
    records = []
    for name in args.names:
        row = rows.loc[name]
        data = pd.read_parquet(Path("hierarchy_catalog_cache") / (name + ".parquet"))
        previous = json.loads(Path("hierarchy_catalog_results", name + ".json").read_text())
        times = sorted({previous[key]["worst_time"] for key in ("fractional_flux_ppm", "centroid_vector_mas")})
        n, ns = int(row.NLens), int(row.NSource)
        masses = np.array([1.0] + [row[f"Planet_{i}_q"] for i in range(n - 1)])
        suffixes = ["", "2"][:ns]
        for time in times:
            saved = data.iloc[np.argmin(abs(data.Simulation_time.to_numpy() - time))]
            lenses, sources, _ = predict(row, [time])
            saved_lenses = np.array([[saved[f"lens{i}_x_thE"], saved[f"lens{i}_y_thE"]] for i in range(n)])
            band = {"F146": 0, "F087": 1, "F213": 2}[saved.filt]
            weights = np.array([row[f"Obs_{band}_fs{s}"] for s in suffixes])
            saved_mags = np.array([saved[f"Source{s}_mu"] for s in suffixes])
            saved_centers = np.array(
                [[saved[f"lensed_Source{s}_x_thE"], saved[f"lensed_Source{s}_y_thE"]] for s in suffixes]
            )
            truth_centroid = np.sum(saved_centers * (weights * saved_mags)[:, None], axis=0) / np.sum(
                weights * saved_mags
            )
            for geometry, lens in [("parameter", lenses[0]), ("saved", saved_lenses)]:
                for method in ("Nopoly", "Singlepoly", "Multipoly"):
                    magnifications, centers = [], []
                    record = dict(name=name, time=time, filter=str(saved.filt), geometry=geometry, method=method)
                    try:
                        for j, suffix in enumerate(suffixes):
                            source = (
                                sources[0, j]
                                if geometry == "parameter"
                                else np.array([saved[f"Source{suffix}_x_thE"], saved[f"Source{suffix}_y_thE"]])
                            )
                            rho = row.rho if j == 0 else row.Source2_rho
                            fields = [str(n), method] + [
                                format(float(value), ".17g")
                                for value in (*source, rho, *np.column_stack((lens, masses)).ravel())
                            ]
                            run = subprocess.run(
                                [str(driver)], input=" ".join(fields) + "\n", capture_output=True, text=True, timeout=15
                            )
                            lines = [line for line in run.stdout.splitlines() if line.startswith("RESULT ")]
                            if run.returncode or len(lines) != 1:
                                raise RuntimeError(f"Native exit {run.returncode}: {run.stderr[-1000:]}")
                            mag, x, y = map(float, lines[0].split()[1:])
                            magnifications.append(mag)
                            centers.append([x, y])
                        mags = np.array(magnifications)
                        centroid = np.sum(np.array(centers) * (weights * mags)[:, None], axis=0) / np.sum(
                            weights * mags
                        )
                        flux = 1 + np.sum(weights * (mags - 1))
                        record.update(
                            status="returned",
                            magnifications=magnifications,
                            saved_magnifications=saved_mags.tolist(),
                            fractional_flux_ppm=float((flux / saved.true_relative_flux - 1) * 1e6),
                            centroid_vector_mas=float(np.linalg.norm(centroid - truth_centroid) * row.thetaE),
                        )
                    except (RuntimeError, subprocess.TimeoutExpired) as error:
                        record.update(status="failed", reason=str(error))
                    records.append(record)
                    print(json.dumps(record), flush=True)
    source = ROOT / "gulls_mp/src/classes/VBMicrolensingLibrary.cpp"
    output = dict(
        source=str(source),
        source_sha256=hashlib.sha256(source.read_bytes()).hexdigest(),
        source_version="5.3.3, custom Gulls copy; not authenticated as released executable",
        settings=dict(Tol=1e-4, RelTol=1e-6, a1=0, astrometry=True),
        records=records,
    )
    Path("native_multilens_control.json").write_text(json.dumps(output, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    main()
