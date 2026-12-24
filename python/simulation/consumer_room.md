# Selected local World observation consumer

The `RoomTemperatureConsumerService` is an initial **trusted, caller-serialized
embedded read-only** access path for the ordinary-room World owner. It uses
[`RoomTemperatureObservationOwner`](room_temperature_observation.py) and its
existing exact-source publication projection, and maintains the actual scoped
[identity boundary](../../src/runtime/contracts/README.md). It is not a general
Consumer Host, an authorization service, an agent Information view, a mutable
World handle, or a standalone network API.

## Owner assembly and consumption

At the trusted owner assembly edge, an actual admitted ordinary-room Native
World owner must already have produced a live `RuntimeEntityRef` selected by
the caller. Pass that owner and identity to `RoomTemperatureObservationOwner`;
optionally supply an independently selected owner-issued `RuntimeResultRef`
when the intended source is one exact native completion. Neither a detached
identity file nor a caller-chosen numerical entity ID is accepted as live
owner selection.

```python
from python.simulation.consumer_room import RoomTemperatureConsumerService
from python.simulation.room_temperature_observation import RoomTemperatureObservationOwner

# runtime and selected_room came from trusted, separately admitted owner assembly.
source = RoomTemperatureObservationOwner(runtime, selected_room)
service = RoomTemperatureConsumerService(
    source,
    contract_ref="runtime.ordinary_room_temperature",
    contract_version="1.0",
)
```

A consumer can be given this selected service using the stdlib-only
`SelectedReadService` protocol, rather than the raw Native facade. The view
identity and version must be explicitly selected. No automatic fallback or
backend introspection is performed.

```python
try:
    reading = service.read()
    temperature = reading.values["temperature_kelvin"]
    source_facts = reading.source_facts
finally:
    service.close()
```

The maintained view is the owner-specified Kelvin `world_truth` value and its
actual source facts (entity identity, binding and graph/content facts,
publication index and publication interval). The observation source and
publication are revalidated on every read. With a selected completion, the
source facts include that exact owner's episode, request and result; these
are evidence of that previous Native operation, **not** IDs of the consumer
read or a new operation admission. No result IDs are manufactured when the
completion was not selected. `None` for an initial unavailable publication
interval is preserved, not converted to zero.

Returned values and source-fact mappings are immutable historical projections
of that selected owner read. They do not include the owner's retained
currentness callback or access to the Native facade. The next read obtains an
actual fresh publication under the same selection, or refuses; a stale owner
scope or completion is never rebound. A copied observation does not prove
freshness after the read. `ConsumerRefusal` distinguishes an unsupported
contract, closed local access and owner refusal, preserving only the local
owner diagnostic. Unexpected exceptions are not converted to successful or
terminal results. These diagnostics are for the trusted embedding path, not a
remote disclosure policy.

The caller must serialize **all** access to the Native owner, including other
consumer reads, advancement, reset, resize and teardown. No lock, grant,
permission, concurrency, lease, retention or security token is created here.
`close()` releases only this local service's reference; it does not close the
underlying world, retire other readers or prove safe concurrent teardown. The
service has no state-changing operation. Actual Policy access continues to use
its independently admitted `AgentBinding` and the existing visibility checks;
this trusted World read does not replace them.

## Held Consumer Host and operation design

[`consumer_host.py`](../runtime_contracts/consumer_host.py) defines the initial
stdlib-only structural contracts for shared typed service access, future host
and session attach/close boundaries, and owner-defined operation status and
cancellation requests. `SelectedReadService` is exercised by the concrete
room path; `ConsumerHost`, `ConsumerSession`, and `ConsumerOperationAccess`
are **held declarations, not implemented capabilities**. There is no registry
that converts family names or version declarations to access grants. A future
host must admit service requests from actual owner/provider capabilities and
live scope/authorization, never infer authority from detached identities.

The operation shape distinguishes caller correlation from owner admission
identity, relevant pending/terminal/unavailable/unknown evidence, and
applicable domain outcomes. Actual commit/partial/recovery semantics must come
from existing owners (e.g.
[`BatchOperationOutcome`](../tasking_contracts/failure_domains.py)), not client
status. Connection loss, cancellation request or elapsed deadline alone proves
neither non-admission nor rollback. Deduplication, retry, status lookup,
result retention, durability, reconnect and cancellation remain unimplemented.
No host identity allocator, generalized lifecycle/clock authority, leases,
ACLs, multi-consumer synchronization, or remote host/session transport is
qualified by this read. All other original #636 Consumer Host obligations
remain open to their corresponding owners and actual evidence.

## Qualification

The native-owner test
[`test_consumer_room_service.py`](../../tests/runtime/bindings/test_consumer_room_service.py)
uses the existing actual neutral ordinary-room Native setup and public identity
issuer. It exercises two externally serialized readers of the actual World,
explicit view/version refusal, source provenance, retained historical values,
read-only local close, wrong-owner refusal, World replacement/resize invalidation,
and exact selected native result retirement. The existing Policy observation
and result-resource tests remain independent qualification of their admitted
paths. This is not yet qualification of the standalone distribution, ABI,
cross-release, transport or full Consumer Host operation surface.
