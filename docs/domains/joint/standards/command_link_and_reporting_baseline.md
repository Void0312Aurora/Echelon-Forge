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
invitation to discover routes. Direct edges are one hop. The common link also
accepts explicit `transport_routes={(source, target): (source, relay, ..., target)}`.
Each route is a simple path of declared directed edges with at least one relay
and no competing direct edge. It preserves one end-to-end envelope, original
sender, delay, TTL and delivery receipt. A failed hop cancels affected queued
traffic; recovery requires a new send. There is no discovery, rerouting,
per-hop capacity model or implicit command or information authority. This does
not select routes for domain adapters or change native DataLink/ROE.

`bind_edge_availability_writer` reserves a nonempty set of direct edges.
Disjoint writers may coexist; overlapping reservations or direct writes to
reserved edges fail. `commit_edge_availability` validates the entire reserved
set before updating it. Reset, close and successful restore retire outstanding
writers. A fork inherits availability, not the writer; the receiver must bind
its own. A rejected restore leaves the live selection intact.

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

Transport receipts distinguish queue/drop/delivery/expiry/cancellation. The
Joint consumer separately retains bounded `command_rejections` for expiry before
consumption or current-scope rejection. A delivery receipt is not an execution
receipt, a subordinate report or proof of World mutation. Per-edge or endpoint
unavailability cancels affected pending traffic without deleting the organization
graph, unrelated traffic or a command relationship; recovery requires a new send.

The link's owner-issued process-local `snapshot`/`restore`/`fork` preserves its
complete supported closure: exact endpoints, direct edges, fixed routes, availability,
pending payloads and TTL/delay times, counters, receipt tail, sequence, clock,
seed and Python RNG state. Payloads must have the supported immutable closure
(scalars/bytes, tuples/frozensets and recursively immutable frozen dataclasses).
Mutable arrays/maps, mapping proxies over potentially mutable maps and arbitrary
model objects are refused. There is no arbitrary-object serialization; checkpoints
also reject inherited non-field slot storage whose immutable closure is absent
from the frozen dataclass fields. Closed recursively immutable field-only slots
remain supported. Checkpoints
are opaque, non-serializable history, not current command grants. Restore stages
validation before replacing state and rejects a different topology or closed
owner. It can resume historical transport after the original owner closes, but
current receiver/command admission is always checked independently.

This is **not a Joint/Agency runtime checkpoint**. Delivered inboxes, roster
cadence/held outputs, private model state, current assignments and native World
state remain separate owners. `ScriptedJointRuntimeConsumer.snapshot()` explicitly
rejects that incomplete closure rather than treating a transport checkpoint as
whole-organization continuation. Incumbent succession, host/embodiment migration,
general relation state and information-distribution grants remain unimplemented
objective-level work under #549, not implicitly satisfied or N/A.

For AG-2/3, these checks cover current command routing, opaque transport and the
actual decision/submission seam, not persistent position/incumbent/appointment
or an information-access owner. Those owners still need explicit identity,
appointment/succession and domain-owned report/permission contracts plus real
Air/Naval parity tests. AG-6 still needs coordinated inbox, scheduler/private
Policy and native owner continuation; link-only history is intentionally not
that implementation. The cross-owner work remains in #549/#564 with #643 as
the scoped runtime repair, not organization-level acceptance.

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
