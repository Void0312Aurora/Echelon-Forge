# Current Engine Capabilities

Status: source reviewed on
[main@94dd716](https://github.com/Void0312Aurora/Echelon-Forge/tree/94dd7161944e4fb8db97bee4327f31d643148d95)
(2026-12-24); supersedes the 2026-06-01 summary. This is an implementation
description with owner and evidence pointers, not a new execution receipt or
release claim.

Echelon Forge has a simulation kernel based on **ECS (flecs)**. Air/execution
is the most mature domain; other domains have bounded implementation slices.
The [domain maturity matrix](../../domains/status_and_roadmap.md) owns their
current implementation scope and future goals. Use the
[architecture availability and support boundaries](../../architecture/overview.md#5-availability-and-support-boundaries)
for platform, artifact and interface claims.

## 1) Core Capabilities (What It Can Do Now)

### A. Fixed-Step Simulation Loop + Reproducibility
- Advances the world with a fixed `dt` (default 60Hz), supports explicit reset seed for reproducible experiments. See the
  [native kernel](../../../src/core/engine/simulation_kernel.h) and
  [seed contract checks](../../../tests/scenario/test_batch_seed_contract.py).
- The system pipeline has a clear order: command chain / action mapping / lag / control / motion integration / sensors / damage / EW / logistics, etc.

### B. Unit Assembly (Database -> Components)
- Supports assembling platform/content definitions from JSON in
  `examples/config/database`, including aircraft, ships, weapons, damage
  inputs, facilities, modules, and early ground unit schema fixtures.
- Key components include: `Transform/Velocity/FlightModel/LandingGear/Mass/Propulsion/FuelSystem/...`

### C. Motion and Control (Key)
- **LeapfrogIntegrationSystem**: This is the active translational integrator in
  the current kernel. It advances position and velocity from force accumulation
  and mass, and is the mainline motion integration path used by
  `SimulationKernel`.
- **MovementSystem**: Still present as a simpler legacy `Velocity ->
  Transform` integrator, but currently disabled in the active kernel path.
- **ControlModel (DefaultControlModel)**:
  - Supports two types of control inputs:  
    1) **Autopilot target control**: target heading / speed / altitude (used for RL cruise / waypoint missions)  
    2) **Stick direct control**: roll/pitch/throttle/gear (used for RL takeoff missions)
  - Includes aircraft runway/taxiway ground-contact logic: speed limits,
    unpaved / water detection, rolling resistance / braking, etc. This supports
    air/execution runway phases and crash detection; it is not ground-domain
    movement/sensing/fires runtime support.

### D. Environment (Basic Version)
- Atmosphere: temperature / pressure / density / wind (simplified ISA)
- Terrain / surface: SurfaceType such as runway / taxiway / soft earth / water, providing friction and runway heading information.
- The [terrain interface](../../../src/core/interfaces/environment_model.h)
  also has a bounded measured-terrain query documented in the
  [bare-earth LOS owner package](../../systems/environment/work/active/terrain_line_of_sight_v1/README.md).
  Retained terrain fixture evidence does not imply an operational general-purpose terrain importer or wider consumer coverage.

### E. Perception / Engagement (Basic Version)
- Sensor system: scanning and track memory, accesses `SensorModel`
- Weapons / guidance / damage / EW / data link: basic systems, components, and
  engagement evidence exports exist, suitable for bounded expansion of tactical
  layer training.
- Naval includes bounded runtime and vertical slices beyond the earlier
  pre-fire/tasking/contact hooks. See the [domain maturity matrix](../../domains/status_and_roadmap.md)
  for scope; it does not establish general maritime runtime closure.
- Ground also admits the bounded bare-earth query noted above; the current
  Ground implementation is a limited foundation, not a production Ground
  `WorldBatch`, general sensing, route or complete domain runtime.

## 2) Key Limitations

The simulation uses model- and configuration-dependent fidelity. The
[air runtime owner](../../../src/systems/domains/air/README.md) has aerodynamic
state, force/moment and propulsion systems; shared translational and
[rotational integration](../../../src/systems/physics/rotational_system.h)
are separate. The earlier claim that no explicit aerodynamic state exists
is obsolete. Presence of these systems and specific behavior checks does
not establish a calibrated or generally validated flight model.

The active [logistics owner](../../../src/systems/systems/logistics_system.h)
consumes propulsion readouts for fuel use and maintains mass state;
[owner tests](../../../src/tests/test_propulsion_logistics.cpp) cover a
bounded set of cases. This is not a general logistics realism guarantee.
Default environment simplifications and bounded retained measured terrain
also do not establish full real-world environment fidelity.

## 3) Maintained consumer route and raw-source interface

The maintained no-RL and RL consumers use typed
[RuntimeFacade](../../../src/runtime/facade/README.md) operations. The
[Python binding build modes](../../../src/interfaces/python/README.md)
distinguish raw source/diagnostics from the production wheel. Direct
`ef_py.SimulationKernel.set_action(...)` and
`ef_py.SimulationKernel.set_stick_command(...)` belong to the raw source
binding, not the production wheel or a stable cross-release public API.

For the physical component and runtime implementation inventory, see
[Physics Engine Inventory](physics_engine_inventory.md).
