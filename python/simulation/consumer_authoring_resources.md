# Selected embedded authoring inspection and immutable resource read

[Chinese](consumer_authoring_resources.zh.md)

Two concrete, independently selected read bindings advance the #636 World
Authoring (WP3) and Resources/Content (WP5) families. They preserve the
existing [ScenarioCompiler](../scenario/compiler/service.py) and
[Content presentation resource owner](../content/presentation_resource.py).
They are not a new compiler, general resource service, or live World API.

| Family | Exact contract reference | Version | Actual owner and selected facts |
| --- | --- | --- | --- |
| `WORLD_AUTHORING` | `ef.scenario.inline_compiled_inspection` | `1` | Inline ScenarioCompiler compile from independently selected raw JSON bytes |
| `RESOURCES_CONTENT` | `ef.presentation-resource.v1.selected_read` | `1` | Content owner verifies independently selected exact v1 static visual asset descriptor and body |

Both are synchronous, caller-serialized, trusted-local **EMBEDDED** reads.
The portable [authoring](../../echelon_forge_sdk/contracts/consumer_authoring.py),
[resource](../../echelon_forge_sdk/contracts/consumer_resources.py) and
[raw byte selection](../../echelon_forge_sdk/contracts/consumer_bytes.py)
contracts import no EF owner or engine. A `PinnedByteSelection` is the
explicit independent `raw-file-sha256.v1` pin and exact byte count. It does
not locate, own, authenticate, interpret or authorize bytes.

## Owner assembly and Host routing

Trusted assembly supplies independently selected immutable bytes,
semantic expectations, and positive local byte budgets. The caller does
not supply an arbitrary path, URL, mutable registry name, source
replacement, or per-read selection. Each binding opens a fresh adapter:

```python
from echelon_forge_sdk.contracts.consumer_authoring import INLINE_SCENARIO_INSPECTION
from echelon_forge_sdk.contracts.consumer_resources import PRESENTATION_RESOURCE_READ
from python.simulation.consumer_authoring import InlineScenarioInspectionService
from python.simulation.consumer_resources import PresentationResourceConsumerService
from python.simulation.consumer_host import EmbeddedReadBinding, EmbeddedReadHost

# Trusted assembly has already established selected_source, source_bytes,
# selected_resource, descriptor_bytes and content_bytes with independent
# expectations and local byte budgets. Nothing is looked up by the SDK.
host = EmbeddedReadHost(bindings=(
    EmbeddedReadBinding(INLINE_SCENARIO_INSPECTION, lambda: InlineScenarioInspectionService(
        selected_source, source_bytes,
        contract_ref=INLINE_SCENARIO_INSPECTION.contract_ref,
        contract_version=INLINE_SCENARIO_INSPECTION.contract_version,
        max_source_bytes=source_budget, max_product_bytes=product_budget,
    )),
    EmbeddedReadBinding(PRESENTATION_RESOURCE_READ, lambda: PresentationResourceConsumerService(
        selected_resource, descriptor_bytes, content_bytes,
        contract_ref=PRESENTATION_RESOURCE_READ.contract_ref,
        contract_version=PRESENTATION_RESOURCE_READ.contract_version,
        max_descriptor_bytes=descriptor_budget, max_content_bytes=content_budget,
    )),
))
```

Consumers use the existing [selected Host/session](consumer_host.md) via the
existing embedded transport and attach by exact family/reference/version. Each
session routes only its own selected contract. Failed preflight closes only the
new adapter, not another binding; there is no fallback. Reads repeat the actual
owner checks. Closing releases only that adapter and revokes its local read
access; already delivered immutable data cannot be recalled. Local
`ConsumerRefusal` preserves explicit owner refusal and close semantics; it is
not a secure remote diagnostic or authoritative operation result. Unexpected
owner exceptions remain observable. No principal authorization or concurrent
access guarantee follows from the selected local Host.

## Inline authoring inspection: source vs. product vs. World

`InlineScenarioSelection` selects exact source JSON bytes. Every read:

1. Checks the actual input and independently expected byte count against the
   local source budget; verifies the raw pin and byte count.
2. Decodes UTF-8 JSON, rejects duplicate keys, non-finite values and invalid
   UTF-8 scalar text, requires an object. Refuses any `imports` or `groups`
   block (even empty), before the compiler can attempt file dependencies.
3. Calls the maintained `ScenarioCompiler.compile_data` for this exact
   decoded source. All compiler shape, merge, projection and layout semantics
   remain the actual owner's implementation.
4. Requires the compiler to report inline provenance and no dependencies.
   Detaches the existing semantic product via `CompiledScenario.instantiate`
   and the same `encode_codepoint_finite_json_bytes` byte encoding the compiler
   measures. Verifies the existing compiler semantic digest against those
   detached exact product bytes and checks the local product byte limit.

