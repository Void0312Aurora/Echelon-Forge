# Echelon Forge

Language: English (`README.md`) | [简体中文](README.zh.md)

Echelon Forge is a multi-domain C++ ECS simulation platform (`flecs`) with a typed `RuntimeFacade`, `nanobind` Python bindings (`ef_py`), scenario compilation, and an optional RL / policy research layer.

## Core Capabilities

- **Authoritative CPU ECS Engine (`src/core/`, `src/systems/`, `src/models/`, `src/content/`):** Fixed-step deterministic C++ runtime (`SimulationKernel`, `WorldBatchRuntime`), pure world/scenario state serialization (`native_world_state_codec`), aerodynamics/flight control, radar/RWR/EW, passive sonar, weapon guidance & lethality, damage/control-surface coupling.
- **Typed Facade & Python Bindings (`src/runtime/facade/`, `src/interfaces/python/`):** `RuntimeFacade` exposed via `ef_py`, serving both direct no-RL simulation (`facade_batch`) and vectorized RL environments (`WorldBatchVecEnv`, `CooperativeWorldBatchVecEnv`).
- **Multi-Domain Scenarios & Databases (`scenarios/`, `examples/config/`):**
  - **Air / Execution & Air Combat:** Deepest end-to-end runtime and training line (takeoff, cruise, landing, cooperative flight, BVR/WVR air combat, EW terminal acceptance, selectable checkpoint consumer).
  - **Naval / CSG:** Carrier Strike Group S0/S1 composition (Ford CVN-78 / Fujian Type-003, escorts, Virginia/093B SSNs, embarked air tokens), N4 pre-fire screen/ROE/contact-report gate, deterministic CSG replay contracts, Naval Policy parity proof.
  - **Ground:** Native infantry movement, retained historical Arnis fixture sampling, tracked-hostile rifle fire & progressive damage contracts, static ground tasking.
- **Runtime composition values:** [Stdlib Runtime producer and contract owners](python/simulation/composition/README.md), with a [single artifact graph CLI](tools/maintenance/README.md) and independent native admission.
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

## Quick Start: Build & Test

Run from the repository root with CMake, a C++20 toolchain, and the repository
virtual environment (`.venv`). These commands build the source bindings and run
the aggregate native test; they are not the complete CI or Windows Qualification
lane. See the [Testing & CI Guide](docs/guides/engineering/testing_and_ci.md) for full
target lists, Python smoke/contracts, source-only checks, and coverage.

### Linux / macOS

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements/test.txt -c requirements/constraints-smoke.txt

cmake -S . -B build-workshop -G Ninja -DCMAKE_BUILD_TYPE=Release \
  -U 'Python*' \
  -DPython_EXECUTABLE="$(pwd)/.venv/bin/python" \
  -DPython_FIND_VIRTUALENV=ONLY
cmake --build build-workshop --target ef_py ef_test --parallel 2
ctest --test-dir build-workshop -R '^ef_test_all$' --output-on-failure --no-tests=error
```

### Windows (PowerShell)

Use an x64 MSVC Developer PowerShell with Visual Studio 2022 / Build Tools,
the Desktop development with C++ workload, Windows SDK, and CMake installed.

```powershell
py -3.12 -m venv .venv
$python = (Resolve-Path .venv\Scripts\python.exe).Path
& $python -m pip install -r requirements/test.txt -c requirements/constraints-smoke.txt

cmake -S . -B build-local-win -G "Visual Studio 17 2022" -A x64 `
  -DBUILD_TESTING=ON "-DPython_EXECUTABLE=$python" -DPython_FIND_VIRTUALENV=ONLY `
  "-DCMAKE_POLICY_VERSION_MINIMUM=3.5"
cmake --build build-local-win --config Release --target ef_py ef_test --parallel 2
ctest --test-dir build-local-win -C Release -R '^ef_test_all$' --output-on-failure --no-tests=error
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

Install the training dependencies (including TensorBoard) described in
[requirements](requirements/README.md) first; `cmo_env_validate_rl` alone does not
validate every training extra. The frozen leader example below requires its
configured execution-policy checkpoint, which is not shipped in this repository.
Supply that artifact before running; this is not a self-contained smoke test.
Evaluation likewise requires a model at the explicit `--model` path.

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
cmo_python -m pytest tests/architecture/information_state -q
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
- **[Testing & CI Guide](docs/guides/engineering/testing_and_ci.md)**
- **[Code Navigation by Developer Task](docs/reference/architecture/code_navigation.md)**
- **[Specialized Simulation Contracts & Proposals](docs/architecture/standards/README.md)**
- **[Documentation Index](docs/README.md)**

## License & Contributing

Licensed under the [Apache License 2.0](LICENSE). See [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) for third-party licenses and [CONTRIBUTING.md](CONTRIBUTING.md) for contribution guidelines.
