# Joint Command Link and Reporting Baseline

Language:
- English canonical: `command_link_and_reporting_baseline.md`
- Chinese companion: [command_link_and_reporting_baseline.zh.md](command_link_and_reporting_baseline.zh.md)

Document kind: `standard`
Lifecycle: `maintained`
Canonical: `docs/domains/joint/standards/command_link_and_reporting_baseline.md`
Owner: `domains/joint`
Last verified: `2026-08-07`

Status: `2026-06-10` authoritative joint command-link contract aligned with active `MissionCommandCore` targeting metadata.

This document captures the minimum closed loop for `MissionCommand`, `CommandLink`, `DataLink`, and `ROE` in the joint/common core.

The goal is not to model every real-world C2 feature. The goal is to define the smallest contract that is already consistent with the current runtime and tests.

## 1. Minimum Closed Loop

The current joint command loop is:

`TaskOrder -> LeaderIntent -> MissionCommand -> CommandLink -> Execution -> Report -> DataLink`

This loop is the smallest useful boundary for the current codebase.

- `TaskOrder` starts the mission-level intent
- `LeaderIntent` refines the leader's tactical decision
- `MissionCommand` becomes the executable command state
- `CommandLink` carries delivery timing, backlog, and delivery order
- `Execution` consumes the command
- `Report` returns state and outcomes
- `DataLink` shares track and report data across the force

## 2. `MissionCommand` as the Executable Contract

`MissionCommand` is the runtime command object that consumers can execute directly.

The common portion currently includes:

- `command_code`
- `cmd_heading_deg`
- `cmd_altitude_m`
- `cmd_speed_mps`
- `route_ref_id`
- `active`

The mission command contract also carries authority-bearing fields:

- `roe_state`
- `engagement_authority_holder_id`
- `engagement_authority_grantor_id`
- `assigned_target_id`
- `authorization_to_fire`

It also carries command-context target provenance fields that support ROE and
assignment decisions without making the common core responsible for track
fusion:

- `threat_state`
- `assigned_target_track_id`
- `assigned_target_source_id`
- `assigned_target_snapshot_time_s`

The runtime tests show that these fields are round-tripped through Python bindings, episode state serialization, and controller import/export.

## 3. Common Command vs Service-Specific Command Fields

The common command layer should stay neutral and small.

Common examples:

- `command_code`
- `target_heading`
- `target_altitude`
- `target_speed`
- `roe_state`
- authority holder/grantor fields
- threat and assigned-target provenance fields

Service-specific examples:

- Air:
  - `recovery_base_id`
  - `recovery_runway_id`
  - `recovery_approach_type`
  - `takeoff_procedure_id`
  - `takeoff_clearance_id`
  - `takeoff_interval_s`
  - `runway_slot_id`
  - `formation_id`
  - `form_offset_x`
  - `form_offset_y`
  - `form_offset_z`
- Naval:
  - `reference_entity_id`
  - `station_radius_m`
  - `station_bearing_deg`
  - `embarked_helo_entity_id`
  - `launch_helo`
  - `recover_helo`
  - `relay_oth_targeting`

The tests already treat these service-specific fields as valid `MissionCommand` extensions, but they should not redefine the joint/common core naming boundary.

## 4. `CommandLink`

`CommandLink` is the delivery and ordering layer between command generation and command consumption.

The minimal semantics visible in the current runtime are:

- backlog can exist
- delivery can be delayed
- command order matters
- command arrival is not the same thing as command generation

That is enough to distinguish `CommandLink` from the command object itself.

What `CommandLink` should own in the common core:

- delivery delay
- pending queue behavior
- prioritization and reorder rules
- drop or loss handling at the transport boundary

What `CommandLink` should not own:

- platform motion logic
- weapon logic
- track fusion logic
- service-specific execution semantics

### Scripted owner topology and continuation

`ScriptedCommandLink` accepts an explicit `transport_edges` population, separate
from `command_edges`. Omitting it preserves the graph-scoped direct-link
compatibility profile. An explicit empty topology is disconnected, not an
invitation to discover routes. Direct edges remain one-hop. Optional
`transport_routes={(source, target): (source, relay, ..., target)}` selects fixed
simple relay paths: at least one intermediate node, no repeated/unknown nodes,
every hop a declared direct edge, and no competing direct edge for that endpoint
pair. The constructor copies exact tuple paths; `transport_routes` returns a
detached read-only mapping. Paths are not discovered, recursively expanded or
rerouted on failure. Capacity allocation, per-hop queues/delay/loss, radio
propagation and native DataLink/ROE changes remain separate. A transport path
grants neither command permission nor access to an information source.

A selected relay uses the existing single end-to-end envelope/sequence, opaque
payload, delay, seeded drop draw, exact TTL and queue/delivery receipts. It keeps
the ultimate source/target, not the forwarder as issuer. Every hop/node must be
available at send and at a Joint inbox's later consumption. Failure of any hop or
intermediate node cancels affected pending traffic through the same owner;
unrelated paths stay queued. An available alternate path does not cause fallback.
Recovery requires a new send and never renews authority or accepted-task lifetime.
Exact-edge writers reserve physical hops only, not a virtual endpoint pair. The
native host-range adapter therefore drives these paths without a second packet
transport, native clock or availability owner. This is a fixed engineering route
model, not simulated store-and-forward progress or authenticated relay provenance.

`ScriptedJointRuntimeConsumer` passes this topology to the existing link and
checks graph command permission independently before publishing any target.
An optional trusted owner `command_authorizer(source, target, payload, clock)`
adds current scope/expiry/revocation checks at issue, delivery and each pending
inbox step before domain consumption. It must return `True` explicitly. Without
it the maintained static graph profile is preserved; producer/node strings are
not upgraded into live incumbent or cross-World authority. Actual native endpoint
authorization remains independent and final. The owner callback supplies current
facts; this is not a new grant registry or authority-conflict algorithm.

`joint_command_inbox` is owner-reserved. Reset/step reject nonempty externally
supplied inboxes before changing transport state; empty legacy placeholders are
accepted but never mutated or reused. Every step supplies a new immutable tuple
per recipient after checking current authority, transport availability and exact
TTL expiry. A caller reusing its context cannot republish a consumed/revoked order.

The actual `JointFacadeCommandRouter` accepts the same owner callback with an
explicit current `clock_s`. It checks due time, expiry and current authority
before invoking any selected builder, rechecks authority after all builders,
then uses the existing single backend submission. Omitting the clock retains
only the old static graph compatibility profile and is an error when a current
authorizer is selected. No transport receipt is treated as a live grant or proof
of prior delivery; callers still select actual delivered envelopes. Final native
validation and its enqueue-versus-execution distinction are unchanged.
Delivery and submission share `command_is_due` (absolute 1e-12 boundary tolerance,
no relative tolerance). Expiry remains exact `now >= expires_at_s`, taking
precedence over delivery. Ordinary fractional clocks such as `.1 + .2` at `.3`
therefore have one owner contract, without widening TTL.

