# ADR: field-level policy observation and action admission

Language:
- English canonical: `policy_observation_action_contract_adr.md`
- Chinese companion: [policy_observation_action_contract_adr.zh.md](policy_observation_action_contract_adr.zh.md)

Document kind: `decision`
Lifecycle: `accepted`
Canonical: `docs/decisions/policy_observation_action_contract_adr.md`
Owner: `architecture/agent-contracts`
Last verified: `2026-12-03`

**Status:** accepted by the repository maintainer on 2026-12-04 through RFC #365.
The target architecture is one algorithm-agnostic Policy protocol. The earlier
qualification notes below are historical evidence for bounded consumers and
legacy migration; they do not preserve algorithm kinds as target architecture.

## Decision: one universal Policy abstraction

Policy is one first-class decision component. It accepts an owner-admitted
observation and decision context, then produces an output conforming to its
declared action/output contract. Implementations may use any algorithm, model,
program, human-input adapter, framework, language, or external service. The
core runtime does not classify, dispatch, authorize, or require registration
metadata according to the implementation technique.

The normative lifecycle is the structural protocol already exercised by the
maintained runtime: `reset(context)`, `decide(observation, context, dt)`, and
`close()`. Implementations do not need to inherit from a framework-specific
base class. A user-defined implementation is eligible by satisfying the
protocol and the same admission and owner endpoint checks as a built-in one.
Execution concerns such as local/native/remote hosting, synchronous/asynchronous
transport, cancellation, or process isolation belong to explicit adapters and
capabilities, not algorithm kinds.

## Descriptor and identity

`PolicyDescriptor` contains stable `policy_id` and `version`, the observation
contract, the output/action contract, lifecycle timing/statefulness requirements,
optional checkpoint provenance, and optional opaque metadata. It has no
normative `categories`, `kind`, `model_kind`, or algorithm-type parameter.
Algorithm/framework/language/provider/author labels may be recorded as arbitrary
metadata for discovery, diagnostics, or evaluation only. Core selection,
admission, dispatch, and authorization must ignore that metadata.

Registry resolution uses stable Policy identity/version and owner-approved
domain, role, and contract compatibility constraints. A registry may retain
implementation factories behind its boundary, but the Agent runtime consumes
only the universal Policy protocol. Registry lookup does not grant authority.

## Admission and authority

Admission validates input/output compatibility: field identity/version, shape,
dtype, units, frame, timing, provenance, optional projection, supported output
endpoint, and owner-issued Agent/Role grants. The descriptor is not an authority
claim. Neither metadata, implementation provider, artifact digest, nor registry
status grants visibility or action rights.

Static compatibility is checked before binding or side effects. Every produced
action/output is validated at the owning endpoint against current mask,
authorization, expiry, timing, and domain-specific constraints before it can
change the simulation world. Native and domain owners remain authoritative for
command validation and world mutation.

The maintained Air `create_air_execution_input_agent` is a concrete host-input
adapter on this same protocol, not a privileged human Policy category. The host
supplies `read_input(admitted_observation, context, dt)`; the existing binding
projects only selected fields, applies the same action bounds and current owner
authorization, then builds the same PilotAction for normal native submission.
It neither opens a UI nor authenticates a person, and does not claim the
scripted configuration checkpoint as input provenance. The supplied Policy id
is identity only, not a visibility or action grant. A deterministic recorded
input trace can reproduce the automated output/native trajectory under the
same contracts. Callback/model private continuation remains unsupported.
Reset/context remains trusted host input rather than a filtered observation
interface; the host must control its contents. This adapter is not isolation.

## Separation of responsibilities

- **Agent/Role:** identity, role, observation visibility, authority, and action
  permissions.
- **Policy:** decision transformation from admitted input/context to declared
  output. It does not own grants or world mutation.
- **Orchestration:** multi-agent scheduling, coordination, arbitration,
  prioritization, and conflict resolution. These are not implied by a
  `CompositePolicy` category.
- **Runtime/domain owners:** lifecycle scheduling, endpoint validation, and
  authoritative execution against the simulation world.

## Compatibility and migration decision

The maintainer approved removal of Policy implementation type parameters,
including `categories`, `legacy_model_kind`, `DECISION_MODEL_KINDS`, and
`model_kind` from the target Policy/Registry/Runtime contracts. Existing v1
formats, adapters, report fields, and scenario fields may remain temporarily
only as read-compatibility or migration shims. They must not influence target
Policy selection, dispatch, admission, or authorization, and must be retired
after inventoried consumers and serialized readers migrate.

Migration is staged: (1) make the normative descriptor and protocol
algorithm-agnostic; (2) move Registry registration/selection to identity and
owner-approved constraints; (3) migrate Agent Runtime and reports; (4) migrate
all Air/Naval/Joint and external consumers; (5) remove v1 writers and then
retire v1 readers after parity, lifecycle, and report/config compatibility
gates pass. No stage may silently change maintained domain behavior.

Arbitrary executable implementations are not automatically trusted or
sandboxed. The current same-process Python trust boundary remains as documented
below; hostile code requires a separate isolation design.

## Admission receipt threat model and validation ownership (#295)

`_AdmissionValidationToken` and `PolicyAdmission._validation_marker` are private,
in-process consistency receipts. They are intentionally not cryptographic tokens,
secrets, signatures or a sandbox. The receipt snapshots the complete
`PolicyDescriptor`, the issuing `AgentBinding`, the admission schema version and
all public admission fields. `as_dict()` exports evidence without the marker;
reconstructing an admission from serialized evidence cannot restore admission.

