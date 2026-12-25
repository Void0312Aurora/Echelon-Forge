# Trusted embedded read Host and local session

The generic `EmbeddedReadHost` is an exclusive local access adapter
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
the nonempty binding input into an exact route map. It rejects duplicate
unscoped family/reference/version keys before opening any provider: even two
legitimate actual owners offering the same contract are ambiguous without an
explicit additional scope selection. No default route, approximate version,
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

The same Host has a nonblocking exclusive-access fence covering attachment,
route lookup, actual factory/preflight/read, tracked-attempt transitions
(including journal writes), session close and trusted scope/Host revocation.
Overlapping or reentrant operations refuse with `LOCAL_ACCESS_BUSY` before
mutation or owner entry; they are not queued or implicitly retried. Immutable
Host selector inventories and detached `closed`/identity metadata remain
point-in-time observations, never authority or a synchronization barrier.
An unsuccessful busy close does not revoke the targeted route.

The SDK connection fences its own attach/inventory/close lifecycle. If
connection teardown cannot close a session because the Host is busy, it
disables further attachments and retains the unfinished cleanup for explicit
`connection.close()` retry; the failed close does not claim the outstanding
session is revoked. Provider cleanup failures after actual route revocation
remain errors, not restored access. Unrelated owner/factory activity, external
journal access and nonparticipating Hosts must still be externally serialized
and non-reentrant. These are independent local reader lifetimes in a trusted
process, not authentication, secure capability handles, concurrent owner
execution, retained live owner access or transport-level multiplexing. No
untrusted code isolation is provided by Python attributes or Protocols.

## Explicit owner-issued local read fences

A selected actual owner can issue one process-local `LocalReadFence` to its
participating bindings. For example, the retained room observation owner
`RoomTemperatureObservationOwner.embedded_read_fence` is reused by the
maintained room, time-facts, fixed-completion and multi-room batch Host
factories. Trusted assembly of additional services against the exact same
selected owner can opt in via `EmbeddedReadBinding(...,
owner_read_fences=(owner.embedded_read_fence,))`. A binding with several
actual selected owners lists their exact distinct guards; the maintained batch
assembly does so for all its selected members. Existing bindings with an empty
tuple keep their current caller-serialized behavior.

The Host-local fence and all applicable exact owner guards are acquired
nonblocking before factory/preflight or route work. Retained attempt metadata,
owner invocation, late-result processing and teardown are inside the same
guarded access. Host close, scope revocation and attach-time expiry cleanup
acquire the guards of every affected active session before retiring *any*
route. If one is busy, already acquired guards are released, none of those
sessions or selections are changed, and `LOCAL_ACCESS_BUSY` is returned; the
caller may explicitly retry. Once entry succeeds, a provider cleanup exception
still revokes the local route and drains the other affected sessions, as before.
Scopes without affected sessions only change local routing metadata. The
guard is not a consumer-serialized value and is never inferred from matching
scope UUIDs, source references, contract selectors or owner equality.

This admits mutually exclusive work across **participating Hosts sharing an
exact fence object**, not concurrent execution. It does not synchronize
independently created selected-owner wrappers (even of the same RuntimeFacade
or room), raw owner calls, mutation, direct read adapters, foreign journals,
or other code not covered by the shared guard. Assembly must still externally
serialize those calls, select the correct guards and honor fresh-reader
factories; no process-global lock, actual owner lifetime lease, generalized
authority, cross-process coordination, Native thread migration or shared
factory safety is claimed. Actual owner currentness checks remain unchanged.
The SDK-only Host contracts do not allocate fences. Existing refusal vocabulary
and v1 journal/wire mappings are unchanged.

The actual neutral room/time Host test interleaves attachment preflight and
read with a second Host's attach, read and teardown, including overlapping
thread calls that must refuse before any actual Native entry. Further tests
exercise independent owners, retained-attempt retention, scope revocation,
multi-guard expiry reaping, retry/cleanup and selected batch bindings. These
qualify only the stated participating local paths; wider #613/RFC acceptance
remains held.


## Explicitly prebound owner scopes

