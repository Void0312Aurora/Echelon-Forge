# Testing & CI Guide (2026-12)

Document kind: `howto`
Lifecycle: `maintained`
Canonical: `docs/guides/engineering/testing_and_ci.md`
Owner: `engineering/testing`

This guide covers the maintained C++/Python test surfaces, the five CI lanes, and exact local build/verification commands on Linux and Windows.

## Source-only and Native Test Setup

Run from the repository root. Create and activate `.venv`, then install the core
Python test dependencies without triggering a CMake build:

```bash
python -m pip install -r requirements/test.txt -c requirements/constraints-smoke.txt
python -m pip install ruff -c requirements/constraints-smoke.txt
```

There is no repository-wide native pytest bootstrap.
Source-only selections (for example, `tests/runners/test_suite_manifest.py`) run
with this dependency input alone, even when `CMO_BUILD_DIR` names a missing build.
Collecting the entire `tests` tree is not a source-only operation: some modules
import native adapters or require the separately declared training extras.

The installed common-contract probe requires a fresh interpreter as well as
artifact isolation. A venv can still load `sitecustomize` from its base Python
installation even with `-I` and `include-system-site-packages = false`; a second
venv created by a test inherits that same base. Check the selected interpreter
before running archive or installed-package qualification:

```bash
python -I -B -c 'import sys; print(sys.executable, sys.base_prefix); assert "sitecustomize" not in sys.modules'
```

If that precondition fails, create a separate environment from a Python
installation without the startup hook and install the same declared test
requirements there. Keep the original result, use a fresh build directory for
the new interpreter's native extension, and retain the probe's non-stdlib import
assertions. Do not mask the hook, normalize installed source bytes, or reuse an
extension built for a different Python ABI to obtain a passing result.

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

The workflow files are the source of truth; this section explains how they fit
together.

| Lane | Workflow job | GitHub check | Runner | CTest label | What it checks |
| --- | --- | --- | --- | --- | --- |
| `fast` | `ci-smoke.yml` / `fast` | `fast / native labels and runner metadata` | Linux | `fast` | Quick native C++ tests. |
| `qualification` | `ci-smoke.yml` / `windows-native-qualification`, `windows-wheel-qualification` | `qualification / Windows native and contracts`, `qualification / Windows production wheel`; `qualification / Windows native` needs both | Windows | `qualification` | MSVC build with the Visual Studio generator, qualification tests, Authority, producer and fault tests, binding lifecycle; separately, a production wheel built, installed and used outside the checkout. |
| `release` | `ci-smoke.yml` / `linux-native-release`, `linux-wheel-release` | `release / Linux native and contracts`, `release / Linux production wheel`; `release / Linux facade and wheel` needs both | Linux | `release` | Full native build and `ef_test_all`, the smoke, contract and authoring suites, binding lifecycle; separately, the production wheel. |
| `nightly` | `coverage-baseline.yml` / `coverage-baseline` | `nightly / coverage baseline` | Linux | `nightly` | Instrumented Python and C++ coverage. Runs nightly and on main, not on pull requests. |
| `research` | `ci-cuda-compile.yml` / `cuda-compile` | `research / CUDA compile` | Linux | none | Compiles and links the CUDA code when anything under `src/` or `cmake/` changes. Running it needs a GPU host. |

Every CTest call uses `--no-tests=error`, so an empty selection fails.

Both production wheel jobs exercise the installed unit catalog, ship motion and
Air Policy consumers outside the checkout. The Linux weekly and manual runs also
install the training extras: the native job exercises the full training factory
and checkpoint loader; the wheel job trains and reloads a local SB3 model with
its sidecar. Ordinary authoring runs still exercise the actual WorldBatch and
wrappers with core dependencies, including a source edit after lock admission.

`native-kernel` also builds the standalone
[kernel](<../../../native/kernel/README.md>) on Linux and Windows, with JSON on
and off. It runs the kernel tests, a consumer project copied outside the
repository, and the contract probes shared with Python.

