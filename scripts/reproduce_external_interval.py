"""Reconstruct the GSE109734 result on CUDA from per-gene moments using centered predictions."""
import argparse
import json
from pathlib import Path

import numpy as np
import torch


def difference(calibration, evaluation):
    # c is the fitted constant, mx the calibration mean of the uncalibrated score.
    mx, c, x2c, xyc, _ = calibration.unbind(-1)
    variance = x2c - mx.square()
    slope = torch.where(variance > 0, (xyc - mx*c) / variance, 0).clamp_min(0)
    x, y, x2, xy, _ = evaluation.unbind(-1)
    cross = xy - mx*y - c*(x - mx)
    square = x2 - 2*mx*x + mx.square()
    # MSE(c) - MSE(c + slope*(x-mx)), expanded before averaging.
    return 2*slope*cross - slope.square()*square


@torch.inference_mode()
def reproduce(directory):
    saved = json.loads((directory / "summary.json").read_text())
    if saved["decision"] == "measurement_not_interpretable":
        raise ValueError("The prespecified quality rule withheld the primary interval for this study.")
    with np.load(directory / "primary_gene_moments.npz", allow_pickle=False) as archive:
        cal, test = (torch.as_tensor(archive[key], dtype=torch.float64, device="cuda:0")
                     for key in ("calibration", "evaluation"))
        runs = list(archive["runs"])
    delta = difference(cal.mean(0), test.mean(0))
    overall = float(delta.mean())
    np.testing.assert_allclose(delta.mean(-1).cpu().numpy(), [saved["gain_per_run"][run] for run in runs],
                               atol=2e-12, rtol=0)
    rng = torch.Generator(device="cuda:0").manual_seed(saved["bootstrap_seed"])
    draws = []
    for first in range(0, saved["resamples"], 16):
        size = min(16, saved["resamples"] - first)
        cidx = torch.randint(len(cal), (size, len(cal)), device="cuda:0", generator=rng)
        tidx = torch.randint(len(test), (size, len(test)), device="cuda:0", generator=rng)
        draws.append(difference(cal[cidx].mean(1), test[tidx].mean(1)).mean((1, 2)))
    values = torch.cat(draws).cpu().numpy()
    bounds = np.percentile(values, [2.5, 97.5])
    np.testing.assert_allclose([overall, *bounds], [saved["gain"], *saved["paired_95ci"]],
                               atol=2e-12, rtol=0)
    print(json.dumps({"gain_centered": overall, "percentile_interval": bounds.tolist(),
                      "draws": len(values), "gpu": torch.cuda.get_device_name(0),
                      "agreement_tolerance_absolute": 2e-12}, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, nargs="?", default=Path(__file__).resolve().parent)
    reproduce(parser.parse_args().directory)