The optional `agency_owner` / `position_by_node` selection binds every explicit
native endpoint to its current Agency target assignment and actual native World
generation. This profile requires the maintained `FacadeBatchBackend` and
`JointAgencyOwner`, a reset controlled roster, exact entity keys and node-matched
active positions. The host supplies the host-to-entity correspondence; node names
never discover it. Current grants must match the graph destination's actual
authority scope; a permissive custom callback cannot substitute for Agency rights.
Owner checks run before/after authorization callbacks, after builders, and in a
final callback-free sweep over all selected commands before native publication.
Rehost, succession, endpoint loss, backend close, native reset/replacement or a
callback invalidating an earlier destination fails before submission. Rebinding
requires a newly selected router and current rights; old maps do not follow a
new grant to a successor. Plain static/callback-only profiles remain distinct.
These are caller-serialized checks, not leases, callback rollback, authenticated
embodiment or cross-World migration. Native entity-generation issuance still
belongs to its existing admitted room slice, not a generic Air entity ticket.

Transport receipts distinguish queue/drop/delivery/expiry/cancellation. The
Joint consumer separately retains bounded `command_rejections` for expiry before
consumption or current-scope rejection. A delivery receipt is not an execution
receipt, a subordinate report or proof of World mutation. Per-edge or endpoint
unavailability cancels affected pending traffic without deleting the organization
graph, unrelated traffic or a command relationship; recovery requires a new send.

#### Scoped direct-edge availability publisher

The existing link owner offers `bind_edge_availability_writer(writer_id, edges)`
for trusted host setup. The owner reserves a nonempty exact set of declared
directed edges. Disjoint sets coexist; any overlap, including a direct
`set_edge_available` write to a reserved edge, rejects rather than choosing a
last writer. Labels are diagnostic, not identities or grants. Cycles and multiple
incoming edges remain legal; there is no topology edit, routing, command,
information-read or Policy-decision authority in this token.

`commit_edge_availability(writer, availability_by_edge=..., clock_s=...)`
requires that current owner-issued writer and its complete exact Boolean edge
population. It checks finite nonnegative monotonic simulation time, stages all
availability changes, affected queue cancellation, receipt tail and counters,
then publishes through the sole link owner. Invalid/foreign/stale/wrong-scope
input leaves those transport values unchanged; a valid binding survives failed
input for correction. Successful refresh keeps the reservation, unlike a one-shot
command. Recovery does not replay packets; unrelated edges/traffic are unchanged.

The actual [native host-range adapter](../../../../python/simulation/joint/host_link.py)
now binds this scope after selecting all hosts/assignments/World/ranges, computes
all readings first, then commits the whole set once. `close()` or loss of the
last writer reference releases only the reservation, not the last edge values
or queues. Rehost/succession requires explicitly closing the old adapter before
selecting its replacement. Link reset, successful restore and close retire all
writers even when restored values are equal. Historical checkpoints/forks retain
transport values but never these live reservations; receivers select fresh ones.
Writers are immutable, nonserializable and hold no link/World alive. Operations
remain caller-serialized, not concurrent transactions or generic State ACLs.
There is no derived route cache here, so this slice makes no cache-invalidation,
spatial-partition or native physical-Relation claim. Native CommandLink/DataLink,
node availability, command grants and accepted-task lifetimes remain separate.

The link's owner-issued process-local `snapshot`/`restore`/`fork` preserves its
complete supported closure: exact endpoint/direct-edge/fixed-route population, availability,
pending payloads and TTL/delay times, counters, receipt tail, sequence, clock,
seed and Python RNG state. Payloads must have the supported immutable closure
(scalars/bytes, tuples/frozensets and recursively immutable frozen dataclasses).
Mutable arrays/maps, mapping proxies over potentially mutable maps and arbitrary
model objects are refused. There is no arbitrary-object serialization; checkpoints
also reject inherited non-field slot storage whose immutable closure is absent
from the frozen dataclass fields. Closed recursively immutable field-only slots
remain supported. Published envelopes and receipts have no writable instance
dictionary. A `JointInformationReport` retains validated JSON objects as ordered,
read-only mappings backed only by tuples, including each native contact record.
The selected Policy view reads the count, not the records. Checkpoints are
opaque, non-serializable history, not current command grants. Restore stages
validation before replacing state and rejects a different topology or closed
owner. It can resume historical transport after the original owner closes, but
current receiver/command admission is always checked independently.

The link checkpoint alone is **not a Joint/Agency runtime checkpoint**. The
existing `ScriptedJointRuntimeConsumer.snapshot()` now separately composes its
supported **scripted, non-Policy-bound** Air/StationHold/Joint models with the actual
transport, delivered-but-unconsumed inboxes, last-delivery/rejection tail and
every member's scheduler clocks, cadence, decision index and held output. Air's
existing private-controller codec is reused; numeric held vectors are retained
as immutable float32 bytes and independently reconstructed, not shared arrays.
The consumer and each actual owner must be idle and caller-serialized. Known
maintained roster/model/Policy aliases, custom state/models, mutable message
closures and admitted `PolicyRuntimeBinding` members fail explicitly; no generic
model serializer or parallel scheduler is introduced.
An incomplete reset/step fences new checkpoints until a completed reset: the
existing execution failure still propagates, without treating partial model or
inbox progress as a completed Joint boundary. Previously captured history is not
revoked by a later source failure.

`ScriptedJointRuntimeConsumer.from_checkpoint(checkpoint, graph=selected_graph,
command_authorizer=current_owner)` constructs an independent receiver only after
the caller selects an exactly compatible graph. The current callback is supplied
again, never retained in history; a source that selected a callback cannot be
downgraded to the static profile by passing `None`. No authorization callback is
invoked by capture. Restored queue/inbox traffic still passes the existing
issue/consumption-time authority, route and TTL gates; restore neither submits a
held action nor treats a historical delivery as a fresh grant. Source owners are
not rewound or retired, and history remains usable after their close. Reset is
still a new episode, unlike continuation. Checkpoints are immutable process-local
history, not pickle/wire documents or current member references.

This qualifies the concrete scripted Joint model/scheduler/transport/inbox
closure and the optional bounded Agency integration below, **not** admitted
Policy/resource/native World coordinated continuation or whole-organization
lifecycle. General relation state, embodied migration, information subscriptions
and integrated organization outcomes remain objective-level work under #549.

For AG-2/3, these checks cover current command routing, opaque transport and the
actual decision/submission seam. The bounded position/assignment and information
owner below does not replace domain-owned causal reports or complete Air/Naval
organization parity. AG-6 still needs coordinated admitted private Policy,
resource and native owner continuation beyond the concrete scripted closure;
link-only history remains a distinct, narrower operation. The cross-owner work remains in #549/#564 with #643 as
 the scoped runtime repair, not organization-level acceptance.

### Bounded Joint Agency owner slice

