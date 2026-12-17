# Tests README

`tests/` is being consolidated around a small set of reusable runners plus JSON contracts.

## Goals

- Reduce one-off Python regression scripts.
- Keep scenario/test intent explicit in data instead of re-encoding bootstrap logic in every file.
- Make it easier to batch-run related regressions from CI or local shells.

## Current Structure

- `composition/`
  - Source-only common value, declaration/reference, dependency-graph, fixed
    overlay, existing-path and named identity contracts.
    Its `native/` project is an independent standalone Kernel source consumer;
    native differential tests require an explicitly built probe rather than a
    fallback to an unrelated repository build. The Windows/Linux core Kernel CI
    rows build that probe and execute the complete source-only directory without
    the native-extension test bootstrap. The JSON rows separately build an
    explicit read-only native JSON path/integer-identity consumer; they do not
    imply a native mutable-path, binary64 writer or Python deepcopy contract.
    Core rows require the separate builtin-only Node identity oracle; scalar
    literals still execute without Node outside that mandatory CI gate.
- `runtime/`
  - Runtime-contract tests grouped by capability domain and shared surface
    under `air_combat/`, `bindings/`, `core/`, `engagement/`, `execution/`,
    `facade/`, `ground/`, `link/`, `mission/`, `multi_agent/`, `naval/`, and
    `navigation/`.
  - `air_combat/weapon_guidance_realism/` intentionally uses five
    `test_*.py` unittest wrappers around capability mixins. See
    `runtime/air_combat/weapon_guidance_realism/README.md` before changing its
    collection pattern or promoting it into a suite.
- `architecture/`
  - Focused structural and behavioral guardrails (`build_system/`,
    `causal_runtime/`, `composition/`, `governance/`, `information_state/`,
    `mechanisms/`, `policy_execution/`, `runtime_contracts/`, `runtime_facade/`,
    `runtime_profiles/`, `structural_boundaries/`, `tasking_contracts/`).
    Select the owning semantic directory or a focused file directly with pytest;
    there is no separate architecture registration manifest.
  - See the [Testing & CI Guide](../docs/guides/engineering/testing_and_ci.md)
    for CI lane routing and local test commands.
