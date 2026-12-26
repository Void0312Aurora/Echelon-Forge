# Physics Engine Inventory (Implemented)

> The implemented physics and flight-dynamics parts and where their code lives.
> Reviewed against the source on 2026-12-24.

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
- `MassProperties`: empty and total mass, `base_drag_index`, `current_drag_index`,
  reference area, span and chord, loaded from content with default fallbacks.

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

- ControlSystem passes the entity to a replaceable control model, which reads the
  current PilotAction/MissionCommand state.

Entry:
- `src/systems/domains/air/control_system.h`

### 4.2 DefaultControlModel: control paths and owning systems

The default control model has a stick path and an autopilot-target path. The
aerodynamic, propulsion and integration systems then advance the physical state.

Entry:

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

### 6.1 Source binding and RuntimeFacade

Consumers use the typed [RuntimeFacade](../../../src/runtime/facade/README.md).
`SimulationKernel.set_action`, `set_stick_command` and `set_command`
(`src/interfaces/python/bindings_core_kernel_maintained.cpp`) exist only in source
builds, not in the production wheel; see the
[binding build modes](../../../src/interfaces/python/README.md).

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

## 7) Model limitations

- The [air systems](../../../src/systems/domains/air/README.md) model aerodynamic
  state, forces, moments and propulsion, checked by
  [aerodynamic tests](../../../src/tests/test_aero_physics_common.cpp).
- [Logistics](../../../src/systems/systems/logistics_system.h) derives fuel use from
  propulsion readouts, checked by
  [propulsion and logistics tests](../../../src/tests/test_propulsion_logistics.cpp).
- These tests cover selected cases. They do not validate the flight model against
  real aircraft. Next steps are in the [domain roadmap](../../domains/status_and_roadmap.md).