The maintained scripted Joint consumer now has an owner-specific Agency seam in
`python/tasking_contracts/joint/agency_lifecycle.py`. It keeps these identities
distinct and owner-scoped: subject/incarnation, command position, host/physical
incarnation, communication endpoint incarnation, and information-source
revision. A position retains its identity while its incumbent, host or endpoint
changes. Assignment revisions fence stale rehost and retirement operations and
increase across succession, including reconstruction of a vacant position; old
reports cannot rebind when a successor reuses an information-source reference.

The owner supports explicit command grants with issue/expiry and target-position
revision and assignment-epoch checks, endpoint availability checks, audit records, and explicit
succession eligibility/grant/acceptance. A successor transition is authorized
and audited; it is not inferred from transport reachability, graph labels or
incumbent loss. `ScriptedJointRuntimeConsumer` asks this owner before publishing
an intent and again before inbox consumption. It selects the destination node's
actual authority scope rather than accepting an unrelated grant. Graph topology,
transport delivery and final native execution
remain independent gates. Revoking endpoint availability blocks new issue
admission but does not erase the position or unrelated identities.

Use the actual `JointSuccessionGrant` returned by this owner for both
`accept_succession` and `revoke_succession_grant`. An equal copy, an equal grant
from a different receiver, or a withdrawn selection after an identical reissue
does not select the pending transition. Withdrawal preserves vacancy, eligibility
and other pending choices. Appointment closes all choices for that vacancy.
Issue, explicit withdrawal and appointment record the grant id, grantor, proposed
subject, reason, clock and position revision in order. The audit retains labels,
not authority. Use `capture_continuation` and `restore_continuation` for an
independent receiver; copying or pickling a live Agency owner is unsupported.

Assignment changes require an exact integer revision and distinct reference
kinds even for co-hosted positions. Grant ids and scopes are nonempty strings
with surrounding whitespace removed. Within each grant family, issue, duplicate
checks, lookup and withdrawal use the same canonical id. Explicit withdrawal
cannot predate issue. A command root's grantor must hold its source position;
information and succession grantors may hold a different position. Those two
issue methods select the sole active position of a single-post grantor. A
multi-post grantor must specify `grantor_position`; neither registration order
nor a report endpoint chooses it. Both grant records retain the issuing position.
Reads and appointments recheck that position. Retiring it revokes its own grants
and affected command descendants, not grants issued from another position held
by the same subject. Adding a second post does not relabel earlier grants.

Command grants are non-delegable by default. A host may explicitly issue a
positive `delegation_depth`; `delegate_command_grant` then accepts only the exact
current owner's parent object and its current holder. The child inherits the
same target and exact scope, a no-longer expiry, and strictly less remaining
depth. Repeated ancestor/target positions are rejected. This is explicit
onward authority, not command forwarding or a graph-derived grant.

Authorization rechecks every ancestor's actual owner entry, current assignment
and target-position revisions, active incumbent, endpoint availability and time
window. Unavailability suspends the chain; rehost/retirement or explicit
revocation fences old descendants. Revocation removes the full descendant
closure, so reusing a parent id never revives old children. Detached equal grant
values and another owner's grant fail delegation. Root grant issue remains a
trusted host operation; it is not caller authentication. History restores no
root or delegated rights. Graph command edges, transport routes and final
native/domain admission remain independent. No relationship hierarchy,
command-conflict priority, dynamic role/territory expansion or relay is implied.

The same owner now provides a bounded information-report seam: an immutable
source-owned report records the publishing position, assignment epoch, source
reference and revision, observation/publication clocks,
classification, confidence and provenance; an information grant independently
binds source and recipient assignment epochs, a classification ceiling, scope
and validity window. Report admission requires the caller-selected consumption
scope and checks current active source/recipient assignments, source reference,
grantor incumbency, endpoint availability, classification and clocks after
delivery. Explicit information-grant revocation is audited. Retirement revokes
rights bound to the affected source, recipient or issuing position. For host whole-report grants,
`consume_information_admission` repeats the live check before returning the
immutable report mapping. A detached admission
is evidence, not an access lease. Previously disclosed values are not recalled. A
transport path does not create an information right, a digest does not establish
truth, and a report does not grant command authority.

Construct `JointInformationReport` with `source_position=` from the publishing
assignment. There is no default: assignment epochs are local to positions and
several positions can share a source reference at the same epoch. The report,
current grant and any independently selected route or role source must agree
on that position. A read cannot predate the selected admission. A later grant
can allow a historical read under the same source assignment; reusing its id
for another publisher does not relabel that history. The position is part of
the process-local envelope, not a change to the versioned Air payload or an
extra field disclosed to a Policy.

The explicit simulation-side `AirAgencyReportSource` bridges the actual
`AirFacadeScenarioRuntime` or accepted-navigation `AirAgencyTaskRuntime`
completion boundary. A host selects one current
Agency assignment and native entity/World/episode **before** the next step.
For accepted navigation, the publisher must select the task executor's own
Agency instance and its actual node-to-entity mapping. A standalone scenario
has no such mapping; the host supplies that selection explicitly.
After successful provider stepping (and terminal evaluation for the scenario runtime), the Air owner
publishes immutable `AirExecutionReport` values: scheduler decision/source,
requested command/phase, pre/post clocks and positions. Returned roster,
observation identity/cardinality, finite values and clock advance are checked;
an incomplete step clears current report output. The scenario runtime requires
reset; the accepted-task adapter is terminal and requires a fresh adapter. Numeric
scenario task-order ids and explicit navigation-task string ids remain distinct.
The existing
pre-step pilot-report DTO and `JointFacadeReportRouter` readback are not upgraded
into execution evidence.

The adapter copies only the latest exact owner output from a later completed
step. Reset/native World replacement, source rehost/retirement/unavailability or
owner close fails emission; selecting a successor cannot relabel an earlier
step. It retains neither runtime nor Agency owner. The selected host-to-entity
mapping, classification/confidence and publication clock are explicit host
assertions, not authenticated identity, sensor accuracy or a universal clock
conversion. The existing information envelope can traverse a separately declared
reverse transport edge, then passes the existing current recipient grant gate.
Already emitted values remain historical; delivery/read access does not imply a
current native snapshot, command completion, mission success or target effect.
No report serializer, automatic send/subscription or fusion algorithm is added.

`AirReportObservationOwner` in
`python/tasking_contracts/joint/air_report_observation.py` composes this report
access with the existing `PolicyRuntimeBinding` owner-input gate. The host
independently selects the exact source/recipient assignments, information grant
id/scope, complete `AgentBinding`, ordered numeric field ceiling and a current
simulation-clock callback. The name of a role does not grant visibility. Static
Policy compatibility supports only that exact field selection and an inert
zero-dimensional record output, not a command/native action endpoint.

When issuing the grant for this adapter, pass, for example,
`view=air_report_view("progress-reader", ("step_index",))` to
`issue_information_grant`. The current grant selects one role, view id, exact
schema version and allowed **output** names. The adapter can request a subset
in Policy order, including derived fields such as `native_contact_count` only
when granted. `require_information_view` checks the entire request before
projection. Rebuilding a wider view or adding even one extra field fails the
read; no partial input is sent. Reissuing the same id with fewer fields also
applies to earlier admissions, including during a callback.

