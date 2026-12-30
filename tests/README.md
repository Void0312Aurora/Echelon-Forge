# Tests README

`tests/` is being consolidated around a small set of reusable runners plus JSON contracts.

## Goals

- Reduce one-off Python regression scripts.
- Keep scenario/test intent explicit in data instead of re-encoding bootstrap logic in every file.
- Make it easier to batch-run related regressions from CI or local shells.

## Current Structure

- `scenario/test_world_resource_bundle.py` also covers the selected Eastern
  metric-terrain closure through ordinary World/Scenario/native Environment
  admission: retained opaque bytes/raw read facts, clean/incremental parity,
  independent native reads/layout/reset and complete selected native branch,
  frame/selection failures
  and native rejection cleanup. It does not select a second logical Field or
  expand the fixed population, Ground runtime or nonadmitting RL setup route.
  Native `environment_fixture_transactions` and `NativeSnapshotExpectation`
  suites cover paired settings/terrain failure atomicity, independent restored
  owners and checkpoint/future parity. Select `--test-case="held overlay history*"`
  in `ef_test` and `ef_composition_evidence_test` for independently loaded
  Eastern metadata, missing original files, exact byte pins, standalone
  rejection, catalog retry, publication freshness and subsequent native steps.
  Ordinary bundle setup never enables the metadata layer.
