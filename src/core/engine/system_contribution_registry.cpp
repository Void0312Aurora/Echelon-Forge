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
#include "core/interfaces/acoustic_model.h"
#include "core/interfaces/control_model.h"
#include "core/interfaces/effects_model.h"
#include "core/interfaces/engagement_event_store.h"
#include "core/interfaces/environment_model.h"
#include "core/interfaces/guidance_model.h"
#include "core/interfaces/weapon_release_service.h"
#include "core/interfaces/sensor_model.h"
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
#include <cctype>
#include <cmath>
#include <numbers>
#include <optional>
#include <stdexcept>
#include <string>
#include <unordered_map>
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

namespace reference = runtime::mechanisms::reference_physics;

// Single-source declarative registration rows owned by the engine and projected
// into packaged Python structural metadata. Per-domain ownership and explicit
// hard causal dependency metadata below layer directly on top of these rows
// without duplicating any component/system declaration (#392).
#include "system_contribution_registry_rows.inc"

#define EF_COMPONENT_ROW(type, id, registration)                                                   \
    ComponentContribution{id, registration, &register_component<type>},
const ComponentContribution kRawDefaultComponents[] = {
    EF_DEFAULT_COMPONENT_CONTRIBUTIONS(EF_COMPONENT_ROW)};
#undef EF_COMPONENT_ROW

#define EF_SYSTEM_ROW(id, factory, domain, stage, order, after, function)                          \
    SystemContribution{id, factory, domain, stage, order, after, &function},
const SystemContribution kRawDefaultSystems[] = {EF_DEFAULT_SYSTEM_CONTRIBUTIONS(EF_SYSTEM_ROW)};
#undef EF_SYSTEM_ROW

#define EF_KERNEL_SYSTEM_ROW(id, stage, order, function)                                           \
    KernelSystemContribution{id, stage, order, &function},
const KernelSystemContribution kRawKernelSystems[] = {
    EF_KERNEL_SYSTEM_CONTRIBUTIONS(EF_KERNEL_SYSTEM_ROW)};
#undef EF_KERNEL_SYSTEM_ROW

#define EF_REFERENCE_COMPONENT_ROW(type, id, registration)                                         \
    ComponentContribution{id, registration, &register_component<type>},
const ComponentContribution kReferenceComponents[] = {
    EF_REFERENCE_COMPONENT_CONTRIBUTIONS(EF_REFERENCE_COMPONENT_ROW)};
#undef EF_REFERENCE_COMPONENT_ROW

#define EF_REFERENCE_SYSTEM_ROW(id, factory, domain, stage, order, after, function)                \
    SystemContribution{id, factory, domain, stage, order, after, &function},
const SystemContribution kRawReferenceSystems[] = {
    EF_REFERENCE_SYSTEM_CONTRIBUTIONS(EF_REFERENCE_SYSTEM_ROW)};
#undef EF_REFERENCE_SYSTEM_ROW

// Domain ownership partition for non-Core default components (#392). Every
// default component not listed in Air/Naval/Ground/EW belongs to Core; every
// listed id is validated 1-to-1 against kRawDefaultComponents.
constexpr std::string_view kAirComponentIds[] = {
    "LandingGear",
    "AeroTuning",
    "EngineTuning",
    "StallState",
    "AeroState",
    "ControlLawState",
    "ControlSurfaceState",
    "GearState",
    "PilotWeaponReleaseState",
    "FlightModel",
    "StructuralBreakupState",
    "AircraftDamageState",
    "AircraftDamageBaseline",
};

constexpr std::string_view kNavalComponentIds[] = {
    "NavalCommandIntent",
    "ShipPlatform",
    "SubmarinePlatform",
    "SubmarineBathymetryPolicy",
    "NavalWeaponSystem",
    "NavalStores",
    "Sonar",
    "MountedSonars",
    "EmbarkedAirOps",
};

constexpr std::string_view kGroundComponentIds[] = {
    "GroundState",
    "GroundInfantryCapability",
    "GroundWeaponState",
    "GroundPlatformDamageState",
    "GroundInfantryEnduranceProfile",
    "GroundInfantryEnduranceState",
    "GroundInfantryWorkSample",
};

constexpr std::string_view kEWComponentIds[] = {
    "Jammer", "Countermeasures", "Decoy", "RWR", "ESMReceiver", "RCSProfile",
};

// Explicit hard causal system predecessors and mandatory component dependencies
// (#392). Optional component readouts (e.g. AeroState/LandingGear/RWR/Jammer/
// RCSProfile where null-guarded in systems) are intentionally omitted.
constexpr std::string_view kReqSysCommandLink[] = {"builtin.system.command_link"};
constexpr std::string_view kReqSysActionMapping[] = {"builtin.system.action_mapping"};
constexpr std::string_view kReqSysCommandLag[] = {"builtin.system.command_lag"};
constexpr std::string_view kReqSysForceClear[] = {"builtin.system.force_clear"};
constexpr std::string_view kReqSysAeroState[] = {"builtin.system.aero_state"};
constexpr std::string_view kReqSysForceClearPropulsion[] = {"builtin.system.force_clear",
                                                            "builtin.system.propulsion"};
constexpr std::string_view kReqSysControl[] = {"builtin.system.control"};
constexpr std::string_view kReqSysAerodynamics[] = {
    "builtin.system.force_clear", "builtin.system.aero_state", "builtin.system.actuator"};
constexpr std::string_view kReqSysRotational[] = {"builtin.system.force_clear",
                                                  "builtin.system.aerodynamics"};
constexpr std::string_view kReqSysSensor[] = {"builtin.system.sensor"};
constexpr std::string_view kReqSysTrackManager[] = {"builtin.system.track_manager"};
constexpr std::string_view kReqSysShipMotion[] = {"builtin.system.ship_motion"};
constexpr std::string_view kReqSysDamageCommonDeps[] = {"builtin.system.guidance",
                                                        "builtin.system.leapfrog_integration"};
