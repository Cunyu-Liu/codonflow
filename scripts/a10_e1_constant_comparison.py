"""Compare frozen E1 developmental predictions to the original and matched constants."""
import argparse
import csv
import json
from pathlib import Path

import numpy as np


STUDY = "Subtelny14"
SEEDS = (1234, 2345, 3456)
ARMS = ("unanchored", "anchored")
COMPARATORS = ("raw", "constant", "calibration_mean")


def transcript_means(values, offsets):
    return np.add.reduceat(values, offsets[:-1]) / np.diff(offsets)


def read_seed(root, seed, summary, expected_ids):
    folder = root / f"seed_{seed}"
    with np.load(folder / "calibration_points.npz", allow_pickle=False) as cal:
        cal_ids = cal["transcript_indices"]
        cal_mean = transcript_means(cal["target"], cal["offsets"]).mean()
    with np.load(folder / "test_points.npz", allow_pickle=False) as test:
        ids, offsets, target = (test[key] for key in ("transcript_indices", "offsets", "target"))
        if expected_ids is not None:
            np.testing.assert_array_equal(ids, expected_ids)
        if len(ids) != 1961 or len(np.unique(ids)) != len(ids) or len(np.unique(cal_ids)) != 1960 or len(cal_ids) != 1960 or np.intersect1d(ids, cal_ids).size:
            raise ValueError("Transcript split differs from the frozen E1 split")
        if offsets[-1] != target.size or not np.all(np.diff(offsets) > 0):
            raise ValueError("Transcript offsets do not match target array")
        columns = {}
        for name in ("constant", *(f"{kind}_{arm}" for arm in ARMS for kind in ("raw", "calibrated"))):
            columns[name] = transcript_means(np.square(target - test[name]), offsets)
            archived = summary["seeds"][str(seed)]["test_metrics"]["tb_mse"][name]
            np.testing.assert_allclose(columns[name].mean(), archived, rtol=0, atol=1e-12)
        columns["calibration_mean"] = transcript_means(np.square(target - cal_mean), offsets)
    return ids, float(cal_mean), columns


def run(source, output):
    summary = json.loads((source / "summary.json").read_text())
    seed_inputs = {int(rec["seed"]): Path(rec["path"]).name for rec in summary["input_access_log"]}
    if seed_inputs != {s: f"subtelny14_seed{s}.npz" for s in SEEDS}:
        raise ValueError("Expected the three archived Subtelny14 development inputs")
    ids = None
    intercepts = {}
    seed_losses = []
    for seed in SEEDS:
        ids, intercepts[seed], losses = read_seed(source, seed, summary, ids)
        seed_losses.append(losses)
    per_seed = []
    contrasts = []
    aggregate = []
    for arm in ARMS:
        calibrated_name = f"calibrated_{arm}"
        for comparator in COMPARATORS:
            name = f"raw_{arm}" if comparator == "raw" else comparator
            differences = []
            for seed, losses in zip(SEEDS, seed_losses):
                diff = losses[name] - losses[calibrated_name]
                differences.append(diff)
                per_seed.append(dict(seed=seed, arm=arm, comparator=comparator,
                                     reference_mse=float(losses[name].mean()), calibrated_mse=float(losses[calibrated_name].mean()),
                                     gain=float(diff.mean()), fraction_improved=float(np.mean(diff > 0))))
            delta = np.mean(differences, axis=0)
            ref = float(np.mean([losses[name] for losses in seed_losses]))
            contrasts.append(delta)
            aggregate.append(dict(arm=arm, comparator=comparator, reference_mse=ref,
                                  calibrated_mse=ref-float(delta.mean()), gain=float(delta.mean()),
                                  relative_percent=100*float(delta.mean())/ref,
                                  fraction_improved=float(np.mean(delta > 0))))
    n = len(ids)
    generator = np.random.default_rng(20261203)
    estimates = []
    values = np.stack(contrasts, axis=1)
    for _ in range(200):
        draws = generator.integers(n, size=(100, n))
        estimates.append(values[draws].mean(axis=1))
    intervals = np.quantile(np.concatenate(estimates), [0.025, 0.975], axis=0)
    for row, (lo, hi) in zip(aggregate, intervals.T):
        row.update(ci_lower=float(lo), ci_upper=float(hi))
    output.mkdir(parents=True, exist_ok=True)
    for name, rows in (("transcript_paired_comparisons.csv", aggregate), ("individual_seeds.csv", per_seed)):
        with (output / name).open("w", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
    details = {"study": STUDY, "input": str(source), "run": "observation_development_v2",
               "source_protocol": summary["protocol"], "calibration_transcripts": 1960,
               "test_transcripts": n, "test_positions": summary["seeds"]["1234"]["test_metrics"]["n_positions"],
               "calibration_means": intercepts, "seed_ids": SEEDS, "bootstrap_unit": "test transcript, paired across all seeds and arms",
               "resamples": 20000, "bootstrap_seed": 20261203, "confidence_level": 0.95,
               "scope": "post-hoc development comparison conditional on the frozen fits and split", "numpy": np.__version__}
    (output / "analysis.json").write_text(json.dumps(details, indent=2) + "\n")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("e1_v2", type=Path)
    p.add_argument("output", type=Path)
    args = p.parse_args()
    run(args.e1_v2, args.output)
