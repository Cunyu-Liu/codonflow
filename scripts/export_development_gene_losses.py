"""Export the development split and gene-level losses underlying the frozen E1 comparisons."""
import argparse
import csv
import json
from pathlib import Path

import numpy as np

from a10_e1_constant_comparison import SEEDS, read_seed, transcript_means


def export(source, named_archive, destination):
    summary = json.loads((source / "summary.json").read_text())
    with np.load(named_archive, allow_pickle=False) as archive:
        names = [record.split("|", 1)[1] for record in archive["record_ids"]]

    ids = None
    losses = []
    for seed in SEEDS:
        ids, _, columns = read_seed(source, seed, summary, ids)
        losses.append(columns)

    seed_dir = source / f"seed_{SEEDS[0]}"
    with np.load(seed_dir / "calibration_points.npz", allow_pickle=False) as archive:
        calibration_ids = archive["transcript_indices"]
        calibration_sites = np.diff(archive["offsets"])
        calibration_targets = transcript_means(archive["target"], archive["offsets"])
    with np.load(seed_dir / "test_points.npz", allow_pickle=False) as archive:
        evaluation_sites = np.diff(archive["offsets"])
        evaluation_targets = transcript_means(archive["target"], archive["offsets"])

    # Keep the original held-out order for exact replay of the archived bootstrap seed.
    loss_means = {key: np.mean([seed[key] for seed in losses], axis=0) for key in losses[0]}
    keys = ["gene", "split", "scored_positions", "mean_target", *loss_means]
    with destination.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=keys)
        writer.writeheader()
        for index, n, y in zip(calibration_ids, calibration_sites, calibration_targets):
            writer.writerow(dict(gene=names[index], split="calibration", scored_positions=n, mean_target=y))
        for j, (index, n, y) in enumerate(zip(ids, evaluation_sites, evaluation_targets)):
            writer.writerow(dict(gene=names[index], split="evaluation", scored_positions=n, mean_target=y,
                                 **{key: vs[j] for key, vs in loss_means.items()}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("e1_development", type=Path)
    parser.add_argument("named_source_prediction_archive", type=Path)
    parser.add_argument("destination_csv", type=Path)
    args = parser.parse_args()
    export(args.e1_development, args.named_source_prediction_archive, args.destination_csv)
