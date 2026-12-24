# Consumer SDK client boundary (RFC #636)

This is the consumer-side Python layer, separate from the Runtime's
contract owners, simulation providers, and host. It depends on explicit
public contract selections and does not own World, Agency, UAA, scheduling,
identity, authorization, or publication. It is not yet the separately
released Python SDK product. The executable dependency policy permits this
layer to consume the contract layer and itself, not owner implementations.

## Actually supported client slices

`offline.OfflineIdentityClient` accepts the existing
`RuntimeIdentityArtifactSelection`; every read delegates to the maintained
P3-B detached artifact reader. The caller provides the selected kind, schema
version, digest profile and independently authenticated/obtained exact
SHA-256 pin. No implicit default, auto-discovery, fallback, write, cache or
live host connection. The returned `VerifiedRuntimeIdentityArtifact` is a
detached immutable value. This is not a historical snapshot/replay reader,
not a live entity lookup, and not authenticity or authority evidence.

Run the [independent example](../../examples/consumer/read_runtime_identity_artifact.py)
with the chosen source projection and pin; do not infer the expected digest
from the sidecar being checked. The existing outside-source probe also runs
this client using exact extracted source and, when an actual production
archive receipt is supplied, from the installed `cmo` wheel. It checks
module import origin, absence of implicit non-stdlib dependencies, exact
bytes and tamper rejection. This is a qualification of the offline client
within that artifact, not a separate wheel or native/live/remote release.

## Deployment and security disposition

| Mode | Current trust boundary | Required owner/release work before further support |
| --- | --- | --- |
| Offline | Caller-controlled local regular files; independently supplied pins; bounded exact read and parse; no write. | Verified source selection, authorization/rights if required, declared history/provenance and manifest closure; untrusted filesystem confinement, resource and time limits, consistent concurrent publication and artifact release policy are not promised. |
| Embedded | Explicit in-process connection to an owner-prebound selected read Host. Trusted caller serialization of all actual owner access; no principal or lease authority. | General composition/Host discovery, multi-scope admission and authorization, lease/role/control separation and invalidation, scheduler and owner effect boundary, concurrent access/callback/close rules, scoped errors/faults and actual owner verification. |
| Remote | Not available. No socket, credential, auth, transport or failover implementation. | Reviewed principal bootstrap/rotation/revocation and authorization, per-call scope/session/capability, transport security, parser/resource bounds, quotas/admission, cancellation/dedup/status recovery, safe telemetry/audit, isolation, teardown, hostile and fault-injection tests. |

`transport.EmbeddedConsumerTransport` connects only to an explicitly supplied
embedded `ConsumerHostAccess`. It neither discovers a host nor constructs
owners, and does not return the owner-side Host termination interface. Each
connection tracks only sessions attached through that connection. Connection
close prevents further attachment through retained connection access, closes
those sessions (including their selected readers), and does not close the
owner Host, other connections, or the World. The maintained local Host revokes each route before fallible
cleanup. Unexpected cleanup failures remain observable; a nonconforming
external endpoint whose close fails before revocation cannot be forced to
revoke by this client. The owner controls every service selection and revalidates
the actual selected source rather than accepting static capability evidence.
These rules require trusted caller serialization of all access, not concurrent
or remote session security.

A trusted embedding application receives an already owner-bound endpoint from
EF assembly; the consumer need not import the simulation provider. For example:

```python
from echelon_forge_sdk.client.transport import EmbeddedConsumerTransport
from echelon_forge_sdk.contracts.consumer_capabilities import ConsumerCapabilityFamily
from echelon_forge_sdk.contracts.consumer_host import ConsumerServiceSelection, SelectedReadService

def read_selected_room(endpoint):
    selection = ConsumerServiceSelection(
        ConsumerCapabilityFamily.WORLD_ENTITY_ACCESS,
        "runtime.ordinary_room_temperature", "1.0",
    )
    connection = EmbeddedConsumerTransport().connect(endpoint)
    try:
        session = connection.host.attach(selection)
        reader = session.service(
            selection.family, contract_ref=selection.contract_ref,
            contract_version=selection.contract_version,
        )
        if not isinstance(reader, SelectedReadService) or not selection.matches(
            reader.family, contract_ref=reader.contract_ref,
            contract_version=reader.contract_version,
        ):
            raise RuntimeError("unexpected selected read contract")
        return reader.read()
    finally:
        connection.close()
```

The exact domain contract determines the returned immutable value; a structural
type check alone does not establish access. The
[actual independent client tests](../../tests/runtime/bindings/test_embedded_consumer_client.py)
exercise this routing/lifetime pattern with two real neutral services and
independent native World scopes, without replacing either owner.

The `ConsumerTransport` and `ConsumerConnection` protocols remain structural;
there is no remote transport, wire schema, authentication, lease or durable
operation implementation. The offline client remains disconnected and never
falls back to the embedded bridge. Its constructor preserves owner selection
errors and explicit static capability refusal. Outside-source and verified
wheel probes additionally verify that importing the connected client does not
load any provider or non-stdlib dependency. That import check does not prove
installed embedded owner behavior.

A successful static capability negotiation is not principal authentication,
contract selection is not World/role admission, and a valid digest is not a
signature. Missing capability must be explicit and fail closed; never route
an unsupported operation to a raw runtime, diagnostics path or a different
mode. An ordinary error must not expose unadmitted owner facts. No separate
SDK registry authorizes an effect. Full RFC security, administration,
lifecycle, compatibility and release requirements remain open.

## Product and packaging disposition

The existing `cmo` wheel currently owns the broad `python` package namespace.
The independent source-level client currently reuses its contract modules;
shipping those same paths in another wheel would create two distributions
owning identical installation paths and risk uninstall/upgrade collisions.
No duplicate standalone wheel is generated. A distinct independently
installable contracts/client product needs an accepted namespace and shared
owner-migration/dependency/version decision before introducing new wheel
metadata. The native standalone C++ value package is independent already;
source-level package matching does not establish stable ABI.

Keep the public contract version, package/source version, transport/wire
version, ABI and owner semantic profile separate. Only exact compatibility
that has been negotiated and tested may be advertised. No remote transport, extra binding, external dependency or ABI freeze is implied by this layout. See
[#636](https://github.com/Void0312Aurora/Echelon-Forge/issues/636) and the
existing Runtime and public contract owner documentation.
