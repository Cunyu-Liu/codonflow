"""Render the GSE109734 figure from the archived primary summary. Usage: python plot_external_measurement.py [directory]"""
import argparse
import json
from pathlib import Path

import matplotlib as mpl
mpl.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import MaxNLocator, ScalarFormatter
import numpy as np


def draw(directory):
    result = json.loads((directory / "summary.json").read_text())
    runs = result["runs"]
    fig, (quality, effect) = plt.subplots(1, 2, figsize=(9.4, 3.38), layout="constrained",
                                         gridspec_kw={"width_ratios": (1, 1.08)})
    frames = np.array([result["mapping_qc"][run]["calibration_frame_counts"] for run in runs])
    fractions = 100 * frames / frames.sum(axis=1, keepdims=True)
    indices = np.arange(len(runs))
    for frame, (color, hatch) in enumerate(zip(("#22666d", "#93b5b8", "#e5ebe9"), ("", "//", ".."))):
        quality.bar(indices + (frame - 1) * .24, fractions[:, frame], width=.22,
                    color=color, hatch=hatch, edgecolor="#264851", linewidth=.6, label=f"Frame {frame}")
    quality.set(xticks=indices, xticklabels=["WT 1", "WT 2", "WT 3"],
                ylabel="Calibration-side footprints (%)", ylim=(0, 100))
    quality.legend(loc="upper center", bbox_to_anchor=(.5, -.11), ncol=3,
                   columnspacing=1.1, handletextpad=.4, fontsize=8, frameon=False)
    quality.set_title("A   Reading-frame distribution", loc="left", fontweight="bold")
    if result["decision"] == "measurement_not_interpretable":
        labels = ["WT 1", "WT 2", "WT 3", "Common"]
        values = [result["eligible_per_run"][run] for run in runs] + [sum(result["common_genes"].values())]
        bars = effect.barh(labels, values, color=["#9fb9b9"]*3+["#22666d"])
        effect.bar_label(bars, padding=3, fmt="%d", fontsize=9)
        effect.invert_yaxis()
        effect.set_xlim(0, max(max(values)*1.2, 1))
        effect.set_xlabel("Genes passing coverage criteria")
        effect.set_title("B   Gene coverage", loc="left", fontweight="bold")
    else:
        estimates = np.array([result["gain_per_run"][r] for r in runs] + [result["gain"]])
        lower, upper = result["paired_95ci"]
        effect.axvline(0, color="#556169", lw=.85, ls="--", zorder=0)
        effect.scatter(estimates[:3], [3, 2, 1], marker="o", s=34, color="#22666d", zorder=3)
        effect.hlines(0, lower, upper, color="#243c4b", lw=1.6)
        effect.vlines([lower, upper], -.08, .08, color="#243c4b", lw=1.2)
        effect.scatter([estimates[-1]], [0], marker="D", color="#243c4b", s=41, zorder=3)
        effect.set(yticks=[3, 2, 1, 0], yticklabels=["WT 1", "WT 2", "WT 3", "Pooled"],
                   ylim=(-.6, 3.5), xlabel="Constant MSE minus calibrated MSE")
        span = max(upper, estimates.max(), 0) - min(lower, estimates.min(), 0)
        pad = span * .11 if span else .0001
        effect.set_xlim(min(lower, estimates.min(), 0)-pad, max(upper, estimates.max(), 0)+pad)
        effect.xaxis.set_major_locator(MaxNLocator(nbins=5))
        formatter = ScalarFormatter(useMathText=True)
        formatter.set_powerlimits((-3, 3))
        effect.xaxis.set_major_formatter(formatter)
        effect.set_title("B   Held-out error reduction", loc="left", fontweight="bold")
    for ax in (quality, effect):
        ax.tick_params(length=3, color="#677579")
    for extension in ("pdf", "png"):
        fig.savefig(directory / f"GSE109734_measurement.{extension}", facecolor="white", dpi=320)
    plt.close(fig)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, nargs="?", default=Path(__file__).resolve().parent)
    mpl.rcParams.update({"font.family": "DejaVu Sans", "font.size": 10, "axes.titlesize": 11,
                         "axes.titlepad": 12, "axes.spines.top": False, "axes.spines.right": False,
                         "axes.labelcolor": "#253a42", "pdf.fonttype": 42})
    draw(parser.parse_args().directory)