- `scenario/test_world_group_prefabs.py` verifies retained CSG group bytes through
  the existing World/Scenario consumers: clean/incremental Environment reuse,
  recursive ordinary import facts, exact bundle reads versus existence-only OOB
  prerequisites, identity/frame/conflict failures, and actual native transit
  station publication with an independent World left unchanged. This is not a
  generic relation importer, exact research-source pack or new command authority.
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
  - `runtime/bindings/test_unit_catalog_admission.py` exercises real native
    exact-manifest setup, typed closure, retention/failure and the neutral provider
    in light authoring. `unit_catalog_install_probe.py` is a separate `-I -B`
    installed-wheel consumer of the existing shipped airbase definition, selected
    by both platform wheel jobs. Native doctests select
    `--test-suite=unit_catalog_admission`; resource-backed transfer remains open.
  - `air_combat/weapon_guidance_realism/` intentionally uses five
    `test_*.py` unittest wrappers around capability mixins. See
    `runtime/air_combat/weapon_guidance_realism/README.md` before changing its
    collection pattern or promoting it into a suite.
  - [Event history](runtime/bindings/event_history_install_probe.py) drives a real
    built-in window, retires its source, then checks packet and trace ancestry
    across two independent restores and their next step. The [source suite](runtime/engagement/test_live_engagement_event_capture.py)
    shares this probe; legacy database fixtures test export only. Both wheel
    jobs select it with `-I -B` before optional dependencies. In `ef_test` and
    `ef_composition_evidence_test`, `--test-case="event history*"` covers
    native recorder continuity and refusal. The schema includes 14 lists;
    13 have nonempty producer coverage, not `training_projection_events`.
  - `runtime/bindings/air_policy_install_probe.py` is a separate isolated
    production-wheel consumer, selected on Windows and Linux after installation
    of the existing NumPy/Gymnasium extras. It verifies both installed Air
    release-pinned files against the wheel, constructs the actual maintained
    controller, rejects changed bytes without retiring that loaded instance,
    and submits actions through the installed native facade. It also checks the
    selected Air controller/scheduler checkpoint against an independent restored
     binding, built-in native observation publication/currentness and actual
      installed scripted Joint model/scheduler/queue/delivered-inbox continuation.
      Native Air completion also reaches a selected role-field Policy view through
      reverse transport/current Agency information access; revocation prevents a
      later model call. It is not
    a trained-weight or full qualification claim. It also executes an accepted
    finite Air navigation task after link/endpoint/grant loss and stops at its
    exclusive task deadline. Source/native coverage lives in
    `runtime/simulation/test_joint_air_tasking.py`, including rehost/succession,
    reset, replacement, cancellation and closed-owner fences. The probe also
    selects an independent Agency receiver for same-native execution handoff
    and exercises a separate built-in World checkpoint with an unconsumed
    replacement and delayed report. The new link restores no command rights.
    The probe selects immediate native execution before capture. Separately,
    `runtime/facade/test_runtime_facade_native_branch.py` retains the built-in
    Aircraft's default native delay across restore, without resubmission.
    Source/native tests cover host-prefix replay, retained catalogs, two receivers,
    wind, deadlines, report epochs, relay outages, RNG, stale delivery cursors,
    exact inbox selections and failed admission cleanup. Report and Policy tests
    in `runtime/tasking/test_joint_agency_lifecycle.py` and
    `runtime/tasking/test_air_report_observation.py` cover nested read-only fields,
    contact count without disclosure, malformed records, publisher selection
    despite shared sources, admission clocks and current access. The live Agency
    owner is not copyable. The installed Joint probe and lifecycle tests also
    exercise withdrawal, identical reissue and independent succession choices.
  - `runtime/simulation/test_joint_organization_replay.py` composes the ten bounded
    organization outcomes in one native non-engaging scene and compares recorded
    events and final observations across both orders of live commander Policy
    replacement. Role mismatch preserves the current member; revocation of either
    right during input blocks issue. Only actual attached-link inbox entries are
    eligible for command acceptance or report admission.
    Actual navigation completion feeds reverse transport/current information
    rights and selected role fields; movement changes native sensing and direct
    range reachability, while endpoint loss, withdrawal and reissue of the
    succession grant, and explicit appointment preserve valid
    subordinate tasks. It is not authenticated UI input, true native destruction
    or coordinated checkpoint continuation. After the explicit successor re-command,
    its accepted navigation population is handed to an independently admitted
    executor on the same native owner, without restoring grants or old report
     epochs. A separate two-aircraft test in the same module checks reversed
     provider order, exchanged logical selections with identical command values,
     and two successive World restores with remapped receiver ids. The module
     is selected by authoring qualification; focused owner negatives remain separate.
   - `runtime/tasking/test_command_link_lifecycle.py` verifies exclusive exact-edge
     availability writers, disjoint/overlap and direct-bypass outcomes, complete
     batch prepublication validation, queue/receipt/count isolation and fresh
     authority after reset/restore/fork. `runtime/simulation/test_joint_host_link.py`
     exercises the actual native-range consumer and explicit replacement release;
     the installed Air probe checks the shipped owner boundary separately. These
      are serialized transport Relation operations, not a generic State ACL,
      derived-cache implementation or native physical Relation editor.
      Fixed simple relay routes additionally retain ultimate envelope provenance,
      one end-to-end queue/RNG/delay/TTL, exact checkpoint topology and hop/node
      cancellation/recovery without fallback or authority inference. The actual
      Joint consumer rechecks all hops before slower inbox consumption, including
      an independent restored receiver. Native host-range and Air accepted-task
      tests cover real movement-driven hop loss and ultimate-issuer execution;
      accepted work continues after relay loss. No per-hop packet engine is implied.
      The same module separately repeats a maintained native launch/effects
      destruction of a generic Aircraft host: current empty-sample clock, affected
      queue cancellation, preserved Agency assignments/grants, and task/report
      fences are asserted. The Air installed probe executes that composition
      without source imports. Malformed health gates and mid-step loss publication
      failures remain separate adapter tests; no calibrated lethality, automatic
      succession or task-state transfer is implied.
   - `runtime/tasking/test_air_input_replay.py` exercises the real Air callback /
     binding seam: detached selected input evidence, exact request matching,
     independent cursors, mismatch/exhaustion without live fallback, callback
     failure/recursion, reset-owned lifetime and later rejected candidates/current
     rights. `runtime/tasking/test_decision_runtime_cross_domain.py` additionally
     records actual callback returns and replays them through a freshly admitted
     Air owner into an independent native World, comparing the entire selected
      scalar trajectory and denying input under new revoked rights. It also switches
      the real periodic resource and host-input members at held polls, checks
      cadence mismatch, stale references and callback withdrawal, and returns to
      an independently loaded controller without transferring cache. Both modules
     are selected by authoring qualification; neither restores callback private
     state, authenticates an operator nor transfers native state.
   - `runtime/tasking/test_air_policy_continuation.py` exercises exact scripted
    Air private-model/scheduler/held-output continuation, resource re-admission,
    fresh binding epochs and destination authorization. Its composed native
    branch fixture uses only the existing built-in catalog transfer profile;
      external database transfer remains separate work.
   - `runtime/tasking/test_air_joint_continuation.py` selects one native branch with
     separate admitted-Air and scripted-Joint-controlled aircraft. It compares
     future native/private state, scheduler outputs and real transport/inboxes
     across independent receivers, including release pin/graph/current-right
     failures, source retirement, new Agency grants and receiver cleanup. It
     checks out-of-band polls, resets and deliveries, queue and inbox expiry,
     callback and return-value isolation, and changed receiver values. This
     covers retained catalog selection, not legacy mutable databases, accepted
     task handoff, generic Joint admitted Policies or trained/optimizer state.
    - `runtime/tasking/test_joint_continuation.py` exercises the existing
      scripted Air/StationHold/director composition and its optional admitted
      built-in director, including private controllers,
     scheduler held outputs/cadence, actual pending and delivered inboxes, transport
     RNG/availability and independent receivers. Current authorization is selected
        again. The admitted director additionally checks exact typed output/no
        domain fields, current destination authorization/clock for held output,
        independent fresh epochs, alias refusal and unpublished receiver cleanup.
        `test_air_joint_continuation.py` composes this opt-in director with actual
        native/Air/retained-catalog continuation. Arbitrary admitted Joint
        models/resource/private-state closure remains separate work.
   - `runtime/tasking/test_joint_agency_lifecycle.py` also qualifies organization-only
      history, independent compatible Agency receiver selection, monotonic assignment
      epochs across vacant succession, current grants at restored inbox consumption,
      and delivered-report access rechecked after rehost/retirement/revocation.
      Explicit same-target/scope child grants have strictly decreasing depth,
      live ancestor checks and cascading revocation. Actual Joint routing still
      requires separate graph/transport permission. History restores no command,
      delegation, information or succession rights; report fusion, role subscriptions
      and cross-World/native coordinated continuation remain separate work.
   - `runtime/simulation/test_joint_air_reporting.py` exercises actual Air native
     stepping -> immutable completed status -> reverse opaque transport -> current
      Agency information consumption and two selected role-field Policy views.
      Source selection precedes execution; failed
     step/reset/rehost/retirement cannot relabel earlier output. This is not proof
      of mission success, sensor correctness, generic reporting or report fusion.
    - `runtime/tasking/test_air_report_observation.py` exercises grant-bound roles,
      view versions and field subsets separately from host whole-report reads.
      Rebinding a wider view fails before projection. Same-id narrowing, revocation,
      expiry and source/recipient/successor changes stop later
      callbacks/output; omitted payload/command/geometry never leaks via injected
      context. Report history is not a current native snapshot, and role names
      grant no rights. No subscription/fusion or action endpoint is introduced.
  - `runtime/facade/test_observation_publication.py` exercises actual owner-issued
    observation publications, config/binding lifetime, same-time sequence,
    source mutation/reset invalidation, detached-copy isolation and an explicitly
    selected Experiment numeric packet bridge. Native raw-component, destructive
    restore, move and unsupported-closure evidence lives in the existing
    `observation_publication` suite in `test_native_snapshot_expectation.cpp`.
