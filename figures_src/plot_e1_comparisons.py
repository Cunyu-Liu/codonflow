"""Plot paired transcript-level calibration gains from a10_e1_constant_comparison.py."""
import argparse
import csv
from pathlib import Path

import matplotlib as mpl
mpl.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import MaxNLocator


def main(directory):
    with (directory / "transcript_paired_comparisons.csv").open() as handle:
        rows = {(r["arm"], r["comparator"]): r for r in csv.DictReader(handle)}
    mpl.rcParams.update({"font.family": "DejaVu Sans", "font.size": 10, "pdf.fonttype": 42,
                         "axes.spines.top": False, "axes.spines.right": False,
                         "axes.spines.left": False, "axes.labelcolor": "#273849"})
    fig, axes = plt.subplots(1, 2, figsize=(9.6, 3.55))
    fig.subplots_adjust(left=.19, right=.98, bottom=.24, top=.80, wspace=.74)
    labels = {"raw": "Raw predictor", "constant": "Archived constant", "calibration_mean": "Calibration mean"}
    for ax, keys, title in zip(axes, (list(labels), list(labels)[1:]),
                               ("All comparisons", "Constant baselines (zoom)")):
        for i, key in enumerate(keys):
            y = len(keys)-i
            for arm, offset, color, marker in (("unanchored", .11, "#155f76", "o"), ("anchored", -.11, "#973e2e", "s")):
                row = rows[arm, key]
                val, lo, hi = [float(row[k]) for k in ("gain", "ci_lower", "ci_upper")]
                ax.errorbar(val, y+offset, xerr=[[val-lo], [hi-val]], fmt=marker, color=color, ms=5,
                            capsize=3, lw=1.3, label=arm.capitalize() if i==0 else None)
        ax.set(xlim=(-.0008, .045) if len(keys)==3 else (-.00004, .0018),
               ylim=(.6, len(keys)+.45), yticks=list(range(len(keys),0,-1)),
               yticklabels=[labels[k] for k in keys], xlabel="Reduction in transcript-balanced MSE")
        ax.xaxis.set_major_locator(MaxNLocator(nbins=4, prune='lower'))
        ax.tick_params(axis="y", length=0, pad=8)
        ax.axvline(0, color="#737a7d", lw=.9)
        ax.set_title(title, loc="left", fontsize=11, fontweight="bold", pad=12)
    fig.legend(*axes[0].get_legend_handles_labels(), loc="lower center", frameon=False,
               ncol=2, bbox_to_anchor=(.55,0))
    for extension in ("pdf", "png"):
        fig.savefig(directory / f"E1_calibration_comparison.{extension}", dpi=300, facecolor="white")
    plt.close(fig)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, nargs="?", default=Path(__file__).resolve().parent)
    main(parser.parse_args().directory)
