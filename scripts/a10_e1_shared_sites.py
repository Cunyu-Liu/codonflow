"""Compare archived yeast measurements at coordinates observed in all four libraries."""
import argparse
import csv
from contextlib import ExitStack
from itertools import combinations
import json
from pathlib import Path

import numpy as np
import torch

from a10_e1_yeast_counts import FLANK, RUNS, fasta


SEEDS = (1234, 2345, 3456)
STUDIES = ("Subtelny14", *RUNS)


def read_table(path):
    with path.open(newline="") as stream:
        return list(csv.DictReader(stream))


def read_development_sequences(path, wanted):
    sequences = {}
    with path.open() as stream:
        for header in stream:
            gene = header[1:].split()[0]
            sequence = next(stream)
            next(stream)
            if gene in wanted:
                sequences[gene] = "".join(sequence.upper().split())
    return sequences


def study_points(folder, names, wanted):
    """Index the three archived score arrays on the same held-out gene and codon coordinates."""
    by_gene = {}
    for seed in SEEDS:
        with np.load(folder / f"seed_{seed}/test_points.npz", allow_pickle=False) as saved:
            identifiers = names[saved["transcript_indices"]]
            offsets = saved["offsets"]
            pos, target, raw, fitted = (saved[key] for key in
                                        ("positions", "target", "raw_unanchored", "calibrated_unanchored"))
        for i, gene in enumerate(identifiers):
            if gene not in wanted:
                continue
            sl = slice(offsets[i], offsets[i+1])
            if seed == SEEDS[0]:
                by_gene[gene] = dict(positions=pos[sl], target=target[sl], raw=[], fitted=[])
            gene_data = by_gene[gene]
            np.testing.assert_array_equal(gene_data["positions"], pos[sl])
            np.testing.assert_array_equal(gene_data["target"], target[sl])
            gene_data["raw"].append(raw[sl])
            gene_data["fitted"].append(fitted[sl])
    return by_gene


def cuda(array):
    return torch.as_tensor(array, device="cuda:0", dtype=torch.float64)


def losses(y, predicted, constant):
    """Columns represent frozen model seeds. y contains one measured value per position."""
    baseline = (y[:, None] - constant).square().mean()
    affine = (y[:, None] - predicted).square().mean()
    return float(baseline), float(affine)