- Native `ship_motion_publication` in
  [test_ship_motion_publication.cpp](../src/tests/test_ship_motion_publication.cpp)
  qualifies the existing surface-ship owner: private all-ship candidates,
  late-child/invalid-state failure atomicity, table-order-independent station
  feedback, direct kernel retry/reset, ordinary facade quarantine and admitted
  continuation. Existing
  [maneuvering tests](../src/tests/test_ship_maneuvering.cpp) retain closed-form
  and sourced-trial regression coverage. The focused CTest entry carries
  `qualification;native` for Windows qualification; Linux release also executes
  it through the existing aggregate. Catalog-backed receivers independently
  select required profiles; a scalar-only branch is not general catalog transfer.
  [ship_motion_install_probe.py](runtime/bindings/ship_motion_install_probe.py)
  exercises the installed ordinary facade's shipped DDG profile, maritime
  response and independent World intervals, without direct-kernel access.
  Its separate built-in station case also runs in the facade source suite:
  restoring a mutual pair reverses local id order but preserves the logical
  source label. A foreign writer must fail; independent writes and three
  subsequent steps must agree. The legacy database is not the transfer source.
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
  - `test_sb3_checkpoint_resources.py` is light authoring coverage of the actual
    retained ZIP/sidecar owner with inert framework witnesses.
    `test_sb3_checkpoint_loading.py` belongs to the explicit RL-equipped Linux release step:
    it trains local tiny models, executes real load/predict/update and native
    WorldBatch consumption, and checks the migrated test/resume entry. It does
    not skip missing training dependencies or redistribute trained artifacts.
  - `runtime/bindings/sb3_policy_install_probe.py` is a separately selected
    outside-source installed-wheel consumer with RL extras. It verifies installed
    loader bytes against the wheel, locally trains a model and sidecar, then
    checks selection, compatibility, prediction, source replacement and update.
    It also trains an execution model on a shipped scenario and drives a native
    step through the installed, locked leader factory after replacing the ZIP.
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