Omitting `view` retains the trusted host whole-report read, not a wildcard for
Policy. A view grant does not permit `consume_information_admission`. If both
uses are needed, issue separate grants. The trusted host still handles the
original immutable report and admission; this is a consumption contract, not
redaction of transport data. Neither right is restored by organization history.

Only a `JointInformationAdmission` for the selected recipient/grant and the Air
completed-step report kind enters the adapter. Agency consumption also checks
the independently selected **source position**, not just a possibly reused
information-source reference. Before/after projection, model and output callbacks,
the existing Policy binding repeats owner currentness: the adapter resamples the
host clock and repeats current Agency consumption. Revocation/expiry, rehost,
retirement, successor assignment or endpoint loss stops later callbacks and
output. A new current grant cannot silently replace the selected assignment;
the successor needs a new owner and Policy admission. Failed callbacks are not
rolled back, and already disclosed historical values are not recalled.

Policies receive only their selected numeric fields plus report/source/recipient
identity provenance, never the full report payload, grant, admission or owner in
the injected context. Distinct progress-only and geometry views are tested on
the same report, including actual native Air completion and installed-wheel
consumption. Host reset/context and executable callbacks remain trusted inputs;
this does not isolate hostile Python or authenticate publisher/native truth.
Historical reports can remain readable under current rights after later native
progress; they are not refreshed into live native observations. No subscription,
fusion, general organization view catalogue or report wire format is added.

The completed-step report also snapshots the selected native entity's contact
DTOs as `native_sensor_contacts`, including entity id, range, azimuth, elevation,
closing speed and age. These remain source assertions within the existing
immutable report; they do not prove sensor accuracy or track identity beyond the
native DTO. A role view may explicitly select only `native_contact_count`. The
contact list itself is excluded from Policy context, and current information
rights and the selected source/recipient assignments still gate every read.
This is a narrow local-sensing handoff, not cross-source track fusion or a
general sensor-report contract.

An Agency-enabled Joint checkpoint now retains organization-only history:
position/assignment identity, monotonically increasing assignment revision,
endpoint availability, successor eligibility and audit facts. Its public
`agency_history` can explicitly reconstruct an independent `JointAgencyOwner`
with **no active command, information or succession grants**. It is immutable,
process-local, non-serializable and does not retain the source owner. This is not
a native host/endpoint, cross-World identity or persistent wire transfer.

`from_checkpoint(..., agency_owner=current_receiver)` requires a separately
selected open, exact maintained owner with matching organization facts before
model construction and again before receiver publication. The source owner
itself and unsupported/custom state fail. Restore installs no grants and invokes
no authorizer. Current receiver rights can differ from history; queued/delivered
traffic is rechecked at actual consumption. Missing Agency selection cannot
downgrade to the static graph profile. The host serializes capture and restore;
there is no cross-owner transaction/lease. Ordinary consumer close does not close
the externally supplied Agency owner. Known source container/position aliases and
reuse of one Agency receiver by live maintained Joint consumers fail continuation;
this is not discovery of arbitrary external Python aliases.

### Accepted navigation task during disconnection

The simulation-side [Air task adapter](../../../../python/simulation/joint/air_tasking.py)
accepts a finite `AirNavigationTask` through the same current Agency/native router.
It binds every controlled entity explicitly, with a vector-flight target and an
exclusive native-clock deadline. Delivery TTL, current permission to issue a new
command, and the lifetime of an already accepted task are independent. There is
no engagement permission in this task. Existing Air scripted Policy, scheduler,
observation projection, action projection and native stepping remain the owners
of local flight execution; no second decision protocol or transport is created.

Native submission may acknowledge an enqueue. Local navigation requires the
matching active native command at step start and capture. The built-in `Aircraft`
already has a 0.2 s native link; `is_agent` only supplies a missing link. For
immediate execution select zero native latency and loss with `set_command_links_batch`
before issuing tasks. This does not change the Python queue's delay, loss or TTL.
Native World history can independently retain an in-flight native command.

An Air task also identifies the issuing assignment on the source node. Set the
keyword-only `source_assignment_revision` from the actual source assignment at
issue, not on receipt. The five-argument form denotes revision 1 only. Rehost
or succession advances the revision even at the same clock. With fresh rights,
the old unaccepted queue or inbox still fails before native submission. Discard
stale entries explicitly; recovery or replay never restamps them. This comparison
is local to the selected Agency and sender stream, not issuer authentication,
a transferable grant or an ongoing condition on previously accepted work.

The Air receiver keeps an accepted high-water mark for each exact directed
`(source_node_id, target_node_id)` edge during that adapter's lifetime. One
continuing sender stream per edge must use positive integer envelope sequences:
an accepted sequence must strictly increase and its issue clock must not regress.
Equal-time newer sequences are allowed. Duplicate, lower-sequence or older-issued
backlog rejects before the native router submits another command; even an altered
payload or longer deadline does not turn a reused sequence into a new order.
Only successful native submission advances the mark. Rejected candidates may be
explicitly retried; local cancellation does not clear the mark or allow old work
to restart. Close retires it along with the local adapter.

This is receiver-side ordering, not transport authentication or exactly-once
execution. Sequence labels do not prove delivery or grant current Agency rights.
Independent edge streams are not compared and no numeric/organizational issuer
priority is inferred. A different source cannot implicitly overwrite a still-valid
accepted task, even with a current command grant. The serialized host must select
the exact current envelope from the read-only `accepted_commands` snapshot and
call `accept(incoming, replace_command=current)`. An equal reconstructed or stale
selection rejects before native submission; the incoming command still needs all
current graph/Agency/target/TTL/domain gates. This is explicit host arbitration,
not a new grant, transport receipt proof or independent approval by the old sender.
Same-source ordered updates retain their existing path. After explicit cancellation
or task deadline, another currently entitled source may accept new work without a
replacement selection; ordering history remains. Failed replacement advances no
acceptance/order and leaves the prior task. No cross-caller native write lease or
automatic rank/OPCON/TACON precedence is introduced.

A transport restart that resets its sequence must explicitly select a
fresh task receiver and fresh currently entitled tasks. This adapter does not
discover transport epochs; explicit same-native execution handoff below preserves
the existing accepted high-water marks rather than resetting them.

After acceptance, loss of a link, endpoint reachability, the original command
grant or commander availability does not erase the task or the subordinate's
assignment. Each step uses fresh native observations and local decisions while
the task is valid **at step start**. Expiry/cancellation, target assignment/rehost/
succession, replaced native World or changed native navigation command fences
further stepping through this adapter. A rejected replacement leaves the prior
task intact; reconnecting alone does not renew it. An incomplete local/native
execution makes the adapter terminal. Close releases only its local models,
not externally selected Agency/native owners. This is serialized local host
execution, not a native enforcement lease against other direct facade callers.

