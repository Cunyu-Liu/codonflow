# A10-03/E2 v17 cpu_accelerated 生产整合交接（2026-12-03）

> **2026-12-03 晚后续更新（本交接的 Launch 阻塞状态已被覆盖，历史正文不追改）**：owner 裁决采用本整合版（方案 A）；并发 capture-v17（方案 B，producer `2090239`）已于 18:29:03+08:00 主动停止（身份复核后单次 SIGTERM worker `2090291`，executor fail-closed，wall 2193.1676 s，exit 1，0 新完成 shard，closeout SHA `711a3e78…`，主动停止而非科学失败）。整合版已于 18:29:36+08:00 真实 CUDA 启动：producer `2096367`、launcher `2096366`、`--max-workers 12` 仅为上限、冻结 quotas 下实际 5 spawn workers，`CUDA_LAUNCH_BLOCKING=1` 经 `/proc` 环境核实，预期 17 hits/10 misses；原阻断 manifest 按字节归档为 `kinetic_development_v17_cpu_accelerated.launch_blocked_v1.json`（SHA `4af2926e…`），新 manifest SHA `d112866b…`。测试口径纠偏：上文“37 例全过”不准确——定向 v1 曾 1 failed/26 passed（tampering 测试，提交前修复、原日志保留），本轮审计测试文件新鲜复跑 7 passed（3.10 s）；全量 4 failed 均为共享 GPU CUDA OOM，失败保留、不写成全绿。kinetic 加速臂稳态尾差（5.55e-16）非逐位，不得写成逐位等价；E2/H2/G1 未完成、未裁决且未通过。最终裁决、复用审计证据与启动快照的权威登记见 `HANDOFF_A10_03_E2_RECOVERY_20261125.md` 第 14 节。

## 状态
- 整合 commit：`76a59590`（已 push `origin/a8-rk`，rebase 于 docs `37238b6c` 之上）。
- Release worktree：`/home/codonflow-a10-e2-v17`（detached @ `76a59590`，clean）。
- 科学 protocol/Gate/统计/`1e-10` 验收门：**不变**。默认 `forward_solver="cpu"` 路径逐位不变。
- E2/H2/G1：未完成、未裁决、未通过；本交接不宣称 H2/G1。

## 整合内容（scoped，6 文件）
- `src/codonflow/models/kinetic_mean_field.py`：`solve_kinetic_mean_field_batch` 增加 opt-in `forward_solver`（`cpu` 默认逐位不变 / `cpu_accelerated` 严格 CPU 解+停滞早停 / `cuda_batched` 批量 CUDA+严格 CPU 回退）。方程、物理边界、隐式梯度、fail-closed、`1e-10` 门全不变。
- `scripts/a10_03_e2_kinetic.py`：生产 kinetic `forward_arm` 调用点显式 `forward_solver="cpu_accelerated"`（唯一一行改动，位于 independent/position 早返回之后的 kinetic 分支）。
- `scripts/a10_03_e2_v17_baseline_cache_audit.py`：严格 baseline-cache 复用审计。
- 测试：`tests/test_kinetic_mean_field_fastforward.py`、`tests/test_kinetic_mean_field_cpu_accelerated_cuda.py`、`tests/test_a10_03_e2_v17_baseline_cache_audit.py`。

## baseline cache 复用审计（PASS，reuse authorized）
- 产物：`/teams/HoulabData_1788502323/liucunyu/codonflow1031/a10/e2/kinetic_v17_release_integration_v1/baseline_cache_audit_v1/audit_manifest.json`。
- 静态 identity/diff 审计（机器校验）：protocol/banded_cuda_backend/parallel_implementation 哈希 base==release；implementation 差异恰为 kinetic 分支一行 opt-in；operator 删除行仅属 allowlist（docstring+dispatch），默认 `cpu` dispatch 保留。independent/position 仅走 `sigmoid(score)`，不调用 kinetic solver。
- 差分逐位探针：真实 Mohammad16 数据小 batch、真实 CUDA，base/release/base-repeat 的 baseline `forward_arm` 输出与多 epoch 训练态/曲线 **逐位一致**（base 8.2s / release 7.1s）。
- 环境同一性：torch 2.14.1+cu132 / numpy 2.2.6 / scipy 1.15.3 / triton 3.8.0，dist-info 安装于 2026-10-23，早于 v15 生产（2026-11-27）。
- 17 个迁移 baseline shards：file SHA256 + 旧 identity（==base）+ spec 严格校验后，按 release identity 重绑定；`load_shard` 验证**未放宽**；重绑定后 science SHA256 全部保持。
- 重绑定 cache：`/teams/.../a10/e2/kinetic_development_v17_cpu_accelerated_shard_cache/`（17 npz）。
- 缺失 baseline：`seed_02_outer_01_position`（v17 将作为 miss 从头计算）。预期 v17：**17 hits / 10 misses**（9 kinetic + 1 position）。

