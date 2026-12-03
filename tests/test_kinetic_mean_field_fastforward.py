"""Opt-in batched CUDA forward tests for the kinetic mean-field solver."""
import numpy as np
import pytest
import torch

import codonflow.models.kinetic_mean_field as kinetic_mean_field
from codonflow.models.kinetic_mean_field import (
    solve_kinetic_mean_field,
    solve_kinetic_mean_field_batch,
)


def _mixed_case(lengths, seed=913, low=-3.0, high=3.0):
    rng = np.random.default_rng(seed)
    max_length = max(lengths)
    alpha = torch.tensor(np.exp(rng.uniform(low, high, len(lengths))), dtype=torch.float64)
    beta = torch.tensor(np.exp(rng.uniform(low, high, len(lengths))), dtype=torch.float64)
    k = torch.zeros((len(lengths), max_length - 1), dtype=torch.float64)
    for index, length in enumerate(lengths):
        k[index, : length - 1] = torch.tensor(
            np.exp(rng.uniform(low, high, length - 1)), dtype=torch.float64
        )
    return alpha, k, torch.tensor(lengths, dtype=torch.int64), beta


def test_default_forward_solver_keeps_cpu_path_bitwise():
    alpha = torch.tensor([1.3], dtype=torch.float64)
    k = torch.tensor([[0.8, 1.7, 1.1]], dtype=torch.float64)
    beta = torch.tensor([0.9], dtype=torch.float64)
    rho, flux, residual, diagnostics = solve_kinetic_mean_field_batch(
        alpha, k, [4], beta, return_diagnostics=True
    )
    single_rho, single_flux, single_residual = solve_kinetic_mean_field(
        alpha[0], k[0], beta[0]
    )
    torch.testing.assert_close(rho[0], single_rho, rtol=0.0, atol=0.0)
    torch.testing.assert_close(flux[0], single_flux, rtol=0.0, atol=0.0)
    torch.testing.assert_close(residual[0], single_residual, rtol=0.0, atol=0.0)
    assert diagnostics["forward_device"] == "cpu"
    assert diagnostics["forward_cpu_path_explicit"] is True
    assert "forward_cpu_fallback" not in diagnostics


def test_invalid_forward_solver_is_rejected():
    with pytest.raises(ValueError, match="forward_solver"):
        solve_kinetic_mean_field_batch(
            [1.0], [[1.0]], [2], [1.0], forward_solver="gpu"
        )


def test_cuda_batched_forward_requires_cuda_tensors():
    with pytest.raises(ValueError, match="requires CUDA tensors"):
        solve_kinetic_mean_field_batch(
            [1.0], [[1.0]], [2], [1.0], forward_solver="cuda_batched"
        )


@pytest.mark.skipif(not torch.cuda.is_available(), reason="CUDA is not available")
def test_cuda_batched_forward_matches_cpu_on_mixed_batch():
    device = torch.device("cuda")
    alpha, k, lengths, beta = _mixed_case([4, 1, 3, 2, 17])
    cpu_rho, cpu_flux, cpu_residual = solve_kinetic_mean_field_batch(
        alpha, k, lengths, beta
    )
    rho, flux, residual, diagnostics = solve_kinetic_mean_field_batch(
        alpha.to(device),
        k.to(device),
        lengths.to(device),
        beta.to(device),
        return_diagnostics=True,
        forward_solver="cuda_batched",
    )
    assert rho.shape == cpu_rho.shape
    assert flux.shape == cpu_flux.shape
    assert residual.shape == cpu_residual.shape
    torch.testing.assert_close(rho.cpu(), cpu_rho, rtol=1e-9, atol=1e-11)
    torch.testing.assert_close(flux.cpu(), cpu_flux, rtol=1e-9, atol=1e-13)
    assert float(residual.abs().max()) <= 1e-10
    assert bool((rho >= 0.0).all()) and bool((rho <= 1.0).all())
    assert bool((flux > 0.0).all())
    for index, length in enumerate(lengths.tolist()):
        assert torch.count_nonzero(rho[index, length:]) == 0
        assert torch.count_nonzero(residual[index, length + 1 :]) == 0
    assert diagnostics["forward_device"] == "cuda"
    assert diagnostics["forward_cpu_path_explicit"] is False
    assert not bool(diagnostics["forward_cpu_fallback"].any())
    assert diagnostics["forward_cpu_fallback"].device.type == "cuda"
    assert bool((diagnostics["forward_newton_iterations"] >= 0).all())


