# Runtime composition owner

The active producer emits `runtime_package_provenance.v2.json` and
`producer_metadata.v2.json`, with their corresponding v2 schema IDs and
closed actual source inventory. The SDK namespace relocation changes source
facts, not the Runtime request/lock/projection or detached identity bytes.
The historical v1 provenance and producer metadata schema files retain their
exact pre-migration bytes; the current producer/validator does not admit v1
receipts as current evidence. Verifying historical receipts requires their
exact prior source/interpreter/schema context; no source alias or silent
receipt rewrite supplies that evidence. The diagnostics v1 layout is unchanged.

This dependency-light, stdlib-only value layer owns the maintained Runtime
composition contracts, not native execution. It is separate from generic
[`echelon_forge_sdk/composition/`](../../../echelon_forge_sdk/composition/), whose reusable mechanics carry no
domain admission, and from [Authority and RunReceipt](../../runtime_contracts/).

| Owner | Responsibility |
| --- | --- |
| [manifest.py](manifest.py) | Requested and resolved low-level manifests and direct Runtime v1 semantics |
| [projection.py](projection.py) | Runtime request, authority registry and admitted catalog lock |
| [profile.py](profile.py) | Profile selection and typed projection |
| [plan.py](plan.py) | Closed execution plan and six-input joins |
| [evidence.py](evidence.py) | Runtime composition evidence |
| [registry_metadata.py](registry_metadata.py) | Immutable Engine-owned structural metadata derived from [native declaration rows](../../../src/core/engine/system_contribution_registry_rows.inc) |
| [package.py](package.py) | Descriptor, raw pins, profile bundle and overlays; package resolution |
| [package_provenance.py](package_provenance.py) | Actual Python producer source/interpreter provenance and diagnostics |
| [producer.py](producer.py) | Owner-validated ten-file handoff |
| [artifacts.py](artifacts.py) | Dependency-ordered pure owner products |

The production producer is Python rather than the former Node/Cordis package.
The shipped package descriptor and owner resources live in `packages/`,
`profiles/`, `overlays/` and `contracts/`. Native owners independently reparse,
validate, materialize and execute only admitted profiles. Existing interchange
artifact identities and serialized historical host tokens do not gain a new
meaning from this migration. No new backend, trust, plugin or execution owner
is admitted.

The package resolver's read-only Mapping view can be exported for inspection.
Such an export does not prove the original raw descriptor, profile, bundle or
overlay bytes. The producer and direct receipt builders require the resolver's
raw-input result, re-admit its exact octets and bind the five actual raw bundle
artifacts before declaring readiness. They verify the six owner inputs through
the closed-plan owner. Producer source evidence covers supplied actual source
bytes; it is neither an attestation inferred from an exported digest nor
native execution authority.

Default and bounded reference static graph emission use the same selected
engine metadata binder, registration/factory/domain owner comparison and
graph identity assembly. Static graph products express fixture identity;
independently observed native registration, owner scope and topology remain
authoritative for actual execution evidence.

Use the [central artifact graph CLI](../../../tools/maintenance/README.md) for
`generate`, `check` and explicit `produce`. Owner modules perform value operations,
not repository publication. Independent test-only Node oracles and native
Authority qualification remain distinct from production.