Source/native tests are part of authoring qualification. The existing isolated
Air wheel probe separately exercises disconnected accepted-task motion, the
deadline fence and a built-in World restore with an attached queue and inbox.
It does not establish arbitrary mission continuation or full organization acceptance.
After succession, the old runtime detects the changed target assignment before
advancing native time and retains only its stale local task record. A successor
starts with a fresh runtime and no accepted task; it needs a current grant, a
separately delivered command and a newly accepted task before progress resumes.
No task checkpoint, pending-queue transfer or automatic successor handoff is implied.

#### Rejoining an independently replayed navigation World

[AirTaskReplayCheckpoint](../../../../python/simulation/joint/air_task_replay.py)
captures an accepted task population at a completed local step boundary. It
keeps no live executor or active grants. In the default mode the host must reproduce the same
scenario, resources, ordered entity keys and input prefix in an independent,
quiescent single-World batch. `resume` checks native state and RNG digests,
step/event cursor, seed, time and timestep, actual navigation commands, graph,
positions and organization. **Matching these facts does not establish identical
settings or resources.** This is a host replay contract, not native branch
restoration or a transfer of mutable databases.

Each receiver authorizes continued execution at the original simulation time.
Preparation neither advances the World nor issues the old commands again. It
restores the local model, scheduler and held vector, deadlines, step number and
per-edge ordering. The receiver has its own replacement selections and report
epoch. It needs current rights to accept a new command. Admission is rechecked
after the callback. Failure closes prepared models and any new link, not the host's owners;
external callback effects remain. A history may join multiple fresh Worlds but
publishes at most once per World generation. The host serializes all access
and ensures exclusive execution. This operation leaves the source running.

#### Restoring accepted navigation on a fresh World

