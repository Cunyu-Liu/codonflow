"""Decompose held-out squared-error gains on existing yeast measurement summaries."""
import argparse
import json
from pathlib import Path

import numpy as np
import torch


def evaluation_terms(moments):
    x, y, xx, xy, _ = moments.unbind(-1)
    return torch.stack((x, y, x.square(), x * y, xx - x.square(), xy - x * y), dim=-1)


def components(calibration, evaluation):
    # All inputs are averages across genes. The last two evaluation terms retain
    # the average within-gene variance and covariance, before averaging genes.
    mx, c, xx, xy, _ = calibration.unbind(-1)
    variance = xx - mx.square()
    slope = torch.where(variance > 0, (xy - mx * c) / variance, 0.0).clamp_min(0)
    x, y, xbar2, xbarybar, within_var, within_cov = evaluation.unbind(-1)
    between_cross = xbarybar - mx * y - c * (x - mx)
    between_square = xbar2 - 2 * mx * x + mx.square()
    between = 2 * slope * between_cross - slope.square() * between_square
    within = 2 * slope * within_cov - slope.square() * within_var
    return torch.stack((between, within, between + within, within - between), dim=-1)


@torch.inference_mode()
def analyze(directory):
    saved = json.loads((directory / 'summary.json').read_text())
    with np.load(directory / 'primary_gene_moments.npz', allow_pickle=False) as archive:
        cal = torch.as_tensor(archive['calibration'], dtype=torch.float64, device='cuda:0')
        raw = torch.as_tensor(archive['evaluation'], dtype=torch.float64, device='cuda:0')
        runs = archive['runs'].tolist()
    eval_terms = evaluation_terms(raw)
    per_run = components(cal.mean(0), eval_terms.mean(0)).mean(1).cpu().numpy()
    names = ['between', 'within', 'total', 'within_minus_between']
    np.testing.assert_allclose(per_run[:, 2], [saved['gain_per_run'][r] for r in runs],
                               rtol=0, atol=2e-12)
    generator = torch.Generator(device='cuda:0').manual_seed(saved['bootstrap_seed'])
    draws = []
    for start in range(0, saved['resamples'], 16):
        size = min(16, saved['resamples'] - start)
        cal_idx = torch.randint(len(cal), (size, len(cal)), device='cuda:0', generator=generator)
        eval_idx = torch.randint(len(raw), (size, len(raw)), device='cuda:0', generator=generator)
        draws.append(components(cal[cal_idx].mean(1), eval_terms[eval_idx].mean(1)).mean((1, 2)))
    bounds = np.percentile(torch.cat(draws).cpu().numpy(), [2.5, 97.5], axis=0).T
    np.testing.assert_allclose(bounds[2], saved['paired_95ci'], rtol=0, atol=2e-12)
    pooled = dict(zip(names, per_run.mean(0).tolist()))
    return {
        'study': saved['study'], 'status': 'post_hoc_heldout_measurement_diagnostic',
        'calibration_genes': len(cal), 'evaluation_genes': len(raw), 'runs': runs,
        'resamples': saved['resamples'], 'seed': saved['bootstrap_seed'],
        'device': torch.cuda.get_device_name(0), 'torch': str(torch.__version__),
        'gene_balanced_mse': {'constant': saved['constant_mse'],
                              'broadcast': saved['constant_mse'] - pooled['between'],
                              'full': saved['affine_mse']},
        'pooled': pooled, 'percentile_95': dict(zip(names, bounds.tolist())),
        'by_run': {r: dict(zip(names, row.tolist())) for r, row in zip(runs, per_run)},
        'within_criterion_met': bool(bounds[1, 0] > 0 and np.all(per_run[:, 1] > 0)),
    }


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory', type=Path)
    args = parser.parse_args()
    print(json.dumps(analyze(args.directory), indent=2))
