# `src/systems/physics` Boundary

`systems/physics` contains shared physics progression logic. The canonical
air-domain runtime owner is `systems/domains/air`.

Ground contact here supports aircraft/terrain interaction and generic physics
constraints. It is not a land-domain movement model or full ground runtime.

## Allowed

- Shared systems for forces, instruments, movement, leapfrog integration, ground contact, and related areas.
- Per-frame updates to `components/physics` and terrain/ground-contact state.

## Forbidden

- Defining physics components.
- Mission/tasking state machines.
- Python bindings, facades, or batch runtime.
- Land movement, sensing, fires, or damage runtime ownership.

## Migration Notes

If some logic interprets tasking/commands and turns them into physical actions, split it carefully: DTOs belong in `components/command` or `components/tasking`, mission interpretation belongs in `core/mission`, and physical execution belongs here.

Air-only systems such as aerodynamic state, aerodynamic effects, flight control,
and propulsion are owned in `systems/domains/air`; the old `systems/physics/*` air-system
include paths have been removed.

## Ordinary room publication and timing

For the owner-admitted reference room, the fixed native integration stage
produces a typed candidate, and `EFReferencePublish` is the sole terminal
temperature publisher. The existing room/recursive-room admission requires
one complete binding footprint; no second producer or implicit merge policy is
admitted. In the realized pipeline, flow and integration reject an already
produced competing candidate. Each dependent thermal stage checks the sampled
temperature, publication index, prior interval and actual current window
against the committed state. The terminal stage validates all candidates
before assigning the temperature, index and last publication interval together.
Rejected work does not publish any new facts; the existing package failure
latch applies. This is not rollback of arbitrary native writes or later work.

`ThermalState::last_publication_interval_seconds` is absent at the initializer
(index zero), and otherwise the finite positive interval actually used by its
last successful publication. `per_second` is the pinned numerical rate unit;
the native owner still advances once per admitted fixed step. Consumers may
read the last committed state at their own on-demand observation cadence (for
example, after every second publication), without becoming a second state
owner. A retained detached reading does not advance with the source. Metadata
does not enable another scheduler, adaptive stepping, arbitrary writer
replacement, runtime snapshot transfer, or freshness guarantees across an
unrelated owner/lifetime.

Both thermal and motion workspaces retain the sampled immutable model/binding,
source values, native timestamp and interval as disposable preconditions.
Dependent stages and the final publisher reject changed configuration, same-index
source changes, changed native pose/velocity projections, foreign windows and
competing contributions. A process-local publication high-water mark prevents a
second commit at the same native timestamp. Sampling opens a window and only
successful publication closes it. Reset clears both facts. The [native world
codec](../../core/engine/README.md#reference-physics-publication) carries the
committed mark with the clock and reinitializes scratch; an open or failed window
is not a checkpoint. The closed v1 graph/header identities and
fixed phase/function mapping are unchanged. Authored `stateful` remains the
historical workspace annotation; `clock_policy.state_scope`, persistent shards
and explicit one-window feedback identify actual persistence independently of
the `per_second` numerical unit.

Successful terminal publication completes only this reference population.
Validation failure commits none of its candidates; arbitrary trusted callback
writes and earlier/later owners are outside that boundary. In particular, detecting
a foreign source write does not undo it or establish whole-World rollback.

## Gravity/thrust contribution publication

`ComputeForces` keeps gravity independent of command availability and thrust
dependent on the existing primary-control input seam. Invalid/nonpositive total
mass skips this contributor, as before; no fallback body mass or command is
invented. It privately prepares all matched ForceAccumulator results before
scalar publication. A nonfinite consumed orientation/thrust, invalid prior force
or overflowing candidate latches failure and publishes none of this contributor's
results. Existing torques and additive input forces are retained. This serial
stage invokes no external provider, observer or structural callback; candidate
targets stay valid for the invocation without a new persistent solver/cache.

The host fences retry/native transfer/direct/trace while failed or active and
episode reset retires entities and clears health. Earlier `ClearForces`, other
contributors, integration and trusted external effects are not rolled back.
Aerodynamic lift/drag, contact, sensing and damage do not inherit this boundary.
[Publication tests](../../tests/test_force_publication.cpp) cover late invalid
members across tables, overflow, unchanged prior output, additive gravity/thrust,
native transfer/reset and facade quarantine. [Existing force tests](../../tests/test_force_system.cpp)
retain command-free gravity and frozen-force integration compatibility. Numeric
and future parity are engineering evidence, not a calibrated force-law claim.