Core rows require the independent builtin-only Node identity oracle (no npm
install or production-JavaScript import). Outside CI, absent Node skips only the
three oracle gates, not the literal Python cases; set
`EF_REQUIRE_NODE_IDENTITY_ORACLE=1` for a required oracle. The native integer
writer is the explicit safe-integer/UTF-16 subset, not a full floating renderer.
Authority declaration outputs, native Engine structural metadata, composition
schemas/fixtures/headers, receipt schema and package raw pins are refreshed by
`python -S -B -m tools.maintenance.runtime_composition_artifacts generate` and
verified using the same CLI with `check`. It validates the actual ten-file
producer handoff without site dependencies. Native configure never invokes the
generator. The independent test-only Node Authority oracle is
`node --test tests/composition/authority_oracle.test.mjs`; no npm production
package or install is needed.

### Ordinary PR selection and evidence

`tools/runners/ci_impact.py` picks the jobs:

- **Only documents changed** (`.md` files in `docs/` or at the top level): the source
  preflight alone. It checks the links in every page. Deleting or moving a page that
  a file other than Markdown still names runs the full smoke.
- **Anything else:** the full smoke.

Because of this, tests and programs may not read documents: put a file they need
outside `docs/`. `tests/conftest.py` fails any test that opens one, except the
static checks, which always run. It does not see files opened by C++ code.

The order is:

1. `smoke / impact decision` selects the jobs.
2. `smoke / source preflight` runs Ruff, clang-format on changed files, the
   generated-artifact check, the Node oracle and the source-only tests. Nothing
   is compiled until it passes. The source archive is built alongside it.
3. The native and wheel jobs run in parallel. Both wheel jobs build from the same
   verified source archive, never from the native job's output.
4. `smoke / selected validation` passes only if every selected job passed. Its
   summary names the tested commit and lists the jobs that were not selected.

A pull request tests the integrated merge with its target branch. For a stacked
pull request, the first parent of that candidate may be the upstream pull
request's synthetic merge instead of the target branch tip. The scope compares
the candidate with that integrated parent. The first and last checks require
the live base and head refs to match the event's branch tips and the live merge
ref to name the tested candidate. If any of these move before the run ends, update
the pull request and start a new run: re-running the old one tests the old merge.
A new push, a retarget or a return to draft cancels the running check.

Each job uploads its JUnit reports as an artifact, also when it fails.

### Integrated main selection and full regression

A push to main uses the same rule, comparing with the previous push. Coverage on
main is skipped only for a documents-only push. Runs on main never cancel each
other.

A full smoke also runs every Sunday at 04:37 UTC. Release and milestone checks
need a full run of the exact commit.

To run part of the smoke on a branch, dispatch `ci-smoke.yml` with a scope. A
partial scope qualifies only what it ran.

| Scope | Runs, after the preflight and source archive |
| --- | --- |
| `all` | Everything |
| `windows-qualification` | Both Windows jobs |
| `linux-release` | Both Linux jobs |
| `kernel-and-configured-tests` | The kernel matrix and both Linux jobs |

### Compiler cache