@pytest.mark.skipif(not torch.cuda.is_available(), reason="CUDA is not available")
def test_cuda_batched_single_site_batch_uses_closed_form():
    device = torch.device("cuda")
    alpha = torch.tensor([1.3, 0.7], dtype=torch.float64, device=device)
    beta = torch.tensor([0.9, 1.5], dtype=torch.float64, device=device)
    k = torch.zeros((2, 0), dtype=torch.float64, device=device)
    rho, flux, residual, diagnostics = solve_kinetic_mean_field_batch(
        alpha, k, torch.tensor([1, 1], device=device), beta,
        return_diagnostics=True, forward_solver="cuda_batched",
    )
    expected_rho = alpha / (alpha + beta)
    expected_flux = alpha * beta / (alpha + beta)
    torch.testing.assert_close(rho[:, 0], expected_rho, rtol=1e-12, atol=1e-14)
    torch.testing.assert_close(flux, expected_flux, rtol=1e-12, atol=1e-14)
    assert float(residual.abs().max()) <= 1e-10
    assert not bool(diagnostics["forward_cpu_fallback"].any())


@pytest.mark.skipif(not torch.cuda.is_available(), reason="CUDA is not available")
def test_cuda_batched_backward_matches_cpu_and_central_differences():
    device = torch.device("cuda")
    alpha, k, lengths, beta = _mixed_case([4, 3, 2], seed=919)
    lengths_list = lengths.tolist()
    rho_weights = torch.linspace(-0.4, 0.4, k.shape[1] + 1, dtype=torch.float64)
    flux_weights = torch.tensor([0.37, -0.2, 0.41], dtype=torch.float64)

    def objective(alpha_value, k_value, beta_value, solver):
        rho, flux, _ = solve_kinetic_mean_field_batch(
            alpha_value, k_value, lengths.to(alpha_value.device), beta_value,
            forward_solver=solver,
        )
        return (rho_weights.to(rho.device) * rho).sum() + (
            flux_weights.to(flux.device) * flux
        ).sum()

    ca = alpha.clone().requires_grad_(True)
    ck = k.clone().requires_grad_(True)
    cb = beta.clone().requires_grad_(True)
    cpu_gradients = torch.autograd.grad(objective(ca, ck, cb, "cpu"), (ca, ck, cb))

    ga = alpha.to(device).requires_grad_(True)
    gk = k.to(device).requires_grad_(True)
    gb = beta.to(device).requires_grad_(True)
    cuda_gradients = torch.autograd.grad(
        objective(ga, gk, gb, "cuda_batched"), (ga, gk, gb)
    )
    for cuda_gradient, cpu_gradient in zip(cuda_gradients, cpu_gradients):
        torch.testing.assert_close(cuda_gradient.cpu(), cpu_gradient, rtol=1e-7, atol=1e-9)

    epsilon = 1e-5
    numeric_alpha = []
    numeric_beta = []
    numeric_k = np.zeros_like(k.numpy())
    for index in range(alpha.numel()):
        plus = alpha.clone()
        minus = alpha.clone()
        plus[index] += epsilon
        minus[index] -= epsilon
        with torch.no_grad():
            numeric_alpha.append(float(
                (objective(plus, k, beta, "cpu") - objective(minus, k, beta, "cpu"))
                / (2.0 * epsilon)
            ))
        plus = beta.clone()
        minus = beta.clone()
        plus[index] += epsilon
        minus[index] -= epsilon
        with torch.no_grad():
            numeric_beta.append(float(
                (objective(alpha, k, plus, "cpu") - objective(alpha, k, minus, "cpu"))
                / (2.0 * epsilon)
            ))
        for internal_index in range(lengths_list[index] - 1):
            plus = k.clone()
            minus = k.clone()
            plus[index, internal_index] += epsilon
            minus[index, internal_index] -= epsilon
            with torch.no_grad():
                numeric_k[index, internal_index] = float(
                    (objective(alpha, plus, beta, "cpu")
                     - objective(alpha, minus, beta, "cpu")) / (2.0 * epsilon)
                )
    np.testing.assert_allclose(cuda_gradients[0].cpu().numpy(), numeric_alpha, rtol=1e-6, atol=1e-8)
    np.testing.assert_allclose(cuda_gradients[1].cpu().numpy(), numeric_k, rtol=1e-6, atol=1e-8)
    np.testing.assert_allclose(cuda_gradients[2].cpu().numpy(), numeric_beta, rtol=1e-6, atol=1e-8)