constexpr std::string_view kReqSysDamageCommon[] = {"builtin.system.damage_common"};
constexpr std::string_view kReqSysAircraftDamage[] = {"builtin.system.aircraft_damage"};
constexpr std::string_view kReqSysStructuralFailure[] = {"builtin.system.structural_failure"};
constexpr std::string_view kReqSysLogistics[] = {"builtin.system.logistics"};
constexpr std::string_view kReqSysGroundEndurancePrepare[] = {
    "builtin.system.ground_infantry_endurance_prepare"};
constexpr std::string_view kReqSysGroundMovement[] = {"builtin.system.ground_infantry_movement"};

constexpr std::string_view kReqCompCommandLink[] = {
    "MissionCommandControlState", "MovementCommand", "LaggedCommand",
    "PendingMovementCommand",     "CommandLink",     "ActionCommand",
    "PendingActionCommand",       "MissionCommand",  "PendingMissionCommand",
    "MissionCommandPendingQueue",
};
constexpr std::string_view kReqCompActionMapping[] = {
    "MissionCommandControlState", "MovementCommand", "ActionCommand",
    "ActionSpaceConfig",          "Transform",       "Velocity",
};
constexpr std::string_view kReqCompCommandLag[] = {
    "MissionCommandControlState", "LaggedCommand", "CommandLag", "Transform", "Velocity",
};
constexpr std::string_view kReqCompGuidance[] = {"Velocity", "Transform", "Missile"};
constexpr std::string_view kReqCompLeapfrog[] = {"Transform", "Velocity", "ForceAccumulator",
                                                 "Mass"};
constexpr std::string_view kReqCompNavigation[] = {"EGI", "Transform", "Velocity"};
constexpr std::string_view kReqCompSensor[] = {"Transform", "ContactList", "Sensor",
                                               "MountedSensors"};
constexpr std::string_view kReqCompTrackManager[] = {"TrackDatabase", "Transform", "ContactList"};
constexpr std::string_view kReqCompDataLink[] = {"DataLink", "Transform", "ContactList",
                                                 "TrackDatabase", "CommQueue"};
constexpr std::string_view kReqCompInstrument[] = {"InstrumentState", "Transform", "Velocity"};
constexpr std::string_view kReqCompDamageCommon[] = {"Transform", "Missile"};
constexpr std::string_view kReqCompLogistics[] = {
    "FuelSystem", "Propulsion", "MassProperties", "Mass",
    "Transform",  "Velocity",   "LogisticsNode",  "ResupplyState",
};
constexpr std::string_view kReqCompControl[] = {"Velocity", "Transform",
                                                "MissionCommandControlState", "FlightModel"};
constexpr std::string_view kReqCompForceClear[] = {"ForceAccumulator"};
constexpr std::string_view kReqCompAeroState[] = {"AeroState", "Transform", "Velocity"};
constexpr std::string_view kReqCompPropulsion[] = {"Propulsion", "Transform", "Velocity",
                                                   "FlightModel", "AeroState"};
constexpr std::string_view kReqCompForce[] = {"ForceAccumulator", "Transform",  "Velocity", "Mass",
                                              "Propulsion",       "FlightModel"};
constexpr std::string_view kReqCompActuator[] = {"ControlSurfaceState"};
constexpr std::string_view kReqCompAerodynamics[] = {"ForceAccumulator", "AeroState",
                                                     "MassProperties", "Velocity", "Transform"};
constexpr std::string_view kReqCompRotational[] = {"Transform", "AngularVelocity", "Inertia",
                                                   "ForceAccumulator"};
constexpr std::string_view kReqCompPilotWeaponRelease[] = {"PilotAction",
                                                           "PilotWeaponReleaseState"};
constexpr std::string_view kReqCompAircraftDamage[] = {
    "Health", "PlatformDamageState", "KeyEntity", "AircraftDamageState", "AircraftDamageBaseline"};
constexpr std::string_view kReqCompStructuralFailure[] = {"ComponentDamageState", "KeyEntity",
                                                          "StructuralBreakupState"};
constexpr std::string_view kReqCompStructuralConsequence[] = {
    "Health", "PlatformDamageState", "AircraftDamageState", "StructuralBreakupState", "KeyEntity"};
constexpr std::string_view kReqCompShipMotion[] = {"Transform", "Velocity", "AngularVelocity",
                                                   "ShipPlatform"};
constexpr std::string_view kReqCompSubmarineMotion[] = {"Transform", "Velocity",
                                                        "SubmarinePlatform"};
constexpr std::string_view kReqCompSonar[] = {"ContactList", "Sonar", "MountedSonars"};
constexpr std::string_view kReqCompEmbarkedAirOps[] = {"EmbarkedAirOps", "Transform", "Velocity",
                                                       "ResupplyState"};
constexpr std::string_view kReqCompNavalWeaponRelease[] = {"MissionCommand", "TrackDatabase",
                                                           "NavalWeaponSystem", "ContactList"};
constexpr std::string_view kReqCompNavalDamage[] = {"Health", "PlatformDamageState", "ShipPlatform",
                                                    "SubmarinePlatform"};
constexpr std::string_view kReqCompNavalLogistics[] = {"ResupplyState", "NavalStores", "Transform",
                                                       "Velocity", "LogisticsNode"};
constexpr std::string_view kReqCompGroundContact[] = {"ForceAccumulator", "Transform", "Velocity",
                                                      "Mass", "GroundState"};
constexpr std::string_view kReqCompGroundDamage[] = {"Health", "PlatformDamageState",
                                                     "GroundPlatformDamageState"};
constexpr std::string_view kReqCompGroundEndurancePrepare[] = {
    "GroundInfantryEnduranceProfile", "GroundInfantryEnduranceState", "GroundInfantryCapability"};
constexpr std::string_view kReqCompGroundMovement[] = {
    "Transform", "Velocity", "KeyEntity", "MissionCommand", "GroundInfantryCapability"};
