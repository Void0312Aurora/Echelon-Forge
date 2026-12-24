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
expected byte counts. The SDK verifies both raw pins before returning. The
Content owner schema is not reimplemented in the SDK; the reported license
and source are **declared metadata from the trusted peer**, not independently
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
