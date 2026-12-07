# Testing & CI Guide (2026-12)

This guide covers the maintained C++/Python test surfaces, the five CI lanes, and exact local build/verification commands on Linux and Windows.

## Source-only and Native Test Setup

Install the core Python test dependencies without triggering a CMake build:

```bash
python -m pip install -r requirements/test.txt -c requirements/constraints-smoke.txt
```

The repository-level pytest configuration does not discover native artifacts.
Source-only selections (for example, `tests/runners/test_suite_manifest.py`) run
with this dependency input alone, even when `CMO_BUILD_DIR` names a missing build.
Collecting the entire `tests` tree is not a source-only operation: some modules
import native adapters or require the separately declared training extras.

Before running native tests, build `ef_py` for the active interpreter and set
`CMO_BUILD_DIR` to that local build. Each native test module calls
`ensure_repo_imports()` before its first native-dependent import. Mixed modules
defer that call and the native import to the relevant test or fixture, leaving
their source-only cases independent of the build. A selected native case fails
when the build is missing or unusable; it must not silently become a skip or
fall back to an installed extension. Explicit opt-in sibling modules, benchmarks,
and optional training dependencies keep their own stated availability conditions;
use `-ra` to review skip reasons.

Scenario-contract CLI parsing and manifest validation are source-only. The
selected contract handler initializes its native runtime at execution time.

## 1. Five CI Lanes

All CI lane routing is declared in [tests/suites/ci_lane_manifest.json](../../tests/suites/ci_lane_manifest.json) and checked by `tools/runners/audit_ci_lanes.py`:

| Lane | Workflow / Job | Runner | CTest Label | What It Gates |
| --- | --- | --- | --- | --- |
| `fast` | `.github/workflows/ci-smoke.yml` / `fast` | `ubuntu-latest` | `-L fast` | Fast native C++ tests, CI lane audit, test authority audit, Python dependency boundaries, `ruff` lint, `clang-format`. |
| `qualification` | `.github/workflows/ci-smoke.yml` / `p5b-windows-qualification` | `windows-latest` | `-L qualification` | Windows native build (`MSVC` + `Ninja`), qualification CTest suite, `test_native_failure_qualification.py`. |
| `release` | `.github/workflows/ci-smoke.yml` / `build-and-test` | `ubuntu-latest` | `-L release` | Full Linux native build (`ef_core`, `ef_facade`, `ef_py`, `ef_test`), `ef_test_all`, `ci_smoke_suite.json`, `ci_contract_suite.json`, and facade wheel packaging. |
| `nightly` | `.github/workflows/coverage-baseline.yml` / `coverage-baseline` | `ubuntu-latest` | `-L nightly` | Instrumented Python + C++ coverage baseline via `tools/runners/measure_test_coverage.py`. |
| `research` | `.github/workflows/ci-cuda-compile.yml` / `cuda-compile` | `ubuntu-latest` | (`research`, compile-only) | CUDA device-surface compile & link (`-DEF_ENABLE_CUDA_EXPERIMENTS=ON`). Runtime CUDA tests run on GPU hosts. |

## 2. Core Maintained Test Manifests

- **`tests/smoke/ci_smoke_suite.json`** — Explicit file/node-ID pytest gate executed via `tools/runners/run_pytest_suite.py`. Fails fast on missing paths.
- **`tests/smoke/ci_contract_suite.json`** — Canonical JSON scenario & replay contracts (command chain, route generator, comm/tasking, config, replay, CSG S0/replay) executed via `tools/runners/run_scenario_contract.py`.
- **`tests/suites/architecture_guard_suite.json`** — Structural/behavioral architecture guards (include direction, Python layer boundaries, G4 truth isolation, stochastic draw guard, runtime facade/composition contracts). Executed via `run_pytest_suite.py` and audited by `tools/runners/audit_test_authority.py`.
- **C++ `ef_test` (`ctest -R ef_test_all`)** — Native kernel, mission, physics, sensing, damage, stable identity, and pure `native_world_state_codec` round-trip tests.

> **Retired in PR #355 (2026-12):** `governance_audit_suite.json` and the `governance_audit` pytest marker were retired; `architecture_guard_suite.json` is the single architecture test manifest.

## 3. Local Build & Verification Commands

### Linux (including GPU build hosts such as HEI)

Pin `.venv` Python explicitly when the host has multiple Python installations:

```bash
source .venv/bin/activate
cmake -S . -B build-workshop -G Ninja -DCMAKE_BUILD_TYPE=Release \
  -U 'Python*' \
  -DPython_EXECUTABLE="$(pwd)/.venv/bin/python" \
  -DPython_FIND_VIRTUALENV=ONLY
cmake --build build-workshop --target ef_core ef_py ef_test -j$(nproc)

# Native C++ tests
ctest --test-dir build-workshop -L fast --output-on-failure
ctest --test-dir build-workshop -R ef_test_all --output-on-failure

# Python smoke, contracts, architecture guards, and lint
source tools/maintenance/cmo_env.sh
cmo_env_validate
cmo_python tools/runners/audit_ci_lanes.py
cmo_python tools/runners/audit_test_authority.py
cmo_python tools/runners/run_pytest_suite.py --suite tests/suites/architecture_guard_suite.json
cmo_python tools/runners/run_pytest_suite.py --suite tests/smoke/ci_smoke_suite.json
cmo_python tools/runners/run_scenario_contract.py --suite tests/smoke/ci_contract_suite.json
ruff check .
```

### Windows (PowerShell)

```powershell
.\.venv\Scripts\Activate.ps1
cmake -S . -B build-local-win -G Ninja -DCMAKE_BUILD_TYPE=Release
cmake --build build-local-win --target ef_core ef_py ef_test -j4
ctest --test-dir build-local-win -L qualification --output-on-failure

$env:CMO_BUILD_DIR = (Resolve-Path build-local-win).Path
.\tools\maintenance\cmo_env.ps1 validate
.\tools\maintenance\cmo_env.ps1 python tools\runners\audit_ci_lanes.py
.\tools\maintenance\cmo_env.ps1 python tools\runners\audit_test_authority.py
.\tools\maintenance\cmo_env.ps1 python tools\runners\run_pytest_suite.py --suite tests\smoke\ci_smoke_suite.json
.\tools\maintenance\cmo_env.ps1 python tools\runners\run_scenario_contract.py --suite tests\smoke\ci_contract_suite.json
ruff check .
```

## 4. C++ Formatting & Code Hygiene

- Run `clang-format --dry-run -Werror` on modified C++ files under `src/` before pushing.
- Run `ruff check .` on modified Python files.
- Prefer adding new scenario regressions as JSON contracts under `tests/contracts/` and running them with `tools/runners/run_scenario_contract.py` or `tools/runners/run_contract_batches.py`.