@pytest.mark.skipif(not torch.cuda.is_available(), reason="CUDA is not available")
def test_cuda_batched_long_forward_avoids_cpu_solver(monkeypatch):
    device = torch.device("cuda")
    lengths = torch.tensor([512, 65, 1], dtype=torch.int64)
    alpha = torch.ones(3, dtype=torch.float64)
    beta = torch.ones(3, dtype=torch.float64)
    k = torch.zeros((3, 511), dtype=torch.float64)
    k[0, :511] = 2.0
    k[1, :64] = 2.0

    def forbidden(*args, **kwargs):
        raise AssertionError("benign long batch must not use the per-sample CPU solver")

    monkeypatch.setattr(kinetic_mean_field, "_solve_state_numpy", forbidden)
    rho, flux, residual, diagnostics = solve_kinetic_mean_field_batch(
        alpha.to(device), k.to(device), lengths.to(device), beta.to(device),
        return_diagnostics=True, forward_solver="cuda_batched",
    )
    assert float(residual.abs().max()) <= 1e-10
    assert not bool(diagnostics["forward_cpu_fallback"].any())
    assert bool(torch.isfinite(rho).all())
    torch.testing.assert_close(
        rho[0, :512], torch.full((512,), 0.5, dtype=torch.float64, device=device),
        rtol=1e-9, atol=1e-11,
    )


@pytest.mark.skipif(not torch.cuda.is_available(), reason="CUDA is not available")
def test_cuda_batched_long_heterogeneous_directional_gradient():
    device = torch.device("cuda")
    alpha, k, lengths, beta = _mixed_case([1025, 257, 65], seed=923)
    ga = alpha.to(device).requires_grad_(True)
    gk = k.to(device).requires_grad_(True)
    gb = beta.to(device).requires_grad_(True)
    generator = torch.Generator(device="cpu").manual_seed(924)
    direction_a = torch.randn(alpha.shape, generator=generator, dtype=torch.float64)
    direction_k = torch.randn(k.shape, generator=generator, dtype=torch.float64)
    direction_k[1, 256:] = 0.0
    direction_k[2, 64:] = 0.0
    direction_b = torch.randn(beta.shape, generator=generator, dtype=torch.float64)

    def directional(solver):
        if solver == "cuda_batched":
            inputs = (ga, gk, gb)
            directions = (
                direction_a.to(device), direction_k.to(device), direction_b.to(device)
            )
        else:
            inputs = (
                alpha.clone().requires_grad_(True),
                k.clone().requires_grad_(True),
                beta.clone().requires_grad_(True),
            )
            directions = (direction_a, direction_k, direction_b)
        rho, flux, _ = solve_kinetic_mean_field_batch(
            *inputs[:2], lengths.to(inputs[0].device), inputs[2], forward_solver=solver
        )
        objective = rho.square().mean() + flux.sum()
        gradients = torch.autograd.grad(objective, inputs)
        return sum(float((g * d).sum()) for g, d in zip(gradients, directions))

    analytic = directional("cuda_batched")
    epsilon = 1e-6
    with torch.no_grad():
        plus = solve_kinetic_mean_field_batch(
            alpha + epsilon * direction_a,
            k + epsilon * direction_k,
            lengths,
            beta + epsilon * direction_b,
        )
        minus = solve_kinetic_mean_field_batch(
            alpha - epsilon * direction_a,
            k - epsilon * direction_k,
            lengths,
            beta - epsilon * direction_b,
        )
        numeric = float(
            ((plus[0].square().mean() + plus[1].sum())
             - (minus[0].square().mean() + minus[1].sum())) / (2.0 * epsilon)
        )
    assert analytic == pytest.approx(numeric, rel=1e-5, abs=1e-7)


