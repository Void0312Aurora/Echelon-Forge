// Engine-owned registration rows. Expanded by the native registrar and projected
// into the packaged Python structural metadata; this is not an execution API.
#define EF_DEFAULT_COMPONENT_CONTRIBUTIONS(X)                                                      \
    X(Transform, "Transform", "flecs.component.transform")                                         \
    X(Velocity, "Velocity", "flecs.component.velocity")                                            \
    X(Alliance, "Alliance", "flecs.component.alliance")                                            \
    X(KeyEntity, "KeyEntity", "flecs.component.key_entity")                                        \
    X(StableEntitySerial, "StableEntitySerial", "flecs.component.stable_entity_serial")            \
    X(StableIdentityState, "StableIdentityState", "flecs.component.stable_identity_state")         \
    X(MovementCommand, "MovementCommand", "flecs.component.movement_command")                      \
    X(MissionCommandControlState, "MissionCommandControlState",                                    \
      "flecs.component.mission_command_control_state")                                             \
    X(PilotAction, "PilotAction", "flecs.component.pilot_action")                                  \
    X(MissionCommand, "MissionCommand", "flecs.component.mission_command")                         \
    X(NavalCommandIntent, "NavalCommandIntent", "flecs.component.naval_command_intent")            \
    X(TaskOrder, "TaskOrder", "flecs.component.task_order")                                        \
    X(LeaderIntent, "LeaderIntent", "flecs.component.leader_intent")                               \
    X(PendingMissionCommand, "PendingMissionCommand", "flecs.component.pending_mission_command")   \
    X(MissionCommandPendingQueue, "MissionCommandPendingQueue",                                    \
      "flecs.component.mission_command_pending_queue")                                             \
    X(ActionCommand, "ActionCommand", "flecs.component.action_command")                            \
    X(ActionSpaceConfig, "ActionSpaceConfig", "flecs.component.action_space_config")               \
    X(CommandLag, "CommandLag", "flecs.component.command_lag")                                     \
    X(LaggedCommand, "LaggedCommand", "flecs.component.lagged_command")                            \
    X(CommandLink, "CommandLink", "flecs.component.command_link")                                  \
    X(PendingMovementCommand, "PendingMovementCommand",                                            \
      "flecs.component.pending_movement_command")                                                  \
    X(PendingActionCommand, "PendingActionCommand", "flecs.component.pending_action_command")      \
    X(LandingGear, "LandingGear", "flecs.component.landing_gear")                                  \
    X(Health, "Health", "flecs.component.health")                                                  \
    X(Mass, "Mass", "flecs.component.mass")                                                        \
    X(MassProperties, "MassProperties", "flecs.component.mass_properties")                         \
    X(ShipPlatform, "ShipPlatform", "flecs.component.ship_platform")                               \
    X(SubmarinePlatform, "SubmarinePlatform", "flecs.component.submarine_platform")                \
    X(SubmarineBathymetryPolicy, "SubmarineBathymetryPolicy",                                      \
      "flecs.component.submarine_bathymetry_policy")                                               \
    X(Propulsion, "Propulsion", "flecs.component.propulsion")                                      \
    X(AeroTuning, "AeroTuning", "flecs.component.aero_tuning")                                     \
    X(EngineTuning, "EngineTuning", "flecs.component.engine_tuning")                               \
    X(StallState, "StallState", "flecs.component.stall_state")                                     \
    X(ForceAccumulator, "ForceAccumulator", "flecs.component.force_accumulator")                   \
    X(AeroState, "AeroState", "flecs.component.aero_state")                                        \
    X(ControlLawState, "ControlLawState", "flecs.component.control_law_state")                     \
    X(ControlSurfaceState, "ControlSurfaceState", "flecs.component.control_surface_state")         \
    X(Inertia, "Inertia", "flecs.component.inertia")                                               \
    X(AngularVelocity, "AngularVelocity", "flecs.component.angular_velocity")                      \
    X(GroundState, "GroundState", "flecs.component.ground_state")                                  \
    X(GroundInfantryCapability, "GroundInfantryCapability",                                        \
      "flecs.component.ground_infantry_capability")                                                \
    X(GearState, "GearState", "flecs.component.gear_state")                                        \
    X(Missile, "Missile", "flecs.component.missile")                                               \
    X(Munition, "Munition", "flecs.component.munition")                                            \
    X(Ammo, "Ammo", "flecs.component.ammo")                                                        \
    X(WeaponCooldown, "WeaponCooldown", "flecs.component.weapon_cooldown")                         \
    X(PilotWeaponReleaseState, "PilotWeaponReleaseState",                                          \
      "flecs.component.pilot_weapon_release_state")                                                \
    X(NavalWeaponSystem, "NavalWeaponSystem", "flecs.component.naval_weapon_system")               \
    X(GroundWeaponState, "GroundWeaponState", "flecs.component.ground_weapon_state")               \
    X(Jammer, "Jammer", "flecs.component.jammer")                                                  \
    X(Countermeasures, "Countermeasures", "flecs.component.countermeasures")                       \
    X(Decoy, "Decoy", "flecs.component.decoy")                                                     \
    X(RWR, "RWR", "flecs.component.rwr")                                                           \
    X(ESMReceiver, "ESMReceiver", "flecs.component.esmreceiver")                                   \
    X(RCSProfile, "RCSProfile", "flecs.component.rcsprofile")                                      \
    X(Lifetime, "Lifetime", "flecs.component.lifetime")                                            \
    X(FuelSystem, "FuelSystem", "flecs.component.fuel_system")                                     \
    X(Loadout, "Loadout", "flecs.component.loadout")                                               \
    X(LogisticsNode, "LogisticsNode", "flecs.component.logistics_node")                            \
    X(NavalStores, "NavalStores", "flecs.component.naval_stores")                                  \
    X(ResupplyState, "ResupplyState", "flecs.component.resupply_state")                            \
    X(Sensor, "Sensor", "flecs.component.sensor")                                                  \
    X(MountedSensors, "MountedSensors", "flecs.component.mounted_sensors")                         \
    X(Sonar, "Sonar", "flecs.component.sonar")                                                     \
    X(MountedSonars, "MountedSonars", "flecs.component.mounted_sonars")                            \
    X(ContactList, "ContactList", "flecs.component.contact_list")                                  \
    X(FlightModel, "FlightModel", "flecs.component.flight_model")                                  \
    X(Score, "Score", "flecs.component.score")                                                     \
    X(DataLink, "DataLink", "flecs.component.data_link")                                           \
    X(CommQueue, "CommQueue", "flecs.component.comm_queue")                                        \
    X(PilotReport, "PilotReport", "flecs.component.pilot_report")                                  \
    X(InstrumentState, "InstrumentState", "flecs.component.instrument_state")                      \
    X(EGI, "EGI", "flecs.component.egi")                                                           \
    X(TrackDatabase, "TrackDatabase", "flecs.component.track_database")                            \
    X(EmbarkedAirOps, "EmbarkedAirOps", "flecs.component.embarked_air_ops")                        \
    X(HitboxConfig, "HitboxConfig", "flecs.component.hitbox_config")                               \
    X(SystemHealth, "SystemHealth", "flecs.component.system_health")                               \
    X(ComponentDamageState, "ComponentDamageState", "flecs.component.component_damage_state")      \
    X(StructuralBreakupState, "StructuralBreakupState",                                            \
      "flecs.component.structural_breakup_state")                                                  \
    X(PlatformDamageState, "PlatformDamageState", "flecs.component.platform_damage_state")         \
    X(AircraftDamageState, "AircraftDamageState", "flecs.component.aircraft_damage_state")         \
    X(AircraftDamageBaseline, "AircraftDamageBaseline",                                            \
      "flecs.component.aircraft_damage_baseline")                                                  \
    X(GroundPlatformDamageState, "GroundPlatformDamageState",                                      \
      "flecs.component.ground_platform_damage_state")                                              \
    X(GroundInfantryEnduranceProfile, "GroundInfantryEnduranceProfile",                            \
      "flecs.component.ground_infantry_endurance_profile")                                         \
    X(GroundInfantryEnduranceState, "GroundInfantryEnduranceState",                                \
      "flecs.component.ground_infantry_endurance_state")                                           \
    X(GroundInfantryWorkSample, "GroundInfantryWorkSample",                                        \
      "flecs.component.ground_infantry_work_sample")                                               \
    X(EffectsModelRef, "EffectsModelRef", "flecs.component.effects_model_ref")                     \
    X(EngagementEventRecorderRef, "EngagementEventRecorderRef",                                    \
      "flecs.component.engagement_event_recorder_ref")                                             \
    X(SensorModelRef, "SensorModelRef", "flecs.component.sensor_model_ref")                        \
    X(AcousticModelRef, "AcousticModelRef", "flecs.component.acoustic_model_ref")                  \
    X(ControlModelRef, "ControlModelRef", "flecs.component.control_model_ref")                     \
    X(GuidanceModelRef, "GuidanceModelRef", "flecs.component.guidance_model_ref")                  \
    X(EnvironmentModelRef, "EnvironmentModelRef", "flecs.component.environment_model_ref")         \
    X(WeaponReleaseServiceRef, "WeaponReleaseServiceRef",                                          \
      "flecs.component.weapon_release_service_ref")

