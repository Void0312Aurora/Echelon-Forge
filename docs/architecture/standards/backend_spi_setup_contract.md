# Internal Backend SPI Setup and Export Contract

Language:
- English canonical contract: `backend_spi_setup_contract.md`.
- Chinese companion document.
Document kind: `standard`
Lifecycle: `maintained`
Canonical: `docs/architecture/standards/backend_spi_setup_contract.md`
Owner: `runtime/facade/internal/world_batch_backend.h`
Last verified: `2026-12-11`

The internal `IWorldBatchBackend` seam accepts a closed `SetupOperation` sum. A
caller selects exactly one operation by constructing
`std::variant<BatchSetup, LayoutSetup, WorldSpawnSetup, TypedPlatformSpawnSetup>`.
The public `RuntimeFacade` remains the owner of request validation and public
evidence; this contract only describes the backend-neutral translation layer.

## Setup operations

| Operation | Valid payload | CPU reference | CUDA resident candidate |
| --- | --- | --- | --- |
| `BatchSetup` | Per-world seeds, spawns, time steps, and optional environment assignments | Accepted | Accepted only for the fixed-air capability: one seed/spawn/time-step per world and no dynamic environment assignments |
| `LayoutSetup` | One world index, terrain, weather, zones, spawns, time steps, sun, and geodetic anchor | Accepted | Rejected deterministically |
| `WorldSpawnSetup` | One non-null synchronous `WorldSpawnRequest` | Accepted | Rejected deterministically |
| `TypedPlatformSpawnSetup` | One non-null synchronous `TypedPlatformSpawnRequest` | Accepted | Rejected deterministically |

`VectorBatchView` is a synchronous, non-owning view. The caller keeps the
source vector alive through the virtual call. A backend that queues work past
the call boundary must copy the values explicitly; it may not retain the view.
Pointer payloads have the same call-boundary lifetime and are fail-closed when
null.

## Export requests

`ExportRequest` remains a bounded aggregate because its flags describe
independent query families already used by the facade. CPU accepts the
supported families and requires `world_index` for world-scoped time-step or
engagement-event exports and `kinematics_ref` for kinematics. The CUDA
resident candidate supports fixed-air kinematics, time-step, instrument, and
observation projection only; mission, task, leader, pilot-report, unit-message,
and engagement-event flags are rejected. Projection exports require a committed
observation window and validate resident identity references.

Unsupported variants and payloads throw before backend state mutation. The
setup-variant translation above leaves public facade, Python, and authority
contracts unchanged; the separate CUDA artifact identity break is specified below.

## CUDA artifact identities

The current CUDA artifact generation uses semantic backend identities:
`cuda_resident.control_preparation`, `cuda_resident.flight_dynamics`, and
`cuda_resident.observation_projection`. Snapshot and device-view exports carry
the nonempty request identity supplied by the caller, not a fixed fixture request
identity.

This is a breaking replacement, not an alias or a reader migration. Exported
flight-dynamics snapshots use `cuda_resident.fixed_air_snapshot.v4` with provenance
`cuda_resident.explicit_device_reconstruction`. Committed observation-projection
snapshots use `cuda_resident.fixed_air_snapshot.v5` with provenance
`cuda_resident.explicit_observation_projection`. The former reconstructs resident
flight state; the latter also projects instrument, observation, reward,
termination, and event state from a committed window. Their field layouts and
numeric semantics are unchanged, but their lineage and provenance use the new
semantic identities. There is no snapshot import/restore reader on this CUDA SPI
and no old-identity translation.

Device observation views retain a distinct D2D ownership-copy contract, not a
host reconstruction or a zero-copy view. The actual descriptor carries
`resident_observation_projection` as its diagnostics label, the source snapshot,
and the `ownership_copy_d2d`, `not_zero_copy`, and `source_request_id:<request_id>`
consumer constraints. It has no schema or provenance field. Unused device-view
schema/provenance declarations, fixture identity declarations, and original base
snapshot metadata are retired rather than turned into new output fields.

Replay reports use `cuda_resident.replay_shadow_report.v2` and harness identity
`cuda_resident.replay_shadow`. Rerun requires both current identities before
either lane executes, and the stable signature binds both fields. Earlier report
contracts are rejected without fallback. Profile, capability-manifest, and
parity-budget identities remain unchanged because their admitted capability,
selected fields, and tolerances did not change.

Existing execution reports and historical provenance records keep their recorded
values. They are not rewritten or translated into current contracts.
