# `src/systems/domains/air` Boundary

`systems/domains/air` owns per-tick air-domain runtime systems for flight control,
aerodynamic state, propulsion state, and aerodynamic force/moment effects.
These systems consume shared physics components, command bridge state, and
air-specific tuning/damage state, but they are not shared physics primitives.

## Allowed

- Air vehicle control, propulsion, aerodynamic state, lift/drag, and aero moment updates.
- Consumption of `components/domains/air/platform`, `components/physics`, and
  maintained air command bridges.
- Air-specific damage effects that directly alter flight dynamics.

## Forbidden

- Shared integration primitives such as force clearing, leapfrog integration, or ground contact.
- Naval or ground platform movement, sensing, fires, or damage ownership.
- Defining ECS components, command/tasking DTOs, Python bindings, facades, or batch runtime owners.

## Current Files

- [aero_state_system.h](aero_state_system.h)
  - Computes air-relative AoA, sideslip, dynamic pressure, and Mach state.
  - Its [implementation](aero_state_system.cpp) stages the complete matched
    population before one scalar AeroState publication. All atmosphere callbacks
    see prior published rows; failed/invalid input publishes no candidates.
- [aerodynamics_system.h](aerodynamics_system.h)
  - Applies air-domain lift, drag, aero moments, stall, and aircraft damage effects.
- [control_system.h](control_system.h)
  - Bridges flight command state into the replaceable air control model.
- [propulsion_system.h](propulsion_system.h)
  - Advances jet propulsion spool, thrust, afterburner, and fuel-basis helper state.

## Removed Legacy Entries

The old `systems/physics/{aero_state,aerodynamics,control,propulsion}_system.h`
include paths have been removed. Code that needs air runtime systems must
include this directory directly.

## Aerodynamic-state publication and lifetime

`ComputeAeroState` retains its existing equations, low-speed angle history,
canonicalization, stage identity and fixed-step cadence. It snapshots each
matched Transform/Velocity/AeroState, samples the selected atmosphere provider
(or the existing standard-atmosphere fallback), validates consumed values before
clipping and verifies unchanged source/target state before publishing every row.
When Environment supplies the existing typed wind State reference, the actual Air
consumer selects it before sampling and checks the same source/revision before
publication. Changed revision/provider epoch or retired reference fails; legacy
providers without that optional reference supply no wind-currentness proof.
This is source identity, not a grant or complete atmosphere-revision contract.
Provider exceptions, nonfinite/invalid consumed inputs and changed sources latch
the owner failure. The Flecs iterator is drained and exceptions stay inside the
callback; the native host reports failure after progress. Earlier/later systems
and trusted callback effects are not rolled back. This is an AeroState-only
barrier, not a whole-flight, force-contribution or whole-step transaction.

Kernel retries, native export/restore and direct/exact-stage tracing reject an
active/failed owner; episode reset retires prior entities and clears its health.
Batch quarantine remains the existing owner, without claiming rollback or host
recreation. Healthy AoA/sideslip/previous-angle history lives in the existing
AeroState component and codec; private per-call candidates are disposable. Pressure
and temperature are not consumed by this stage and gain no new weather validity
claim. The [behavioral tests](../../../tests/test_aero_state_publication.cpp) cover
multiple tables, late exceptions, invalid inputs, callback-time source changes,
direct/trace failure fences, callback-time reset rejection and independent reset.
Zero/low/high-speed history also continues through the existing native codec into
an independent receiver with identical future AeroState. Broader Air force, sensing and
damage publication/validity remain separate owner obligations.
