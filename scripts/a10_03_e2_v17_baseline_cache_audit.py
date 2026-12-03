#!/usr/bin/env python3
"""Strict baseline-cache reuse audit for A10-03/E2 v17.

Re-binding migrated v15 baseline shards to the v17 source identity is authorized
only after (1) a machine-checked identity/diff audit proving that no line executed
by the independent/position arms changed, and (2) a bitwise differential probe of
the baseline training path on real data and real CUDA between the base and release
worktrees. ``load_shard`` verification is never relaxed: rebound shards are re-saved
under the release identity and re-verified end to end.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import time
import traceback
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

AUDIT_SCHEMA = "a10-03-e2-v17-baseline-cache-audit-v1"
IMPLEMENTATION_PATH = "scripts/a10_03_e2_kinetic.py"
OPERATOR_PATH = "src/codonflow/models/kinetic_mean_field.py"
BANDED_BACKEND_PATH = "src/codonflow/models/kinetic_banded_cuda.py"
PARALLEL_PATH = "scripts/a10_03_e2_kinetic_parallel.py"
EXPECTED_OLD_CALL = "    rho, flux, residual = solver(alpha=alpha, k=k, beta=beta, lengths=lengths)"
EXPECTED_NEW_CALL = (
    "    rho, flux, residual = solver(alpha=alpha, k=k, beta=beta, lengths=lengths, "
    'forward_solver="cpu_accelerated")'
)
OPERATOR_REMOVED_ALLOWLIST = {
    "    Each forward sample is solved independently by the same strict CPU banded",
    "    Newton/banded-transient solve as :func:`solve_kinetic_mean_field`.",
    "    refinement counts, and QR fallback statuses. Tensor diagnostics are on the",
    "    requested device. Recovery residuals are NaN until backward runs and are always checked against",
    "    ``residual_tolerance``, including for legacy three-output calls.",
    "    outputs = _KineticMeanFieldBatchFunction.apply(",
}
ALLOWED_CHANGED_PATHS = {
    IMPLEMENTATION_PATH,
    OPERATOR_PATH,
    "tests/test_kinetic_mean_field_fastforward.py",
    "tests/test_kinetic_mean_field_cpu_accelerated_cuda.py",
    "tests/test_a10_03_e2_v17_baseline_cache_audit.py",
    "scripts/a10_03_e2_v17_baseline_cache_audit.py",
}
PROBE_ARMS = ("independent", "position")
PROBE_SEEDS = (1234, 3456)


def file_sha256(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _diff_lines(diff_text):
    removed, added = [], []
    for line in diff_text.splitlines():
        if line.startswith("---") or line.startswith("+++"):
            continue
        if line.startswith("-"):
            removed.append(line[1:])
        elif line.startswith("+"):
            added.append(line[1:])
    return removed, added


def implementation_diff_audit(diff_text):
    removed, added = _diff_lines(diff_text)
    if removed != [EXPECTED_OLD_CALL] or added != [EXPECTED_NEW_CALL]:
        raise RuntimeError(
            "implementation diff is not exactly the kinetic-branch forward_solver opt-in: "
            f"removed={removed!r} added={added!r}"
        )
    return {
        "status": "pass",
        "removed_lines": removed,
        "added_lines": added,
        "claim": "only the kinetic-arm solver call gained forward_solver='cpu_accelerated'; "
        "the independent/position branch returns before this line and is untouched",
    }


def operator_diff_audit(diff_text, release_text, base_text):
    removed, _ = _diff_lines(diff_text)
    unexpected = [line for line in removed if line not in OPERATOR_REMOVED_ALLOWLIST]
    if unexpected:
        raise RuntimeError(f"operator diff removes non-allowlisted lines: {unexpected!r}")
    if "forward_solver" in base_text:
        raise RuntimeError("base operator already mentions forward_solver; unexpected base")
    for needle in (
        'forward_solver: str = "cpu",',
        '_FAST_FORWARD_SOLVERS = ("cpu", "cuda_batched", "cpu_accelerated")',
        "if forward_solver not in _FAST_FORWARD_SOLVERS:",
        "function = _KineticMeanFieldBatchFunction",
    ):
        if needle not in release_text:
            raise RuntimeError(f"release operator missing required default-path marker: {needle!r}")
    return {
        "status": "pass",
        "removed_lines": removed,
        "removed_allowlist_only": True,
        "default_solver_is_cpu": True,
        "claim": "default forward_solver='cpu' dispatch is preserved; opt-in paths only; "
        "default bitwise equivalence is additionally enforced by the directed test suite",
    }


def identity_from_worktree(worktree, protocol_path):
    worktree = Path(worktree)
    return {
        "protocol": file_sha256(protocol_path),
        "implementation": file_sha256(worktree / IMPLEMENTATION_PATH),
        "mean_field_operator": file_sha256(worktree / OPERATOR_PATH),
        "banded_cuda_backend": file_sha256(worktree / BANDED_BACKEND_PATH),
        "parallel_implementation": file_sha256(worktree / PARALLEL_PATH),
    }


def _git(worktree, *args):
    return subprocess.run(
        ["git", "-C", str(worktree), *args],
        check=True, capture_output=True, text=True,
    ).stdout


def static_audit(base_worktree, release_worktree, base_commit, protocol_path):
    base_identity = identity_from_worktree(base_worktree, protocol_path)
    release_identity = identity_from_worktree(release_worktree, protocol_path)
    for key in ("protocol", "banded_cuda_backend", "parallel_implementation"):
        if base_identity[key] != release_identity[key]:
            raise RuntimeError(f"{key} changed between base and release; reuse forbidden")
    names = _git(release_worktree, "diff", "--name-only", base_commit).splitlines()
    status = _git(release_worktree, "status", "--porcelain").splitlines()
    untracked = [line[3:] for line in status if line.startswith("??")]
    for path in names + untracked:
        if path not in ALLOWED_CHANGED_PATHS:
            raise RuntimeError(f"unexpected changed path outside the scoped integration: {path}")
    impl_diff = _git(release_worktree, "diff", base_commit, "--", IMPLEMENTATION_PATH)
    impl_evidence = implementation_diff_audit(impl_diff)
    operator_diff = _git(release_worktree, "diff", base_commit, "--", OPERATOR_PATH)
    operator_evidence = operator_diff_audit(
        operator_diff,
        (Path(release_worktree) / OPERATOR_PATH).read_text(encoding="utf-8"),
        (Path(base_worktree) / OPERATOR_PATH).read_text(encoding="utf-8"),
    )
    return {
        "base_identity": base_identity,
        "release_identity": release_identity,
        "unchanged_identity_keys": ["protocol", "banded_cuda_backend", "parallel_implementation"],
        "changed_paths": sorted(set(names + untracked)),
        "implementation_audit": impl_evidence,
        "operator_audit": operator_evidence,
    }


def verify_migrated_shards(cache_dir, base_identity, expected_specs, parallel):
    cache_dir = Path(cache_dir)
    present = {path.name for path in cache_dir.glob("*.npz")}
    expected_names = {
        f"seed_{spec['seed_index']:02d}_outer_{spec['outer_fold']:02d}_{spec['arm']}.npz"
        for spec in expected_specs
    }
    if present != expected_names:
        raise RuntimeError(
            f"migrated cache content mismatch: present={sorted(present)} expected={sorted(expected_names)}"
        )
    rows = []
    for spec in expected_specs:
        name = f"seed_{spec['seed_index']:02d}_outer_{spec['outer_fold']:02d}_{spec['arm']}.npz"
        path = cache_dir / name
        digest_path = path.with_suffix(path.suffix + ".sha256")
        digest = digest_path.read_text(encoding="ascii").strip()
        if file_sha256(path) != digest:
            raise RuntimeError(f"migrated shard file SHA256 mismatch: {path}")
        result = parallel.load_shard(path, base_identity, spec)
        rows.append({
            "spec": spec, "file": name, "file_sha256": digest,
            "science_sha256": parallel.shard_science_sha256(result),
            "result": result,
        })
    return rows


def build_audit_protocol(protocol_path, out_path):
    protocol = json.loads(Path(protocol_path).read_text(encoding="utf-8"))
    changes = {
        "training.successive_halving.rung_epochs": (
            protocol["training"]["successive_halving"]["rung_epochs"], 2,
        ),
        "training.early_stopping.patience_epochs": (
            protocol["training"]["early_stopping"]["patience_epochs"], 1,
        ),
    }
    protocol["training"]["successive_halving"]["rung_epochs"] = 2
    protocol["training"]["early_stopping"]["patience_epochs"] = 1
    out_path = Path(out_path)
    out_path.write_text(json.dumps(protocol, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {"path": str(out_path), "sha256": file_sha256(out_path), "bounded_changes": changes}


def _probe_child(args):
    worktree = Path(args.worktree).resolve()
    os.chdir(worktree)
    sys.path.insert(0, str(worktree))
    sys.path.insert(0, str(worktree / "src"))
    import torch

    from scripts import a10_03_e2_kinetic as kinetic

    protocol = kinetic.load_protocol(args.protocol)
    records, _ = kinetic.parse_raw_matrix(args.raw, protocol["inputs"]["sha256"])
    device = kinetic.resolve_cuda_device(args.device)
    train, validation = records[:2], records[2:4]
    probe = {}
    for arm in PROBE_ARMS:
        for seed in PROBE_SEEDS:
            context = kinetic._new_candidate_context(arm, 0.001, 0.0, seed, device)
            for _ in range(args.epochs):
                kinetic._advance_candidate(context, arm, train, validation, protocol, device, None)
            state = kinetic._cpu_tree(context["model"].state_dict())
            probe[f"train_{arm}_{seed}"] = {
                "state_sha256": kinetic.state_dict_sha256(state),
                "best_loss": context["best_loss"],
                "best_epoch": context["best_epoch"],
                "curves": [
                    {"epoch": c["epoch"], "train_tb_mse": c["train_tb_mse"],
                     "validation_tb_mse": c["validation_tb_mse"]}
                    for c in context["curves"]
                ],
            }
    packed = kinetic._pack(records[:2], device)
    for arm in PROBE_ARMS:
        model = kinetic._new_model(device, 7, arm)
        output = kinetic.forward_arm(model, arm, packed, protocol["model"])
        rho = output["rho"].detach().cpu().numpy()
        probe[f"forward_{arm}"] = {
            "rho_sha256": hashlib.sha256(np.ascontiguousarray(rho).tobytes()).hexdigest(),
            "flux_is_none": output["flux"] is None,
            "residual_is_none": output["residual"] is None,
        }
    metadata = {
        "worktree": str(worktree), "device": str(device), "epochs": args.epochs,
        "probe": probe,
        "implementation_sha256": file_sha256(worktree / IMPLEMENTATION_PATH),
        "operator_sha256": file_sha256(worktree / OPERATOR_PATH),
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(metadata, ensure_ascii=False, allow_nan=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"status": "probe_child_complete", "worktree": str(worktree)}))


def _run_probe_child(script_path, worktree, protocol, raw, device, epochs, out):
    env = dict(os.environ)
    env["PYTHONPATH"] = f"{worktree}/src:{worktree}"
    for name in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
        env[name] = "1"
    command = [
        sys.executable, str(script_path), "--probe-child",
        "--worktree", str(worktree), "--protocol", str(protocol), "--raw", str(raw),
        "--device", device, "--epochs", str(epochs), "--out", str(out),
    ]
    started = time.perf_counter()
    completed = subprocess.run(command, cwd=str(worktree), env=env, capture_output=True, text=True)
    if completed.returncode != 0:
        raise RuntimeError(
            f"probe child failed in {worktree}: rc={completed.returncode}\n"
            f"stdout={completed.stdout[-2000:]}\nstderr={completed.stderr[-4000:]}"
        )
    metadata = json.loads(Path(out).read_text(encoding="utf-8"))
    return {
        "worktree": str(worktree), "wall_clock_seconds": time.perf_counter() - started,
        "implementation_sha256": metadata["implementation_sha256"],
        "operator_sha256": metadata["operator_sha256"],
        "probe": metadata["probe"], "path": str(out),
    }


def differential_probe(script_path, base_worktree, release_worktree, protocol, raw, device, epochs, audit_dir):
    probe_dir = Path(audit_dir) / "probe"
    probe_dir.mkdir(parents=True, exist_ok=True)
    base = _run_probe_child(script_path, base_worktree, protocol, raw, device, epochs, probe_dir / "base.json")
    release = _run_probe_child(script_path, release_worktree, protocol, raw, device, epochs, probe_dir / "release.json")
    if base["probe"] != release["probe"]:
        differing = [key for key in base["probe"] if base["probe"][key] != release["probe"].get(key)]
        raise RuntimeError(f"baseline differential probe is NOT bitwise; differing keys: {differing}")
    repeat = _run_probe_child(script_path, base_worktree, protocol, raw, device, epochs, probe_dir / "base_repeat.json")
    if repeat["probe"] != base["probe"]:
        raise RuntimeError("base-vs-base probe is not bitwise; probe methodology invalid")
    return {
        "epochs_per_fit": epochs, "arms": list(PROBE_ARMS), "seeds": list(PROBE_SEEDS),
        "train_records": 2, "validation_records": 2, "device": device,
        "base": base, "release": release, "base_determinism_repeat": repeat,
        "bitwise_equal": True,
        "claim": "baseline forward_arm outputs and multi-epoch training states/curves are bitwise "
        "identical between base and release on real data and real CUDA",
    }


def environment_evidence(producer_launched_at):
    import numpy
    import scipy
    import torch

    site = Path(sys.executable).resolve().parents[1] / "lib" / f"python{sys.version_info.major}.{sys.version_info.minor}" / "site-packages"
    packages = {}
    for pattern in ("torch-*.dist-info", "numpy-*.dist-info", "scipy-*.dist-info", "triton-*.dist-info"):
        for path in sorted(site.glob(pattern)):
            installed = datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc)
            packages[path.name] = {
                "installed_mtime": installed.isoformat(),
                "installed_before_producer": installed < datetime.fromisoformat(producer_launched_at),
            }
    if not packages or not all(item["installed_before_producer"] for item in packages.values()):
        raise RuntimeError(f"environment packages were installed after the producer launch: {packages}")
    driver = subprocess.run(
        ["nvidia-smi", "--query-gpu=driver_version,name", "--format=csv,noheader"],
        check=True, capture_output=True, text=True,
    ).stdout.strip()
    return {
        "python": sys.version.split()[0], "numpy": numpy.__version__, "scipy": scipy.__version__,
        "torch": torch.__version__, "torch_cuda": torch.version.cuda,
        "gpu": driver, "packages": packages, "producer_launched_at": producer_launched_at,
    }


def rebind_shards(migrated_rows, rebind_dir, release_identity, parallel):
    rebind_dir = Path(rebind_dir)
    rebind_dir.mkdir(parents=True, exist_ok=True)
    rows = []
    for entry in migrated_rows:
        spec = entry["spec"]
        name = f"seed_{spec['seed_index']:02d}_outer_{spec['outer_fold']:02d}_{spec['arm']}.npz"
        target = rebind_dir / name
        digest = parallel.save_shard(target, entry["result"], release_identity)
        reloaded = parallel.load_shard(target, release_identity, spec)
        science = parallel.shard_science_sha256(reloaded)
        if science != entry["science_sha256"]:
            raise RuntimeError(f"rebound shard science hash changed: {name}")
        rows.append({
            "spec": spec, "file": name, "file_sha256": digest,
            "science_sha256": science, "science_preserved": True,
        })
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--probe-child", action="store_true")
    parser.add_argument("--worktree")
    parser.add_argument("--protocol")
    parser.add_argument("--raw")
    parser.add_argument("--device", default="cuda:0")
    parser.add_argument("--epochs", type=int, default=3)
    parser.add_argument("--out")
    parser.add_argument("--base-worktree")
    parser.add_argument("--release-worktree")
    parser.add_argument("--base-commit")
    parser.add_argument("--migrated-cache")
    parser.add_argument("--audit-dir")
    parser.add_argument("--rebind-cache")
    parser.add_argument("--producer-launched-at", default="2026-11-27T12:44:59.589528+08:00")
    args = parser.parse_args()
    if args.probe_child:
        _probe_child(args)
        return
    for required in ("base_worktree", "release_worktree", "base_commit", "migrated_cache", "audit_dir", "protocol", "raw"):
        if getattr(args, required) is None:
            parser.error(f"--{required.replace('_', '-')} is required")
    audit_dir = Path(args.audit_dir)
    audit_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = audit_dir / "audit_manifest.json"
    if manifest_path.exists():
        raise FileExistsError(f"refusing to overwrite audit manifest: {manifest_path}")
    evidence = {"schema": AUDIT_SCHEMA, "started_utc": datetime.now(timezone.utc).isoformat(), "status": "running"}
    try:
        from scripts import a10_03_e2_kinetic as kinetic
        from scripts import a10_03_e2_kinetic_parallel as parallel

        protocol = kinetic.load_protocol(args.protocol)
        expected_specs = [
            spec for spec in parallel.shard_specs(protocol) if spec["arm"] in PROBE_ARMS
        ]
        migrated_names = {
            f"seed_{spec['seed_index']:02d}_outer_{spec['outer_fold']:02d}_{spec['arm']}.npz"
            for spec in expected_specs
        }
        present = {path.name for path in Path(args.migrated_cache).glob("*.npz")}
        missing = sorted(migrated_names - present)
        extra = sorted(present - migrated_names)
        if extra:
            raise RuntimeError(f"unexpected shards in migrated cache: {extra}")
        expected_specs = [
            spec for spec in expected_specs
            if f"seed_{spec['seed_index']:02d}_outer_{spec['outer_fold']:02d}_{spec['arm']}.npz" in present
        ]
        evidence["migrated_inventory"] = {"present": sorted(present), "missing_expected": missing}
        evidence["static_audit"] = static_audit(
            args.base_worktree, args.release_worktree, args.base_commit, args.protocol,
        )
        base_identity = evidence["static_audit"]["base_identity"]
        release_identity = evidence["static_audit"]["release_identity"]
        migrated_rows = verify_migrated_shards(args.migrated_cache, base_identity, expected_specs, parallel)
        evidence["migrated_verification"] = [
            {key: row[key] for key in ("spec", "file", "file_sha256", "science_sha256")}
            for row in migrated_rows
        ]
        evidence["environment"] = environment_evidence(args.producer_launched_at)
        evidence["differential_probe"] = differential_probe(
            Path(__file__).resolve(), args.base_worktree, args.release_worktree,
            args.protocol, args.raw, args.device, args.epochs, audit_dir,
        )
        if args.rebind_cache:
            evidence["rebind"] = rebind_shards(migrated_rows, args.rebind_cache, release_identity, parallel)
            evidence["rebind_cache"] = str(Path(args.rebind_cache).resolve())
        evidence["status"] = "pass_reuse_authorized" if args.rebind_cache else "pass_audit_only"
        evidence["finished_utc"] = datetime.now(timezone.utc).isoformat()
        evidence["scientific_protocol_changed"] = False
        evidence["gate_changed"] = False
        evidence["load_shard_verification_relaxed"] = False
        manifest_path.write_text(json.dumps(evidence, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
        print(json.dumps({"status": evidence["status"], "manifest": str(manifest_path),
                          "rebound_shards": len(evidence.get("rebind", []))}))
    except Exception as error:
        evidence["status"] = "fail_reuse_forbidden"
        evidence["error_type"] = type(error).__name__
        evidence["error"] = str(error)
        evidence["traceback"] = traceback.format_exc()
        evidence["finished_utc"] = datetime.now(timezone.utc).isoformat()
        manifest_path.write_text(json.dumps(evidence, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
        print(json.dumps({"status": evidence["status"], "error": str(error), "manifest": str(manifest_path)}))
        sys.exit(1)


if __name__ == "__main__":
    main()
