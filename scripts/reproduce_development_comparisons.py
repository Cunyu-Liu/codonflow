"""Reproduce development contrasts, conditional intervals and gene overlap from the accompanying data."""
import argparse
import csv
import json
from pathlib import Path

import numpy as np
import torch


def read_rows(path):
    with path.open(newline="") as stream:
        return list(csv.DictReader(stream))


@torch.inference_mode()
def reproduce(directory):
    split = read_rows(directory / "development_gene_split_and_losses.csv")
    calibration = [row for row in split if row["split"] == "calibration"]
    evaluation = [row for row in split if row["split"] == "evaluation"]
    cal_ids = {row["gene"] for row in calibration}
    eval_ids = {row["gene"] for row in evaluation}
    if len(cal_ids | eval_ids) != len(split):
        raise ValueError("Duplicate development gene identifiers")

    reported = read_rows(directory / "development_comparisons.csv")
    def from_column(key):
        return torch.tensor([float(r[key]) for r in evaluation], device="cuda:0", dtype=torch.float64)

    estimates = []
    contrasts = []
    for row in reported:
        arm, comparator = row["arm"], row["comparator"]
        reference = from_column(f"raw_{arm}" if comparator == "raw" else comparator)
        calibrated = from_column(f"calibrated_{arm}")
        difference = reference - calibrated
        contrasts.append(difference)
        estimates.append([float(reference.mean()), float(calibrated.mean()), float(difference.mean()),
                          float(100*difference.mean()/reference.mean()), float((difference > 0).double().mean())])

    # The published development analysis drew whole transcripts with NumPy's PCG64.
    # Preserve that index stream; the numeric resampling reductions run on CUDA.
    delta = torch.stack(contrasts, dim=1)
    n = len(evaluation)
    rng = np.random.default_rng(20261203)
    draws = []
    for _ in range(1250):
        idx = torch.as_tensor(rng.integers(n, size=(16, n)), device=delta.device)
        draws.append(delta[idx].mean(1))
    lo, hi = np.percentile(torch.cat(draws).cpu().numpy(), [2.5,97.5], axis=0)
    keys = ["reference_mse", "calibrated_mse", "gain", "relative_percent", "fraction_improved",
            "ci_lower", "ci_upper"]
    numerical = np.column_stack([estimates, lo, hi])
    np.testing.assert_allclose(numerical, [[float(row[k]) for k in keys] for row in reported],
                               atol=2e-12, rtol=0)
    by_contrast = {(row["arm"], row["comparator"]): dict(zip(keys, metrics.tolist()))
                   for row, metrics in zip(reported, numerical)}

    overlap = {}
    with np.load(directory / "primary_gene_moments.npz", allow_pickle=False) as archive:
        for side in ("calibration", "evaluation"):
            ids = set(archive[side+"_genes"])
            overlap[side] = {"eligible":len(ids), "prior_any":len(ids & (cal_ids | eval_ids)),
                             "prior_calibration":len(ids & cal_ids), "prior_evaluation":len(ids & eval_ids)}
        both_evaluation = set(archive["evaluation_genes"]) & eval_ids
    if overlap != json.loads((directory/"development_gene_overlap.json").read_text()):
        raise ValueError("Cross-study gene overlap differs")
    paired_rows = read_rows(directory/"shared_holdout_gene_effects.csv")
    if both_evaluation != {r["gene"] for r in paired_rows}:
        raise ValueError("The paired gene table differs from the shared holdout sets")
    payload = {"development_calibration_genes":len(calibration), "development_evaluation_genes":n,
               "development_evaluation_positions":sum(int(r["scored_positions"]) for r in evaluation),
               "matched_constant":float(np.mean([float(r["mean_target"]) for r in calibration])),
               "primary":by_contrast["unanchored", "calibration_mean"], "reproduced_contrasts":len(reported),
               "bootstrap_draws":20000,"common_heldout_genes":len(both_evaluation),
               "gpu":torch.cuda.get_device_name(0)}
    print(json.dumps(payload,indent=2))


if __name__ == "__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("directory",type=Path,nargs="?",default=Path(__file__).resolve().parent)
    reproduce(p.parse_args().directory)