## 验证
- 定向：fastforward+新 CUDA+审计测试 37 例全过（`pytest_directed_v17_v1.log`、`pytest_new_tests_v17_v2.log`）。
- 全套件：`full_project_tests_v17_v1.log` → **986 passed, 1 skipped, 4 failed, 5 subtests passed**。
- 4 例失败均为多 worker CUDA `cuDevicePrimaryCtxRetain` OOM（显存竞争，非代码缺陷）：`test_spawn_1_2_4_workers_real_cuda_forward_backward_are_bitwise_equivalent`、`test_real_cuda_v13_small_producer_rebuild_three_times[0/1/2]`。CPU 版 parallel 等价+cache 复用测试通过；parallel 实现文件逐位未改；cpu_accelerated 为逐样本确定性 CPU 解，worker 数无关。待显存释放后补跑这 4 例。

## Launch 阻塞（GPU 显存竞争）
- 整合版 v17 launcher：`/teams/.../kinetic_v17_release_integration_v1/launch_v17_cpu_accelerated.py`（含显存预检，`--min-free-mib 5000`）。
- 预检 manifest：`/teams/.../a10/e2/kinetic_development_v17_cpu_accelerated.launch_manifest.json` → `launch_blocked_insufficient_gpu_memory`（free 1059 MiB < 5000）。
- 目标 output-dir：`/teams/.../a10/e2/kinetic_development_v17_cpu_accelerated`；cache：`kinetic_development_v17_cpu_accelerated_shard_cache`；12 workers，kinetic-first，cuda:0。
- 阻塞原因：GPU 32607 MiB 几乎占满——
  - 并发 capture-v17（**非本会话启动**，无 cpu_accelerated）：producer pid 2090239 / launcher 2090237，head 63b54aae，9 workers，output `kinetic_development_v17`，占 ~4.6 GB；不触碰。
  - 用户外部训练（不触碰）：pid 2055555 rna-sc-p2 9490 MiB；pid 2090970 RiNALMo-650M 13764 MiB；pid 2090026 p2_17 3134 MiB。
- 建议：由 owner/parent 裁决是否停止无加速的并发 capture-v17 以释放 ~4.6 GB；之后运行上述 launcher 即可启动整合版 v17（17 hits 就绪）。本会话未盲目 OOM 启动、未重启、未触碰外部进程。

## 复跑命令（显存充足时）
```
cd /home/codonflow-a10-e2-v17
/root/miniconda3/envs/codonflow/bin/python   /teams/HoulabData_1788502323/liucunyu/codonflow1031/a10/e2/kinetic_v17_release_integration_v1/launch_v17_cpu_accelerated.py   --worktree /home/codonflow-a10-e2-v17   --output-dir /teams/HoulabData_1788502323/liucunyu/codonflow1031/a10/e2/kinetic_development_v17_cpu_accelerated   --cache-dir /teams/HoulabData_1788502323/liucunyu/codonflow1031/a10/e2/kinetic_development_v17_cpu_accelerated_shard_cache   --raw /teams/HoulabData_1788502323/liucunyu/codonflow1031/rk03/raw/ribomimo/Mohammad16.txt   --protocol configs/a10_03_e2_kinetic_protocol_v1.json --device cuda:0 --max-workers 12 --min-free-mib 5000 --commit 76a59590
```
