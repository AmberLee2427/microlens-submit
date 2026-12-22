"""Evaluate a saved problem epoch using fresh stock VBM engines."""

import argparse
import importlib.metadata
import json
from pathlib import Path

import numpy as np
import pandas as pd
import VBMicrolensing
from catalog_render import ROOT
from hierarchy_epoch_control import predict


def main():
    parser = argparse.ArgumentParser(__doc__)
    parser.add_argument("name")
    parser.add_argument("--time", required=True, type=float)
    args = parser.parse_args()
    row = pd.read_parquet(ROOT / "truth_export/RMDC26_Experienced_Gulls_truth.parquet").set_index("name").loc[args.name]
    data = pd.read_parquet(Path("hierarchy_catalog_cache", args.name + ".parquet"))
    saved = data.iloc[np.argmin(abs(data.Simulation_time - args.time))]
    lens, sources, _ = predict(row, [float(saved.Simulation_time)])
    q = np.array([1.0] + [row[f"Planet_{i}_q"] for i in range(int(row.NLens) - 1)])
    suffixes = ["", "2"][: int(row.NSource)]
    band, code = {"F146": ("W146", 0), "F087": ("Z087", 1), "F213": ("K213", 2)}[saved.filt]
    weights = np.array([row[f"Obs_{code}_fs{s}"] for s in suffixes])
    magnifications, centroids = [], []
    for j, suffix in enumerate(suffixes):
        engine = VBMicrolensing.VBMicrolensing()
        engine.SetMethod(engine.Method.Nopoly)
        engine.Tol, engine.RelTol, engine.a1, engine.astrometry = 1e-4, 1e-6, 0.0, True
        rho = float(row.rho if j == 0 else row.Source2_rho)
        distances = np.linalg.norm(lens[0] - sources[0, j], axis=1) / np.sqrt(q)
        i = int(np.argmin(distances))
        if distances[i] < 10 and row[f"Source{suffix}_{band}"] < 40:
            engine.SetLensGeometry(np.column_stack((lens[0], q)).ravel().tolist())
            mag = engine.MultiMag2(*sources[0, j], rho)
            centroid = np.array([engine.astrox1, engine.astrox2])
        else:
            mag = engine.ESPLMag2(float(distances[i]), rho / np.sqrt(q[i]))
            delta = sources[0, j] - lens[0, i]
            centroid = lens[0, i] + engine.astrox1 * np.sqrt(q[i]) * delta / np.linalg.norm(delta)
        magnifications.append(mag)
        centroids.append(centroid)
    mags = np.array(magnifications)
    center = np.sum(np.array(centroids) * (weights * mags)[:, None], axis=0) / np.sum(weights * mags)
    truth_mags = np.array([saved[f"Source{s}_mu"] for s in suffixes])
    truth_centers = np.array([[saved[f"lensed_Source{s}_x_thE"], saved[f"lensed_Source{s}_y_thE"]] for s in suffixes])
    truth_center = np.sum(truth_centers * (weights * truth_mags)[:, None], axis=0) / np.sum(weights * truth_mags)
    flux = 1 + np.sum(weights * (mags - 1))
    print(
        json.dumps(
            dict(
                version=importlib.metadata.version("VBMicrolensing"),
                name=args.name,
                time=float(saved.Simulation_time),
                magnifications=magnifications,
                flux_ppm=float((flux / saved.true_relative_flux - 1) * 1e6),
                centroid_mas=float(np.linalg.norm(center - truth_center) * row.thetaE),
            )
        ),
        flush=True,
    )


if __name__ == "__main__":
    main()
