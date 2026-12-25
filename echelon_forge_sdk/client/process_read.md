# Selected resource private-pipe candidate

This stdlib-only candidate addresses one transport interoperability step toward
WP8; it is not a Remote Host or a change to the Embedded/Remote/Offline
deployment model. The trusted caller supplies two connected blocking binary
streams, serializes all use, controls process/pipe lifetime and supplies exact
independent resource expectations. There is no process launch in the product,
endpoint discovery, network listener, authentication, authorization, multiplex,
automatic retry, timeouts, concurrent dispatch, or fallback. The caller must
close/terminate its own channel on protocol failure, including a peer that
doesn't respond. An untrusted peer is outside this qualification.

`ef.consumer.selected_read.pipe.v1` frames use an unsigned big-endian 4-byte
length, followed by an exact compact ASCII JSON object (finite values, sorted
code-point keys, no duplicate names, no extra fields). The negotiated exact
frame ceiling is 512..8 MiB; a larger or truncated frame is refused before
use. Sequence numbers are exact integers 0..2^53-1. One outstanding call;
select at sequence 0, then read or close. The initial selection matches the
exact service family/reference/version, payload profile and frame ceiling,
and the independently supplied resource identity, both raw SHA-256 pins and
sizes. An incompatible selector causes refusal, not substitution. No generic
method names or request-controlled filesystem paths reach an owner.

A frame ceiling can fit the selection handshake yet be insufficient for a
reading envelope; the owner-side writer then fails closed before emitting any
part of that result. Select a sufficient budget for the intended metadata.

The selected presentation-resource profile transfers detached owner-verified
descriptor/body as canonical base64, bounded by the selected frame and exact
expected byte counts. The SDK verifies both raw pins and the shared canonical
Content descriptor contract before returning.
The SDK does not reimplement the Content schema. Both wire profiles refuse
a duplicate reported source/license that disagrees with the exact pinned
descriptor; these are still **declared metadata from that descriptor**, not
validated authentication/rights, a signature or authorization. Server assembly
passes an actual selected local Content read access; it closes only that
reader, not the Host/World. Properly correlated owner refusals return only
their reason without diagnostic. Fault/EOF/invalid response closes the client
route and is not an authoritative operation result; it never retries.

```python
from echelon_forge_sdk.client.process_read import SelectedResourcePipeClient
from echelon_forge_sdk.contracts.consumer_process import resource_pipe_offer

# trusted caller established binary streams and independently expected selection
client = SelectedResourcePipeClient(
    incoming, outgoing, offer=resource_pipe_offer(65536), selection=expected_selection,
)
try:
    reading = client.read()
finally:
    client.close()
```

The paired owner-side entry `python.simulation.consumer_process.serve_selected_resource_pipe`
takes the same exact offer/selection and an actual prebound `SelectedReadService`.
Do not pass arbitrary caller-defined owner or file locators. The adopted
fixture transfers an actual Content-created neutral image swatch from a
separate process. The product protocol does not execute external commands.
The source adoption and exact wheel qualification use a genuinely SDK-only
interpreter, not a shared environment with hidden imports.

A coherent Remote service still requires owner admission, scoped principal
and authorization, authentication/TLS where appropriate, safe error visibility,
operation status/recovery, request budgets, timeouts and lifecycle, asynchronous
streaming, other negotiated profiles, performance and cross-version/platform
matrices. These remain held; the candidate does not qualify any of them.

## Additional selected binary and TLS candidates (round 8)

The legacy Base64 profile is unchanged. Select
`resource_bulk_pipe_offer(max_frame_bytes, max_payload_bytes)` explicitly for
`ef.consumer.presentation_resource_read.binary_chunks.v1`. The selected
aggregate descriptor/body budget is at most 64 MiB, independent of the
512..8 MiB per-frame ceiling. Exactly correlated JSON metadata is followed
by raw length-prefixed chunks with independently known lengths, in
descriptor-then-content order. The SDK exposes neither bytes nor a result
until both exact independent pins, canonical descriptor semantics and
the duplicated wire metadata's exact descriptor agreement verify. There is no automatic downgrade,
incremental public stream, random access, compression or resumable transfer.