`InlineScenarioInspection` supplies the independent source selection, actual
owner-reported name, zone/entity counts, warnings, compiled semantic SHA-256,
and immutable product bytes. The digest identifies the compiler's code-point
ordered finite Python JSON semantic product; it is not the source raw-byte
digest, an Authority canonical JSON v2 digest, runtime metadata closure,
build/configuration identity, or live WorldRef. Inspecting neutral inline
authoring is qualified. The service produces no mutable compiler object,
native handles, live World, execution, admission grant, or materialization
receipt. Byte limits cap admitted input and returned output, not compiler
CPU/memory, and do not imply an untrusted input sandbox.

A separate [selected prebound prefab authoring inspection](consumer_prebound_authoring.md)
qualifies the actual compiler's explicit top-level prefab byte inputs; it
does not change this inline-only contract or qualify general dependencies.

The WP3 target is unchanged. General definition/catalog discovery, imports,
dependency closure and approved-byte compilation including external inputs,
structured diagnostics, generation/plan, actual logical-definition to
instance/resource/runtime compatibility with admitted materialization
(W4/U3-W), as well as World/entity/environment spatial queries, GIS,
dynamics/time-control and W1/W2/W3 evidence, remain separate owner
qualification obligations. Inline inspection is neither an exact dependency
closure for the compiler's path cache nor a substitute for those gates.


## Selected static source to fresh Native Worlds

Trusted EF assembly can additionally use
`materialize_selected_static_scenario(authoring, selection=...)` on either
of the existing exact inline or prebound prefab authoring adapters.
This is a separate local owner operation, not a mutating SDK Host service.
The SDK's passive `StaticScenarioMaterializationSelection` independently
specifies the same selected raw source/prefab pins, an exact **expected**
compiler semantic-product raw-byte pin and size (not learned from the
result), and 1–16 exact uint32 per-World seeds. The default contract
`ef.scenario.selected_static_world_materialization 1` preserves its existing
admission profile. Explicit version 2
(`STATIC_SCENARIO_MATERIALIZATION_V2`) additionally requires an independently
selected `StaticScenarioFrameAnchor(latitude_deg, longitude_deg, height_m)`,
which is verified against the actual compiler's resolved local-frame anchor
before any Native owner creation. Both explicit and inherited anchor values
can be independently selected under v2.

Version 3 (`STATIC_SCENARIO_MATERIALIZATION_V3`) also requires independent
`StaticScenarioEnvironmentSettings`: base wind speed/direction/shear,
sun azimuth/elevation and an optional `StaticScenarioMaritimeSettings`
sea/wave override. `None` for the maritime setting means *not configured*,
distinct from an explicitly authored calm sea. These are already-canonical
provider settings, not sampled fields or compiler-learned expectations.

The supported static profile is flat terrain and the maintained zone layout
fields, with finite normalized geometry and positive zone dimensions,
explicit time step, no entity spawns, no randomization, no other
authored/runtime settings or external file lookup. Version 2 permits that
one additional existing compiler input, `environment.geodetic_anchor`;
version 1 continues to refuse it. Version 3 additionally permits the
maintained `wind`, `illumination` and `maritime` objects, restricted to
their supported speed/direction/shear, azimuth/elevation and
sea-state/wave-heading/wave-period keys. Defaults are compiler-owned.
The profile refuses noncanonical values that the provider would wrap or
clamp, non-zero wind reference altitude, unsupported layer settings and
non-object or unknown nested fields before creating Native owners. It does
not recreate the provider's normalizer or reinterpret the existing compiler.
It uses the
existing trusted source and compiler product budgets. This is a selected
profile, not a reduction of the ScenarioCompiler's ordinary capabilities
or an RFC-wide World count maximum. No data, graphics, model providers or
consumer-specific fallback are added.

The EF owner reuses the same actual pinned compile and checks the independently
selected compiler product before creating a fresh `RuntimeFacade`.
It passes the **same** compiler object with its actual runtime metadata
to the maintained `load_compiled_scenario_for_setup_target` route, not
re-decoded product bytes or an alternative layout compiler. No caller-selected
raw owner, callback or database locator is accepted. Existing Native setup
runs with the selected seeds, and preexisting fresh-constructor World refs
are retired. The operation observes healthy exact replacements, checks
actual Native World currentness, configured cadence and owner snapshot
episode seed, and records Native-issued identity bytes and the actual
World-payload digest. Independently, the trusted facade's
`read_world_geometry(expected_world_ref)` selects the exact current
incarnation, slot and generation; the batch owner checks generation under
its existing composition operation and reads the admitted provider's
settings export. It does not retain setup input, acquire a raw ECS lease,
or deserialize the broader state-transfer payload. Unavailable providers,
incomplete owner operations and unsupported rectangle representations
refuse. Geometry retains actual provider order (which may differ from
authored order due to surface priority). It records flat-terrain state
and exact rectangular name, local-frame center X/Y, width/length, heading
and numeric surface code. The same settings export now includes an actual
detached local-frame anchor (latitude and longitude in degrees, datum
height in metres; exact finite owner values, not a coordinate transform).
It is checked against the compiler's resolved frame for v1–v3. For v3
only, the actual base wind and sun scalars and maritime override presence
and values are independently compared to the selected and compiled canonical
configuration. The provider read is the same exact generation/operation
as geometry, and unselected thermocline configuration refuses. This is
a detached projection of stored provider settings, not a sample of the
environment response.
The materializer checks the exact multiset of
these normalized values, including duplicate occurrences, against the
independently pinned compiler layout before publishing evidence. The EF-only result is `(native_owner, detached_evidence)`;
trusted assembly retains the owner for required lifetime. Consumers may receive
the immutable evidence without Native access; it is not a live handle,
lease, execution receipt or cross-owner operation outcome. On failure no
partially initialized owner is returned. No previous live owner is altered.