| Input / actor | Boundary and guarantee |
| --- | --- |
| Accidental caller bugs | Reject a hand-built `admitted=True`, altered admission fields, a resealed rejection, or reuse with a changed descriptor/version/checkpoint owner. A changed Agent binding requires fresh admission; an existing receipt is rejected when compared with the new binding. The runtime also rejects a different role or an explicit incompatible authority scope. |
| External checkpoint bytes | Bytes cannot supply a receipt or grants. Binding gates run before either checkpoint loader seam or owner loader; SHA-256 is checked on an immutable byte copy before owner loading. Digest identity does not prove publisher trust or make executable deserialization safe; the trusted owner controls metadata provenance, loader selection and model protocol. |
| Same-process Python code | Trusted and outside the isolation threat model. Such code can import the private token type, construct a matching receipt, mutate frozen objects deliberately or replace validators. Neither an underscore nor a frozen dataclass prevents this. Hostile executable policies require a separate process/isolation design, which this pilot does not provide. |

`PolicyCheckpoint.from_dict()` reads the closed static metadata shape exported
by `as_dict()`, including the explicit schema version. It reuses the descriptor's
field validation; neither reconstruction nor modification of these metadata
establishes source provenance, a receipt, or replacement authority.
`PolicyCheckpoint.verified_artifact_bytes()` independently checks declared
content identity and returns immutable bytes without an owner callback. The
existing byte ingress uses the same static check; metadata reading and byte
identity remain distinct from owner admission. The canonical static checkpoint
metadata and resource verifier share `policy_checkpoint_resource.py`; the
existing `policy.py` public checkpoint types and schema version are unchanged.

The common `validate_policy_admission` helper checks receipt consistency. It
does not repeat owner catalogue negotiation or contact a revocation service.
Owners must re-admit when static descriptors, catalogues or grants change;
the stored receipt cannot discover a later external owner change by itself.

Validation has three distinct responsibilities:

1. `admit_policy` negotiates static field semantics/source visibility,
   observation/action major and minor versions, action interface/dimension/timing,
   Agent grants and checkpoint metadata agreement once using owner evidence.
2. `PolicyRuntimeBinding.__init__` checks the receipt and binding inputs.
   `from_checkpoint_artifact()` supplies private `_CheckpointModelSource`
   construction data to that constructor. The single gate runs **before**
   loading, including finite ordered bounds and all optional callbacks, and
   freezes caller bounds and defaults before owner code runs. The loader checks
   the external digest and returned model protocol once. There is no second
   unchanged-input gate after the trusted owner callback and no second
   catalogue negotiation. The source object never dispatches lifecycle calls.
   `from_checkpoint_resource()` uses this same constructor and loader. Its
   independently selected descriptor pin and complete `AgentBinding` are
   required inputs from the owner; the resource itself cannot choose these
   expectations or restore an admission receipt. After receipt/role/grant and
   binding-parameter validation, the existing static verifier re-derives the
   exact checkpoint descriptor and declaration from the raw descriptor bytes,
   checks the pin and artifact digest against the admitted checkpoint, and
   rejects a malformed or inconsistent resource value before invoking even
   the checkpoint loader seam. The admitted checkpoint's identity, owner,
   policy version, observation and action compatibility remain authoritative.
   Successful loading retains the selected pin as read-only binding metadata.
   The loader still performs its ordinary digest and returned-model protocol
   checks, including when entered via the resource path. Legacy direct-model
   and raw-byte entry points are preserved; there is no implicit loader or
   second admission engine.
3. Every `decide` checks observation values/provenance and produced action
   dimension/bounds/timing, then invokes the configured owner action authorizer
   for current mask, authority and expiry before projection. A receipt never
   caches dynamic authorization. Held-output validity stays with the existing
   action-hold/endpoint owner.

The existing binding owns the lifecycle of one admitted model reference.
Its public policy, admission, model, resource pin (if any) and closed status
are read-only. Reset remains owner-controlled and may repeat while open;
the binding does not introduce a reset-before-use prerequisite or roll back
owner-side failures. Close is terminal and delegates once, including when
the owner callback raises: the exception propagates, but partly disposed
resources are not implicitly retried. Subsequent closes are no-ops and
closed bindings reject reset, decide, and role/scope validation before
owner callbacks. A binding cannot be copied or serialized as a state
transfer. Replacing the owner model requires constructing a new binding
with valid admission; changed descriptors or owner bindings require fresh
admission. Resource-value restoration is not state transfer. This is an in-process
consistency/lifetime contract, not an isolation boundary, exclusive lease,
revocation service, general callback-reentrancy or concurrent synchronization
mechanism, or live owner
replacement/state-migration protocol. The scheduling envelope and endpoint
validity remain in their existing owners.

The maintained `DecisionRuntimeAgent` reflects this specific binding's
terminal close contract in its own scheduling state. An agent-initiated
close marks the agent closed and clears its held-output cache before
delegating, so even a failing owner close leaves no scheduler-owned
output to return. If the binding is closed directly, the agent observes
that state on the next public status query or reset, step (including a
held poll), terminate or close entry; this is not a callback subscription
or concurrent revocation.
If a reset/decision callback closes the binding synchronously, the
agent does not restore running status or cache/publish the returned
output. The original callback exception, if any, propagates. These
terminal checks do not support general reentrant execution, recover
partly completed owner operations, or retract outputs already returned
to independent holders. The existing evaluation cadence, hold validity
and endpoint authority remain unchanged, and non-binding models retain
their original close/failure semantics.

### Admitted scheduler lifecycle and persistent-state boundary

