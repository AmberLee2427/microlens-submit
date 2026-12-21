"""Plot the event-1267 stock-VBM centroid glitch, including nearby predictions."""

import argparse
import importlib.metadata
import json
import textwrap
from pathlib import Path

import numpy as np
import pandas as pd
from catalog_render import ROOT
from hierarchy_epoch_control import predict

HERE = Path(__file__).resolve().parent
OUT = HERE / "event_1267_centroid"
NAME = "RMDC26_001267"
TIME = 1323.161473843513
HALF_WIDTH = 0.5


def inputs():
    row = pd.read_parquet(ROOT / "truth_export/RMDC26_Experienced_Gulls_truth.parquet").set_index("name").loc[NAME]
    data = pd.read_parquet(HERE / "hierarchy_catalog_cache" / (NAME + ".parquet"))
    data = (
        data[(data.filt == "F146") & (abs(data.Simulation_time - TIME) <= HALF_WIDTH)]
        .sort_values("Simulation_time")
        .reset_index(drop=True)
    )
    times = np.unique(np.r_[data.Simulation_time.to_numpy(), np.linspace(TIME - HALF_WIDTH, TIME + HALF_WIDTH, 2001)])
    return row, data, times


def evaluate(version):
    import VBMicrolensing

    assert importlib.metadata.version("VBMicrolensing") == version
    row, data, times = inputs()
    lenses, sources, _ = predict(row, times)
    q = np.array([1.0] + [row[f"Planet_{i}_q"] for i in range(int(row.NLens) - 1)])
    weights = np.array([row.Obs_0_fs, row.Obs_0_fs2])
    magnifications = np.empty((len(times), 2))
    centers = np.empty((len(times), 2, 2))
    engine = VBMicrolensing.VBMicrolensing()
    engine.SetMethod(engine.Method.Nopoly)
    engine.Tol, engine.RelTol, engine.a1, engine.astrometry = 1e-4, 1e-6, 0.0, True
    for k in range(len(times)):
        for j, suffix in enumerate(["", "2"]):
            rho = float(row.rho if j == 0 else row.Source2_rho)
            dist = np.linalg.norm(lenses[k] - sources[k, j], axis=1) / np.sqrt(q)
            i = int(np.argmin(dist))
            if dist[i] < 10 and row[f"Source{suffix}_W146"] < 40:
                engine.SetLensGeometry(np.column_stack((lenses[k], q)).ravel().tolist())
                magnifications[k, j] = engine.MultiMag2(*sources[k, j], rho)
                centers[k, j] = [engine.astrox1, engine.astrox2]
            else:
                magnifications[k, j] = engine.ESPLMag2(float(dist[i]), rho / np.sqrt(q[i]))
                delta = sources[k, j] - lenses[k, i]
                centers[k, j] = lenses[k, i] + engine.astrox1 * np.sqrt(q[i]) * delta / np.linalg.norm(delta)
    centroid = (
        np.sum(centers * (weights * magnifications)[:, :, None], axis=1)
        / np.sum(weights * magnifications, axis=1)[:, None]
        * row.thetaE
    )
    OUT.mkdir(exist_ok=True)
    np.savez(
        OUT / ("vbm_" + version + ".npz"),
        times=times,
        centroid=centroid,
        source_magnifications=magnifications,
        source_centroids_mas=centers * row.thetaE,
    )