@torch.inference_mode()
def compare(root, output):
    external = root / "a10/e1/gse109734_v1"
    folder = external / "evaluation"
    inputs = read_table(folder / "shared_holdout_gene_effects.csv")
    previous = {r["gene"]: r for r in inputs}
    npos = {r["gene"]: r for r in read_table(folder / "heldout_gene_effects.csv")}
    seq_old = read_development_sequences(root / "rk03/raw/ribomimo/Subtelny14.txt", previous)
    seq_new = {g: s[FLANK:-FLANK] for g, s in fasta(external / "reference/cds_flanked.fa") if g in previous}
    if set(seq_old) != previous.keys() or seq_old != seq_new:
        raise ValueError("The two native CDS references do not agree on these held-out ORFs")
    predictors = root / "rk37/translation_pivot_v1/production/predictions"
    with np.load(predictors / "subtelny14_seed1234.npz", allow_pickle=False) as data:
        names = np.array([k.split("|", 1)[1] for k in data["record_ids"]])
    points = study_points(root / "a10/e1/observation_development_v2", names, previous)
    if points.keys() != previous.keys():
        raise ValueError("A shared ORF is absent from the development point archive")
    old_summary = json.loads((root / "a10/e1/constant_comparison_20261203_v1/analysis.json").read_text())
    old_c = cuda([old_summary["calibration_means"][str(seed)] for seed in SEEDS])
    fits = {(r["run"], int(r["seed"])): r for r in read_table(folder / "per_run_seed.csv")
            if r["arm"] == "unanchored"}
    ext_params = {r: [cuda([float(fits[r, s][k]) for s in SEEDS]) for k in
                      ("calibration_constant", "affine_intercept", "affine_slope")] for r in RUNS}
    rows, excluded = [], []
    with ExitStack() as stack:
        counts = [stack.enter_context(np.load(external / "counts" / f"{r}.npz", allow_pickle=False)) for r in RUNS]
        for gene in sorted(previous):
            item = points[gene]
            pos = item["positions"]
            size = len(seq_old[gene]) // 3
            if len(np.unique(pos)) != len(pos) or pos.min() < 5 or pos.max() >= size-4:
                raise ValueError(f"Unexpected archived position in {gene}")
            libs = [archive[gene] for archive in counts]
            if any(len(v) != size for v in libs):
                raise ValueError(f"Count vector and ORF lengths differ for {gene}")
            native_masks = np.array([v > .5 for v in libs])
            scales = [v[m].mean() for v, m in zip(libs, native_masks)]
            native_masks[:, :5] = False
            native_masks[:, -4:] = False
            n_native = native_masks.sum(axis=1)
            np.testing.assert_array_equal(n_native, [int(npos[gene][f"{r}_positions"]) for r in RUNS])
            mask = native_masks[:, pos].all(axis=0)
            if not mask.any():
                excluded.append(gene)
                continue
            common = pos[mask]
            raw = cuda(np.stack(item["raw"], axis=1)[mask])
            fitted = cuda(np.stack(item["fitted"], axis=1))
            old_y = cuda(item["target"])
            old_base, old_model = losses(old_y, fitted, old_c)
            np.testing.assert_allclose(old_base-old_model, float(previous[gene]["development_gain"]), atol=2e-12, rtol=0)
            gpu_mask = torch.as_tensor(mask, device=old_y.device)
            ys = [old_y[gpu_mask]]
            native = previous[gene]
            row = {"gene": gene, "shared_sites": len(common), "Subtelny14_native_sites": len(pos)}
            for key in ("development_constant_mse", "development_gain", "external_constant_mse", "external_gain"):
                row[f"native_{key}"] = float(native[key])
            base, model = losses(ys[0], fitted[gpu_mask], old_c)
            row.update(Subtelny14_constant_mse=base, Subtelny14_affine_mse=model)
            for run, v, scale, n in zip(RUNS, libs, scales, n_native):
                const, alpha, beta = ext_params[run]
                y = cuda((v[common]/scale).astype(np.float32))
                ys.append(y)
                base, model = losses(y, alpha + beta*raw, const)
                row.update({f"{run}_native_sites": int(n), f"{run}_constant_mse": base, f"{run}_affine_mse": model})
            for a,b in combinations(range(4), 2):
                row[f"msd_{STUDIES[a]}_{STUDIES[b]}"] = float((ys[a]-ys[b]).square().mean())
            rows.append(row)
    if not rows:
        raise ValueError("No shared positive coordinates")
    output.mkdir(parents=True, exist_ok=True)
    with (output / "shared_sites_gene_effects.csv").open("w", newline="") as stream:
        wr = csv.DictWriter(stream, fieldnames=list(rows[0]))
        wr.writeheader()
        wr.writerows(rows)
    def avg(key):
        return float(np.mean([r[key] for r in rows]))
    def reduction(base, fitted):
        return {"constant_mse": base, "affine_mse": fitted, "gain": base-fitted,
                "relative_percent": 100*(base-fitted)/base}
    studies = {s: reduction(avg(s+"_constant_mse"), avg(s+"_affine_mse")) for s in STUDIES}
    studies["GSE109734"] = reduction(*(float(np.mean([studies[r][k] for r in RUNS]))
                                      for k in ("constant_mse","affine_mse")))
    old_gap = avg("native_external_gain") - avg("native_development_gain")
    new_gap = studies["GSE109734"]["gain"] - studies["Subtelny14"]["gain"]
    pairs = {k: avg(k) for k in rows[0] if k.startswith("msd_")}
    between = float(np.mean([pairs[f"msd_Subtelny14_{r}"] for r in RUNS]))
    within = float(np.mean([pairs[f"msd_{a}_{b}"] for a, b in combinations(RUNS, 2)]))
    summary = {"scope": "post hoc; shared genes and positive codon coordinates; original calibration and normalization",
               "matched_cds": len(seq_old), "genes": len(rows), "empty_overlap_genes": excluded,
               "shared_sites": sum(r["shared_sites"] for r in rows),
               "native_sites": {s: sum(r[s+"_native_sites"] for r in rows) for s in STUDIES},
               "common_site_performance": studies, "native_site_gain_gap": old_gap,
               "common_site_gain_gap": new_gap, "common_minus_native_gap": new_gap-old_gap,
               "measurement_msd": {"pair_means": pairs, "between_studies": between, "within_external": within},
               "gpu": torch.cuda.get_device_name(0)}
    (output/"shared_sites_summary.json").write_text(json.dumps(summary,indent=2,allow_nan=False)+"\n")
    print(json.dumps(summary,indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    compare(args.root, args.output)