For a scheduler originally constructed with a `PolicyRuntimeBinding`, the
same completed owner reset epoch used by the live member lookup also fences
the scheduler's own output cache. Reset retires its previous assignment and
makes the scheduler ready (not running) before calling the model. A failed
reset cannot certify the prior assignment. After an independent binding reset
(successful or failed), the next synchronous scheduler status or operation
observes the retired epoch, discards the held output and requires another
completed reset through that scheduler before stepping. This applies even to
a held poll which would not otherwise call the model. The public status
assignment to running remains accepted as a compatibility no-op; only a
successful scheduler reset can establish running for this admitted assignment.
Terminal binding close still takes precedence.

A step captures its own completed epoch at entry and checks it before owner
invocation and before output publication. If synchronous request conversions
or an owner callback change that epoch, the old step cannot publish into a
different assignment, even if a new scheduler reset has completed. The
existing admitted binding's maintained decision path also checks that same
scheduler assignment between observation projection, underlying model,
action extraction/validation, owner authorization and output projection.
A change before a later callback prevents entering it with the old request.
An explicit public binding method override remains an opaque owner call,
with the enclosing scheduler entry/return checks rather than claims about
the override's internals. The original callback failure, if any, remains
observable. This does not support general callback reentrancy, concurrent
synchronization, rollback of model side effects or recall of values previously
returned. The standalone binding does not acquire a reset-before-use
requirement, and legacy non-binding schedulers retain their behavior.

Admitted scheduler construction also checks its selected Policy identity and,
when the descriptor declares one, exact decision cadence before registering the
assignment. An unspecified descriptor cadence leaves selection with the existing
scheduler. This does not equate Policy cadence with the native physical step.
Synchronous recursive `step` on the same admitted scheduler is rejected before
a second model invocation; it is not concurrent execution support.

Static input rejection before entering a projector/model leaves that assignment
available for a corrected request. Once an opaque observation projector, model,
action extractor, authorizer or output projector has been entered, a propagated
failure leaves private state unknown rather than rolled back. The scheduler
retires that entry assignment and its held output, propagates the original error,
and requires a completed reset before retry or continuation. A callback-time
completed new scheduler reset remains a distinct assignment and is not retired
by the old call's failure. Terminal close still takes precedence. Standalone
bindings and legacy unbound schedulers retain their explicit owner behavior.

`DecisionRuntimeReport.clock_s` and `observation_version` describe the current
poll. `decision_clock_s` and `decision_observation_version` identify the decision
that produced the returned action. A hold changes the poll, not that origin.
A forced decision can replace the origin at the same clock. A held action without
its original observation label cannot borrow the latest poll's label. After an
admitted owner failure the assignment returns to `READY` and must be reset;
its old output cannot be reused. These report fields are not a restore API.

The existing owner classes distinguish state as follows:

| State | Owner and disposition |
| --- | --- |
| Roster specification and Policy descriptor | Static declarations. `DecisionRuntimeRoster.snapshot()` returns the immutable member specification data, not a snapshot of live runtime or an admission receipt. |
| Selected checkpoint resource and admission | Resource content identity and owner-issued binding admission support admitted construction; reloading the resource is not restoration of a live model. |
| Episode seed, reset index and report identity | Scheduler provenance/accounting, not a transferable owner-issued runtime identity. |
| Clock/cadence fields, decision index and held output | Private scheduler state affecting future behavior; reset reinitializes these fields. The held cache is transient; invalidation discards it, never restores or transfers it. |
| Opaque model-private state | Remains the Policy owner's responsibility. Whether declared stateful or not, no model state codec or snapshot/restore/fork contract is implied. |

The existing live admitted scheduler and a roster containing one explicitly
reject shallow copy, deep copy and serialization as state transfer. Copying
an admitted scheduling envelope must not duplicate live reset evidence or
share a model implicitly under a new envelope. Static specification data
remain copyable/serializable; the legacy non-binding runtime is unchanged.
Constructing another admitted binding/agent and resetting it is the supported
fresh lifecycle path, not transfer of the source's model, held outputs,
scheduler state, resource ownership, or validity references. Any actual
cross-owner state transfer requires independently approved closure of the
applicable World/Policy/Asset owners; this contract does not supply it.

### Current roster member identity and validity (A1-05 / P4 bounded owner)

A roster's existing `agent(id)` remains the legacy member lookup. The
same owner may issue a `DecisionRuntimeMemberRef` through
`capture_member(id)` and consume it through `agent(reference)`. This
scope is restricted to an active, running member constructed with an
admitted `PolicyRuntimeBinding`, an explicit matching Policy ID,
role and authority scope, and a completed reset through that agent.
The roster compares its own weak identity and exact installed agent,
then requires the actual Policy binding's reset epoch to be identical
to the epoch observed by the agent at its completed reset. The reference
does not retain either owner or grant permission. It is not serializable.

For a resource-aware lookup the same `agent(reference)` accepts both
`expected_checkpoint_descriptor_pin` and
`expected_checkpoint_artifact_pin`, independently selected `ContentPin`
values. Both expectations are required together; string lookup cannot
request this check. After current roster/assignment validation the actual
open binding's retained descriptor pin and admitted checkpoint body digest
are matched exactly (profile and digest). Only a binding constructed from
the verified resource supports this query; a raw-artifact or direct-model
binding does not prove descriptor selection. A mismatch rejects the lookup
without loading, reading files, changing the member or invoking owner
callbacks. This verifies the consumed static resource at the point of the
live member lookup, not the current availability of external files,
publisher trust, the mutable model state, or World-to-Policy state transfer.

