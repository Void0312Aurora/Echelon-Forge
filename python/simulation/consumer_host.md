# Trusted embedded read Host and local session

The generic `EmbeddedReadHost` is a local caller-serialized access adapter
for **explicitly prebound actual owner/service contracts**. It does not own a
World, runtime, capability catalog, provider registration, general selection
of owners, authorization or an authoritative operation ledger. This bounded implementation
advances the [Consumer Host RFC](https://github.com/Void0312Aurora/Echelon-Forge/issues/636)
without declaring its remaining Host capabilities available.

## Contract and owner assembly

The stdlib-only [host contracts](../../echelon_forge_sdk/contracts/consumer_host.py) separate
`ConsumerHostAccess` (mode and attach) from the trusted owner-side
`ConsumerHost` (which can close this Host boundary), `ConsumerSession`, and
`SelectedReadService`/`SelectedReadSession`. Only the Host creates an actual
local session; the concrete constructor is internal. A `ConsumerServiceSelection` specifies an exact family,
contract reference and version; it conveys no entity, access permission,
lease or principal identity. It cannot discover or select a runtime owner.

At trusted assembly, select the actual owners and their reviewed contracts.
For a single service the existing `EmbeddedReadHost(selection, open_service)`
form remains supported. For a composition of distinct exact contracts, use the
same Host implementation with explicit immutable bindings:

```python
from python.simulation.consumer_host import EmbeddedReadBinding, EmbeddedReadHost

# Each selection is an explicitly chosen ConsumerServiceSelection.
# Each factory is supplied by trusted assembly for one actual selected owner.
host = EmbeddedReadHost(bindings=(
    EmbeddedReadBinding(room_selection, open_room_reader),
    EmbeddedReadBinding(record_selection, open_record_reader),
))
```

Each `open_service` is an owner-side factory returning a **fresh independently
closeable** reader of that fixed owner/contract per attachment. The Host copies
the nonempty binding input into an immutable exact selector map. It rejects
duplicate family/reference/version keys before opening any provider: even two
legitimate actual owners offering the same contract are ambiguous without an
independently admitted owner selection. No default route, approximate version,
fallback, dynamic modification, provider registry or owner discovery API is supplied.
The two construction forms cannot be mixed. Correct
assembly is essential: the adapter cannot independently prove arbitrary
user-created factories implement an EF owner or its semantics. Currentness
and exact-source selection are adjudicated by the actual service's owner.
See the [actual selected room owner](consumer_room.md) for concrete assembly.

## Access and lifecycle

The optional stdlib `ConsumerHostSelectionAccess` protocol exposes
`available_selections()` on this assembled Host: an immutable ordered tuple of
exact prebound selectors, not a capability catalog or proof of currentness.
This inventory neither opens a provider nor inspects an owner, World or
principal; it remains unchanged even if a selected provider subsequently
refuses access. An exact selector may still fail actual attach preflight.
Host closure refuses further inventory access. Retained selector tuples are
metadata only, not live permissions or credentials. There is no inferred
inventory for a Host without this extension.

An embedded consumer explicitly selects the exact family, reference and
version through `host.attach(selection)`. The Host rejects mismatches before
opening the provider, checks that the resulting reader is independent,
embedded and matches the exact selection, and performs one synchronous actual
owner read as a preflight. That preflight is not returned as an observation
or operation receipt. Failure is surfaced and the failed new reader alone
is closed. No host/source is created or substituted, and no authorization,
request/result ID, asynchronous submission or retained-currentness guarantee
is synthesized by attach.

A Host can expose more than one exact binding, but **each resulting session
routes only the single selected prebound contract** through
`session.service(family, contract_ref=..., contract_version=...)`. Each
session gets its own revocable read wrapper, not the raw owner adapter. A
repeated exact route returns the same wrapper. To consume a second service,
explicitly attach another session through the same Host. A heterogeneous Host
has contract-specific reading types; it does not erase domain semantics into
a common result, transaction or coherent multi-owner snapshot. A
`SelectedReadService` runtime
structural check helps client type narrowing after routing, but cannot prove
owner qualification or authorize access. Every `read` delegates to the actual
provider and its currentness checks. An earlier successful attach/read does
not preserve currentness through a later owner change.

Closing either this one-service session or its reader closes that session,
revokes all of its retained read wrappers, and releases its local adapter.
Other sessions and service bindings remain intact. A refused preflight or
newly stale selection cannot invoke another service, replace its owner scope,
or retire another reader. Closed sessions are removed from the Host's active
set. The owner/assembly close of the Host prevents new attach, revokes all
outstanding local sessions across its bindings and releases the factory map; it does **not**
call the underlying World/runtime shutdown. Repeated local close is idempotent.
Unexpected provider exceptions propagate; a provider close failure does not
restore a revoked route, and Host close drains other local routes before
propagating unexpected cleanup failure with exception context. This guarantees
local revocation, not arbitrary provider cleanup success. `closed` describes
that route's local lifecycle, not the owner/source's currentness; holding a
factory-created provider externally and closing it is not supported assembly.

Calls to attach, route, read, tracked-read access, close, and all underlying owner operations must
be externally serialized and non-reentrant. These are independent local reader
lifetimes in a trusted process, not authentication, secure capability handles,
concurrent sessions, retained live owner access or transport-level multiplexing.
No untrusted code isolation is provided by Python attributes or Protocols.

## Optional bounded local read-attempt access

A trusted binding may opt into retention **only for reviewed, detached immutable
readout values**, e.g. the selected room or neutral text record. Configure a
positive `retained_read_limit` on the binding; default zero and the single-service
constructor retain the existing `read()`-only contract. This is an explicit
per-route assembly choice, not a consumer-configurable quota, a new catalog
capability, an authorization boundary or a provider registry.

```python
from echelon_forge_sdk.contracts.consumer_operations import SelectedReadOperationAccess

host = EmbeddedReadHost(bindings=(
    EmbeddedReadBinding(room_selection, open_room_reader, retained_read_limit=16),
))
session = host.attach(room_selection)
reader = session.service(
    room_selection.family,
    contract_ref=room_selection.contract_ref,
    contract_version=room_selection.contract_version,
)
if isinstance(reader, SelectedReadOperationAccess):
    prepared = reader.prepare_read("summary-key", correlation="summary request")
    status = reader.execute_read(prepared.reference)
    known = reader.read_status(prepared.reference)
```

The portable [`consumer_operations`](../../echelon_forge_sdk/contracts/consumer_operations.py)
contract adds a local `LocalReadAttemptRef` (fresh session scope, exact selected
contract, caller key) and `LocalReadAttemptStatus`. Neither is an owner request
reference, authority admission, owner outcome, transport identity or access
credential. The key deduplicates **only a parameterless read of this selected
session**; correlation is a separate caller label. Both are exact nonblank text
of at most 128 characters. Reusing a key returns its retained status and first
correlation even if a later caller label differs. This is not a general request
fingerprint or idempotency contract for mutable payloads.

| Local observation | Meaning |
| --- | --- |
| `PREPARED` | Local reservation, no owner invocation or admission. |
| `INVOKING` | Local read entry, an internal transition for synchronous execution. |
| `READ_RETURNED` | Actual owner-guarded read returned; retained immutable historical value, not live truth. |
| `READ_REFUSED` | Actual provider `ConsumerRefusal` observed; preserve reason and local diagnostic, no success implied. |
| `CANCELLED_BEFORE_READ` | Local cancellation of a prepared reservation; no owner callback was invoked by this attempt. |
| `INDETERMINATE` | Unexpected failure propagated; neither a successful read nor an authoritative failure/rollback was established. |
| `NOT_RETAINED` | Key absent in this session, no owner invocation or claim about other sessions. |

`execute_read` calls the existing selected owner `read()` path exactly once
for a prepared attempt, retaining its actual returned value or refusal. It
repeats the actual owner guard even though attach performed preflight. Retrying
an existing reference, looking up status, and cancelling an already-invoked
attempt return the historical status; they do not invoke the owner or validate
freshness. Expected refusal is recorded explicitly; unexpected exceptions are
propagated and leave an indeterminate attempt that cannot be re-executed. There
is no timeout inference and no automatic retry. New ordinary reads remain
available through `read()`; fresh tracked values require an explicit new key.
Only cancellation **before** read invocation is supported. Cancellation is not
an owner cancellation acknowledgement and can neither undo a read nor alter an
owner operation. All access stays externally serialized and non-reentrant.

The configured limit bounds retained **attempt count for this session**; it
is not a byte budget, global session cap or adversarial accounting scheme.
No eviction, replacement, or reuse of a completed/cancelled key occurs until
local session destruction. New keys at capacity fail closed with
`READ_ATTEMPT_CAPACITY_REACHED`; wrong session/selection fails with
`READ_ATTEMPT_SCOPE_MISMATCH`. Unknown matching-scope references return
`NOT_RETAINED` and never reserve or execute anything. Closing the route,
session, connection or Host revokes local access and discards retained attempt
history **before provider cleanup**, including cleanup failure. Detached values
already returned to the caller do not become revoked data, but they do not
confer present owner validity. A fresh attachment receives a separate scope;
there is no reconnect or persistent recovery of old attempts. Retained owner
diagnostics are local only, with no remote disclosure contract.

## Remaining Host and operation obligations

Generalized provider discovery/selection, world creation, automatic or
stateful provider/owner composition, owner-aware routing for ambiguous equal
contract offers, multi-service sessions and coherent cross-owner operations,
principal/session admission, authorization, leases
and control grants, owner lifecycle/clock termination, simultaneous access,
remote attach/detach/reconnect, safe revocation under concurrency,
crash/disconnect recovery and isolation remain open. `ConsumerOperationAccess`
and `ConsumerOperationStatus` are held types only: the optional local read-attempt
path does not satisfy generalized authoritative operation admission, request
correlation/deduplication, durable status, cancellation, execution commit or
recovery. Prior owner-issued request/result references
may be read as selected source evidence only, not as new consumer operation
admission. Domain access/effects remain the domain owners' responsibilities.

## Qualification

[`test_embedded_consumer_host.py`](../../tests/runtime/bindings/test_embedded_consumer_host.py)
uses the actual native ordinary-room owner and tests exact routing, two
externally serialized independent readers, wrong-owner and stale scope refusal,
expired selected result, close isolation, failed preflight cleanup, incorrect
factory metadata/reuse refusal, exception propagation and local route revocation.
The owner remains alive after Host close. The actual multi-service test
[`test_multi_service_consumer_host.py`](../../tests/runtime/bindings/test_multi_service_consumer_host.py)
assembles the [room](consumer_room.md) and [neutral text record](consumer_record.md)
readers in one Host and exercises the existing embedded client against both,
exact selector ambiguity refusal, immutable binding inventory, cross-service
session/connection close, stale source isolation, incompatible or reused
provider refusal and cross-service cleanup failures. This is explicit trusted
prebinding of those two qualified read services, not a general provider or
multi-owner consistency model. The local read-attempt tests
[`test_consumer_read_operations.py`](../../tests/runtime/bindings/test_consumer_read_operations.py)
use these same actual two owners and preflight, verify returned historical
values across a new publication and record update, owner stale refusal,
no-repeat invocation, cancellation before read, exact session/route scoping,
unknown-key behavior, bounded count, exact local selector inventory without owner
invocation, unexpected failures and revocation on
cleanup failure. [`test_consumer_read_operations_contract.py`](../../tests/architecture/runtime_contracts/test_consumer_read_operations_contract.py)
qualifies the isolated portable contract shape. These tests qualify no
retained live or concurrent owner access, general operation protocol, security,
standalone distribution, authoritative operation status, or remote transport.
