# Consumer domain service boundaries (design-only except selected read shape)

[Chinese](consumer_services.zh.md)

The concern-specific protocols in [consumer_services.py](consumer_services.py)
make the proposed [Consumer SDK scope](https://github.com/Void0312Aurora/Echelon-Forge/issues/636)
explicit without publishing new owner request/result schemas or assembling a
second runtime. They are **design boundaries**, not implemented interfaces
or a stable API/ABI. The canonical capability catalogue
([consumer_capabilities.py](consumer_capabilities.py)) retains the distinction
between target families and exact qualified offers. A local declaration,
annotation, structural type match or capability inventory entry is never
service acquisition, authority, owner admission or full-family qualification.

## Boundary usage

The protocol families are separate — a consumer that reads a detached
identity artifact does not thereby obtain a live world, a resource registry,
a time controller, an observation/decision lease, a stream or an executable
checkpoint. The platform/discovery and session/lifecycle foundations belong
to the shared capability and host contracts, not these domain boundaries.

- `HeldServiceEndpoint` marks a named **missing callable contract**, not a
  value, an optional result, a success stub or a second availability status.
  The marker cannot be constructed. Each held boundary is a non-instantiable,
  non-runtime-checkable Protocol with non-callable type annotations. No
  payload schema, method signature, transport operation ID, registration or
  dispatch is inferred from these annotations. The owner decides the actual
  request/result, context, admission and lifecycle before adding a callable
  operation. Do not implement a method that returns `None` or an empty
  collection to stand in for an unsupported provider.
- `DetachedIdentityReader.read(Path)` describes the exact already-selected
  offline client read shape. The selection and independent pin are fixed by
  that actual client, and byte/value validation remains the
  [projection owner](runtime_identity_projection.py) and
  [bounded local file reader](runtime_identity_artifact_files.py).
  The return type is the existing immutable `VerifiedRuntimeIdentityArtifact`;
  do not introduce another DTO or verifier. This operation grants no
  freshness, permission, authenticity, resource acquisition, replay or
  executable state. The broader ReplayOfflineBoundary remains held.
- A separately qualified narrow owner service (for example, one explicitly
  selected room observation, or the fixed resource-admitted neutral text
  record) must retain its exact profile, mode and owner checks. Routing
  through a trusted caller-serialized local Host does not implement an entire
  EnvironmentBoundary, WorldEntityAccessBoundary, InformationViewsBoundary
  or AgencyPolicyTaskingBoundary merely by returning a real value.
- There is no generic `invoke(family, payload)` or provider registry here.
  Application requests must enter the selected actual EF owner, not the
  SDK's client code. Unknown, unsupported, stale and unauthorized requests
  need explicit owner-defined refusals; unavailable data must not be
  silently converted to a zero or empty observation. A catalogue
  `ConsumerCapabilityRefusal` reports failed capability selection, not a
  host/access refusal (`ConsumerRefusal`), domain owner failure or
  authoritative terminal execution outcome. Offline artifacts cannot
  acquire live mutation or state-transfer authority.

## Domain ownership and remaining acceptance

The boundaries partition target concerns, not new implementations into the
same semantic layers. The following identifies the current owner seams
and concrete pending acceptance, not a claim that those source modules are
public SDKs. The full original requirements and dependency gates of
[#545](https://github.com/Void0312Aurora/Echelon-Forge/issues/545),
[#549](https://github.com/Void0312Aurora/Echelon-Forge/issues/549) and
[#564](https://github.com/Void0312Aurora/Echelon-Forge/issues/564) retain
their independent review; a narrow exact profile or this design-only
declaration cannot close an original owner packet.

| Proposed domain boundary | Existing owner seam to reuse | Remaining qualification before a callable broad service |
| --- | --- | --- |
| WorldAuthoring | [Scenario compiler](../../python/scenario/compiler/service.py), [environment substrate](../../python/scenario/environment_substrate/), [world setup](../../python/scenario/runtime/world_setup.py) | W4/U3-W exact source, plan/product, provenance and dependency closure consumed by actual admitted World owner, refused wrong/changed/missing inputs; distinguish a definition, compiled product and live-world materialization receipt. Existing mtime/existence observations are not exact UAA closure. |
| WorldEntityAccess | [RuntimeFacade](../../src/runtime/facade/README.md#native-public-owner-identity-p4), World representation/lifecycle owners, [public identity projection](runtime_identity_projection.py) | W1/W2 scope and identity/currentness, admitted representation/view/region/paging and snapshot coherence, actual absence/availability, units/frame/datum/time, reset/deletion/branch/stale negatives. No generic public entity lookup from existing selected room P4. |
| Environment | [Environment model](../../src/core/interfaces/environment_model.h), layer/provider owners and environment authoring substrate | Real advertised layer implementations and point/bulk/region/tiles/resolution/time queries; exact coverage, source, quality, units and frames; explicit unsupported/default-seam refusal. Empty defaults and metadata-only products are not runtime facts. |
| DynamicsTime | [Native facade](../../src/runtime/facade/runtime_facade.h), Window and World Dynamics/time owners | W3 bounded fixed-step scope/consumer controller ownership, input admission, single final commit boundary, cadence/barriers, differing publication cadence, refusal under competing inputs; separately qualify supported scheduling, pause/resume/rate. No new SDK scheduler or assumed adaptive/multi-rate execution. |
| InformationViews | [Policy contracts](../../python/tasking_contracts/policy.py), [spectator boundary](../../docs/architecture/standards/spectator_presentation_boundary_adr.md), owner projections | W2/W3 coherent source and A1 owner binding; actual role/visibility/metadata admission and no truth leakage, separate observation, organization information, truth, presentation and diagnostics. |
| AgencyPolicyTasking | [Decision registry](../../python/tasking_contracts/common/decision_registry.py), [decision runtime](../../python/tasking_contracts/common/decision_runtime.py), [Policy contracts](../../python/tasking_contracts/policy.py), [checkpoint-resource reader](../../python/tasking_contracts/policy_checkpoint_resource.py) | A1 owner/source/validity and A2/U3-A actual pinned policy-resource admission, external/human participant lifecycle, typed decisions with exact context/window, real owner authorization/cadence/hold/outcome and stale, revoked, incompatible or late input refusal. Preserve communication, tasking, policy replacement/state closure and A3/A4 exits; no second decision runtime. |
| ResourcesContent | [Composition declarations](../composition/declarations.py), [reference binding](../composition/references.py), [raw byte facts](../composition/byte_facts.py), [static presentation resource](../../python/content/presentation_resource.md), Content owners | U2 scoped exact-byte evidence, U3-W and U3-A separately qualified owner interpretation/admission, acquisition/range/byte verification/dependencies/access/rights/cache/availability; distinguish exact selection, read permission and actual owner admission. U4 package/distribution decision is conditional on actual consumer/availability/publishing need; no imposed store or universal asset format. |
| SnapshotEventsStreaming | Runtime/World actual publication and [Viz session/source](../../examples/viz/app/session_manager.py), scoped Information owners | W2/W3 coherent snapshot+source cursor per view and generation, actual tombstones/delta bases, reliable versus lossy stream guarantees, expiry/resume/overflow/resync, bounded queues, cross-scope/visibility negatives. Reference count and simulation step are not universal revisions/cursors. |
| ReplayOffline | [Experiment observation replay](../../python/experiment/observation_replay.py), [Viz](../../examples/viz/app/session_manager.py), actual owner recording | Select/verify recorded manifest and exact resource closure, source/time/epoch/provenance and immutable views, seek/gap/source-switch invalidation. Executable replay/branch is separately admitted and qualified; presentation history is not executable replay. Detached identity reading does not prove these. |
| StateTransfer | [Native world state codec](../../src/core/engine/native_world_state_codec.h), [native owner](../../src/runtime/facade/runtime_facade_native_owner.cpp), Agency/UAA closure owners | W5/A3 state/RNG/time/pending work/plan/resources/policy closure, explicit supported compatibility and identity remaps, deterministic roundtrip and baseline isolation under admitted profile, unsupported/missing/stale negative evidence and actual partial/unknown failure; no assumed rollback. |
| ExperimentResearch | [Experiment resolved input lock](../../python/experiment/resolved_input_lock.py), [runtime session adapter](../../python/experiment/runtime_session_adapter.py), [RunReceipt validation](../../python/runtime_contracts/run_receipt.py) | Actual admitted definition/input/seed/run and status/cancel/recovery, comparable metrics/trace/artifacts and receipt bindings, distinct local versus restart-durable execution qualification. Static input locks/receipt validation are not durable job services. |
| BatchLearning | [WorldBatch](../../src/core/engine/world_batch_runtime.h), [failure domains](../../python/tasking_contracts/failure_domains.py), [neutral simulation backend declarations](../../python/simulation/backend.py) | Exact expected member scopes, typed order/masks/time/validity/outcomes and mixed faults/survivors/reset fences; buffer/layout/lifetime and admitted device paths, actual throughput evidence. Learning algorithms remain optional consumers/adapters. |
| DiagnosticsEvidence | [Authority](../../python/runtime_contracts/authority.py), [RunReceipt](../../python/runtime_contracts/run_receipt.py), real runtime diagnostics/operation owners | Exact admitted source/plan/config/build identity, per-scope outcomes and structured faults/evidence, authorized artifact/witness/receipt retrieval; no client-created receipt, inferred commit or broadly disclosed diagnostics. |
| AdministrationSecurity | Shared Host and actual permission/visibility/resource owners | Distinct embedded/remote/offline trust contracts, rechecked authority, revoked sessions/scopes, quotas, audit/redaction, cancellation/service health and isolation. No implied secure remote service or authentication from a local identity. |
| ExtensibilityTooling | Existing [DTO generator](../../tools/maintenance/dto_schema/), [composition contract](../composition/), reviewed provider SPI and SDK tooling | Only approved public schemas/versioned extensions and actual conformance/install/tooling evidence; no implicit right to inject provider or mechanism code as a consumer. |

Availability and promotion belong to the actual owner and the capability
catalogue. When a reviewed, qualified operation is introduced, replace
only its held design seam with a precise contract or a separate narrow
service; keep remaining concerns held and preserve their original scope.
Do not infer a supported broad family from the presence of one exact
qualified operation.
