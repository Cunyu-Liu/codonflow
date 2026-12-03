"""Evaluate the frozen study-specific calibration comparison for observed yeast transcripts."""
import argparse
from contextlib import ExitStack
import csv
import io
import subprocess
import json
from pathlib import Path
import time

import numpy as np
import torch

from a8_rk37_run_translation_pivot import feature_matrix
from a10_e1_yeast_counts import fasta, STUDY_RUNS, FLANK

SEEDS = (1234, 2345, 3456)
DTYPE = torch.float64


def tensor(array):
    return torch.as_tensor(array, dtype=DTYPE, device="cuda:0")


def coefficients(folder, arm):
    weights = []
    biases = []
    for seed in SEEDS:
        with np.load(folder/f"source_models_seed{seed}.npz", allow_pickle=False) as archive:
            weights.append(np.asarray(archive[f"coef_position_raw_{arm}"]).ravel())
            biases.append(float(archive[f"intercept_position_raw_{arm}"].item()))
    return tensor(np.stack(weights, axis=1)), tensor(biases)


def predict(design, coef, intercept):
    # Three fixed, small linear predictors. Column reductions avoid a cuBLAS workspace.
    return torch.stack([(design * coef[:,j]).sum(1) + intercept[j] for j in range(coef.shape[1])], dim=1)


def estimate(cal):
    x, y, xx, xy, _ = cal.unbind(-1)
    variance = xx-x.square()
    b = torch.where(variance > 0, ((xy-x*y)/variance).clamp_min(0), 0)
    return y, y-b*x, b


def loss(moment, fit):
    x, y, xx, xy, yy = moment.unbind(-1)
    c, a, b = fit
    baseline = yy - 2*c*y + c.square()
    model = yy - 2*a*y - 2*b*xy + a.square() + 2*a*b*x + b.square()*xx
    return baseline, model


def gene_moments(x, y):
    # Columns share each gene's response and correspond to the three archived model seeds.
    return torch.stack([x.mean(0), y.mean().expand(3), x.square().mean(0),
                        (x*y[:,None]).mean(0), y.square().mean().expand(3)], -1)


