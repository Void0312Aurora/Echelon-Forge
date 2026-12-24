# Physics Engine Inventory (Implemented)

> Goal: Identify implemented physics/flight dynamics foundations and their
> owning code entry points. The source corrections to control, fuel and
> interface descriptions below were reviewed on
> [main@94dd716](https://github.com/Void0312Aurora/Echelon-Forge/tree/94dd7161944e4fb8db97bee4327f31d643148d95)
> (2026-12-24). This is an implementation inventory, not a new runtime or
> fidelity qualification receipt.

---

## 1) Simulation Loop & Pipeline (ECS)

### 1.1 SimulationKernel: Register Components, Systems, and Update Order

- `SimulationKernel::step()` executes `ecs.progress(dt)` with a fixed timestep `dt`.
- The actively registered flight-dynamics pipeline now follows the current
  runtime order:
  `CommandLink -> ActionMapping -> CommandLag -> Control -> ForceClear -> AeroState -> Propulsion -> Force -> Aerodynamics -> GroundContact -> RotationalIntegration -> Guidance -> LeapfrogIntegration -> Navigation -> Sensor -> Track/DataLink -> Instruments -> Damage -> EW -> Logistics`
- `MovementSystem` still exists in the repository as a simple legacy
  `Velocity -> Transform` integrator, but it is not registered in the current
  kernel and has been replaced on the active path by the Leapfrog translation
  integrator.

Entry:
- `src/core/engine/simulation_kernel.cpp`

### 1.2 Motion Integration: Leapfrog Mainline + Legacy MovementSystem

- The current mainline translational integrator is
  `LeapfrogIntegrationSystem`, which advances `Transform` and `Velocity` from
  accumulated forces and mass using a kick-drift-kick style update.
- This active path reduces drift relative to the old direct `Velocity * dt`
  translation and is the integration stage actually registered by
  `SimulationKernel`.
- `MovementSystem` remains available as a legacy/simple integrator that applies
  `Transform += Velocity * dt` and derives heading from horizontal velocity,
  but it is disabled in the active kernel path.

Entry:
- `src/systems/physics/leapfrog_system.h`
- `src/systems/physics/movement_system.h` (legacy, not currently registered)

---

## 2) Physics/Control-Related Components

### 2.1 Basic State

- `Transform {x,y,z, heading,pitch,roll}`: local ENU coordinates + Euler angles
- `Velocity {vx,vy,vz}`: linear velocity (m/s)

Entry:
- `src/components/basic/common.h`

### 2.2 Command Chain (for mapping RL/upper-level commands to control model)

- `ActionCommand`: RL normalized actions (`turn_rate_cmd/accel_cmd/climb_rate_cmd`) + weapon/EW/communication trigger fields
- `ActionSpaceConfig`: maps normalized actions to physical scales and bounds (`max_turn_rate/max_accel/max_climb_rate`, speed/altitude limits)
- `MovementCommand`:
  - Autopilot targets: `target_heading/target_speed/target_altitude`
  - Direct stick override: `use_stick_control + stick_roll/stick_pitch/throttle_cmd/gear_handle`
  - `active`: whether it is effective
- `CommandLag / LaggedCommand`: first-order lag (avoids "instantaneous target changes")
- `CommandLink / Pending*`: command chain delay and packet loss (for "leader/wingman/datalink" scenarios)

Entry:
- `src/components/physics/action.h`
- `src/systems/core/operation_system.h`
- `src/systems/systems/command_link_system.h`

### 2.3 Platform Performance/Envelope

- `FlightModel`: speed envelope and maneuver capability (`max_speed/min_speed/max_turn_rate/max_accel/max_climb_rate/max_g/min_g`)  
  + ground operation parameters: `takeoff_speed/landing_speed/taxi_turn_rate`
- `LandingGear`: runway/off-road capability, rolling resistance, structural limits, retraction status

Entry:
- `src/components/physics/performance.h`

### 2.4 Propulsion/Mass/Logistics (strongly related to energy model)

- `Mass`: `empty/fuel/stores` and `get_total_kg()` (control model can read total weight)
- `Propulsion`: `mil/AB thrust` + state
- `FuelSystem`: fuel quantity, flow rate, AB status (updated by LogisticsSystem)
- `MassProperties`: mirrored empty and total mass readouts,
  `base_drag_index`, `current_drag_index`, and configured reference area,
  span and chord fields. The factory initializes these from admitted content
  (with default fallbacks); their presence does not establish calibrated
  parameter fidelity.

Entry:
- `src/components/physics/dynamics.h`
- `src/components/systems/logistics.h`
- `src/systems/systems/logistics_system.h`

---

## 3) Environment Model (Atmosphere/Terrain/Surface)

### 3.1 Atmosphere (Density/Wind)

- `IEnvironmentModel::get_atmosphere_at(x,y,z)` returns `AtmosphericData`: `air_density/pressure/temperature/wind_velocity/...`

Entry:
- `src/core/interfaces/environment_model.h`
- `src/components/basic/environment_data.h`
- `src/models/environment/default_environment_model.cpp`

### 3.2 Terrain and Surface Types (Runway/Taxiway/Soft Ground/Water)

- `IEnvironmentModel::get_terrain_at(x,y)` returns `TerrainCell`: `SurfaceType + friction_mult + roughness + runway_heading ...`
- Default implementation includes:
  - Regular runway/apron "overlay"
  - Low-resolution grid base map (HardPacked/SoftDirt)

Entry:
- `src/core/interfaces/environment_model.h`
- `src/models/environment/default_environment_model.cpp`

---

## 4) Control Model (ControlModel) and "Physics" Fallback

### 4.1 ControlSystem: Feeds Commands to ControlModel

- The maintained ControlSystem forwards the admitted entity into the
  replaceable control model; the model consumes the current
  PilotAction/MissionCommand control state. Legacy command values alone do
  not establish the active owner contract.

Entry:
- `src/systems/domains/air/control_system.h`

### 4.2 DefaultControlModel: control paths and owning systems

The default control model has manual/stick and autopilot target paths.
The native aerodynamic state, aerodynamic force/moment, propulsion and
shared integration systems own physical evolution; do not describe the
whole runtime as the earlier direct velocity-only control model. An
implementation path is not evidence of general model calibration.

Owners:

- `src/models/domains/air/default_control_model.cpp`
- `src/systems/domains/air/README.md`
- `src/systems/physics/rotational_system.h`
- `src/systems/physics/leapfrog_system.h`

---

## 5) Data Sources (Database)

### 5.1 Aircraft/Engine/Aerodynamic Parameters

- Aircraft units (mass, reference area/drag coefficient, FlightModel envelope, landing gear, etc.):  
  `examples/config/database/aircraft/units/*.json`
- Engine modules (thrust, SFC, etc.):  
  `examples/config/database/aircraft/modules/engines/*.json`

### 5.2 Factory Assembly (JSON to ECS Components)

- `load_unit_definitions_json()` parses JSON into `UnitDefinition`
- `DefaultUnitFactory::spawn()` assembles a `UnitDefinition` into an entity (writes `FlightModel/Mass/Propulsion/FuelSystem/MassProperties/...`)

Entry:
- `src/content/unit_definition_loader.cpp`
- `src/models/core/default_unit_factory.h`

---

## 6) Python / RL Interface Entry Points

### 6.1 Source binding versus maintained consumer route

The raw `SimulationKernel` source binding exposes `set_action`,
`set_stick_command` and `set_command` in
`src/interfaces/python/bindings_core_kernel_maintained.cpp`.
These methods are not the production-wheel API. The maintained non-RL and
RL consumers instead use the typed
[RuntimeFacade](../../../src/runtime/facade/README.md) beneath their
scenario/batch adapters. The
[Python binding boundary](../../../src/interfaces/python/README.md)
defines source, production and diagnostic build modes.

### 6.2 Training Environments (Current Usage)

The current maintained entry points have converged to a universal env and batch runtime, rather than an early per-task
`f16_*_env.py` file:

- `gym_envs/universal_env_parts/`: shared execution-layer observation, action, space, and step-info helpers consumed by the maintained batch runtime (the retired `gym_envs/universal_env.py` compatibility shell has been removed).
- `gym_envs/leader_env.py`: base leader environment with an explicitly supplied execution provider. The maintained RL entry point is `python.rl.runtime.leader_env.LeaderTrainingEnv`.
- `python/rl/runtime/world_batch/vec_env.py`: maintained execution-layer batch rollout entry (`WorldBatchVecEnv`).
- `python/rl/runtime/cooperative_world_batch_vec_env.py`: multi-aircraft cooperative execution rollout entry.

Historical note: Early documentation and experiments used dedicated filenames such as `gym_envs/f16_takeoff_env.py`,
`gym_envs/f16_cruise_waypoint_env.py`, `gym_envs/f16_departure_waypoint_env.py`
and `gym_envs/f16_landing_waypoint_env.py`. These are no longer maintained entry
points in the current repository; if old reports mention them, interpret them as legacy references.

Entry:
- `gym_envs/universal_env_parts/`
- `gym_envs/leader_env.py` (base environment)
- `python/rl/runtime/leader_env.py` (RL provider assembly)
- `python/rl/runtime/world_batch/vec_env.py`
- `python/rl/runtime/cooperative_world_batch_vec_env.py`

---

## 7) Model limitations and evidence

The older description of a stick model without explicit aerodynamic state
and fuel use derived directly from an action value is not current:

- The [air systems owner](../../../src/systems/domains/air/README.md) includes
  aerodynamic state, force/moment and propulsion updates.
- The [logistics owner](../../../src/systems/systems/logistics_system.h)
  derives fuel use from propulsion readouts and updates mass.
- The [aerodynamic calculation](../../../src/tests/test_aero_physics_common.cpp)
  and [propulsion/logistics](../../../src/tests/test_propulsion_logistics.cpp)
  tests identify bounded evidence paths.

Model coverage, parameter provenance, calibrated fidelity and training
generalization remain distinct questions. The existing goal of verifying physical
consistency and model constraints for learning remains; neither these sources nor selected
tests alone establish full real-world fidelity. The
[domain maturity and roadmap](../../domains/status_and_roadmap.md) owns future
domain directions. This revision corrects stale current-behavior claims; it
does not declare completion of earlier fidelity goals.