The four native and wheel jobs reuse compiled objects through
[ccache](https://ccache.dev), stored in the Actions cache. Only object files are
kept: every job still configures, links and tests in an empty build directory.

- **What counts as unchanged:** ccache compares the preprocessed source, the
  compiler flags and the content of the compiler. Editing a header recompiles
  every file that includes it.
- **Where entries come from:** the newest cache of the same job, from this pull
  request or from main. A pull request cannot write to main's cache.
- **Windows:** MSBuild has no compiler-launcher setting, so
  `.github/actions/windows-ccache` puts ccache in `CLToolPath` under the name
  `cl.exe`. If that setup fails, the job builds without a cache.
- **Building from scratch:** the Sunday run does not use the cache. For a manual
  run, turn off `compiler_cache`.

The build steps print the hit rate. If a result looks wrong only with the cache,
compare it with a manual run that has the cache off.

## 2. Maintained Test and Check Entry Points

- **`tests/smoke/ci_smoke_suite.json`** — Explicit file/node-ID pytest gate executed via `tools/runners/run_pytest_suite.py`. Fails fast on missing paths.
- **`tests/smoke/ci_authoring_qualification_suite.json`** — One explicit affected authoring-owner behavior selection, run by the same maintained runner on Linux release and Windows native qualification with `-m 'not static_check'`. It supplements, not replaces, smoke and the independent common Kernel/JSON probe lanes. Both native jobs upload `authoring-qualification.xml` with individual outcomes and skip reasons. Both production-wheel jobs also run the outside-checkout `authoring_owner_consumer.py`, using the source generator's two manifests strictly as data and recording installed bytes, native extension provenance, neutral owner outcomes and wheel SHA-256 in `installed-authoring-qualification.json`. The two matrix generators are one maintained authoring consumer. Neither optional renderer skips nor opt-in benchmarks are counted as executed passes.

- **`tests/smoke/ci_contract_suite.json`** — Canonical JSON scenario & replay contracts (command chain, route generator, comm/tasking, config, replay, CSG S0/replay) executed via `tools/runners/run_scenario_contract.py`.
- **`tests/architecture/<owner semantic directory>/`** — Structural/behavioral checks (include direction, Python layer boundaries, G4 truth isolation, stochastic draw guard, runtime facade/composition contracts). Select the owner directory, file, or node ID directly with pytest; there is no architecture-wide manifest or registration chain.
- **C++ `ef_test` (`ctest -R ef_test_all`)** — Simulation engine, mission, physics, sensing, damage, stable identity, and pure `native_world_state_codec` round-trip tests. The independent `ef_kernel_test` and `ef_kernel_json_test` executables own foundation/hash and optional JSON behaviors; they are not part of this aggregate.

Root pytest discovery remains `testpaths = ["tests"]`. Retained repository
constraints use the ordinary `static_check` marker; checker/parser negative tests
remain behavior tests. Release CI records source-only checks, configured-build
checks, and behavior tests in separate JUnit files. Generic coverage excludes
`static_check` so structural inspection does not masquerade as product behavior.

The smoke manifest owns behavior selection, not static-check registration. Mixed
modules stay in smoke for their checker behavior, with `-m 'not static_check'`;
static-only files do not belong in the behavior manifest.
For example, runtime-facade header boundaries run through the source-only
`tests/architecture/runtime_facade` selection. The mixed CTest-label module stays
in smoke for explicit-build failure/path resolution tests, while its configured
inventory invariant runs separately after CMake configuration.

To run source-only checks, use `pytest tests/architecture -m static_check
--ignore=tests/architecture/build_system/test_ctest_lane_labels.py`, the non-architecture
static selections in the source preflight, and a deliberately missing
`CMO_BUILD_DIR`. Mixed architecture modules defer native setup until execution.
Do not use
`pytest tests -m static_check` as an isolation guarantee: pytest imports modules
before marker filtering. Mixed modules need function markers; directories do not
confer a test category or CI status. Manual audits remain separate review work.

The Runtime conformance CTest is `runtime_composition_conformance` (target
`ef_runtime_composition_conformance_test`). The independent production-only
Authority case, `runtime_authority_contract_production` (target
`ef_runtime_authority_production_test`), is built by the Authority test target.
`runtime_authority_contract` retains explicit qualification coverage; it is not
the production authority adapter or an alternate admission path.

### External native-candidate specifications

The maintained CMake graph and production wheel do not build or supply the
historical `ef_runtime_candidate_py` extension. Experiment owns the pure
session/adapter contracts, not an implementation of that native candidate.
The existing `python.experiment.native_pilot_comparison` CLI is retained as an
explicitly unsupported external-artifact diagnostic: when the dependency is
absent it exits nonzero before importing the maintained facade or writing any
output; an existing dependency that fails to import is not treated as absence.
A discoverable third-party module is not an approved maintained artifact.
There is no supported installation command, replacement backend, or implicit
fallback to `ef_py` for this capability.

The ordinary `test_*.py` owner tests retain their applicable source-level
contracts. `tests/smoke/ci_smoke_suite.json` selects the retained pure contracts
(`test_native_pilot.py`, `test_runtime_candidate.py`) and the required
import/absence, CLI error-path and discovery checks
(`test_external_candidate_capability.py`). The independent installed-wheel
consumer is `tests/experiment/external_candidate_install_probe.py`; run it
from outside this checkout using a clean wheel-installed environment and
`<wheel-venv-python> -I -B <absolute-path-to-probe>`. It checks package origins,
true module absence and the CLI error path without loading the native facade.
No native execution assertion is implied by these source-only passes.
The independent native specifications retain their original assertions and
parameterizations in two explicit-only files. They are deliberately *not* named
`test_*.py`, so default and directory pytest discovery do not select them, and
no maintained CI suite selects them. The prior paths and new paths are:

| Prior native-dependent nodes | Explicit-only specification |
| --- | --- |
| `tests/experiment/test_native_pilot.py` (10) | `tests/experiment/native_pilot_spec.py` |
| `tests/experiment/test_runtime_candidate.py` (4) | `tests/experiment/runtime_candidate_native_spec.py` |

Each moved node keeps its function name and parameter ID; other nodes remain
in the original files. Verify collection without supplying a candidate:

```bash
cmo_python -m pytest --collect-only -q tests/experiment/native_pilot_spec.py tests/experiment/runtime_candidate_native_spec.py
```

Only if the maintainer separately approves the provenance/scope of an external
artifact, supply it explicitly on the interpreter's import path together with
an appropriate selected `ef_py` build, then select those exact files (omit
`--collect-only`). An explicitly selected missing dependency fails during
fixture setup; an import error from a discoverable artifact propagates, and
neither outcome is a native pass. An execution of those specifications belongs
to that separately reviewed artifact and does not establish maintained
production support or a new execution backend. Do not use these files as
required-lane tests or count their non-execution as native qualification.

Actual configured CTest labels are checked by
`tests/architecture/build_system/test_ctest_lane_labels.py`. Engineering audits
review the actual workflow, configured inventory, and execution evidence; report
those findings separately from behavioral tests and static checks.

The source dependency inventory covers the private `src/` tree, independent
public headers and generated field lists under `include/`, and the standalone
kernel. The public Runtime contract target remains a separate owner from
private DTOs; the source checker rejects a reverse include into private code.
Literal dynamic internal imports that do not resolve to a module or
namespace are reported separately from static imports; deliberately failing
test probes remain visible and are not treated as maintained consumers.
The scanner recognizes direct and unambiguously imported aliases of
`importlib.import_module`, including relative imports with a statically known
package. Conditional compiler search paths, computed names/packages, ambiguous
rebindings, reflective calls and relative `__import__` calls with explicit
globals remain outside this syntactic comparison. This is not a substitute
for runtime import validation. Source CMake and include scanners observe
syntactic dependencies against the accepted architecture; use actual configured
target properties, compiler-observed include dependencies, and link/install
closure as independent build evidence rather than inferring those from a clean
source scan.
Multi-module/file/target SCC detection uses an iterative graph traversal so
long source-dependency chains are not limited by Python's recursion depth.
The existing multi-node cycle and deterministic ordering semantics are unchanged.

### Source-distribution inventory

For migration or release distribution review, inventory the actual backend-built
source archive against its exact source revision:

```bash
python -m tools.architecture.source_distribution_inventory /path/to/source.tar.gz --revision <commit>
python -m pytest tests/architecture/build_system/test_source_distribution_inventory.py
```

The inventory reads archive members without extraction and compares regular-file
bytes and executable modes with Git objects, not the current working tree.
It reports missing tracked paths, additional archive files (including generated
package metadata), and changed included files separately. A missing or changed
tracked file produces a nonzero exit; even intentional omissions need a
distribution disposition rather than being inferred safe from ignore rules.
The command's success is not release or distribution qualification: review
additional files and supported data obligations, then build from a fresh
extraction, install the resulting production wheel in a clean environment and
verify the applicable installed-package contracts from outside the checkout.
The smoke suite exercises the inventory itself using small synthetic archives.
A dedicated Linux job builds one canonical source archive with the real
backend, verifies it, and publishes its unchanged bytes and Git/SHA-256 receipt
in the same workflow run. The producer requires a clean tracked Git tree and
materializes the selected revision's regular Git blobs and modes into a fresh
stage outside the checkout before invoking the backend; no ignored or untracked
worktree files, checkout filters, or Git archive export transformations enter
that input. Unreadable or unsupported objects fail the producer, and the
existing production inventory must still pass on the backend's output. Direct
backend or `python -m build` calls in a working tree are not the qualified
producer. Both full-checkout packaging lanes consume the canonical artifact
and repeat the strict inventory through the staging driver:

```bash
python -m tests.architecture.build_system.repository_only_sdist_probe /path/to/source.tar.gz --revision <commit>
python -m tests.architecture.build_system.sdist_wheel_stage --stage /outside/checkout/source-stage --receipt /outside/checkout/source-stage.json
python -m tests.architecture.build_system.sdist_wheel_stage --stage /outside/checkout/consumer-stage --receipt /outside/checkout/consumer-stage.json --source-archive /path/to/source.tar.gz --source-receipt /path/to/source-archive-receipt.json
```

This checks that tracked omissions are exactly the individually adjudicated
repository-only paths shared with the installed wheel qualification. It
rejects an unadjudicated omission, included tracked-byte or executable-mode
drift, and unexpected additions beyond backend-generated `PKG-INFO`; positive
source build controls must also remain present and the full inventory is
recorded. It does not change the generic inventory command's nonzero exit
for tracked omissions. A repository-only verification fixture retains its
checkout verification obligation even when absent from both distributions.
After the strict inventory passes, the same archive is extracted in a fresh
temporary directory. From a separate working directory, an isolated Python
interpreter (`-I -S -B`) imports every common composition module and exercises
representative value, path, identity and byte contracts. The receipt records
the actual module origins and rejects non-stdlib/non-composition imports.
A copy of the maintained standalone CMake consumer builds against the
extracted kernel with JSON, kernel tests and dependency fetching disabled;
the positive executable and existing negative include/link CTest cases run
without a source-checkout fallback. These archive checks supplement, rather
than replace, the existing checkout-based kernel and conformance jobs.
The negative-build checker captures child output with `ENCODING NONE`: nested
MSVC build output may already be UTF-8, and a second codepage conversion can
consume an ASCII header character after a localized quote. It still requires
the exact named header/symbol, expected error category, failed negative build
and successful positive build; encoding preservation changes none of these
conditions.
These standalone probes are deliberately narrower than native/domain
qualification. The staging receipt identifies the exact archive, Git tree and
fresh extraction. Inventory and extraction consume the same retained compressed
bytes. Both production wheel jobs build that extracted source root,
not the original checkout. The archive admits only the exact 33 adjudicated
repository-only omissions; this is not a wildcard exclusion policy.
The artifact handoff checks the producer's exact Git revision/tree and archive
SHA-256 before extraction. Windows qualifies a wheel built from this canonical
archive; it does not claim Windows-native sdist generation. The backend reads
filesystem executable modes, which a Windows checkout does not preserve. No
archive rewriting or executable-mode waiver is applied. The narrow producer
runs for every manual dispatch scope so Windows-only qualification does not
depend on the full Linux release job.

The subsequent production wheel lane uses
`python -m tests.architecture.build_system.wheel_archive_probe <wheel> --revision <commit> --source-archive <source.tar.gz> --source-archive-sha256 <stage-digest>`
before installed qualification. The stage exports `CMO_SDIST_SHA256` alongside
`CMO_SDIST_PATH`. Even an otherwise valid repack must match that exact digest.
The standalone unpinned comparison reports `source_archive_producer_pin_verified`
as false when given only a source archive. The wheel digest, common inventory
and production checks use one retained read of the wheel. They check its complete regular-member
RECORD (SHA-256 digest and size, duplicate and unsafe member rejection), all
installed bytes under `python/`, `gym_envs/`, `examples/config/` and `scenarios/`
against the exact Git revision, the license, platform-matched extension/private
backend pair, generated metadata, and the same exact repository-only resource
absence set. Unexpected members fail qualification. This static receipt is not
an installed-runtime acceptance claim. After
installing the wheel without dependencies in a clean venv, the same common
contract probe runs with `-I -B` from outside the checkout, binds installed
distribution direct-URL archive provenance to the verified wheel's SHA-256,
checks the complete installed source/resource and native artifact receipt, and
records common module origins. Existing native/domain, lifecycle and authoring
consumers then run separately against the installed wheel. The authoring
consumer compares installed and wheel bytes with the verified sdist extraction,
not a working checkout whose text bytes may be converted by Git on Windows.
The exact three-way byte assertion remains required; line-ending normalization
is not a substitute for checking the actual build input.
It also checks Environment projection and adjacent private-backend bytes;
on Linux it verifies the actually loaded backend path. Neither an archive
receipt nor a common-only probe substitutes for these runtime gates.

The source authoring suite additionally compares the compiled
`ef_environment_fixture_data_probe` output with the Python literal mirror and
independently pinned Eastern originals. Build that test-only target along with
the normal source bindings. Synthetic Ground terrain bytes are registered only
on the raw source-test module with `BUILD_TESTING=ON` and
`EF_PRODUCTION_FACADE_ONLY=OFF`; that module is excluded from installation.
Diagnostics, non-testing and production builds do not register the adapter.

## 3. Local Build & Verification Commands

### Linux (including GPU build hosts such as HEI)

Install CMake, Ninja, a C++20 compiler and the test/lint dependencies above.
Pin `.venv` Python explicitly when the host has multiple Python installations:

```bash
source .venv/bin/activate
cmake -S . -B build-workshop -G Ninja -DCMAKE_BUILD_TYPE=Release \
  -U 'Python*' \
  -DPython_EXECUTABLE="$(pwd)/.venv/bin/python" \
  -DPython_FIND_VIRTUALENV=ONLY -DEF_BUILD_DIAGNOSTICS_BINDINGS=ON
cmake --build build-workshop --target ef_core ef_py ef_py_diagnostics ef_test \
  ef_kernel_test ef_kernel_json_test \
  ef_environment_terrain_point_test ef_environment_fixture_data_probe ef_runtime_contracts_compile_test \
  ef_runtime_identity_artifacts_test ef_runtime_authority_contract_test ef_runtime_composition_conformance_test --parallel 2

# Source-only artifact graph and independent JS qualification oracle
python -S -B -m tools.maintenance.runtime_composition_artifacts check
node --test tests/composition/authority_oracle.test.mjs

# Native C++ tests
ctest --test-dir build-workshop -L fast --output-on-failure --no-tests=error
ctest --test-dir build-workshop -R '^ef_test_all$' --output-on-failure --no-tests=error

# Combined registry consumers and diagnostic binding cold/reinitialization probes
mkdir -p verification-results
CMO_BUILD_DIR="$PWD/build-workshop" python -I -B tests/runtime/bindings/registry_lifecycle_qualification.py --junit verification-results/registry-lifecycle.xml
CMO_BUILD_DIR="$PWD/build-workshop" python -I -B tests/runtime/bindings/binding_lifecycle_probe.py --repo-build --module ef_py_diagnostics --normal-only
CMO_BUILD_DIR="$PWD/build-workshop" python -I -B tests/runtime/bindings/binding_lifecycle_probe.py --repo-build --module ef_py_diagnostics
CMO_BUILD_DIR="$PWD/build-workshop" python -I -B tests/runtime/bindings/binding_lifecycle_probe.py --repo-build --module ef_py_diagnostics --removal-only

# Python smoke, contracts, architecture guards, and lint
source tools/maintenance/cmo_env.sh
cmo_env_validate
cmo_python -m pytest tests/architecture/information_state -q
cmo_python tools/runners/run_pytest_suite.py --suite tests/smoke/ci_smoke_suite.json --pytest-args -m 'not static_check'
cmo_python tools/runners/run_scenario_contract.py --suite tests/smoke/ci_contract_suite.json
cmo_python -m ruff check .
```

### Windows Qualification (PowerShell)

Use an installed Visual Studio / Build Tools with Desktop development with C++,
an x64 Windows SDK, CMake, Python 3.12, Node.js 22 (for the independent Authority
oracle), and an x64 MSVC Developer PowerShell. Let CMake discover
the installed Visual Studio generator rather than requiring a particular major
version. This is the multi-config Visual Studio path, not Ninja: build and CTest
both select `Release`.
Run from the repository root in a fresh shell without inherited `PYTHONPATH`.
Use a fresh build directory when verifying the target closure, so old executable
files cannot conceal an omitted target. The build and test selections below
follow the `windows-native-qualification` job in `.github/workflows/ci-smoke.yml`;
check each command's exit status before proceeding. They reproduce the local
native checks, not the hosted job's artifact publication or the parallel wheel
qualification. For the full hosted qualification, dispatch that workflow with
`scope=windows-qualification` and require both Windows jobs and their aggregate
to pass.
The standalone `ef_kernel_test` and `ef_kernel_json_test` executables register
`kernel_core` and `kernel_json` with fast/nightly labels, not qualification.
Neither qualification CTest selection nor the producer/fault/binding/authoring
checks below consumes those executables. Their redundant build is omitted here;
the actual kernel libraries still build as dependencies of integrated targets.
The independent kernel matrix, Linux release, fast and nightly builds retain
all their existing kernel obligations and selectors.

```powershell
py -3.12 -m venv .venv
$python = (Resolve-Path .venv\Scripts\python.exe).Path
& $python -m pip install -r requirements/test.txt -c requirements/constraints-smoke.txt

cmake -S . -B build-windows-qualification -A x64 `
  -DBUILD_TESTING=ON -DEF_BUILD_DIAGNOSTICS_BINDINGS=ON "-DPython_EXECUTABLE=$python" -DPython_FIND_VIRTUALENV=ONLY `
  "-DCMAKE_POLICY_VERSION_MINIMUM=3.5" -DEF_FETCHCONTENT_REVALIDATE_PINS=OFF
cmake --build build-windows-qualification --config Release --parallel 2 `
  --target ef_composition_lifecycle_test ef_backend_provider_migration_test `
  ef_composition_evidence_test ef_runtime_composition_conformance_test `
  ef_runtime_contracts_compile_test ef_runtime_identity_artifacts_test ef_runtime_authority_contract_test `
  ef_py ef_py_diagnostics ef_test ef_native_system_fault_probe ef_environment_fixture_data_probe

# Check the actual Runtime artifact graph and independent oracle.
& $python -S -B -m tools.maintenance.runtime_composition_artifacts check
node --test tests/composition/authority_oracle.test.mjs

# Inspect the configured selection, then actually execute it.
ctest --test-dir build-windows-qualification -C Release -L qualification --show-only=json-v1
ctest --test-dir build-windows-qualification -C Release -L qualification --output-on-failure --no-tests=error

# Authority and passive identity artifact contracts carry the fast label, not qualification.
ctest --test-dir build-windows-qualification -C Release `
  -R '^(runtime_authority_contract(_production)?|runtime_identity_artifacts|runtime_identity_artifact_handoff)$' --output-on-failure --no-tests=error

# Actual stdlib producer → native conformance (not inferred from fixtures).
$env:CMO_BUILD_DIR = (Resolve-Path build-windows-qualification).Path
& $python -m pytest -q --confcutdir=tests/architecture `
  tests/architecture/composition/test_runtime_producer_vertical_slice.py

# Independent native-fault qualification, not implied by CTest success.
$env:CMO_BUILD_DIR = (Resolve-Path build-windows-qualification).Path
$env:PYTHONPATH = Join-Path $env:CMO_BUILD_DIR 'Release'
& $python -m pytest -q --confcutdir=tests/architecture `
  tests/architecture/composition/test_native_failure_qualification.py
Remove-Item Env:PYTHONPATH

# True cold import, combined registry consumers, and unsupported reinitialization.
New-Item -ItemType Directory -Force verification-results | Out-Null
& $python -I -B tests/runtime/bindings/registry_lifecycle_qualification.py --junit verification-results/registry-lifecycle.xml
& $python -I -B tests/runtime/bindings/binding_lifecycle_probe.py --repo-build --module ef_py_diagnostics --normal-only
& $python -I -B tests/runtime/bindings/binding_lifecycle_probe.py --repo-build --module ef_py_diagnostics
& $python -I -B tests/runtime/bindings/binding_lifecycle_probe.py --repo-build --module ef_py_diagnostics --removal-only
& $python -m pytest -q tests/experiment/test_native_pilot.py tests/experiment/test_runtime_candidate.py tests/experiment/test_external_candidate_capability.py

# Maintained authoring qualification is a separate required native selection.
& $python tools/runners/run_pytest_suite.py `
  --suite tests/smoke/ci_authoring_qualification_suite.json `
  --pytest-args -ra -m 'not static_check' --junitxml=verification-results/authoring-qualification.xml
```

`EF_FETCHCONTENT_REVALIDATE_PINS=OFF` requires CMake 3.27 or newer; CI uses it to
avoid repeated updates of unchanged pins. On older supported CMake versions omit
that option. CI also sets `EF_KERNEL_SHALLOW_FETCH=ON`, which
downloads only the pinned JSON and doctest commits; see
[Kernel dependency acquisition](../../../native/kernel/README.md).
Source/diagnostic bindings are used for these native tests; the
production facade-only wheel is a distinct build mode, not a substitute.

The parallel `windows-wheel-qualification` job builds that production wheel
separately, installs it in a fresh external venv, and runs `python -I` with
direct `import ef_py` before any repository bootstrap. It checks the adjacent private backend DLL against the
wheel bytes and exercises facade-owned snapshot/branch operations without raw
engine/GPU bindings. Both hosted wheel lanes also require the standalone
`binding_lifecycle_probe.py --installed` and `external_candidate_install_probe.py`
with `python -I -B` from outside the checkout, before installing extra test dependencies.
The lifecycle probes validate ordinary import identity and deterministic rejection of
forced reinitialization, plus actual collectability after removing the module
cache entry alone (`--removal-only`), including subprocess exit and stderr.
The combined source
selection preserves the original registry/owner consumer cases. Neither source
artifacts nor mock-only checks replace the installed checks. The wheel build frontend selects an available generator and
compiler automatically; no Visual Studio version or generator platform is forced
onto the evolving hosted image. Windows packages the DLL beside the extension;
Linux retains `lib/` with `$ORIGIN/lib` RPATH. Build-directory overrides,
caller-added DLL paths, and a source-tree import do not establish
installed-package correctness.

After this setup, optional broader local Python checks use the same build:

```powershell
.\tools\maintenance\cmo_env.ps1 validate
.\tools\maintenance\cmo_env.ps1 python -m pytest tests\architecture\information_state -q
.\tools\maintenance\cmo_env.ps1 python tools\runners\run_pytest_suite.py --suite tests\smoke\ci_smoke_suite.json --pytest-args -m 'not static_check'
.\tools\maintenance\cmo_env.ps1 python tools\runners\run_scenario_contract.py --suite tests\smoke\ci_contract_suite.json
& $python -m pip install ruff -c requirements/constraints-smoke.txt
& $python -m ruff check .
```

With a linked worktree, select an external build directory and its interpreter
explicitly (`CMO_BUILD_DIR`, and `CMO_PYTHON` for the helper); do not import a
module compiled from a different source revision as evidence for this checkout.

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

Build the native targets in a fresh GCC coverage directory first, using the
same interpreter that owns the reporting/test dependencies:

```bash
cmake -S . -B build-coverage -G Ninja -DCMAKE_BUILD_TYPE=Debug \
  -DBUILD_TESTING=ON -DEF_KERNEL_BUILD_TESTS=ON -DEF_KERNEL_WITH_JSON=ON \
  -DPython_EXECUTABLE="$(pwd)/.venv/bin/python" \
  -DCMAKE_C_FLAGS="--coverage -O0 -g" -DCMAKE_CXX_FLAGS="--coverage -O0 -g" \
  -DCMAKE_EXE_LINKER_FLAGS="--coverage" -DCMAKE_SHARED_LINKER_FLAGS="--coverage"
cmake --build build-coverage --target ef_core ef_py ef_test ef_kernel_test ef_kernel_json_test --parallel 2
ctest --test-dir build-coverage -L nightly \
  -R '^(ef_test_all|kernel_core|kernel_json)$' --output-on-failure --no-tests=error
```

The aggregate retains the simulation suites; the separately registered
`kernel_core` and `kernel_json` execute the relocated hash/foundation and optional
JSON tests. Other focused `ef_test` selections would repeat aggregate cases for
the same report. The kernel tests retain their fast label and also carry nightly.
The fast workflow builds its five selected test targets, including the two
kernel executables, not the full `ef_test` target. All CI CTest invocations fail
when their selection is empty; configured-inventory checks verify that the
nightly selection includes the independent executables.

The runner executes `coverage run -m pytest` with the active interpreter and
direct paths, without routing through the smoke runner. Existing `--suite` usage
remains supported and defaults to the smoke manifest when no selection is given;
it is mutually exclusive with `--pytest-paths`. Put `--pytest-args` last.

Python emits text/XML/JSON reports; C++ emits all three formats from one gcovr
scan of the specified object directory. By default gcovr retains the existing
`src/` production scope and includes `native/kernel/`, excluding `src/tests/`,
`native/kernel/tests/` and the example `native/kernel/consumer/`. The kernel
implementation and public headers, including its migrated hash, are therefore
report inputs rather than disappearing at the source filter. Upstream dependency
trees are outside these roots. Repeated explicit `--gcovr-filter` or
`--gcovr-exclude` options replace that family's defaults. Metadata records the
effective source filters/exclusions, selection and command statuses. Python
must report executed source lines and at least one passed or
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

- Run `clang-format --dry-run -Werror` on changed `.cpp`, `.h`, and `.hpp` files,
  including public headers outside `src/`, as selected by the release workflow.
- Run `.venv` Python with `-m ruff check .` for the repository lint gate; a focused
  lint selection should be reported as focused, not as the whole gate.
- Prefer adding new scenario regressions as JSON contracts under `tests/contracts/` and running them with `tools/runners/run_scenario_contract.py`.