def build():
    import matplotlib
    import plotly.graph_objects as go
    import plotly.io as pio
    from plotly.subplots import make_subplots

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    row, data, times = inputs()
    weights = np.array([row.Obs_0_fs, row.Obs_0_fs2])
    tm = data[["Source_mu", "Source2_mu"]].to_numpy()
    tc = np.stack([data[[f"lensed_Source{s}_x_thE", f"lensed_Source{s}_y_thE"]].to_numpy() for s in ["", "2"]], axis=1)
    truth = np.sum(tc * (weights * tm)[:, :, None], axis=1) / np.sum(weights * tm, axis=1)[:, None] * row.thetaE
    native = data.Simulation_time.to_numpy()
    ix = np.searchsorted(times, native)
    versions = ["5.4.1", "5.6.1"]
    models = {v: np.load(OUT / ("vbm_" + v + ".npz"))["centroid"] for v in versions}
    differences = {v: models[v][ix] - truth for v in versions}
    colors = {"5.4.1": "#0072B2", "5.6.1": "#D55E00"}
    fig = make_subplots(rows=3, cols=1, shared_xaxes=True, vertical_spacing=0.065, row_heights=[0.33, 0.33, 0.34])
    for panel in range(2):
        for version in versions:
            fig.add_trace(
                go.Scatter(
                    x=times,
                    y=models[version][:, panel],
                    mode="lines",
                    name="Stock VBM " + version,
                    legendgroup=version,
                    showlegend=panel == 0,
                    line=dict(color=colors[version], width=1.6, dash="dash" if version == "5.4.1" else "solid"),
                    hovertemplate="Simulation day %{x:.12f}<br>Centroid %{y:.9f} mas<extra>" + version + "</extra>",
                ),
                row=panel + 1,
                col=1,
            )
        fig.add_trace(
            go.Scatter(
                x=native,
                y=truth[:, panel],
                mode="markers",
                name="Gulls noiseless centroid",
                legendgroup="truth",
                showlegend=panel == 0,
                marker=dict(color="#222222", size=5),
                hovertemplate="Simulation day %{x:.12f}<br>Centroid %{y:.9f} mas<extra>Gulls</extra>",
            ),
            row=panel + 1,
            col=1,
        )
    for version in versions:
        norm = np.linalg.norm(differences[version], axis=1)
        fig.add_trace(
            go.Scatter(
                x=native,
                y=norm,
                mode="markers",
                name=version + " centroid residual",
                legendgroup=version,
                showlegend=False,
                marker=dict(color=colors[version], size=6),
                customdata=differences[version],
                hovertemplate="Simulation day %{x:.12f}<br>Distance %{y:.9g} mas<br>dx=%{customdata[0]:.9g}, dy=%{customdata[1]:.9g} mas<extra>"
                + version
                + "</extra>",
            ),
            row=3,
            col=1,
        )
    for panel in range(1, 4):
        fig.add_vline(x=TIME, line_dash="dot", line_color="#888888", row=panel, col=1)
    fig.update_yaxes(title_text="Centroid x (mas)", row=1, col=1)
    fig.update_yaxes(title_text="Centroid y (mas)", row=2, col=1)
    fig.update_yaxes(title_text="Distance from Gulls (mas)", row=3, col=1)
    fig.update_xaxes(title_text="Simulation time (days)", row=3, col=1)
    fig.update_xaxes(range=[TIME - 0.075, TIME + 0.075])
    fig.update_layout(
        height=730,
        margin=dict(l=75, r=15, t=55, b=95),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font=dict(size=12),
        hovermode="closest",
        legend=dict(orientation="h", y=1.09, x=0),
        updatemenus=[
            dict(
                type="buttons",
                direction="right",
                x=0,
                xanchor="left",
                y=-0.12,
                buttons=[
                    dict(
                        label="Close view",
                        method="relayout",
                        args=[{f'xaxis{i if i>1 else ""}.range': [TIME - 0.075, TIME + 0.075] for i in range(1, 4)}],
                    ),
                    dict(
                        label="One-day view",
                        method="relayout",
                        args=[{f'xaxis{i if i>1 else ""}.range': [TIME - 0.5, TIME + 0.5] for i in range(1, 4)}],
                    ),
                    dict(
                        label="Linear residual",
                        method="relayout",
                        args=[{"yaxis3.type": "linear", "yaxis3.autorange": True}],
                    ),
                    dict(
                        label="Log residual", method="relayout", args=[{"yaxis3.type": "log", "yaxis3.autorange": True}]
                    ),
                ],
            )
        ],
    )
    caption = (
        "This figure locates the 32 mas centroid discrepancy in RMDC26_001267 by comparing both stock VBM calculations with the saved Gulls noiseless source-light centroid. "
        "Points show Gulls, orange lines show stock VBM 5.6.1, and dashed blue lines show stock VBM 5.4.1. "
        "The top two panels show the combined light-weighted centroid of both sources relative to the lens barycenter in event x/y axes; the bottom panel shows the distance between each VBM centroid and Gulls at the observation times. "
        "Units are mas. Lines join predictions at the 84 saved F146 epochs and a 2,001-point regular grid in the one-day window; residuals use only the saved epochs. "
        "Both versions use identical parameter-derived trajectories, Nopoly, Tol=1e-4, RelTol=1e-6 and a1=0. No parameters were fitted, and no plotted point was excluded. The dotted line marks simulation day 1323.161473843513."
    )
    body = pio.to_html(
        fig, include_plotlyjs="cdn", full_html=False, config=dict(scrollZoom=True, displaylogo=False, responsive=True)
    )
    theme = '<script>(function(){const graph=document.querySelector(".plotly-graph-div");const style=getComputedStyle(document.documentElement);const fg=style.getPropertyValue("--foreground").trim()||"#222222";const border=style.getPropertyValue("--border").trim()||"#dddddd";Plotly.relayout(graph,{"updatemenus[0].bgcolor":style.getPropertyValue("--card").trim()||"#ffffff","updatemenus[0].bordercolor":border,"font.color":fg,"xaxis.gridcolor":border,"xaxis2.gridcolor":border,"xaxis3.gridcolor":border,"yaxis.gridcolor":border,"yaxis2.gridcolor":border,"yaxis3.gridcolor":border});Plotly.restyle(graph,{"marker.color":fg},[2,5]);})();</script>'
    html = (
        '<!doctype html><html><head><meta charset="utf-8"><style>body{margin:0;font-family:var(--font-sans,Arial,sans-serif);color:var(--foreground,#222)}.caption{font-size:13px;line-height:1.5;margin:12px 0 0}h3{font-size:17px;font-weight:600;margin:0 0 6px}</style></head><body><h3>Event 1267: a short centroid glitch in VBM 5.6.1</h3>'
        + body
        + '<p class="caption">'
        + caption
        + "</p>"
        + theme
        + "</body></html>"
    )
    (OUT / "centroid_inline.html").write_text(html)
    # Build the standalone artifact with Plotly embedded, independently of CDN version.
    offline_body = pio.to_html(
        fig, include_plotlyjs=True, full_html=False, config=dict(scrollZoom=True, displaylogo=False, responsive=True)
    )
    (OUT / "centroid_offline.html").write_text(html.replace(body, offline_body))
    fig2, axes = plt.subplots(3, 1, figsize=(11, 9), sharex=True, gridspec_kw=dict(height_ratios=[1, 1, 1]))
    for panel in range(2):
        for version in versions:
            axes[panel].plot(
                times,
                models[version][:, panel],
                color=colors[version],
                ls="--" if version == "5.4.1" else "-",
                lw=1.2,
                label="Stock VBM " + version,
            )
        axes[panel].scatter(native, truth[:, panel], c="black", s=11, label="Gulls noiseless centroid", zorder=3)
        axes[panel].set_ylabel("Centroid " + ("x" if panel == 0 else "y") + " (mas)")
    for version in versions:
        axes[2].scatter(native, np.linalg.norm(differences[version], axis=1), s=18, color=colors[version])
    for ax in axes:
        ax.axvline(TIME, color="grey", ls=":", alpha=0.6)
        ax.set_xlim(TIME - 0.075, TIME + 0.075)
        ax.grid(alpha=0.2)
        ax.ticklabel_format(axis="y", useOffset=False)
    axes[2].set_ylabel("Distance from Gulls (mas)")
    axes[2].set_xlabel("Simulation time (days)")
    handles, labels = axes[0].get_legend_handles_labels()
    fig2.legend(handles, labels, loc="upper center", bbox_to_anchor=(0.5, 0.94), fontsize=9, ncol=3, frameon=False)
    fig2.suptitle("RMDC26_001267: a short centroid glitch in VBM 5.6.1", fontsize=13)
    fig2.subplots_adjust(bottom=0.24, hspace=0.14)
    fig2.text(0.07, 0.025, "\n".join(textwrap.wrap(caption, 145)), fontsize=8, va="bottom")
    fig2.savefig(OUT / "centroid_comparison.png", dpi=160)
    table = data[["Simulation_time", "filt", "Source_mu", "Source2_mu"]].copy()
    for panel, label in enumerate(["x", "y"]):
        table["Gulls_" + label + "_mas"] = truth[:, panel]
        for version in versions:
            table["VBM_" + version + "_" + label + "_mas"] = models[version][ix, panel]
            table["residual_" + version + "_" + label + "_mas"] = differences[version][:, panel]
    table.to_csv(OUT / "centroid_points.csv", index=False, float_format="%.17g")
    worst = int(np.argmin(abs(native - TIME)))
    print(
        json.dumps(
            dict(
                time=TIME,
                truth_centroid_mas=truth[worst].tolist(),
                versions={
                    v: dict(
                        centroid_mas=models[v][ix[worst]].tolist(),
                        difference_mas=differences[v][worst].tolist(),
                        vector_mas=float(np.linalg.norm(differences[v][worst])),
                    )
                    for v in versions
                },
            ),
            indent=2,
        )
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(__doc__)
    parser.add_argument("--evaluate")
    parser.add_argument("--build", action="store_true")
    args = parser.parse_args()
    if args.evaluate:
        evaluate(args.evaluate)
    if args.build:
        build()
