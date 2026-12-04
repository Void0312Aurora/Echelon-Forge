# Ground Command And Route Owner GC-0 Consolidated Evidence

- Document kind: evidence / architecture boundary
- Lifecycle: draft
- Scope: selective absorption from `army-integration` and `army-env-edge`
- Authority: read-only census; no route planner, route catalog, or WorldBatch runtime is introduced here
- Branch: `work/ground-consolidation`

## Purpose

This document records the reusable facts from the historical GC-0 census without
restoring the detached worktree's stale plan, guard snapshot, or retired training
documents. It is the entry gate for any future Ground route/facade work.

## Absorbed facts

### 1. Reflection is not the route-owner constraint

The native state-transfer reflection layer already has an opaque adapter pattern
for variable-length members such as `std::vector<T>`. A future
`GroundRouteExecutionState` can follow that pattern. The constraint is the
missing route owner and route lifecycle, not vector reflection itself.

The existing `MissionCommandGround` reflection must continue to cover every
field, including `stance`, whenever a new route directive is added. A dedicated
round-trip test is required before any route field is admitted to maintained
state transfer.

### 2. `route_ref_id` is transport today, not a native route catalog key

`MissionCommandCore::route_ref_id` is already present in command reflection,
Python bindings, and the maintained batch contract. The Ground profile currently
does not derive a route id, and no native Ground system resolves the id to route
geometry.

Therefore:

- do not reinterpret a positive `route_ref_id` as a usable Ground route;
- do not claim declared-route execution from transport presence;
- use a Ground-specific canonical payload and domain tag if route-id derivation
  is later introduced;
- move the hash implementation to one shared helper before adding another
  domain copy;
- add the native id-to-geometry catalog only as a later route-owner package.

### 3. Maintained command batch composition is additive

The maintained command contract already transports the Ground static-task slice:
`ground_task_mode`, objective identifiers, commander id, cadence, and stance.
A future route directive should be an explicit additive Ground field with its
own projection and apply block. It should not overload `route_ref_id`, the
static-task fields, or the legacy command bridge.

### 4. Existing information-state labels are sufficient for the current slice

The maintained information-state contract already distinguishes world truth,
sensed state, track state, shared tactical picture, agent observation, and
decision belief. It does not currently establish a separate `TerrainPrior`
layer.

The current bounded Ground work must keep terrain observations inside an
explicitly declared observation surface. Adding a new information-state label
requires the architecture/system-design owner and a corresponding policy
contract change. A route or terrain block inside a maintained facade observation
is a separate decision that requires observation parity evidence; it is not
implicitly granted by the native probe.

### 5. Terrain sampling has three distinct spacing sites

The existing Ground terrain path has separate sampling policies for:

1. transition verdict sampling;
2. transition movement-effect sampling;
3. slope central differences.

The raster provider's own metric step is the precedent for terrain LOS sampling.
Future route traversal must use raster cell-edge semantics and must not assume
that the historical 5 m transition spacing is a universal terrain resolution.
The current absorbed raster-edge fix keeps slope windows inside measured data;
route planning must preserve that boundary behavior.

### 6. `GroundTransitionObservation.passable` has bounded consumers

The current native consumers are:

- `GroundInfantryMovement` stopping on a blocked transition;
- Ground movement-effect evaluation;
- SimulationKernel transition-observation probes;
- the Python native probe projection.

These consumers do not constitute route planning, path search, cover, sensing,
or a WorldBatch route executor. A future route owner must declare its own
contract and must not infer route ownership from the existence of this field.

### 7. Arnis terrain is not a WorldBatch environment source yet

The environment bundle has per-artifact provenance/digest metadata and a metric
raster step. The current native loader path is the bounded probe path. Scenario
terrain assignment and WorldBatch world setup still admit procedural terrain
kinds rather than an Arnis bundle/overlay reference.

Consequently, the absorbed LOS and raster-edge code remain bounded native
capabilities. They do not establish a maintained Ground WorldBatch chain.

### 8. Facade observation parity remains an open gate

The generic facade observation packet has provenance, references, agent
observations, and instrument states, but the current generic AgentObservation
shape does not automatically provide Ground terrain, stance, or Ground task
fields. Whether a Ground entity is exported through the maintained facade must
be established by a parity test before a route or terrain observation is exposed
to an agent.

### 9. Native probe bindings remain diagnostics-only

The Ground native probe surface includes terrain bundle loading, field overlay
loading, terrain/slope/movement queries, transition observations, and the
mission-command fire gate. The scripted decision adapter consumes the bounded
mission-command gate; it does not gain authority over route planning, sensing,
raw terrain, or WorldBatch state evolution.

The probe metadata now records that fire requires `terrain_line_of_sight` and
does not claim concealment. This is an evidence boundary, not a production
sensor implementation.

## Explicitly not absorbed

The following historical material remains excluded from the consolidation
branch:

- detached-worktree architecture guard snapshots that depend on retired files;
- old Ground training README and blocker documents;
- route planning/facade plans without implementation;
- per-tick Ground damage regressions;
- movement revisions that remove current terrain-elevation projection;
- native environment-bound changes that narrow or broaden observation bounds
  without a current test requirement;
- claims of maintained WorldBatch Ground execution;
- fatigue, medical, logistics, suppression, cover, multi-agent, or full combat
  behavior.

## Entry criteria for future route work

Before adding a Ground route owner, the implementation package must provide:

1. a canonical Ground route identity and geometry contract;
2. a native route catalog owner and explicit lifecycle;
3. complete reflection coverage, including `stance` and route fields;
4. maintained batch projection/apply coverage;
5. facade observation parity for the intended Ground consumer;
6. raster-edge and transition-spacing regression evidence;
7. replay evidence with the authority boundary still explicit.

Until those criteria are satisfied, `route_ref_id` remains transport metadata,
`GroundTransitionObservation` remains a bounded transition query, and the
current Ground maturity claim remains below maintained WorldBatch integration.
