# Consumer capability inventory and exact compatibility selection

[`consumer_capabilities.py`](consumer_capabilities.py) names the complete
Consumer SDK target envelope. It is a maintained, read-only inventory of
contract concerns and owner prerequisites, **not a runtime capability
advertisement, provider registry, permission, endpoint discovery service, or
support declaration for an installed SDK product**. It derives the one actual
detached reader descriptor from the existing Runtime identity projection
owner; it does not create a new identity schema, wire protocol or reader.

## Full scope, distinct from availability

The target still includes embedded, remote and offline deployments. No
family-wide completion is established. Every inventory row has `HELD` full
scope, a complete target description, owner source references, prerequisite
owner decisions/evidence and a held reason. `qualified_slices` cite actual
bounded previous checks only; they neither close the family nor imply the
same evidence in another mode, owner, provider, build, ABI, platform or
release. Value-only distribution and pre-deployment interoperability candidates have no deployment mode.
No active Host is discovered and no scope is authorized by the inventory. The
selected trusted local [World read service](../../python/simulation/consumer_room.md)
adds bounded embedded evidence (exact ordinary-room view/version, current
owner guard and immutable result, caller-serialized). The selected neutral
[text record](../../python/simulation/consumer_record.md) adds a second distinct owner
read with fixed admitted resource/member, record revision and World attachment.
The local read Host and [embedded client](../client/README.md) qualify
only explicit owner-prebound exact service attachment, two actual owner kinds
within one Host, and isolated session, connection and reader close, with no
World destruction. Each session selects one exact service; duplicate or
ambiguous selectors are rejected rather than resolved by the client. The static inventory
does not open any endpoint or imply role authorization, control, general
Host discovery, leases, concurrency, mutation, remote or operation recovery;
family-wide access and all other owner, security and lifecycle exits remain held.