`SelectedResourceTLSClient` and
`python.simulation.consumer_process_tls.serve_selected_resource_tls` reuse
these same negotiated profiles on connected raw sockets, wrapping and performing the TLS 1.3 handshake internally (pre-handshaken sockets are rejected).
Both endpoints require certificate verification and independently pinned
DER leaf certificate SHA-256, plus hostname verification on the client and
a finite socket timeout. Trusted assembly binds the expected peer to the
exact resource and actual owner factory. Only after peer verification and
exact negotiation may the server obtain the selected reader. The socket and
reader are closed on exit; the underlying owner/Host is not. The caller
provisions trust, certificates, and the connected raw socket; no concurrent TLS context mutation is supported. A certificate pin
is not general authorization or a principal/lease registry. This is only a
selected TLS route candidate, not a qualified Remote Host, PKI lifecycle,
distributed authority, owner cancellation, discovery or public service.

### Selected certificate-principal admission (round 9 candidate)

The new **explicit** `ScopedResourceTLSSelection` combines the full exact
Host incarnation and owner scope, resource pins and offer. It uses a distinct
scoped initial selection profile with a 16 KiB maximum handshake, never falling
back to the prior unscoped profile. The previously qualified unscoped Base64
and binary profiles are unchanged. The client supplies only this independently
selected route and the expected server leaf pin; it cannot supply its own
principal identity, credential grant, locator or raw owner.

Trusted server assembly creates a `ScopedResourceTLSAuthority` over one
dedicated actual `EmbeddedReadHost` and a finite immutable tuple of
`ScopedResourceGrant` policies. A verified TLS 1.3 leaf certificate maps to
exactly one trusted principal, whose grant covers one exact route. Missing,
unknown, expired, revoked, occupied or exhausted grant requests all receive
the same initial refusal. No reader opens before exact peer/route admission.
The trusted authority permits one active attachment per grant; the finite
read-attempt budget is cumulative across attachments. A separately optional
`ScopedResourceGrant(max_attachment_attempts=...)` bound (1..1,000,000)
limits authorized exact-route Host opening attempts across reattachments.
It charges before Host attach, including its actual factory/preflight read,
failed preflight or post-opening lease/deadline expiry, and does not refill
on close. Missing/foreign/occupied/revoked/exhausted grants or expired
partial requests refused before Host attach are not charged. The attachment
and explicit read budgets are separate; reaching either refuses future
attachment using the same original generic owner refusal, not a disclosed
quota or a new wire field. Omission retains prior policy; use the explicit
bound to limit attach/close churn. Trusted explicit grant
revocation closes that reader, not the Host. A new grant cannot implicitly
rebind a previously revoked one. Leases use monotonic time from assembly,
checked before opening, before Owner read, and after a successful Owner read;
expiry/refusal never asserts an authoritative execution outcome. All Owner
calls through this dedicated Host and grant revocation are serialized.

This is an actual narrowly scoped administration mechanism, not general
Remote Host/PKI management or an externally accessible listener. The
caller provisions trust, socket, principal mapping, and independently
selected Host scopes and resource expectations. The lease does not bound
the duration of a blocking Owner call, interrupt an in-progress read, or
retract accepted detached bytes already being sent. Idle socket timeout alone is
not a complete request/transport deadline. No cross-process durable policy,
distributed grant, general quota/rate limiting or token issuance is claimed.


### Explicit local TLS exchange deadlines

The existing selected TLS routes additionally accept the optional
`request_timeout_seconds` argument at both
`SelectedResourceTLSClient` and
`serve_selected_resource_tls` / `ScopedResourceTLSAuthority.serve`.
It is a finite positive local monotonic elapsed-time budget of at most one
day. It is separate from the already-required finite socket timeout (which
also bounds the TLS handshake) and the grant's independently enforced lease.
It does not add a wire field, change either exact payload profile, or make the
client responsible for an owner's admission/deadline decision. An invalid local
policy is refused before the TLS handshake and before socket ownership transfer.