The binding retires the inert reset epoch before calling its real owner
model, including a direct reset, and publishes a new epoch only after a
successful open reset at a stable boundary; synchronous nested resets of the
same binding are rejected. The agent retires its expectation before its own
reset or transition away from running; no reference is issued during a
reset, after failure, or after direct binding reset until the scheduler
completes its own reset. Close (including failure) retires it as well.
Existing admitted binding assignment spec/model replacement is explicitly
unsupported; it requires constructing and admitting another agent. The
legacy non-binding model setters and string lookup retain their original
behavior but cannot manufacture this scoped reference. The comparison is
at a synchronous externally serialized owner lookup, not a reader lease,
revocation of previously returned values, generic thread safety or a
new authority/assignment registry. The same agent installed in another
roster does not make a reference from the first roster valid there.

This is one actual supported Agency-owner validity contract. It does not
select the Native host/boot/episode/request/result authority or claim all public
reference scopes and supported lifecycle transfers have been qualified.

### Explicit roster maintenance: retirement and fresh replacement

For the concrete maintained `DecisionRuntimeRoster`, `DecisionRuntimeAgent`
and `PolicyRuntimeBinding` only, the roster owner may explicitly call
`retire_member(expected)` or `replace_member(expected, replacement)` with a
current issued `DecisionRuntimeMemberRef`. No string, detached stale or
foreign reference can select this transition. The source must be live and
idle outside roster/agent/binding dispatch, with no other known roster
membership or scheduler wrapper sharing its binding. Known same-roster raw
model aliases and actual model aliases among currently retained Policy binding
wrappers also refuse, including distinct wrappers in other rosters. A private
weak wrapper census is only a refusal check, not an identity, admission or
lease registry or an assurance that trusted callers never alias a model through
an external path. Existing lookup,
construction and legacy setters retain their behavior. Direct replacement of
an admitted agent's `spec` or `model` remains unsupported.

Replacement accepts a caller-selected, independently admitted concrete
scheduler with an unused open binding, no prior scheduler reset or current known roster
membership, and a different binding and underlying model. Attempted binding
reset or decision (even a failed attempt) rules out this fresh route. The
routing spec must match except for Policy ID; the selected ID must match the
replacement's actual admitted descriptor. The exact observation and action
contracts, bounds, timing and AgentBinding grants must agree. A policy version,
identity or artifact may differ, provided the new binding has been independently
constructed/admitted by its owner; there is no receipt or resource adoption from
the old binding. The resource-aware lookup and resource constructor remain the
owners of exact independently selected pin validation.

Before entering old-owner close, the roster removes the actual member and its
membership and delegates to the existing terminal scheduler/binding close
path, which invalidates its reset epoch and held output. Previously issued
member references fail immediately even in close callbacks. Nested roster
mutation or dispatch during the transition refuses. The replacement is not
installed until close succeeded and its fresh selection has been rechecked.
A close exception propagates, or a changed target is refused, leaving a
vacant slot and a terminal old owner; there is no implicit retry, rollback
or half-installed replacement. The caller may use ordinary `add` for a new
independent assignment. Sibling members are unaffected by the transition.

The newly installed member is READY and needs a completed explicit reset;
it uses its own zero-based initial clock/cadence state, fresh report/decision
indices and no held output. It cannot use the old owner's runtime reference,
cache, clock or model-private state. This is a lifecycle closure for the
supported fresh admitted assignment, not a continuation or state-transfer
mechanism and not a World or Native episode retirement. Replacement of an
already non-live owner with a stale reference, general private state migration,
unsupported custom wrappers, shared/opaque owner state and concurrent or
reentrant transactions remain outside this supported path.

The roster's `independent_member` selection also exposes this same idle,
concrete, non-shared-owner preflight to the selected neutral record integration
owner, including the ordinary independent resource-pin check when required.
It does not retire or replace the member, make the lookup a lease, or certify
unknown model sharing; the transfer owner must recheck before publication. The
ordinary read-side `agent` selection remains unchanged.


### Selected live ordinary-room observation (W2 to Policy)

An observation contract may explicitly set `requires_owner_input=True`.
The legacy default remains a field mapping. For the selected owner view,
the existing `admit_policy` requires both an explicit view owner validator
and its actual input projection callback. The admission receipt binds the
exact callback and the supplied AgentBinding as well as static field/view
compatibility. Detached admission evidence marks this requirement only
when true; it never restores the callback or the live admission. Legacy
mapping views cannot install a live input callback accidentally.

The concrete maintained consumer is
`python.simulation.room_temperature_observation`. Its only supported view
is one required `temperature_kelvin` field (scalar float64, Kelvin,
`world_truth`). Its input owner selects an actual public room entity
reference and the corresponding native facade. The explicit existing
AgentBinding must already grant `world_truth` and the inert record output
contract (dimension zero); this adapter supplies neither grants nor a
native output endpoint. It does not relabel live source data as
`agent_observation`. The existing Policy field admission/projection
remains authoritative for field semantics and order.

At consumption, the selected owner accepts only the actual native room
readout, verifies the exact current publication through the same native
issuer and compares its actual entity identity with the independently
selected reference. A scalar, caller mapping, detached report, other
owner/room, stale publication or recreated entity cannot satisfy the
admission. The selected owner provides the original Kelvin observation
and source facts (public entity identity, binding, graph, parameter and
identity digests, publication index and actual interval); the binding adds
these as `observation_owner_source` alongside ordinary field provenance.
These source facts and the field projection are not a persistent snapshot.