The following traceability maps the original
[Consumer SDK RFC #636](https://github.com/Void0312Aurora/Echelon-Forge/issues/636)
families to the reviewed work packages; the implementation ledger retains
the complete responsibility under each ID. Dependencies are scoped—not a new
whole-RFC predecessor gate. The audited existing owners and prerequisite
semantics are available through `consumer_capability_family`. Shared
contract, Host, SDK, security, release and adoption verification apply
where relevant.

Additional bounded Embedded evidence covers exact prebound endpoint selector
inventory, retained/cancelled selected read attempts through the actual local
Host, [inline ScenarioCompiler inspection and static Content byte reads](../../python/simulation/consumer_authoring_resources.md),
and [actual Experiment InputLock and recorded trace manifest evidence](consumer_evidence.md).
These use trusted caller serialization; none establishes general discovery,
admission, dependency closure/materialization, rights, execution/replay, or
durable owner outcomes. All seventeen full families remain held.

Additional independent bounded checks cover:
- [Prebound prefab compile inspection](../../python/simulation/consumer_prebound_authoring.md): exact independently selected top-level prefab dependencies via the existing compiler, not general dependency closure or materialization.
- [Durable local read-attempt metadata](../../python/simulation/consumer_host.md): opt-in SQLite journal, explicit recovery of earlier exact attempt metadata (not the reading, operation authority, or automatic retry).
- [Recorded reference history](consumer_history.md): selected exact trace/branch transition and snapshot-reference pages, seek and comparison, not stored World snapshots, playback or a live stream.
- [Static authored environment projection](consumer_environment.md): independently pinned source and expected projection, existing Environment owner, not dynamic sampling, materialization or generation.
- [Standalone C identity value candidate](../../native/runtime_contracts/README.md): optional shared package, C11 and ctypes installed checks, no live services or stable ABI.

Additional owner-backed checks include:
- [Exact local owner scopes](../../python/simulation/consumer_host.md): selected same-contract attachments and scoped revocation, not principal admission or general lifecycle.
- [Latest publication pull](consumer_publication.md): actual Native selected latest cursor and gap semantics, not a retained stream.
- [Selected checkpoint metadata](../../python/simulation/consumer_checkpoint.md): independently pinned owner facts of a private capture, not external state or restore.
- [Private-pipe interoperation](../client/process_read.md): selected resource compatibility and actual isolated SDK-only process access, not a qualified Remote Host.

They supplement, never replace, the original full targets and gates.

| Stable family ID | Original capability family | Primary work packages |
| --- | --- | --- |
| `platform_discovery` | Platform, host and discovery | 1, 2, 8, 9 |
| `session_lifecycle` | Session and lifecycle | 1, 2, 9 |
| `world_authoring` | World authoring and materialization | 3, 5 |
| `world_entity_access` | World and entity access | 1, 3, 6 |
| `environment` | Environment | 3, 5, 6 |
| `dynamics_time` | Dynamics and time | 2, 3, 7 |
| `information_views` | Information and views | 4, 6, 9 |
| `agency_policy_tasking` | Agency, Policy and Tasking | 4, 5, 7 |
| `resources_content` | Resources and content | 5, 8, 9 |
| `snapshot_events_streaming` | Snapshot, events and streaming | 6, 8 |
| `state_transfer` | State transfer | 3, 4, 5, 7 |
| `replay_offline` | Replay and offline | 6, 7, 8 |
| `experiment_research` | Experiment and research | 7, 8 |
| `batch_learning` | Batch, high throughput and learning | 2, 7, 8 |
| `diagnostics_evidence` | Diagnostics and evidence | 1, 2, 6, 7, 9 |
| `administration_security` | Administration and security | 2, 5, 8, 9 |
| `extensibility_tooling` | Extensibility and developer tooling | 1, 2, 8, 9, 10 |

World/Dynamics (#545), Agency/Information (#549), UAA (#564), identity
currentness, actual owner admission, lifecycle and outcome work retain their
own obligations. The bounded selected room owner, synchronous completion
and detached identity artifacts are not general live access, multi-client
leases, concurrent authority, coherent stream/cursor, state-transfer closure
or all-domain support. Existing owner-specific paths continue to own their
semantics and actual qualification. Missing functionality remains explicitly
held; no family, target mode or owner path is silently dropped based on
current consumer demands.

## Contract discovery and exact local selection

```python
from echelon_forge_sdk.contracts.consumer_capabilities import (
    RUNTIME_IDENTITY_READ_OPERATION,
    ConsumerCapabilityFamily,
    ConsumerDeploymentMode,
    consumer_capability_catalog,
    consumer_capability_family,
    detached_identity_capability,
    negotiate_detached_identity_capability,
)

# The full ledger contains held families as well as prior scoped evidence.
ledger = consumer_capability_catalog()
environment_target = consumer_capability_family(ConsumerCapabilityFamily.ENVIRONMENT)

# One known source-level reader, not a live endpoint.
local_reader = detached_identity_capability()
selected_contract = negotiate_detached_identity_capability(
    family=ConsumerCapabilityFamily.REPLAY_OFFLINE,
    operation=RUNTIME_IDENTITY_READ_OPERATION,
    mode=ConsumerDeploymentMode.OFFLINE,
    kind="runtime_identity_128",
    schema_version="ef.runtime-identity-projection.v1",
    digest_profile="raw-file-sha256.v1",
)
```

The consumer selects the kind, version and profile independently of the
untrusted artifact; the example intentionally requires an exact known
version. `detached_identity_capability()` obtains the supported descriptor
from [`runtime_identity_projection.py`](runtime_identity_projection.py),
including the actual kind set and byte limit. The selector refuses unknown
family or deployment mode, a held family, another operation or deployment
mode, and any incompatible identity kind/schema/profile. It returns the
existing immutable `RuntimeIdentityReadContract` without automatic upgrades,
fallbacks or caller-created offers. `ConsumerCapabilityRefusal.code` names the
selection refusal; the canonical owner error is preserved as its cause for
incompatible detached formats. This is **not** an authorization, artifact
verification, pin selection, live owner receipt or evidence of freshness.
The actual consumer still constructs its independent selected content pin
and uses the [bounded pair reader](runtime_identity_artifact_files.py) and
canonical verifier; a matching format alone cannot accept bytes.

Family and mode are exact typed enum members. Unknown values or raw strings
are refused at this layer; clients that parse user text explicitly validate
that text before constructing the corresponding enum. Capability evidence
and descriptors are ordinary passive data, not bearer tokens. This catalog
cannot negotiate even an otherwise valid operation as embedded or remote.
The one exact offline reader consumes caller-selected regular local files;
no symlink confinement, concurrent filesystem snapshot, authentication or
cross-release promise is made. The separately installable
[native identity value package](../../native/runtime_contracts/README.md)
remains value-only; neither package version matching nor v1 field shape
provides a cross-release native ABI or runtime admission.

## Evolution and verification

Extend an exact capability through owner-specific contracts and actual
owner/consumer evidence, keeping public API source versions, native ABI,
transport encoding, artifact compatibility and semantic qualification
separate. A future live advertisement must be computed by the actual admitted
Host/composition and check caller scope, current availability and limits;
it must not enumerate this design inventory as a successful endpoint list.
The static inventory does not import native providers or execute code named
by an owner reference. Do not add a generic service registry or a single
artifact-shaped schema for future domains.

The focused test `tests/architecture/runtime_contracts/test_consumer_capabilities.py`
checks the original independent 17-family list, maintained source references,
held status, exact descriptor parity across all supported identity kinds,
wrong family/mode/operation/version/profile refusal, and independent byte
verification after successful compatibility selection. Actual artifact,
source-only offline consumer, and native package qualification remain in
the referenced owner tests; none is substituted by catalog tests or a global
pass flag. Installed, transport, security and supported release/version
matrices remain separate owner/adopter gates.

### Round 8 owner-backed evidence

The target ledger remains unchanged. Additional evidence is the [selected
Native completion status](consumer_completion.md), [owner-controlled
sampled publication retention](consumer_sampled_publication.md),
[detached selected checkpoint metadata file](../../python/simulation/consumer_checkpoint.md),
and [exact binary profile / TLS route candidate](../client/process_read.md).
These qualify only their recorded scopes; the complete affected families
remain held, and no candidate qualifies Remote deployment.

### Round 9 actual owner foundations

Additive evidence: [pre-effect Native admission and retained status](consumer_admitted_step.md),
[actual neutral record coherent commit journal](consumer_record_journal.md),
[explicit independently selected neutral text state export/import](../../python/simulation/consumer_checkpoint.md),
and [scoped certificate-principal read admission](../client/process_read.md).
The old selected successful-completion, sampled observation and metadata-only
contracts stay distinct. The policy candidate is a real scoped security
mechanism, not a general Remote deployment qualification. No target or
prerequisite of the full family ledger is removed.

## Additional owner-backed evidence (WP2, WP3, WP4, WP7, WP8)

- [Actual durable record history](consumer_record_journal.md): same real owner commit boundary with selected bounded durable history and explicit retirement.
- [SDK-only read-attempt metadata recovery](consumer_read_journal_recovery.md): actual selected Host metadata history, no result values or Native attachment.
- [Selected durable admission and recovery](consumer_durable_steps.md): actual pre-effect admission, committed execution intent, actual terminal persisted before releasing the Native slot, and independent offline recovery with explicit uncertainty after loss.
- [Selected time facts and fixed-step control](consumer_time.md): actual configured cadence, selected World elapsed clock and publication facts; exact Native reservation competes with independently assembled control; no generalized clock or scheduling claim.
- [Selected Agency member admission](consumer_agency.md): actual current member, role, Policy resource pins and declared interface; no executable Policy or general participation grant.
- [Selected CPU batch](consumer_batch.md): ordered actual multi-World observations, explicit per-cell validity and independently pinned detached CPU buffer.

None changes a full family status or waives any original exit.