For two independently selected actual owners offering the **same** service
contract, trusted assembly may supply distinct `owner_scope_id` UUID labels.
Each binding's factory still closes over its independently selected actual
owner/expected source. The label groups only these explicitly assembled
routes; it is not the owner's actual runtime identity, permission, or proof
that different service contracts share a coherent source.

```python
from uuid import uuid4

# Chosen independently by trusted assembly alongside each actual owner.
left_scope_id, right_scope_id = uuid4(), uuid4()
host = EmbeddedReadHost(bindings=(
    EmbeddedReadBinding(record_selection, open_left_record, owner_scope_id=left_scope_id),
    EmbeddedReadBinding(record_selection, open_right_record, owner_scope_id=right_scope_id),
))
# The consumer receives the independently intended scope ID and contract
# from trusted configuration. Select exactly, not by inventory position.
left_selection, = (
    offer for offer in host.available_scoped_selections()
    if offer.scope.owner_scope_id == left_scope_id and offer.selection == record_selection
)
session = host.attach(left_selection)
access_ref = session.scoped_access
```

The stdlib `LocalOwnerScopeRef` pairs the assembly label with a fresh
Host-issued incarnation UUID. `LocalOwnerServiceSelection` combines that scope
with the exact service contract. The optional `LocalOwnerScopeSelectionAccess`
inventory returns only prebound scoped selections; legacy
`available_selections()` lists **only unscoped** bindings. An unscoped contract
cannot silently select an owner among scoped routes, even when exactly one
scope remains. Mixing a bare binding and scoped bindings of the same exact
contract, or duplicating a scoped route, is rejected before any owner is
opened. Distinct service contracts may use either form and scoped bindings
may group several contracts. No source lookup, implicit default, or version
fallback is supplied. A different Host incarnation, unknown scope, raw
identity or wrong service fails closed before opening any provider.

An attach performs the same owner factory validation and actual source-read
preflight as the legacy path. Each successfully attached scoped session
exposes `LocalScopedReadAccessRef` via the optional
`LocalScopedReadSessionAccess.scoped_access` property; legacy sessions expose
`None`. The access ID is fresh per attachment, independent of scope and service
labels, and is the same local session UUID used for opt-in tracked-read
references. A detached access reference retained after close is historical
metadata, not a credential or a means to reopen. Sessions for equal contracts
in different scopes cannot execute each other's local read attempts.

Only trusted Host assembly may call `host.revoke_scope(left_selection.scope)`.
No scope revocation or Host termination API is exposed through a consumer
connection. Revocation removes every route of that exact scope before
fallible cleanup, invalidates all its attached local sessions (including
those from other connections), and prevents further attach; it cannot rebind
the same label or retire a different scope/independent service. It is
idempotent for an already revoked scope on the same open Host; a foreign
incarnation or unknown scope is refused. Cleanup failure is reported and
does not restore routes; remaining selected sessions are still closed.
Individual session/connection close remains local and never revokes the
assembly scope. Even if all scopes are revoked, the Host remains an empty
open access boundary until explicitly closed. None of these actions
destroys, resets or advances underlying owners.

Scoped bindings may opt into existing detached read-attempt retention and
journals. Trusted assembly must independently select a journal namespace
unique to the intended owner history; within one Host a journal UUID cannot
be shared across distinct owner scopes (including legacy unscoped bindings).
Revocation closes live access and memory-only retained readouts while
preserving separately assembled journal metadata/recovery access. The
journal stores the service selection and local session identity, not the
Host's scope or an owner identity; cross-Host history selection is an
explicit trusted assembly responsibility. No owner state or retained access
can be recovered from it.

This is same-contract selection and revocation of independently **prebound
local routes**, not general owner discovery, authenticated scope admission,
lease/control transfer, coherent multi-owner reads or concurrency. A stale
actual source still fails owner preflight/read without opening another
scope; scope inventory is not a proof of currentness.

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
| `READ_REFUSED` | Actual provider `ConsumerRefusal` or local attachment expiry before owner entry; preserve the local reason and diagnostic, no success implied. |
| `CANCELLED_BEFORE_READ` | Local cancellation of a prepared reservation; no owner callback was invoked by this attempt. |
| `INDETERMINATE` | Unexpected failure propagated; neither a successful read nor an authoritative failure/rollback was established. |
| `NOT_RETAINED` | Key absent in this session, no owner invocation or claim about other sessions. |