#define EF_DEFAULT_SYSTEM_CONTRIBUTIONS(X)                                                         \
    X("builtin.system.command_link", "register_command_link_system", "common", "legacy.stage.00",  \
      0, "", register_command_link_system)                                                         \
    X("builtin.system.action_mapping", "register_action_mapping_system", "common",                 \
      "legacy.stage.01", 1, "builtin.system.command_link", register_action_mapping_system)         \
    X("builtin.system.command_lag", "register_command_lag_system", "common", "legacy.stage.02", 2, \
      "builtin.system.action_mapping", register_command_lag_system)                                \
    X("builtin.system.control", "register_control_system", "air", "legacy.stage.03", 3,            \
      "builtin.system.command_lag", register_control_system)                                       \
    X("builtin.system.force_clear", "register_force_clear_system", "air", "legacy.stage.04", 4,    \
      "builtin.system.control", register_force_clear_system)                                       \
    X("builtin.system.aero_state", "register_aero_state_system", "air", "legacy.stage.05", 5,      \
      "builtin.system.force_clear", register_aero_state_system)                                    \
    X("builtin.system.propulsion", "flight_dynamics.register_propulsion_system", "air",            \
      "legacy.stage.06", 6, "builtin.system.aero_state",                                           \
      flight_dynamics::register_propulsion_system)                                                 \
    X("builtin.system.force", "register_force_system", "air", "legacy.stage.07", 7,                \
      "builtin.system.propulsion", register_force_system)                                          \
    X("builtin.system.actuator", "flight_dynamics.register_actuator_system", "air",                \
      "legacy.stage.08", 8, "builtin.system.force", flight_dynamics::register_actuator_system)     \
    X("builtin.system.aerodynamics", "register_aerodynamics_system", "air", "legacy.stage.09", 9,  \
      "builtin.system.actuator", register_aerodynamics_system)                                     \
    X("builtin.system.ground_contact", "register_ground_contact_system", "ground",                 \
      "legacy.stage.10", 10, "builtin.system.aerodynamics", register_ground_contact_system)        \
    X("builtin.system.rotational_integration", "register_rotational_integration_system", "air",    \
      "legacy.stage.11", 11, "builtin.system.ground_contact",                                      \
      register_rotational_integration_system)                                                      \
    X("builtin.system.guidance", "register_guidance_system", "cross_domain", "legacy.stage.12",    \
      12, "builtin.system.rotational_integration", register_guidance_system)                       \
    X("builtin.system.leapfrog_integration", "register_leapfrog_integration_system", "common",     \
      "legacy.stage.13", 13, "builtin.system.guidance", register_leapfrog_integration_system)      \
    X("builtin.system.ship_motion", "register_ship_motion_system", "naval", "legacy.stage.14", 14, \
      "builtin.system.leapfrog_integration", register_ship_motion_system)                          \
    X("builtin.system.submarine_motion", "register_submarine_motion_system", "naval",              \
      "legacy.stage.15", 15, "builtin.system.ship_motion", register_submarine_motion_system)       \
    X("builtin.system.navigation", "register_navigation_system", "common", "legacy.stage.16", 16,  \
      "builtin.system.submarine_motion", register_navigation_system)                               \
    X("builtin.system.sensor", "register_sensor_system", "cross_domain", "legacy.stage.17", 17,    \
      "builtin.system.navigation", register_sensor_system)                                         \
    X("builtin.system.sonar", "register_sonar_system", "naval", "legacy.stage.18", 18,             \
      "builtin.system.sensor", register_sonar_system)                                              \
    X("builtin.system.track_manager", "register_track_manager_system", "common",                   \
      "legacy.stage.19", 19, "builtin.system.sonar", register_track_manager_system)                \
    X("builtin.system.data_link", "register_data_link_system", "common", "legacy.stage.20", 20,    \
      "builtin.system.track_manager", register_data_link_system)                                   \
    X("builtin.system.embarked_air_ops", "register_embarked_air_ops_system", "naval",              \
      "legacy.stage.21", 21, "builtin.system.data_link", register_embarked_air_ops_system)         \
    X("builtin.system.pilot_weapon_release", "register_pilot_weapon_release_system", "air",        \
      "legacy.stage.22", 22, "builtin.system.embarked_air_ops",                                    \
      register_pilot_weapon_release_system)                                                        \
    X("builtin.system.naval_weapon_release", "register_naval_mission_weapon_release_system",       \
      "naval", "legacy.stage.23", 23, "builtin.system.pilot_weapon_release",                       \
      register_naval_mission_weapon_release_system)                                                \
    X("builtin.system.instrument", "register_instrument_system", "common", "legacy.stage.24", 24,  \
      "builtin.system.naval_weapon_release", register_instrument_system)                           \
    X("builtin.system.damage_common", "register_damage_system_common", "common",                   \
      "legacy.stage.25", 25, "builtin.system.instrument", register_damage_system_common)           \
    X("builtin.system.aircraft_damage", "register_aircraft_damage_system", "air",                  \
      "legacy.stage.26", 26, "builtin.system.damage_common", register_aircraft_damage_system)      \
    X("builtin.system.structural_failure", "register_structural_failure_system", "air",            \
      "legacy.stage.27", 27, "builtin.system.aircraft_damage", register_structural_failure_system) \
    X("builtin.system.structural_consequence", "register_structural_consequence_system", "air",    \
      "legacy.stage.28", 28, "builtin.system.structural_failure",                                  \
      register_structural_consequence_system)                                                      \
    X("builtin.system.naval_damage", "register_naval_damage_system", "naval", "legacy.stage.29",   \
      29, "builtin.system.structural_consequence", register_naval_damage_system)                   \
    X("builtin.system.ground_damage", "register_ground_damage_system", "ground",                   \
      "legacy.stage.30", 30, "builtin.system.naval_damage", register_ground_damage_system)         \
    X("builtin.system.ew", "register_ew_system", "cross_domain", "legacy.stage.31", 31,            \
      "builtin.system.ground_damage", register_ew_system)                                          \
    X("builtin.system.logistics", "register_logistics_system", "common", "legacy.stage.32", 32,    \
      "builtin.system.ew", register_logistics_system)                                              \
    X("builtin.system.naval_logistics", "register_naval_logistics_system", "naval",                \
      "legacy.stage.33", 33, "builtin.system.logistics", register_naval_logistics_system)          \
    X("builtin.system.ground_infantry_endurance_prepare",                                          \
      "register_ground_infantry_endurance_prepare_system", "ground", "legacy.stage.34", 34,        \
      "builtin.system.naval_logistics", register_ground_infantry_endurance_prepare_system)         \
    X("builtin.system.ground_infantry_movement", "register_ground_infantry_movement_system",       \
      "ground", "legacy.stage.35", 35, "builtin.system.ground_infantry_endurance_prepare",         \
      register_ground_infantry_movement_system)                                                    \
    X("builtin.system.ground_infantry_endurance_commit",                                           \
      "register_ground_infantry_endurance_commit_system", "ground", "legacy.stage.36", 36,         \
      "builtin.system.ground_infantry_movement", register_ground_infantry_endurance_commit_system)

