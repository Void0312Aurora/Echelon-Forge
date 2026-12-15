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
- `composition/`: Isolated host-neutral composition ingestion, provider catalog, transaction, scope generation, typed-handle, and teardown owner.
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
- `../../native/kernel/`
  - `include/echelon_forge/kernel/hash.h`, `src/hash.cpp`
- `composition/`
  - `composition_json.h`, `provider_catalog.h`, `composition_runtime.h`
- `providers/`
  - `default_simulation_provider_catalog.h`, `default_simulation_provider_catalog.cpp`
- `facade/`
  - `runtime_facade.h`, `runtime_facade.cpp`, `runtime_facade_types.h`
- `compatibility/`
  - `runtime_facade_visual_observation.h`, `runtime_facade_visual_observation.cpp`

## Migration Notes

The #558 K2 foundation is independently consumable without Runtime. The byte
hashing leaf and all maintained native callers have moved to that single owner;
the former `runtime/crypto` implementation is retired. Composition lifecycle,
domain DTO lowering and their production adoption remain a distinct K3 gate.
Adding generic facilities does not grant new execution authority or change
Runtime v1 canonical bytes, signed-int64 parsing or persisted-reader policy.

New mainline capabilities should first take the form of a facade request/result, then be bound by Python or other interface layers. Do not let external callers continue to expand their direct dependency on `WorldBatchRuntime` or `SimulationKernel`.