`execute_read` invokes the existing selected owner `read()` path at most once
for a prepared attempt. A local lifetime gate may refuse actual entry after
a durable INVOKING marker. Otherwise the actual returned value or refusal is retained. It
repeats the actual owner guard even though attach performed preflight. Retrying
an existing reference, looking up status, and cancelling an already-invoked
attempt return the historical status; they do not invoke the owner or validate
freshness. Expected refusal is recorded explicitly; unexpected exceptions are
propagated and leave an indeterminate attempt that cannot be re-executed. There
is no timeout inference and no automatic retry. New ordinary reads remain
available through `read()`; fresh tracked values require an explicit new key.
Only cancellation **before** read invocation is supported. Cancellation is not
an owner cancellation acknowledgement and can neither undo a read nor alter an
owner operation. Only one selected Host call may enter at a time; other
owner/journal operations outside this Host remain caller-serialized.

The configured limit bounds retained **attempt count for this session**; it
is not a byte budget, global session cap or adversarial accounting scheme.
No eviction, replacement, or reuse of a completed/cancelled key occurs until
local session destruction. New keys at capacity fail closed with
`READ_ATTEMPT_CAPACITY_REACHED`; wrong session/selection fails with
`READ_ATTEMPT_SCOPE_MISMATCH`. Unknown matching-scope references return
`NOT_RETAINED` and never reserve or execute anything. Closing the route,
session, connection or Host revokes local access and discards retained attempt
in-memory history **before provider cleanup**, including cleanup failure. Detached values
already returned to the caller do not become revoked data, but they do not
confer present owner validity. A fresh attachment receives a separate scope;
there is no re-execution of old attempts through a new session. The default
tracked read route has no persistent recovery. Retained owner
diagnostics are local only, with no remote disclosure contract.

## Optional durable local read-attempt metadata

A trusted assembly needing process-restart recovery may additionally opt into
[`LocalReadAttemptJournal`](consumer_read_journal.py) using Python's standard
library SQLite. This is **metadata-only** history for the above existing local
read-attempt state machine, not a second authoritative Runtime operation ledger.
It does not serialize, restore or replay any read values, provider, owner
reference, Runtime request/result, or diagnostic. The SDK recovery interfaces
remain stdlib-only and never import EF. The independently selected
[SDK-only journal reader](../../echelon_forge_sdk/contracts/consumer_read_journal_recovery.md)
can reopen this same v1 file without the Host writer. No third-party
dependency or consumer file resolver is introduced.

The assembly independently establishes a trusted local database path, a
journal UUID unique to this intended history namespace, exact service selector,
and positive maximum attempt count across all sessions that use it. It calls
`create` (exclusive; never overwrites an existing file) for an explicitly new
history, or `open` (existing file only, no `create` fallback) using these same
independently selected expectations for recovery. The UUID identifies only this
local history, not the actual owner or a credential. Choosing to reuse a
particular history is an assembly responsibility, not inference from an offered
contract, caller key or stored metadata.

```python
from python.simulation.consumer_read_journal import LocalReadAttemptJournal

# journal_path, expected_journal_id and room_selection were independently
# chosen by trusted assembly and retained for explicit future reopening.
journal = LocalReadAttemptJournal.create(
    journal_path, journal_id=expected_journal_id,
    selection=room_selection, capacity=64,
)
host = EmbeddedReadHost(bindings=(
    EmbeddedReadBinding(room_selection, open_room_reader,
                        retained_read_limit=16, attempt_journal=journal),
))
# Separately and explicitly delegate this revocable metadata-only interface.
recovery = journal.recovery_access()
```

A binding must opt into positive in-memory retention and match the journal's
exact selector. The journal is not an attach selector. Existing bindings and
plain `read()` calls remain unchanged. Journal-enabled references add the exact
journal UUID to the fresh session UUID and selection; memory-only references
carry `None`. Only this exact live session can execute prepared references. The
journal reserves each attempt transactionally (identity and correlation labels
must encode as UTF-8, with the original label bounds). A prepared reservation
is committed before the reference is returned. `INVOKING` is committed before
entering the existing actual owner callback; a terminal local observation or
cancellation is committed before the corresponding tracked call returns. The
SQLite connection uses rollback-journal mode and `synchronous=FULL`. The
caller still serializes all accesses including actual owner operations.