@pytest.mark.skipif(not torch.cuda.is_available(), reason="CUDA is not available")
def test_cuda_batched_triton_failure_falls_back_to_strict_cpu(monkeypatch):
    device = torch.device("cuda")
    kinetic_banded_cuda = pytest.importorskip("codonflow.models.kinetic_banded_cuda")
    alpha, k, lengths, beta = _mixed_case([17, 3], seed=925)

    def broken(*args, **kwargs):
        raise RuntimeError("simulated triton launch failure")

    monkeypatch.setattr(kinetic_banded_cuda, "rank_one", broken)
    monkeypatch.setattr(kinetic_banded_cuda, "qr", broken)
    cpu_rho, cpu_flux, cpu_residual = solve_kinetic_mean_field_batch(
        alpha, k, lengths, beta
    )
    rho, flux, residual, diagnostics = solve_kinetic_mean_field_batch(
        alpha.to(device), k.to(device), lengths.to(device), beta.to(device),
        return_diagnostics=True, forward_solver="cuda_batched",
    )
    torch.testing.assert_close(rho.cpu(), cpu_rho, rtol=0.0, atol=0.0)
    torch.testing.assert_close(flux.cpu(), cpu_flux, rtol=0.0, atol=0.0)
    torch.testing.assert_close(residual.cpu(), cpu_residual, rtol=0.0, atol=0.0)
    assert bool(diagnostics["forward_cpu_fallback"].all())
    assert diagnostics["forward_device"] == "cpu"
    assert diagnostics["forward_cpu_path_explicit"] is True


@pytest.mark.skipif(not torch.cuda.is_available(), reason="CUDA is not available")
def test_cuda_batched_nonconvergence_is_fail_closed(monkeypatch):
    device = torch.device("cuda")
    monkeypatch.setattr(
        kinetic_mean_field,
        "solve_ivp",
        lambda *args, **kwargs: type(
            "FailedIntegration",
            (),
            {"success": False, "message": "did not converge", "y": np.zeros((4, 1))},
        )(),
    )
    with pytest.raises(RuntimeError, match="batch sample 0.*did not converge"):
        solve_kinetic_mean_field_batch(
            torch.tensor([1.3], dtype=torch.float64, device=device),
            torch.tensor([[0.8, 1.7, 1.1]], dtype=torch.float64, device=device),
            torch.tensor([4], device=device),
            torch.tensor([0.9], dtype=torch.float64, device=device),
            maxfev=1,
            forward_solver="cuda_batched",
        )


@pytest.mark.skipif(not torch.cuda.is_available(), reason="CUDA is not available")
def test_cuda_batched_extreme_legal_rate_scales():
    device = torch.device("cuda")
    length = 32
    scales = torch.tensor([1e-8, 1e8], dtype=torch.float64)
    alpha = scales.to(device).clone().requires_grad_(True)
    beta = scales.to(device).clone().requires_grad_(True)
    k = scales.to(device)[:, None].expand(-1, length - 1).clone().requires_grad_(True)
    rho, flux, residual, diagnostics = solve_kinetic_mean_field_batch(
        alpha, k, torch.tensor([length, length], device=device), beta,
        return_diagnostics=True, forward_solver="cuda_batched",
    )
    torch.testing.assert_close(rho[0], rho[1], rtol=1e-9, atol=1e-12)
    torch.testing.assert_close(flux[1] / flux[0], torch.tensor(1e16, dtype=torch.float64, device=device))
    assert float(residual.abs().max()) <= 1e-10
    weights = torch.linspace(-0.3, 0.5, length, dtype=torch.float64, device=device)
    gradients = torch.autograd.grad((weights * rho).sum(), (alpha, k, beta))
    assert all(bool(torch.isfinite(gradient).all()) for gradient in gradients)
    for gradient in gradients:
        torch.testing.assert_close(gradient[1] * 1e16, gradient[0], rtol=1e-6, atol=1e-8)
    assert bool((diagnostics["backward_recovery_residual"] <= 1e-10).all())


@pytest.mark.skipif(not torch.cuda.is_available(), reason="CUDA is not available")
def test_cuda_batched_backward_diagnostics_stay_on_device():
    device = torch.device("cuda")
    alpha, k, lengths, beta = _mixed_case([65, 17], seed=927)
    ga = alpha.to(device).requires_grad_(True)
    gk = k.to(device).requires_grad_(True)
    gb = beta.to(device).requires_grad_(True)
    rho, flux, _, diagnostics = solve_kinetic_mean_field_batch(
        ga, gk, lengths.to(device), gb,
        return_diagnostics=True, forward_solver="cuda_batched",
    )
    assert diagnostics["jacobian_condition_number"].device.type == "cuda"
    assert bool(torch.isnan(diagnostics["backward_recovery_residual"]).all())
    torch.autograd.grad(rho.sum() + flux.sum(), (ga, gk, gb))
    recovery = diagnostics["backward_recovery_residual"]
    assert recovery.device.type == "cuda"
    assert bool(torch.isfinite(recovery).all())
    assert bool((recovery <= 1e-10).all())