constexpr std::string_view kReqCompGroundEnduranceCommit[] = {
    "GroundInfantryEnduranceProfile", "GroundInfantryEnduranceState", "GroundInfantryWorkSample",
    "MissionCommand", "GroundInfantryCapability"};
constexpr std::string_view kReqCompEW[] = {
    "Jammer", "Countermeasures", "InstrumentState", "Transform", "Velocity", "Decoy", "Lifetime"};
constexpr std::string_view kReqCompRwrReset[] = {"RWR"};
constexpr std::string_view kReqCompEsmReset[] = {"ESMReceiver"};
constexpr std::string_view kReqCompMawsUpdate[] = {"RWR", "Transform", "Missile"};

constexpr std::string_view kReqSysRefSample[] = {"builtin.system.reference.sample_environment"};
constexpr std::string_view kReqSysRefThermalFlow[] = {"builtin.system.reference.thermal_flow"};
constexpr std::string_view kReqSysRefThermalInt[] = {"builtin.system.reference.thermal_integrate"};
constexpr std::string_view kReqSysRefMotionForce[] = {"builtin.system.reference.motion_force"};
constexpr std::string_view kReqSysRefMotionInt[] = {"builtin.system.reference.motion_integrate"};

constexpr std::string_view kReqCompRefSample[] = {
    "ReferenceThermalModel", "ReferenceThermalState", "ReferenceThermalWorkspace",
    "ReferenceMotionModel",  "ReferenceMotionState",  "ReferenceMotionWorkspace",
    "ReferenceFailureState",
};
constexpr std::string_view kReqCompRefThermal[] = {"ReferenceThermalModel", "ReferenceThermalState",
                                                   "ReferenceThermalWorkspace"};
constexpr std::string_view kReqCompRefMotion[] = {"ReferenceMotionModel", "ReferenceMotionState",
                                                  "ReferenceMotionWorkspace"};
constexpr std::string_view kReqCompRefPublish[] = {"ReferenceThermalState", "ReferenceMotionState",
                                                   "ReferenceFailureState"};

struct SystemDomainAnnotation {
    std::string_view contribution_id;
    ContributionDomain owner_domain;
    std::span<const std::string_view> required_systems{};
    std::span<const std::string_view> required_components{};
};

const SystemDomainAnnotation kDefaultSystemAnnotations[] = {
    // Core
    {"builtin.system.command_link", ContributionDomain::Core, {}, kReqCompCommandLink},
    {"builtin.system.action_mapping", ContributionDomain::Core, kReqSysCommandLink,
     kReqCompActionMapping},
    {"builtin.system.command_lag", ContributionDomain::Core, kReqSysActionMapping,
     kReqCompCommandLag},
    {"builtin.system.guidance", ContributionDomain::Core, {}, kReqCompGuidance},
    {"builtin.system.leapfrog_integration", ContributionDomain::Core, kReqSysForceClear,
     kReqCompLeapfrog},
    {"builtin.system.navigation", ContributionDomain::Core, {}, kReqCompNavigation},
    {"builtin.system.sensor", ContributionDomain::Core, {}, kReqCompSensor},
    {"builtin.system.track_manager", ContributionDomain::Core, kReqSysSensor, kReqCompTrackManager},
    {"builtin.system.data_link", ContributionDomain::Core, kReqSysTrackManager, kReqCompDataLink},
    {"builtin.system.instrument", ContributionDomain::Core, {}, kReqCompInstrument},
    {"builtin.system.damage_common", ContributionDomain::Core, kReqSysDamageCommonDeps,
     kReqCompDamageCommon},
    {"builtin.system.logistics", ContributionDomain::Core, {}, kReqCompLogistics},
    // Air
    {"builtin.system.control", ContributionDomain::Air, kReqSysCommandLag, kReqCompControl},
    {"builtin.system.force_clear", ContributionDomain::Air, {}, kReqCompForceClear},
    {"builtin.system.aero_state", ContributionDomain::Air, kReqSysForceClear, kReqCompAeroState},
    {"builtin.system.propulsion", ContributionDomain::Air, kReqSysAeroState, kReqCompPropulsion},
    {"builtin.system.force", ContributionDomain::Air, kReqSysForceClearPropulsion, kReqCompForce},
    {"builtin.system.actuator", ContributionDomain::Air, kReqSysControl, kReqCompActuator},
    {"builtin.system.aerodynamics", ContributionDomain::Air, kReqSysAerodynamics,
     kReqCompAerodynamics},
    {"builtin.system.rotational_integration", ContributionDomain::Air, kReqSysRotational,
     kReqCompRotational},
    {"builtin.system.pilot_weapon_release", ContributionDomain::Air, kReqSysTrackManager,
     kReqCompPilotWeaponRelease},
    {"builtin.system.aircraft_damage", ContributionDomain::Air, kReqSysDamageCommon,
     kReqCompAircraftDamage},
    {"builtin.system.structural_failure", ContributionDomain::Air, kReqSysAircraftDamage,
     kReqCompStructuralFailure},
    {"builtin.system.structural_consequence", ContributionDomain::Air, kReqSysStructuralFailure,
     kReqCompStructuralConsequence},
    // Naval
    {"builtin.system.ship_motion", ContributionDomain::Naval, {}, kReqCompShipMotion},
    {"builtin.system.submarine_motion", ContributionDomain::Naval, {}, kReqCompSubmarineMotion},
    {"builtin.system.sonar", ContributionDomain::Naval, {}, kReqCompSonar},
    {"builtin.system.embarked_air_ops", ContributionDomain::Naval, kReqSysShipMotion,
     kReqCompEmbarkedAirOps},
    {"builtin.system.naval_weapon_release", ContributionDomain::Naval, kReqSysTrackManager,
     kReqCompNavalWeaponRelease},
    {"builtin.system.naval_damage", ContributionDomain::Naval, kReqSysDamageCommon,
     kReqCompNavalDamage},
    {"builtin.system.naval_logistics", ContributionDomain::Naval, kReqSysLogistics,
     kReqCompNavalLogistics},
    // Ground
    {"builtin.system.ground_contact", ContributionDomain::Ground, kReqSysForceClear,
     kReqCompGroundContact},
    {"builtin.system.ground_damage", ContributionDomain::Ground, kReqSysDamageCommon,
     kReqCompGroundDamage},
    {"builtin.system.ground_infantry_endurance_prepare",
     ContributionDomain::Ground,
     {},
     kReqCompGroundEndurancePrepare},
    {"builtin.system.ground_infantry_movement", ContributionDomain::Ground,
     kReqSysGroundEndurancePrepare, kReqCompGroundMovement},
    {"builtin.system.ground_infantry_endurance_commit", ContributionDomain::Ground,
     kReqSysGroundMovement, kReqCompGroundEnduranceCommit},
    // EW
    {"builtin.system.ew", ContributionDomain::EW, {}, kReqCompEW},
};

