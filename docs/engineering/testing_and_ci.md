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

CI execution is selected by the workflows and CTest labels.
[tests/suites/ci_lane_manifest.json](../../tests/suites/ci_lane_manifest.json)
mirrors workflow/job metadata and is checked by `tools/runners/audit_ci_lanes.py`;
it is not an execution router or an architecture-test registry:

| Lane | Workflow / Job | GitHub check display name | Runner | CTest Label | What It Gates |
| --- | --- | --- | --- | --- | --- |
| `fast` | `.github/workflows/ci-smoke.yml` / `fast` | `fast / native labels and runner metadata` | `ubuntu-latest` | `-L fast` | Fast native C++ tests and CI lane metadata audit. |
| `qualification` | `.github/workflows/ci-smoke.yml` / `p5b-windows-qualification` | `qualification / Windows native` | `windows-latest` | `-L qualification` | Windows native build (`MSVC` + `Ninja`), qualification CTest suite, `test_native_failure_qualification.py`. |
| `release` | `.github/workflows/ci-smoke.yml` / `build-and-test` | `release / Linux facade and wheel` | `ubuntu-latest` | `-L release` | Full Linux native build (`ef_core`, `ef_facade`, `ef_py`, `ef_test`), `ef_test_all`, `ci_smoke_suite.json`, `ci_contract_suite.json`, and facade wheel packaging. |
| `nightly` | `.github/workflows/coverage-baseline.yml` / `coverage-baseline` | `nightly / coverage baseline` | `ubuntu-latest` | `-L nightly` | Instrumented Python + C++ coverage baseline via `tools/runners/measure_test_coverage.py`. |
| `research` | `.github/workflows/ci-cuda-compile.yml` / `cuda-compile` | `research / CUDA compile` | `ubuntu-latest` | (`research`, compile-only) | CUDA device-surface compile & link (`-DEF_ENABLE_CUDA_EXPERIMENTS=ON`). Runtime CUDA tests run on GPU hosts. |

## 2. Maintained Test and Check Entry Points

- **`tests/smoke/ci_smoke_suite.json`** — Explicit file/node-ID pytest gate executed via `tools/runners/run_pytest_suite.py`. Fails fast on missing paths.
- **`tests/smoke/ci_contract_suite.json`** — Canonical JSON scenario & replay contracts (command chain, route generator, comm/tasking, config, replay, CSG S0/replay) executed via `tools/runners/run_scenario_contract.py`.
- **`tests/architecture/<owner semantic directory>/`** — Structural/behavioral checks (include direction, Python layer boundaries, G4 truth isolation, stochastic draw guard, runtime facade/composition contracts). Select the owner directory, file, or node ID directly with pytest; there is no architecture-wide manifest or registration chain.
- **C++ `ef_test` (`ctest -R ef_test_all`)** — Native kernel, mission, physics, sensing, damage, stable identity, and pure `native_world_state_codec` round-trip tests.

Root pytest discovery remains `testpaths = ["tests"]`, without marker-based
governance tiers. Only checks explicitly selected by a workflow or smoke manifest
are CI gates; the full architecture tree is not covered by default. The shared
suite parser still supports directories, files, and node IDs, while the CI smoke
manifest deliberately uses explicit files/node IDs.

Use `tools/runners/audit_test_system.py` for test-system triage and
`tools/runners/audit_ci_lanes.py` for workflow/lane consistency. Actual configured
CTest labels are checked by
`tests/architecture/build_system/test_ctest_lane_labels.py`; metadata consistency
does not replace that inventory check.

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
ctest --test-dir build-workshop -L fast --output-on-failure --no-tests=error
ctest --test-dir build-workshop -R '^ef_test_all$' --output-on-failure --no-tests=error