`AirTaskReplayCheckpoint(source, include_world=True)` explicitly adds a
[whole-batch native checkpoint](../../../../src/runtime/facade/README.md#whole-batch-native-checkpoints).
A multi-World navigation history requires controlled slots in every World and
synchronized native clocks. A change to one member fences the entire receiver.
The host-prefix mode without native history remains single-World only. Slots
do not combine Worlds or grant command authority between them.
Capture fails on unsupported resources, including a legacy mutable database;
it never falls back to the default replay contract. The caller may close the
source after capture. `restore` needs no input prefix, setup callback or source
files. It takes a compatible independent Agency owner (for example, one created
by `JointAgencyOwner.restore_continuation(history.organization)`), the exact
task graph, `position_by_node`, `slot_by_node` and `authorize_continuation`.
Slots are zero-based indices into the original **controlled provider order**,
not graph order, spawn indices or reusable native ids. Use the returned
executor's `entity_key_by_node` for new local report bindings.

Both `restore` and `resume` on this richer history compare the native checkpoint
before and after the admission callback. Equal navigation commands or state
digests alone miss swapped selections or changed settings such as wind. The
same task, private controller, ordering, clock and organization checks apply as
for replay. This preserves the original deadline, not the original command
grant. New reports require a subsequent completed step. Only an explicitly
attached Python link participates; other Policy bindings, report sources and
current rights are separate owners.

On failure `restore` closes its unpublished backend and prepared models;
`resume` leaves the caller's backend open. Neither closes the caller's Agency
owner or undoes external callback effects. On success the host owns the new
executor and backend and closes each separately. The restored backend supports
continued steps, new commands and further checkpoints, not a new episode via
`seed`, `reset` or `apply_world_setup`. This is a process-local continuation of
unchanged assignments, not succession or a persistent organization checkpoint.

#### Continuing the navigation queue and inbox

Pass an unconsumed `ScriptedCommandLink` as `command_link` when creating the
[task executor](../../../../python/simulation/joint/air_tasking.py). The host
serializes sends, route availability and lifetime. Only the executor polls:
`poll_transport()` delivers at the last completed native clock and returns new
entries; `delivered_messages` lists all outstanding entries. External delivery
or expiry, reset, restore (even to equal values), closure, or a link clock ahead
of the World prevents consumption and capture. Loss of connectivity does not
stop already accepted local work.

Select the exact local entry for `accept`, `admit_delivered_report` or
`discard_delivery`. The first two recheck route and exclusive TTL, then apply
the existing command or information gate to the actual endpoints. Only success
removes the entry. A failed selection can be retried or explicitly discarded,
even after expiry. Cancelling a task does not drain the inbox. Reading an admitted
report still requires current information rights. A report in transit retains
its original entity key and provenance; it is not a fresh receiver observation.

When an Air report must have crossed a particular inbox, issue the information
right with `agency.issue_information_grant(..., delivery_owner=runtime)` using
the linked `AirAgencyTaskRuntime`. The returned grant has `requires_delivery`
set. Pass the original result of `runtime.admit_delivered_report(...)` to the
role view or authorized whole-report reader. Each read checks that receiver,
receipt identity, Agency, scope and current native clock. Rights are rechecked
after the receiver callback. Copied values, direct Agency admission and an
equal sibling-World receipt do not suffice. The grant still controls field
visibility, expiry, observation age and confidence. A completed delivery does
not require a permanently connected route or refresh the report. Verification
keeps neither receiver nor receipt alive. Consumed receipts do not cross close,
handoff or restoration. Omitting `delivery_owner` retains the trusted-history
mode: it checks current rights but does not certify a particular delivery.

Both replay modes capture this link's pending navigation tasks and information
reports, delivery times, RNG, receipts, availability and unconsumed inbox. Custom
link state and other outstanding payload kinds fail capture. For `resume` or
`restore`, supply `link_options` **only** for attached histories: independently
select the same `active_node_ids`, `command_edges`, and, where used, explicit
`transport_edges` and `transport_routes`. Select the original topology, not just
currently reachable nodes. The receiver prepares a fresh link and fresh inbox
identities, rechecks traffic around admission and restores no writers or grants.
After publication, retain `receiver.command_link` before closing the executor;
the host closes the link separately and binds any new edge writers. In contrast,
same-World execution handoff keeps the actual host link and inbox selections.
Unattached executors keep the original host-delivery API; no external queue is
discovered or reconstructed.

#### Explicit accepted-task execution handoff

`AirAgencyTaskRuntime.handoff` transfers a complete accepted navigation population
to independently prepared Air controllers/schedulers on the **same native provider,
World and unchanged assignments**. The receiver independently selects the exact
graph/entity/position mapping and a compatible independent Agency owner, then
explicitly authorizes the immutable tasks at the current native clock. Organization
history carries no active grants. This operation does not reissue commands or reset
models, renew task deadlines, infer succession, or require endpoint connectivity for
already accepted local work. New commands still require current endpoint availability
and fresh receiver command rights, including after connectivity recovers.

The existing Air/private and scheduler codecs retain controller integrators/phase,
effective timestep, held vector bytes, cadence/decision index/clock, accepted tasks,
per-edge sequence/issue-clock high-water marks, accepted command selections for
explicit replacement, and completed-step numbering. Native
queues/RNG/physical state stay with their original owner; no transport handle or
callback is transferred. All receiver preparation/admission precedes retirement of
the original local executor. Rejected preparation closes candidate models, leaves
the original executor in place and does not roll back side effects performed by a
trusted external callback. Reentrant task operations fail; native World ownership,
actual state/RNG/step facts, native clock/timestep and exact private closure are
rechecked after admission before publication. This does not use branch admission
or copy catalog/settings/resources: those stay with the same actual native owner.

Success retires the old local models and report epoch. The new executor publishes
no old completion as a new result: a freshly selected report source requires a
subsequent actual native step. Existing historical reports retain their values.
Exact unsupported/custom owners or unknown future-affecting state fail capture;
this is caller-serialized execution migration, not concurrent isolation, portable
checkpointing, cross-World restore, successor task acceptance, general admitted-Policy
migration or an atomic rollback across arbitrary owners. Behavioral coverage is in
[the actual native Air task tests](../../../../tests/runtime/simulation/test_joint_air_tasking.py).

Native health is a separate execution precondition: every selected host must
have finite positive health before accepting a task, before local decisions and
native submission, and before publishing a completed report. Loss during a native
step makes the task adapter terminal without publishing completion. A failed
preflight leaves accepted task records intact, but does not permit further dead-host
execution. Physical loss does not implicitly retire an Agency assignment, revoke a
grant or appoint a successor. Explicit rehost/succession still needs fresh binding
and re-tasking; historical issued reports keep their original provenance.

### Native embodiment and direct-link range

The simulation-side [host-link adapter](../../../../python/simulation/joint/host_link.py)
binds explicitly selected Agency assignments to controlled native entities in one
World. `refresh()` reads the current native clock, positions and health, then
updates only selected declared directed transport edges. Availability requires
both endpoints, live physical hosts and an inclusive Euclidean distance ceiling
in the shared native local frame. Opposite directions may have different ceilings;
co-hosted assignments may explicitly select the same entity. This deterministic
engineering model is not a radio-propagation, local-sensor or general routing model.

The host serializes stepping, refresh and transport use; other direct link callers
are not intercepted. The adapter owns availability of its selected edges, so a
second writer must not independently control those same edges. Refresh does not
step native time, alter Agency assignments, issue rights, infer relays, or modify
unselected edges. Existing transport cancellation applies to queued traffic lost
with an edge; recovery requires a fresh send and does not replay cancelled traffic.
Already delivered historical reports retain their provenance and remain subject
to current information admission, not a retroactive connectivity check.

Rehost/retirement/succession, replaced native World or closed owners fence the old
binding before transport updates. The host must explicitly select and refresh a
new binding before further transport use; an old binding failure does not itself
rewrite transport history. Rehosting an information publisher also requires a new
source selection, a subsequent actual completed step and a new current information
grant. Prior status is never relabelled as output from the new host/source.
Closing the binding does not close external owners or restore their edge state.

Source/native authoring tests and the isolated installed Air probe exercise native
movement across the distance boundary, cancellation, explicit co-hosted rebind and
new completed-source lineage. A separate two-subordinate Air task composition
retains local execution through movement-driven link loss and commander succession
without changing the subordinate assignment or reviving command grants. These are
bounded compositions, not task handoff to a successor, cross-World embodiment,
or coordinated continuation. The combined scene below separately exercises the
ten outcomes through these same owners.

The separate host-loss composition uses a maintained PilotAction release, actual
native missile/effects damage and deletion of a generic `Aircraft` surrogate.
Missing/deleted entity observations retain the current native World clock with
empty position/zero health, so refresh can cancel affected traffic without a
false clock mismatch. It verifies deterministic repeated loss, unchanged Agency
position/assignment/grants, no further task/decision/native progress or new source
report, and unchanged historical report values. The same composition runs in the
isolated production-wheel probe. This is engineering lifecycle evidence, not
calibrated lethality, a complete physical incapacitation taxonomy, automatic
organization loss propagation or task-state handoff.

### Optional admitted director and local continuation

The existing runtime accepts `coordination_policy_authorizer` to explicitly bind
its built-in director through the ordinary Policy admission/binding. No domain
observation field is admitted; exact typed coordination output is checked before
the current callback. This does not bypass route/Agency/current-inbox gates or
change the unbound scripted default. Selected local history retains descriptor,
graph/producer, scheduler/held output and original transport/inbox state; a fresh
receiver independently admits the built-in contract, callback and an explicit
current authorization clock for held output. Old epochs, source callbacks and
grants are not restored. The [Policy owner contract](../../../decisions/policy_observation_action_contract_adr.md#admitted-built-in-joint-director)
defines closure and failed preparation. Native/Air continuation can select this
same director. The additional explicit resource/state-owner path below is not
automatic inference of private model state.

### Explicit Joint resource and model-state receiver

The existing Registry may select a non-built-in protocol model through
`bind_joint_coordination_resource` in the [Joint Policy owner](../../../../python/tasking_contracts/joint/policy.py).
The host independently selects Policy descriptor, resource descriptor pin and
current action authorizer. The ordinary shared resource verifier/binding checks
the artifact and observation/action contract before invoking the owner loader;
Joint admits no domain fields and retains the exact typed coordination endpoint.
The runtime never branches on an implementation technique or treats resource
metadata as rights. Original route, Agency, inbox and native checks remain.

`snapshot(coordination_state_adapter=JointCoordinationStateAdapter(...))` explicitly
selects the model owner's capture/restore implementation. Capture must be
observational and return complete detached immutable future state. The history
stores values, exact Policy and admitted descriptor/body pins, scheduler/held
output and existing queue/inbox/RNG—not callbacks, factories, live models or grants.
Without this explicit adapter, unsupported models still fail instead of guessing
a codec. The same-process host trusts these hooks; this is not code isolation or
a proof that a model owner has declared all of its internal state.

Restore independently supplies graph, registries/resource factory arguments,
state adapter and current action authorizer/context. The normal factory re-admits
the resource into a fresh private binding/model, then the explicit owner restores
and re-captures its state. Exact descriptor/body pins and Policy must match.
Held output passes the same current endpoint authorization; changed preparation
or rejected output disposes new models and publishes no receiver. Fresh scheduler
binding epochs are issued rather than restored. Existing built-in continuation
keeps its default behavior with no new resource prerequisite.

The selected native/Air/Joint checkpoint forwards these explicit receiver choices
through its original private preparation boundary. The [resource regressions](../../../../tests/runtime/tasking/test_joint_resource_continuation.py)
exercise a non-built-in stateful director, source-independent model disposal,
fresh rights, wrong/missing state/resource selection, mutable-history rejection,
transport/cadence parity and actual native/Air future parity. This does not
transfer arbitrary native components or accepted task/embodiment state across
Worlds, acquire external resources, or introduce a general model codec registry.

### Maintained organization composition and owner map

The [accepted ownership decision](../../../decisions/cross_domain_ownership_adr.md#agency-d1d6)
separates semantic identities without requiring one allocation per identity.
Cardinality belongs to each domain. Joint allows one subject to hold multiple
positions, each vacant or occupied by a single incumbent. The command graph
is a **declared permission view**, not an independent organization-lifetime
owner: `ScriptedJointTaskGraph` owns immutable node/edge declarations;
`JointAgencyOwner` owns current position/assignment/grant facts. Consumers join
them by an explicitly registered node-to-position map. Native embodiment, transport
and information consumption keep independent owners and checks. Neither graph
labels nor a declaration's survival makes an expired grant current.

| Identity / role | Maintained cardinality and reference boundary |
| --- | --- |
| Decision subject | `JointSubjectRef(owner_scope, subject_id, incarnation)` is distinct from a Policy implementation; one subject may be explicitly assigned to several positions. There is no global person/Agent registry or authenticated human identity. |
| Role context | `AgentBinding` plus Policy observation/action admission defines visibility/output scope. A task-graph node supplies the selected role and scope, not an additional grant. Policy identity is not subject identity. |
| Persistent command position | One registered node maps to one `JointPositionRef`; a position is vacant or has one current assignment in this profile. Shared/multiple incumbents are not implemented. Position revision and last assignment revision remain distinct. |
| Host / physical entity | `JointHostRef` is an explicit host assertion. Simulation adapters separately select exact native entity keys and World generations; several roles/positions may deliberately share a native host. No host lookup follows from matching strings. |
| Endpoint | One endpoint reference per current assignment, with separately mutable availability. Shared equipment/network membership and endpoint capacity are not modeled by the assignment. |
| Information source | One source reference per current assignment; each report names the publisher position and its assignment epoch. Sharing a source or reusing a reference after succession does not relabel old reports. |

The existing Joint COCOM/OPCON/TACON/ADCON/support/DIRLAUTH vocabulary is retained;
the following families describe owner boundaries, not replacement relationship enums.

| Relation family | Direction / multiplicity / validity | Cycles, conflict and precedence in the maintained profile |
| --- | --- | --- |
| Membership / containment | Force-package membership and native `ChildOf` are different owners; neither is inferred from command edges. | Their own authoring/native constraints apply; no membership-to-authority conversion. |
| Command | Declared source node → target node, plus current source/target assignment and exact scoped grant. Multiple independently declared targets are supported. | Static declarations do not implement general command-cycle/conflict adjudication. The Air task receiver requires explicit exact-envelope replacement for a competing source while a task is valid; incoming graph/Agency/native gates still apply. No general issuer priority is inferred. |
| Delegation | Explicit exact parent grant → child grant; same target/scope, narrower time/depth, current holder and live ancestors. | Repeated ancestor/target position is rejected; decreasing depth bounds the chain. Revocation removes descendants. No competing-command priority rule. |
| Support / coordination | Declared supporting/supported nodes retain existing Joint semantics. | A support declaration does not pass `allows_command`; domain execution and any conflict resolution remain separate. |
| Communication | Explicit directed many-to-many direct edges and optional fixed simple relay paths; edge/node availability and end-to-end message delay/loss/TTL are independent. | Relation cycles and multiple incoming edges are legal; selected paths have no repeated nodes. No transitive discovery, alternate-path failover, per-hop queue/capacity or authority inference. Cancel only affected traffic, never organizational identities. |
| Information distribution | Explicit source position/assignment → recipient position/assignment, scope, classification ceiling and time window; per-report admission and each read recheck current rights. | No automatic subscription, forwarding, fusion or report-truth precedence. A connected network is not an information grant. |
| Embodiment / hosting | Explicit assignment host/endpoint/source plus selected native World/entity correspondence; co-hosting is allowed by the selected adapter. | Assignment/World change fences the old binding; no implied ownership of the physical entity or automatic host-loss lifecycle transition. |
| Succession eligibility / transition | Position → eligible subject, then separately issued/accepted grant for a vacant current position. | Eligibility alone does not appoint; stale/reused transitions fail, revisions increase, affected old rights are revoked. No automatic task/private-state transfer. |

The minimum versioned seams remain the existing `scripted_joint_task_graph.v1`,
Policy observation/action contracts and `air.completed_step_status.v1`; current
Agency references, grants and continuation receipts are same-build process-local
values, not a newly promised wire/schema or persistent-format contract. Owner
scope, incarnation, assignment epoch, exact source selection and provenance stay
explicit. No universal edge record is introduced.

#### Joint v1 compatibility and ownership

For the current profile, a separate command-lifetime service would duplicate
position registration, assignment revisions and vacancy transitions. The
[Agency owner](../../../../python/tasking_contracts/joint/agency_lifecycle.py)
already keeps a vacant position alive and can change its incumbent without
rewriting the [declared graph](../../../../python/tasking_contracts/joint/coordination.py).
The graph is therefore a permission view joined to that owner, **not** a second
writable organization. An independently administered organization shared by
several Agency owners would require a new decision about its single writer,
reference migration, expiry, restoration and conflict arbitration. Neither
that alternative nor a general multi-incumbent ontology is adopted here.

| Boundary | Selection, validity and compatibility rule |
|---|---|
| Graph v1 | Mapping, typed construction and replacement use the same validation. Group IDs are positive integers, not booleans, decimal values or numeric text. Required text cannot be omitted or coerced from another type. Exactly one active Joint director, unique nodes, matching group and declared endpoints are required. Only `commands` (acyclic, unique) and `supports` (no implicit authority) are defined. The typed sequence is detached from caller lists. |
| Assignment and grants | Concrete reference kinds, common owner scope, subject/host/endpoint/source incarnation and current assignment revision select a live binding. Grant identity and issue/expiry windows are checked separately. Reusing a label does not revive a revoked selection. |
| Policy and routing | The director endpoint checks its full target tuple and decision context. `route_intent` accepts a declared subset, including separately authorized delegation. Both use `matches_intent`: graph ID, integer group, mode, source, typed targets, coordination scope and availability must match. A held decision may predate issue, never follow it beyond the existing due-time tolerance. |
| Delivery and native publication | The shared link remains opaque. Before inbox use or native command construction a typed intent must match the selected graph, envelope source and destination and **original issue time**. Later delivery cannot repair a future decision. Domain-specific payloads keep their own checks. Neither admission nor delivery replaces actual current command rights. |
| Information | `air.completed_step_status.v1` identifies the completed-step payload; `joint.air_completed_step_status` view `1.0` requires its admitted role and field subset. Producer, assignment, episode, recipient, clock and quality restrictions remain distinct from format. |
| Continuation | Same-process checkpoint kind, issuer and compatible graph must match. History contains no active grants. A receiver supplies fresh rights and independently admitted private state. A graph version, copied label or old delivery alone is insufficient. |

The prior conversions of missing names to literal `None` and non-integer group
values to integers were not valid v1 selections. Replace those inputs at the
authoring boundary; no compatibility fallback guesses the intended authority.
See the [runtime cases](../../../../tests/runtime/tasking/test_joint_scripted_coordination.py)
and [actual facade publication](../../../../tests/runtime/simulation/test_joint_facade.py).

Lifecycle ordering is host-serialized: select current owners → obtain rights →
issue through Policy/native endpoint → send/deliver → accept task → actual local
Policy/native step → publish source report → transport → current information
admission → selected role projection. Endpoint outage suspends new issue/read and
cancels selected queued traffic; it neither retires a position nor cancels a valid
accepted task. Recovery requires a fresh send. Rehost increments assignment epoch;
retirement vacates the position; explicit succession preserves position identity
and installs a fresh assignment. Old selected source/range/view bindings fail;
new selection and current rights are explicit. A replaced Policy implementation
does not mutate subject/position identity or grant rights.

Physical/decision/transport clocks remain separate. Delivery is due using
`command_is_due`; message TTL and accepted-task deadlines expire at `now >= end`.
The existing Agency grant/report windows accept their exact end and expire at
`now > end`. These are distinct owner contracts, not a universal expiry rule.
Native destruction/incapacitation is not inferred from controlled endpoint loss;
broader physical-loss-to-organization lifecycle remains unselected.

Selected external Air input now has an optional input-returned receipt/replay
owner on the existing callback seam. It retains admitted observation bytes and
known Policy/scheduler facts, not arbitrary host context, rights or accepted
actions. An independent replay cursor matches each selected request and supplies
the candidate through fresh binding/current owner checks and normal native
submission. Mismatch/exhaustion never falls back to live input; reset does not
rewind external history. Callback exceptions and later action rejection remain
distinct. This is not authenticated human identity, UI/device integration,
private callback continuation or a native checkpoint. The maintained Policy ADR
and Air owner define the exact selected lifecycle.

### Deterministic combined organization scene

`tests/runtime/simulation/test_joint_organization_replay.py` composes one persistent
commander position, two subordinate positions, a reserve incumbent, two actual
native Air hosts, independent directed transport, local sensors and selected
information/Policy owners. The commander is explicitly co-hosted with one moving
entity. The same run records these independent outcomes:

| #549 §9 | Observable trace / assertion |
| --- | --- |
| 1 Authorized order | `issue`: admitted commander Policy output, current scoped rights, separately queued navigation tasks; reachable-without-rights fails. |
| 2 Declared delivery | `delivery`: the attached link's send result is not an inbox entry. `poll_transport` issues the actual selections; repeated application fails before another native submission. |
| 3 Execution and report | `execution`: actual local decisions/native movement and immutable owner-emitted task ids/clocks, with no report before completion. |
| 4 Information provenance | `information`: native-selected source → reverse transport → `admit_delivered_report` → progress-only Policy input. A missing grant leaves the entry unconsumed. The host trace retains source, revision, observation/publication/delivery clocks, confidence and provenance. |
| 5 Movement/sensing/reachability | `embodiment`: real positions change, native contacts appear and an independently selected asymmetric distance ceiling becomes reachable. |
| 6 Link failure | `link-loss`: delay/drop/TTL and endpoint-driven cancellation remain distinct; graph relationships survive, cancelled report backlog does not replay on recovery. |
| 7 Prior valid task | `prior-task`: both tasks continue with fresh local decisions after commander endpoint/grant loss. |
| 8 Succession | `succession`: explicit retirement, eligibility, grant and acceptance retain position identity; stale view/range/Policy selections fail; fresh grant and delivered replacement task are required. |
| 9 Policy parity | `policy-parity` and `policy-takeover`: the host switches the live commander in both directions between scripted and deterministic host choices. The replacement issues a different speed for alpha through delivery, native admission and local execution; beta retains its accepted command. |
| 10 Limited views | `rights-limited`: a sensed report still projects only selected progress fields; attempted geometry widening fails before a model call. |

The host uses the existing `DecisionRuntimeRoster.replace_member` with a current
reference and a separately admitted binding. Role mismatch leaves the incumbent
running. A successful switch closes the old member, invalidates its reference
and requires a reset. The first decision uses the same two fields at the same
clock, with a new index and no inherited output. The Agency position, incumbent,
assignment revision, rights, link traffic and accepted commands stay unchanged
until a new command is sent and accepted. This is distinct from later succession.

The report reader remains inert. The serialized scene host passes only the two
selected numbers to the navigation Policy and checks the same report admission
again after its input callback, separately from current command rights. Withdrawal
of either right during input prevents issue in both directions. It does not undo
the input already disclosed. These host choices are a test fixture, not the Air
pilot input recorder or a general replay format.

The test compares the recorded events and final native observations for two
scripted-first runs and one host-input-first run. It is included in authoring
qualification. It does not
claim authenticated operator input, a UI, trained-model parity, true native
destruction, universal organization behavior or coordinated checkpoint continuation.
Existing focused tests remain necessary for foreign World/source, stale assignment,
callback-time revocation, successor task replacement and other negative cases.
The seven §6 invariants remain obligations: this scene covers disconnection,
persistent position, delivery independence, distinct rights, Policy substitution
and admitted operator fields. The separate native host-loss test above covers
selected deletion and unrelated assignments, not an endpoint-outage proxy or
general destruction handling.

This is a bounded identity/grant/rehost/succession/history, Air completed-step
report, per-report access and selected role-field Policy view adopter, not a
general organization runtime. General domain execution/outcome reports, broader
role projections/subscriptions, report fusion, broader delegation/conflict resolution,
native admitted Policy/resource continuation and cross-World persistence remain
open. No fusion algorithm or report-truth inference is selected by this seam.

## 5. `DataLink`

`DataLink` is the shared information exchange layer for track and report data.

In this project, `DataLink` should mean:

- shared tracks
- shared reports
- shared tactical awareness data

It should not be treated as a generic raw-contact dump. The common core should prefer `track/report` semantics because that matches the current runtime direction and keeps the boundary cleaner.

## 6. `ROE`

`ROE` is part of the executable command contract.

The current tests show a minimal but real contract:

- `roe_state` is a state value, not just a boolean
- `authorization_to_fire` is a gate attached to the command
- engagement authority can be represented by holder and grantor IDs

The minimum useful interpretation is:

- `roe_state` tells the current rule state
- `engagement_authority_holder_id` tells who currently holds authority
- `engagement_authority_grantor_id` tells where that authority came from
- `assigned_target_id` tells which target is bound to the authority decision
- `threat_state` carries the command-context threat classification used by
  current runtime profiles
- `assigned_target_track_id` identifies the track record used for the assigned
  target when such provenance is available
- `assigned_target_source_id` identifies the source that supplied the assigned
  target or track context
- `assigned_target_snapshot_time_s` records the snapshot time for the assigned
  target context
- `authorization_to_fire` tells whether the command currently permits fire

This is a minimum contract, not a full doctrine model. It is enough to keep the runtime consistent and testable.

## 7. Shared Loop Semantics

The smallest closed loop should preserve these properties:

- command generation and command delivery are separate
- delivery order matters
- report data can be shared back through the data link
- ROE and authority travel with the command, not outside it

That is the practical line between a common core and a service-specific profile.

## 8. Boundary Summary

Use the following split:

- `joint/common core`
  - relationship vocabulary
  - authority scope
  - generic command contract
  - command delivery semantics
  - report sharing semantics
- `service profile`
  - air, naval, or early ground interpretation
- `platform/task specialization`
  - actual motion, stationing, recovery, and weapon execution
