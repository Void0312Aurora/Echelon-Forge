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
  accumulated forces and mass using a frozen-force kick-drift-kick update.
- The same acceleration is used in both half-kicks. It is exact for constant
  acceleration, not a general Velocity-Verlet method or a second-order,
  symplecticity or energy-bound guarantee for state-dependent forces, damping
  and contact. This is the integrator registered by `SimulationKernel`; the
  source contract does not establish a universal drift improvement.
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

## 8) Actual Dynamics adopter contract crosswalk

This maintained inventory maps #545 W-T05/W-T06/W-T11 and M1–M7 onto the actual
adopter population. It is descriptive, not a new common Dynamics runtime,
descriptor/permission schema or claim that every owner has completed the same
admission/publication protocol. Test links name maintained evidence entrypoints,
not a claim that every linked test was run for this documentation change.

### Identity, selection and authority

- Native selection starts at the engine-owned
  [registration rows](../../../src/core/engine/system_contribution_registry_rows.inc)
  and [closed contribution graph](../../../src/core/engine/system_contribution_registry.cpp).
  Contribution/factory/profile identities select implementation and binding
  prerequisites; they do not certify numerical equivalence of different laws.
  The entity's typed component/configuration and selected service refs supply
  the actual binding, inside one live World incarnation.
- [Stage manifests](../../../src/runtime/contracts/stage_node_manifest_registry.h)
  are selected packet/shard/clock declarations, with clock domains explicitly
  advisory. They are not a full typed State-reference or permission inventory for
  every system below and do not schedule arbitrary clocks. Default registration
  order and optional semantic causal phases are distinct selected policies.
- [Policy admission](../../../python/tasking_contracts/policy.py) owns compatible
  observed fields, action projection and current authorization; a native
  [Mechanism authoring declaration](../../../python/mechanisms/ports.py) owns no
  action grant. Host invocation, native observation, model output, domain command
  admission and final physical write remain separate operations.

### Process / configuration / binding / persistence / outcome

The native rows below cover all default contribution groups plus kernel
pre-tick and reference-profile additions. Query, export and Python decision
owners are separate actual consumers rather than fictitious ECS registrations.

