# Trusted embedded read Host and local session

The generic `EmbeddedReadHost` is a local caller-serialized access adapter
for **one already selected actual owner/service contract**. It does not own a
World, runtime, capability catalog, provider registration, general selection
of owners, authorization or an operation ledger. This bounded implementation
advances the [Consumer Host RFC](https://github.com/Void0312Aurora/Echelon-Forge/issues/636)
without declaring its remaining Host capabilities available.

## Contract and owner assembly

The stdlib-only [host contracts](../runtime_contracts/consumer_host.py) separate
`ConsumerHostAccess` (mode and attach) from the trusted owner-side
`ConsumerHost` (which can close this Host boundary), `ConsumerSession`, and
`SelectedReadService`/`SelectedReadSession`. Only the Host creates an actual
local session; the concrete constructor is internal. A `ConsumerServiceSelection` specifies an exact family,
contract reference and version; it conveys no entity, access permission,
lease or principal identity. It cannot discover or select a runtime owner.

At trusted assembly, select an actual owner and its reviewed contract, then
bind an `EmbeddedReadHost(selection, open_service)`. `open_service` is an
owner-side factory returning a **fresh independently closeable** reader of
that fixed owner/contract per requested attachment. It is not supplied by an
ordinary consumer and is not a registration or discovery API. Correct
assembly is essential: the adapter cannot independently prove arbitrary
user-created factories implement an EF owner or its semantics. Currentness
and exact-source selection are adjudicated by the actual service's owner.
See the [actual selected room owner](consumer_room.md) for concrete assembly.

## Access and lifecycle

An embedded consumer explicitly selects the exact family, reference and
version through `host.attach(selection)`. The Host rejects mismatches before
opening the provider, checks that the resulting reader is independent,
embedded and matches the exact selection, and performs one synchronous actual
owner read as a preflight. That preflight is not returned as an observation
or operation receipt. Failure is surfaced and the failed new reader alone
is closed. No host/source is created or substituted, and no authorization,
request/result ID, asynchronous submission or retained-currentness guarantee
is synthesized by attach.

The resulting session routes only the prebound contract through
`session.service(family, contract_ref=..., contract_version=...)`. Each
session gets its own revocable read wrapper, not the raw owner adapter. A
repeated exact route returns the same wrapper. A `SelectedReadService` runtime
structural check helps client type narrowing after routing, but cannot prove
owner qualification or authorize access. Every `read` delegates to the actual
provider and its currentness checks. An earlier successful attach/read does
not preserve currentness through a later owner change.

Closing either this one-service session or its reader closes that session,
revokes all of its retained read wrappers, and releases its local adapter.
Other sessions remain intact. Closed sessions are removed from the Host's
active-session set. The owner/assembly close of the Host prevents new attach,
revokes all outstanding local sessions and releases the factory; it does **not**
call the underlying World/runtime shutdown. Repeated local close is idempotent.
Unexpected provider exceptions propagate; a provider close failure does not
restore a revoked route, and Host close drains other local routes before
propagating unexpected cleanup failure with exception context. This guarantees
local revocation, not arbitrary provider cleanup success. `closed` describes
that route's local lifecycle, not the owner/source's currentness; holding a
factory-created provider externally and closing it is not supported assembly.

Calls to attach, route, read, close, and all underlying owner operations must
be externally serialized and non-reentrant. These are independent local reader
lifetimes in a trusted process, not authentication, secure capability handles,
concurrent sessions, retained live owner access or transport-level multiplexing.
No untrusted code isolation is provided by Python attributes or Protocols.

## Remaining Host and operation obligations

Generalized provider discovery/selection, world creation, multi-service and
multi-owner host assembly, principal/session admission, authorization, leases
and control grants, owner lifecycle/clock termination, simultaneous access,
remote attach/detach/reconnect, safe revocation under concurrency,
crash/disconnect recovery and isolation remain open. `ConsumerOperationAccess`
and `ConsumerOperationStatus` are held types only: no generalized operation
admission, correlation/deduplication, durable status, cancellation, execution
commit or recovery is implemented. Prior owner-issued request/result references
may be read as selected source evidence only, not as new consumer operation
admission. Domain access/effects remain the domain owners' responsibilities.

## Qualification

[`test_embedded_consumer_host.py`](../../tests/runtime/bindings/test_embedded_consumer_host.py)
uses the actual native ordinary-room owner and tests exact routing, two
externally serialized independent readers, wrong-owner and stale scope refusal,
expired selected result, close isolation, failed preflight cleanup, incorrect
factory metadata/reuse refusal, exception propagation and local route revocation.
The owner remains alive after Host close. These tests qualify no retained or
concurrent owner access, general protocol, security, standalone distribution,
operation status, or remote transport.
