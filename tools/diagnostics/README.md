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
- [terrain_elevation_preview.py](terrain_elevation_preview.py) — Read native elevation regions from a [pinned World selection](../../docs/systems/environment/world_resource_bundles.md) and render a new diagnostic SVG without overwriting files.
- `diagnose_cooperative_trajectory.py` / `flight_trajectory_diagnostics.py` — Trajectory replay/PNG/JSON diagnostics.
- `trace_training_nonfinite_source.py` — Cooperative training NaN/Inf tracer.
- `calibration_admission_audit.py`, `launch_decision_learned_firing_matrix.py`, `statistical_trends.py` — Maintained lethality/calibration audit helpers.
- `arma_proxy_backend_stub.py` — Minimal local TCP stub for the Arma bridge protocol.

The combat and cooperative-combat demos (including their EW variants) resolve
weapon stations through their executing `runtime_facade`'s
`resolve_default_loadout_station`. The native factory owns interpretation for
both legacy database loading and retained selected catalogs; the query does not
admit a broader strict F-16/RCS catalog. A station is authored configuration, not
live ammunition or permission to release. Offline `python.content.unit_loadout`
readers retain their independent explicit-root contract.

### Statistical trend reports

`statistical_trends.py` emits `statistical_trends.v2` simulation summaries with explicit denominators and Wilson intervals; statistical calculations and authority boundaries are unchanged. Standalone usage:

```bash
python tools/diagnostics/statistical_trends.py --rows_json chain_rows.json --json_out trends.json --group_by miss_distance_bucket,break_mode --confidence_level 0.95
```

The weapon-employment process probe accepts `--statistical_trends_report_json_out`, `--statistical_trends_group_by`, and `--statistical_trends_confidence_level`. Its payload contains `statistical_trends` and, when a separate report is requested, `statistical_trends_report_json_out`. This is a direct breaking migration: update callers and artifact readers together; no legacy module, flags, or payload fields are retained.

## Examples

```bash
source tools/maintenance/cmo_env.sh
cmo_python tools/diagnostics/benchmark.py --family world_batch_vec_env --n-envs 8 --steps 128
```

Optional GPU native probes live under [src/tools/experimental/gpu_probes/](../../src/tools/experimental/gpu_probes/README.md) and are excluded from default builds (`EXCLUDE_FROM_ALL`). Configure with `EF_ENABLE_CUDA_EXPERIMENTS=ON` to exercise CUDA and build the desired `ef_gpu_*_probe` target explicitly. The `interaction_broadphase` benchmark defaults to `build-gpu/ef_gpu_interaction_broadphase_probe` (`.exe` on Windows); use `--probe` for another build location. The linked README describes the standalone manual workflows for all seven probes.