struct KernelSystemAnnotation {
    std::string_view contribution_id;
    std::span<const std::string_view> required_components{};
};

const KernelSystemAnnotation kKernelSystemAnnotations[] = {
    {"builtin.kernel.system.rwr_reset", kReqCompRwrReset},
    {"builtin.kernel.system.esm_reset", kReqCompEsmReset},
    {"builtin.kernel.system.maws_update", kReqCompMawsUpdate},
};

struct ReferenceSystemAnnotation {
    std::string_view contribution_id;
    std::span<const std::string_view> required_systems{};
    std::span<const std::string_view> required_components{};
};

const ReferenceSystemAnnotation kReferenceSystemAnnotations[] = {
    {"builtin.system.reference.sample_environment", {}, kReqCompRefSample},
    {"builtin.system.reference.thermal_flow", kReqSysRefSample, kReqCompRefThermal},
    {"builtin.system.reference.thermal_integrate", kReqSysRefThermalFlow, kReqCompRefThermal},
    {"builtin.system.reference.motion_force", kReqSysRefThermalInt, kReqCompRefMotion},
    {"builtin.system.reference.motion_integrate", kReqSysRefMotionForce, kReqCompRefMotion},
    {"builtin.system.reference.publish", kReqSysRefMotionInt, kReqCompRefPublish},
};

struct DomainComponentBuckets {
    std::vector<ComponentContribution> core;
    std::vector<ComponentContribution> air;
    std::vector<ComponentContribution> naval;
    std::vector<ComponentContribution> ground;
    std::vector<ComponentContribution> ew;
};

const DomainComponentBuckets &domain_component_buckets() {
    static const DomainComponentBuckets buckets = []() {
        std::unordered_map<std::string_view, ContributionDomain> domain_by_id;
        auto assign_domain = [&](std::span<const std::string_view> ids, ContributionDomain domain) {
            for (const auto id : ids) {
                if (!domain_by_id.emplace(id, domain).second) {
                    throw std::logic_error("duplicate component domain annotation: " +
                                           std::string(id));
                }
            }
        };
        assign_domain(kAirComponentIds, ContributionDomain::Air);
        assign_domain(kNavalComponentIds, ContributionDomain::Naval);
        assign_domain(kGroundComponentIds, ContributionDomain::Ground);
        assign_domain(kEWComponentIds, ContributionDomain::EW);

        DomainComponentBuckets out;
        std::unordered_set<std::string_view> matched_non_core;
        for (const auto &row : kRawDefaultComponents) {
            const auto it = domain_by_id.find(row.component_id);
            const ContributionDomain owner =
                it != domain_by_id.end() ? it->second : ContributionDomain::Core;
            if (it != domain_by_id.end()) {
                matched_non_core.insert(row.component_id);
            }
            switch (owner) {
            case ContributionDomain::Core:
                out.core.push_back(row);
                break;
            case ContributionDomain::Air:
                out.air.push_back(row);
                break;
            case ContributionDomain::Naval:
                out.naval.push_back(row);
                break;
            case ContributionDomain::Ground:
                out.ground.push_back(row);
                break;
            case ContributionDomain::EW:
                out.ew.push_back(row);
                break;
            case ContributionDomain::All:
                throw std::logic_error("component domain annotation must target a single domain");
            }
        }
        if (matched_non_core.size() != domain_by_id.size()) {
            for (const auto &[id, _] : domain_by_id) {
                if (!matched_non_core.contains(id)) {
                    throw std::logic_error("unknown component id in domain annotation: " +
                                           std::string(id));
                }
            }
        }
        return out;
    }();
    return buckets;
}

struct EnrichedSystemTables {
    std::vector<SystemContribution> all;
    std::vector<SystemContribution> core;
    std::vector<SystemContribution> air;
    std::vector<SystemContribution> naval;
    std::vector<SystemContribution> ground;
    std::vector<SystemContribution> ew;
};

const EnrichedSystemTables &enriched_default_systems() {
    static const EnrichedSystemTables tables = []() {
        std::unordered_map<std::string_view, const SystemDomainAnnotation *> annotations;
        annotations.reserve(std::size(kDefaultSystemAnnotations));
        for (const auto &annotation : kDefaultSystemAnnotations) {
            if (!annotations.emplace(annotation.contribution_id, &annotation).second) {
                throw std::logic_error("duplicate system domain annotation: " +
                                       std::string(annotation.contribution_id));
            }
        }

        EnrichedSystemTables out;
        out.all.reserve(std::size(kRawDefaultSystems));
        std::size_t matched = 0;
        for (const auto &raw_row : kRawDefaultSystems) {
            const auto it = annotations.find(raw_row.contribution_id);
            if (it == annotations.end()) {
                throw std::logic_error("missing system domain annotation for row: " +
                                       std::string(raw_row.contribution_id));
            }
            ++matched;
            SystemContribution enriched = raw_row;
            enriched.required_systems = it->second->required_systems;
            enriched.required_components = it->second->required_components;
            out.all.push_back(enriched);
            switch (it->second->owner_domain) {
            case ContributionDomain::Core:
                out.core.push_back(enriched);
                break;
            case ContributionDomain::Air:
                out.air.push_back(enriched);
                break;
            case ContributionDomain::Naval:
                out.naval.push_back(enriched);
                break;
            case ContributionDomain::Ground:
                out.ground.push_back(enriched);
                break;
            case ContributionDomain::EW:
                out.ew.push_back(enriched);
                break;
            case ContributionDomain::All:
                throw std::logic_error("system domain annotation must target a single domain");
            }
        }
        if (matched != annotations.size()) {
            throw std::logic_error(
                "system domain annotation table contains entries absent from rows.inc");
        }
        return out;
    }();
    return tables;
}