# Python smoke, contracts, architecture guards, and lint
source tools/maintenance/cmo_env.sh
cmo_env_validate
cmo_python tools/runners/audit_ci_lanes.py
cmo_python -m pytest tests/architecture/information_state -q
cmo_python tools/runners/run_pytest_suite.py --suite tests/smoke/ci_smoke_suite.json
cmo_python tools/runners/run_scenario_contract.py --suite tests/smoke/ci_contract_suite.json
ruff check .
```

### Windows (PowerShell)

```powershell
.\.venv\Scripts\Activate.ps1
cmake -S . -B build-local-win -G Ninja -DCMAKE_BUILD_TYPE=Release
cmake --build build-local-win --target ef_core ef_py ef_test -j4
ctest --test-dir build-local-win -L qualification --output-on-failure --no-tests=error

$env:CMO_BUILD_DIR = (Resolve-Path build-local-win).Path
.\tools\maintenance\cmo_env.ps1 validate
.\tools\maintenance\cmo_env.ps1 python tools\runners\audit_ci_lanes.py
.\tools\maintenance\cmo_env.ps1 python -m pytest tests\architecture\information_state -q
.\tools\maintenance\cmo_env.ps1 python tools\runners\run_pytest_suite.py --suite tests\smoke\ci_smoke_suite.json
.\tools\maintenance\cmo_env.ps1 python tools\runners\run_scenario_contract.py --suite tests\smoke\ci_contract_suite.json
ruff check .
```

## 4. Retained Coverage Evidence

The scheduled coverage job uses the same core test requirements as smoke, plus
`coverage` and `gcovr`. Its Python selection is a bounded behavioral/structural
sample, not a second smoke manifest, a full-suite qualification, or a claim that
all native/training dependencies are installed:

```bash
CMO_BUILD_DIR=build-coverage .venv/bin/python tools/runners/measure_test_coverage.py \
  --pytest-paths tests/runners tests/runtime/core tests/content \
    tests/architecture/information_state tests/architecture/runtime_facade \
    tests/architecture/runtime_contracts \
  --cpp-object-dir build-coverage --output-dir coverage-reports
```

Build the native targets with GCC coverage instrumentation first. The nightly
CTest invocation selects `-L nightly -R '^ef_test_all$' --no-tests=error`: the
focused doctest suites are already included in that complete native executable
and are not executed again for the same report. The fast workflow builds only
the three targets consumed by its label selection, not the full `ef_test` target.
All CI CTest invocations fail when their selection is empty.

The runner executes `coverage run -m pytest` with the active interpreter and
direct paths, without routing through the smoke runner. Existing `--suite` usage
remains supported and defaults to the smoke manifest when no selection is given;
it is mutually exclusive with `--pytest-paths`. Put `--pytest-args` last.

Python emits text/XML/JSON reports; C++ emits all three formats from one gcovr
scan of the specified object directory. Metadata records selection and command
statuses. Python must report executed source lines and at least one passed or
failed test outcome from the same invocation's JUnit report. Imports during
all-skipped or collection-only selections are insufficient. C++ requires `.gcno`
instrumentation, `.gcda` execution data, and executed lines after source filters.
CMake compiler-identification probes are excluded from the raw-object scan;
other gcov/tool errors remain failures rather than being suppressed wholesale.
Reports from reused C++ object directories may include cumulative `.gcda` data;
the reporting command alone does not establish fresh execution.

`--skip-unavailable-reports` is for explicit local diagnostics: missing tools or
instrumentation are recorded as unavailable, not successful coverage. It does
not turn missing execution data or zero-hit reports into success. Likewise,
`--allow-test-failures` tolerates pytest assertion failures (exit 1) only, not
collection errors, invocation errors, or zero collected tests. CI uses neither
option. Review skip reasons for optional benchmarks separately from coverage.

## 5. C++ Formatting & Code Hygiene

- Run `clang-format --dry-run -Werror` on modified C++ files under `src/` before pushing.
- Run `ruff check .` on modified Python files.
- Prefer adding new scenario regressions as JSON contracts under `tests/contracts/` and running them with `tools/runners/run_scenario_contract.py` or `tools/runners/run_contract_batches.py`.
