# Echelon Forge

Language: English (`README.md`) | [简体中文](README.zh.md)

Echelon Forge is a multi-domain C++ ECS simulation platform (`flecs`) with a typed `RuntimeFacade`, `nanobind` Python bindings (`ef_py`), scenario compilation, and an optional RL / policy research layer.

## Core Capabilities

- **Authoritative CPU ECS Engine (`src/core/`, `src/systems/`, `src/models/`, `src/content/`):** Fixed-step deterministic C++ runtime (`SimulationKernel`, `WorldBatchRuntime`), pure world/scenario state serialization (`native_world_state_codec`), aerodynamics/flight control, radar/RWR/EW, passive sonar, weapon guidance & lethality, damage/control-surface coupling.
- **Typed Facade & Python Bindings (`src/runtime/facade/`, `src/interfaces/python/`):** `RuntimeFacade` exposed via `ef_py`, serving both direct no-RL simulation (`facade_batch`) and vectorized RL environments (`WorldBatchVecEnv`, `CooperativeWorldBatchVecEnv`).
- **Multi-Domain Scenarios & Databases (`scenarios/`, `examples/config/`):**
  - **Air / Execution & Air Combat:** Deepest end-to-end runtime and training line (takeoff, cruise, landing, cooperative flight, BVR/WVR air combat, EW terminal acceptance, selectable checkpoint consumer).
  - **Naval / CSG:** Carrier Strike Group S0/S1 composition (Ford CVN-78 / Fujian Type-003, escorts, Virginia/093B SSNs, embarked air tokens), N4 pre-fire screen/ROE/contact-report gate, deterministic CSG replay contracts, Naval Policy parity proof.
  - **Ground:** Native infantry movement, Arnis metric terrain export & sampling, tracked-hostile rifle fire & progressive damage contracts, static ground tasking.
- **Verification & Tooling (`tests/`, `tools/`):** Five CI lanes (`fast`, `qualification`, `release`, `nightly`, `research`), JSON contract runners, focused structural architecture guards, benchmarks, and web replay visualization (`examples/viz/`).

For honest domain-by-domain maturity and next engineering milestones, see **[docs/domains/status_and_roadmap.md](docs/domains/status_and_roadmap.md)**.

## Architecture at a Glance

Simulation truth and policy learning stay strictly separated and meet at the same native `RuntimeFacade` boundary:

```text
Direct simulation (no RL dependencies required)
  scenario JSON -> python/scenario -> facade_batch -> ef_py -> RuntimeFacade -> ef_core (CPU ECS)

RL / policy experiments (optional consumer)
  scenario + train_config -> WorldBatchVecEnv / CooperativeWorldBatchVecEnv -> ef_py -> RuntimeFacade -> ef_core
```

Native C++ dependencies flow strictly downward (`interfaces/python -> runtime/facade -> core/{mission,engine} -> systems -> {models, components, content}`). Opt-in GPU kernels live under `src/gpu/` behind `-DEF_ENABLE_CUDA_EXPERIMENTS=ON` and never replace canonical CPU world truth.

Read the full one-page architecture reference in **[docs/architecture/overview.md](docs/architecture/overview.md)**.

## Quick Start: Build & Smoke Test

Always work inside the repository virtual environment (`.venv`).

### Linux / macOS

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install pytest numpy ruff

cmake -S . -B build-workshop -G Ninja -DCMAKE_BUILD_TYPE=Release \
  -U 'Python*' \
  -DPython_EXECUTABLE="$(pwd)/.venv/bin/python" \
  -DPython_FIND_VIRTUALENV=ONLY
cmake --build build-workshop --target ef_core ef_py ef_test -j$(nproc)
ctest --test-dir build-workshop -R ef_test_all --output-on-failure