- `experiment/`
  - Experiment owner contracts, explicit adapter seams, and maintained runtime
    facade tests. The pure contract tests do not depend on the missing optional
    `ef_runtime_candidate_py` binding, and required source checks and the
    installed-wheel consumer verify its explicit unsupported absence. Its
    preserved native specifications in
    `native_pilot_spec.py` and `runtime_candidate_native_spec.py` are excluded
    from ordinary pytest discovery and maintained CI; select their exact files
    only for an independently reviewed external artifact. A selected missing
    dependency fails explicitly; no skipped specification is credited as a
    required-lane pass. See the [test-selection policy](../docs/guides/engineering/testing_and_ci.md#external-native-candidate-specifications).
- `eval/`
  - Maintained evaluation CLI contracts for policy-loading, runtime-entry, and
    domain baseline probes.
- `training/`
  - Training bootstrap/CLI contracts, active-entry gates, diagnostics-callback
    contracts, and deterministic fault-localization probes.
- `policy/`
  - Policy routing, execution-policy surface, auxiliary training updates,
    event-timing labels, grouped-stopping loss, bootstrap, and control-config
    regression tests.
- `world_batch/`
  - Batch kernel and vec-env adapter tests.
- `scenario/`
  - Scenario compiler, environment substrate/projection contracts, scenario
    generation contracts, and spatial-query tests.
- `leader/`
  - Leader tasking profile, command-field projection, phase-control, and
    runtime-control tests.
- `runners/`
  - Batch runners for grouped JSON contract suites.
- `support/`
  - Shared paths, source-text readers, fakes, and fixtures. Helpers with real
    consumers remain shared; wrappers that only forward production imports do
    not create a second test-facing API.
- `contracts/`
  - Maintained JSON specs for contract-driven regressions, grouped by category.
  - Historical specs retained only for provenance belong under `archive/contracts/`, not this root.
- `archive/`
  - Historical test assets retained for provenance only.
  - These files are not active pytest or JSON contract coverage until moved back into a maintained test surface and selected for execution.
- `suites/`
  - Explains direct workflow/CTest selection and the maintained smoke inputs.
  - See the [Testing & CI Guide](../docs/guides/engineering/testing_and_ci.md).
- `gpu/`
  - GPU runtime binding and CUDA integration regression tests. Aligned with `src/gpu/` and Python GPU bindings.
  - GPU tests are gated behind `EF_ENABLE_CUDA_EXPERIMENTS` by default; they should skip gracefully when CUDA is unavailable.
- `scenarios/`
  - Reusable scenario fixtures when inline JSON is not practical, for example imported prefab dependencies.

Standalone Python tests should now be the exception, not the default.

Manual one-off probes should not live at the top level of `tests/`.
If a file is primarily for human inspection rather than automated regression,
prefer `tools/diagnostics/` for maintained diagnostics; legacy or manual probes
kept only for reference should be deleted (git history is the archive).

When a standalone test is needed, prefer:

- one focused file per runtime or adapter boundary
- small internal support modules under `tests/` for shared fakes/builders
- direct package imports instead of single-file compatibility shims

## Implementation Entry Points

- Contract execution logic now lives in [python/testing/contracts/](../python/testing/contracts).
- Scenario-side bootstrap logic used by tests now lives in `python/scenario/compiler/` and `python/scenario/runtime/`.
- Raw batch scenario setup diagnostics wrappers have been removed; tests should import maintained setup helpers from `python/scenario/runtime/` directly.

## Contract Types

- `loader_command_chain`
  - Validates `TaskOrder -> LeaderIntent -> PilotReport -> MissionCommand` initialization and kernel sync.
- `route_generator`
  - Validates generated waypoint routes, geometry, reachability budget, mode cycling, and world-yaw behavior.
- `unit_regression`
  - Validates pure-Python controller/config/loader/wrapper handoff logic without needing full scenario stepping.
  - Also hosts parameterized leader-task generalization checks that mutate C2 task inputs and validate emitted mission-command behavior.

Contract execution lives in [python/testing/contracts/](../python/testing/contracts).

## Contract failure policy

Selected contracts require completed assertions. `PASS`/`FAIL`/`SKIP` results
are reported; selected skips fail unless `--allow-skips` explicitly permits them.
Failed assertions always fail. Empty directories, empty suites, and stale paths
also fail. Select files, directories, or the maintained smoke suite explicitly;
directory location does not confer calibrated physical acceptance.

## How To Run

Run one contract directly:

```bash
source tools/maintenance/cmo_env.sh
cmo_python tools/runners/run_scenario_contract.py \
  --spec tests/contracts/chain/loader_command_chain_takeoff_to_landing.json
```

Run multiple contracts in one call:

```bash
source tools/maintenance/cmo_env.sh
cmo_python tools/runners/run_scenario_contract.py --spec \
  tests/contracts/route_generator/route_generator_v1.json \
  tests/contracts/route_generator/route_generator_waypoint_modes.json
```

Run the maintained contract smoke suite:

```bash
source tools/maintenance/cmo_env.sh
cmo_python tools/runners/run_scenario_contract.py --suite tests/smoke/ci_contract_suite.json
```

Select directories without a separate batch registry; overlapping paths run once:

```bash
cmo_python tools/runners/run_scenario_contract.py --isolation subprocess --spec tests/contracts/chain tests/contracts/unit
cmo_python tools/runners/run_scenario_contract.py --spec tests/contracts/route_generator
cmo_python tools/runners/run_scenario_contract.py --isolation subprocess --spec tests/contracts/unit/kernel
```

The following explicit shared-process run intentionally rechecks four comm contracts
after isolated unit execution, to expose process-global state leaks:

```bash
cmo_python tools/runners/run_scenario_contract.py --isolation same-process --spec tests/contracts/unit/comm/task_order_common_core_defaults.json tests/contracts/unit/comm/scenario_loader_common_core_semantics.json tests/contracts/unit/comm/task_order_and_mission_link.json tests/contracts/unit/comm/scenario_loader_mission_semantics.json
```

The maintained authoring-owner qualification suite is a separate affected
behavior selection on both Linux release and Windows native qualification.
Use the same runner and explicit manifest
`tests/smoke/ci_authoring_qualification_suite.json` with
`--pytest-args -ra -m 'not static_check' --junitxml=authoring-qualification.xml`
after building the native extension. Production-wheel jobs independently
exercise the installed authoring owners with source manifests as data.
This supplements the ordinary smoke and standalone common Kernel lanes.

Run the maintained repository smoke suite:

```bash
source tools/maintenance/cmo_env.sh
cmo_python tools/runners/run_pytest_suite.py --suite tests/smoke/ci_smoke_suite.json --pytest-args -m 'not static_check'
```

Pytest suite manifests may list directories, files, or pytest node IDs such as
`tests/architecture/build_system/test_ctest_lane_labels.py::test_explicit_ctest_build_does_not_fall_back_to_a_discovered_build`.
Use node IDs when only a smoke-safe subset of a broad guard file should gate CI.
CI smoke should prefer explicit files or node IDs over directory entries so new
tests are promoted intentionally. Static-only checks use the separate workflow
selection, not smoke registration; mixed modules retain their behavioral cases.

If a smoke path is moved during a refactor, update
`tests/smoke/ci_smoke_suite.json`. CI smoke and top-level smoke commands should
reference the suite runner instead of duplicating its individual test-file paths.
Focused local checks use direct pytest selections, not another registry.

Coverage uses direct pytest selections, independently of smoke membership;
the existing `--suite` mode remains available. Retained reports must contain
executed source lines, not merely tool output. See the
[coverage evidence guide](../docs/guides/engineering/testing_and_ci.md#4-retained-coverage-evidence)
for the scheduled selection, instrumentation, empty-run failures, and local
diagnostic options.

## Tests, Checks, and Audits

- **Tests** assert runtime, adapter, or contract behavior in the owning capability
  directory, using pytest, native CTest, or JSON contract runners as appropriate.
- **Checks** assert source structure, dependency direction, generated-schema
  freshness, or another engineering invariant. Architecture checks live in
  `tests/architecture/<owner semantic directory>/` and run directly with pytest.
- **Audits** review engineering state, provenance, or release evidence. Record
  their scope and findings separately from executed test/check results; use
  workflow commands and configured CTest inventory directly when reviewing CI.

These describe the purpose of a verification surface, not pytest marker tiers
or a registration chain. Root pytest discovery stays `testpaths = ["tests"]`.
For a focused architecture check, select its semantic owner:

```bash
source tools/maintenance/cmo_env.sh
cmo_python -m pytest tests/architecture/information_state -q
cmo_python -m pytest tests/architecture/runtime_facade -q
```

Choose source-only or native setup for the selected tests. Only explicitly
selected files or node IDs enter `tests/smoke/ci_smoke_suite.json`; the runner
checks base-file existence before passing node IDs to pytest. Broad scans,
package generation, and artifact/admission checks are focused local work unless
a workflow explicitly executes them. Release CI discovers marked architecture
source checks, not every architecture behavior test.

See the [Testing & CI Guide](../docs/guides/engineering/testing_and_ci.md)
for the five CI lanes and full local verification workflow.

## Dependency Notes

- `gymnasium` is optional in this workspace.
- Active maintained contract batches should avoid raw `UniversalEnv` construction. Historical raw-env specs were retired from the tree during test-system consolidation and remain recoverable from git history.
- Kernel-only contracts such as `loader_command_chain` and route-generator checks can run without `gymnasium`.

## Authoring Guidance

Prefer a JSON contract when the regression is mainly:

- one scenario
- one reset/step/check flow
- deterministic numeric or structural assertions
- repeated `repo_root/build/PYTHONPATH` bootstrap

Prefer a standalone Python test only when you truly need:

- custom iterative control flow
- heavy monkeypatching
- nontrivial mocking that cannot be captured by a small dummy contract harness
- richer diagnostics than a contract can reasonably encode

## Capability-Oriented Test File Standard

Test files are capability or contract containers, not receipts for subprojects,
work packages, stages, or one-time review processes. A new test file should
exist only when it owns a stable functional surface or a materially different
execution model.

Prefer one semantic file that covers a capability with multiple scenarios,
using test functions, parameterization, fixtures, and shared helpers inside the
file. Do not create a new file merely because a task, residual item, stage,
candidate, or archived work package needed an extra checkpoint.

A proposed standalone file should pass at least one of these tests:

- It guards a new capability boundary that does not naturally fit an existing
  file.
- It needs a different runner, environment tier, generated artifact lifecycle,
  or fixture shape from the existing capability files.
- Splitting it prevents an existing file from becoming a broad mixed-surface
  guard with unrelated setup or failure semantics.

Otherwise, add the scenario to the existing capability file. Small files with
fewer than three to five tests should be treated as merge candidates unless
they have a distinct execution tier, expensive setup, or intentionally isolated
failure policy.

Consolidate files when they share most of their imports, tool entry points,
artifact roots, retained-manifest logic, fail-closed semantics, or CI/local
suite tier. If a capability file grows too large, split it by capability
sub-surface, not by project code name or task number.

Historical identifiers such as `A2`, `WP`, `RES`, `TP21`, `BEC-O`, and
`Stage B/C` belong in test names, parameter IDs, comments, fixtures, or task
docs only when traceability requires them. Filenames should stay semantic:
prefer forms such as
`test_<capability>_<contract|governance|admission|guardrails|validation|artifacts>.py`.

Promotion into CI should use explicit workflow selections or the maintained
smoke manifests. Focused local runs select owner directories, files, or node IDs
directly. Do not create a new physical file just to make promotion or exclusion
easier.

## Naming Conventions

- `tests/contracts/route_generator/*.json`
  - Route generation and route geometry regressions.
- `tests/contracts/chain/*.json`
  - Command-chain and kernel-sync regressions that exercise maintained loader/runtime wiring.
- `tests/contracts/unit/**/*.json`
  - Pure logic, controller, loader, and config regressions.
- `tests/contracts/unit/comm/*.json`
  - Command-link, task-order, leader-intent, and leader-phase-manager regressions.
  - Includes common-core baseline contracts plus compatibility air-specific comm/tasking contracts.
- `tests/contracts/unit/kernel/*.json`
  - Kernel-driven flight regressions that step `SimulationKernel` directly with scripted pilot inputs.
  - Also hosts simulation guardrails for repeatability, sign consistency, coarse physical plausibility, and small parameter-scan realism checks.
  - Treat stable guardrails as gate candidates and compact realism scans as supplemental or diagnostic until metadata/manifest failure policy says otherwise.
- `tests/contracts/unit/env/*.json`
  - Environment helper and leader-training-env contracts that validate env-side setup, randomization, scripted/frozen model guards, and phase/curriculum behavior without living under a full scenario env tree.
- `tests/contracts/unit/ground/*.json`
  - Ground profile, common-core, task-order, and support-relationship contracts for the early ground tasking/bootstrap lane.
- `tests/contracts/unit/scenarios/*.json`
  - Scenario-template and geometry regressions that validate static JSON content without stepping an env.
- `tests/contracts/unit/training/*.json`
  - Training/bootstrap regressions such as safe action-bias initialization.
- `tests/contracts/unit/wrappers/*.json`
  - Scripted wrapper mode selection, controller handoff, and residual-cap regressions.
- `tests/contracts/unit/world_model/*.json`
  - Replay-buffer and world-model dataset regressions.

## Current Contract Folders

- `tests/contracts/chain/`
  - Command-chain and kernel-sync contracts.
- `tests/contracts/route_generator/`
  - Route generation geometry and budget contracts.
- `tests/contracts/unit/controllers/`
  - Scripted controller logic contracts.
- `tests/contracts/unit/comm/`
  - C2/tasking/command-link contracts for task orders, leader intent, pilot reports, and leader phase transitions.
  - Common-core baselines now live here alongside legacy air-specific contracts while the directory is being split into common-first families.
- `tests/contracts/unit/config/`
  - Config resolution contracts.
- `tests/contracts/unit/env/`
  - Environment-helper and leader-training-env unit contracts.
- `tests/contracts/unit/ground/`
  - Ground-specific profile/tasking/common-core contracts for the early ground lane.
- `tests/contracts/unit/kernel/`
  - Direct `SimulationKernel` flight regressions for takeoff, ground roll, and stable-flight control laws.
  - Also hosts core simulation guardrails for repeatability, sign consistency, coarse physical plausibility checks, and compact realism parameter scans.
  - Current batch execution does not distinguish gate and diagnostic semantics; selected `sim_kernel` contracts still hard-fail until a metadata/manifest layer exists.
- `tests/contracts/unit/naval/`
  - Naval-specific unit/runtime contracts that validate ship/domain semantics without relying on a separate env contract tree.
- `tests/contracts/unit/scenarios/`
  - Static scenario/template geometry checks that validate mission JSON assumptions.
- `tests/contracts/unit/training/`
  - Training-time helper contracts that do not need full scenario stepping.
  - Includes leader-task parameter generalization contracts that vary CAP-task inputs and check mission-code reasonableness.
- `tests/contracts/unit/wrappers/`
  - Wrapper/controller handoff contracts driven by dummy observations and loader phases.
- `tests/contracts/unit/world_model/`
  - Replay/dataset contracts for offline or imitation-learning support code.

Static repository checks use `static_check`; use `--pytest-args -m "not static_check"` for behavior-only smoke. The release workflow lists the native-independent static selection explicitly and writes a separate JUnit report. Marker filtering alone does not prevent native imports.