The live view also supports the existing resource-bound Policy construction.
The caller explicitly supplies independently selected checkpoint metadata to
the same admission; a declared checkpoint is not selected implicitly. The
existing checkpoint resource loader still verifies the independently selected
descriptor and artifact pins, exact bytes, and admission before loading the
record owner. An actual current roster member can then be checked against
both pins. No additional resource loader or admission receipt is introduced.

For an independently selected completed ordinary-room operation, the view
owner may also pin its public `RuntimeResultRef`. The native owner must
confirm the exact readout belongs to that current completed result; enclosing
Episode/Request/Result identities join the source provenance. A still-current
room or episode at a later publication does not satisfy the earlier result.
The unpinned view retains its existing publication-only semantics, including
the initial readout. The result-bound receipt must be newly admitted after
selecting a different result. Replacing/retiring a resource-bound roster
member is a separate owner lifecycle operation; it does not retire a native
episode or transfer the prior member's admission, record or scheduler state.

While an admitted record decision consumes this input, the existing
binding checks source currentness before and after projection and later
owner callbacks, preserving the existing assignment-epoch fences for
scheduled bindings. Unsupported overriding of the selected binding's
`decide` route is rejected rather than bypassing the source check. This
is synchronous source validation, not a lease, new authorization or
callback rollback; already entered callbacks are not undone. Operations
are serialized with the native owner's existing operations. The selected
adapter/receipt retains the facade for the query lifetime; a readout or
public identity value by itself does not retain this owner. A new
publication of the same selected room may be consumed only by providing
its current owner-issued readout. Replacement/reset requires explicit
selection and a new admission. No reference-native state transfer,
model-state codec or other Policy source is implicitly supported.

## Historical v1 compatibility bridge (retired implementation; qualification history) (#295)

