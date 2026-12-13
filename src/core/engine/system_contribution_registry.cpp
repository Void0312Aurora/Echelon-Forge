#include "systems/system_contribution_registry.h"

#include "simulation_kernel.h"
#include "state_transfer_component_reflection.h"

#include "components/basic/stable_identity.h"
#include "components/basic/tags.h"
#include "components/combat/health.h"
#include "components/combat/scoring.h"
#include "components/combat/structural_failure.h"
#include "components/combat/common/damage_common.h"
#include "components/combat/common/weapon_common.h"
#include "components/domains/air/combat/damage_air.h"
#include "components/domains/air/combat/weapon_air.h"
#include "components/domains/air/platform/flight_dynamics_tuning.h"
#include "components/domains/ground/ground_capabilities.h"
#include "components/domains/ground/physiology/endurance_ground.h"
#include "components/domains/ground/combat/weapon_ground.h"
#include "components/domains/naval/combat/weapon_naval.h"
#include "components/domains/naval/platform/embarked_air_ops.h"
#include "components/domains/naval/platform/submarine_platform.h"
#include "components/command/command_link_qos.h"
#include "components/command/common/mission_command_control_state.h"
#include "components/physics/control_law.h"
#include "components/physics/dynamics.h"
#include "components/physics/forces.h"
#include "components/physics/instruments.h"
#include "components/physics/performance.h"
#include "components/physics/reference_physics.h"
#include "components/systems/comm.h"
#include "components/systems/data_link.h"
#include "components/systems/ew.h"
#include "components/systems/logistics.h"
#include "components/systems/navigation.h"
#include "components/systems/sonar.h"
#include "components/systems/track_management.h"

#include "systems/combat/damage_system_air.h"
#include "core/interfaces/effects_model.h"
#include "systems/combat/damage_system_common.h"
#include "systems/combat/damage_system_naval.h"
#include "systems/combat/guidance_system.h"
#include "systems/combat/pilot_weapon_release_system.h"
#include "systems/combat/structural_consequence_system.h"
#include "systems/combat/structural_failure_system.h"
#include "systems/core/operation_system.h"
#include "systems/domains/air/aero_state_system.h"
#include "systems/domains/air/actuator_system.h"
#include "systems/domains/air/aerodynamics_system.h"
#include "systems/domains/air/control_system.h"
#include "systems/domains/air/propulsion_system.h"
#include "systems/domains/ground/damage_system_ground.h"
#include "systems/domains/ground/endurance_system.h"
#include "systems/domains/ground/movement_system.h"
#include "systems/domains/naval/embarked_air_ops_system.h"
#include "systems/domains/naval/naval_logistics_system.h"
#include "systems/domains/naval/naval_mission_weapon_release_system.h"
#include "systems/domains/naval/ship_motion_system.h"
#include "systems/domains/naval/submarine_motion_system.h"
#include "systems/physics/force_clear_system.h"
#include "systems/physics/force_system.h"
#include "systems/physics/ground_contact_system.h"
#include "systems/physics/instrument_system.h"
#include "systems/physics/leapfrog_system.h"
#include "systems/physics/rotational_system.h"
#include "systems/physics/reference_physics_systems.h"
#include "systems/systems/command_link_system.h"
#include "systems/systems/data_link_system.h"
#include "systems/systems/ew_system.h"
#include "systems/systems/logistics_system.h"
#include "systems/systems/navigation_system.h"
#include "systems/systems/sensor_system.h"
#include "systems/systems/sonar_system.h"
#include "systems/systems/track_manager_system.h"

#include <algorithm>
#include <cmath>
#include <numbers>
#include <stdexcept>
#include <string>
#include <unordered_set>
#include <vector>

