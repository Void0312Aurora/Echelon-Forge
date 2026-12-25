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