| Recovered metadata state | What can be concluded |
| --- | --- |
| `PREPARED` | Reservation durably recorded; no committed entry marker. Not resumable through a new session. |
| `READ_RETURNED` | Old local adapter observed an actual read return and recorded it; the read value is **unavailable**, no currentness claim. |
| `READ_REFUSED` | Old local adapter recorded a provider or pre-entry lifetime refusal; v1-compatible reason retained, diagnostic and reading unavailable. |
| `CANCELLED_BEFORE_READ` | Old local reservation was cancelled before callback entry. |
| `INDETERMINATE` | Interrupted `INVOKING` marker or recorded unexpected failure; cannot know whether the owner read occurred/returned. No execution or rollback inferred. |
| `NOT_RETAINED` | No row for this exact reference; not authority evidence. |

`LocalReadAttemptRecoveryAccess.recover_read_metadata(reference)` returns the
separate detached `LocalReadAttemptMetadata` value, never a
`LocalReadAttemptStatus` with a misleading `None` reading. The assembly may
reopen a journal in a new process with the same exact expectations and provide
a new recovery interface without constructing a provider or attaching to a
live Host. The caller must retain its original reference (including session
UUID and journal UUID); no discovery or guessing by correlation alone. Wrong
journal/route fails with `READ_ATTEMPT_SCOPE_MISMATCH`. Fresh attachments keep
new session scopes, cannot execute/recover an earlier attempt as a live read,
and still perform the actual owner preflight. A returned historical metadata
record never grants source or owner access.

Persistence writes use conditional transactions and never silently degrade to
in-memory tracking. A storage failure with possible uncertainty makes this
journal instance unavailable to all tracked routes and recovery accesses;
new tracked reservation/status and new bound attachments fail closed with
`READ_ATTEMPT_JOURNAL_UNAVAILABLE`. A failed entry-marker commit cannot start
an owner callback. A failure after callback entry must not retry it; the old
persistent marker, if not finalized, is recovered as `INDETERMINATE`. Unexpected
owner exceptions still propagate and record an indeterminate attempt when
possible. Ordinary explicitly untracked reads remain available on an already
attached reader, without any durable-attempt claim.

Journal capacity is a fixed count across its entire retained history, not a
byte/disk quota, global EF/session budget, or an unbounded log. Existing keys
are never evicted or reused. Further reservations at the journal or per-session
count limit fail closed; full history may still be queried. Route, connection
and Host close revoke live access, release in-memory readings and leave the
assembly-owned journal intact. A separately supplied recovery interface may
close independently; journal close revokes its delegated recovery interfaces and
tracked access, releases the SQLite connection and keeps its persisted metadata.
An independently opened SDK-only recovery reader owns a separate connection.
Closing or reopening a journal does not resume anything, or close a World.

The qualification covers clean close and reopen, process interruption before
or after an actual read callback, actual SQLite transition-write failure,
wrong identity, malformed persisted state and bounded-capacity refusal. It
assumes trusted regular local database storage, no unexpected file replacement,
external modification or concurrent calls; SQLite transaction durability also
depends on filesystem/platform honoring synchronization. Not a distributed or
power-loss qualification, authenticated journal, owner state persistence, global
idempotency key, retention/compaction/migration service or exactly-once owner
operation guarantee. There is no automatic retry, credential, remote status,
durable readout or general operation cancellation. These distinctions are
intentional and do not shrink the wider RFC.

## Optional local active-session limits

Trusted assembly may supply `EmbeddedReadHost(..., limits=LocalReadHostLimits(
max_active_sessions=..., max_active_sessions_per_scope=...))` using the same
local owner module. The host-wide positive bound applies across all active
attachments, contracts and independent connections. The optional positive
per-scope limit (no larger than the host bound) groups every service in the
same independently assembled Host incarnation and owner scope. Unscoped
legacy routes use the host-wide limit only: no implicit owner scope is
invented. Omission preserves the unbounded existing capacity policy.

