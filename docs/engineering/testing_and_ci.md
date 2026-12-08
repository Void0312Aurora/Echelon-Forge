# Testing & CI Guide (2026-12)

This guide covers the maintained C++/Python test surfaces, the five CI lanes, and exact local build/verification commands on Linux and Windows.

## Source-only and Native Test Setup

Install the core Python test dependencies without triggering a CMake build:

```bash
python -m pip install -r requirements/test.txt -c requirements/constraints-smoke.txt
```

There is no repository-wide native pytest bootstrap.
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

CI execution is selected directly by workflow commands and configured CTest
labels. Inspect those sources when auditing CI; no separate workflow/job
manifest is maintained. Existing GitHub check display names remain compatible:

| Lane | Workflow / Job | GitHub check display name | Runner | CTest Label | What It Gates |
| --- | --- | --- | --- | --- | --- |
| `fast` | `.github/workflows/ci-smoke.yml` / `fast` | `fast / native labels and runner metadata` | `ubuntu-latest` | `-L fast` | Fast native C++ tests; an empty CTest selection fails. |
| `qualification` | `.github/workflows/ci-smoke.yml` / `windows-qualification` | `qualification / Windows native` | `windows-latest` | `-L qualification` | Windows native build (`MSVC` + `Ninja`), qualification CTest suite, `test_native_failure_qualification.py`. |
| `release` | `.github/workflows/ci-smoke.yml` / `build-and-test` | `release / Linux facade and wheel` | `ubuntu-latest` | `-L release` | Full Linux native build (`ef_core`, `ef_facade`, `ef_py`, `ef_test`), `ef_test_all`, `ci_smoke_suite.json`, `ci_contract_suite.json`, and facade wheel packaging. |
| `nightly` | `.github/workflows/coverage-baseline.yml` / `coverage-baseline` | `nightly / coverage baseline` | `ubuntu-latest` | `-R '^ef_test_all$'` | Instrumented Python + C++ coverage baseline via `tools/runners/measure_test_coverage.py`. |
| `research` | `.github/workflows/ci-cuda-compile.yml` / `cuda-compile` | `research / CUDA compile` | `ubuntu-latest` | (`research`, compile-only) | CUDA device-surface compile & link (`-DEF_ENABLE_CUDA_EXPERIMENTS=ON`). Runtime CUDA tests run on GPU hosts. |

## 2. Maintained Test and Check Entry Points

- **`tests/smoke/ci_smoke_suite.json`** — Explicit file/node-ID pytest gate executed via `tools/runners/run_pytest_suite.py`. Fails fast on missing paths.
- **`tests/smoke/ci_contract_suite.json`** — Canonical JSON scenario & replay contracts (command chain, route generator, comm/tasking, config, replay, CSG S0/replay) executed via `tools/runners/run_scenario_contract.py`.
- **`tests/architecture/<owner semantic directory>/`** — Structural/behavioral checks (include direction, Python layer boundaries, G4 truth isolation, stochastic draw guard, runtime facade/composition contracts). Select the owner directory, file, or node ID directly with pytest; there is no architecture-wide manifest or registration chain.
- **C++ `ef_test` (`ctest -R ef_test_all`)** — Native kernel, mission, physics, sensing, damage, stable identity, and pure `native_world_state_codec` round-trip tests.

Root pytest discovery remains `testpaths = ["tests"]`. Retained repository
constraints use the ordinary `static_check` marker; checker/parser negative tests
remain behavior tests. Release CI records source-only checks, configured-build
checks, and behavior tests in separate JUnit files. Generic coverage excludes
`static_check` so structural inspection does not masquerade as product behavior.

The smoke manifest owns behavior selection, not static-check registration. Mixed
modules stay in smoke for their checker behavior, with `-m 'not static_check'`;
static-only files do not belong in smoke.
For example, runtime-facade header boundaries run through the source-only
`tests/architecture/runtime_facade` selection. The mixed CTest-label module stays
in smoke for explicit-build failure/path resolution tests, while its configured
inventory invariant runs separately after CMake configuration.

To run source-only checks, use `pytest tests/architecture -m static_check
--ignore=tests/architecture/build_system/test_ctest_lane_labels.py`, the non-architecture
static selections in the release workflow, and a deliberately missing
`CMO_BUILD_DIR`. Mixed architecture modules defer native setup until execution.
Do not use
`pytest tests -m static_check` as an isolation guarantee: pytest imports modules
before marker filtering. Mixed modules need function markers; directories do not
confer a test category or CI status. Manual audits remain separate review work.

Actual configured CTest labels are checked by
`tests/architecture/build_system/test_ctest_lane_labels.py`. Engineering audits
review the actual workflow, configured inventory, and execution evidence; report
those findings separately from behavioral tests and static checks.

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
cmo_python -m pytest tests/architecture/information_state -q
cmo_python tools/runners/run_pytest_suite.py --suite tests/smoke/ci_smoke_suite.json --pytest-args -m 'not static_check'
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
.\tools\maintenance\cmo_env.ps1 python -m pytest tests\architecture\information_state -q
.\tools\maintenance\cmo_env.ps1 python tools\runners\run_pytest_suite.py --suite tests\smoke\ci_smoke_suite.json --pytest-args -m 'not static_check'
.\tools\maintenance\cmo_env.ps1 python tools\runners\run_scenario_contract.py --suite tests\smoke\ci_contract_suite.json
ruff check .
```

## 4. Retained Coverage Evidence

The scheduled coverage job uses the same core test requirements as smoke, plus
`gcovr`; `coverage` is also required by the coverage-runner regression in the
core test input. Its Python selection excludes classified static checks and is
a bounded behavior sample, not a second smoke manifest, a full-suite qualification, or a claim that
all native/training dependencies are installed:

```bash
CMO_BUILD_DIR=build-coverage .venv/bin/python tools/runners/measure_test_coverage.py \
  --pytest-paths tests/runners tests/tools tests/support tests/runtime/core tests/content \
    tests/architecture/information_state \
    tests/architecture/runtime_contracts \
  --cpp-object-dir build-coverage --output-dir coverage-reports \
  --pytest-args -m 'not static_check'
```

This selection includes behavior of infrastructure tools, parsers and checkers
as well as runtime/content behavior; it is not all product behavior. Static-only
runtime-facade inspections are not coverage inputs. The smoke selection includes
coverage-runner regressions and explicit CTest-build path negative tests; its
marker exclusion leaves configured-inventory checks to their separate static
invocation. Coverage sampling deliberately overlaps smoke but runs in its own
instrumented job, not as a second execution in the release lane.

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
- Prefer adding new scenario regressions as JSON contracts under `tests/contracts/` and running them with `tools/runners/run_scenario_contract.py`.
