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

## Propulsion publication and lifetime

`ComputePropulsion` privately prepares the complete matched engine population,
including spool, dry-thrust and afterburner state. It reuses the existing control
precedence, damage-scaled tuning, atmosphere resolver and transient law, including
the negative independent-lag sentinel, finite command clipping, zero-capacity
unmodelled fuel and empty-reserve cutoff/relight. The stage validates consumed raw
values before those bounded operations; density must be nonnegative and temperature
positive. Nonfinite AeroState Mach retains the explicit finite ground-speed/sound
fallback. Pressure and wind are not inputs to this propulsion law; sound speed is
not consumed when finite AeroState Mach is selected.

All provider calls finish before publication. The selected provider and consumed
command/config/fuel/kinematic inputs, as well as prior Propulsion targets, are
rechecked before the sole scalar-copy barrier. Source changes and standard,
allocation or unknown faults latch the owner and publish none of its candidates.
Trusted callback effects and other stages are not rolled back. Atmosphere has no
complete revision contract here; provider identity does not prove such a revision.

Kernel step retries, native export/restore and direct/exact-stage tracing reject
active/failed propulsion. Episode reset rejects callback-time invocation before
retiring entities and clears health; facade uses its existing resettable quarantine.
Future spool/AB state stays in the existing component/native codec, while per-call
candidates are disposable. [Publication/lifecycle tests](../../../tests/test_propulsion_publication.cpp)
cover late failure, current inputs, native/facade fences and independent futures;
[numerical/damage/fuel regressions](../../../tests/test_propulsion_logistics.cpp)
remain the existing compatibility evidence. This is not force-sum, complete-flight,
sensor/damage or whole-step atomicity, or calibrated engine validation.

## Aerodynamic-effects publication and lifetime

`ComputeAerodynamics` now snapshots all matched force/AeroState/stall history and
its consumed tuning, physical surface, damage, gear, pilot and kinematic inputs.
The original coefficient, stall-memory, ground-effect, air-relative direction and
moment equations run against private candidates. Low dynamic pressure and invalid
reference area retain their existing skip behavior; absent optional StallState
stays absent. Other consumed raw values are checked before clipping, and all
force/coefficient/stall results must be finite before any publication.

Terrain and atmosphere queries see prior published values, not earlier candidates.
The stage rechecks provider, optional wind/elevation Field source references,
consumed inputs and prior targets, then copies scalar force, AeroState and existing
StallState results at one owner barrier. Late provider faults, invalid input,
changed sources or overflow latch failure without partial candidate publication.
Legacy providers without optional references do not prove Field revision; complete
atmosphere revision/physical calibration are not inferred. Trusted callback effects
and earlier native stages remain outside this barrier.

Kernel retry/codec/direct/trace and callback-time reset are fenced consistently;
episode reset retires entities and clears health, and facade keeps its existing
resettable quarantine. Stall duration/progress remain in the original component
and native codec. [Behavioral tests](../../../tests/test_aerodynamics_publication.cpp)
cover prior-output visibility, late faults, invalid/current inputs, typed source
retirement, native/facade lifetime and independent stalled/recovery futures.
Existing additive coefficient, wind-invariance and surface-damage regressions
remain intact. This is not whole-flight/contact/sensor/damage atomicity.
