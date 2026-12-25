# Echelon Forge — Architecture Overview (2026-12)

This is the single-page living architecture reference for the maintained Echelon Forge codebase. Follow the [documentation authority rule](../README.md#authority-rule): live code, configurations, and execution evidence establish what the software currently does (descriptive authority), while accepted ADRs, standards, and contracts establish what implementations are expected to satisfy (normative authority); resolve mismatches explicitly rather than assuming either side silently wins.

## 1. System Topology

Echelon Forge separates the **authoritative native C++ simulation engine** from **optional Python/RL policy consumers**. Both direct simulation runs and RL training cross the same C++ `RuntimeFacade` boundary:

```text
scenario JSON + unit database + training/experiment config
  -> python/scenario/compiler & python/scenario/runtime
  -> python/simulation backend selection
       |-- facade_batch (default no-RL simulation, demos, scripted runs, replay)
       |     -> ef_py (nanobind) -> RuntimeFacade (ef_facade)
       |     -> Mission / Episode + SimulationKernel / WorldBatchRuntime (ef_core)
       |     -> Flecs systems -> models / components / content (ef_content)
       |
       +-- world_batch / WorldBatchVecEnv / CooperativeWorldBatchVecEnv (RL path)
             -> the same ef_py -> RuntimeFacade -> ef_core truth boundary
             -> gym_envs/observation_view & python/rl -> train.py / tools/eval
```

- **Simulation independence:** `facade_batch` runs without Gymnasium, Stable-Baselines3, or PyTorch. `world_batch` provider assembly belongs to `python.rl.runtime.simulation_provider`; the neutral simulation registry does not import RL to discover it. The diagram shows runtime routes, not reverse import permissions.
- **Canonical truth:** The fixed-step CPU ECS runtime (`SimulationKernel` / `WorldBatchRuntime` on `flecs`) is the sole owner of world state, physics, sensing, engagement, damage, and episode termination.
- **Opt-in GPU helpers (`src/gpu/`):** Provide experimental/research CUDA kernels and packet helpers gated behind `EF_ENABLE_CUDA_EXPERIMENTS=ON`; they never silently replace canonical CPU stepping.

## 2. Native C++ Layering & Build Targets

Dependency direction is strictly one-way (enforced by `tests/architecture/governance/test_cpp_include_direction.py`):

```text
src/interfaces/python  (ef_py nanobind module — conversion & error mapping only)
  -> src/runtime/facade      (ef_facade static / ef_facade_backend shared)
    -> src/core/mission      (ef_core — mission objectives, rewards, episode control)
    -> src/core/engine       (ef_core — SimulationKernel, WorldBatchRuntime, pure state codec)
      -> src/systems         (Flecs per-tick systems: physics, sensing, combat, air/naval/ground)
        -> src/models        (replaceable control, sensor, guidance, effects, unit factories)
        -> src/components    (ECS components, command/tasking/platform DTOs)
        -> src/content       (ef_content — static schemas, JSON unit & weapon loaders)
```

Key native units in `CMakeLists.txt`:

- `ef_kernel` / optional `ef_kernel_json` — independently configurable C++20
  [generic foundation](../../native/kernel/README.md), below Runtime and the
  engine. Core has standard-library dependencies only; the JSON backend is
  private. Domain authority, canonical identity policy and Runtime DTOs stay
  with their owners. Runtime production uses the kernel catalog, borrowed
  services and lifecycle session; no second generic Runtime engine remains.
- `ef_runtime_composition_contracts` — read-only Runtime DTO ingestion,
  canonical identity, projection and evidence; authority consumes this target.
- `ef_runtime_composition_adapter` — Runtime factory identity, domain admission
  and lowering into prepared kernel plans; used by static and shared production
  hosts, independent of engine/provider publication. The mixed `ef_composition`
  archive is retired.
- `ef_content` — content schemas, unit/sensor/weapon database loaders.
- `ef_core` — `SimulationKernel`, `WorldBatchRuntime`, mission/episode runtime, geometry queries, and pure world/scenario state serialization (`src/core/engine/native_world_state_codec.cpp`, `src/core/engine/native_scenario_settings_codec.cpp`).
- `ef_facade` / `ef_facade_backend` — typed C++ `RuntimeFacade` contract and authority contracts.
- `ef_py` — `nanobind` Python extension exposing `ef_facade` + bound DTOs to Python.
- `ef_test` — C++ unit & integration test executable (`ctest -R ef_test_all`), including direct codec round-trip tests (`src/tests/test_native_world_state_codec.cpp`).

> **Note on retired scaffolding (PR #356, 2026-12):** The former non-production dark/shadow host (`src/runtime/host/`), file/artifact ledgers, rollout gates, and `EF_ENABLE_TRAINING_RUN_RECORDER` shells were removed. Pure deterministic state serialization (`serialize_native_*` / `restore_native_*`) was retained directly in `src/core/engine/`.

## 3. Core Engineering Invariants (Live Gates)

The repository checks engineering invariants in the owning semantic directories
under `tests/architecture/`, alongside native behavioral tests. Select a focused
owner directly (for example, `cmo_python -m pytest tests/architecture/information_state -q`);
there is no architecture-wide registration manifest or implied full-tree CI gate.
Source dependency gates observe the source graph against the normative owner
policy; configured targets, compiler/include and link closure are independent
validation evidence:

| Invariant | What it prevents | Enforcement |
| --- | --- | --- |
| **C++ include direction** | Upward/cyclic leaks across `content`, `components`, `systems`, `core`, `runtime/facade`, `interfaces/python` | `tests/architecture/governance/test_cpp_include_direction.py` |
| **Python layer boundaries** | `python/scenario` or neutral `tasking_contracts` pulling in `gym_envs`/`python/rl`; unreviewed dependency drift | `tests/architecture/governance/test_python_dependency_boundaries.py` |
| **G4 world-truth isolation** | Observation/reward consumers reading raw `truth.*` fields instead of `gym_envs/observation_view.py` | `tests/architecture/information_state/test_information_layer_declarations.py`, `test_raw_truth_read_ban.py`, and `test_truth_reader_classification.py` |
| **Deterministic RNG draws** | Raw Flecs entity ID arithmetic or private `splitmix64` copies outside `src/core/interfaces/stochastic_draw.h` | `tests/architecture/structural_boundaries/test_stochastic_draw_guard.py` |
| **Pure state codec round-trip** | World/scenario serialization breaking entity parent/child hierarchy or state parity | `src/tests/test_native_world_state_codec.cpp` (`ef_test`) |
| **DTO schema freshness** | Drift between C++ X-macro DTO definitions and generated schemas | `tests/architecture/governance/test_dto_schema_freshness.py` |
| **Runtime facade boundary** | Bypassing `RuntimeFacade` or re-introducing `UniversalEnv` raw-kernel construction | `tests/architecture/runtime_facade/`, `tests/architecture/tasking_contracts/` |

## 4. Python Layer Layout

- `python/composition/` — stdlib-only JSON/Tasking snapshots, immutable declaration metadata with owner ordinals, exact-reference binding, finite dependency ordering, fixed JSON/Contract overlays, existing-only paths and named identity byte mechanics. Mutable host registries share private keyed mechanics; domain admission, profile selection, cloning and execution policy stay with their owners.
- `python/runtime_contracts/` — five existing Authority kind/owner/field declarations emit both Authority schemas and the native exact-field/owner table. Semantic validators remain independent; completing their tool ownership migration is a separate responsibility.
- `python/scenario/` — scenario compilation, environment substrate/projection, force-package/CSG composition, runtime instantiation.
- `python/simulation/` — backend selection (`facade_batch`), no-RL demos, replay/export helpers.
- `python/tasking_contracts/` — neutral stdlib-first command/tasking/runtime protocol layer shared across domains.
- `python/rl/` — `WorldBatchVecEnv`, `CooperativeWorldBatchVecEnv`, leader runtime, PPO/HMoE policy utilities, action/observation bridges.
- `python/training/` — `train.py` bootstrap, CLI resolution, resolved experiment input lock (`python/training/input_lock.py`).
- `python/experiment/` — experiment definition contracts and matrices.
- `python/testing/` — reusable JSON contract runner implementation (`python/testing/contracts/`).
- `gym_envs/` — `observation_view.py` (declared G4 truth-read owner), `scenario_loader/`, `leader_env.py`, environment wrappers.

## 5. Availability and Support Boundaries

The platform is in active pre-release development. Its architecture and
maintained implementation are substantial, but neither an accepted direction
nor an implementation in the current tree establishes a product release.
Read the scope of each owner contract independently of its implementation
evidence:

- **Design / proposed:** intent or a reviewed direction, not an implementation.
- **Experimental / prototype:** deliberately limited development or research
  paths, not general use claims.
- **Implemented, bounded:** actual owner and usage path with identified checks.
- **Qualified at a stated revision/artifact:** completed execution evidence for
  that specific revision, artifact, environment and check scope.
- **Released / supported:** an explicit published artifact and support commitment
  for the stated interfaces, formats, dependencies and platforms. A versioned
  shape, package version, CI artifact or historical review release is not such
  a commitment by itself.

The following provides a cross-layer orientation, not a second capability
registry or a test receipt. The source and evidence paths were inspected on
[main@94dd716](https://github.com/Void0312Aurora/Echelon-Forge/tree/94dd7161944e4fb8db97bee4327f31d643148d95)
(2026-12-24); listing a check does not assert a fresh pass. Domain status and
domain milestones remain in the [domain roadmap](../domains/status_and_roadmap.md).

| Platform layer | Present bounded implementation and evidence route | Limits / direction |
| --- | --- | --- |
| C++ foundation | [Kernel targets and contracts](../../native/kernel/README.md), including an independent [source consumer](../../native/kernel/consumer/), [behavior tests](../../native/kernel/tests/) and optional JSON support | Source/build-tree targets; neither an installed SDK nor a cross-release ABI. [#558](https://github.com/Void0312Aurora/Echelon-Forge/issues/558) and [#611](https://github.com/Void0312Aurora/Echelon-Forge/issues/611) own foundation evolution and the public usage example. |
| Composition, Runtime, and owner identity | [Runtime composition producer](../../python/simulation/composition/README.md), independent native admission, [RuntimeFacade](../../src/runtime/facade/README.md), [public identity contracts](../../src/runtime/contracts/README.md) and their [composition](../../tests/architecture/composition/) / [owner identity](../../tests/runtime/bindings/test_runtime_public_owner_identity.py) checks | Same-build identity value types, detached maintenance artifacts and operation-scoped actual-owner checks are distinct. They do not establish generic entity access, retained/concurrent leases, cross-process authority or blanket transfer. The broader World/Dynamics and Agency/Information directions remain owned by [#545](https://github.com/Void0312Aurora/Echelon-Forge/issues/545) and [#549](https://github.com/Void0312Aurora/Echelon-Forge/issues/549). |
| Scenario, content and resource authoring | [ScenarioCompiler](../../python/scenario/compiler/service.py), [environment substrate](../../python/scenario/environment_substrate/), [content owners](../../python/content/) and [scenario](../../tests/scenario/) / [content](../../tests/content/) checks | Bounded compiler, projection and resource verification; a catalog or schema is not a general World-generation or distribution service. [#545](https://github.com/Void0312Aurora/Echelon-Forge/issues/545) and [#564](https://github.com/Void0312Aurora/Echelon-Forge/issues/564) own the broader obligations. |
| Consumer and bindings | [Non-RL facade backend](../../python/simulation/facade_batch.py), [its behavioral checks](../../tests/runtime/simulation/test_facade_batch_backend.py), [binding modes](../../src/interfaces/python/README.md) and optional RL consumers | Maintained Typed RuntimeFacade usage is not a comprehensive Consumer SDK. The raw source/diagnostic binding surface is not the production surface; RuntimeCapabilities is a backend/fidelity support projection, not general public capability discovery. See [#636](https://github.com/Void0312Aurora/Echelon-Forge/issues/636) for the general-purpose SDK and versioned public contract direction. |
| Source and wheel distribution | [Package build configuration](../../pyproject.toml), [archive and isolated install probes](../../tests/architecture/build_system/) and [existing CI](../../.github/workflows/ci-smoke.yml) | Existing Linux and Windows qualification routes verify selected artifacts; this table does not assert completion for a particular checkout or platform. Artifact qualification and publication are distinct; see the [release policy](../specifications/engineering/release_and_dependency_policy.md). |
| Experiment and training | [Experiment definitions, resolved inputs and session adapter](../../python/experiment/), [training owner](../../python/training/README.md) and [experiment checks](../../tests/experiment/) | Existing scoped session and evidence contracts do not establish a durable execution service or an independently shipped runtime-candidate backend. The historical external candidate is [explicitly unsupported](../guides/engineering/testing_and_ci.md#external-native-candidate-specifications); optional training dependencies and external inputs are separate from a base install. |
| Engineering, tooling and verification | [Tools owners](../../tools/README.md), [test owners](../../tests/README.md), the invariants above and [CI lanes](../guides/engineering/testing_and_ci.md) | Architecture/source checks, compiled/link checks and actual behavior/installed-artifact checks provide distinct evidence. No whole-platform or release qualification follows from one focused pass. |

Do not promote review- or candidate-only evidence to current main or general
capability status. In particular, the
[December 2026 integrated qualification audit](https://github.com/Void0312Aurora/Echelon-Forge/issues/545#issuecomment-7988623760)
records scoped receipts at its named baseline, not final closure of #545,
#549 or #564. Follow the live issue ledgers for current accepted decisions,
unmerged work, residuals and original exit criteria. Their full obligations
and the #636 SDK work remain independent of community-facing documentation.

For supported versus internal/diagnostic, same-build, experimental and
versioned external interfaces, use the
[compatibility lifecycle](../../CONTRIBUTING.md#compatibility-lifecycle)
and the owning contract. Do not infer source API, native ABI, protocol,
serialized-data or semantic compatibility simply from a visible symbol.

## 6. Where to Go Next

- Specialized contracts & proposals: [docs/architecture/standards/README.md](standards/README.md); general engineering and accepted decisions: [documentation map](../README.md)
- Information-state truth-leak reference inventory (documentation, not a live test authority): [docs/architecture/reference/information_state_truth_leak_inventory.md](reference/information_state_truth_leak_inventory.md)
- Domain maturity & roadmap: [docs/domains/status_and_roadmap.md](../domains/status_and_roadmap.md)
- Build, testing & CI lanes: [Testing & CI Guide](../guides/engineering/testing_and_ci.md)
- Task-to-owner lookup: [Code Navigation](../reference/architecture/code_navigation.md)
- Composition implementation: [owner reference and accepted migration disposition](../reference/architecture/composition_migration.md) ([中文](../reference/architecture/composition_migration.zh.md)); scope remains governed by the accepted owner contracts.
- Detailed C++ directory boundaries: [src/README.md](../../src/README.md)
