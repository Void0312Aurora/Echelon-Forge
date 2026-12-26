# Echelon Forge

Language: English (`README.md`) | [简体中文](README.zh.md)

Echelon Forge is a multi-domain C++ ECS simulation platform (`flecs`) with a typed `RuntimeFacade`, `nanobind` Python bindings (`ef_py`), scenario compilation, and an optional RL / policy research layer.

**Project status: active pre-release development.** EF can be evaluated from a
source checkout. Architecture, APIs, and data formats continue to evolve; there
is no project-wide production-readiness, cross-version API/ABI compatibility,
or support commitment. Existing [concrete compatibility obligations](CONTRIBUTING.md#compatibility-lifecycle)
remain in effect. The [Releases](https://github.com/Void0312Aurora/Echelon-Forge/releases)
page includes historical review evidence, not a general supported product release.

- **Understand EF:** [Architecture overview](docs/architecture/overview.md), [domain maturity](docs/domains/status_and_roadmap.md), and [project direction and RFCs](docs/README.md#project-direction-and-rfcs).
- **Evaluate or integrate:** [Source evaluation](#quick-start-build--test), [availability and support boundaries](docs/architecture/overview.md#5-availability-and-support-boundaries), and [change notes](CHANGELOG.md).
- **Discuss or contribute:** [Discussions](https://github.com/Void0312Aurora/Echelon-Forge/discussions) for questions and ideas; [issue forms](https://github.com/Void0312Aurora/Echelon-Forge/issues/new/choose) for defects and scoped requests. Development is [owner-led](CONTRIBUTING.md#current-collaboration-model); obtain scope confirmation before a substantial external PR. Report sensitive issues via the [security policy](SECURITY.md).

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

Use a fresh source checkout and the repository virtual environment (`.venv`).
First clone the repository and record the revision being evaluated:

```bash
git clone https://github.com/Void0312Aurora/Echelon-Forge.git
cd Echelon-Forge
git rev-parse HEAD
```

The maintained CI environments are Linux and Windows (see the
[Testing & CI Guide](docs/guides/engineering/testing_and_ci.md)); macOS and other
platforms are not qualified by those lanes. The steps below build source bindings,
run the aggregate native test, and exercise an existing empty-world batch
lifecycle through the Python facade. This is a bounded engineering evaluation,
not a complete CI lane, an installed SDK check, or a public release qualification.
A fresh build can take time: the uncached setup needs Internet access for
Git/CMake dependency retrieval and Python packages, and the aggregate native
test uses fixtures checked into the repository. The empty-world test does not
need domain data or a pretrained checkpoint. The evaluation does not require
the optional training stack (PyTorch, Stable-Baselines3, TensorBoard) or a GPU.

### Linux

Install Git, Python (CI uses 3.11) with `venv` and development headers,
CMake (minimum 3.20), Ninja and a C++20 compiler.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements/test.txt -c requirements/constraints-smoke.txt

# Optional source-only tooling check, before any native build.
python -m pytest -q tests/runners/test_suite_manifest.py

cmake -S . -B build-workshop -G Ninja -DCMAKE_BUILD_TYPE=Release \
  -U 'Python*' \
  -DPython_EXECUTABLE="$(pwd)/.venv/bin/python" \
  -DPython_FIND_VIRTUALENV=ONLY
cmake --build build-workshop --target ef_py ef_test --parallel 2
ctest --test-dir build-workshop -R '^ef_test_all$' --output-on-failure --no-tests=error

export CMO_BUILD_DIR="$PWD/build-workshop"
python -m pytest -q tests/runtime/facade/test_runtime_facade_core.py::RuntimeFacadeCoreTests::test_explicit_scenario_provider_runs_empty_native_batch_lifecycle
```

### Windows (PowerShell)

Use an x64 MSVC Developer PowerShell with Visual Studio 2022 / Build Tools,
the Desktop development with C++ workload, Windows SDK, CMake, Git and
Python 3.12 (including the `py` launcher) installed. The CI guide describes
the maintained Windows Qualification lane. This exact quick-start sequence
was independently validated end to end in a clean Windows x64 / Visual
Studio 2022 environment at commit `ce591e40` ([verification run and receipts](https://github.com/Void0312Aurora/Echelon-Forge/actions/runs/51757536754));
this is evidence for that revision, not a promise for other revisions or environments.

```powershell
py -3.12 -m venv .venv
$python = (Resolve-Path .venv\Scripts\python.exe).Path
& $python -m pip install -r requirements/test.txt -c requirements/constraints-smoke.txt

# Optional source-only tooling check, before any native build.
& $python -m pytest -q tests/runners/test_suite_manifest.py

cmake -S . -B build-local-win -G "Visual Studio 17 2022" -A x64 `
  -DBUILD_TESTING=ON "-DPython_EXECUTABLE=$python" -DPython_FIND_VIRTUALENV=ONLY `
  "-DCMAKE_POLICY_VERSION_MINIMUM=3.5"
cmake --build build-local-win --config Release --target ef_py ef_test --parallel 2
ctest --test-dir build-local-win -C Release -R '^ef_test_all$' --output-on-failure --no-tests=error

$env:CMO_BUILD_DIR = (Resolve-Path build-local-win).Path
& $python -m pytest -q tests/runtime/facade/test_runtime_facade_core.py::RuntimeFacadeCoreTests::test_explicit_scenario_provider_runs_empty_native_batch_lifecycle
```

Expected result: the optional source-only pytest selection passes, CTest runs
`ef_test_all` successfully, and the final pytest command reports `1 passed`.
The final test creates two empty worlds, resets and advances them, verifies
step counts and healthy status, and checks that resetting with the same seeds
reproduces the original state and RNG digests. It does not validate any domain
scenario or exercise the full platform. Run the commands in order and stop on
a nonzero exit status, a skipped evaluation test or a missing binding; these
are not successful evaluations.

If the binding cannot be found or imported, check that `CMO_BUILD_DIR` points to
the local build and that `ef_py` was built for the selected `.venv` interpreter.
Use the [shell helper](tools/maintenance/cmo_env.sh) or
[PowerShell helper](tools/maintenance/cmo_env.ps1) to inspect/validate the build
environment, and the [Testing & CI Guide](docs/guides/engineering/testing_and_ci.md)
for full target lists and troubleshooting. When reporting a failure, include the
Git revision, platform, Python/build-tool versions, failing command and output.

For the separate standalone C++ foundation, see [native Kernel](native/kernel/README.md);
it is not an installed SDK or an evaluation of all EF runtime capabilities.

Optional dependency groups in `pyproject.toml`: `.[test]`, `.[rl]` (Gymnasium, Stable-Baselines3, PyTorch), `.[train]` (+ TensorBoard), `.[world-model]`, `.[dev]`.

> **Naming note:** `Echelon Forge` is the project name, `EchelonForge` is the CMake project ID, and `cmo` is the legacy Python distribution/helper prefix (`cmo_env.sh`, `CMO_BUILD_DIR`) kept for tooling compatibility.

## Common Workflows

The following research/developer examples use Bash after a successful source
build, not a first-run evaluation. Windows users can invoke equivalent Python
commands through `tools/maintenance/cmo_env.ps1` (`python` subcommand); see the
[Testing & CI Guide](docs/guides/engineering/testing_and_ci.md) for platform setup.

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

### Benchmarks & Architecture Guards

The vector-environment benchmark uses the optional RL dependencies. The
architecture checks are a separate developer task.

```bash
source tools/maintenance/cmo_env.sh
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
- [tools/](tools/README.md) — Evaluators (`eval/`), benchmarks & demos (`diagnostics/`), suite/contract runners (`runners/`), env helpers (`maintenance/`).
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
