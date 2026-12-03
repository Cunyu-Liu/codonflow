"""Real-CUDA forward/backward independent controls for the cpu_accelerated opt-in."""
import numpy as np
import pytest
import torch

from codonflow.models.kinetic_mean_field import solve_kinetic_mean_field_batch
from tests.test_kinetic_mean_field_fastforward import _mixed_case, _stiff_case


@pytest.mark.skipif(not torch.cuda.is_available(), reason="CUDA is not available")
def test_cpu_accelerated_cuda_benign_states_bitwise_match_default():
    device = torch.device("cuda")
    alpha, k, lengths, beta = _mixed_case([4, 1, 3, 2, 17], seed=913)
    base_rho, base_flux, base_res = solve_kinetic_mean_field_batch(alpha, k, lengths, beta)
    rho, flux, res, diagnostics = solve_kinetic_mean_field_batch(
        alpha.to(device), k.to(device), lengths.to(device), beta.to(device),
        return_diagnostics=True, forward_solver="cpu_accelerated",
    )
    torch.testing.assert_close(rho.cpu(), base_rho, rtol=0.0, atol=0.0)
    torch.testing.assert_close(flux.cpu(), base_flux, rtol=0.0, atol=0.0)
    torch.testing.assert_close(res.cpu(), base_res, rtol=0.0, atol=0.0)
    assert rho.device.type == "cuda" and flux.device.type == "cuda"
    assert float(res.abs().max()) <= 1e-10


@pytest.mark.skipif(not torch.cuda.is_available(), reason="CUDA is not available")
def test_cpu_accelerated_real_cuda_backward_matches_cpu_and_central_differences():
    device = torch.device("cuda")
    alpha, k, lengths, beta = _mixed_case([4, 3, 2], seed=919)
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
    rho, flux, _, diagnostics = solve_kinetic_mean_field_batch(
        ga, gk, lengths.to(device), gb, return_diagnostics=True, forward_solver="cpu_accelerated",
    )
    cuda_gradients = torch.autograd.grad(
        (rho_weights.to(device) * rho).sum() + (flux_weights.to(device) * flux).sum(),
        (ga, gk, gb),
    )
    for cuda_gradient, cpu_gradient in zip(cuda_gradients, cpu_gradients):
        assert cuda_gradient.device.type == "cuda"
        assert bool(torch.isfinite(cuda_gradient).all())
        torch.testing.assert_close(cuda_gradient.cpu(), cpu_gradient, rtol=1e-9, atol=1e-11)
    assert bool((diagnostics["backward_recovery_residual"] <= 1e-10).all())

    epsilon = 1e-5
    numeric_alpha, numeric_beta = [], []
    numeric_k = np.zeros_like(k.numpy())
    with torch.no_grad():
        for index in range(alpha.numel()):
            plus, minus = alpha.clone(), alpha.clone()
            plus[index] += epsilon
            minus[index] -= epsilon
            numeric_alpha.append(float(
                (objective(plus, k, beta, "cpu") - objective(minus, k, beta, "cpu")) / (2 * epsilon)
            ))
            plus, minus = beta.clone(), beta.clone()
            plus[index] += epsilon
            minus[index] -= epsilon
            numeric_beta.append(float(
                (objective(alpha, k, plus, "cpu") - objective(alpha, k, minus, "cpu")) / (2 * epsilon)
            ))
            for internal in range(int(lengths[index]) - 1):
                plus, minus = k.clone(), k.clone()
                plus[index, internal] += epsilon
                minus[index, internal] -= epsilon
                numeric_k[index, internal] = float(
                    (objective(alpha, plus, beta, "cpu") - objective(alpha, minus, beta, "cpu"))
                    / (2 * epsilon)
                )
    np.testing.assert_allclose(cuda_gradients[0].cpu().numpy(), numeric_alpha, rtol=1e-6, atol=1e-8)
    np.testing.assert_allclose(cuda_gradients[1].cpu().numpy(), numeric_k, rtol=1e-6, atol=1e-8)
    np.testing.assert_allclose(cuda_gradients[2].cpu().numpy(), numeric_beta, rtol=1e-6, atol=1e-8)


@pytest.mark.skipif(not torch.cuda.is_available(), reason="CUDA is not available")
def test_cpu_accelerated_cuda_stiff_plateau_keeps_gate_and_gradients():
    device = torch.device("cuda")
    alpha, k, lengths, beta = _stiff_case([128], 22)
    base_rho, base_flux, base_res = solve_kinetic_mean_field_batch(alpha, k, lengths, beta)
    ga = alpha.to(device).requires_grad_(True)
    gk = k.to(device).requires_grad_(True)
    gb = beta.to(device).requires_grad_(True)
    rho, flux, res, diagnostics = solve_kinetic_mean_field_batch(
        ga, gk, lengths.to(device), gb, return_diagnostics=True, forward_solver="cpu_accelerated",
    )
    assert float(res.abs().max()) <= 1e-10
    assert float((rho.detach().cpu() - base_rho).abs().max()) <= 1e-12
    assert float((flux.detach().cpu() - base_flux).abs().max()) <= 1e-12
    weights = torch.linspace(-0.3, 0.5, 128, dtype=torch.float64)
    gradients = torch.autograd.grad((weights.to(device) * rho).sum() + flux.sum(), (ga, gk, gb))
    ca = alpha.clone().requires_grad_(True)
    ck = k.clone().requires_grad_(True)
    cb = beta.clone().requires_grad_(True)
    crho, cflux, _ = solve_kinetic_mean_field_batch(ca, ck, lengths, cb)
    cpu_gradients = torch.autograd.grad((weights * crho).sum() + cflux.sum(), (ca, ck, cb))
    for gradient, cpu_gradient in zip(gradients, cpu_gradients):
        assert bool(torch.isfinite(gradient).all())
        torch.testing.assert_close(gradient.cpu(), cpu_gradient, rtol=1e-8, atol=1e-10)
    assert bool((diagnostics["backward_recovery_residual"] <= 1e-10).all())


@pytest.mark.skipif(not torch.cuda.is_available(), reason="CUDA is not available")
def test_cpu_accelerated_production_kinetic_training_step_on_real_cuda():
    from pathlib import Path

    from scripts import a10_03_e2_kinetic as kinetic

    device = torch.device("cuda:0")
    protocol = kinetic.load_protocol(
        Path(__file__).parents[1] / "configs" / "a10_03_e2_kinetic_protocol_v1.json"
    )
    length = 96
    positions = np.arange(length)
    codons = (positions * 3) % len(kinetic.CODONS)
    density = 1.0 + (positions * 5 % 11)
    record = kinetic.Transcript(
        index=0, transcript_id="cpu_accelerated_cuda_step", codons=codons,
        counts=density.copy(), density=density,
        mask=(positions >= 5) & (positions < length - 4),
        coverage=1.0, positive_mean=float(density.mean()),
    )
    model = kinetic._new_model(device, 1234, "kinetic")
    packed = kinetic._pack([record], device)
    output = kinetic.forward_arm(model, "kinetic", packed, protocol["model"])
    assert output["rho"].device.type == "cuda"
    assert float(output["residual"][0, : length + 1].abs().max()) <= 1e-10
    loss = kinetic._transcript_losses(output, packed).mean()
    loss.backward()
    torch.cuda.synchronize(device)
    for parameter in model.parameters():
        assert parameter.grad is not None and parameter.grad.device.type == "cuda"
        assert bool(torch.isfinite(parameter.grad).all())
