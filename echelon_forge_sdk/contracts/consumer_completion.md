# Selected Native completion status

中文：[选定 Native 完成状态](consumer_completion.zh.md).

The [pure value contract](consumer_completion.py) and its
[actual embedded owner route](../../python/simulation/consumer_completion.py)
provide a held, synchronous status read of **one independently selected
successful Native ordinary-room operation**. This is distinct from
[local read-attempt metadata](../../python/simulation/consumer_host.md#optional-bounded-local-read-attempt-access), including a durable
local metadata journal. A read-attempt ID is not an admitted Native request
identity, and retrieving status never executes or retries the native operation.

- Family: `session_lifecycle`
- Exact reference: `ef.runtime.ordinary_room_temperature.selected_completion_status`
- Version: `1`
- Deployment: caller-serialized embedded only.

## Actual authority and scope

The legacy Native `RuntimeFacade::step_batch()` implementation
([owner source](../../src/runtime/facade/runtime_facade_command_api.cpp))
does **not** issue a public request reference before effects. It reserves
an internal attempt sequence, executes the existing owner operation and,
only when the actual selected room publication advances exactly once on
the current episode, issues the public request and result *together*.
Any next attempt retires the one previous completion. The
[Native exact result check](../../src/runtime/facade/runtime_facade.cpp)
requires the same selected room, current episode and publication.

Trusted assembly supplies the actual
[`RoomTemperatureObservationOwner`](../../python/simulation/room_temperature_observation.py)
with both an independently selected owner-issued `RuntimeEntityRef` and
`RuntimeResultRef`, using its existing exact-source and publication guard.
Room-only selection, inactive/incorrect exact result selection or incompatible
contract is refused at new route assembly. The status route accepts no
arbitrary caller-supplied identities or correlations, and does not expose
the underlying facade or observation owner.

```python
from echelon_forge_sdk.contracts.consumer_completion import ROOM_COMPLETION_STATUS_SERVICE
from python.simulation.consumer_completion import create_room_completion_status_host

# selected_owner comes from trusted assembly after actual Native completion.
host = create_room_completion_status_host(selected_owner)
route = ROOM_COMPLETION_STATUS_SERVICE
try:
    session = host.attach(route)
    reader = session.service(
        route.family, contract_ref=route.contract_ref,
        contract_version=route.contract_version,
    )
    status = reader.read()
    print(status.admission, status.progress)
finally:
    host.close()
```

Each invocation reuses the live Native selected result and room-read
guard. The immutable result contains the complete detached entity,
request and result identities encoded by the existing
[v1 canonical projection](runtime_identity_projection.py), including
host, boot, incarnation, World, episode and request references. It verifies
canonical bytes and nesting/linkage. Identity projections themselves
are not freshness, authorization or issuance evidence.

| Actual observed condition | Admission | Progress | Current request/outcome |
| --- | --- | --- | --- |
| Owner confirms the exact selected successful completion publication | `ADMITTED` | `TERMINAL` | Exact Native request and `PublishedRoomCompletion` (same selected result and actual publication index) |
| Previously held exact-result route can no longer verify current publication | `UNKNOWN` | `STATUS_UNAVAILABLE` | None; original passive selection retained for context |

Here the terminal outcome is strictly the successful publication at the Native
selected-completion boundary, **not** a claim about each underlying effect,
a general batch outcome, result payload retrieval, or policy admission.
The associated readout data remains in the separately selected
[room read service](../../python/simulation/consumer_room.md).
A formerly successful status remains a historical observation after owner
invalidation. A subsequent unavailable status does not negate prior admission,
assert that an effect failed/rolled back, or substitute a different result.
Unexpected implementation exceptions propagate; local closure refuses local
access. Close releases only the adapter; independent sessions and their
shared owner remain unaffected. All access to this Native owner, including
any reset, step, resize or other adapter, requires caller serialization.

## Held owner gates

This is one actual selected completion result and current-status path, not
generic `ConsumerOperationAccess` implementation. A separate [selected admitted-step status](consumer_admitted_step.md) provides one explicit Native pre-effect admission record. This current-completion route does not claim general pre-effect owner admission, correlation-to-authoritative-request map, pending/failed/interrupted
terminal adjudication, retry/idempotency authority, request cancellation,
durable Native result history/reconnect recovery, commit/partial disposition,
remote service, general cross-owner operation or wire/ABI is claimed.
Those require maintained owner APIs and evidence; the existing local
read-attempt journal cannot supply these owner facts.

Tests: [isolated pure contract](../../tests/architecture/runtime_contracts/test_consumer_completion_contract.py)
and [actual Native owner and Host](../../tests/runtime/bindings/test_consumer_completion_status.py).