namespace runtime::systems {
namespace {

template <typename T> void register_component(flecs::world &ecs) {
    ecs.component<T>();
}

void register_rwr_reset_system(flecs::world &ecs) {
    // RWR_Reset only clears the per-frame emitter facts.  The launch fact has a
    // single owner (MAWS_Update, kernel.pre_update.02) so the two pre-update
    // stages cannot disagree about which missiles are warned.
    ecs.system<RWR>("RWR_Reset").kind(flecs::PreUpdate).each([](flecs::entity, RWR &rwr) {
        rwr.detected_radar_ids.clear();
        rwr.locking_radar_ids.clear();
        rwr.missile_launch_source_ids.clear();
        rwr.missile_approach_warnings.clear();
        rwr.is_missile_launch = false;
    });
}

void register_maws_update_system(flecs::world &ecs) {
    ecs.system<RWR, const Transform>("MAWS_Update").kind(flecs::PreUpdate).run([](flecs::iter &it) {
        auto missile_query = it.world().query<const Missile, const Transform>();
        struct MissileSnapshot {
            std::uint64_t entity_id;
            Missile missile;
            Transform transform;
        };
        std::vector<MissileSnapshot> missiles;
        missile_query.each(
            [&](flecs::entity missile_entity, const Missile &missile, const Transform &transform) {
                missiles.push_back({missile_entity.id(), missile, transform});
            });

        while (it.next()) {
            auto rwr = it.field<RWR>(0);
            auto owner_transform = it.field<const Transform>(1);
            for (auto i : it) {
                rwr[i].missile_launch_source_ids.clear();
                rwr[i].missile_approach_warnings.clear();
                rwr[i].is_missile_launch = false;
                const uint64_t owner_id = it.entity(i).id();
                for (const auto &snapshot : missiles) {
                    const auto &missile = snapshot.missile;
                    const auto &missile_transform = snapshot.transform;
                    if (!missile.active || missile.target_id != owner_id) {
                        continue;
                    }
                    const double dx = missile_transform.x - owner_transform[i].x;
                    const double dy = missile_transform.y - owner_transform[i].y;
                    const double dz = missile_transform.z - owner_transform[i].z;
                    const double distance_m = std::sqrt(dx * dx + dy * dy + dz * dz);
                    // A missile outside the warning envelope only skips that
                    // missile; it must not end the pass for other owners.
                    if (!std::isfinite(distance_m) || distance_m > 120000.0) {
                        continue;
                    }
                    rwr[i].is_missile_launch = true;
                    const uint64_t source_id =
                        missile.attacker_id != 0 ? missile.attacker_id : snapshot.entity_id;
                    if (std::find(rwr[i].missile_launch_source_ids.begin(),
                                  rwr[i].missile_launch_source_ids.end(),
                                  source_id) == rwr[i].missile_launch_source_ids.end()) {
                        rwr[i].missile_launch_source_ids.push_back(source_id);
                    }
                    // Approach bearing is owner->missile, relative to the
                    // owner's nose in the NAV convention used by RWR rows.
                    const double nav_deg =
                        90.0 - std::atan2(dy, dx) * 180.0 / std::numbers::pi_v<double>;
                    double relative_deg = nav_deg - owner_transform[i].heading;
                    relative_deg = std::remainder(relative_deg, 360.0);
                    rwr[i].missile_approach_warnings.push_back(
                        {source_id, snapshot.entity_id, relative_deg});
                }
            }
        }
    });
}

void register_esm_reset_system(flecs::world &ecs) {
    ecs.system<ESMReceiver>("ESM_Reset")
        .kind(flecs::PreUpdate)
        .each([](flecs::entity entity, ESMReceiver &esm) {
            const auto *info = ecs_get_world_info(entity.world().c_ptr());
            expire_esm_detections(esm, info ? static_cast<double>(info->world_time_total) : 0.0);
        });
}

struct OrderedComponentEntry {
    std::size_t default_order;
    ComponentContribution contribution;
};

#define EF_DOMAIN_COMPONENT(order, type, id, registration)                                         \
    OrderedComponentEntry {                                                                        \
        order, ComponentContribution {                                                             \
            id, registration, &register_component<type>                                            \
        }                                                                                          \
    }

// Declarative per-domain component manifests (#392). Each component is authored
// once in its owning domain manifest; default_order preserves the exact frozen
// DefaultCompatibility registration prefix when composing the joint profile.
const OrderedComponentEntry kCoreComponentEntries[] = {
    EF_DOMAIN_COMPONENT(0, Transform, "Transform", "flecs.component.transform"),
    EF_DOMAIN_COMPONENT(1, Velocity, "Velocity", "flecs.component.velocity"),
    EF_DOMAIN_COMPONENT(2, Alliance, "Alliance", "flecs.component.alliance"),
    EF_DOMAIN_COMPONENT(3, KeyEntity, "KeyEntity", "flecs.component.key_entity"),
    EF_DOMAIN_COMPONENT(4, StableEntitySerial, "StableEntitySerial",
                        "flecs.component.stable_entity_serial"),
    EF_DOMAIN_COMPONENT(5, StableIdentityState, "StableIdentityState",
                        "flecs.component.stable_identity_state"),
    EF_DOMAIN_COMPONENT(6, MovementCommand, "MovementCommand", "flecs.component.movement_command"),
    EF_DOMAIN_COMPONENT(7, MissionCommandControlState, "MissionCommandControlState",
                        "flecs.component.mission_command_control_state"),
    EF_DOMAIN_COMPONENT(8, PilotAction, "PilotAction", "flecs.component.pilot_action"),
    EF_DOMAIN_COMPONENT(9, MissionCommand, "MissionCommand", "flecs.component.mission_command"),
    EF_DOMAIN_COMPONENT(11, TaskOrder, "TaskOrder", "flecs.component.task_order"),
    EF_DOMAIN_COMPONENT(12, LeaderIntent, "LeaderIntent", "flecs.component.leader_intent"),
    EF_DOMAIN_COMPONENT(13, PendingMissionCommand, "PendingMissionCommand",
                        "flecs.component.pending_mission_command"),
    EF_DOMAIN_COMPONENT(14, MissionCommandPendingQueue, "MissionCommandPendingQueue",
                        "flecs.component.mission_command_pending_queue"),
    EF_DOMAIN_COMPONENT(15, ActionCommand, "ActionCommand", "flecs.component.action_command"),
    EF_DOMAIN_COMPONENT(16, ActionSpaceConfig, "ActionSpaceConfig",
                        "flecs.component.action_space_config"),
    EF_DOMAIN_COMPONENT(17, CommandLag, "CommandLag", "flecs.component.command_lag"),
    EF_DOMAIN_COMPONENT(18, LaggedCommand, "LaggedCommand", "flecs.component.lagged_command"),
    EF_DOMAIN_COMPONENT(19, CommandLink, "CommandLink", "flecs.component.command_link"),
    EF_DOMAIN_COMPONENT(20, PendingMovementCommand, "PendingMovementCommand",
                        "flecs.component.pending_movement_command"),
    EF_DOMAIN_COMPONENT(21, PendingActionCommand, "PendingActionCommand",
                        "flecs.component.pending_action_command"),
    EF_DOMAIN_COMPONENT(23, Health, "Health", "flecs.component.health"),
    EF_DOMAIN_COMPONENT(24, Mass, "Mass", "flecs.component.mass"),
    EF_DOMAIN_COMPONENT(25, MassProperties, "MassProperties", "flecs.component.mass_properties"),
    EF_DOMAIN_COMPONENT(37, Inertia, "Inertia", "flecs.component.inertia"),
    EF_DOMAIN_COMPONENT(38, AngularVelocity, "AngularVelocity", "flecs.component.angular_velocity"),
    EF_DOMAIN_COMPONENT(42, Missile, "Missile", "flecs.component.missile"),
    EF_DOMAIN_COMPONENT(43, Munition, "Munition", "flecs.component.munition"),
    EF_DOMAIN_COMPONENT(44, Ammo, "Ammo", "flecs.component.ammo"),
    EF_DOMAIN_COMPONENT(45, WeaponCooldown, "WeaponCooldown", "flecs.component.weapon_cooldown"),
    EF_DOMAIN_COMPONENT(55, Lifetime, "Lifetime", "flecs.component.lifetime"),
    EF_DOMAIN_COMPONENT(56, FuelSystem, "FuelSystem", "flecs.component.fuel_system"),
    EF_DOMAIN_COMPONENT(57, Loadout, "Loadout", "flecs.component.loadout"),
    EF_DOMAIN_COMPONENT(58, LogisticsNode, "LogisticsNode", "flecs.component.logistics_node"),
    EF_DOMAIN_COMPONENT(60, ResupplyState, "ResupplyState", "flecs.component.resupply_state"),
    EF_DOMAIN_COMPONENT(61, Sensor, "Sensor", "flecs.component.sensor"),
    EF_DOMAIN_COMPONENT(62, MountedSensors, "MountedSensors", "flecs.component.mounted_sensors"),
    EF_DOMAIN_COMPONENT(65, ContactList, "ContactList", "flecs.component.contact_list"),
    EF_DOMAIN_COMPONENT(67, Score, "Score", "flecs.component.score"),
    EF_DOMAIN_COMPONENT(68, DataLink, "DataLink", "flecs.component.data_link"),
    EF_DOMAIN_COMPONENT(69, CommQueue, "CommQueue", "flecs.component.comm_queue"),
    EF_DOMAIN_COMPONENT(70, PilotReport, "PilotReport", "flecs.component.pilot_report"),
    EF_DOMAIN_COMPONENT(71, InstrumentState, "InstrumentState", "flecs.component.instrument_state"),
    EF_DOMAIN_COMPONENT(72, EGI, "EGI", "flecs.component.egi"),
    EF_DOMAIN_COMPONENT(73, TrackDatabase, "TrackDatabase", "flecs.component.track_database"),
    EF_DOMAIN_COMPONENT(75, HitboxConfig, "HitboxConfig", "flecs.component.hitbox_config"),
    EF_DOMAIN_COMPONENT(76, SystemHealth, "SystemHealth", "flecs.component.system_health"),
    EF_DOMAIN_COMPONENT(77, ComponentDamageState, "ComponentDamageState",
                        "flecs.component.component_damage_state"),
    EF_DOMAIN_COMPONENT(79, PlatformDamageState, "PlatformDamageState",
                        "flecs.component.platform_damage_state"),
    EF_DOMAIN_COMPONENT(86, EffectsModelRef, "EffectsModelRef",
                        "flecs.component.effects_model_ref"),
    EF_DOMAIN_COMPONENT(87, EngagementEventRecorderRef, "EngagementEventRecorderRef",
                        "flecs.component.engagement_event_recorder_ref"),
    EF_DOMAIN_COMPONENT(88, SensorModelRef, "SensorModelRef", "flecs.component.sensor_model_ref"),
    EF_DOMAIN_COMPONENT(89, AcousticModelRef, "AcousticModelRef",
                        "flecs.component.acoustic_model_ref"),
    EF_DOMAIN_COMPONENT(90, ControlModelRef, "ControlModelRef",
                        "flecs.component.control_model_ref"),
    EF_DOMAIN_COMPONENT(91, GuidanceModelRef, "GuidanceModelRef",
                        "flecs.component.guidance_model_ref"),
    EF_DOMAIN_COMPONENT(92, EnvironmentModelRef, "EnvironmentModelRef",
                        "flecs.component.environment_model_ref"),
    EF_DOMAIN_COMPONENT(93, WeaponReleaseServiceRef, "WeaponReleaseServiceRef",
                        "flecs.component.weapon_release_service_ref"),
};

const OrderedComponentEntry kAirComponentEntries[] = {
    EF_DOMAIN_COMPONENT(22, LandingGear, "LandingGear", "flecs.component.landing_gear"),
    EF_DOMAIN_COMPONENT(29, Propulsion, "Propulsion", "flecs.component.propulsion"),
    EF_DOMAIN_COMPONENT(30, AeroTuning, "AeroTuning", "flecs.component.aero_tuning"),
    EF_DOMAIN_COMPONENT(31, EngineTuning, "EngineTuning", "flecs.component.engine_tuning"),
    EF_DOMAIN_COMPONENT(32, StallState, "StallState", "flecs.component.stall_state"),
    EF_DOMAIN_COMPONENT(33, ForceAccumulator, "ForceAccumulator",
                        "flecs.component.force_accumulator"),
    EF_DOMAIN_COMPONENT(34, AeroState, "AeroState", "flecs.component.aero_state"),
    EF_DOMAIN_COMPONENT(35, ControlLawState, "ControlLawState",
                        "flecs.component.control_law_state"),
    EF_DOMAIN_COMPONENT(36, ControlSurfaceState, "ControlSurfaceState",
                        "flecs.component.control_surface_state"),
    EF_DOMAIN_COMPONENT(41, GearState, "GearState", "flecs.component.gear_state"),
    EF_DOMAIN_COMPONENT(46, PilotWeaponReleaseState, "PilotWeaponReleaseState",
                        "flecs.component.pilot_weapon_release_state"),
    EF_DOMAIN_COMPONENT(66, FlightModel, "FlightModel", "flecs.component.flight_model"),
    EF_DOMAIN_COMPONENT(78, StructuralBreakupState, "StructuralBreakupState",
                        "flecs.component.structural_breakup_state"),
    EF_DOMAIN_COMPONENT(80, AircraftDamageState, "AircraftDamageState",
                        "flecs.component.aircraft_damage_state"),
    EF_DOMAIN_COMPONENT(81, AircraftDamageBaseline, "AircraftDamageBaseline",
                        "flecs.component.aircraft_damage_baseline"),
};

const OrderedComponentEntry kNavalComponentEntries[] = {
    EF_DOMAIN_COMPONENT(10, NavalCommandIntent, "NavalCommandIntent",
                        "flecs.component.naval_command_intent"),
    EF_DOMAIN_COMPONENT(26, ShipPlatform, "ShipPlatform", "flecs.component.ship_platform"),
    EF_DOMAIN_COMPONENT(27, SubmarinePlatform, "SubmarinePlatform",
                        "flecs.component.submarine_platform"),
    EF_DOMAIN_COMPONENT(28, SubmarineBathymetryPolicy, "SubmarineBathymetryPolicy",
                        "flecs.component.submarine_bathymetry_policy"),
    EF_DOMAIN_COMPONENT(47, NavalWeaponSystem, "NavalWeaponSystem",
                        "flecs.component.naval_weapon_system"),
    EF_DOMAIN_COMPONENT(59, NavalStores, "NavalStores", "flecs.component.naval_stores"),
    EF_DOMAIN_COMPONENT(63, Sonar, "Sonar", "flecs.component.sonar"),
    EF_DOMAIN_COMPONENT(64, MountedSonars, "MountedSonars", "flecs.component.mounted_sonars"),
    EF_DOMAIN_COMPONENT(74, EmbarkedAirOps, "EmbarkedAirOps", "flecs.component.embarked_air_ops"),
};

const OrderedComponentEntry kGroundComponentEntries[] = {
    EF_DOMAIN_COMPONENT(39, GroundState, "GroundState", "flecs.component.ground_state"),
    EF_DOMAIN_COMPONENT(40, GroundInfantryCapability, "GroundInfantryCapability",
                        "flecs.component.ground_infantry_capability"),
    EF_DOMAIN_COMPONENT(48, GroundWeaponState, "GroundWeaponState",
                        "flecs.component.ground_weapon_state"),
    EF_DOMAIN_COMPONENT(82, GroundPlatformDamageState, "GroundPlatformDamageState",
                        "flecs.component.ground_platform_damage_state"),
    EF_DOMAIN_COMPONENT(83, GroundInfantryEnduranceProfile, "GroundInfantryEnduranceProfile",
                        "flecs.component.ground_infantry_endurance_profile"),
    EF_DOMAIN_COMPONENT(84, GroundInfantryEnduranceState, "GroundInfantryEnduranceState",
                        "flecs.component.ground_infantry_endurance_state"),
    EF_DOMAIN_COMPONENT(85, GroundInfantryWorkSample, "GroundInfantryWorkSample",
                        "flecs.component.ground_infantry_work_sample"),
};

const OrderedComponentEntry kEWComponentEntries[] = {
    EF_DOMAIN_COMPONENT(49, Jammer, "Jammer", "flecs.component.jammer"),
    EF_DOMAIN_COMPONENT(50, Countermeasures, "Countermeasures", "flecs.component.countermeasures"),
    EF_DOMAIN_COMPONENT(51, Decoy, "Decoy", "flecs.component.decoy"),
    EF_DOMAIN_COMPONENT(52, RWR, "RWR", "flecs.component.rwr"),
    EF_DOMAIN_COMPONENT(53, ESMReceiver, "ESMReceiver", "flecs.component.esmreceiver"),
    EF_DOMAIN_COMPONENT(54, RCSProfile, "RCSProfile", "flecs.component.rcsprofile"),
};

#undef EF_DOMAIN_COMPONENT

// Declarative per-domain system manifests (#392).
const SystemContribution kCoreSystemManifest[] = {
    {"builtin.system.command_link", "register_command_link_system", "common", "legacy.stage.00", 0,
     "", &register_command_link_system},
    {"builtin.system.action_mapping", "register_action_mapping_system", "common", "legacy.stage.01",
     1, "builtin.system.command_link", &register_action_mapping_system},
    {"builtin.system.command_lag", "register_command_lag_system", "common", "legacy.stage.02", 2,
     "builtin.system.action_mapping", &register_command_lag_system},
    {"builtin.system.guidance", "register_guidance_system", "cross_domain", "legacy.stage.12", 12,
     "builtin.system.rotational_integration", &register_guidance_system},
    {"builtin.system.leapfrog_integration", "register_leapfrog_integration_system", "common",
     "legacy.stage.13", 13, "builtin.system.guidance", &register_leapfrog_integration_system},
    {"builtin.system.navigation", "register_navigation_system", "common", "legacy.stage.16", 16,
     "builtin.system.submarine_motion", &register_navigation_system},
    {"builtin.system.sensor", "register_sensor_system", "cross_domain", "legacy.stage.17", 17,
     "builtin.system.navigation", &register_sensor_system},
    {"builtin.system.track_manager", "register_track_manager_system", "common", "legacy.stage.19",
     19, "builtin.system.sonar", &register_track_manager_system},
    {"builtin.system.data_link", "register_data_link_system", "common", "legacy.stage.20", 20,
     "builtin.system.track_manager", &register_data_link_system},
    {"builtin.system.instrument", "register_instrument_system", "common", "legacy.stage.24", 24,
     "builtin.system.naval_weapon_release", &register_instrument_system},
    {"builtin.system.damage_common", "register_damage_system_common", "common", "legacy.stage.25",
     25, "builtin.system.instrument", &register_damage_system_common},
    {"builtin.system.logistics", "register_logistics_system", "common", "legacy.stage.32", 32,
     "builtin.system.ew", &register_logistics_system},
};

const SystemContribution kAirSystemManifest[] = {
    {"builtin.system.control", "register_control_system", "air", "legacy.stage.03", 3,
     "builtin.system.command_lag", &register_control_system},
    {"builtin.system.force_clear", "register_force_clear_system", "air", "legacy.stage.04", 4,
     "builtin.system.control", &register_force_clear_system},
    {"builtin.system.aero_state", "register_aero_state_system", "air", "legacy.stage.05", 5,
     "builtin.system.force_clear", &register_aero_state_system},
    {"builtin.system.propulsion", "flight_dynamics.register_propulsion_system", "air",
     "legacy.stage.06", 6, "builtin.system.aero_state",
     &flight_dynamics::register_propulsion_system},
    {"builtin.system.force", "register_force_system", "air", "legacy.stage.07", 7,
     "builtin.system.propulsion", &register_force_system},
    {"builtin.system.actuator", "flight_dynamics.register_actuator_system", "air",
     "legacy.stage.08", 8, "builtin.system.force", &flight_dynamics::register_actuator_system},
    {"builtin.system.aerodynamics", "register_aerodynamics_system", "air", "legacy.stage.09", 9,
     "builtin.system.actuator", &register_aerodynamics_system},
    {"builtin.system.rotational_integration", "register_rotational_integration_system", "air",
     "legacy.stage.11", 11, "builtin.system.ground_contact",
     &register_rotational_integration_system},
    {"builtin.system.pilot_weapon_release", "register_pilot_weapon_release_system", "air",
     "legacy.stage.22", 22, "builtin.system.embarked_air_ops",
     &register_pilot_weapon_release_system},
    {"builtin.system.aircraft_damage", "register_aircraft_damage_system", "air", "legacy.stage.26",
     26, "builtin.system.damage_common", &register_aircraft_damage_system},
    {"builtin.system.structural_failure", "register_structural_failure_system", "air",
     "legacy.stage.27", 27, "builtin.system.aircraft_damage", &register_structural_failure_system},
    {"builtin.system.structural_consequence", "register_structural_consequence_system", "air",
     "legacy.stage.28", 28, "builtin.system.structural_failure",
     &register_structural_consequence_system},
};

const SystemContribution kNavalSystemManifest[] = {
    {"builtin.system.ship_motion", "register_ship_motion_system", "naval", "legacy.stage.14", 14,
     "builtin.system.leapfrog_integration", &register_ship_motion_system},
    {"builtin.system.submarine_motion", "register_submarine_motion_system", "naval",
     "legacy.stage.15", 15, "builtin.system.ship_motion", &register_submarine_motion_system},
    {"builtin.system.sonar", "register_sonar_system", "naval", "legacy.stage.18", 18,
     "builtin.system.sensor", &register_sonar_system},
    {"builtin.system.embarked_air_ops", "register_embarked_air_ops_system", "naval",
     "legacy.stage.21", 21, "builtin.system.data_link", &register_embarked_air_ops_system},
    {"builtin.system.naval_weapon_release", "register_naval_mission_weapon_release_system", "naval",
     "legacy.stage.23", 23, "builtin.system.pilot_weapon_release",
     &register_naval_mission_weapon_release_system},
    {"builtin.system.naval_damage", "register_naval_damage_system", "naval", "legacy.stage.29", 29,
     "builtin.system.structural_consequence", &register_naval_damage_system},
    {"builtin.system.naval_logistics", "register_naval_logistics_system", "naval",
     "legacy.stage.33", 33, "builtin.system.logistics", &register_naval_logistics_system},
};

const SystemContribution kGroundSystemManifest[] = {
    {"builtin.system.ground_contact", "register_ground_contact_system", "ground", "legacy.stage.10",
     10, "builtin.system.aerodynamics", &register_ground_contact_system},
    {"builtin.system.ground_damage", "register_ground_damage_system", "ground", "legacy.stage.30",
     30, "builtin.system.naval_damage", &register_ground_damage_system},
    {"builtin.system.ground_infantry_endurance_prepare",
     "register_ground_infantry_endurance_prepare_system", "ground", "legacy.stage.34", 34,
     "builtin.system.naval_logistics", &register_ground_infantry_endurance_prepare_system},
    {"builtin.system.ground_infantry_movement", "register_ground_infantry_movement_system",
     "ground", "legacy.stage.35", 35, "builtin.system.ground_infantry_endurance_prepare",
     &register_ground_infantry_movement_system},
    {"builtin.system.ground_infantry_endurance_commit",
     "register_ground_infantry_endurance_commit_system", "ground", "legacy.stage.36", 36,
     "builtin.system.ground_infantry_movement", &register_ground_infantry_endurance_commit_system},
};

const SystemContribution kEWSystemManifest[] = {
    {"builtin.system.ew", "register_ew_system", "cross_domain", "legacy.stage.31", 31,
     "builtin.system.ground_damage", &register_ew_system},
};

const KernelSystemContribution kKernelSystems[] = {
    {"builtin.kernel.system.rwr_reset", "kernel.pre_update.00", 0, &register_rwr_reset_system},
    {"builtin.kernel.system.esm_reset", "kernel.pre_update.01", 1, &register_esm_reset_system},
    {"builtin.kernel.system.maws_update", "kernel.pre_update.02", 2, &register_maws_update_system},
};

template <std::size_t N>
std::vector<ComponentContribution> extract_components(const OrderedComponentEntry (&entries)[N]) {
    std::vector<ComponentContribution> out;
    out.reserve(N);
    for (const auto &entry : entries) {
        out.push_back(entry.contribution);
    }
    return out;
}

const std::vector<ComponentContribution> &core_components() {
    static const auto rows = extract_components(kCoreComponentEntries);
    return rows;
}
const std::vector<ComponentContribution> &air_components() {
    static const auto rows = extract_components(kAirComponentEntries);
    return rows;
}
const std::vector<ComponentContribution> &naval_components() {
    static const auto rows = extract_components(kNavalComponentEntries);
    return rows;
}
const std::vector<ComponentContribution> &ground_components() {
    static const auto rows = extract_components(kGroundComponentEntries);
    return rows;
}
const std::vector<ComponentContribution> &ew_components() {
    static const auto rows = extract_components(kEWComponentEntries);
    return rows;
}

const std::vector<DomainContributionManifest> &domain_manifests() {
    static const std::vector<DomainContributionManifest> manifests = {
        {ContributionDomain::Core, "core", core_components(), kCoreSystemManifest},
        {ContributionDomain::Air, "air", air_components(), kAirSystemManifest},
        {ContributionDomain::Naval, "naval", naval_components(), kNavalSystemManifest},
        {ContributionDomain::Ground, "ground", ground_components(), kGroundSystemManifest},
        {ContributionDomain::EW, "ew", ew_components(), kEWSystemManifest},
    };
    return manifests;
}

std::vector<ComponentContribution> compose_ordered_components(ContributionDomain mask) {
    std::vector<OrderedComponentEntry> entries;
    auto append_entries = [&](ContributionDomain domain,
                              std::span<const OrderedComponentEntry> source) {
        if (has_domain(mask, domain)) {
            entries.insert(entries.end(), source.begin(), source.end());
        }
    };
    append_entries(ContributionDomain::Core, kCoreComponentEntries);
    append_entries(ContributionDomain::Air, kAirComponentEntries);
    append_entries(ContributionDomain::Naval, kNavalComponentEntries);
    append_entries(ContributionDomain::Ground, kGroundComponentEntries);
    append_entries(ContributionDomain::EW, kEWComponentEntries);
    std::sort(entries.begin(), entries.end(),
              [](const OrderedComponentEntry &lhs, const OrderedComponentEntry &rhs) {
                  return lhs.default_order < rhs.default_order;
              });
    std::vector<ComponentContribution> out;
    out.reserve(entries.size());
    for (const auto &entry : entries) {
        out.push_back(entry.contribution);
    }
    return out;
}

std::vector<SystemContribution> compose_ordered_systems(ContributionDomain mask,
                                                        bool remap_subset_dependencies) {
    std::vector<SystemContribution> rows;
    auto append_systems = [&](ContributionDomain domain, std::span<const SystemContribution> src) {
        if (has_domain(mask, domain)) {
            rows.insert(rows.end(), src.begin(), src.end());
        }
    };
    append_systems(ContributionDomain::Core, kCoreSystemManifest);
    append_systems(ContributionDomain::Air, kAirSystemManifest);
    append_systems(ContributionDomain::Naval, kNavalSystemManifest);
    append_systems(ContributionDomain::Ground, kGroundSystemManifest);
    append_systems(ContributionDomain::EW, kEWSystemManifest);
    std::sort(rows.begin(), rows.end(),
              [](const SystemContribution &lhs, const SystemContribution &rhs) {
                  return lhs.stage_order < rhs.stage_order;
              });
    if (remap_subset_dependencies) {
        std::unordered_set<std::string_view> present;
        present.reserve(rows.size());
        for (const auto &row : rows) {
            present.insert(row.contribution_id);
        }
        std::string_view previous_id{};
        for (std::size_t idx = 0; idx < rows.size(); ++idx) {
            rows[idx].stage_order = idx;
            if (!rows[idx].after_contribution_id.empty() &&
                !present.contains(rows[idx].after_contribution_id)) {
                rows[idx].after_contribution_id = previous_id;
            }
            previous_id = rows[idx].contribution_id;
        }
    }
    return rows;
}

const std::vector<ComponentContribution> &default_components() {
    static const auto rows = compose_ordered_components(ContributionDomain::All);
    return rows;
}

const std::vector<SystemContribution> &default_systems() {
    static const auto rows = compose_ordered_systems(ContributionDomain::All, false);
    return rows;
}

namespace reference = runtime::mechanisms::reference_physics;

const ComponentContribution kReferenceComponents[] = {
    {"ReferenceThermalModel", "flecs.component.reference_physics.thermal_model",
     &register_component<reference::ThermalModel>},
    {"ReferenceThermalState", "flecs.component.reference_physics.thermal_state",
     &register_component<reference::ThermalState>},
    {"ReferenceThermalWorkspace", "flecs.component.reference_physics.thermal_workspace",
     &register_component<reference::ThermalWorkspace>},
    {"ReferenceMotionModel", "flecs.component.reference_physics.motion_model",
     &register_component<reference::MotionModel>},
    {"ReferenceMotionState", "flecs.component.reference_physics.motion_state",
     &register_component<reference::MotionState>},
    {"ReferenceMotionWorkspace", "flecs.component.reference_physics.motion_workspace",
     &register_component<reference::MotionWorkspace>},
    {"ReferenceFailureState", "flecs.component.reference_physics.failure_state",
     &register_component<reference::FailureState>},
};

const SystemContribution kReferenceSystems[] = {
    {"builtin.system.reference.sample_environment", "register_sample_environment", "common",
     "reference.stage.00", 37, "builtin.system.ground_infantry_endurance_commit",
     &reference::register_sample_environment},
    {"builtin.system.reference.thermal_flow", "register_thermal_flow", "common",
     "reference.stage.01", 38, "builtin.system.reference.sample_environment",
     &reference::register_thermal_flow},
    {"builtin.system.reference.thermal_integrate", "register_thermal_integrate", "common",
     "reference.stage.02", 39, "builtin.system.reference.thermal_flow",
     &reference::register_thermal_integrate},
    {"builtin.system.reference.motion_force", "register_motion_force", "common",
     "reference.stage.03", 40, "builtin.system.reference.thermal_integrate",
     &reference::register_motion_force},
    {"builtin.system.reference.motion_integrate", "register_motion_integrate", "common",
     "reference.stage.04", 41, "builtin.system.reference.motion_force",
     &reference::register_motion_integrate},
    {"builtin.system.reference.publish", "register_publish", "common", "reference.stage.05", 42,
     "builtin.system.reference.motion_integrate", &reference::register_publish},
};

template <typename Row, std::size_t M>
std::vector<Row> append_rows(const std::vector<Row> &prefix, const Row (&extension)[M]) {
    std::vector<Row> rows(prefix.begin(), prefix.end());
    rows.insert(rows.end(), std::begin(extension), std::end(extension));
    return rows;
}

const std::vector<ComponentContribution> &reference_components() {
    static const auto rows = append_rows(default_components(), kReferenceComponents);
    return rows;
}

const std::vector<SystemContribution> &reference_systems() {
    static const auto rows = append_rows(default_systems(), kReferenceSystems);
    return rows;
}

struct ValidationResult {
    bool ok;
    std::string error;
};

ValidationResult
validate_registry_topology(std::span<const ComponentContribution> components,
                           std::span<const SystemContribution> systems,
                           std::span<const KernelSystemContribution> kernel_systems) {
    if (components.empty()) {
        return {false, "component contribution registry is empty"};
    }
    std::unordered_set<std::string_view> component_ids;
    std::unordered_set<std::string_view> registration_ids;
    component_ids.reserve(components.size());
    registration_ids.reserve(components.size());
    for (const auto &row : components) {
        if (row.component_id.empty() || row.registration_id.empty() ||
            row.register_component == nullptr || !component_ids.insert(row.component_id).second ||
            !registration_ids.insert(row.registration_id).second) {
            return {false, "component contribution registry is empty or duplicated"};
        }
    }

    std::unordered_set<std::string_view> kernel_ids;
    for (std::size_t index = 0; index < kernel_systems.size(); ++index) {
        const auto &row = kernel_systems[index];
        if (row.stage_order != index || row.contribution_id.empty() || row.stage_id.empty() ||
            row.register_system == nullptr || !kernel_ids.insert(row.contribution_id).second) {
            return {false, "kernel-owned pre-update system admission mismatch"};
        }
    }

    if (systems.empty()) {
        return {false, "system contribution registry is empty"};
    }
    std::unordered_set<std::string_view> system_ids;
    system_ids.reserve(systems.size());
    for (std::size_t index = 0; index < systems.size(); ++index) {
        const auto &candidate = systems[index];
        if (candidate.stage_order != index || candidate.contribution_id.empty() ||
            candidate.registration_factory_id.empty() || candidate.domain.empty() ||
            candidate.stage_id.empty() || candidate.register_system == nullptr) {
            return {false, "system contribution registry has an invalid row"};
        }
        if (!candidate.after_contribution_id.empty() &&
            !system_ids.contains(candidate.after_contribution_id)) {
            return {false, "system contribution dependency is not admitted before its consumer"};
        }
        if (!system_ids.insert(candidate.contribution_id).second) {
            return {false, "system contribution registry has a duplicated row"};
        }
    }
    return {true, {}};
}

ValidationResult validate_registry() {
    return validate_registry_topology(default_components(), default_systems(), kKernelSystems);
}

const ValidationResult &cached_validation() {
    static const ValidationResult result = validate_registry();
    return result;
}

void require_valid_registry() {
    const auto &result = cached_validation();
    if (!result.ok) {
        throw std::logic_error(result.error);
    }
}

} // namespace

SelectedContributionView selected_contribution_view(BuiltinExecutionProfile profile) {
    switch (profile) {
    case BuiltinExecutionProfile::DefaultCompatibility:
        return {profile, kDefaultCompatibilityProfileId, default_components(), default_systems(),
                kKernelSystems};
    case BuiltinExecutionProfile::MechanismReferenceV1:
        return {profile, kMechanismReferenceProfileId, reference_components(), reference_systems(),
                kKernelSystems};
    }
    throw std::invalid_argument("unknown native contribution profile");
}

DomainContributionManifest domain_contribution_manifest(ContributionDomain domain) {
    for (const auto &manifest : domain_manifests()) {
        if (manifest.domain == domain) {
            return manifest;
        }
    }
    throw std::invalid_argument("unknown single contribution domain");
}

std::span<const DomainContributionManifest> all_domain_contribution_manifests() {
    return domain_manifests();
}

ComposedDomainProfile compose_domain_profile(ContributionDomain domain_mask) {
    const ContributionDomain effective_mask = domain_mask | ContributionDomain::Core;
    const bool is_full = effective_mask == ContributionDomain::All;
    ComposedDomainProfile profile{};
    profile.domain_mask = effective_mask;
    profile.components = compose_ordered_components(effective_mask);
    profile.systems = compose_ordered_systems(effective_mask, !is_full);
    if (has_domain(effective_mask, ContributionDomain::EW)) {
        profile.kernel_systems.assign(std::begin(kKernelSystems), std::end(kKernelSystems));
    }
    return profile;
}

bool validate_contribution_topology(std::span<const ComponentContribution> components,
                                    std::span<const SystemContribution> systems,
                                    std::span<const KernelSystemContribution> kernel_systems,
                                    std::string *error) noexcept {
    try {
        const auto result = validate_registry_topology(components, systems, kernel_systems);
        if (!result.ok && error != nullptr) {
            *error = result.error;
        }
        return result.ok;
    } catch (const std::exception &exception) {
        if (error != nullptr) *error = exception.what();
        return false;
    } catch (...) {
        if (error != nullptr) *error = "unknown contribution topology validation failure";
        return false;
    }
}

bool validate_selected_contribution_graph(BuiltinExecutionProfile profile,
                                          std::string *error) noexcept {
    try {
        require_valid_registry();
        const auto view = selected_contribution_view(profile);
        if (profile == BuiltinExecutionProfile::DefaultCompatibility) return true;
        return validate_contribution_topology(view.components, view.systems, view.kernel_systems,
                                              error);
    } catch (const std::exception &exception) {
        if (error != nullptr) *error = exception.what();
        return false;
    } catch (...) {
        if (error != nullptr) *error = "unknown selected contribution validation failure";
        return false;
    }
}

namespace {

// Partial registration is internal: reference callers must use the complete
// bootstrap so common reflection and lifecycle tags precede extension types.
void register_selected_component_contributions(flecs::world &ecs, BuiltinExecutionProfile profile) {
    std::string error;
    if (!validate_selected_contribution_graph(profile, &error)) throw std::logic_error(error);
    for (const auto &row : selected_contribution_view(profile).components) {
        row.register_component(ecs);
    }
}

void register_system_rows(flecs::world &ecs,
                          std::span<const KernelSystemContribution> kernel_systems,
                          std::span<const SystemContribution> systems,
                          std::vector<std::pair<std::string, std::string>> *installed_nodes) {
    std::unordered_set<ecs_entity_t> known;
    if (installed_nodes != nullptr) {
        installed_nodes->clear();
    }
    auto capture = [&](std::string_view owner) {
        if (installed_nodes == nullptr) {
            return;
        }
        std::vector<ecs_entity_t> ids;
        auto it = ecs_each_id(ecs.c_ptr(), EcsSystem);
        while (ecs_each_next(&it)) {
            ids.insert(ids.end(), it.entities, it.entities + it.count);
        }
        std::sort(ids.begin(), ids.end());
        for (auto id : ids) {
            if (known.insert(id).second && !owner.empty()) {
                installed_nodes->emplace_back(ecs.entity(id).path().c_str(), owner);
            }
        }
    };
    capture({});
    for (const auto &contribution : kernel_systems) {
        contribution.register_system(ecs);
        capture(contribution.contribution_id);
    }
    for (const auto &contribution : systems) {
        contribution.register_system(ecs);
        capture(contribution.contribution_id);
    }
}

void register_selected_system_contributions(
    flecs::world &ecs, BuiltinExecutionProfile profile,
    std::vector<std::pair<std::string, std::string>> *installed_nodes) {
    std::string error;
    if (!validate_selected_contribution_graph(profile, &error)) throw std::logic_error(error);
    const auto view = selected_contribution_view(profile);
    register_system_rows(ecs, view.kernel_systems, view.systems, installed_nodes);
}

} // namespace

void register_default_component_contributions(flecs::world &ecs) {
    register_selected_component_contributions(ecs, BuiltinExecutionProfile::DefaultCompatibility);
}

std::string_view semantic_pipeline_phase_name(SemanticPipelinePhase phase) noexcept {
    switch (phase) {
    case SemanticPipelinePhase::PreTickReset:
        return "EchelonPhase.PreTickReset";
    case SemanticPipelinePhase::CommandIngress:
        return "EchelonPhase.CommandIngress";
    case SemanticPipelinePhase::EWAndEmissions:
        return "EchelonPhase.EWAndEmissions";
    case SemanticPipelinePhase::MotionAndKinematics:
        return "EchelonPhase.MotionAndKinematics";
    case SemanticPipelinePhase::Sensing:
        return "EchelonPhase.Sensing";
    case SemanticPipelinePhase::TrackFusionAndDataLink:
        return "EchelonPhase.TrackFusionAndDataLink";
    case SemanticPipelinePhase::WeaponReleaseAndGuidance:
        return "EchelonPhase.WeaponReleaseAndGuidance";
    case SemanticPipelinePhase::EffectsAndDamage:
        return "EchelonPhase.EffectsAndDamage";
    case SemanticPipelinePhase::PostTickProjection:
        return "EchelonPhase.PostTickProjection";
    case SemanticPipelinePhase::Count:
        break;
    }
    return {};
}

SemanticPipelinePhase semantic_pipeline_phase_for_contribution(std::string_view contribution_id) {
    if (contribution_id == "builtin.kernel.system.rwr_reset" ||
        contribution_id == "builtin.kernel.system.esm_reset" ||
        contribution_id == "builtin.kernel.system.maws_update") {
        return SemanticPipelinePhase::PreTickReset;
    }
    if (contribution_id == "builtin.system.command_link" ||
        contribution_id == "builtin.system.action_mapping" ||
        contribution_id == "builtin.system.command_lag") {
        return SemanticPipelinePhase::CommandIngress;
    }
    if (contribution_id == "builtin.system.ew") {
        return SemanticPipelinePhase::EWAndEmissions;
    }
    if (contribution_id == "builtin.system.control" ||
        contribution_id == "builtin.system.force_clear" ||
        contribution_id == "builtin.system.aero_state" ||
        contribution_id == "builtin.system.propulsion" ||
        contribution_id == "builtin.system.force" || contribution_id == "builtin.system.actuator" ||
        contribution_id == "builtin.system.aerodynamics" ||
        contribution_id == "builtin.system.ground_contact" ||
        contribution_id == "builtin.system.rotational_integration" ||
        contribution_id == "builtin.system.leapfrog_integration" ||
        contribution_id == "builtin.system.ship_motion" ||
        contribution_id == "builtin.system.submarine_motion" ||
        contribution_id == "builtin.system.navigation" ||
        contribution_id == "builtin.system.ground_infantry_endurance_prepare" ||
        contribution_id == "builtin.system.ground_infantry_movement" ||
        contribution_id == "builtin.system.ground_infantry_endurance_commit") {
        return SemanticPipelinePhase::MotionAndKinematics;
    }
    if (contribution_id == "builtin.system.sensor" || contribution_id == "builtin.system.sonar") {
        return SemanticPipelinePhase::Sensing;
    }
    if (contribution_id == "builtin.system.track_manager" ||
        contribution_id == "builtin.system.data_link" ||
        contribution_id == "builtin.system.embarked_air_ops") {
        return SemanticPipelinePhase::TrackFusionAndDataLink;
    }
    if (contribution_id == "builtin.system.pilot_weapon_release" ||
        contribution_id == "builtin.system.naval_weapon_release" ||
        contribution_id == "builtin.system.guidance") {
        return SemanticPipelinePhase::WeaponReleaseAndGuidance;
    }
    if (contribution_id == "builtin.system.damage_common" ||
        contribution_id == "builtin.system.aircraft_damage" ||
        contribution_id == "builtin.system.structural_failure" ||
        contribution_id == "builtin.system.structural_consequence" ||
        contribution_id == "builtin.system.naval_damage" ||
        contribution_id == "builtin.system.ground_damage") {
        return SemanticPipelinePhase::EffectsAndDamage;
    }
    if (contribution_id == "builtin.system.instrument" ||
        contribution_id == "builtin.system.logistics" ||
        contribution_id == "builtin.system.naval_logistics" ||
        contribution_id.starts_with("builtin.system.reference.")) {
        return SemanticPipelinePhase::PostTickProjection;
    }
    throw std::invalid_argument("unknown system contribution id for semantic pipeline phase: " +
                                std::string(contribution_id));
}

SemanticPhaseHandles register_semantic_pipeline_phases(flecs::world &ecs) {
    SemanticPhaseHandles handles{};
    flecs::entity previous = ecs.entity(flecs::PreUpdate);
    for (std::size_t idx = 0; idx < kSemanticPipelinePhaseCount; ++idx) {
        const auto phase = static_cast<SemanticPipelinePhase>(idx);
        const std::string name(semantic_pipeline_phase_name(phase));
        flecs::entity phase_entity = ecs.entity(name.c_str()).add(flecs::Phase);
        phase_entity.depends_on(previous);
        handles.phase_ids[idx] = static_cast<std::uint64_t>(phase_entity.id());
        previous = phase_entity;
    }
    // Anchor the semantic phase chain strictly between PreUpdate and OnUpdate
    // so flecs::world::progress executes all semantic phases in causal order
    // before any remaining OnUpdate / PostUpdate systems.
    ecs.entity(flecs::OnUpdate).depends_on(previous);
    return handles;
}

void apply_semantic_pipeline_phases(
    flecs::world &ecs, const std::vector<std::pair<std::string, std::string>> &installed_nodes) {
    const SemanticPhaseHandles handles = register_semantic_pipeline_phases(ecs);
    for (const auto &[node_path, contribution_id] : installed_nodes) {
        const SemanticPipelinePhase phase =
            semantic_pipeline_phase_for_contribution(contribution_id);
        const ecs_entity_t target_phase_id = static_cast<ecs_entity_t>(handles.id(phase));
        ecs_entity_t sys_id =
            ecs_lookup_path_w_sep(ecs.c_ptr(), 0, node_path.c_str(), "::", nullptr, false);
        if (sys_id == 0 && node_path.starts_with("::")) {
            sys_id =
                ecs_lookup_path_w_sep(ecs.c_ptr(), 0, node_path.c_str() + 2, "::", nullptr, false);
        }
        if (sys_id == 0) {
            continue;
        }
        ecs_remove_pair(ecs.c_ptr(), sys_id, EcsDependsOn, EcsPreUpdate);
        ecs_remove_pair(ecs.c_ptr(), sys_id, EcsDependsOn, EcsOnUpdate);
        ecs_add_pair(ecs.c_ptr(), sys_id, EcsDependsOn, target_phase_id);
    }
}

void ensure_process_wide_component_ids_seeded() {
    // Flecs caches C++ component type ids process-wide. Seeding once in the
    // canonical SimulationKernel prefix order guarantees every manifested,
    // reflected, handle-ref, and mechanism component type receives a distinct,
    // order-independent id before any subset or full world registers components.
    static const bool seeded = []() {
        flecs::world seed_world;
        for (const auto &row : default_components()) {
            row.register_component(seed_world);
        }
        register_state_transfer_component_reflection(seed_world);
        seed_world.component<SimObject>();
        const auto mechanism =
            selected_contribution_view(BuiltinExecutionProfile::MechanismReferenceV1);
        for (const auto &row : mechanism.components.subspan(default_components().size())) {
            row.register_component(seed_world);
        }
        return true;
    }();
    (void)seeded;
}

void register_selected_contributions(
    flecs::world &ecs, BuiltinExecutionProfile profile,
    std::vector<std::pair<std::string, std::string>> *installed_nodes) {
    register_selected_contributions(ecs, profile, PipelinePhasePolicy::LegacyRegistrationOrder,
                                    installed_nodes);
}

void register_selected_contributions(
    flecs::world &ecs, BuiltinExecutionProfile profile, PipelinePhasePolicy phase_policy,
    std::vector<std::pair<std::string, std::string>> *installed_nodes) {
    ensure_process_wide_component_ids_seeded();
    std::string error;
    if (!validate_selected_contribution_graph(profile, &error)) throw std::logic_error(error);
    std::vector<std::pair<std::string, std::string>> local_installed;
    auto *capture_target =
        (installed_nodes != nullptr)
            ? installed_nodes
            : (phase_policy == PipelinePhasePolicy::SemanticCausalPhases ? &local_installed
                                                                         : nullptr);
    constexpr auto common = BuiltinExecutionProfile::DefaultCompatibility;
    register_selected_component_contributions(ecs, common);
    register_selected_system_contributions(ecs, common, capture_target);
    if (profile != common) {
        // C++ component ids are cached process-wide by Flecs. A reference-only
        // type must not consume a low id before the common value schema (string,
        // vector and nested reflected types) has reclaimed its cached ids in this
        // world. Preserve the entire default registration prefix, then append the
        // reference branch; no fixed ids or second type registry are introduced.
        register_state_transfer_component_reflection(ecs);
        // Default reset implicitly registers this kernel lifecycle cleanup tag
        // after reflection. Reclaim its shared C++ id before reference types: an
        // implicit add/delete otherwise accepts an occupied id without validating
        // its symbol, silently tagging spawned motion entities as ThermalModel.
        // This is not a manifest component contribution or a new default row.
        ecs.component<SimObject>();
        const auto view = selected_contribution_view(profile);
        for (const auto &row : view.components.subspan(default_components().size())) {
            row.register_component(ecs);
        }
        std::vector<std::pair<std::string, std::string>> extension_nodes;
        register_system_rows(ecs, {}, view.systems.subspan(default_systems().size()),
                             capture_target != nullptr ? &extension_nodes : nullptr);
        if (capture_target != nullptr) {
            capture_target->insert(capture_target->end(), extension_nodes.begin(),
                                   extension_nodes.end());
        }
    }
    if (phase_policy == PipelinePhasePolicy::SemanticCausalPhases && capture_target != nullptr) {
        apply_semantic_pipeline_phases(ecs, *capture_target);
    }
}

void register_domain_profile(flecs::world &ecs, ContributionDomain domain_mask,
                             std::vector<std::pair<std::string, std::string>> *installed_nodes) {
    register_domain_profile(ecs, domain_mask, PipelinePhasePolicy::LegacyRegistrationOrder,
                            installed_nodes);
}

void register_domain_profile(flecs::world &ecs, ContributionDomain domain_mask,
                             PipelinePhasePolicy phase_policy,
                             std::vector<std::pair<std::string, std::string>> *installed_nodes) {
    ensure_process_wide_component_ids_seeded();
    const ComposedDomainProfile composed = compose_domain_profile(domain_mask);
    std::string error;
    if (!validate_contribution_topology(composed.components, composed.systems,
                                        composed.kernel_systems, &error)) {
        throw std::logic_error(error);
    }
    for (const auto &row : composed.components) {
        row.register_component(ecs);
    }
    std::vector<std::pair<std::string, std::string>> local_installed;
    auto *capture_target =
        (installed_nodes != nullptr)
            ? installed_nodes
            : (phase_policy == PipelinePhasePolicy::SemanticCausalPhases ? &local_installed
                                                                         : nullptr);
    register_system_rows(ecs, composed.kernel_systems, composed.systems, capture_target);
    if (phase_policy == PipelinePhasePolicy::SemanticCausalPhases && capture_target != nullptr) {
        apply_semantic_pipeline_phases(ecs, *capture_target);
    }
}

} // namespace runtime::systems