const std::vector<KernelSystemContribution> &kernel_systems() {
    static const auto rows = []() {
        std::unordered_map<std::string_view, const KernelSystemAnnotation *> annotations;
        annotations.reserve(std::size(kKernelSystemAnnotations));
        for (const auto &annotation : kKernelSystemAnnotations) {
            if (!annotations.emplace(annotation.contribution_id, &annotation).second) {
                throw std::logic_error("duplicate kernel system annotation: " +
                                       std::string(annotation.contribution_id));
            }
        }
        std::vector<KernelSystemContribution> out;
        out.reserve(std::size(kRawKernelSystems));
        std::size_t matched = 0;
        for (const auto &raw_row : kRawKernelSystems) {
            const auto it = annotations.find(raw_row.contribution_id);
            if (it == annotations.end()) {
                throw std::logic_error("missing kernel system annotation for row: " +
                                       std::string(raw_row.contribution_id));
            }
            ++matched;
            KernelSystemContribution enriched = raw_row;
            enriched.required_components = it->second->required_components;
            out.push_back(enriched);
        }
        if (matched != annotations.size()) {
            throw std::logic_error(
                "kernel system annotation table contains entries absent from rows.inc");
        }
        return out;
    }();
    return rows;
}

std::span<const ComponentContribution> default_components() {
    return kRawDefaultComponents;
}

const std::vector<SystemContribution> &default_systems() {
    return enriched_default_systems().all;
}

const std::vector<DomainContributionManifest> &domain_manifests() {
    static const std::vector<DomainContributionManifest> manifests = []() {
        const auto &comp = domain_component_buckets();
        const auto &sys = enriched_default_systems();
        return std::vector<DomainContributionManifest>{
            {ContributionDomain::Core, "core", comp.core, sys.core},
            {ContributionDomain::Air, "air", comp.air, sys.air},
            {ContributionDomain::Naval, "naval", comp.naval, sys.naval},
            {ContributionDomain::Ground, "ground", comp.ground, sys.ground},
            {ContributionDomain::EW, "ew", comp.ew, sys.ew},
        };
    }();
    return manifests;
}

const std::vector<ComponentContribution> &reference_components() {
    static const auto rows = []() {
        const auto base = default_components();
        std::vector<ComponentContribution> out(base.begin(), base.end());
        out.insert(out.end(), std::begin(kReferenceComponents), std::end(kReferenceComponents));
        return out;
    }();
    return rows;
}

const std::vector<SystemContribution> &reference_systems() {
    static const auto rows = []() {
        std::unordered_map<std::string_view, const ReferenceSystemAnnotation *> annotations;
        annotations.reserve(std::size(kReferenceSystemAnnotations));
        for (const auto &annotation : kReferenceSystemAnnotations) {
            if (!annotations.emplace(annotation.contribution_id, &annotation).second) {
                throw std::logic_error("duplicate reference system annotation: " +
                                       std::string(annotation.contribution_id));
            }
        }
        const auto &base = default_systems();
        std::vector<SystemContribution> out(base.begin(), base.end());
        out.reserve(base.size() + std::size(kRawReferenceSystems));
        std::size_t matched = 0;
        for (const auto &raw_row : kRawReferenceSystems) {
            const auto it = annotations.find(raw_row.contribution_id);
            if (it == annotations.end()) {
                throw std::logic_error("missing reference system annotation for row: " +
                                       std::string(raw_row.contribution_id));
            }
            ++matched;
            SystemContribution enriched = raw_row;
            enriched.required_systems = it->second->required_systems;
            enriched.required_components = it->second->required_components;
            out.push_back(enriched);
        }
        if (matched != annotations.size()) {
            throw std::logic_error(
                "reference system annotation table contains entries absent from rows.inc");
        }
        return out;
    }();
    return rows;
}

struct ValidationResult {
    bool ok;
    std::string error;
};