The client starts a new budget for selection, each read, and close, including
request bytes, all response frame headers/bodies and binary chunks, and final
exact pin verification. The server starts its own budget while awaiting the
initial selection and anew while awaiting each subsequent request, including
the admitted read and output; it may therefore close an idle route at that
budget before its socket inactivity timeout. A slow but continuously sending
peer cannot replenish either local budget by sending more partial frames.
No synchronized timestamps or common deadline negotiation are implied.
Omitting the option preserves the existing socket inactivity timeout behavior.

An expired local budget raises
`echelon_forge_sdk.contracts.consumer_tls.TLSRequestDeadlineExceeded`, closes
the affected route, withholds any incomplete/late result, and never
automatically retries. Other protocol/transport errors and typed refusals
retain their original distinction from owner outcomes. An authenticated
scoped server checks its budget again after acquiring the serialized Host
lock and immediately after a successful actual owner read. If the first
check fails, no additional read attempt is charged or invoked; if the second
fails, that actual read attempt remains charged and no late response is
accepted. Explicit reattachment must pass the same exact trusted admission
and uses only the remaining cumulative grant budget. No previous response,
execution status or right to retry an interrupted operation is reconstructed.

This is a transport deadline, not an interruptible owner operation. A server
blocked inside an owner call (or waiting for its lock or cleanup) may return
later than the budget; the client must apply its own budget to stop waiting,
and previously transmitted detached bytes cannot be recalled. No general
asynchronous cancellation, durable status recovery, service listener, or
Remote-mode support is claimed. Real TLS tests cover slow headers, all-chunk
deadlines, actual late owner results, independent scope lock contention,
cleanup, explicit reattachment and budget exhaustion, alongside the existing
exact installed owner probes.

## Independently selected Experiment InputLock artifact route

The exact `ef.consumer.input_lock_artifacts.base64.v1` offer uses the existing
`echelon_forge.experiment.input_lock_artifacts` version 2 owner contract.
`SelectedInputLockPipeClient` and `SelectedInputLockTLSClient` reuse the same
canonical frames, sequence/refusal handling, TLS peer admission and total
exchange deadline. Trusted server assembly independently binds the exact pair
and actual Experiment owner factory before connection. The selection and worst-case
response frame must fit the negotiated budget before acquisition. Each read invokes
that owner, and the SDK verifies both independent raw pins and exact byte sizes.
No request-controlled path selection or semantic status is carried by the protocol;
returned `InputLockArtifactBytes` can contain owner-authored document metadata but
is not an admitted outcome, a RunReceipt or execution authority. The actual owner
can refuse changed artifacts; the detached result is not a currentness guarantee.
Private pipes still require trusted assembly; the TLS route verifies both peers
on a supplied connected socket. Neither is a general Remote Host, job authority,
listener, principal registry or persistent resumable operation service. Existing
resource base64/bulk and scoped TLS exact contracts remain unchanged.

The independently negotiated `input_lock_bulk_pipe_offer(frame_bytes, aggregate_bytes)`
uses `ef.consumer.input_lock_artifacts.binary_chunks.v1` for the same v2 owner.
This profile checks the independently selected total byte count (at most 64 MiB)
and exact selection frame before acquisition. Its correlated empty reading
envelope is followed by bounded raw chunks in projection-then-native order,
using the existing Content bulk chunk implementation. A client with a
small frame budget can read larger actual artifacts without Base64 expansion.
Neither artifact is exposed separately: both sizes and raw pins must verify
before returning the immutable pair. Incorrect length, order, pin, EOF or
metadata terminates the affected route. Existing Base64 and Content profiles
are preserved; no downgrade, retries, resumability, streaming result, or new
authority semantics are implied.
