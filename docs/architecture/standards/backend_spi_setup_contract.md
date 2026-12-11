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
`cuda_resident.observation_projection`. The fixed-air request contract is
`cuda_resident.fixed_air_fixture.v2`; the base reconstruction provenance for new
artifacts is `cuda_resident.explicit_device_reconstruction`.

This is a breaking replacement, not an alias or a reader migration. Exported
flight-dynamics snapshots use `cuda_resident.fixed_air_snapshot.v4`; committed
observation-projection snapshots use `cuda_resident.fixed_air_snapshot.v5`.
Their field layouts and numeric semantics are unchanged, but their lineage
contains the new backend identities. There is no snapshot import/restore reader
on this CUDA SPI and no old-identity translation. The unused original base
snapshot schema declaration is retired rather than assigned another version.

Replay reports use `cuda_resident.replay_shadow_report.v2` and harness identity
`cuda_resident.replay_shadow`. Rerun requires both current identities before
either lane executes, and the stable signature binds both fields. Earlier report
contracts are rejected without fallback. Profile, capability-manifest, and
parity-budget identities remain unchanged because their admitted capability,
selected fields, and tolerances did not change.

Flight-dynamics and observation-projection fixture schemas, and their separate
historical reconstruction/device-copy provenance, are not renamed by this
identity replacement. Existing execution reports and historical provenance
records keep their recorded values; they are not accepted as current contracts.
