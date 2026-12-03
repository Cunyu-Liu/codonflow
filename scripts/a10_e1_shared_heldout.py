"""Descriptive comparison using identical ORF identifiers held out in both yeast studies."""
import argparse
import csv
import json
from pathlib import Path

import numpy as np
import torch


def cuda(a):
    return torch.as_tensor(a, device="cuda:0", dtype=torch.float64)


@torch.inference_mode()
def compare(root, output):
    base = root / "a10/e1"
    external = base / "gse109734_v1/evaluation"
    seeds = (1234, 2345, 3456)
    old_fits = json.loads((base / "constant_comparison_20261203_v1/analysis.json").read_text())
    pred_dir = root / "rk37/translation_pivot_v1/production/predictions"
    with np.load(pred_dir / "subtelny14_seed1234.npz", allow_pickle=False) as data:
        names = np.array([k.split("|", 1)[1] for k in data["record_ids"]])
    with np.load(external / "primary_gene_moments.npz", allow_pickle=False) as data:
        new_ids = data["evaluation_genes"]
        x, y, xx, xy, _ = cuda(data["calibration"]).mean(0).unbind(-1)
        test = cuda(data["evaluation"])
    slope = ((xy - x*y) / (xx - x.square())).clamp_min(0)
    xt, yt, xxt, xyt, yyt = test.unbind(-1)
    external_constant = (yyt - 2*y*yt + y.square()).mean((1,2))
    external_gain = (2*slope*(xyt-x*yt-y*(xt-x))-slope.square()*(xxt-2*x*xt+x.square())).mean((1,2))
    new_lookup = {name: i for i, name in enumerate(new_ids)}
    previous = []
    for seed in seeds:
        path = base / "observation_development_v2" / f"seed_{seed}/test_points.npz"
        with np.load(path, allow_pickle=False) as old:
            ids = names[old["transcript_indices"]]
            offsets = old["offsets"]
            target = cuda(old["target"])
            cal_prediction = cuda(old["calibrated_unanchored"])
        c = old_fits["calibration_means"][str(seed)]
        mean_mse = (target - c).square()
        affine_mse = (target - cal_prediction).square()
        values = {}
        for i, name in enumerate(ids):
            if name in new_lookup:
                block = slice(offsets[i], offsets[i+1])
                values[name] = torch.stack([mean_mse[block].mean(), (mean_mse[block]-affine_mse[block]).mean()])
        previous.append(values)
    shared = sorted(previous[0])
    old_mean = torch.stack([torch.stack([arm[name] for name in shared]) for arm in previous]).mean(0)
    new_order = [new_lookup[name] for name in shared]
    new_mean = torch.stack([external_constant[new_order], external_gain[new_order]], dim=1)
    arrays = [old_mean.cpu().numpy(), new_mean.cpu().numpy()]
    detail = []
    with (output / "shared_holdout_gene_effects.csv").open("w", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["gene", "development_constant_mse", "development_gain", "external_constant_mse", "external_gain"])
        for gene, a, b in zip(shared, *arrays):
            writer.writerow([gene, *a, *b])
    for study, array in zip(("Subtelny14", "GSE109734"), arrays):
        constant, gain = array.mean(axis=0)
        detail.append(dict(study=study, n=len(shared), constant_mse=constant, affine_mse=constant-gain,
                           gain=gain, relative_percent=100*gain/constant))
    payload={"analysis":"post hoc descriptive; common held-out genes; study-specific frozen fits and scored positions",
             "data":detail,"cuda":torch.cuda.get_device_name(0)}
    (output/"shared_holdout_summary.json").write_text(json.dumps(payload,indent=2)+"\n")
    print(json.dumps(payload,indent=2))


if __name__ == "__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("root",type=Path)
    p.add_argument("output",type=Path)
    args=p.parse_args()
    compare(args.root,args.output)