An exhausted valid route refuses with
`ConsumerRefusalReason.LOCAL_SESSION_CAPACITY_REACHED` *before* invoking the
owner factory or preflight read; malformed, foreign or revoked selectors
retain their original refusal. This local refusal is never a remote capacity
disclosure: the existing selected resource pipe/TLS v1 profile maps it to
the generic owner refusal without diagnostic. An in-progress factory or
preflight cannot recursively attach another session. The Host-local fence
also refuses competing operations; it does not authorize parallel owner calls.

Closing a connection/service/session, revoking its selected scope, or
closing the Host releases capacity as the actual route is retired. Failed
factory and preflight do not leave a phantom active session. A cleanup
exception remains observable under the existing route-first revocation
semantics: this limits *active local access routes*, not the number of
resources a broken external provider failed to reclaim. Other scopes and
their active sessions remain independent. No authentication, lease, owner
operation capacity, byte quota or general concurrent admission is inferred.

Actual neutral Content resource and existing InputLock evidence owners
exercise shared cross-contract scope grouping, host-wide refusal across
separate SDK connections, preflight failure, reentrant factory refusal,
cleanup, scope revocation and fresh attachment in
[`test_consumer_scoped_tls.py`](../../tests/runtime/bindings/test_consumer_scoped_tls.py).
The actual selected pipe test verifies compatibility of its old on-wire
refusal without another owner invocation.

## Optional selected-owner active attachment capacity

The actual selected owner can issue a shared fence with a positive exact
integer `active_session_limit`. For the maintained Room, Time, Completion and
Batch host factories, trusted assembly opts in at actual owner construction
with `RoomTemperatureObservationOwner(..., embedded_read_session_limit=...)`.
The same owner instance supplies its existing exact fence to all participating
Hosts, including independent assemblies and different service contracts. Default
`None` preserves the existing unbounded owner-local policy.

A valid attach obtains the existing Host/owner guards, reaps that Host's
expired routes, and checks existing Host capacity first. It then reserves one
active local attachment slot at **every capacity-bounded participating owner**
before entering any factory or actual preflight. An exhausted owner refuses
with the existing `LOCAL_SESSION_CAPACITY_REACHED`; any earlier reservations of
that same attach are unwound without opening a reader. No new wire/journal
reason is negotiated. An owner used in a multi-owner Batch reader consumes
one slot for the actual local attachment, not one slot per read or per result.

The successful session retains those exact slots until the route retires.
Factory/preflight/deadline failure, close/revoke, and same-Host lazy expiry
cleanup return the slots under the same guards even when provider cleanup
raises. A busy refusal does not retire a route or return its slots. An
expired attachment in another Host retains capacity until that Host expires
or closes it; there is no global reaper or implicit cross-Host revocation.
Duplicate close does not release another attachment's capacity. Trusted
assembly must explicitly retire its routes; dropping a live Host/session is
not an owner-guarded cleanup and does not reclaim this capacity by GC.

This extension bounds only actual participating **local access routes** shared
through the exact guard. Distinct independently constructed selected-owner
wrappers (even against the same Native source), nonparticipating calls,
direct Native operations, or external provider resources are not constrained
by this limit. It is not a lease, security principal, request/operation
authority, durable capacity ledger, or general #613 concurrency closure.
Actual shared-capacity refusal, cross-owner all-or-none reservation, factory
and preflight failures, expiry and cleanup failure are exercised against the
real maintained owners in
[`test_embedded_consumer_host.py`](../../tests/runtime/bindings/test_embedded_consumer_host.py).

## Optional bounded local attachment lifetime

Trusted assembly may specify `session_lifetime_seconds` on an
`EmbeddedReadBinding` (finite positive seconds, at most one day). Its default
`None` preserves the unbounded lifetime policy. A new exact attachment starts
its own monotonic deadline before factory/preflight; neither a read, retained
status query nor the detached access identity extends it. A factory returning
after expiry is closed without entering the actual preflight read; a late
preflight return is never published as an attached session. Every route
operation checks the deadline before entry and after successful completion; a
successful owner value arriving late is not returned to the consumer. Owner
work already entered is not interrupted or undone.