def csv_out(path, rows):
    with path.open("w",newline="") as f:
        writer=csv.DictWriter(f,fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def evaluate(base, frozen, source_means=None, study="GSE109734"):
    runs = STUDY_RUNS[study]
    if not torch.cuda.is_available():
        raise RuntimeError("CUDA required by protocol")
    start=time.monotonic()
    dst=base/"evaluation"
    dst.mkdir(exist_ok=True)
    with (base/"reference/gene_split.tsv").open() as f:
        split={r["gene"]:r["split"] for r in csv.DictReader(f,delimiter="\t")}
    qc={r:json.loads((base/"logs"/f"{r}.mapping.json").read_text()) for r in runs}
    frames_pass = all(qc[r]["frame_zero_dominant"] for r in runs)
    models = {}
    if frames_pass:
        models = {arm: coefficients(frozen, arm) for arm in ("unanchored", "anchored")}
        if source_means is None:
            means = []
            for seed in SEEDS:
                with np.load(frozen / f"source_models_seed{seed}.npz", allow_pickle=False) as archive:
                    means.append(float(archive["source_train_raw_masked_mean"].item()))
            source_means = tensor(means)
    eligible_counts={r:0 for r in runs}
    gene_names={"calibration":[],"evaluation":[]}
    stats={a:{"calibration":[],"evaluation":[]} for a in models}
    lengths=[]
    with ExitStack() as stack:
        archives=[stack.enter_context(np.load(io.BytesIO((base/"counts"/f"{run}.npz").read_bytes()),allow_pickle=False)) for run in runs]
        for gene,padded in fasta(base/"reference/cds_flanked.fa"):
            counts=[archive[gene] for archive in archives]
            eligible=[np.mean(c>0.5)>0.6 and np.any(c[5:-4]>0.5) for c in counts]
            for run,flag in zip(runs,eligible):
                eligible_counts[run]+=int(flag)
            if not all(eligible):
                continue
            side=split[gene]
            gene_names[side].append(gene)
            if not frames_pass:
                continue  # Only coverage is reportable for this study.
            sequence=padded[FLANK:-FLANK]
            codons=[sequence[i:i+3] for i in range(0,len(sequence),3)]
            design=tensor(feature_matrix(codons,"position").toarray())
            per_rep={arm:[] for arm in models}
            npos=[]
            for c in counts:
                if len(c)!=len(codons):
                    raise ValueError(f"Reference/count mismatch for {gene}")
                included=c>0.5
                scale=c[included].mean()
                included[:5]=False
                included[-4:]=False
                y=tensor((c[included]/scale).astype(np.float32))
                selected=design[torch.as_tensor(included,device="cuda:0")]
                npos.append(int(included.sum()))
                for arm,(coef,intercept) in models.items():
                    x=predict(selected,coef,intercept)
                    if arm=="anchored":
                        # The archived source mean only shifts the affine intercept; retain it for raw comparisons.
                        x=x-x.mean(0)+source_means
                    per_rep[arm].append(gene_moments(x,y))
            for arm in models:
                stats[arm][side].append(torch.stack(per_rep[arm]))
            if side=="evaluation":
                lengths.append(npos)
    groups={s:len(v) for s,v in gene_names.items()}
    report={"study":study,"source_model_seeds":SEEDS,"runs":runs,"reference_genes":len(split),
            "eligible_per_run":eligible_counts,"common_genes":groups,"mapping_qc":qc,
            "frozen_fit_directory":str(frozen),"gpu":torch.cuda.get_device_name(0),
            "resampling":"paired genes; independently resampled calibration and evaluation sets; refit in each draw",
            "resamples":20000,"bootstrap_seed":20261204,"artifact_directory":str(base),
            "code_commit":subprocess.check_output(["git","rev-parse","HEAD"],cwd=Path(__file__).resolve().parents[1],text=True).strip(),
            "torch":str(torch.__version__),"numpy":np.__version__}
    if min(groups.values()) < 2 or not frames_pass:
        report.update(decision="measurement_not_interpretable", planned_resamples=20000,
                      resamples=0, resampling=None, gpu=None, inference_evaluated=False)
    else:
        cal=torch.stack(stats["unanchored"]["calibration"])
        test=torch.stack(stats["unanchored"]["evaluation"])
        # These per-gene summaries are sufficient to reproduce the fits and the refitted interval.
        np.savez_compressed(
            dst / "primary_gene_moments.npz",
            calibration=cal.cpu().numpy(),
            evaluation=test.cpu().numpy(),
            calibration_genes=np.asarray(gene_names["calibration"]),
            evaluation_genes=np.asarray(gene_names["evaluation"]),
            runs=np.asarray(runs),
            seeds=np.asarray(SEEDS),
            moment_names=np.asarray(["mean_x", "mean_y", "mean_x2", "mean_xy", "mean_y2"]),
        )
        fit=estimate(cal.mean(0))
        const,model=loss(test,fit)
        delta=const-model
        by_gene=delta.mean((1,2))
        averaged=delta.mean(0)
        generator=torch.Generator(device="cuda:0").manual_seed(20261204)
        draws=[]
        for _ in range(1250):
            cidx=torch.randint(len(cal),(16,len(cal)),generator=generator,device="cuda:0")
            tidx=torch.randint(len(test),(16,len(test)),generator=generator,device="cuda:0")
            params=estimate(cal[cidx].mean(1))
            c_loss,a_loss=loss(test[tidx].mean(1),params)
            draws.append((c_loss-a_loss).mean((1,2)))
        ci=torch.quantile(torch.cat(draws),tensor([.025,.975])).cpu().tolist()
        gain=float(by_gene.mean())
        run_gains=averaged.mean(1).cpu().tolist()
        report.update({"constant_mse":float(const.mean()),"affine_mse":float(model.mean()),"gain":gain,
                       "relative_percent":100*gain/float(const.mean()),"paired_95ci":ci,
                       "fraction_improved":float((by_gene>0).double().mean()),"gain_per_run":dict(zip(runs,run_gains)),
                       "positions_per_run":dict(zip(runs,np.sum(lengths,axis=0).tolist())),
                       "decision":"external_direction_replicated" if ci[0]>0 and min(run_gains)>0 else "criterion_not_met"})
        by_gene_rows=[]
        for gene,d,l in zip(gene_names["evaluation"],delta.mean(2).cpu().tolist(),lengths):
            by_gene_rows.append({"gene":gene,**{f"{r}_gain":v for r,v in zip(runs,d)},**{f"{r}_positions":n for r,n in zip(runs,l)}})
        csv_out(dst/"heldout_gene_effects.csv",by_gene_rows)
        by_run=[]
        for arm in models:
            armcal=torch.stack(stats[arm]["calibration"]).mean(0)
            armtst=torch.stack(stats[arm]["evaluation"]).mean(0)
            c,a,b=estimate(armcal)
            baseline,model_loss=loss(armtst,(c,a,b))
            x,y,xx,xy,yy=armtst.unbind(-1)
            raw=xx-2*xy+yy
            for i,run in enumerate(runs):
                for j,seed in enumerate(SEEDS):
                    by_run.append(dict(run=run,seed=seed,arm=arm,calibration_constant=float(c[i,j]),
                                       affine_intercept=float(a[i,j]),affine_slope=float(b[i,j]),
                                       raw_mse=float(raw[i,j]),constant_mse=float(baseline[i,j]),affine_mse=float(model_loss[i,j])))
        csv_out(dst/"per_run_seed.csv",by_run)
    report["elapsed_seconds"]=time.monotonic()-start
    tmp=dst/"summary.json.part"
    tmp.write_text(json.dumps(report,indent=2,allow_nan=False)+"\n")
    tmp.replace(dst/"summary.json")
    print(json.dumps(report,indent=2))


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("base",type=Path)
    p.add_argument("frozen_models",type=Path)
    p.add_argument("--study", choices=STUDY_RUNS, default="GSE109734")
    args=p.parse_args()
    if not torch.cuda.is_available():
        raise RuntimeError("CUDA unavailable; no CPU fallback")
    with torch.inference_mode():
        evaluate(args.base, args.frozen_models, study=args.study)