ValidationResult validate_registry_topology(
    std::span<const ComponentContribution> components, std::span<const SystemContribution> systems,
    std::span<const KernelSystemContribution> kernel_system_rows, TopologyValidationMode mode) {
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
    for (std::size_t index = 0; index < kernel_system_rows.size(); ++index) {
        const auto &row = kernel_system_rows[index];
        if (row.stage_order != index || row.contribution_id.empty() || row.stage_id.empty() ||
            row.register_system == nullptr || !kernel_ids.insert(row.contribution_id).second) {
            return {false, "kernel-owned pre-update system admission mismatch"};
        }
        for (const auto req_comp : row.required_components) {
            if (req_comp.empty() || !component_ids.contains(req_comp)) {
                return {false, "kernel system required component is missing: " +
                                   std::string(row.contribution_id) + " -> " +
                                   std::string(req_comp)};
            }
        }
    }

    if (systems.empty()) {
        return {false, "system contribution registry is empty"};
    }
    std::unordered_set<std::string_view> all_system_ids;
    all_system_ids.reserve(systems.size());
    for (const auto &candidate : systems) {
        if (candidate.contribution_id.empty() || candidate.registration_factory_id.empty() ||
            candidate.domain.empty() || candidate.stage_id.empty() ||
            candidate.register_system == nullptr) {
            return {false, "system contribution registry has an invalid row"};
        }
        if (!all_system_ids.insert(candidate.contribution_id).second) {
            return {false, "system contribution registry has a duplicated row"};
        }
    }

    std::unordered_set<std::string_view> admitted_system_ids;
    admitted_system_ids.reserve(systems.size());
    for (std::size_t index = 0; index < systems.size(); ++index) {
        const auto &candidate = systems[index];
        if (mode == TopologyValidationMode::StrictFullLinearOrder) {
            if (candidate.stage_order != index) {
                return {false, "system contribution stage_order mismatch in strict linear mode"};
            }
            if (!candidate.after_contribution_id.empty() &&
                !admitted_system_ids.contains(candidate.after_contribution_id)) {
                return {false, "system contribution linear predecessor is not admitted before its "
                               "consumer: " +
                                   std::string(candidate.contribution_id) + " -> " +
                                   std::string(candidate.after_contribution_id)};
            }
        } else {
            if (index > 0 && candidate.stage_order <= systems[index - 1].stage_order) {
                return {false, "system contribution stage_order must be strictly increasing"};
            }
            if (!candidate.after_contribution_id.empty() &&
                all_system_ids.contains(candidate.after_contribution_id) &&
                !admitted_system_ids.contains(candidate.after_contribution_id)) {
                return {false, "system contribution relative linear order violated: " +
                                   std::string(candidate.contribution_id) + " -> " +
                                   std::string(candidate.after_contribution_id)};
            }
        }

        for (const auto req_sys : candidate.required_systems) {
            if (req_sys.empty() || !admitted_system_ids.contains(req_sys)) {
                return {false,
                        "system contribution required system dependency is missing or out of "
                        "order: " +
                            std::string(candidate.contribution_id) + " -> " + std::string(req_sys)};
            }
        }
        for (const auto req_comp : candidate.required_components) {
            if (req_comp.empty() || !component_ids.contains(req_comp)) {
                return {false, "system contribution required component dependency is missing: " +
                                   std::string(candidate.contribution_id) + " -> " +
                                   std::string(req_comp)};
            }
        }
        admitted_system_ids.insert(candidate.contribution_id);
    }
    return {true, {}};
}

ValidationResult validate_registry() {
    return validate_registry_topology(default_components(), default_systems(), kernel_systems(),
                                      TopologyValidationMode::StrictFullLinearOrder);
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
                kernel_systems()};
    case BuiltinExecutionProfile::MechanismReferenceV1:
        return {profile, kMechanismReferenceProfileId, reference_components(), reference_systems(),
                kernel_systems()};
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
    require_valid_registry();
    const ContributionDomain effective_mask = domain_mask | ContributionDomain::Core;

    const auto canonical_components = default_components();
    const auto &canonical_systems = default_systems();

    std::unordered_map<std::string_view, const SystemContribution *> systems_by_id;
    systems_by_id.reserve(canonical_systems.size());
    for (const auto &row : canonical_systems) {
        systems_by_id.emplace(row.contribution_id, &row);
    }

    std::unordered_set<std::string_view> canonical_component_ids;
    canonical_component_ids.reserve(canonical_components.size());
    for (const auto &comp : canonical_components) {
        canonical_component_ids.insert(comp.component_id);
    }

    std::unordered_set<std::string_view> selected_component_ids;
    std::unordered_set<std::string_view> selected_system_ids;
    std::vector<const SystemContribution *> pending_systems;

    for (const auto &manifest : domain_manifests()) {
        if (!has_domain(effective_mask, manifest.domain)) {
            continue;
        }
        for (const auto &comp : manifest.components) {
            selected_component_ids.insert(comp.component_id);
        }
        for (const auto &sys : manifest.systems) {
            if (selected_system_ids.insert(sys.contribution_id).second) {
                pending_systems.push_back(&sys);
            }
        }
    }

    // Transitive dependency closure over explicit required_systems and
    // required_components; canonical stage_order and after_contribution_id are
    // preserved verbatim and never silently rewritten.
    while (!pending_systems.empty()) {
        const SystemContribution *current = pending_systems.back();
        pending_systems.pop_back();
        for (const auto req_comp : current->required_components) {
            if (!canonical_component_ids.contains(req_comp)) {
                throw std::logic_error("unknown required component in domain closure: " +
                                       std::string(req_comp));
            }
            selected_component_ids.insert(req_comp);
        }
        for (const auto req_sys : current->required_systems) {
            const auto it = systems_by_id.find(req_sys);
            if (it == systems_by_id.end()) {
                throw std::logic_error("unknown required system in domain closure: " +
                                       std::string(req_sys));
            }
            if (selected_system_ids.insert(req_sys).second) {
                pending_systems.push_back(it->second);
            }
        }
    }

    ComposedDomainProfile profile{};
    profile.domain_mask = effective_mask;
    if (has_domain(effective_mask, ContributionDomain::EW)) {
        const auto &all_kernel = kernel_systems();
        profile.kernel_systems.assign(all_kernel.begin(), all_kernel.end());
        for (const auto &kernel_sys : profile.kernel_systems) {
            for (const auto req_comp : kernel_sys.required_components) {
                if (!canonical_component_ids.contains(req_comp)) {
                    throw std::logic_error("unknown required kernel component in domain closure: " +
                                           std::string(req_comp));
                }
                selected_component_ids.insert(req_comp);
            }
        }
    }

    profile.components.reserve(selected_component_ids.size());
    for (const auto &comp : canonical_components) {
        if (selected_component_ids.contains(comp.component_id)) {
            profile.components.push_back(comp);
        }
    }
    profile.systems.reserve(selected_system_ids.size());
    for (const auto &sys : canonical_systems) {
        if (selected_system_ids.contains(sys.contribution_id)) {
            profile.systems.push_back(sys);
        }
    }
    return profile;
}

