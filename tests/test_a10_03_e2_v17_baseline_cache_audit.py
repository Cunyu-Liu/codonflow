"""Unit tests for the v17 baseline-cache reuse audit and the production opt-in."""
import json
from pathlib import Path

import numpy as np
import pytest
import torch

from scripts import a10_03_e2_kinetic as kinetic
from scripts import a10_03_e2_kinetic_parallel as parallel
from scripts import a10_03_e2_v17_baseline_cache_audit as audit

PROTOCOL_PATH = Path(__file__).parents[1] / "configs" / "a10_03_e2_kinetic_protocol_v1.json"


def _diff(removed, added):
    lines = ["--- a/scripts/a10_03_e2_kinetic.py", "+++ b/scripts/a10_03_e2_kinetic.py", "@@ -1 +1 @@"]
    lines += ["-" + line for line in removed]
    lines += ["+" + line for line in added]
    return "\n".join(lines) + "\n"


def test_implementation_diff_audit_accepts_only_the_exact_opt_in():
    evidence = audit.implementation_diff_audit(_diff([audit.EXPECTED_OLD_CALL], [audit.EXPECTED_NEW_CALL]))
    assert evidence["status"] == "pass"
    with pytest.raises(RuntimeError, match="not exactly"):
        audit.implementation_diff_audit(_diff(
            [audit.EXPECTED_OLD_CALL, "    rho = torch.sigmoid(score)"],
            [audit.EXPECTED_NEW_CALL, "    rho = torch.sigmoid(score)"],
        ))
    with pytest.raises(RuntimeError, match="not exactly"):
        audit.implementation_diff_audit(_diff(
            [audit.EXPECTED_OLD_CALL],
            [audit.EXPECTED_OLD_CALL.replace("lengths=lengths", 'lengths=lengths, forward_solver="cuda_batched"')],
        ))
    with pytest.raises(RuntimeError, match="not exactly"):
        audit.implementation_diff_audit(_diff([], []))


def test_operator_diff_audit_rejects_non_allowlisted_removals():
    base_text = "def solve_kinetic_mean_field_batch():\n    pass\n"
    release_text = (
        'forward_solver: str = "cpu",\n'
        '_FAST_FORWARD_SOLVERS = ("cpu", "cuda_batched", "cpu_accelerated")\n'
        "if forward_solver not in _FAST_FORWARD_SOLVERS:\n"
        "    function = _KineticMeanFieldBatchFunction\n"
    )
    allowed = sorted(audit.OPERATOR_REMOVED_ALLOWLIST)[:2]
    evidence = audit.operator_diff_audit(_diff(allowed, ["+new"]), release_text, base_text)
    assert evidence["status"] == "pass"
    with pytest.raises(RuntimeError, match="non-allowlisted"):
        audit.operator_diff_audit(
            _diff(["    return _checked_state(candidate, initial.shape, alpha, rates, beta, residual_tolerance)"], ["+x"]),
            release_text, base_text,
        )
    with pytest.raises(RuntimeError, match="default-path marker"):
        audit.operator_diff_audit(_diff(allowed, ["+new"]), release_text.replace('forward_solver: str = "cpu",', ""), base_text)


def _synthetic_result(spec):
    return {
        "spec": spec,
        "selection": {"seed": spec["seed"], "outer_fold": spec["outer_fold"], "arm": spec["arm"],
                      "selected_grid_index": 0, "candidates": [{"grid_index": 0, "inner_oof_tb_mse": 0.25}]},
        "selected_state": {"members": [{"inner_fold": 0, "state": {"w": torch.tensor([0.5], dtype=torch.float64)}}]},
        "curves": [{"arm": spec["arm"], "epochs": [{"epoch": 1, "train_tb_mse": 0.5, "validation_tb_mse": 0.4}]}],
        "predictions": {0: {"rho": np.asarray([0.25, 0.75], dtype=np.float64), "flux": None}},
        "fit_costs": [{"wall_clock_seconds": 1.0}],
        "shard_cost": {"wall_clock_seconds": 2.0},
        "worker": {"pid": 1, "device": "cuda:0"},
    }


def test_verify_and_rebind_roundtrip_preserves_science_and_strict_identity(tmp_path):
    spec = {"seed": 1234, "seed_index": 0, "outer_fold": 0, "arm": "independent"}
    base_identity = {"case": "base"}
    release_identity = {"case": "release"}
    cache = tmp_path / "migrated"
    cache.mkdir()
    result = _synthetic_result(spec)
    parallel.save_shard(cache / "seed_00_outer_00_independent.npz", result, base_identity)
    rows = audit.verify_migrated_shards(cache, base_identity, [spec], parallel)
    assert len(rows) == 1
    rebind = tmp_path / "rebound"
    rebound = audit.rebind_shards(rows, rebind, release_identity, parallel)
    assert rebound[0]["science_preserved"] is True
    assert rebound[0]["science_sha256"] == rows[0]["science_sha256"]
    reloaded = parallel.load_shard(rebind / "seed_00_outer_00_independent.npz", release_identity, spec)
    assert parallel.shard_science_sha256(reloaded) == rows[0]["science_sha256"]
    with pytest.raises(RuntimeError, match="identity mismatch"):
        parallel.load_shard(rebind / "seed_00_outer_00_independent.npz", base_identity, spec)
    with pytest.raises(FileExistsError):
        audit.rebind_shards(rows, rebind, release_identity, parallel)


