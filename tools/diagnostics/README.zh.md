# Tools Diagnostics 说明

`tools/diagnostics/` 收录基于 `WorldBatchRuntime` / `WorldBatchVecEnv` / `CooperativeWorldBatchVecEnv` 的现行基准测试、空战/电子战脚本演示、轨迹导出与训练故障定位工具。

## 基准测试

- [benchmark.py](benchmark.py) — 统一单家族基准入口（`--family ...`）。
- [benchmarks/](benchmarks/) — 现行基准实现（`spatial_query`、`scenario_compiler`、`mission_runtime`、`world_batch_vec_env`、`world_batch_thread_matrix`、`policy_observation_bridge`、`air_combat_post_launch_assessment`、`interaction_broadphase`）。
- [hmoe_head_bank_benchmark.py](hmoe_head_bank_benchmark.py) / [leader_perf_probe.py](leader_perf_probe.py) — HMoE 与长机吞吐探针。

## 演示与定位探针

- `air_combat_scripted_demo.py`、`air_ew_scripted_demo.py`、`air_combat_ew_scripted_demo.py`、`air_cooperative_*_scripted_demo.py` — 空战与电子战脚本演示。
- `air_ew_seed_matrix.py`、`air_ew_terminal_acceptance.py` — 电子战种子矩阵与终端验收探针。
- `air_combat_weapon_employment_process_probe.py` — 空战武器运用过程追踪探针。
- `fire_timing_fault_localization_probe.py` / `event_credit_head_probe.py` — 开火时机与首事件信用头故障定位工具。
- [terrain_elevation_preview.py](terrain_elevation_preview.py) — 从[固定的 World 资源](../../docs/systems/environment/world_resource_bundles.zh.md)读取原生高程区域，输出只读 SVG；不改写已有文件。
- `diagnose_cooperative_trajectory.py` / `flight_trajectory_diagnostics.py` — 协同/飞行轨迹回放与导出。
- `trace_training_nonfinite_source.py` — 协同训练 NaN/Inf 追踪器。
- `calibration_admission_audit.py`、`launch_decision_learned_firing_matrix.py`、`statistical_trends.py` — 毁伤与发射决策校验辅助工具。
- `arma_proxy_backend_stub.py` — Arma 桥接协议最小 TCP 桩。

### 统计趋势报告

`statistical_trends.py` 输出 `statistical_trends.v2` 仿真汇总，包含显式分母与 Wilson 区间；统计计算和证据权限边界保持不变。独立使用：

```bash
python tools/diagnostics/statistical_trends.py --rows_json chain_rows.json --json_out trends.json --group_by miss_distance_bucket,break_mode --confidence_level 0.95
```

武器运用过程探针使用 `--statistical_trends_report_json_out`、`--statistical_trends_group_by` 和 `--statistical_trends_confidence_level`。其 payload 包含 `statistical_trends`，请求单独报告时还包含 `statistical_trends_report_json_out`。这是直接破坏式迁移：调用方与产物读取方应一起更新；旧模块、参数和 payload 字段均不保留。

可选 GPU 原生探针位于 [src/tools/experimental/gpu_probes/](../../src/tools/experimental/gpu_probes/README.zh.md)，均以 `EXCLUDE_FROM_ALL` 排除在默认构建之外。使用 CUDA 时显式开启 `-DEF_ENABLE_CUDA_EXPERIMENTS=ON`，再按需构建 `ef_gpu_*_probe` target。`interaction_broadphase` 基准默认查找 `build-gpu/ef_gpu_interaction_broadphase_probe`（Windows 带 `.exe`），其他构建位置可用 `--probe` 指定。上述 README 说明七个探针各自的手工用途。