| Actual process and implementation | Configuration/binding and typed input → output | Persistent future-affecting state versus disposable work | Time, publication/failure boundary and concrete evidence |
| --- | --- | --- | --- |
| Command delivery, action mapping and lag: [CommandLink](../../../src/systems/systems/command_link_system.h), [operation bridge](../../../src/systems/core/operation_system.h) | Selected link/QoS, pending typed command and action scales → `MissionCommandControlState` plus explicit legacy mirrors. This is command ingress, not permission inferred from a queued label. | Pending queue/delivery time, active/lagged command and target state affect future steps; local calculations do not. | Fixed native invocation with delivery timestamps and lag intervals. A rejected link need not undo earlier ingress. [Timestep contracts](../../../src/tests/test_timestep_contract.cpp), [native World codec](../../../src/tests/test_native_world_state_codec.cpp). |
| Air control and realized actuator: [FlightControl](../../../src/systems/domains/air/control_system.h), [actuator](../../../src/systems/domains/air/actuator_system.h) | `ControlModelRef`, selected `FlightModel`/`AeroTuning`, typed pilot/mission input and damage → control/surface command and realized positions. Requested input is not realized deflection. | Controller filters/integrators and actual surface positions persist; scratch arithmetic does not. A source service pointer is not a portable implementation closure. | Accepted integration interval; documented direct-system fallback is not a second kernel clock. In-place owner updates, not ship-style population atomicity. [Damage coupling](../../../src/tests/test_control_surface_damage_coupling.cpp), [Air private continuation](../../../tests/runtime/tasking/test_air_policy_continuation.py). |
| Air state, propulsion and force contributors: [AeroState/Aerodynamics](../../../src/systems/domains/air/README.md), [force](../../../src/systems/physics/force_system.h), [clear](../../../src/systems/physics/force_clear_system.h) | Atmosphere, pose/velocity, mass, thrust, tuning and damage → `AeroState`, `Propulsion` and world-force/body-torque accumulation. Clearing precedes domain-compatible addition; a force sum is not a generic State merge. | Spool, stall/AoA memory and fuel-dependent state affect future execution. `AeroState` is not wholly disposable merely because some fields are recalculated. Force workspace is regenerated by the active pipeline. | Fixed selected stage order, no iterative force solve implied. Contributors may already have written before a later failure. [Aero/guidance calculations](../../../src/tests/test_aero_physics_common.cpp), [propulsion/logistics](../../../src/tests/test_propulsion_logistics.cpp), [force tests](../../../src/tests/test_force_system.cpp). |
| Shared physical integration/contact/navigation: [translation](../../../src/systems/physics/leapfrog_system.h), [rotation](../../../src/systems/physics/rotational_system.h), [contact](../../../src/systems/physics/ground_contact_system.h), [navigation](../../../src/systems/systems/navigation_system.h) | Force/torque, mass/inertia, current kinematics, gear and Environment queries → the existing physical pose/velocity/navigation fields. Integrator participation and contact constraints are owner-defined, not interchangeable laws. | Pose/linear/angular velocity and applicable contact/control history persist; current force/projection work is not independent truth. | Frozen-force translation limitations above; diagonal-inertia/bounded rotational approximation and contact solver have separate assumptions. No whole-step rollback. [Contact solver](../../../src/tests/test_ground_contact_solver.cpp), [navigation](../../../src/tests/test_navigation_system.cpp), [timestep](../../../src/tests/test_timestep_contract.cpp). |
| Surface ship: [ShipMotion](../../../src/systems/domains/naval/README.md#surface-ship-publication-boundary) | `ShipPlatform`, prior physical population, typed naval/pilot input, damage and maritime service → scalar pose/velocity/angular publication; selected Nomoto/resistance/station law. | Published physical/configuration state persists; candidates are invocation-local. Healthy execution has no hidden solver history; a fault latch persists until proper reset. | All selected ships prepare/validate before sole scalar publication; child faults publish no ship in that invocation, but not whole-step rollback. [Publication/branch tests](../../../src/tests/test_ship_motion_publication.cpp), [maneuvering](../../../src/tests/test_ship_maneuvering.cpp). |
| Submarine: [SubmarineMotion](../../../src/systems/domains/naval/submarine_motion_system.cpp) | `SubmarinePlatform`, typed intent/damage and optional explicit `SubmarineBathymetryPolicy` → bounded speed/heading/depth and policy status. Matching frame/datum/source/full-segment coverage is required for the opt-in depth constraint. | Current kinematics, selected policy and reported constraint state persist; private population/query candidates are disposable. Callback health is not serialized solver state. | Native entity interval; all submarines prepare before physical/diagnostic publication. Child faults latch without partial owner publication; ordinary unknown/invalid-policy/trajectory statuses remain conservative outcomes. Kernel retry/reset/transfer fences are owner-specific, not whole-step ship/submarine atomicity or seabed collision. [Behavior and lifecycle evidence](../../../src/tests/test_submarine_bathymetry.cpp). |
| Ground movement/endurance: [movement](../../../src/systems/domains/ground/movement_system.h), [endurance](../../../src/systems/domains/ground/endurance_system.h) | Typed static task/stance/capability, damage, Environment surface/slope/transition and optional endurance profile → bounded anchor movement/velocity, work sample and stamina. | Pose, stamina/recovery and commands persist; current work sample bridges movement to endurance commit. It is not a new world scheduler. | Existing prepare → movement → commit order; unavailable movement evidence stops the selected primitive. No all-Ground population transaction or calibrated physiology claim. [Movement](../../../src/tests/test_ground_movement.cpp), [terrain boundaries](../../../src/tests/test_environment_raster_boundary.cpp). |
| Sensing/acoustics, fusion and data link: [sensor](../../../src/systems/systems/sensor_system.h), [sonar](../../../src/systems/systems/sonar_system.h), [track owner](../../../src/systems/systems/track_manager_system.cpp), [data link](../../../src/systems/systems/data_link_system.cpp) | Selected sensor/acoustic service, actual mounted/inline sensor config, positions, detections and messages → contacts, tracks and transport facts; information is not physical target truth. | Scan times, memory, track/filter history, messages and relevant RNG affect future output. Query-local collections are disposable; track state is not a cache that may simply be dropped. | Native invocation and selected scan periods/timestamps differ. A held scan does not pause physical integration. Per-owner in-place updates, not a universal atomic snapshot. [Scan boundaries](../../../src/tests/test_sensor_scan_boundaries.cpp), [tracks](../../../src/tests/test_track_manager_system.cpp), [data link](../../../src/tests/test_data_link_c2_ew.cpp). |
| Release/guidance/effects/damage: [guidance](../../../src/systems/combat/guidance_system.h), [combat owner](../../../src/systems/combat/README.md), [naval release](../../../src/systems/domains/naval/naval_mission_weapon_release_system.h) | Typed command/target/store state and selected release/guidance/effects service → launch/missile/damage/consequence state. Request, admitted release, effect event and final damage are distinct. | Stores, cooldown, missile/seeker history, damage and RNG persist; derived event projection is not an action grant. | Event/engagement time and per-step updates coexist. Existing owner failure outcomes do not prove cross-stage rollback. [Effects](../../../src/tests/test_default_effects_model.cpp), [fuze](../../../src/tests/test_fuze_stage.cpp), [damage](../../../src/tests/test_naval_damage_response.cpp), [Ground LOS gate](../../../src/tests/test_ground_direct_fire_line_of_sight.cpp). |
| EW, kernel warning reset/update, instruments: [EW](../../../src/systems/systems/ew_system.h), [kernel pre-tick owner](../../../src/core/engine/system_contribution_registry.cpp), [instrument](../../../src/systems/physics/instrument_system.h) | Current commands, jammer/countermeasure budgets, emitters/missiles and native physical state → emissions/decoys/warnings and diagnostic readouts. Pre-tick clearing has explicit later producers. | Budgets/release timestamps and physical decoys persist; warning collections/readout projections have their selected producer/lifetime, not generic portability. | Native stage and emission/cooldown clocks are distinct; display observation grants no emitter/release right. [EW contracts](../../../src/tests/test_air_ew_rf_contract.cpp), [decoys](../../../src/tests/test_air_ew_decoy.cpp), [ESM](../../../src/tests/test_air_ew_esm.cpp). |
| Logistics and embarked aviation: [fuel/mass/resupply](../../../src/systems/systems/logistics_system.h), [naval logistics](../../../src/systems/domains/naval/naval_logistics_system.h), [embarked operations](../../../src/systems/domains/naval/embarked_air_ops_system.h) | Actual propulsion readout, fuel/stores/service connection and token host/helo/intent → consumption/mass/refuelling, sortie and relay state. Fuel authority does not overwrite throttle intent. | Fuel, service links, tokens, sortie clocks and stores persist; base discovery/query workspace does not. | Fixed invocation plus authored recovery/service durations. Token aviation is not full aircraft fidelity; no multi-owner resupply/World transaction. [Propulsion/logistics](../../../src/tests/test_propulsion_logistics.cpp), [embarked operations](../../../src/tests/test_embarked_air_ops_system.cpp). |
| Admitted room thermal/drag reference: [reference stages](../../../src/systems/physics/reference_physics_systems.cpp) | Closed graph/model/parameters and Environment sample → typed candidate → one `EFReferencePublish`. | Temperature/motion/publication interval and delayed feedback persist; sample/algebra/candidate workspace does not. Cadence alone does not imply statefulness. | Fixed step and explicit delayed feedback. Validate all intended candidates before terminal write; rejected work publishes none in this boundary, not generic step rollback. [Execution](../../../src/tests/test_reference_physics_execution.cpp), [admission](../../../src/tests/test_reference_physics_admission.cpp). |
| Environment elevation/LOS and observation publication: [Environment](../../../src/models/environment/README.md), [facade](../../../src/runtime/facade/README.md) | Exact selected terrain/settings/current owner or ordered observation selection → scalar/read-only values and owner-issued publication facts. | Terrain/settings and future-relevant native state persist; recursive min/max index is disposable, layout-compatible and receiver-rebuilt. Historical publication is not current access. | Setup/query/export cadence is independent of integration and sensor cadence. Exact selected paired native branch is supported; alternate rasters/overlays and unsupported components still fail. [Terrain transactions](../../../src/tests/test_environment_fixture_transactions.cpp), [snapshot owner](../../../src/tests/test_native_snapshot_expectation.cpp). |
| Policy/Agent/Joint decisions: [decision runtime](../../../python/tasking_contracts/common/decision_runtime.py), [Joint consumer](../../../python/tasking_contracts/joint/runtime.py), [Policy contract](../../../python/tasking_contracts/policy.py) | Registry/model definition versus admitted descriptor/field/action compatibility versus actual agent assignment/current grant; typed observation → proposal → current domain authorization. | Private controller, decision clocks/held output, queue/inbox/RNG and selected accepted task persist; current callback/grant/member handles do not transfer. | Decision period/forced decision and native step differ; held output is reauthorized, not automatically current. Selected Air/built-in Joint receivers reconstruct independently; arbitrary models/resources remain unsupported. [Cross-domain cadence](../../../tests/runtime/tasking/test_decision_runtime_cross_domain.py), [Air/Joint continuation](../../../tests/runtime/tasking/test_air_joint_continuation.py). |

### M1–M7: compatibility evidence and still-open outcomes

Current owner deltas to the grouped rows above:

- [Reference publication](../../../src/systems/physics/README.md#ordinary-room-publication-and-timing)
  checks sampled thermal/motion model/binding, committed values, projection and
  actual native window at dependent stages and publication. Duplicate timestamp
  publication and competing motion contributions latch failure; no candidate is
  committed, but trusted foreign writes are not undone. The unchanged closed v1
  graph separates numerical units, workspace and delayed committed feedback in
  its existing clock policy. Its qualification projection checks the exact native
  clock, read snapshot, commit and projection policies; qualification still grants
  no execution. Reference state transfer remains unadmitted.
- [Admitted DecisionRuntime](../../decisions/policy_observation_action_contract_adr.md#admitted-scheduler-lifecycle-and-persistent-state-boundary)
  checks Policy identity/declared cadence and rejects same-owner step reentry.
  Static input rejection precedes owner entry; failure after opaque owner entry
  means no published decision but unknown private effects, so the entry assignment
  and held cache retire until reset. A completed callback-time new reset survives.
  Native physical time continues during ordinary held polls; cache hits neither
  imply fresh action rights nor pause physics. These are owner-local outcomes,
  not a universal none/partial/complete/unknown transaction API.

- [ComputeAeroState](../../../src/systems/domains/air/aero_state_system.cpp) now
  snapshots the complete matched population, samples privately, validates finite
  consumed values before clipping and rechecks source/target closure before one
  scalar AeroState publication. Late atmosphere faults publish none of its
  candidates; kernel retry/transfer/direct/trace fences and episode reset are
  explicit. This does **not** extend to Propulsion/ComputeAerodynamics/force sums
  or whole-step rollback. Existing low-speed angle history stays in AeroState and
  the original codec; [publication/lifecycle/future tests](../../../src/tests/test_aero_state_publication.cpp)
  distinguish disposable candidates from persistent state.
- [Joint resource/state continuation](../../decisions/policy_observation_action_contract_adr.md#explicit-joint-resource-and-state-owner-continuation)
  is no longer built-in-only: an explicitly selected non-built-in same-contract
  resource/model owner is independently re-admitted and restored with exact
  descriptor/body pins, immutable state and fresh held-output rights. The actual
  native/Air consumer forwards those choices. Undeclared external model state,
  broader task/embodiment/trainer closure and generic codecs remain unsupported.
- [ComputePropulsion](../../../src/systems/domains/air/README.md#propulsion-publication-and-lifetime)
  now prepares every matched engine before the final scalar publication, preserving
  the existing spool/AB/damage/fuel law. Provider exceptions and consumed-input
  changes latch failure without publishing candidates; native retry/transfer/
  direct/trace/reset share that boundary. Existing Propulsion history remains in
  the native codec; private candidates do not. This is independent of fuel-owner
  publication, force accumulation and the remaining Air/sensor/damage paths.
- [ComputeForces](../../../src/systems/physics/README.md#gravitythrust-contribution-publication)
  prepares its gravity/thrust additive results for all matched bodies before scalar
  publication. Invalid mass still skips; missing control still retains gravity.
  Invalid consumed thrust/orientation, prior force or candidate overflow latches
  failure without publishing any of this contributor's candidates. No external
  callback or transferable solver is added. ClearForces and aerodynamic/contact
  contributors remain separate; this is not a complete force-sum transaction.
- [ComputeAerodynamics](../../../src/systems/domains/air/README.md#aerodynamic-effects-publication-and-lifetime)
  privately prepares the complete matched force/coefficient/stall-history population,
  rechecks actual provider/optional wind/elevation source and consumed inputs, then
  publishes scalar results. It retains the existing law, low-pressure/invalid-area
  skips and optional stall history. Late faults, invalid input or changed sources
  latch without partial candidates; native lifetime/reset uses the same fence.
  This does not make earlier force contributors or later contact one transaction.
- [SensorSystem](../../../src/systems/systems/README.md#sensor-scan-publication)
  prepares the complete matched inline/mounted scan-clock and ContactList population
  before a no-allocation scalar/vector-swap publication. Cadence, memory and merge
  precedence are retained; callback faults, nonfinite consumed values or stale
  local inputs/targets latch failure and share native retry/transfer/reset fences.
  Existing native component history continues into an independent receiver.
  Arbitrary model state, environment/target inputs and RWR/ESM model side effects
  are outside that transaction; sonar, fusion, contact physics and damage remain
  separate. Manual SensorSystem exact-trace admission is unchanged.

| Original objective | Actual compatible choice / evidence | Remaining obligation (not cancelled by an unselected algorithm) |
| --- | --- | --- |
| M1 conversion, projection, aggregation, reconstruction | Celsius/Kelvin source-preserving readout, exact raster storage permutation, lossy min/max summary with original-cell fallback; [source/currentness contracts](../../../docs/reference/architecture/composition_migration.md#actual-state-permissions-commit-and-cache-inventory). | No inverse from an aggregate, arbitrary resampling/datum conversion or general reconstruction/error-budget API. Other selected owner conversions need explicit input/output semantics and validity. |
| M2 logical process versus implementation | Contribution/profile/factory identities and actual model refs/configuration above; Policy model ID versus admitted binding versus actual instance. | Matching ports or model labels do not establish equivalent trajectories. Replacement requires owner-specific compatibility/evidence, not a new global executor. |
| M3 independent resolution dimensions | Exact row/column layout leaves cell resolution fixed; LOS summary changes work, not sampling; sensor periods, Policy cadence, native fixed step and export cadence remain separate. | General spatial coarsening, uneven integration rates, adaptive coupling and cross-level boundary/error contracts remain unimplemented. No camera-driven physical resolution. |
| M4 authority/lifecycle/continuation | Room/ShipMotion final publisher, actual scoped terrain/station writers and selected native/Policy/Joint receivers retain their own boundaries. | No universal atomic multi-owner commit, arbitrary mixed-fidelity switch or transfer of live authority. Broader model/resource/task combinations need complete receiver closure. |
| M5 applicability and validity | Frozen-force/diagonal-inertia/proxy limits, explicit bathymetry/LOS metadata and source checks; bounded calculations and failure tests above. [Fidelity admission](../../../src/runtime/contracts/fidelity_profile_contracts.h) rejects unsupported adaptive/learned/approximate/backend requests. | Numerical parity is not physical calibration. Domain parameter provenance, stability/convergence/error envelopes and experimental validation remain owner-specific work; profile labels alone do not satisfy them. |
| M6 ownership and external consumers | Scenario/Content compile inputs, Dynamics consumes typed services/state, Experiment captures exact inputs, Native executes, Kernel supplies generic composition; existing facade/SDK clients consume rather than redefine these owners. | No shared store, new numerical scheduler or #636 dependency is inferred. Missing compatible consumer paths must be implemented at their actual owner, not deferred solely for a new external request. |
| M7 simulation versus information/rendering/rights | Sensor belief/Policy fields, [visual projection](../../../src/systems/visual/visual_system.h), presentation assets and physical truth remain separate. | Presentation LOD/visibility/zoom does not grant observed fields, action rights or change physical fidelity. No generic render-to-physics switching is implemented. |

This crosswalk exposes rather than closes missing all-owner typed State-reference,
read/decision/commit, outcome and validity adoption. In particular, reference and
ShipMotion/SubmarineMotion, ComputeAeroState, ComputePropulsion, ComputeForces or
ComputeAerodynamics or SensorSystem clock/contact atomicity must not be attributed
to model RWR/ESM effects or the remaining in-place sonar, fusion, contact or damage paths.
Preserve supported compatibility before replacing any of those
owners; future implementation and evidence must update the corresponding row.