bool validate_contribution_topology(std::span<const ComponentContribution> components,
                                    std::span<const SystemContribution> systems,
                                    std::span<const KernelSystemContribution> kernel_system_rows,
                                    std::string *error, TopologyValidationMode mode) noexcept {
    try {
        const auto result =
            validate_registry_topology(components, systems, kernel_system_rows, mode);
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
                          std::span<const KernelSystemContribution> kernel_system_rows,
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
    for (const auto &contribution : kernel_system_rows) {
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

ContributionDomain parse_contribution_domain_mask(std::string_view spec) {
    auto trim = [](std::string_view sv) {
        while (!sv.empty() && std::isspace(static_cast<unsigned char>(sv.front()))) {
            sv.remove_prefix(1);
        }
        while (!sv.empty() && std::isspace(static_cast<unsigned char>(sv.back()))) {
            sv.remove_suffix(1);
        }
        return sv;
    };
    const std::string_view trimmed = trim(spec);
    if (trimmed.empty()) {
        throw std::invalid_argument("domain_profile must not be empty");
    }
    ContributionDomain mask = ContributionDomain::Core;
    std::size_t pos = 0;
    bool parsed_any = false;
    while (pos <= trimmed.size()) {
        std::size_t next = trimmed.find_first_of(",|+", pos);
        if (next == std::string_view::npos) {
            next = trimmed.size();
        }
        std::string token(trim(trimmed.substr(pos, next - pos)));
        for (char &ch : token) {
            ch = static_cast<char>(std::tolower(static_cast<unsigned char>(ch)));
        }
        if (token.empty()) {
            throw std::invalid_argument("domain_profile contains an empty domain token: " +
                                        std::string(spec));
        }
        parsed_any = true;
        if (token == "all" || token == "joint" || token == "default") {
            mask = ContributionDomain::All;
        } else if (token == "core") {
            mask = mask | ContributionDomain::Core;
        } else if (token == "air") {
            mask = mask | ContributionDomain::Air;
        } else if (token == "naval") {
            mask = mask | ContributionDomain::Naval;
        } else if (token == "ground") {
            mask = mask | ContributionDomain::Ground;
        } else if (token == "ew") {
            mask = mask | ContributionDomain::EW;
        } else {
            throw std::invalid_argument("unknown domain_profile token: " + token);
        }
        if (next == trimmed.size()) {
            break;
        }
        pos = next + 1;
    }
    if (!parsed_any) {
        throw std::invalid_argument("domain_profile must name at least one domain");
    }
    return mask;
}

std::string contribution_domain_mask_name(ContributionDomain mask) {
    const ContributionDomain effective = mask | ContributionDomain::Core;
    if (effective == ContributionDomain::All) {
        return "all";
    }
    std::string out = "core";
    if (has_domain(effective, ContributionDomain::Air)) {
        out += ",air";
    }
    if (has_domain(effective, ContributionDomain::Naval)) {
        out += ",naval";
    }
    if (has_domain(effective, ContributionDomain::Ground)) {
        out += ",ground";
    }
    if (has_domain(effective, ContributionDomain::EW)) {
        out += ",ew";
    }
    return out;
}

PipelinePhasePolicy parse_pipeline_phase_policy(std::string_view spec) {
    std::string lowered(spec);
    while (!lowered.empty() && std::isspace(static_cast<unsigned char>(lowered.front()))) {
        lowered.erase(lowered.begin());
    }
    while (!lowered.empty() && std::isspace(static_cast<unsigned char>(lowered.back()))) {
        lowered.pop_back();
    }
    for (char &ch : lowered) {
        ch = static_cast<char>(std::tolower(static_cast<unsigned char>(ch)));
    }
    if (lowered == "semantic" || lowered == "semantic_causal_phases" || lowered == "default") {
        return PipelinePhasePolicy::SemanticCausalPhases;
    }
    if (lowered == "legacy" || lowered == "legacy_registration_order") {
        return PipelinePhasePolicy::LegacyRegistrationOrder;
    }
    throw std::invalid_argument("unknown pipeline_phase_policy: " + std::string(spec));
}

std::string_view pipeline_phase_policy_name(PipelinePhasePolicy policy) noexcept {
    switch (policy) {
    case PipelinePhasePolicy::LegacyRegistrationOrder:
        return "legacy_registration_order";
    case PipelinePhasePolicy::SemanticCausalPhases:
        return "semantic_causal_phases";
    }
    return "semantic_causal_phases";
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
    const ecs_entity_t pre_tick_phase_id =
        static_cast<ecs_entity_t>(handles.id(SemanticPipelinePhase::PreTickReset));
    for (const auto &[node_path, contribution_id] : installed_nodes) {
        // Reference physics mechanisms already wire their own explicit
        // PostUpdate Flecs phase chain; keep their custom phases intact.
        if (contribution_id.starts_with("builtin.system.reference.")) {
            continue;
        }
        ecs_entity_t sys_id =
            ecs_lookup_path_w_sep(ecs.c_ptr(), 0, node_path.c_str(), "::", nullptr, false);
        if (sys_id == 0 && node_path.starts_with("::")) {
            sys_id =
                ecs_lookup_path_w_sep(ecs.c_ptr(), 0, node_path.c_str() + 2, "::", nullptr, false);
        }
        if (sys_id == 0) {
            continue;
        }
        // Preserve early OnLoad lifecycle systems (e.g. ClearForces) so force
        // accumulators always clear before PreUpdate and every semantic phase.
        if (ecs_has_pair(ecs.c_ptr(), sys_id, EcsDependsOn, EcsOnLoad)) {
            continue;
        }
        // Any PreUpdate housekeeping system (including ClearCommInbox owned by
        // builtin.system.data_link as well as RWR/ESM/MAWS resets) belongs in
        // PreTickReset so per-tick queues clear strictly before sensing/fusion.
        if (ecs_has_pair(ecs.c_ptr(), sys_id, EcsDependsOn, EcsPreUpdate)) {
            ecs_remove_pair(ecs.c_ptr(), sys_id, EcsDependsOn, EcsPreUpdate);
            ecs_add_pair(ecs.c_ptr(), sys_id, EcsDependsOn, pre_tick_phase_id);
            continue;
        }
        const SemanticPipelinePhase phase =
            semantic_pipeline_phase_for_contribution(contribution_id);
        const ecs_entity_t target_phase_id = static_cast<ecs_entity_t>(handles.id(phase));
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
    register_selected_contributions(ecs, profile, PipelinePhasePolicy::SemanticCausalPhases,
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
    register_domain_profile(ecs, domain_mask, PipelinePhasePolicy::SemanticCausalPhases,
                            installed_nodes);
}

void register_domain_profile(flecs::world &ecs, ContributionDomain domain_mask,
                             PipelinePhasePolicy phase_policy,
                             std::vector<std::pair<std::string, std::string>> *installed_nodes) {
    ensure_process_wide_component_ids_seeded();
    const ComposedDomainProfile composed = compose_domain_profile(domain_mask);
    const TopologyValidationMode validation_mode =
        composed.domain_mask == ContributionDomain::All
            ? TopologyValidationMode::StrictFullLinearOrder
            : TopologyValidationMode::DomainSubsetClosure;
    std::string error;
    if (!validate_contribution_topology(composed.components, composed.systems,
                                        composed.kernel_systems, &error, validation_mode)) {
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

// Use the same typed rows and translation unit that registered each component.
// No name lookup, implicit component registration or second execution registry.
void SimulationKernel::require_transfer_population() const {
    namespace reference = runtime::mechanisms::reference_physics;
    auto *world = ecs.c_ptr();
    const auto sim_object = flecs::type_id<SimObject>();
    const auto service = [&]<class Ref, class Service>(Service *Ref::*member, Service *owner,
                                                       const char *label) {
        const auto id = flecs::type_id<Ref>();
        const auto *binding = id && ecs_is_alive(world, id)
                                  ? static_cast<const Ref *>(ecs_get_id(world, id, id))
                                  : nullptr;
        if (!owner || !binding || binding->*member != owner) {
            throw std::runtime_error(std::string("native_state_transfer.provider_mismatch:") +
                                     label);
        }
        return id;
    };
    // Compare publications with generation-checked services, not just with
    // other non-null pointers. The receiver publishes its own service objects.
    const std::array singletons{
        flecs::type_id<StableIdentityState>(),
        service(&EffectsModelRef::model, effects_model(), "EffectsModelRef"),
        service(&EngagementEventRecorderRef::recorder,
                static_cast<IEngagementEventRecorder *>(engagement_event_store()),
                "EngagementEventRecorderRef"),
        service(&SensorModelRef::model, sensor_model(), "SensorModelRef"),
        service(&AcousticModelRef::model, acoustic_model(), "AcousticModelRef"),
        service(&ControlModelRef::model, control_model(), "ControlModelRef"),
        service(&GuidanceModelRef::model, guidance_model(), "GuidanceModelRef"),
        service(&EnvironmentModelRef::model, environment_model(), "EnvironmentModelRef"),
        service(&WeaponReleaseServiceRef::service, weapon_release_service(),
                "WeaponReleaseServiceRef"),
    };
    const bool reference_profile =
        execution_profile_ == runtime::systems::BuiltinExecutionProfile::MechanismReferenceV1;
    // Inspect any registered rows even for a subset: the reflection bootstrap
    // may have installed additional value types. Only absent, unselected rows
    // are optional. Never infer population scope from a partial lookup.
    std::optional<runtime::systems::ComposedDomainProfile> subset;
    const auto inspect = [&](ecs_entity_t id, const char *label) {
        if (!id || !ecs_is_alive(world, id) || !ecs_has_id(world, id, ecs_id(EcsComponent))) {
            if (domain_mask_ != runtime::systems::ContributionDomain::All) {
                if (!subset) subset = runtime::systems::compose_domain_profile(domain_mask_);
                if (std::none_of(subset->components.begin(), subset->components.end(),
                                 [&](const auto &row) { return row.component_id == label; }))
                    return;
            }
            throw std::runtime_error(std::string("native_state_transfer.missing_component:") +
                                     label);
        }
        if (std::find(singletons.begin(), singletons.end(), id) != singletons.end() ||
            (reference_profile && id == flecs::type_id<reference::FailureState>())) {
            if (!ecs_owns_id(world, id, id) || ecs_count_id(world, id) != 1) {
                throw std::runtime_error(std::string("native_state_transfer.invalid_singleton:") +
                                         label);
            }
            return;
        }
        // Systems query their component types, not necessarily SimObject.
        // Inspect populated tables, not every entity or just the serialized rows.
        auto it = ecs_each_id(world, id);
        while (ecs_each_next(&it)) {
            if (it.count && !ecs_table_has_id(world, it.table, sim_object)) {
                ecs_iter_fini(&it);
                throw std::runtime_error(std::string("native_state_transfer.orphan_component:") +
                                         label);
            }
        }
    };
#define EF_INSPECT_COLUMN(type, id, registration) inspect(flecs::type_id<type>(), id);
    EF_DEFAULT_COMPONENT_CONTRIBUTIONS(EF_INSPECT_COLUMN)
    if (reference_profile) {
        EF_REFERENCE_COMPONENT_CONTRIBUTIONS(EF_INSPECT_COLUMN)
    }
#undef EF_INSPECT_COLUMN
    // The transfer reflection bootstrap also reserves these non-manifested
    // immutable handles and the inline profile. They are not singleton services.
    inspect(flecs::type_id<HitboxConfigRef>(), "HitboxConfigRef");
    inspect(flecs::type_id<AircraftVulnerabilityProfile>(), "AircraftVulnerabilityProfile");
    inspect(flecs::type_id<AircraftVulnerabilityProfileRef>(), "AircraftVulnerabilityProfileRef");
}
