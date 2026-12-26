# Current Engine Capabilities

Reviewed against the source on 2026-12-24.

Echelon Forge has a simulation kernel based on **ECS (flecs)**. Air/execution is
the most mature domain; the [domain maturity matrix](../../domains/status_and_roadmap.md)
lists what each domain supports.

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
  There is no general terrain importer.

### E. Perception / Engagement (Basic Version)
- Sensor system: scanning and track memory, accesses `SensorModel`
- Weapons / guidance / damage / EW / data link: basic systems, components, and
  engagement evidence exports exist, suitable for bounded expansion of tactical
  layer training.
- Naval has several working vertical slices but no complete maritime runtime.
- Ground is an early foundation: it has no production `WorldBatch`, general
  sensing or routing.

## 2) Key Limitations

- The [air runtime](../../../src/systems/domains/air/README.md) models aerodynamic
  state, forces, moments and propulsion, with separate translational and
  [rotational integration](../../../src/systems/physics/rotational_system.h). It
  has not been validated against real aircraft.
- [Logistics](../../../src/systems/systems/logistics_system.h) derives fuel use from
  propulsion readouts and updates mass; [tests](../../../src/tests/test_propulsion_logistics.cpp)
  cover selected cases only.
- The default environment is simplified, and measured terrain covers only the
  retained fixtures.

## 3) Maintained consumer route and raw-source interface

Consumers, with or without RL, go through the typed
[RuntimeFacade](../../../src/runtime/facade/README.md).
`ef_py.SimulationKernel.set_action(...)` and `set_stick_command(...)` exist only in
source builds, not in the production wheel; see the
[binding build modes](../../../src/interfaces/python/README.md).

For the physical component and runtime implementation inventory, see
[Physics Engine Inventory](physics_engine_inventory.md).