def test_verify_rejects_tampering_wrong_identity_and_unexpected_shards(tmp_path):
    spec = {"seed": 1234, "seed_index": 0, "outer_fold": 0, "arm": "position"}
    base_identity = {"case": "base"}
    cache = tmp_path / "migrated"
    cache.mkdir()
    path = cache / "seed_00_outer_00_position.npz"
    parallel.save_shard(path, _synthetic_result(spec), base_identity)
    with pytest.raises(RuntimeError, match="identity mismatch"):
        audit.verify_migrated_shards(cache, {"case": "other"}, [spec], parallel)
    sidecar = path.with_suffix(path.suffix + ".sha256")
    original = sidecar.read_text()
    sidecar.write_text("0" * 64 + "\n")
    with pytest.raises(RuntimeError, match="SHA256 mismatch"):
        audit.verify_migrated_shards(cache, base_identity, [spec], parallel)
    sidecar.write_text(original)
    with path.open("r+b") as handle:
        handle.seek(20)
        byte = handle.read(1)
        handle.seek(20)
        handle.write(bytes([byte[0] ^ 0xFF]))
    with pytest.raises(RuntimeError, match="SHA256 mismatch"):
        audit.verify_migrated_shards(cache, base_identity, [spec], parallel)


def test_verify_rejects_extra_kinetic_shard(tmp_path):
    spec = {"seed": 1234, "seed_index": 0, "outer_fold": 0, "arm": "independent"}
    cache = tmp_path / "migrated"
    cache.mkdir()
    parallel.save_shard(cache / "seed_00_outer_00_independent.npz", _synthetic_result(spec), {"case": "base"})
    kinetic_spec = dict(spec, arm="kinetic")
    parallel.save_shard(cache / "seed_00_outer_00_kinetic.npz", _synthetic_result(kinetic_spec), {"case": "base"})
    with pytest.raises(RuntimeError, match="content mismatch"):
        audit.verify_migrated_shards(cache, {"case": "base"}, [spec], parallel)


def test_build_audit_protocol_bounds_only_epoch_counts(tmp_path):
    out = tmp_path / "audit_protocol.json"
    evidence = audit.build_audit_protocol(PROTOCOL_PATH, out)
    production = json.loads(PROTOCOL_PATH.read_text())
    bounded = json.loads(out.read_text())
    assert bounded["training"]["successive_halving"]["rung_epochs"] == 2
    assert bounded["training"]["early_stopping"]["patience_epochs"] == 1
    production["training"]["successive_halving"]["rung_epochs"] = 2
    production["training"]["early_stopping"]["patience_epochs"] = 1
    assert bounded == production
    kinetic.load_protocol(out)
    assert evidence["sha256"] == audit.file_sha256(out)


def test_production_forward_arm_explicitly_opts_in_and_baseline_never_calls_solver(monkeypatch):
    from codonflow.models import kinetic_mean_field

    protocol = kinetic.load_protocol(PROTOCOL_PATH)
    from tests.test_a10_03_e2_kinetic import write_raw

    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        raw_path = write_raw(Path(tmp) / "synthetic.txt")
        records, _ = kinetic.parse_raw_matrix(raw_path)
    packed = kinetic._pack(records[:2], torch.device("cpu"))
    captured = []
    real_solver = kinetic_mean_field.solve_kinetic_mean_field_batch

    def spy(*args, **kwargs):
        captured.append(kwargs)
        return real_solver(*args, **kwargs)

    monkeypatch.setattr(kinetic_mean_field, "solve_kinetic_mean_field_batch", spy)
    for arm in ("independent", "position"):
        model = kinetic._new_model(torch.device("cpu"), 7, arm)
        output = kinetic.forward_arm(model, arm, packed, protocol["model"])
        assert output["flux"] is None and output["residual"] is None
    assert captured == []

    def forbidden(*args, **kwargs):
        raise AssertionError("baseline arms must not reach the kinetic solver")

    monkeypatch.setattr(kinetic_mean_field, "solve_kinetic_mean_field_batch", forbidden)
    for arm in ("independent", "position"):
        model = kinetic._new_model(torch.device("cpu"), 7, arm)
        kinetic.forward_arm(model, arm, packed, protocol["model"])

    monkeypatch.setattr(kinetic_mean_field, "solve_kinetic_mean_field_batch", spy)
    model = kinetic._new_model(torch.device("cpu"), 7, "kinetic")
    kinetic.forward_arm(model, "kinetic", packed, protocol["model"])
    assert len(captured) == 1
    assert captured[0]["forward_solver"] == "cpu_accelerated"