#define EF_KERNEL_SYSTEM_CONTRIBUTIONS(X)                                                          \
    X("builtin.kernel.system.rwr_reset", "kernel.pre_update.00", 0, register_rwr_reset_system)     \
    X("builtin.kernel.system.esm_reset", "kernel.pre_update.01", 1, register_esm_reset_system)     \
    X("builtin.kernel.system.maws_update", "kernel.pre_update.02", 2, register_maws_update_system)

#define EF_REFERENCE_COMPONENT_CONTRIBUTIONS(X)                                                     \
    X(reference::ThermalModel, "ReferenceThermalModel",                                            \
      "flecs.component.reference_physics.thermal_model")                                           \
    X(reference::ThermalState, "ReferenceThermalState",                                            \
      "flecs.component.reference_physics.thermal_state")                                           \
    X(reference::ThermalWorkspace, "ReferenceThermalWorkspace",                                    \
      "flecs.component.reference_physics.thermal_workspace")                                       \
    X(reference::MotionModel, "ReferenceMotionModel",                                              \
      "flecs.component.reference_physics.motion_model")                                            \
    X(reference::MotionState, "ReferenceMotionState",                                              \
      "flecs.component.reference_physics.motion_state")                                            \
    X(reference::MotionWorkspace, "ReferenceMotionWorkspace",                                      \
      "flecs.component.reference_physics.motion_workspace")                                        \
    X(reference::FailureState, "ReferenceFailureState",                                            \
      "flecs.component.reference_physics.failure_state")