Tests observe and forward the actual Native request (including its exact
compiled zone fields) and compare successful setup observations against
separate direct maintained setup owners. The legacy detached Native
`state_digest` **does not include scenario settings/zone geometry or clock**:
it is exposed as `native_world_payload_sha256`, never a complete materialized
layout or portable closure digest. The separate optional
`StaticScenarioWorldEvidence.native_geometry` projection records the
verified actual static geometry; old detached evidence constructed without
it retains explicit unknown geometry. Its optional `frame_anchor` similarly
preserves explicit unknown in old detached evidence. New v2/v3 value
validation requires every World to carry precisely the independently selected
anchor; missing or different values refuse without importing Native or the
compiler. The separate `native_environment` is absent for v1/v2. V3
requires every World to carry precisely the selected ambient settings, not just
one representative World. Neither these selected projections nor the
World-payload digest establishes all environment provider settings, loaded GIS
layers, terrain response, coordinate-transform parity, ordering/overlap
semantics, general spatial query
or arbitrary shape parity.
The owner operation is caller-serialized; broader
reference/provider admission, typed durable Host operations, general
resource/build/runtime metadata lock, entity/prefab materialization beyond
this isolated static layout, W4/U3-W and distinct production adopter
acceptance all remain required.

## Static visual resource exact-byte verification

`PresentationResourceSelection` selects an exact declaration key
(namespace/local ID/version), owner reference, declared media type and format
version, and **both** independent descriptor and content pins/sizes. Every
read checks actual and expected descriptor/body byte counts against separate
local budgets. It verifies the descriptor pin/size before parsing; the existing
Content owner parses the closed v1 descriptor. The descriptor's declared body
pin/size must equal the independent expectation; the owner's
`verify_presentation_resource` verifies exact key, owner, compatibility and
whole raw content bytes. This is the same body passed to the consumer, never
a re-open by name or re-encoding. `PresentationResourceReading` contains
that exact immutable body, the original descriptor, the selected expectations,
and owner-declared source reference and license. Neither declared media
format nor license/provenance proves interpretation, licensing rights,
signature, publishing permission or authorization. This service does not
render or parse media or claim a general resource format.

The WP5 target is unchanged. Actual resource discovery/resolve, independent
lookup and acquisition, typed dependency closure and validated resource
interpretation by real World/Agency consumers (U3-W/U3-A separately),
availability/publishing rights, storage and distribution, governed U4
decision, chunk/range/relocation/offline and cache retention/revalidation
remain explicit owner qualification obligations. This slice does not
implement an uploader, publishing store, access grant, resource cache,
general UAA registry, authorized remote/offline access or unrestricted
transfer.

The independent SDK-only local file route reuses this exact Content v1 codec
and the resource selection; it verifies both selected regular files within
their explicit descriptor/body byte budgets. The Content API and Embedded
read adapter still share one verifier. This is independently selected
immutable byte acquisition only, not a general resource registry, rights,
cache or remote acquisition contract.

## Qualification and dependencies

[test_selected_authoring_resource_services.py](../../tests/runtime/bindings/test_selected_authoring_resource_services.py)
uses a real ordinary empty-landscape compiler input and neutral static swatch
issued by the actual Content owner. It compares detached semantic bytes and
digest with actual independently invoked compiler output, verifies original
descriptor/body identity through the real reader and Host, exercises typed
wrong-key/owner/media/version/pin/size/substitution/malformed and byte-limit
refusal, external dependency input refusal before compilation, frozen
detached readings, failed-preflight isolation, exact route and independent
session/connection close. The portable
[test_consumer_authoring_resources.py](../../tests/architecture/runtime_contracts/test_consumer_authoring_resources.py)
checks exact pin and selection shapes without importing the engine or provider.
These selected witnesses advance only the named slices and preserve original
compiler/Content owner obligations and regression tests.
