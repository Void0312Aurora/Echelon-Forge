# Tools Diagnostics README

`tools/diagnostics/` hosts maintained benchmarks, scripted air/EW demos, trajectory diagnostics, and focused training-fault probes built on `WorldBatchRuntime` / `WorldBatchVecEnv` / `CooperativeWorldBatchVecEnv`.

## Benchmarks

- [benchmark.py](benchmark.py) — Primary unified benchmark CLI (`--family ...`).
- [benchmarks/](benchmarks/) — Maintained benchmark families (`spatial_query`, `scenario_compiler`, `mission_runtime`, `world_batch_vec_env`, `world_batch_thread_matrix`, `policy_observation_bridge`, `air_combat_post_launch_assessment`, `interaction_broadphase`).
- [hmoe_head_bank_benchmark.py](hmoe_head_bank_benchmark.py) / [leader_perf_probe.py](leader_perf_probe.py) — HMoE and leader-layer throughput probes.

## Demos & Focused Probes

- `air_combat_scripted_demo.py`, `air_ew_scripted_demo.py`, `air_combat_ew_scripted_demo.py`, `air_cooperative_*_scripted_demo.py` — Scripted air combat & EW demos.
- `air_ew_seed_matrix.py`, `air_ew_terminal_acceptance.py` — Air EW matrix & terminal acceptance probes.
- `air_combat_weapon_employment_process_probe.py` — Batch=1 air-combat weapon-employment debug trace probe.
- `fire_timing_fault_localization_probe.py` / `event_credit_head_probe.py` — Unified fire-timing and first-event credit-head fault-localization probes.
- `diagnose_cooperative_trajectory.py` / `flight_trajectory_diagnostics.py` — Trajectory replay/PNG/JSON diagnostics.
- `trace_training_nonfinite_source.py` — Cooperative training NaN/Inf tracer.
- `calibration_admission_audit.py`, `launch_decision_learned_firing_matrix.py`, `mlf9_statistical_trends.py` — Maintained lethality/calibration audit helpers.
- `arma_proxy_backend_stub.py` — Minimal local TCP stub for the Arma bridge protocol.

## Examples

```bash
source tools/maintenance/cmo_env.sh
cmo_python tools/diagnostics/benchmark.py --family world_batch_vec_env --n-envs 8 --steps 128
```

Optional GPU native probes live under [src/tools/experimental/gpu_probes/](../../src/tools/experimental/gpu_probes/README.md) and are excluded from default builds (`EXCLUDE_FROM_ALL`). Configure with `EF_ENABLE_CUDA_EXPERIMENTS=ON` to exercise CUDA and build the desired `ef_gpu_*_probe` target explicitly. The `interaction_broadphase` benchmark defaults to `build-gpu/ef_gpu_interaction_broadphase_probe` (`.exe` on Windows); use `--probe` for another build location. The linked README describes the standalone manual workflows for all seven probes.
