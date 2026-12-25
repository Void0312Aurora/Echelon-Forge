# Consumer SDK client boundary (RFC #636)

This is the consumer-side Python layer, separate from the Runtime's
contract owners, simulation providers, and host. It depends on explicit
public contract selections and does not own World, Agency, UAA, scheduling,
identity, authorization, or publication. The independently owned Python SDK
product is a local release candidate, not a published release. The executable dependency policy permits this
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
archive receipt is supplied, from the separate installed SDK wheel, alone
or alongside the matching `cmo` wheel. It checks module import origins,
absence of implicit non-stdlib dependencies, exact bytes and tamper rejection.
These checks qualify the actual offline reader, not native/live/remote access.

## Deployment and security disposition

| Mode | Current trust boundary | Required owner/release work before further support |
| --- | --- | --- |
| Offline | Caller-controlled local regular files; independently supplied pins; bounded exact read and parse; no write. | Verified source selection, authorization/rights if required, declared history/provenance and manifest closure; untrusted filesystem confinement, resource and time limits, consistent concurrent publication and artifact release policy are not promised. |
| Embedded | Explicit in-process connection to an owner-prebound read Host with exact selection of one service per session. Trusted caller serialization of all actual owner access; no principal or lease authority. | General composition/host search and dynamic discovery, multi-scope admission and authorization, lease/role/control separation and invalidation, scheduler and owner effect boundary, concurrent access/callback/close rules, scoped errors/faults and actual owner verification. |
| Remote | General mode not qualified. Explicit selected [private-pipe and TLS resource candidates](process_read.md) have bounded local exchange and scoped principal admission; no general remote Host or failover. | Reviewed principal bootstrap/rotation/revocation and authorization, per-call scope/session/capability, transport security, parser/resource bounds, quotas/admission, cancellation/dedup/status recovery, safe telemetry/audit, isolation, teardown, hostile and fault-injection tests. |

`transport.EmbeddedConsumerTransport` connects only to an explicitly supplied
embedded `ConsumerHostAccess`. It never searches for a host or constructs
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

`connection.available_selections()` exposes the exact immutable selector inventory
of an explicitly connected endpoint implementing `ConsumerHostSelectionAccess`.
Unsupported endpoints and closed connections refuse; there is no catalog fallback,
provider invocation or inferred access grant. A listed service can still refuse
attachment or a later read. Trusted assembly may opt an individual selected,
detached read into `SelectedReadOperationAccess` (see
[local Host contract](../../python/simulation/consumer_host.md)). The bounded
session-local attempt history separates prepare, invocation, retained result,
pre-invocation cancellation and indeterminate failure. It is not the general
authoritative/durable operation lifecycle.

For explicitly named prebound owner scopes, `connection.available_scoped_selections()`
exposes the separate `LocalOwnerScopeSelectionAccess` inventory, containing the
Host-incarnation-scoped owner label and exact service selection. The client
chooses the independently intended scope and contract, not an arbitrary first
offer. Bare `available_selections()` and `attach(service_selection)` cannot
implicitly select a scoped owner. A scoped attachment exposes its fresh local
access identity through `LocalScopedReadSessionAccess.scoped_access`, not a
credential. Trusted assembly can revoke that scope across its connections
without retiring other scopes; consumer-side session/connection close is still
independent. This is a local trusted assembly slice, not generalized authenticated
multi-scope admission (see [Host contract](../../python/simulation/consumer_host.md)).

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
independent native World scopes, without replacing either owner. The
[multi-service Host tests](../../tests/runtime/bindings/test_multi_service_consumer_host.py)
verify both owner kinds in one immutable prebound Host with distinct sessions.

The `ConsumerTransport` and `ConsumerConnection` protocols remain structural;
they do not advertise a general Remote transport, wire schema, authentication, lease or authoritative
durable operation implementation. The separate selected resource pipe/TLS candidates use exact wire profiles and explicit trusted grant policy; these are not general Host connections. A separate opt-in local read-attempt metadata
journal supports explicit historical recovery, not replay or retained result data. The offline client remains disconnected and never
falls back to the embedded bridge. Its constructor preserves owner selection
errors and explicit static capability refusal. Outside-source and verified
wheel probes additionally verify that importing the connected client does not
load any provider or non-stdlib dependency. The independent [installed owner probe](../../tests/runtime/bindings/installed_consumer_owner_probe.py)
additionally executes the actual selected room, neutral record, inline authoring,
presentation resource, InputLock and recorded trace owners against exact installed
products. The extended probe additionally exercises prebound prefab compilation,
recorded reference history, static authored environment projection and journal
restart from the same exact products. Extended checks now cover same-contract
owner scopes and access revocation, selected latest publications, selected
checkpoint metadata, and a genuinely independent SDK-only process calling
actual Content via the [private-pipe candidate](process_read.md). The pipe does
not qualify Remote Host or any broader deployed transport. These remain selected services, not
general owner APIs. Qualification applies only to exact receipts of passing runs.

A successful static capability negotiation is not principal authentication,
contract selection is not World/role admission, and a valid digest is not a
signature. Missing capability must be explicit and fail closed; never route
an unsupported operation to a raw runtime, diagnostics path or a different
mode. An ordinary error must not expose unadmitted owner facts. No separate
SDK registry authorizes an effect. Full RFC security, administration,
lifecycle, compatibility and release requirements remain open.

## Product and packaging disposition

The local #636 candidate moves canonical sources once into
`echelon_forge_sdk`. The pure first-party
`echelon-forge-consumer-sdk==0.2.0` candidate owns that namespace;
`cmo==0.2.0` declares the exact SDK dependency and keeps its own
`python`, `gym_envs` and native members. No copied implementation or
implicit import fallback is provided. Build both from the same verified EF
source archive; see the [distribution qualification driver](../../tests/architecture/build_system/consumer_sdk_distribution_probe.py).
Candidate metadata and install checks do not authorize a public release, compatibility
promise or closure of all logical products of WP9. The native standalone C++
value package remains distinct; same-source matching does not establish stable ABI.

Keep the public contract version, package/source version, transport/wire
version, ABI and owner semantic profile separate. Only exact compatibility
that has been negotiated and tested may be advertised. No qualified Remote transport, extra binding, external dependency or ABI freeze is implied by this layout. See
[#636](https://github.com/Void0312Aurora/Echelon-Forge/issues/636) and the
existing Runtime and public contract owner documentation.