def _stiff_case(lengths, seed, low=-4.0, high=3.0):
    rng = np.random.default_rng(seed)
    max_length = max(lengths)
    alpha = torch.tensor(np.exp(rng.uniform(low, high, len(lengths))), dtype=torch.float64)
    beta = torch.tensor(np.exp(rng.uniform(low, high, len(lengths))), dtype=torch.float64)
    k = torch.zeros((len(lengths), max_length - 1), dtype=torch.float64)
    for index, length in enumerate(lengths):
        k[index, : length - 1] = torch.tensor(
            np.exp(rng.uniform(low, high, length - 1)), dtype=torch.float64
        )
    return alpha, k, torch.tensor(lengths, dtype=torch.int64), beta


def test_cpu_accelerated_matches_default_bitwise_on_benign():
    alpha, k, lengths, beta = _mixed_case([4, 1, 3, 2, 17], seed=913)
    base_rho, base_flux, base_res = solve_kinetic_mean_field_batch(alpha, k, lengths, beta)
    acc_rho, acc_flux, acc_res = solve_kinetic_mean_field_batch(
        alpha, k, lengths, beta, forward_solver="cpu_accelerated"
    )
    torch.testing.assert_close(acc_rho, base_rho, rtol=0.0, atol=0.0)
    torch.testing.assert_close(acc_flux, base_flux, rtol=0.0, atol=0.0)
    torch.testing.assert_close(acc_res, base_res, rtol=0.0, atol=0.0)


def test_cpu_accelerated_skips_plateau_and_is_bitwise_equivalent():
    alpha, k, lengths, beta = _stiff_case([128], 22)
    base_rho, base_flux, _, base_diag = solve_kinetic_mean_field_batch(
        alpha, k, lengths, beta, return_diagnostics=True
    )
    acc_rho, acc_flux, acc_res, acc_diag = solve_kinetic_mean_field_batch(
        alpha, k, lengths, beta, return_diagnostics=True, forward_solver="cpu_accelerated"
    )
    torch.testing.assert_close(acc_rho, base_rho, rtol=0.0, atol=0.0)
    torch.testing.assert_close(acc_flux, base_flux, rtol=0.0, atol=0.0)
    assert float(acc_res.abs().max()) <= 1e-10
    assert int(acc_diag["forward_linear_solve_count"][0]) < int(
        base_diag["forward_linear_solve_count"][0]
    )


def test_cpu_accelerated_requires_no_cuda_and_keeps_gradients():
    alpha, k, lengths, beta = _mixed_case([17, 3], seed=931)
    ga = alpha.clone().requires_grad_(True)
    gk = k.clone().requires_grad_(True)
    gb = beta.clone().requires_grad_(True)
    rho, flux, res = solve_kinetic_mean_field_batch(
        ga, gk, lengths, gb, forward_solver="cpu_accelerated"
    )
    assert rho.device.type == "cpu"
    assert float(res.abs().max()) <= 1e-10
    gradients = torch.autograd.grad(rho.sum() + flux.sum(), (ga, gk, gb))
    assert all(bool(torch.isfinite(g).all()) for g in gradients)
    ca = alpha.clone().requires_grad_(True)
    ck = k.clone().requires_grad_(True)
    cb = beta.clone().requires_grad_(True)
    crho, cflux, _ = solve_kinetic_mean_field_batch(ca, ck, lengths, cb)
    cgrads = torch.autograd.grad(crho.sum() + cflux.sum(), (ca, ck, cb))
    for g, cg in zip(gradients, cgrads):
        torch.testing.assert_close(g, cg, rtol=1e-9, atol=1e-11)


def test_cpu_accelerated_nonconvergence_is_fail_closed(monkeypatch):
    monkeypatch.setattr(
        kinetic_mean_field,
        "solve_ivp",
        lambda *args, **kwargs: type(
            "FailedIntegration",
            (),
            {"success": False, "message": "did not converge", "y": np.zeros((4, 1))},
        )(),
    )
    with pytest.raises(RuntimeError, match="batch sample 0.*did not converge"):
        solve_kinetic_mean_field_batch(
            [1.3], [[0.8, 1.7, 1.1]], [4], [0.9],
            maxfev=1, forward_solver="cpu_accelerated",
        )