Expiry revokes the local reader on next access, or a subsequent valid attach
reaps expired readers before checking active capacity. It does not revoke the
prebound scope, expire other live readers, run a background timer, or close the
World. Immutable selector inventory does not run cleanup. Reaping an already
expired reader can surface its cleanup failure; no new provider is opened in
that failed attach. A successfully expired reader remains a closed historic
route with typed `LOCAL_SESSION_EXPIRED`. A fresh explicit attach uses the same
selected owner preflight and a new access identity and deadline. No old handle,
idempotency key or authority is revived.

A retained attempt that crosses the deadline after INVOKING metadata is
committed cannot enter the actual owner if expiry is already known. If the
owner really returned, its v1 journal may record READ_RETURNED, even though
the session refuses late delivery. Neither case establishes a delivery receipt,
rollback or authoritative outcome. Existing v1 journal/pipe/TLS compatibility
projects the new busy reason to OWNER_REFUSED and expiry to LOCAL_ACCESS_CLOSED;
local typed reasons remain explicit, and no private diagnostic is sent over
the wire. This is an attachment lifetime, not authentication, a transferable
or persistent owner lease, distributed grant, or real-time scheduling guarantee.

Actual two-scope neutral owners in [scoped Host tests](../../tests/runtime/bindings/test_scoped_consumer_host.py)
exercise overlap refusal around true owner invocation, connection close retry,
fresh independent scope access, timed-out factory/preflight and capacity
reaping. Actual journal transitions before/after owner entry and local late
delivery are checked in [journal tests](../../tests/runtime/bindings/test_consumer_read_journal.py).

## Remaining Host and operation obligations

Generalized provider discovery/selection, world creation, automatic or
stateful provider/owner composition, general owner-aware discovery and admission
for ambiguous equal-contract offers beyond explicitly prebound local scopes,
multi-service sessions and coherent cross-owner operations,
principal/session admission, authorization, leases
and control grants, owner lifecycle/clock termination, simultaneous access,
remote attach/detach/reconnect, safe revocation under concurrency,
general owner crash/disconnect recovery and isolation remain open. `ConsumerOperationAccess`
and `ConsumerOperationStatus` are held types only: the optional local read-attempt
path does not satisfy generalized authoritative operation admission, request
correlation/deduplication, durable status, cancellation, execution commit or
recovery. The durable metadata journal above does not advance authority evidence
or owner result persistence. Prior owner-issued request/result references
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
multi-owner consistency model.
[`test_scoped_consumer_host.py`](../../tests/runtime/bindings/test_scoped_consumer_host.py)
adds two actual neutral record owners bound to the same contract with
independent native World selections, exact scoped/foreign selector refusal,
fresh local access identities, independent read-attempt and journal namespaces,
owner-stale refusal without fallback, scoped revocation and cleanup failure
isolation from other scopes and legacy services.
The owner/connection contracts have corresponding isolated stdlib tests.
The local read-attempt tests
[`test_consumer_read_operations.py`](../../tests/runtime/bindings/test_consumer_read_operations.py)
use these same actual two owners and preflight, verify returned historical
values across a new publication and record update, owner stale refusal,
no-repeat invocation, cancellation before read, exact session/route scoping,
unknown-key behavior, bounded count, exact local selector inventory without owner
invocation, unexpected failures and revocation on
cleanup failure. [`test_consumer_read_operations_contract.py`](../../tests/architecture/runtime_contracts/test_consumer_read_operations_contract.py)
qualifies the isolated portable contract shape.
[`test_consumer_read_journal.py`](../../tests/runtime/bindings/test_consumer_read_journal.py)
qualifies the actual local SQLite metadata recovery and separate revocation
through the selected room, neutral text record and neutral Content owner,
including forced process termination and storage failures.
[`test_consumer_read_journal_contract.py`](../../tests/architecture/runtime_contracts/test_consumer_read_journal_contract.py)
checks the isolated metadata contract. These tests qualify no
retained live or concurrent owner access, general operation protocol, security,
standalone distribution, authoritative operation status, or remote transport.