#define EF_REFERENCE_SYSTEM_CONTRIBUTIONS(X)                                                        \
    X("builtin.system.reference.sample_environment", "register_sample_environment", "common",      \
      "reference.stage.00", 37, "builtin.system.ground_infantry_endurance_commit",                 \
      reference::register_sample_environment)                                                      \
    X("builtin.system.reference.thermal_flow", "register_thermal_flow", "common",                  \
      "reference.stage.01", 38, "builtin.system.reference.sample_environment",                     \
      reference::register_thermal_flow)                                                            \
    X("builtin.system.reference.thermal_integrate", "register_thermal_integrate", "common",        \
      "reference.stage.02", 39, "builtin.system.reference.thermal_flow",                           \
      reference::register_thermal_integrate)                                                       \
    X("builtin.system.reference.motion_force", "register_motion_force", "common",                  \
      "reference.stage.03", 40, "builtin.system.reference.thermal_integrate",                      \
      reference::register_motion_force)                                                            \
    X("builtin.system.reference.motion_integrate", "register_motion_integrate", "common",          \
      "reference.stage.04", 41, "builtin.system.reference.motion_force",                           \
      reference::register_motion_integrate)                                                        \
    X("builtin.system.reference.publish", "register_publish", "common", "reference.stage.05", 42,  \
      "builtin.system.reference.motion_integrate", reference::register_publish)