source tools/maintenance/cmo_env.sh
cmo_env_validate
cmo_python tools/runners/run_pytest_suite.py --suite tests/smoke/ci_smoke_suite.json
cmo_python tools/runners/run_scenario_contract.py --suite tests/smoke/ci_contract_suite.json
```

### Windows (PowerShell)

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip pytest numpy ruff

cmake -S . -B build-local-win -G Ninja -DCMAKE_BUILD_TYPE=Release
cmake --build build-local-win --target ef_core ef_py ef_test -j4
ctest --test-dir build-local-win -L qualification --output-on-failure

$env:CMO_BUILD_DIR = (Resolve-Path build-local-win).Path
.\tools\maintenance\cmo_env.ps1 validate
.\tools\maintenance\cmo_env.ps1 python tools\runners\run_pytest_suite.py --suite tests\smoke\ci_smoke_suite.json
.\tools\maintenance\cmo_env.ps1 python tools\runners\run_scenario_contract.py --suite tests\smoke\ci_contract_suite.json
```

Optional dependency groups in `pyproject.toml`: `.[test]`, `.[rl]` (Gymnasium, Stable-Baselines3, PyTorch), `.[train]` (+ TensorBoard), `.[world-model]`, `.[dev]`.

> **Naming note:** `Echelon Forge` is the project name, `EchelonForge` is the CMake project ID, and `cmo` is the legacy Python distribution/helper prefix (`cmo_env.sh`, `CMO_BUILD_DIR`) kept for tooling compatibility.

## Common Workflows

### No-RL Air Simulation Demo

```bash
source tools/maintenance/cmo_env.sh
cmo_python python/simulation/air/demo.py
```

### RL Training & Policy Evaluation

```bash
source tools/maintenance/cmo_env.sh
cmo_env_validate_rl

cmo_python train.py \
  --scenario scenarios/combined/takeoff_to_landing_c2_task_only_train_v1.json \
  --train_config examples/config/training/frozen/leader_task_only_retrain_smoke_v1.json \
  --run_name local_smoke \
  --output_base /tmp/cmo_smoke

cmo_python tools/eval/policy_execution_eval.py \
  --mode single \
  --scenario scenarios/combined/takeoff_to_landing_continuous_eval_v1.json \
  --train_config examples/config/training/frozen/execution/p5_continuous_retrain_v1.json \
  --model path/to/model.zip \
  --episodes 8
```

### Benchmarks, CSG Replay & Architecture Guards

```bash
cmo_python tools/diagnostics/benchmark.py --family world_batch_vec_env --n-envs 8 --steps 128
cmo_python tools/runners/run_pytest_suite.py --suite tests/suites/architecture_guard_suite.json
cmo_python tools/runners/audit_ci_lanes.py
cmo_python tools/runners/audit_test_authority.py
```

## Repository Map

- [src/](src/README.md) — C++ ECS kernel, mission runtime, `RuntimeFacade`, `ef_py` bindings, opt-in CUDA helpers.
- [python/](python/README.md) — Scenario compiler/runtime, simulation backend, neutral tasking contracts, RL vec-envs, training/experiment utilities.
- [gym_envs/](gym_envs/README.md) — G4 `observation_view`, `scenario_loader`, leader/execution wrappers.
- [scenarios/](scenarios/README.md) — Maintained scenario definitions (`takeoff`, `cruise`, `landing`, `combined`, `air_combat`, `naval`, `ground`).
- [examples/](examples/README.md) — Active/frozen training configs, unit/weapon/sensor databases, web visualization (`examples/viz/`).
- [tests/](tests/README.md) — Native/Python smoke suites, JSON contract specs, focused architecture guards.
- [tools/](tools/README.md) — Evaluators (`eval/`), benchmarks & demos (`diagnostics/`), suite/contract runners (`runners/`), Arnis terrain tooling (`environment/`), env helpers (`maintenance/`).
- [docs/](docs/README.md) — Living architecture overview, domain roadmap, CI/testing guide, technical standards & ADRs.

## Living Documentation

- **[Architecture Overview](docs/architecture/overview.md)**
- **[Domain Maturity & Roadmap](docs/domains/status_and_roadmap.md)**
- **[Testing & CI Guide](docs/engineering/testing_and_ci.md)**
- **[Architecture Standards & ADRs](docs/architecture/standards/README.md)**
- **[Documentation Index](docs/README.md)**

## License & Contributing

Licensed under the [Apache License 2.0](LICENSE). See [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) for third-party licenses and [CONTRIBUTING.md](CONTRIBUTING.md) for contribution guidelines.
