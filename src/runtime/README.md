# `src/runtime` Boundary

`runtime/` holds the maintained application-layer C++ runtime contract. It organizes the lower-level owners and APIs from `core/` into interfaces that the frontend, training environment, and binding layer can depend on for the long term.

Current runtime documentation should use a multi-domain/common-first stance:
air execution is the mature path, naval tasking/engagement evidence is exposed
through maintained contracts and facade packets, and ground is setup/evidence
aware only. Do not describe a full ground runtime here until the lower-level
owner and schema exist.

## Allowed

- Stable request/result types.
- Host-neutral composition ingestion, validation, scoped lifecycle ownership,
  and deterministic rollback/teardown outside the simulation step path.
- Facade, capability query, and batch runtime operation entry points.
- Combined calls to `core/engine` and `core/mission`.
- Common command/tasking contracts, air/naval maintained slices, ground-bootstrap setup evidence, and engagement evidence exports.

## Forbidden

- ECS system implementation.
- Python/nanobind bindings.
- Training scripts, scene loading scripts, or CLI.
- GPU exact-step semantic replacement.
- Ground movement, sensing, fires, damage, or full ground-domain runtime behavior.

## Subdirectory Conventions

- `contracts/`: Stable DTOs and authority contract validators shared across facade, engine, composition, and bindings; must not pull in engine or facade headers.
- Byte hashing is owned by the standalone [native kernel](../../native/kernel/README.md)
  (`echelon_forge/kernel/hash.h`); Runtime retains canonicalization and identity policy.
- `composition/`: Runtime admission, factory identity and lifecycle-plan lowering over the real kernel catalog/session; no duplicate transaction or handle owner.
- `providers/`: Native provider catalogs and composition-root adapters binding admitted native implementations to `ef_core`.
- `facade/`: Current maintained typed runtime facade (`ef_facade` / `ef_facade_backend`) and isolated experimental CUDA-resident backend sources under `facade/internal/cuda_resident/`.
- `compatibility/`: Narrow visual-observation facade compatibility helper (`runtime_facade_visual_observation.*`) compiled into the production facade-only binding slice.

(The former non-production dark/shadow host tree `src/runtime/host/` was retired in PR `#356` and remains recoverable only in Git history.)

## Current Entry Points for Reading

- [contracts/README.md](contracts/README.md)
- [Standalone native kernel](../../native/kernel/README.md)
- [composition/README.md](composition/README.md)
- [providers/README.md](providers/README.md)
- [facade/README.md](facade/README.md)

## Current File Locations

- `contracts/`
  - `world_batch_contracts.h`, `engagement_contracts.h`, `platform_capability_contracts.h`, `authority/runtime_authority_contract.h`
  - `composition/composition_json.h`, `composition/composition_identity.h`: read-only Runtime ingestion/identity over the optional kernel structural reader; authority links this target, not the lifecycle adapter.
- `../../native/kernel/`
  - `include/echelon_forge/kernel/hash.h`, `src/hash.cpp`
- `composition/`
  - `runtime_factory.h`, `lifecycle_adapter.h`, `composition_validation.cpp`
- `providers/`
  - `default_simulation_provider_catalog.h`, `default_simulation_provider_catalog.cpp`
- `facade/`
  - `runtime_facade.h`, `runtime_facade.cpp`, `runtime_facade_types.h`
- `compatibility/`
  - `runtime_facade_visual_observation.h`, `runtime_facade_visual_observation.cpp`

## Migration Notes

The #558 K2 foundation is independently consumable without Runtime. The byte
hashing leaf and all maintained native callers have moved to that single owner;
the former `runtime/crypto` implementation is retired. Runtime production now
lowers domain DTOs into prepared kernel plans, using kernel catalog, borrowed
services and lifecycle sessions on both static and shared backend routes. The
old mixed `ef_composition` implementation and internal include paths are retired.
Read-only `ef_runtime_composition_contracts` is below authority;
`ef_runtime_composition_adapter` owns Runtime admission/replacement policy above
the kernel. The migration is
[accepted](../../docs/reference/architecture/composition_migration.md#migration-disposition);
that record is historical and does not validate later changes.
Adding generic facilities does not grant new execution authority or change
Runtime v1 canonical bytes, signed-int64 parsing or persisted-reader policy.

New mainline capabilities should first take the form of a facade request/result, then be bound by Python or other interface layers. Do not let external callers continue to expand their direct dependency on `WorldBatchRuntime` or `SimulationKernel`.

## WorldBatchRuntime Fault Isolation Boundary (#429)

- **Fail-closed batch fence:** Maintained batch entry points (`step_batch`, `step_worlds`, batch command/observation queries, `composition_diagnostics`) remain fail-closed whenever any world in the generation is unhealthy; partial batch continuation is never implicit.
- **Explicit per-world inspection and recovery (localized faults only):** When faults are localized to specific worlds (no unlocalized global failure and no terminal native-pipeline condition), callers may inspect `world_healthy(i)` / `world_failure_reason(i)`, advance unaffected healthy siblings explicitly through `step_world_isolated(i)`, and recover failed worlds individually via `reset_world(i, seed)` (restoring batch health once all worlds recover).
- **Unlocalized global failure fence:** When a batch-level or worker-dispatch operation throws without establishing per-world health (`global_batch_failure_`), `world_healthy(i)` reports unhealthy and both `step_world_isolated(i)` and `reset_world(i, seed)` fail closed until a full `reset_batch()` restores the entire batch.
- **Deterministic concurrent bookkeeping:** Parallel worker step failures are captured into independently addressable per-world slots and aggregated serially after worker join in ascending world-index order; `batch_failure_reason()` deterministically selects the lowest-index failing world unless a global dispatch error occurred.
- **Terminal native-pipeline fence:** Any world with an unfinished native Flecs callback/pipeline (`has_unfinished_native_pipeline()`) makes the entire host unrecoverable (`batch_requires_host_recreate() == true`); `step_world_isolated()`, `reset_world()`, and `reset_batch()` all fail closed across every sibling world until host process recreation.

## Compatibility Shell Sunset Inventory (#429)

Remaining runtime compatibility shells tracked for staged retirement:

| Surface | Location | Maintained Replacement | Retirement Gate |
| --- | --- | --- | --- |
| Visual observation facade compatibility | `src/runtime/compatibility/runtime_facade_visual_observation.*` | Maintained facade packet / GPU visual binding pipeline | Retire after all facade-only visual consumers migrate off compatibility rendering |
| Visual binding scene compatibility | `src/core/engine/world_batch_visual_binding_compatibility_*` | Candidate-id-driven `collect_visual_binding_compatibility_scenes_from_candidate_ids_batch` | Remove deprecated `environment` raw pointer field and raw escape hatch |
| Tasking/command compatibility shells | `*_compatibility_shell*` conversions in `src/runtime/contracts/world_batch_contracts.h` (`mission_command`, `task_order`, `leader_intent`, `pilot_report`) | Maintained batch contracts (`*_maintained_batch_contract`) | Retire once Python/legacy binding tests drop direct shell conversion hooks |
| Frozen compatibility manifest chunks | `src/runtime/contracts/composition/default_compatibility_manifest.v1.generated.h` | Per-domain modular manifests (`system_contribution_registry`, #392) | Keep pinned for certified release qualification profiles; do not expand for new dev domains |