The material in this section and the consumer inventory that follows records
the pre-RFC migration state. It is retained as qualification history only. The
2026-12-04 accepted direction and current source take precedence: the normative
Policy descriptor has no categories/kind, the registry resolves by Policy
identity and owner constraints, AgentRuntime reports Policy identity only, and
AgentRole carries `policy_ref.id` without an implementation type. The
[accepted integrated K5 implementation](https://github.com/Void0312Aurora/Echelon-Forge/issues/558#issuecomment-7805247566)
removed the previously remaining v1 reader and schema/status/adapter aliases.
The K5 review found no tracked serialized v1 document or maintained runtime
caller of that reader. The nine former reader cases were dispositioned against
the current registry/descriptor and absence of the legacy format surface.
This records the accepted implementation scope, not completion of the distinct
final-main or K6 retained-support/distribution verification, nor K7 cost
acceptance. The historical descriptions below do not advertise current support.

`LegacyDecisionModelAdapter` consumes the explicit
`echelon_forge.legacy_decision_model.v1` format: `schema_version`, `model_id`,
`domain`, `role_id`, `model_kind`. Missing/unknown versions and extra fields
fail closed. Existing unversioned Python consumers can construct the adapter
explicitly; `DecisionRuntimeAgentSpec.legacy_adapter` provides this conversion.
Registration and lookup filters use `normalize_legacy_model_kind` to interpret
the v1 format. `DECISION_MODEL_KINDS` remains its compatibility vocabulary;
open `PolicyDescriptor.categories` are independent metadata.

The migration sequence is explicit: obtain the adapter, call its `admit_policy`
with the existing registry, descriptor, Agent binding and owner catalogue/version
evidence, require a positive admission, create through existing `registry.create_for`,
then wrap in `PolicyRuntimeBinding` and pass it to `DecisionRuntimeAgent`.
The adapter's shared `select_registration` verifies model ID/domain/role/kind/status
for both `DecisionModelRegistry.create_for` and adapter `admit_policy`. Importing
legacy selection also checks the descriptor's explicit `legacy_model_kind`
before ordinary Policy admission. The adapter invokes no factory and has no
reset/decide/close dispatcher. Categories are never translated to kinds or
grants, including `human`, `commander` or unknown author tags.

`DecisionRuntimeAgentSpec` normalizes its compatibility fields through
`legacy_adapter`. `DecisionRuntimeAgent.__init__` calls that adapter's
`validate_runtime_model`: a `PolicyRuntimeBinding` uses its owner receipt and
role/scope checks; a raw legacy model uses the v1 tag-agreement check. Directly
admitted Policies require no model tag and receive no second kind-based runtime
gate. Raw legacy callers retain their existing opaque observation/action DTOs
and lifecycle; conversion alone does not manufacture a Policy receipt or owner
catalogue evidence. `DecisionRuntimeRoster.from_registry`, the Air scenario
consumer and Joint consumer all reach this shared path. Existing contexts and
`DecisionRuntimeReport.model_kind` preserve their v1 values for callers/reports.

Tests compare all four v1 kinds through the existing runtime, reject mismatched
or unauthorized migration, and assert zero checkpoint-loader and owner-loader
calls for inadmissible inputs. The Air qualification compares direct legacy
actions with the adapter/admission/runtime path using the existing mission field
catalogue, maintained `takeoff4` bounds and `build_pilot_action` projection.

### Complete consumer inventory and migrated call sites

Inventory command: `git grep -n -e DECISION_MODEL_KINDS -e model_kind -- '*.py'`.
Paths in the first table are relative to `python/tasking_contracts/`.

| Consumer | Responsibility and migration |
| --- | --- |
| `common/decision_registry.py` | The only `DECISION_MODEL_KINDS` membership check is in the v1 normalizer. Registration validates format; `resolve` filters lookup metadata; `create` preserves lifecycle validation and report tags. `create_for` now selects through `LegacyDecisionModelAdapter.select_registration`, shared with legacy-to-Policy admission. |
| `common/decision_runtime.py` | Spec conversion and direct runtime construction now consume the v1 adapter; admitted Policies use owner receipt/role/scope checks. Roster construction inherits registry migration. Reset/step context and report fields remain compatibility evidence. |
| `policy.py` | `PolicyDescriptor.legacy_model_kind` and `select_policy` constrain explicit metadata selection. `PolicyRuntimeBinding.model_kind` remains a compatibility accessor. None grants authority or dispatches a model implementation. |
| `air/registry.py` | Five scripted declarations (execution maintained; engagement/EW/EW action/combat-EW adapters). Selection inherits the common registry adapter; statuses remain unchanged. |
| `air/execution/model.py`, `air/engagement/model.py`, `air/ew/model.py`, `air/combat_ew/model.py` | Scripted model tags only; EW declares two implementations. Existing reset/decide/close implementations are unchanged. |
| `naval/execution.py` | Station-hold scripted tag and scoped adapter registration; construction inherits the common registry adapter. |
| Ground | No `python/tasking_contracts/ground/` package, registry or `model_kind` consumer exists in this tree. |
| `joint/coordination.py` | Scripted coordination model tag and registry declaration; selection inherits the common adapter. |
| `joint/runtime.py` | Fixed scripted inputs to `create_for` and `DecisionRuntimeAgentSpec`; both now reach the common v1 adapter. |
| `common/agent_contracts.py` | The historical snapshot used `decision_model_ref.kind`; the current implementation now uses `policy_ref.id` for stable identity only. |

| Other tracked consumer | Responsibility and migration |
| --- | --- |
| `python/simulation/air/runtime.py` | Scripted model tag; direct common runtime construction reaches the adapter. |
| `python/simulation/air/scenario_runtime.py` | Fixed scripted spec metadata; common registry/runtime migration is inherited. |
| `python/rl/runtime/world_batch/adapter.py` | AgentRole now carries Policy identity only; native role/action owners retain authority. |
| `examples/policies/air_basic_mission_linear.py` | Scripted compatibility tag on the opt-in external checkpoint example; admitted binding enters the common runtime through its receipt. |

The tracked test consumers are
`tests/architecture/tasking_contracts/test_decision_registry.py`,
`tests/architecture/tasking_contracts/test_policy_contract.py`,
`tests/architecture/composition/test_rfc_qualified_composition.py`,
`tests/runtime/tasking/test_decision_runtime.py`,
`tests/runtime/tasking/test_decision_runtime_cross_domain.py`,
`tests/runtime/air/test_air_scripted_combat_ew.py`,
`tests/runtime/simulation/test_air_runtime_adapter.py` and
`tests/runtime/test_agent_contracts.py`. No domain declaration or native
reference format was widened to accept categories as rights.

### Measured duplication delta and parity proof

Compared with starting commit `3fe2bddd7fd958ffb317576c864ed171e33029a8`,
the three production modules above have the following measured changes.
AST decision points count `if`, conditional expressions, `for`, `while`,
`except`, and each additional operand in `and`/`or`; new adapter helpers are
included in the module total.

| Measurement | Before | After |
| --- | ---: | ---: |
| Production source lines, three modules | 1576 | 1576 |
| AST decision points, three modules | 251 | 245 |
| `admit_policy` source lines / decision points | 144 / 27 | 127 / 24 |
| `DecisionModelRegistry.create_for` decision points | 12 | 5 |
| `DecisionRuntimeAgent.__init__` decision points | 6 | 2 |
| Full binding-input gates per checkpoint construction | 2 | 1 |
| Returned-model protocol checks per checkpoint construction | 2 | 1 |
| Static field semantics/source validation implementations | 2 | 1 |

Required/optional fields share one semantics/source check while retaining
distinct missing-field behavior and diagnostic paths. Observation-view admission
also removes an unreachable second identity/version check. External checkpoint
schema/digest, complete receipt consistency, stale-owner rejection and live
action authorization remain independent checks.

`test_checkpoint_construction_checks_binding_once_before_loading` measures one
gate before one loader call; the 19 invalid-binding cases assert zero calls to
both loader seams. `test_policy_admission_replaces_raw_model_kind_gate` covers
untagged, unknown-tagged and differently tagged implementations. Explicit legacy
import mismatches still fail before factory calls, and categories cannot grant
an unauthorized action scope.

`test_maintained_models_preserve_policy_migration_parity_and_live_authorization`
runs the real Air execution and Naval station-hold models through legacy and
adapter/admission/Policy binding paths. Actions and full reports match at clocks
0, 0.1 (held) and 1; reset seed and close lifecycle are preserved. Authorization
runs at each decision, and a mask denial at clock 2 prevents projection. The
existing Air `takeoff4` qualification additionally proves owner catalogue,
actual action-space bounds, `PilotAction` projection and native endpoint parity.
These are qualification proofs under the declared owners; production profile
admission remains subject to the existing gates below.

## Proof and boundaries

The qualification proof binds scripted and learned/stand-in implementations to
the same field contract, tests positive optional-field projection and all
negative admission cases, and records contract identities as evidence. An
admitted `PolicyRuntimeBinding` now wraps the existing Policy
reset/decide/close lifecycle, preserves observation provenance and validates
the produced action before returning it to the existing runtime. An owner-issued
`PolicyCheckpoint` metadata contract can now bind an artifact digest and the
policy, observation and action identities before binding. A small checkpoint
seam verifies immutable artifact bytes and then hands them to an owner-provided
loader, which remains responsible for framework deserialization and model
construction; `PolicyRuntimeBinding.from_checkpoint_artifact` keeps that
verified loading step on the existing binding path. Binding admission, its
owner-issued validation marker, checkpoint agreement, action timing and width,
and action callbacks are checked before invoking the loader. A valid byte
digest does not bypass rejected or caller-forged admission. The selected maintained
observation view is admitted by its owner and its identity/version is carried
into the existing model context. The binding can run an owner action-authorizer
callback after generic bounds/timing checks and before projection, so live mask,
authority and expiry decisions remain owner-controlled. The current maintained
outputs remain authoritative; Python or third-party code is not auto-admitted by
a descriptor, and third-party trained checkpoint admission through its production
owner remains open. The binding can hand an authorized action to an explicit
owner projector after contract checks; the selectable maintained scripted profile wiring is recorded in the
post-stack consumer section below. The explicit qualification consumer below
now exercises the existing native facade endpoint without enabling a default
Policy profile.

Mechanism ports (#229), platform/force composition (#236/#237), and RuntimeFacade
capability presence (#224) remain separate owners; this ADR only defines the
agent-facing compatibility layer.

## Option comparison and implementation checkpoint

| Historical option | Original disposition in the pre-acceptance draft |
| --- | --- |
| Extend ObservationViewSpec and existing role contracts | target ownership remains here; broader catalogue work needs owner acceptance |
| Non-authoritative Policy descriptor consuming owner catalogues | historical pilot route with unchanged Policy lifecycle |
| Use a closed category enum as compatibility/permission | rejected; category metadata cannot prove contract compatibility or rights |

The pilot consumes the basic mission field catalogue from mission_obs_taxonomy and actual Air action dimensions/bounds. It checks source/frame, action timing/bounds, explicit optional defaults, deterministic selection and legacy-kind mismatch. The binding is exercised through the existing `DecisionRuntimeAgent`; the wrapped model still owns reset/decide/close. The maintained observation view is admitted before binding, and an owner authorizer can reject an actual action for current mask, authority or expiry before the owner projector creates the domain DTO. Checkpoint digest verification and the owner-loader protocol seam are covered; third-party trained checkpoint admission remains open; the post-stack section records the maintained scripted profile and native wiring.

Historical qualification checkpoint notes (`docs/architecture/work/issues/rfc_qualified_composition_implementation.md`, retired to Git history in PRs `#355`–`#358`) remain recoverable via `git log`. This historical qualification checkpoint does not establish production admission.

## External checkpoint and native consumer proof

The opt-in [external JSON example](../../examples/policies/README.md) owns
only its coefficients and the existing Policy lifecycle. It is an
untrained linear stand-in, as allowed by the RFC proof plan; it loads JSON data
after the checkpoint digest and binding-admission gates, without framework
deserialization or automatic registration. Field order comes from the mission
packet owner, action dimensions/projection from the Air action owner, and bounds
from the maintained `takeoff4` space.

The focused consumer reads an actual native maintained command, projects its
basic mission vector with the existing domain function and supplies the named
fields to `PolicyRuntimeBinding`. `DecisionRuntimeAgent` runs the loaded model;
generic contract checks and an explicit qualification authorizer precede the
owner `PilotAction` projection and actual native facade submission. Native
mission speed changes from 220 to 110 cause the model and instrument throttle to
change from 0.8 to 0.4 across two decisions and six native steps. Physical
position advances, and native state matches a direct-action reference world.
The native runtime/factory remains the sole execution/materialization authority.

Negative controls cover byte digest, checkpoint schema, observation order,
nonfinite coefficients, closed mask, expired action and out-of-bounds output;
rejection leaves existing world snapshots unchanged. The mask/expiry provider
here is a qualification harness, not a production authorization service. This
proves the scoped checkpoint/model/DecisionRuntime/native consumer seam;
trained checkpoint quality, production release admission, broader
typed observation migration and complete Air matrix execution remain open.

## Maintained Air resource consumer

The existing selectable Air entry
`python.rl.runtime.air_policy.create_air_execution_policy_agent` now normally
uses `verify_checkpoint_resource` followed by the existing
`PolicyRuntimeBinding.from_checkpoint_resource` and maintained registry factory.
The Air release independently selects
`examples/policies/air_execution_scripted.checkpoint.v1.json` with raw SHA-256
`366b828a476d2cee6912d30db2baf08117968ba2679581e4e5d6679bed8ebb12` as well as
the existing body identity and full `PolicyCheckpoint` metadata. The endpoint
owner supplies the same `AgentBinding`, action authorizer and domain projection;
neither static resource grants authority. Candidate metadata cannot choose its
expected pin or owner. The loader receives the verified immutable body, and
each selection constructs an independent controller instance.

Supplying `descriptor` permits an identical relocated snapshot, not a new
selection. Missing/corrupt metadata, a coordinated descriptor/body reissue,
wrong compatibility or body bytes fail before model construction. The explicitly
supported `legacy_body_only=True` route keeps the former raw-artifact contract
and does not require a descriptor file; combining it with a descriptor is
rejected. That path cannot prove descriptor-aware member selection. Existing
registry defaults and other Gym consumers are unchanged. Resource reload is
fresh construction, not controller private-state transfer; SB3 and arbitrary
trained checkpoints are not adopted by this change.

The [actual consumer inventory](../../examples/policies/README.md#actual-consumer-inventory-and-remaining-adoption)
names default/opt-in and legacy call points, the still-unmigrated Gym/scripted and
trained SB3 owners, their required member/sidecar and continuation gates. CMake
installs only this scripted descriptor/body pair at its source-equivalent path;
installed-resource verification is separate from native execution proof. UA1/3/6/7
and AG6/7 are not completed by a selectable factory or a package file alone.

The real native two-world parity test below exercises both selections with the
same admitted observations, actions and live authorization negatives. Separate
resource-adoption tests exercise both independent pins, factory non-entry on
rejection, missing metadata, and independent bindings/controllers. The historic
timings below remain historical measurements, not new resource-path timings.

## Historical qualification evidence: bounded consumers (2026-12-03)

The opt-in production-facing selection entry is
`python.rl.runtime.air_policy.create_air_execution_policy_agent`. The maintained
Air profile is selected by `model_id="air.execution.phase_scripted"` through
`AIR_SCRIPTED_MODEL_REGISTRY` with `statuses={"maintained"}`. Selection follows
this trace: maintained registration -> owner-admitted
`gym_envs.observation_view@1.0` -> `admit_policy` with the execution owner's
42-element instrument and four-element basic mission fields -> pinned checkpoint
metadata and SHA-256 -> existing registry factory -> `PolicyRuntimeBinding` ->
`DecisionRuntimeAgent.reset/step/close` -> mandatory endpoint-owner authorizer ->
Air `build_pilot_action(takeoff4)` -> `RuntimeFacade.set_pilot_actions_batch` and
`step_batch`. This is an explicit selectable entry; existing default profiles
and Gym APIs retain their selection behavior. The structural ObservationViewSpec
still does not claim a complete field catalogue; this consumer declares its
bounded execution projection separately.

The checkpoint `examples/policies/air_execution_scripted.v1.json` contains the
maintained scripted controller's configuration, not trained weights or executable
code. The owner pins SHA-256
`8e7e8ca484f30ead39d7e6e8fc8c97675ad1fc1efa15386c30db4a52c8ebdee7`
and the entire `PolicyCheckpoint` identity in code; `.gitattributes` preserves
these exact artifact bytes. Missing metadata, a different owner/digest, or changed
bytes fail before registry construction. Computing a new digest from arbitrary
caller bytes does not establish provenance. The trusted code release is the
provenance root; this is not a signature service, safe arbitrary deserializer,
or approval of third-party executable policies. The injected trusted endpoint
owner remains responsible for live rights, masks and expiry; categories and the
checkpoint never supply grants.

`test_selectable_air_policy_native_parity_overhead_and_fail_closed` in
`tests/runtime/tasking/test_decision_runtime_cross_domain.py` compares all native
PilotAction fields and every scalar observation/instrument state against the
current registered scripted/direct-action baseline after each of 40 native
0.05-second steps (seed 23, two F-16 worlds). It checks actual state advancement,
reset/close, missing field, shape/unit mismatch, major mismatch, World Truth
requests, unverified metadata, digest tampering, category escalation, closed
mask, wrong authority, expiry, and out-of-bounds action. Rejected admission never
calls the loader; rejected decisions never call the projector or change native
state.

Local measurement on 2026-12-03, using
`build-project-delivery-20261123` and the project virtualenv:

| Median metric | ms |
| --- | ---: |
| Selection + admission + digest verification + model/binding/runtime construction (25 samples) | 0.2494 |
| Policy decision + authorization + native action projection | 0.2408 |
| Direct scripted decision + same native action projection | 0.1380 |
| Owner authorization callback alone | 0.0013 |
| Actual native two-world Air batch step | 0.1971 |
| Incremental decision overhead (difference of medians) | 0.1028 |

The incremental overhead / native batch step ratio is **0.5216** (52.16%).
Decision and step medians exclude the first five of 40 samples; admission excludes
one warmup construction. Decision timing includes projection and its instrument
read on both paths, and excludes observation reads/list conversion. The reference
native timing is the actual two-world batch, not a claimed single-world latency.
These are descriptive local measurements, not a portable latency guarantee or CI
threshold; rerun with `pytest -q -s ... -k selectable_air_policy` to obtain the
`RFC238_AIR_METRICS` record.

The second consumer,
`test_naval_policy_consumer_executes_native_station_hold_with_external_authority`,
binds the existing `naval.station.screen_hold` N4 adapter through the same
`PolicyDescriptor` / `admit_policy` / `PolicyRuntimeBinding` /
`DecisionRuntimeAgent` seam. The real maintained Naval scenario executes through
`WorldBatchVecEnv` and its RuntimeFacade; the existing station-action owner
handles geometry, command synchronization and transport. Four policy steps match
a direct zero-action reference world's native scalar state. Open author metadata
`community.station_keeper`, `human`, and `commander` is admitted without a kind
extension. The endpoint callback checks the actual Navy/Escort task and external
station authority/mask; withdrawing authority or claiming weapon release rejects
without native side effects. This proves the bounded N4 consumer, not general
Naval combat or N5 weapon authority.

### Legacy kind removal gates

Temporary v1 readers may remain only while inventoried consumers or serialized
v1 readers need them. They must not participate in new Policy selection or
dispatch. Retire them only after (1) every inventoried caller has an
explicit owner-admitted Policy path, (2) Air/Gym/facade and second-domain action,
state, lifecycle and report parity gates pass, (3) checkpoint provenance and
negative admission/action gates remain green, (4) measured runtime overhead is
accepted by the runtime owner, and (5) report/config readers have a versioned
migration and no remaining v1-only producer/consumer. First make legacy fields
optional with a tested v1 read adapter; remove all closed kind selection and type-bearing report fields in a
separate reviewed change. Keep the previous adapter/release available so a parity,
latency or reader regression can restore v1 selection without changing Policy
categories, owner grants, or native action semantics. These criteria do not
change the accepted architecture decision or approve a production release.
