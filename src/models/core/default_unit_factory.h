#pragma once

#include <cctype>
#include <algorithm>
#include <cmath>
#include <limits>
#include <memory>
#include <mutex>
#include <numbers>
#include <unordered_set>
#include <unordered_map>
#include <string_view>
#include <utility>
#include <vector>

#include <spdlog/spdlog.h>

#include "components/command/command_link.h"
#include "components/command/command_link_qos.h"
#include "components/command/default_factory_spawn_command_projection.h"
#include "components/basic/common.h"
#include "components/basic/tags.h"
#include "core/interfaces/stable_entity_identity.h"
#include "components/combat/health.h"
#include "components/physics/performance.h"
#include "components/combat/scoring.h"
#include "components/systems/sensor.h"
#include "components/physics/dynamics.h"
#include "components/physics/forces.h"
#include "components/domains/air/combat/damage_air.h"
#include "components/domains/ground/combat/damage_ground.h"
#include "components/domains/ground/ground_capabilities.h"
#include "components/domains/ground/physiology/endurance_ground.h"
#include "components/domains/ground/combat/weapon_ground.h"
#include "components/combat/common/damage_common.h"
#include "components/combat/common/weapon_common.h"
#include "components/domains/naval/combat/weapon_naval.h"
#include "components/physics/instruments.h"
#include "components/systems/data_link.h"
#include "components/systems/logistics.h"
#include "components/systems/comm.h"
#include "components/systems/ew.h"
#include "components/systems/navigation.h"
#include "components/systems/sonar.h"
#include "components/systems/track_management.h"
#include "components/domains/air/platform/flight_dynamics_tuning.h"
#include "components/domains/naval/platform/embarked_air_ops.h"
#include "components/domains/naval/platform/ship_platform.h"
#include "components/domains/naval/platform/submarine_platform.h"
#include "content/unit_definition_loader.h"
#include "core/interfaces/environment_model.h"
#include "core/interfaces/unit_factory.h"
#include "runtime/contracts/platform_capability_contracts.h"
#include "models/weapons/missile_guidance_types.h"
#include "models/physics/reference_physics_admission.h"

inline double default_factory_wrap_angle_360(double angle) {
    while (angle < 0.0)
        angle += 360.0;
    while (angle >= 360.0)
        angle -= 360.0;
    return angle;
}

inline double default_factory_math_deg_to_nav_deg(double math_deg) {
    return default_factory_wrap_angle_360(90.0 - math_deg);
}

inline double default_factory_finite_or(double candidate, double fallback) {
    return std::isfinite(candidate) ? candidate : fallback;
}

inline double default_factory_positive_or(double candidate, double fallback) {
    return (std::isfinite(candidate) && candidate > 0.0) ? candidate : fallback;
}

inline double default_factory_nonnegative_or(double candidate, double fallback) {
    return (std::isfinite(candidate) && candidate >= 0.0) ? candidate : fallback;
}

inline double default_factory_default_missile_propellant_mass(double total_mass_kg) {
    const double scaled = total_mass_kg * MissileGuidanceDefaults::kPropellantMassFraction;
    return std::clamp(
        scaled, MissileGuidanceDefaults::kMinPropellantMassKg,
        std::max(MissileGuidanceDefaults::kMinPropellantMassKg, total_mass_kg * 0.55));
}

namespace default_unit_factory_detail {

inline std::string make_platform_token(std::string_view value) {
    std::string token;
    token.reserve(value.size());

    bool last_was_underscore = false;
    for (unsigned char ch : value) {
        if (std::isalnum(ch) != 0) {
            token.push_back(static_cast<char>(std::tolower(ch)));
            last_was_underscore = false;
            continue;
        }
        if (!last_was_underscore) {
            token.push_back('_');
            last_was_underscore = true;
        }
    }

    while (!token.empty() && token.front() == '_') {
        token.erase(token.begin());
    }
    while (!token.empty() && token.back() == '_') {
        token.pop_back();
    }
    if (token.empty()) {
        return "unnamed";
    }
    return token;
}

inline std::string make_bundle_id(std::string_view type_name) {
    return "platform.bundle." + make_platform_token(type_name);
}

inline std::string make_plan_id(std::string_view type_name) {
    return "platform.plan." + make_platform_token(type_name);
}

inline std::string make_capability_id(std::string_view type_name,
                                      std::string_view capability_type) {
    return "platform.capability." + make_platform_token(type_name) + "." +
           make_platform_token(capability_type);
}

inline std::string make_evidence_ref(std::string_view type_name, std::string_view evidence_type) {
    return "platform.evidence." + make_platform_token(type_name) + "." +
           make_platform_token(evidence_type);
}

inline std::string make_definition_ref(std::string_view type_name) {
    return "platform.definition." + make_platform_token(type_name);
}

inline void append_unique(std::vector<std::string> &values, std::string value) {
    if (std::find(values.begin(), values.end(), value) == values.end()) {
        values.push_back(std::move(value));
    }
}

inline runtime::platform_capabilities::Capability
make_capability(std::string_view type_name, std::string_view family,
                std::string_view capability_type, std::vector<std::string> evidence_refs,
                bool required = true, bool supported = true, std::string unsupported_reason = {}) {
    runtime::platform_capabilities::Capability capability{};
    capability.capability_id = make_capability_id(type_name, capability_type);
    capability.family = std::string(family);
    capability.capability_type = std::string(capability_type);
    capability.implementation_ref = make_definition_ref(type_name);
    capability.evidence_refs = std::move(evidence_refs);
    capability.required = required;
    capability.supported = supported;
    capability.unsupported_reason = std::move(unsupported_reason);
    return capability;
}

inline void append_capability(runtime::platform_capabilities::CapabilityBundle &bundle,
                              runtime::platform_capabilities::Capability capability) {
    for (const auto &evidence : capability.evidence_refs) {
        append_unique(bundle.evidence_refs, evidence);
    }
    append_unique(bundle.evidence_refs, bundle.template_evidence_ref);
    bundle.capabilities.push_back(std::move(capability));
}

} // namespace default_unit_factory_detail

class DefaultUnitFactory : public IUnitFactory {
  public:
    using Capability = runtime::platform_capabilities::Capability;
    using CapabilityBundle = runtime::platform_capabilities::CapabilityBundle;
    using PlatformCapabilityValidationResult =
        runtime::platform_capabilities::PlatformCapabilityValidationResult;
    using ResolvedPlatformSpawnPlan = runtime::platform_capabilities::ResolvedPlatformSpawnPlan;

    explicit DefaultUnitFactory(const std::string &config_path = std::string(),
                                bool reference_physics_enabled = false)
        : reference_physics_enabled_(reference_physics_enabled) {
        UnitDefinition aircraft{};
        aircraft.type = UnitType::Aircraft;
        aircraft.name = "Aircraft";
        aircraft.health = {100.0, 100.0, false, false, false};
        aircraft.has_sensor = true;
        aircraft.sensor = make_unit_definition_default_sensor_preset(
            30000.0, 120.0, 1.0, 0.9, 1.0, 25.0, 2.0, 0.3, static_cast<int>(SensorType::Radar));
        aircraft.has_flight_model = true;
        aircraft.flight_model = {600.0, 50.0, 20.0, 50.0, 300.0, 9.0, -3.0, 80.0, 70.0, 20.0};
        aircraft.has_score = true;
        aircraft.score = {0.0, 0, 0, 0};
        aircraft.has_ammo = true;
        aircraft.ammo = {4, 4};
        aircraft.has_command_link = true;
        aircraft.command_link = {0.2, 0.0};
        aircraft.has_data_link = true;
        aircraft.data_link_network_id = 0; // Dynamic assignment? Or per side? Usually side-based.
        aircraft.airframe.has_tuning = true;
        aircraft.airframe.tuning = flight_dynamics::default_aero_tuning();
        definitions_.emplace(aircraft.name, aircraft);

        UnitDefinition missile{};
        missile.type = UnitType::Missile;
        missile.name = "Missile";
        missile.health = {100.0, 100.0, false, false, false};
        missile.has_sensor = true;
        missile.sensor = make_unit_definition_default_sensor_preset(
            30000.0, 120.0, 0.2, 0.95, 0.5, 15.0, 0.5, 0.2, static_cast<int>(SensorType::Radar));
        missile.has_flight_model = true;
        missile.flight_model = {1200.0, 100.0, 40.0, 100.0, 600.0, 30.0, 0.0, 0.0, 0.0, 0.0};
        missile.has_score = true;
        missile.score = {0.0, 0, 0, 0};
        missile.has_ammo = false;
        missile.ammo = {0, 0};
        missile.has_command_link = false;
        missile.command_link = {0.0, 0.0};
        missile.has_data_link = true; // Missiles often have DL (Mid-course updates)
        missile.data_link_network_id = 0;
        missile.has_missile_tuning = true;
        missile.missile_tuning.max_speed = missile.flight_model.max_speed;
        missile.missile_tuning.turn_rate = missile.flight_model.max_turn_rate;
        missile.missile_tuning.seeker_fov_deg = missile.sensor.fov_deg;
        missile.missile_tuning.seeker_lock_range = missile.sensor.max_range;
        missile.missile_tuning.sensor_max_range = missile.sensor.max_range;
        missile.missile_tuning.sensor_fov_deg = missile.sensor.fov_deg;
        missile.missile_tuning.sensor_scan_period = missile.sensor.scan_period;
        missile.missile_tuning.sensor_detection_prob = missile.sensor.detection_prob;
        missile.missile_tuning.sensor_bearing_noise_std = missile.sensor.bearing_noise_std;
        missile.missile_tuning.sensor_range_noise_std = missile.sensor.range_noise_std;
        missile.missile_tuning.sensor_track_memory_s = missile.sensor.track_memory_s;
        missile.missile_tuning.seeker_type = static_cast<int>(SensorType::Radar);
        missile.missile_tuning.track_break_time_s = MissileGuidanceDefaults::kTrackMemoryTimeoutS;
        missile.missile_tuning.boost_time_s = MissileGuidanceDefaults::kBoostTimeS;
        missile.missile_tuning.sustain_time_s = MissileGuidanceDefaults::kSustainTimeS;
        missile.missile_tuning.reference_area_m2 = MissileGuidanceDefaults::kReferenceAreaM2;
        missile.missile_tuning.cd0_subsonic = MissileGuidanceDefaults::kCd0Subsonic;
        missile.missile_tuning.cd0_supersonic = MissileGuidanceDefaults::kCd0Supersonic;
        missile.missile_tuning.induced_drag_k = MissileGuidanceDefaults::kInducedDragScale;
        missile.missile_tuning.max_lateral_g = missile.flight_model.max_g;
        missile.missile_tuning.autopilot_tau_s = MissileGuidanceDefaults::kAutopilotTauS;
        missile.missile_tuning.max_accel_response_g_per_s =
            MissileGuidanceDefaults::kAccelResponseGps;
        definitions_.emplace(missile.name, missile);

        UnitDefinition ship{};
        ship.type = UnitType::Ship;
        ship.name = "Ship";
        ship.health = {100.0, 100.0, false, false, false};
        ship.has_sensor = true;
        ship.sensor = make_unit_definition_default_sensor_preset(
            30000.0, 120.0, 2.0, 0.9, 2.0, 50.0, 3.0, 0.2, static_cast<int>(SensorType::Radar));
        ship.has_flight_model = false;
        // Synthetic compatibility template, not a calibrated vessel record.
        // Declare the same owned mobility component used by database ships.
        ship.has_ship_platform = true;
        ship.ship_platform.length_m = 100.0;
        ship.ship_platform.beam_m = 15.0;
        ship.ship_platform.draft_m = 5.0;
        ship.ship_platform.displacement_full_load_kg = 5000000.0;
        ship.ship_platform.max_speed_mps = 15.0;
        ship.ship_platform.economical_speed_mps = 8.0;
        ship.ship_platform.steady_turning_diameter_m = 500.0;
        ship.has_score = true;
        ship.score = {0.0, 0, 0, 0};
        ship.has_ammo = false;
        ship.ammo = {0, 0};
        ship.has_command_link = false;
        ship.command_link = {0.0, 0.0};
        ship.has_data_link = true;
        ship.data_link_network_id = 0;
        definitions_.emplace(ship.name, ship);

        UnitDefinition submarine{};
        submarine.type = UnitType::Submarine;
        submarine.name = "Submarine";
        submarine.health = {100.0, 100.0, false, false, false};
        // Synthetic compatibility template; named database platforms carry
        // their authored maneuvering and acoustic parameters.
        submarine.has_submarine_platform = true;
        submarine.submarine_platform.length_m = 80.0;
        submarine.submarine_platform.beam_m = 8.0;
        submarine.submarine_platform.draft_m = 7.0;
        submarine.submarine_platform.submerged_displacement_kg = 3000000.0;
        submarine.submarine_platform.max_speed_submerged_mps = 12.0;
        submarine.submarine_platform.quiet_speed_mps = 5.0;
        submarine.has_sonar = true;
        submarine.sonar = {};
        submarine.sonar.max_range_m = 22000.0;
        submarine.sonar.scan_period_s = 5.0;
        submarine.sonar.track_memory_s = 20.0;
        submarine.sonar.ambient_noise_db = 70.0;
        submarine.sonar.bearing_only = false;
        submarine.has_score = true;
        submarine.score = {0.0, 0, 0, 0};
        submarine.has_ammo = false;
        submarine.has_command_link = false;
        submarine.has_data_link = false;
        definitions_.emplace(submarine.name, submarine);

        UnitDefinition facility{};
        facility.type = UnitType::Facility;
        facility.name = "Facility";
        facility.health = {100.0, 100.0, false, false, false};
        facility.has_sensor = true;
        facility.sensor = make_unit_definition_default_sensor_preset(
            30000.0, 120.0, 2.0, 0.9, 2.0, 50.0, 3.0, 0.2, static_cast<int>(SensorType::Radar));
        facility.has_flight_model = false;
        facility.has_score = true;
        facility.score = {0.0, 0, 0, 0};
        facility.has_ammo = false;
        facility.ammo = {0, 0};
        facility.has_command_link = false;
        facility.command_link = {0.0, 0.0};
        facility.has_data_link = true;
        facility.data_link_network_id = 0;
        definitions_.emplace(facility.name, facility);

        UnitDefinition c2node{};
        c2node.type = UnitType::C2Node;
        c2node.name = "AWACS"; // Or generic C2
        c2node.health = {100.0, 100.0, false, false, false};
        c2node.has_sensor = true;
        // Big Radar: 400km Range, 360 scan, 5s period (slow scan)
        c2node.sensor = make_unit_definition_default_sensor_preset(
            400000.0, 360.0, 5.0, 0.99, 0.5, 50.0, 10.0, 0.0, static_cast<int>(SensorType::Radar));
        c2node.has_flight_model = true; // It flies
        c2node.flight_model = {250.0, 100.0, 5.0,  5.0,  50.0,
                               2.0,   -1.0,  70.0, 60.0, 10.0}; // Slow, low G
        c2node.has_score = true;
        c2node.score = {0.0, 0, 0, 0};
        c2node.has_ammo = false;
        c2node.has_command_link = true;
        c2node.command_link = {0.1, 0.0}; // Good comms
        c2node.has_data_link = true;
        c2node.data_link_network_id = 0;
        definitions_.emplace(c2node.name, c2node);

        if (reference_physics_enabled_) {
            UnitDefinition reference_body{};
            reference_body.type = UnitType::Facility;
            reference_body.name = "ReferencePhysicsBody";
            reference_body.health = {100.0, 100.0, false, false, false};
            definitions_.emplace(reference_body.name, reference_body);
        }

        if (!config_path.empty()) {
            std::string error;
            if (!load_definitions(config_path, &error)) {
                spdlog::warn("Unit definition load failed: {}", error);
            }
        }
    }

    [[nodiscard]] CapabilityBundle
    build_platform_capability_bundle_template(std::string_view type_name,
                                              const UnitDefinition &def) const {
        using namespace runtime::platform_capabilities;
        using namespace default_unit_factory_detail;

        CapabilityBundle bundle{};
        bundle.bundle_id = make_bundle_id(type_name);
        bundle.source_type_name = std::string(type_name);
        bundle.template_evidence_ref = make_evidence_ref(type_name, "bundle_template");
        bundle.type_name_projection_preserved = true;
        bundle.diagnostics_reason = "type_name_to_capability_bundle_template";
        bundle.evidence_refs = {
            bundle.template_evidence_ref,
            make_evidence_ref(type_name, "definition_snapshot"),
        };

        const auto add_sensing_capability = [&](std::string_view capability_type,
                                                std::vector<std::string> evidence_refs) {
            append_capability(bundle, make_capability(type_name, kCapabilityFamilySensing,
                                                      capability_type, std::move(evidence_refs)));
        };
        const auto add_mobility_capability = [&](std::string_view capability_type,
                                                 std::vector<std::string> evidence_refs) {
            append_capability(bundle, make_capability(type_name, kCapabilityFamilyMobility,
                                                      capability_type, std::move(evidence_refs)));
        };
        const auto add_communication_capability =
            [](CapabilityBundle &bundle_ref, std::string_view type_name_ref,
               std::string_view capability_type, std::vector<std::string> evidence_refs) {
                append_capability(bundle_ref,
                                  make_capability(type_name_ref, kCapabilityFamilyCommunication,
                                                  capability_type, std::move(evidence_refs)));
            };
        const auto add_command_capability =
            [](CapabilityBundle &bundle_ref, std::string_view type_name_ref,
               std::string_view capability_type, std::vector<std::string> evidence_refs) {
                append_capability(bundle_ref,
                                  make_capability(type_name_ref, kCapabilityFamilyCommand,
                                                  capability_type, std::move(evidence_refs)));
            };
        const auto add_launching_capability = [&](std::string_view capability_type,
                                                  std::vector<std::string> evidence_refs) {
            append_capability(bundle, make_capability(type_name, kCapabilityFamilyLaunching,
                                                      capability_type, std::move(evidence_refs)));
        };
        const auto add_survivability_capability = [&](std::string_view capability_type,
                                                      std::vector<std::string> evidence_refs) {
            append_capability(bundle, make_capability(type_name, kCapabilityFamilySurvivability,
                                                      capability_type, std::move(evidence_refs)));
        };
        const auto add_doctrine_capability = [&](std::string_view capability_type,
                                                 std::vector<std::string> evidence_refs) {
            append_capability(bundle, make_capability(type_name, kCapabilityFamilyDoctrine,
                                                      capability_type, std::move(evidence_refs)));
        };

        if (!def.sensor_refs.empty()) {
            add_sensing_capability("sensor_refs", {
                                                      make_evidence_ref(type_name, "sensor_refs"),
                                                      make_evidence_ref(type_name, "sensor_ref"),
                                                  });
        }
        if (!def.sensor_ref.empty()) {
            add_sensing_capability("sensor_ref", {
                                                     make_evidence_ref(type_name, "sensor_ref"),
                                                 });
        }
        if (def.has_sensor) {
            add_sensing_capability("inline_sensor",
                                   {
                                       make_evidence_ref(type_name, "sensor_inline"),
                                       make_evidence_ref(type_name, "sensor"),
                                   });
        }
        if (!def.mounted_sensors.mounts.empty()) {
            add_sensing_capability("mounted_sensors",
                                   {
                                       make_evidence_ref(type_name, "mounted_sensors"),
                                   });
        }
        if (def.has_sonar) {
            add_sensing_capability("sonar", {
                                                make_evidence_ref(type_name, "sonar"),
                                            });
        }
        if (!def.mounted_sonars.mounts.empty()) {
            add_sensing_capability("mounted_sonars",
                                   {
                                       make_evidence_ref(type_name, "mounted_sonars"),
                                   });
        }

        if (def.has_ship_platform) {
            add_mobility_capability("ship_platform_mobility",
                                    {
                                        make_evidence_ref(type_name, "ship_platform"),
                                        make_evidence_ref(type_name, "mobility"),
                                    });
            add_survivability_capability("ship_platform_survivability",
                                         {
                                             make_evidence_ref(type_name, "ship_platform"),
                                             make_evidence_ref(type_name, "survivability"),
                                         });
        }
        if (def.has_submarine_platform) {
            add_mobility_capability("submarine_platform_mobility",
                                    {
                                        make_evidence_ref(type_name, "submarine_platform"),
                                        make_evidence_ref(type_name, "mobility"),
                                    });
            add_survivability_capability("submarine_platform_survivability",
                                         {
                                             make_evidence_ref(type_name, "submarine_platform"),
                                             make_evidence_ref(type_name, "survivability"),
                                         });
        }
        if (def.type == UnitType::Ground) {
            add_mobility_capability(
                "ground_mobility_flat_deferred",
                {
                    make_evidence_ref(type_name, "ground_platform"),
                    make_evidence_ref(type_name, "ground_mobility_flat_deferred"),
                    make_evidence_ref(type_name, "movement_behavior_deferred"),
                });
            add_doctrine_capability("land_tactics",
                                    {
                                        make_evidence_ref(type_name, "army_service_profile"),
                                        make_evidence_ref(type_name, "land_tactics"),
                                    });
        }
        if (def.airframe.empty_mass_kg > 0.0 || def.has_flight_model ||
            def.type == UnitType::Aircraft) {
            add_mobility_capability("airframe", {
                                                    make_evidence_ref(type_name, "airframe"),
                                                    make_evidence_ref(type_name, "flight_model"),
                                                });
        }
        if (def.has_landing_gear) {
            add_mobility_capability("landing_gear",
                                    {
                                        make_evidence_ref(type_name, "landing_gear"),
                                    });
        }
        if (def.has_naval_stores) {
            add_survivability_capability("naval_stores",
                                         {
                                             make_evidence_ref(type_name, "naval_stores"),
                                         });
        }
        if (def.has_naval_weapon_system) {
            add_launching_capability("naval_weapon_system",
                                     {
                                         make_evidence_ref(type_name, "naval_weapon_system"),
                                     });
        }
        if (!def.default_loadout.empty()) {
            add_launching_capability("default_loadout",
                                     {
                                         make_evidence_ref(type_name, "default_loadout"),
                                     });
        }
        if (def.has_command_link) {
            add_command_capability(bundle, type_name, "command_link",
                                   {
                                       make_evidence_ref(type_name, "command_link"),
                                   });
        }
        if (def.has_data_link) {
            add_communication_capability(bundle, type_name, "data_link",
                                         {
                                             make_evidence_ref(type_name, "data_link"),
                                             make_evidence_ref(type_name, "data_link_network_id"),
                                         });
        }
        if (def.has_embarked_air_ops) {
            add_doctrine_capability("embarked_air_ops",
                                    {
                                        make_evidence_ref(type_name, "embarked_air_ops"),
                                    });
        }
        if (def.has_ship_platform || def.has_submarine_platform || def.has_naval_weapon_system) {
            add_doctrine_capability("naval_platform_doctrine",
                                    {
                                        make_evidence_ref(type_name, "naval_platform_doctrine"),
                                        make_evidence_ref(type_name, "naval_weapon_system"),
                                    });
        }
        if (def.damage_model.hitboxes.empty() == false || def.health.current_hp > 0.0) {
            add_survivability_capability("health_and_damage_model",
                                         {
                                             make_evidence_ref(type_name, "health"),
                                             make_evidence_ref(type_name, "damage_model"),
                                         });
        }
        if (def.has_aircraft_vulnerability) {
            add_survivability_capability(
                aircraft_vulnerability_has_calibrated_evidence(def.aircraft_vulnerability)
                    ? "aircraft_vulnerability_calibrated_profile"
                    : "aircraft_vulnerability_synthetic_profile",
                {
                    make_evidence_ref(type_name, "damage_model.vulnerability"),
                    aircraft_vulnerability_has_calibrated_evidence(def.aircraft_vulnerability)
                        ? make_evidence_ref(type_name,
                                            "damage_model.vulnerability.calibrated_dataset")
                        : make_evidence_ref(type_name,
                                            "damage_model.vulnerability.synthetic_scaffold"),
                });
        }

        return bundle;
    }

    [[nodiscard]] PlatformCapabilityValidationResult
    validate_platform_capability_bundle_template(std::string_view type_name,
                                                 const UnitDefinition &def) const {
        return runtime::platform_capabilities::validate_capability_bundle(
            build_platform_capability_bundle_template(type_name, def));
    }

    [[nodiscard]] ResolvedPlatformSpawnPlan
    resolve_platform_spawn_plan(std::string_view type_name, const UnitDefinition &def) const {
        using namespace runtime::platform_capabilities;
        using namespace default_unit_factory_detail;

        const CapabilityBundle bundle = build_platform_capability_bundle_template(type_name, def);
        const PlatformCapabilityValidationResult bundle_validation =
            runtime::platform_capabilities::validate_capability_bundle(bundle);

        ResolvedPlatformSpawnPlan plan{};
        plan.plan_id = make_plan_id(type_name);
        plan.source_request_kind = std::string(kPlatformSpawnRequestKindTypeNameProjection);
        plan.source_type_name = std::string(type_name);
        plan.capability_bundle_id = bundle.bundle_id;
        plan.resolved_platform_definition_ref = make_definition_ref(type_name);
        plan.materialization_strategy =
            std::string(kPlatformMaterializationStrategyFactoryProjection);
        plan.template_evidence_ref = bundle.template_evidence_ref;
        plan.resolution_evidence_ref = make_evidence_ref(type_name, "plan_resolution");
        plan.materialization_evidence_ref = make_evidence_ref(type_name, "factory_materialization");
        plan.evidence_refs = bundle.evidence_refs;
        append_unique(plan.evidence_refs, plan.resolution_evidence_ref);
        append_unique(plan.evidence_refs, plan.materialization_evidence_ref);
        plan.resolved_capabilities = bundle.capabilities;
        plan.type_name_projection_preserved = true;
        const std::string loadout_rejection = validate_default_loadout(def);
        if (!loadout_rejection.empty()) {
            plan.admitted = false;
            plan.rejection_reason = loadout_rejection;
            plan.diagnostics_reason = loadout_rejection;
            return plan;
        }
        plan.admitted = bundle_validation.valid;
        if (!bundle_validation.valid) {
            plan.rejection_reason = bundle_validation.rejection_reason;
            plan.diagnostics_reason = bundle_validation.rejection_reason;
            return plan;
        }

        plan.diagnostics_reason = "type_name_to_resolved_platform_spawn_plan";
        return plan;
    }

    [[nodiscard]] PlatformCapabilityValidationResult
    validate_resolved_platform_spawn_plan(std::string_view type_name,
                                          const UnitDefinition &def) const {
        return runtime::platform_capabilities::validate_resolved_platform_spawn_plan(
            resolve_platform_spawn_plan(type_name, def));
    }

    [[nodiscard]] ResolvedPlatformSpawnPlan
    resolve_platform_spawn_plan_for_type_name(std::string_view type_name) const override {
        using namespace runtime::platform_capabilities;
        using namespace default_unit_factory_detail;

        const std::string lookup_name(type_name);
        auto it = definitions_.find(lookup_name);
        if (it != definitions_.end()) {
            return resolve_platform_spawn_plan(type_name, it->second);
        }

        ResolvedPlatformSpawnPlan plan{};
        plan.plan_id = make_plan_id(type_name);
        plan.source_request_kind = std::string(kPlatformSpawnRequestKindTypeNameProjection);
        plan.source_type_name = lookup_name;
        plan.capability_bundle_id = make_bundle_id(type_name);
        plan.type_name_projection_preserved = true;
        plan.admitted = false;
        plan.rejection_reason = "resolved_platform_spawn_plan_type_name_not_found";
        plan.diagnostics_reason = plan.rejection_reason;
        return plan;
    }

    [[nodiscard]] PlatformCapabilityValidationResult
    validate_resolved_platform_spawn_plan_for_type_name(std::string_view type_name) const {
        return runtime::platform_capabilities::validate_resolved_platform_spawn_plan(
            resolve_platform_spawn_plan_for_type_name(type_name));
    }

    const UnitDefinition *get_definition(const std::string &name) const override {
        auto it = definitions_.find(name);
        if (it == definitions_.end()) return nullptr;
        return &it->second;
    }

    flecs::entity spawn(flecs::world &ecs, const std::string &unit_name,
                        const SpawnParams &params) override {
        if (reference_physics_enabled_ && unit_name == "ReferencePhysicsBody") {
            throw runtime::platform_capabilities::PlatformSpawnAdmissionError(
                "reference_physics.explicit_entity_binding_required");
        }
        const auto resolved_spawn_plan = resolve_platform_spawn_plan_for_type_name(unit_name);
        const auto plan_validation =
            runtime::platform_capabilities::validate_resolved_platform_spawn_plan(
                resolved_spawn_plan);
        if (!plan_validation.valid || !resolved_spawn_plan.admitted) {
            const std::string rejection_reason = !plan_validation.valid
                                                     ? plan_validation.rejection_reason
                                                     : resolved_spawn_plan.rejection_reason;
            spdlog::error("Spawn gate rejected type_name {} via resolved platform spawn plan: {}",
                          unit_name,
                          rejection_reason.empty() ? "unspecified_rejection" : rejection_reason);
            return flecs::entity::null();
        }

        return materialize_spawn_plan(ecs, resolved_spawn_plan, params);
    }

    [[nodiscard]] AdmittedSpawnPlan
    admit_spawn_plan(const ResolvedPlatformSpawnPlan &plan) const override {
        namespace reference = runtime::mechanisms::reference_physics;
        namespace platform = runtime::platform_capabilities;
        if (!reference_physics_enabled_ || plan.source_type_name != "ReferencePhysicsBody") {
            return IUnitFactory::admit_spawn_plan(plan);
        }
        const auto validation = platform::validate_resolved_platform_spawn_plan_structure(plan);
        if (!validation.valid || !plan.admitted) {
            throw platform::PlatformSpawnAdmissionError(
                !validation.valid ? validation.rejection_reason : plan.rejection_reason);
        }
        require_factory_plan_semantics(plan);
        // Only this definition has no legacy mass/force/flight systems. Binding
        // motion onto an aircraft would create two writers and is not admitted.
        auto lowered = reference::lower_reference_physics_bindings(plan.mechanism_bindings);
        return mint_admitted_spawn_plan(
            plan, std::make_shared<const reference::ReferencePhysicsSpawnPlan>(std::move(lowered)));
    }

    flecs::entity spawn(flecs::world &ecs, const AdmittedSpawnPlan &admission,
                        const SpawnParams &params) override {
        require_admission_owner(admission);
        if (const auto *reference = admission.reference_physics()) {
            return materialize_reference_physics(ecs, *reference, params);
        }
        return materialize_spawn_plan(ecs, admission.plan(), params);
    }

  private:
    flecs::entity materialize_reference_physics(
        flecs::world &ecs,
        const runtime::mechanisms::reference_physics::ReferencePhysicsSpawnPlan &plan,
        const SpawnParams &params) {
        using namespace runtime::mechanisms::reference_physics;
        const auto reserved = ecs.lookup("__echelon_forge_transfer_reflection_spawn_reservation");
        auto entity = reserved.is_valid() ? reserved : ecs.entity();
        entity
            .set<Transform>(
                {params.x, params.y, params.z, params.heading, params.pitch, params.roll})
            .set<Velocity>({params.vx, params.vy, params.vz})
            .set<Alliance>({params.side})
            .set<KeyEntity>({UnitType::Facility})
            .set<Health>({100.0, 100.0, false, false, false});
        if (reserved.is_valid()) ecs_set_name(ecs.c_ptr(), entity.id(), nullptr);
        stamp_stable_serial(entity);
        if (plan.thermal) {
            entity.set<ThermalModel>(*plan.thermal)
                .set<ThermalState>({plan.thermal->initial_temperature_k, 0})
                .set<ThermalWorkspace>({});
        }
        if (plan.motion) {
            entity.set<MotionModel>(*plan.motion)
                .set<MotionState>(
                    {{params.x, params.y, params.z}, {params.vx, params.vy, params.vz}, 0})
                .set<MotionWorkspace>({});
        }
        return entity;
    }

    flecs::entity materialize_spawn_plan(flecs::world &ecs,
                                         const ResolvedPlatformSpawnPlan &resolved_spawn_plan,
                                         const SpawnParams &params) {
        const auto &unit_name = resolved_spawn_plan.source_type_name;
        auto it = definitions_.find(unit_name);
        if (it == definitions_.end()) {
            spdlog::error("Spawn gate admitted type_name {} but definition lookup failed during "
                          "materialization",
                          unit_name);
            return flecs::entity::null();
        }

        const UnitDefinition &def = it->second;
        double heading_init = params.heading;
        double pitch_init = params.pitch;
        double roll_init = params.roll;

        resolve_spawn_orientation(params, heading_init, pitch_init, roll_init);

        auto reserved_spawn_entity =
            ecs.lookup("__echelon_forge_transfer_reflection_spawn_reservation");
        auto e =
            (reserved_spawn_entity.is_valid() ? reserved_spawn_entity : ecs.entity())
                .set<Transform>({params.x, params.y, params.z, heading_init, pitch_init, roll_init})
                .set<Velocity>({params.vx, params.vy, params.vz})
                .set<Alliance>({params.side})
                .set<KeyEntity>({def.type})
                .set<Health>({def.health.current_hp, def.health.max_hp, def.health.mission_kill,
                              def.health.mobility_kill, def.health.sensor_kill});
        if (reserved_spawn_entity.is_valid()) {
            ecs_set_name(ecs.c_ptr(), e.id(), nullptr);
        }
        stamp_stable_serial(e);
        if (def.has_ground_infantry_capability) {
            e.set<GroundInfantryCapability>(def.ground_infantry_posture);
            if (def.has_ground_infantry_endurance) {
                e.set<GroundInfantryEnduranceProfile>(def.ground_infantry_endurance);
                e.set<GroundInfantryEnduranceState>(
                    make_ground_infantry_endurance_state(def.ground_infantry_endurance));
                e.set<GroundInfantryWorkSample>({});
            }
        }

        attach_spawn_sensor_suite(e, unit_name, def);

        // Modular Dynamics Initialization
        const double stores_kg = spawn_default_loadout_stores(ecs, e, unit_name, def);
        initialize_spawn_mass(e, def, stores_kg);
        const double mil_flow_rate = initialize_spawn_propulsion(e, unit_name, def);
        const double internal_fuel = initialize_spawn_fuel_system(e, def, mil_flow_rate);

        initialize_spawn_ew_suite(e, unit_name, def);
        initialize_spawn_rcs_profile(e, unit_name, def);
        const double empty_mass = initialize_spawn_mass_properties(e, def, internal_fuel);
        initialize_spawn_rigid_body_state(e, def, params, heading_init, pitch_init, roll_init,
                                          internal_fuel, stores_kg, empty_mass);

        initialize_spawn_missile_runtime(e, def, params);
        initialize_spawn_navigation_state(e, params, heading_init, pitch_init, roll_init);
        initialize_spawn_definition_components(e, def);
        initialize_spawn_flight_model_state(e, def, params, heading_init);

        initialize_spawn_damage_model(e, def);
        initialize_spawn_data_link(e, def, params);
        spawn_embarked_helo(ecs, e, unit_name, def, params, heading_init);
        initialize_spawn_logistics_node(e, def);

        return e;
    }

  public:
    bool load_definitions(const std::string &path, std::string *error) override {
        std::vector<UnitDefinition> loaded;
        if (!load_unit_definitions_json(path, loaded, error)) {
            return false;
        }

        if (reference_physics_enabled_ &&
            std::any_of(loaded.begin(), loaded.end(), [](const UnitDefinition &definition) {
                return definition.name == "ReferencePhysicsBody";
            })) {
            if (error) *error = "reference_physics.owner_definition_override_not_admitted";
            return false;
        }

        {
            std::lock_guard<std::mutex> lock(shared_profile_mutex_);
            for (const auto &def : loaded) {
                only_builtin_definitions_ = false;
                definitions_[def.name] = def;
                shared_hitbox_configs_.erase(def.name);
                shared_aircraft_vulnerabilities_.erase(def.name);
                shared_warhead_profiles_.erase(def.name);
                shared_fuze_profiles_.erase(def.name);
            }
        }
        return true;
    }

    [[nodiscard]] bool has_only_builtin_definitions() const noexcept override {
        // Native branch rehydration currently reconstructs only the frozen
        // default profile. Do not silently clone a selected mechanism world
        // into that default factory or omit its model state.
        return only_builtin_definitions_ && !reference_physics_enabled_;
    }

    std::shared_ptr<const HitboxConfig>
    resolve_catalog_hitbox_config(const std::string &unit_name) const override {
        auto it = definitions_.find(unit_name);
        if (it == definitions_.end()) {
            return nullptr;
        }
        return resolve_shared_hitbox_config(it->second);
    }

    std::shared_ptr<const AircraftVulnerabilityProfile>
    resolve_catalog_aircraft_vulnerability(const std::string &unit_name) const override {
        auto it = definitions_.find(unit_name);
        if (it == definitions_.end()) {
            return nullptr;
        }
        return resolve_shared_aircraft_vulnerability(it->second);
    }

    std::shared_ptr<const WarheadProfile>
    resolve_catalog_warhead_profile(const std::string &unit_name) const override {
        auto it = definitions_.find(unit_name);
        if (it == definitions_.end()) {
            return nullptr;
        }
        return resolve_shared_warhead_profile(it->second);
    }

    std::shared_ptr<const FuzeProfile>
    resolve_catalog_fuze_profile(const std::string &unit_name) const override {
        auto it = definitions_.find(unit_name);
        if (it == definitions_.end()) {
            return nullptr;
        }
        return resolve_shared_fuze_profile(it->second);
    }

  private:
    [[nodiscard]] std::string validate_default_loadout(const UnitDefinition &def) const {
        if (def.default_loadout.empty()) {
            return {};
        }

        std::unordered_set<int> hardpoint_ids;
        std::unordered_map<int, double> hardpoint_capacities;
        hardpoint_ids.reserve(def.hardpoints.size());
        hardpoint_capacities.reserve(def.hardpoints.size());
        for (const auto &hardpoint : def.hardpoints) {
            if (hardpoint.station_id <= 0) {
                return "platform.native_hardpoint_invalid_station";
            }
            if (!hardpoint_ids.insert(hardpoint.station_id).second) {
                return "platform.native_hardpoint_duplicate:" +
                       std::to_string(hardpoint.station_id);
            }
            hardpoint_capacities.emplace(hardpoint.station_id, hardpoint.capacity_kg);
        }

        // Match materialization order so the first rejection is portable across
        // standard libraries and JSON traversal order.
        std::vector<std::pair<int, std::vector<std::string>>> stations(def.default_loadout.begin(),
                                                                       def.default_loadout.end());
        std::sort(stations.begin(), stations.end(),
                  [](const auto &lhs, const auto &rhs) { return lhs.first < rhs.first; });
        for (const auto &[station, module_names] : stations) {
            if (station <= 0) {
                return "platform.native_loadout_invalid_station";
            }
            if (!hardpoint_ids.contains(station)) {
                return "platform.native_loadout_hardpoint_missing:" + std::to_string(station);
            }
            const double capacity_kg = hardpoint_capacities.at(station);
            if (!std::isfinite(capacity_kg) || capacity_kg <= 0.0) {
                return "platform.native_hardpoint_capacity_invalid:" + std::to_string(station);
            }
            if (module_names.empty()) {
                return "platform.native_loadout_stores_empty:" + std::to_string(station);
            }

            double station_load_kg = 0.0;
            for (const auto &module_name : module_names) {
                const auto module_it = definitions_.find(module_name);
                if (module_name.empty() || module_it == definitions_.end()) {
                    return "platform.native_loadout_module_missing:" + std::to_string(station) +
                           ":" + module_name;
                }
                // Every materialized store is a Missile and resolves through
                // the maintained launch service's Missile contract.
                if (module_it->second.type != UnitType::Missile) {
                    return "platform.native_loadout_module_type_incompatible:" +
                           std::to_string(station) + ":" + module_name;
                }
                const double store_mass_kg = module_it->second.mass_kg;
                if (!std::isfinite(store_mass_kg) || store_mass_kg <= 0.0) {
                    return "platform.native_loadout_module_mass_invalid:" +
                           std::to_string(station) + ":" + module_name;
                }
                station_load_kg += store_mass_kg;
            }
            if (!std::isfinite(station_load_kg) || station_load_kg > capacity_kg) {
                return "platform.native_loadout_capacity_exceeded:" + std::to_string(station);
            }
        }
        return {};
    }

    std::unordered_map<std::string, UnitDefinition> definitions_;
    mutable std::mutex shared_profile_mutex_;
    mutable std::unordered_map<std::string, std::shared_ptr<const HitboxConfig>>
        shared_hitbox_configs_;
    mutable std::unordered_map<std::string, std::shared_ptr<const AircraftVulnerabilityProfile>>
        shared_aircraft_vulnerabilities_;
    mutable std::unordered_map<std::string, std::shared_ptr<const WarheadProfile>>
        shared_warhead_profiles_;
    mutable std::unordered_map<std::string, std::shared_ptr<const FuzeProfile>>
        shared_fuze_profiles_;
    mutable std::shared_ptr<const HitboxConfig> shared_ground_bootstrap_hitbox_;
    bool only_builtin_definitions_ = true;
    const bool reference_physics_enabled_ = false;

    std::shared_ptr<const HitboxConfig>
    resolve_shared_hitbox_config(const UnitDefinition &def) const {
        if (def.shared_damage_model) {
            return def.shared_damage_model;
        }
        std::lock_guard<std::mutex> lock(shared_profile_mutex_);
        auto it = shared_hitbox_configs_.find(def.name);
        if (it != shared_hitbox_configs_.end() && it->second) {
            return it->second;
        }
        if (!def.damage_model.hitboxes.empty()) {
            auto shared = std::make_shared<const HitboxConfig>(def.damage_model);
            shared_hitbox_configs_[def.name] = shared;
            return shared;
        }
        if (def.airframe.length_m > 0.0) {
            auto shared =
                std::make_shared<const HitboxConfig>(generate_default_hitboxes(def.airframe));
            shared_hitbox_configs_[def.name] = shared;
            return shared;
        }
        if (def.type == UnitType::Ground) {
            if (!shared_ground_bootstrap_hitbox_) {
                HitboxConfig whole_body;
                Hitbox whole_body_hitbox{};
                whole_body_hitbox.id = 0;
                whole_body_hitbox.offset_x = 0.0;
                whole_body_hitbox.offset_y = 0.0;
                whole_body_hitbox.offset_z = 0.0;
                whole_body_hitbox.dim_l = 2.0;
                whole_body_hitbox.dim_w = 2.0;
                whole_body_hitbox.dim_h = 2.0;
                whole_body_hitbox.armor_mm = 0.0;
                whole_body.hitboxes.push_back(whole_body_hitbox);
                shared_ground_bootstrap_hitbox_ =
                    std::make_shared<const HitboxConfig>(std::move(whole_body));
            }
            return shared_ground_bootstrap_hitbox_;
        }
        return nullptr;
    }

    std::shared_ptr<const AircraftVulnerabilityProfile>
    resolve_shared_aircraft_vulnerability(const UnitDefinition &def) const {
        if (!def.has_aircraft_vulnerability) {
            return nullptr;
        }
        if (def.shared_aircraft_vulnerability) {
            return def.shared_aircraft_vulnerability;
        }
        std::lock_guard<std::mutex> lock(shared_profile_mutex_);
        auto it = shared_aircraft_vulnerabilities_.find(def.name);
        if (it != shared_aircraft_vulnerabilities_.end() && it->second) {
            return it->second;
        }
        auto shared =
            std::make_shared<const AircraftVulnerabilityProfile>(def.aircraft_vulnerability);
        shared_aircraft_vulnerabilities_[def.name] = shared;
        return shared;
    }

    std::shared_ptr<const WarheadProfile>
    resolve_shared_warhead_profile(const UnitDefinition &def) const {
        if (def.type != UnitType::Missile && !def.has_missile_tuning) {
            return nullptr;
        }
        std::lock_guard<std::mutex> lock(shared_profile_mutex_);
        auto it = shared_warhead_profiles_.find(def.name);
        if (it != shared_warhead_profiles_.end() && it->second) {
            return it->second;
        }
        const double fuse_distance =
            def.has_missile_tuning
                ? default_factory_positive_or(def.missile_tuning.fuse_distance, 300.0)
                : 300.0;
        const double damage = def.has_missile_tuning
                                  ? default_factory_positive_or(def.missile_tuning.damage, 120.0)
                                  : 120.0;
        WarheadProfile normalized = def.has_missile_tuning && def.missile_tuning.has_warhead_profile
                                        ? def.missile_tuning.warhead_profile
                                        : make_synthetic_warhead_profile(damage, fuse_distance);
        if (!std::isfinite(normalized.lethal_radius_m)) {
            normalized.lethal_radius_m = fuse_distance;
        }
        if (!std::isfinite(normalized.damage_scalar)) {
            normalized.damage_scalar = damage;
            normalized.damage_scalar_synthetic = true;
        }
        auto shared = std::make_shared<const WarheadProfile>(std::move(normalized));
        shared_warhead_profiles_[def.name] = shared;
        return shared;
    }

    std::shared_ptr<const FuzeProfile>
    resolve_shared_fuze_profile(const UnitDefinition &def) const {
        if (def.type != UnitType::Missile && !def.has_missile_tuning) {
            return nullptr;
        }
        std::lock_guard<std::mutex> lock(shared_profile_mutex_);
        auto it = shared_fuze_profiles_.find(def.name);
        if (it != shared_fuze_profiles_.end() && it->second) {
            return it->second;
        }
        const double fuse_distance =
            def.has_missile_tuning
                ? default_factory_positive_or(def.missile_tuning.fuse_distance, 300.0)
                : 300.0;
        FuzeProfile normalized = def.has_missile_tuning && def.missile_tuning.has_fuze_profile
                                     ? def.missile_tuning.fuze_profile
                                     : make_synthetic_fuze_profile(fuse_distance);
        if (!std::isfinite(normalized.trigger_radius_m)) {
            normalized.trigger_radius_m = fuse_distance;
        }
        normalized.delay_s = std::max(0.0, normalized.delay_s);
        normalized.reliability = std::clamp(normalized.reliability, 0.0, 1.0);
        auto shared = std::make_shared<const FuzeProfile>(std::move(normalized));
        shared_fuze_profiles_[def.name] = shared;
        return shared;
    }

    static void resolve_spawn_orientation(const SpawnParams &params, double &heading_init,
                                          double &pitch_init, double roll_init) {
        // Only infer if heading is exactly 0 and velocity is significant?
        // Or trust the caller?
        // Let's trust the caller. If they want to align with velocity, they should calculate it.
        // However, existing code might define 0.
        // Let's keep the velocity inference ONLY if all angles are 0?
        if (std::abs(heading_init) < 1e-6 && std::abs(pitch_init) < 1e-6 &&
            std::abs(roll_init) < 1e-6) {
            double h_speed_sq = params.vx * params.vx + params.vy * params.vy;
            if (h_speed_sq > 1e-12) {
                double math_deg =
                    std::atan2(params.vy, params.vx) * 180.0 / std::numbers::pi_v<double>;
                heading_init = default_factory_math_deg_to_nav_deg(math_deg);
                // Pitch from vertical velocity?
                double speed = std::sqrt(h_speed_sq + params.vz * params.vz);
                if (speed > 1e-3) {
                    double pitch_arg = params.vz / speed;
                    pitch_arg = std::clamp(pitch_arg, -1.0, 1.0);
                    pitch_init = std::asin(pitch_arg) * 180.0 / std::numbers::pi_v<double>;
                }
            }
        }
    }

    void attach_spawn_sensor_suite(flecs::entity &e, const std::string &unit_name,
                                   const UnitDefinition &def) const {
        auto attach_sensor_mount = [&](const Sensor &sensor, const std::string &label) {
            MountedSensors *mounted = e.get_mut<MountedSensors>();
            if (!mounted) {
                e.set<MountedSensors>({});
                mounted = e.get_mut<MountedSensors>();
            }
            mounted->mounts.push_back(SensorMount{sensor, label});
            e.modified<MountedSensors>();
        };
        auto attach_sensor_compat = [&](const Sensor &sensor, const std::string &label) {
            if (!e.has<Sensor>()) {
                e.set<Sensor>(sensor);
            } else {
                attach_sensor_mount(sensor, label);
            }
        };
        auto attach_sonar_mount = [&](const Sonar &sonar, const std::string &label) {
            MountedSonars *mounted = e.get_mut<MountedSonars>();
            if (!mounted) {
                e.set<MountedSonars>({});
                mounted = e.get_mut<MountedSonars>();
            }
            mounted->mounts.push_back(SonarMount{sonar, label});
            e.modified<MountedSonars>();
        };
        auto attach_sonar_compat = [&](const Sonar &sonar, const std::string &label) {
            if (!e.has<Sonar>()) {
                e.set<Sonar>(sonar);
            } else {
                attach_sonar_mount(sonar, label);
            }
        };

        bool attached_any_sensor = false;
        if (!def.sensor_refs.empty()) {
            for (const auto &sensor_ref_name : def.sensor_refs) {
                auto s_it = definitions_.find(sensor_ref_name);
                if (s_it == definitions_.end()) {
                    spdlog::warn("Unit {} references unknown sensor {}", unit_name,
                                 sensor_ref_name);
                    continue;
                }
                attach_sensor_compat(s_it->second.sensor, sensor_ref_name);
                attached_any_sensor = true;
            }
        }
        if (!def.sensor_ref.empty()) {
            auto s_it = definitions_.find(def.sensor_ref);
            if (s_it != definitions_.end()) {
                const UnitDefinition &sensor_def = s_it->second;
                attach_sensor_compat(sensor_def.sensor, def.sensor_ref);
                attached_any_sensor = true;
            } else {
                spdlog::warn("Unit {} references unknown sensor {}", unit_name, def.sensor_ref);
            }
        } else if (def.has_sensor) {
            attach_sensor_compat(def.sensor, "inline_sensor");
            attached_any_sensor = true;
        }
        if (!def.mounted_sensors.mounts.empty()) {
            for (const auto &mount : def.mounted_sensors.mounts) {
                attach_sensor_compat(mount.sensor, mount.label);
            }
            attached_any_sensor = true;
        }
        if (attached_any_sensor) {
            e.set<ContactList>({});
        }
        bool attached_any_sonar = false;
        if (def.has_sonar) {
            attach_sonar_compat(def.sonar, "inline_sonar");
            attached_any_sonar = true;
        }
        if (!def.mounted_sonars.mounts.empty()) {
            for (const auto &mount : def.mounted_sonars.mounts) {
                attach_sonar_compat(mount.sonar, mount.label);
            }
            attached_any_sonar = true;
        }
        if (attached_any_sonar && !e.has<ContactList>()) {
            e.set<ContactList>({});
        }
    }

    double spawn_default_loadout_stores(flecs::world &ecs, flecs::entity &e,
                                        const std::string &unit_name,
                                        const UnitDefinition &def) const {
        double stores_kg = 0.0;
        if (!def.default_loadout.empty()) {
            // `default_loadout` is an unordered_map whose iteration order differs between
            // standard libraries. Station munitions are created, and therefore stamped, in
            // ascending station order so creation order is portable (P1 E1).
            std::vector<std::pair<int, std::vector<std::string>>> stations(
                def.default_loadout.begin(), def.default_loadout.end());
            std::sort(stations.begin(), stations.end(),
                      [](const auto &lhs, const auto &rhs) { return lhs.first < rhs.first; });
            for (const auto &[station, weapon_names] : stations) {
                for (std::size_t store_index = 0; store_index < weapon_names.size();
                     ++store_index) {
                    const auto &weapon_name = weapon_names[store_index];
                    const auto w_it = definitions_.find(weapon_name);
                    if (w_it == definitions_.end()) {
                        spdlog::warn("Unit {} references unknown weapon {}", unit_name,
                                     weapon_name);
                        continue;
                    }
                    stores_kg += w_it->second.mass_kg;

                    // Preserve the historic name for the first store. Additional
                    // stores use a stable suffix so launch resolution selects the
                    // matching definition in this station's ordered store list.
                    std::string mun_name = unit_name + "_Stn_" + std::to_string(station);
                    if (store_index > 0) {
                        mun_name += "_Store_" + std::to_string(store_index + 1);
                    }
                    ecs_entity_desc_t mun_desc = {};
                    mun_desc.name = mun_name.c_str();
                    mun_desc.parent = e.id();
                    mun_desc.sep = "::";
                    mun_desc.root_sep = "::";
                    auto m_e = ecs.entity(ecs_entity_init(ecs.c_ptr(), &mun_desc));
                    m_e.set<Munition>({station, false})
                        .set<KeyEntity>({w_it->second.type})
                        .set<Mass>({w_it->second.mass_kg, 0, 0});
                    stamp_stable_serial(m_e);
                }
            }
        }
        return stores_kg;
    }

    static void initialize_spawn_mass(flecs::entity &e, const UnitDefinition &def,
                                      double stores_kg) {
        // Initialize Mass
        // If airframe data is present (non-zero), use it. otherwise fallback to 0 (or legacy
        // handling?)
        if (def.has_ship_platform && def.ship_platform.displacement_full_load_kg > 0.0) {
            e.set<Mass>({def.ship_platform.displacement_full_load_kg, 0.0, stores_kg});
        } else if (def.has_submarine_platform &&
                   def.submarine_platform.submerged_displacement_kg > 0.0) {
            e.set<Mass>({def.submarine_platform.submerged_displacement_kg, 0.0, stores_kg});
        } else if (def.airframe.empty_mass_kg > 0) {
            e.set<Mass>({def.airframe.empty_mass_kg, def.airframe.max_fuel_kg, stores_kg});
        } else if (def.type == UnitType::Aircraft || def.has_flight_model) {
            // Fallback Mass
            e.set<Mass>({10000.0, 3000.0, stores_kg});
        }
    }

    double initialize_spawn_propulsion(flecs::entity &e, const std::string &unit_name,
                                       const UnitDefinition &def) const {
        // Initialize Logistics Variables
        double mil_flow_rate = 2.0;

        // Initialize Propulsion
        if (!def.engine_ref.empty()) {
            auto eng_it = definitions_.find(def.engine_ref);
            if (eng_it != definitions_.end()) {
                const auto &eng_data = eng_it->second.engine_data;
                e.set<InstrumentState>({});
                e.set<Propulsion>({eng_data.mil_thrust_n, eng_data.ab_thrust_n, 0.0, false});

                if (eng_data.has_tuning) {
                    EngineTuning tuning = eng_data.tuning;
                    tuning.enabled = true;
                    if (tuning.mil_thrust_n <= 1.0) {
                        tuning.mil_thrust_n = eng_data.mil_thrust_n;
                    }
                    if (tuning.ab_thrust_n <= tuning.mil_thrust_n) {
                        tuning.ab_thrust_n = std::max(eng_data.ab_thrust_n, tuning.mil_thrust_n);
                    }
                    if (tuning.tsfc_mil_kg_per_nh <= 0.0 && eng_data.sfc_mil > 0.0) {
                        tuning.tsfc_mil_kg_per_nh = eng_data.sfc_mil;
                    }
                    if (tuning.tsfc_ab_kg_per_nh <= 0.0 && eng_data.sfc_ab > 0.0) {
                        tuning.tsfc_ab_kg_per_nh = eng_data.sfc_ab;
                    }
                    e.set<EngineTuning>(tuning);
                }

                if (eng_data.sfc_mil > 0.0 && eng_data.mil_thrust_n > 0.0) {
                    mil_flow_rate = (eng_data.mil_thrust_n * eng_data.sfc_mil) / 3600.0;
                }
            } else {
                spdlog::warn("Unit {} references unknown engine {}", unit_name, def.engine_ref);
            }
        } else if (def.type == UnitType::Aircraft || def.has_flight_model) {
            // Fallback Generic Propulsion
            e.set<Propulsion>({40000.0, 70000.0, 0.0, false});
        }
        if (def.airframe.has_tuning) {
            AeroTuning tuning = def.airframe.tuning;
            tuning.enabled = true;
            e.set<AeroTuning>(tuning);
        }
        if (def.type == UnitType::Aircraft || def.has_flight_model) {
            e.set<StallState>(def.has_stall_state ? def.stall_state : StallState{});
        }
        return mil_flow_rate;
    }

    static double initialize_spawn_fuel_system(flecs::entity &e, const UnitDefinition &def,
                                               double mil_flow_rate) {
        double ab_mult = 3.0;
        double internal_fuel = (def.airframe.max_fuel_kg > 0) ? def.airframe.max_fuel_kg : 0.0;
        if (def.type == UnitType::Aircraft || def.has_flight_model || internal_fuel > 0.0) {
            if (const Propulsion *propulsion = e.get<Propulsion>()) {
                if (propulsion->mil_thrust_n > 0.0) {
                    if (const EngineTuning *tuning = e.get<EngineTuning>()) {
                        if (tuning->tsfc_mil_kg_per_nh > 0.0) {
                            mil_flow_rate =
                                (propulsion->mil_thrust_n * tuning->tsfc_mil_kg_per_nh) / 3600.0;
                        }
                        if (tuning->tsfc_mil_kg_per_nh > 1.0e-9) {
                            ab_mult = std::max(1.0, tuning->tsfc_ab_kg_per_nh /
                                                        tuning->tsfc_mil_kg_per_nh);
                        }
                    }
                }
            }
            e.set<FuelSystem>({internal_fuel, // Current
                               internal_fuel, // Max
                               0.0, 0.0,      // External
                               0.0, false,    // State
                               mil_flow_rate, ab_mult});
        }
        return internal_fuel;
    }

    void initialize_spawn_ew_suite(flecs::entity &e, const std::string &unit_name,
                                   const UnitDefinition &def) const {
        // Initialize EW Suite
        if (!def.ew_suite_ref.empty()) {
            auto ew_it = definitions_.find(def.ew_suite_ref);
            if (ew_it != definitions_.end()) {
                const auto &ew_def = ew_it->second;
                e.set<RWR>(ew_def.rwr_data);
                e.set<ESMReceiver>(ew_def.esm_data);
                e.set<Jammer>(ew_def.jammer_data);
                e.set<Countermeasures>(ew_def.cms_data);
            } else {
                spdlog::warn("Unit {} references unknown EW suite {}", unit_name, def.ew_suite_ref);
            }
        } else {
            // Defaults or Minimal
            e.set<RWR>({-80.0, {}, {}, {}, false});
            e.set<ESMReceiver>({-85.0, 250000.0, true, {}});
            e.set<Jammer>({false, 0.0, 0.0, JammingType::NoiseBarrage, 0.0});
            e.set<Countermeasures>({0, 0, 1.0, -1.0, -1.0, -1.0, false});
        }
        if (def.has_esm_data) {
            e.set<ESMReceiver>(def.esm_data);
        }
    }

    void initialize_spawn_rcs_profile(flecs::entity &e, const std::string &unit_name,
                                      const UnitDefinition &def) const {
        // Initialize RCS Profile
        if (!def.rcs_profile_ref.empty()) {
            auto rcs_it = definitions_.find(def.rcs_profile_ref);
            if (rcs_it != definitions_.end()) {
                e.set<RCSProfile>(rcs_it->second.rcs_data);
            } else {
                spdlog::warn("Unit {} references unknown RCS profile {}", unit_name,
                             def.rcs_profile_ref);
            }
        } else {
            // Fallback
            e.set<RCSProfile>({5.0, 5.0, 5.0});
        }
    }

    static double initialize_spawn_mass_properties(flecs::entity &e, const UnitDefinition &def,
                                                   double internal_fuel) {
        // Initialize MassProperties
        double empty_mass = (def.airframe.empty_mass_kg > 0) ? def.airframe.empty_mass_kg : 10000.0;
        if (def.has_ship_platform && def.ship_platform.displacement_full_load_kg > 0.0) {
            empty_mass = def.ship_platform.displacement_full_load_kg;
        } else if (def.has_submarine_platform &&
                   def.submarine_platform.submerged_displacement_kg > 0.0) {
            empty_mass = def.submarine_platform.submerged_displacement_kg;
        }
        double drag_coef =
            (def.airframe.drag_coefficient > 0) ? def.airframe.drag_coefficient : 0.02;
        double ref_area = (def.airframe.reference_area > 0) ? def.airframe.reference_area : 30.0;
        double span_m = (def.airframe.wingspan_m > 1.0) ? def.airframe.wingspan_m : 10.0;
        if (def.has_ship_platform && def.ship_platform.beam_m > 0.0) {
            ref_area = std::max(1.0, def.ship_platform.length_m * def.ship_platform.draft_m);
            span_m = def.ship_platform.beam_m;
        } else if (def.has_submarine_platform && def.submarine_platform.beam_m > 0.0) {
            ref_area =
                std::max(1.0, def.submarine_platform.length_m * def.submarine_platform.draft_m);
            span_m = def.submarine_platform.beam_m;
        }
        double chord_m = (span_m > 1.0) ? (ref_area / span_m) : 3.0;
        e.set<MassProperties>({empty_mass,
                               empty_mass + internal_fuel, // Initial Total
                               drag_coef, drag_coef, ref_area, span_m, chord_m});
        return empty_mass;
    }

    static void initialize_spawn_rigid_body_state(flecs::entity &e, const UnitDefinition &def,
                                                  const SpawnParams &params, double heading_init,
                                                  double pitch_init, double roll_init,
                                                  double internal_fuel, double stores_kg,
                                                  double empty_mass) {
        if (def.type != UnitType::Ship && def.type != UnitType::Submarine) {
            e.set<ForceAccumulator>({});
            if (def.type != UnitType::Missile) {
                e.set<AeroState>({});
            }
        }

        if (def.type != UnitType::Missile) {
            // Initialize InstrumentState with valid starting values
            InstrumentState initial_instruments{};
            initial_instruments.heading_deg = heading_init;
            initial_instruments.pitch_deg = pitch_init;
            initial_instruments.roll_deg = roll_init;
            initial_instruments.alt_baro_m = params.z;
            initial_instruments.alt_radar_m = params.z; // Assume flat ground for init
            initial_instruments.ias_mps =
                std::sqrt(params.vx * params.vx + params.vy * params.vy + params.vz * params.vz);
            initial_instruments.fuel_internal_kg = internal_fuel;
            initial_instruments.fuel_external_kg = 0.0;
            initial_instruments.gear_pos = 1.0f;
            e.set<InstrumentState>(initial_instruments);
        }

        // Inertia: approximate from airframe geometry for aircraft.
        // The previous fixed inertia was far too small for fighter-sized masses, producing
        // unrealistically high yaw/roll accelerations on the ground (e.g., excessive weathervaning
        // in crosswind).
        Inertia inertia_guess{30000.0, 50000.0, 60000.0}; // legacy minimums (kg*m^2)
        if (def.type == UnitType::Aircraft) {
            const double m_total = std::max(1.0, empty_mass + internal_fuel + stores_kg);
            const double l_m = (def.airframe.length_m > 1.0) ? def.airframe.length_m : 15.0;
            const double b_m = (def.airframe.wingspan_m > 1.0) ? def.airframe.wingspan_m : 10.0;
            const double h_m = (def.airframe.height_m > 0.5) ? def.airframe.height_m : 5.0;

            // Box inertia scaled down to reflect centralized mass distribution (engines/fuel near
            // CG). Scale chosen to keep fighter Izz on the order of 1e5 kg*m^2.
            constexpr double kInertiaScale = 0.5;
            const double m_over_12 = m_total / 12.0;
            const double ixx = kInertiaScale * m_over_12 * (b_m * b_m + h_m * h_m);
            const double iyy = kInertiaScale * m_over_12 * (l_m * l_m + h_m * h_m);
            const double izz = kInertiaScale * m_over_12 * (l_m * l_m + b_m * b_m);

            inertia_guess.ixx = std::max(inertia_guess.ixx, ixx);
            inertia_guess.iyy = std::max(inertia_guess.iyy, iyy);
            inertia_guess.izz = std::max(inertia_guess.izz, izz);
        }
        if (def.type != UnitType::Ship && def.type != UnitType::Submarine) {
            e.set<Inertia>(inertia_guess);
            e.set<AngularVelocity>({0.0, 0.0, 0.0});
        } else if (def.has_ship_platform) {
            // Ship yaw rate state of the maneuvering law (ShipMotion). Ships carry
            // no Inertia or ForceAccumulator, so no rigid-body integrator reads it.
            e.set<AngularVelocity>({0.0, 0.0, 0.0});
        }
        if (def.type != UnitType::Ship && def.type != UnitType::Submarine) {
            e.set<GroundState>({false, 0.0}); // Initialize Ground Contact
            e.set<GearState>({true, 0.0, false, 0.0,
                              true}); // gear_down, stress, collapsed, stress_rate, on_runway
        }
    }

    static Missile make_spawn_missile_runtime(const UnitDefinition &def, double missile_max_speed,
                                              double missile_turn_rate, double seeker_fov_deg,
                                              double seeker_lock_range, double current_speed_mps,
                                              double current_time) {
        Missile missile_runtime{
            0,
            0,
            missile_max_speed,
            missile_turn_rate,
            def.has_missile_tuning
                ? default_factory_positive_or(def.missile_tuning.fuse_distance, 300.0)
                : 300.0,
            def.has_missile_tuning ? default_factory_positive_or(def.missile_tuning.damage, 120.0)
                                   : 120.0,
            seeker_fov_deg,
            seeker_lock_range,
            def.has_missile_tuning
                ? default_factory_nonnegative_or(def.missile_tuning.guidance_delay_s, 0.0)
                : 0.0,
            def.has_missile_tuning
                ? default_factory_nonnegative_or(def.missile_tuning.guidance_update_period_s, 0.0)
                : 0.0,
            -1.0,
            current_time,
            def.has_missile_tuning
                ? default_factory_positive_or(def.missile_tuning.max_flight_time_s, 15.0)
                : 15.0,
            def.has_missile_tuning ? default_factory_positive_or(def.missile_tuning.nav_gain, 3.0)
                                   : 3.0,
            true};
        missile_runtime.apn_target_accel_gain =
            def.has_missile_tuning ? default_factory_nonnegative_or(
                                         def.missile_tuning.apn_target_accel_gain,
                                         MissileGuidanceDefaults::kDefaultApnTargetAccelGain)
                                   : MissileGuidanceDefaults::kDefaultApnTargetAccelGain;
        missile_runtime.pn_los_rate_source =
            def.has_missile_tuning && def.missile_tuning.pn_los_rate_source ==
                                          static_cast<int>(MissilePnLosRateSource::WorldLosHistory)
                ? static_cast<int>(MissilePnLosRateSource::WorldLosHistory)
                : MissileGuidanceDefaults::kDefaultPnLosRateSource;
        missile_runtime.target_kinematics_estimator =
            def.has_missile_tuning &&
                    (def.missile_tuning.target_kinematics_estimator ==
                         static_cast<int>(MissileTargetKinematicsEstimator::WorldCv) ||
                     def.missile_tuning.target_kinematics_estimator ==
                         static_cast<int>(MissileTargetKinematicsEstimator::WorldCva))
                ? def.missile_tuning.target_kinematics_estimator
                : MissileGuidanceDefaults::kDefaultTargetKinematicsEstimator;
        missile_runtime.capture_guidance_mode =
            def.has_missile_tuning && def.missile_tuning.capture_guidance_mode ==
                                          static_cast<int>(MissileCaptureGuidanceMode::Disabled)
                ? static_cast<int>(MissileCaptureGuidanceMode::Disabled)
                : MissileGuidanceDefaults::kDefaultCaptureGuidanceMode;
        missile_runtime.target_tracker_alpha =
            def.has_missile_tuning && std::isfinite(def.missile_tuning.target_tracker_alpha)
                ? std::clamp(def.missile_tuning.target_tracker_alpha, 0.0, 1.0)
                : MissileGuidanceDefaults::kWorldCvTrackerAlpha;
        missile_runtime.target_tracker_beta =
            def.has_missile_tuning && std::isfinite(def.missile_tuning.target_tracker_beta)
                ? std::clamp(def.missile_tuning.target_tracker_beta, 0.0, 2.0)
                : MissileGuidanceDefaults::kWorldCvTrackerBeta;
        missile_runtime.target_tracker_gamma =
            def.has_missile_tuning && std::isfinite(def.missile_tuning.target_tracker_gamma)
                ? std::clamp(def.missile_tuning.target_tracker_gamma, 0.0, 1.0)
                : MissileGuidanceDefaults::kWorldCvaTrackerGamma;
        missile_runtime.runtime_initialized = true;
        missile_runtime.seeker_has_valid_track = false;
        missile_runtime.seeker_has_range = false;
        missile_runtime.seeker_mode = static_cast<int>(MissileSeekerMode::Ballistic);
        missile_runtime.filtered_bearing_deg = 0.0;
        missile_runtime.filtered_elevation_deg = 0.0;
        missile_runtime.filtered_range_m = 0.0;
        missile_runtime.filtered_closing_speed_mps = 0.0;
        missile_runtime.bearing_rate_deg_s = 0.0;
        missile_runtime.elevation_rate_deg_s = 0.0;
        missile_runtime.last_track_time_s = -1.0;
        missile_runtime.track_memory_timeout_s =
            def.has_missile_tuning
                ? default_factory_nonnegative_or(def.missile_tuning.track_break_time_s,
                                                 MissileGuidanceDefaults::kTrackMemoryTimeoutS)
                : MissileGuidanceDefaults::kTrackMemoryTimeoutS;
        missile_runtime.current_speed_mps = current_speed_mps;
        missile_runtime.commanded_lateral_accel_mps2 = 0.0;
        missile_runtime.commanded_lateral_accel_x_mps2 = 0.0;
        missile_runtime.commanded_lateral_accel_y_mps2 = 0.0;
        missile_runtime.commanded_lateral_accel_z_mps2 = 0.0;
        missile_runtime.achieved_lateral_accel_mps2 = 0.0;
        missile_runtime.autopilot_filter_state_mps2 = 0.0;
        missile_runtime.autopilot_rate_state_mps3 = 0.0;
        missile_runtime.autopilot_actuator_state_mps2 = 0.0;
        return missile_runtime;
    }

    static void apply_spawn_missile_guidance_tuning(Missile &missile_runtime,
                                                    const UnitDefinition &def,
                                                    double missile_turn_rate, double current_time) {
        missile_runtime.boost_duration_s =
            def.has_missile_tuning
                ? default_factory_nonnegative_or(def.missile_tuning.boost_time_s,
                                                 MissileGuidanceDefaults::kBoostTimeS)
                : MissileGuidanceDefaults::kBoostTimeS;
        missile_runtime.sustain_duration_s =
            def.has_missile_tuning
                ? default_factory_nonnegative_or(def.missile_tuning.sustain_time_s,
                                                 MissileGuidanceDefaults::kSustainTimeS)
                : MissileGuidanceDefaults::kSustainTimeS;
        missile_runtime.burnout_time_s =
            current_time + missile_runtime.boost_duration_s + missile_runtime.sustain_duration_s;
        missile_runtime.guidance_bearing_filter_tau_s =
            def.has_missile_tuning
                ? default_factory_nonnegative_or(def.missile_tuning.bearing_filter_tau_s,
                                                 MissileGuidanceDefaults::kTrackFilterTauS)
                : MissileGuidanceDefaults::kTrackFilterTauS;
        missile_runtime.guidance_elevation_filter_tau_s =
            def.has_missile_tuning
                ? default_factory_nonnegative_or(def.missile_tuning.elevation_filter_tau_s,
                                                 MissileGuidanceDefaults::kTrackFilterTauS)
                : MissileGuidanceDefaults::kTrackFilterTauS;
        missile_runtime.guidance_range_filter_tau_s =
            def.has_missile_tuning
                ? default_factory_nonnegative_or(def.missile_tuning.range_filter_tau_s,
                                                 MissileGuidanceDefaults::kTrackFilterTauS)
                : MissileGuidanceDefaults::kTrackFilterTauS;
        missile_runtime.guidance_boost_thrust_n = def.has_missile_tuning
                                                      ? def.missile_tuning.boost_thrust_n
                                                      : std::numeric_limits<double>::quiet_NaN();
        missile_runtime.guidance_sustain_thrust_n = def.has_missile_tuning
                                                        ? def.missile_tuning.sustain_thrust_n
                                                        : std::numeric_limits<double>::quiet_NaN();
        missile_runtime.guidance_cd0_subsonic = def.has_missile_tuning
                                                    ? def.missile_tuning.cd0_subsonic
                                                    : MissileGuidanceDefaults::kCd0Subsonic;
        missile_runtime.guidance_cd0_supersonic = def.has_missile_tuning
                                                      ? def.missile_tuning.cd0_supersonic
                                                      : MissileGuidanceDefaults::kCd0Supersonic;
        missile_runtime.guidance_induced_drag_k =
            def.has_missile_tuning
                ? default_factory_nonnegative_or(def.missile_tuning.induced_drag_k,
                                                 MissileGuidanceDefaults::kInducedDragScale)
                : MissileGuidanceDefaults::kInducedDragScale;
        if (def.has_missile_tuning) {
            missile_runtime.guidance_cd0_mach_breakpoints = def.missile_tuning.cd0_mach_breakpoints;
            missile_runtime.guidance_cd0_mach_values = def.missile_tuning.cd0_mach_values;
            missile_runtime.guidance_induced_drag_k_mach_breakpoints =
                def.missile_tuning.induced_drag_k_mach_breakpoints;
            missile_runtime.guidance_induced_drag_k_mach_values =
                def.missile_tuning.induced_drag_k_mach_values;
        }
        missile_runtime.guidance_max_lateral_g =
            def.has_missile_tuning
                ? default_factory_positive_or(
                      def.missile_tuning.max_lateral_g,
                      std::clamp(12.0 + 0.4 * std::max(0.0, missile_turn_rate), 12.0, 35.0))
                : std::clamp(12.0 + 0.4 * std::max(0.0, missile_turn_rate), 12.0, 35.0);
        missile_runtime.guidance_autopilot_tau_s =
            def.has_missile_tuning
                ? default_factory_positive_or(def.missile_tuning.autopilot_tau_s,
                                              MissileGuidanceDefaults::kAutopilotTauS)
                : MissileGuidanceDefaults::kAutopilotTauS;
        missile_runtime.guidance_max_accel_response_g_per_s =
            def.has_missile_tuning
                ? default_factory_positive_or(def.missile_tuning.max_accel_response_g_per_s,
                                              MissileGuidanceDefaults::kAccelResponseGps)
                : MissileGuidanceDefaults::kAccelResponseGps;
    }

    void initialize_spawn_missile_runtime(flecs::entity &e, const UnitDefinition &def,
                                          const SpawnParams &params) {
        if (def.type != UnitType::Missile) {
            return;
        }
        const double missile_max_speed =
            def.has_missile_tuning ? default_factory_positive_or(def.missile_tuning.max_speed,
                                                                 def.flight_model.max_speed)
                                   : def.flight_model.max_speed;
        const double missile_turn_rate =
            def.has_missile_tuning ? default_factory_positive_or(def.missile_tuning.turn_rate,
                                                                 def.flight_model.max_turn_rate)
                                   : def.flight_model.max_turn_rate;
        const double seeker_fov_deg =
            def.has_missile_tuning ? default_factory_positive_or(
                                         def.missile_tuning.seeker_fov_deg,
                                         default_factory_positive_or(
                                             def.missile_tuning.sensor_fov_deg, def.sensor.fov_deg))
                                   : def.sensor.fov_deg;
        const double seeker_lock_range =
            def.has_missile_tuning
                ? default_factory_positive_or(
                      def.missile_tuning.seeker_lock_range,
                      default_factory_positive_or(def.missile_tuning.sensor_max_range,
                                                  def.sensor.max_range))
                : def.sensor.max_range;
        const double missile_total_mass_kg = std::max(1.0, def.mass_kg > 0.0 ? def.mass_kg : 80.0);
        double propellant_mass_kg =
            def.has_missile_tuning
                ? default_factory_nonnegative_or(
                      def.missile_tuning.propellant_mass_kg,
                      default_factory_default_missile_propellant_mass(missile_total_mass_kg))
                : default_factory_default_missile_propellant_mass(missile_total_mass_kg);
        propellant_mass_kg =
            std::clamp(propellant_mass_kg, 0.0, std::max(0.0, missile_total_mass_kg - 1.0));
        const double empty_mass_kg = std::max(1.0, missile_total_mass_kg - propellant_mass_kg);
        const double reference_area_m2 =
            def.has_missile_tuning
                ? default_factory_positive_or(def.missile_tuning.reference_area_m2,
                                              MissileGuidanceDefaults::kReferenceAreaM2)
                : MissileGuidanceDefaults::kReferenceAreaM2;
        const double current_speed_mps =
            std::sqrt(params.vx * params.vx + params.vy * params.vy + params.vz * params.vz);
        const double current_time = 0.0;

        Missile missile_runtime =
            make_spawn_missile_runtime(def, missile_max_speed, missile_turn_rate, seeker_fov_deg,
                                       seeker_lock_range, current_speed_mps, current_time);
        if (auto shared_warhead = resolve_shared_warhead_profile(def)) {
            missile_runtime.bind_catalog_warhead_profile(def.name, std::move(shared_warhead));
        }
        if (auto shared_fuze = resolve_shared_fuze_profile(def)) {
            missile_runtime.bind_catalog_fuze_profile(def.name, std::move(shared_fuze));
        }
        apply_spawn_missile_guidance_tuning(missile_runtime, def, missile_turn_rate, current_time);

        e.set<Missile>(missile_runtime);
        e.set<Mass>({empty_mass_kg, propellant_mass_kg, 0.0});
        e.set<MassProperties>({empty_mass_kg, empty_mass_kg + propellant_mass_kg, 0.0, 0.0,
                               reference_area_m2, 0.0, 0.0});
        if (!e.has<ContactList>()) {
            e.set<ContactList>({});
        }
    }

    static void initialize_spawn_navigation_state(flecs::entity &e, const SpawnParams &params,
                                                  double heading_init, double pitch_init,
                                                  double roll_init) {
        // Initialize Loadout (Empty for now)
        e.set<Loadout>({});

        // Initialize EGI (Embedded GPS/INS)
        // Assume perfect alignment at spawn; same projection as NavigationSystem.
        const EnvironmentModelRef *env_ref = e.world().get<EnvironmentModelRef>();
        const geodesy::GeodeticPosition geo = environment_local_to_geodetic(
            env_ref ? env_ref->model : nullptr, params.x, params.y, params.z);
        const double lat = geo.latitude_deg;
        const double lon = geo.longitude_deg;

        e.set<EGI>({
            lat, lon, params.z, params.z,        // Pos
            params.vy, params.vx, -params.vz,    // Vel (NED)
            heading_init, pitch_init, roll_init, // Att
            0.0, 0.0,                            // Wind
            0.0, 0.0, 0.0,                       // Drift
            5.0, 0.0,                            // Uncertainty, TimeSinceFix
            0.5, true                            // Drift Rate, GPS Avail
        });
    }

    static void initialize_spawn_definition_components(flecs::entity &e,
                                                       const UnitDefinition &def) {
        if (def.has_score) {
            e.set<Score>(def.score);
        }
        if (def.has_ammo) {
            e.set<Ammo>(def.ammo);
            e.set<WeaponCooldown>({2.0, -1.0});
        }
        if (def.has_naval_weapon_system) {
            e.set<NavalWeaponSystem>(def.naval_weapon_system);
        }
        if (def.has_ship_platform) {
            e.set<ShipPlatform>(def.ship_platform);
        }
        if (def.has_submarine_platform) {
            e.set<SubmarinePlatform>(def.submarine_platform);
        }
        if (def.type == UnitType::Ship || def.type == UnitType::Submarine) {
            MissionCommand naval_seed{};
            e.set<MissionCommand>(naval_seed);
            set_mission_command_naval_projection(e, naval_seed, naval_seed);
        }
        if (def.has_embarked_air_ops) {
            e.set<EmbarkedAirOps>(def.embarked_air_ops);
        }
        if (def.has_naval_stores) {
            e.set<NavalStores>(
                {def.naval_stores.fuel_units_current, def.naval_stores.fuel_units_max,
                 def.naval_stores.missile_units_current, def.naval_stores.missile_units_max,
                 def.naval_stores.dry_cargo_units_current, def.naval_stores.dry_cargo_units_max,
                 def.naval_stores.can_receive_underway, def.naval_stores.can_provide_underway});
            e.set<ResupplyState>(
                {0.0, false, false, ResupplyKind::BaseRefuel, 0, NavalResupplyStage::None});
        }
        if (def.has_command_link) {
            e.set<CommandLink>(def.command_link);
            e.set<PendingMovementCommand>(make_pending_movement_command());
            e.set<PendingActionCommand>(make_pending_action_command());
            e.set<PendingMissionCommand>(make_pending_mission_command());
            e.set<MissionCommandPendingQueue>(make_mission_command_pending_queue());
        }
        if (!def.has_flight_model) {
            default_unit_factory_detail::apply_spawn_command_projection_action_seed(e);
        }
        if (def.has_landing_gear) {
            e.set<LandingGear>(def.landing_gear);
        } else if (def.type == UnitType::Aircraft) {
            // Fallback for aircraft without explicit config (assume paved only)
            e.set<LandingGear>({false, 0.02, 3.0, 2.0, 1.0, false, 5.0});
        }
    }

    static void initialize_spawn_flight_model_state(flecs::entity &e, const UnitDefinition &def,
                                                    const SpawnParams &params,
                                                    double heading_init) {
        const bool has_air_damage_baseline = (def.type == UnitType::Aircraft ||
                                              def.type == UnitType::C2Node || def.has_flight_model);
        bool aircraft_damage_baseline_set = false;
        if (def.has_flight_model) {
            e.set<FlightModel>(def.flight_model);
            AircraftDamageBaseline baseline{};
            baseline.max_speed = def.flight_model.max_speed;
            baseline.min_speed = def.flight_model.min_speed;
            baseline.max_turn_rate = def.flight_model.max_turn_rate;
            baseline.max_accel = def.flight_model.max_accel;
            baseline.max_climb_rate = def.flight_model.max_climb_rate;
            baseline.max_g = def.flight_model.max_g;
            baseline.min_g = def.flight_model.min_g;
            baseline.takeoff_speed = def.flight_model.takeoff_speed;
            baseline.landing_speed = def.flight_model.landing_speed;
            baseline.taxi_turn_rate = def.flight_model.taxi_turn_rate;
            e.set<AircraftDamageBaseline>(baseline);
            aircraft_damage_baseline_set = true;
            double speed =
                std::sqrt(params.vx * params.vx + params.vy * params.vy + params.vz * params.vz);
            MissionCommand mission_seed{};
            static_cast<MissionCommandCore &>(mission_seed) =
                default_unit_factory_detail::make_spawn_default_mission_command_core_seed(
                    heading_init, speed, params.z);
            e.set<MissionCommand>(mission_seed);
            default_unit_factory_detail::apply_spawn_command_projection_control_state_seed(
                e, default_unit_factory_detail::make_spawn_command_projection_control_state_seed(
                       static_cast<const MissionCommandCore &>(mission_seed)));
            e.set<ActionSpaceConfig>({def.flight_model.max_turn_rate, def.flight_model.max_accel,
                                      def.flight_model.max_climb_rate, def.flight_model.min_speed,
                                      def.flight_model.max_speed, 0.0, 20000.0});
            e.set<CommandLag>({0.5, 1.0, 1.5});
        }
        if (has_air_damage_baseline) {
            AircraftDamageBaseline baseline = aircraft_damage_baseline_set
                                                  ? *e.get<AircraftDamageBaseline>()
                                                  : AircraftDamageBaseline{};
            if (const Propulsion *propulsion = e.get<Propulsion>()) {
                baseline.mil_thrust_n = propulsion->mil_thrust_n;
                baseline.ab_thrust_n = propulsion->ab_thrust_n;
            }
            if (const Mass *mass = e.get<Mass>()) {
                baseline.fuel_leak_rate_kg_s = mass->fuel_leak_rate_kg_s;
            }
            if (const Sensor *sensor = e.get<Sensor>()) {
                baseline.sensor_max_range = sensor->max_range;
                baseline.sensor_detection_prob = sensor->detection_prob;
                baseline.sensor_bearing_noise_std = sensor->bearing_noise_std;
                baseline.sensor_range_noise_std = sensor->range_noise_std;
                baseline.sensor_track_memory_s = sensor->track_memory_s;
            }
            e.set<AircraftDamageBaseline>(baseline);
        }
    }

    // Attaches the typed per-domain damage component that a structured damage
    // target needs. Domain damage systems and the effects router both select on
    // the domain-owned component, so this is the spawn-side half of that
    // contract: a domain whose damage state is missing here cannot be reached by
    // its own effects mechanism even when the shared HitboxConfig/SystemHealth/
    // PlatformDamageState triple is present.
    static void
    initialize_spawn_structured_domain_damage_state(flecs::entity &e, UnitType type,
                                                    bool ground_infantry_capability = false) {
        if (type == UnitType::Aircraft || type == UnitType::C2Node) {
            e.set<AircraftDamageState>({});
            return;
        }
        if (type == UnitType::Ground) {
            e.set<GroundPlatformDamageState>({});
            if (ground_infantry_capability) {
                // The first native infantry fire slice uses one deterministic
                // rifle contract. It is a representative direct-fire capability,
                // not a claim that every ground aggregate has individual weapon
                // inventory modeled.
                e.set<GroundWeaponState>(make_default_ground_infantry_weapon_state());
            }
        }
    }

    void initialize_spawn_damage_model(flecs::entity &e, const UnitDefinition &def) {
        // Damage Model Initialization — attach lightweight shared read-only handles
        // to catalog-owned immutable HitboxConfig / AircraftVulnerabilityProfile (#427).
        if (!def.damage_model.hitboxes.empty()) {
            const auto shared_hitboxes = resolve_shared_hitbox_config(def);
            e.set<HitboxConfigRef>({def.name, shared_hitboxes});
            if (const auto shared_vuln = resolve_shared_aircraft_vulnerability(def)) {
                e.set<AircraftVulnerabilityProfileRef>({def.name, shared_vuln});
            }

            SystemHealth initial_health;
            for (const auto &hb : shared_hitboxes->hitboxes) {
                for (const auto &sys_name : hb.protected_systems) {
                    initial_health.systems[sys_name] = 1.0;
                }
                for (const auto &component : hb.components) {
                    if (!component.system.empty()) {
                        initial_health.systems[component.system] = 1.0;
                    }
                    for (const auto &dependency : component.dependencies) {
                        if (!dependency.system.empty()) {
                            initial_health.systems[dependency.system] = 1.0;
                        }
                    }
                }
            }
            initial_health.sync_slots_from_map();
            e.set<SystemHealth>(initial_health);
            ComponentDamageState component_damage;
            component_damage.structural_topology_profile =
                shared_hitboxes->structural_topology_profile;
            for (const auto &hb : shared_hitboxes->hitboxes) {
                for (const auto &component : hb.components) {
                    const std::string component_key = damage_component_key(component);
                    const std::string group_key = damage_component_redundancy_group_key(component);
                    component_damage.component_integrity[component_key] = 1.0;
                    component_damage.component_redundancy_group[component_key] = group_key;
                    component_damage.component_system[component_key] = component.system;
                    component_damage.component_redundancy_weight[component_key] =
                        std::clamp(component.redundancy_weight, 0.15, 2.50);
                    component_damage.redundancy_group_availability[group_key] = 1.0;
                    component_damage.redundancy_group_member_count[group_key] += 1;
                    component_damage.redundancy_group_failed_count[group_key] += 0;
                    if (!component_damage.has_fire_suppression_components &&
                        (damage_dependency_system_is_fire_suppression(component.system) ||
                         damage_dependency_system_is_fire_suppression(component.name) ||
                         damage_dependency_system_is_fire_suppression(group_key))) {
                        component_damage.has_fire_suppression_components = true;
                    }
                }
            }
            if (!component_damage.component_integrity.empty()) {
                component_damage.sync_subsystem_slots();
                e.set<ComponentDamageState>(component_damage);
            }
            e.set<PlatformDamageState>({});
            initialize_spawn_structured_domain_damage_state(e, def.type,
                                                            def.has_ground_infantry_capability);
        } else if (def.airframe.length_m > 0.0) {
            // Procedural Generation (cached per definition name in factory)
            const auto shared_hitboxes = resolve_shared_hitbox_config(def);
            e.set<HitboxConfigRef>({def.name, shared_hitboxes});
            if (const auto shared_vuln = resolve_shared_aircraft_vulnerability(def)) {
                e.set<AircraftVulnerabilityProfileRef>({def.name, shared_vuln});
            }

            SystemHealth initial_health;
            for (const auto &hb : shared_hitboxes->hitboxes) {
                for (const auto &sys_name : hb.protected_systems) {
                    initial_health.systems[sys_name] = 1.0;
                }
            }
            initial_health.sync_slots_from_map();
            e.set<SystemHealth>(initial_health);
            e.set<PlatformDamageState>({});
            initialize_spawn_structured_domain_damage_state(e, def.type,
                                                            def.has_ground_infantry_capability);
        } else if (def.type == UnitType::Ground) {
            // Ground bootstrap: reach the shared structured damage path via a
            // single shared immutable whole-body hitbox handle.
            e.set<HitboxConfigRef>({def.name, resolve_shared_hitbox_config(def)});

            SystemHealth initial_health;
            initial_health.set_system_health("structure", 1.0);
            e.set<SystemHealth>(initial_health);
            e.set<PlatformDamageState>({});
            initialize_spawn_structured_domain_damage_state(e, def.type,
                                                            def.has_ground_infantry_capability);
        }
    }

    static void initialize_spawn_data_link(flecs::entity &e, const UnitDefinition &def,
                                           const SpawnParams &params) {
        if (def.has_data_link) {
            // Auto-assign Network ID by Side for MVP
            // Blue=1, Red=2
            int net_id = (params.side == Side::Blue) ? 1 : (params.side == Side::Red) ? 2 : 0;
            DataLink link{true,
                          net_id,
                          LinkType::Link16,
                          def.has_data_link_config ? def.data_link_config.max_range_km : 500.0,
                          std::max(0, def.data_link_max_reports_per_update),
                          std::max(0, def.data_link_max_messages_per_update)};
            if (def.has_data_link_config) {
                link.enable_terrain_los = def.data_link_config.enable_terrain_los;
                link.enable_jamming_sinr = def.data_link_config.enable_jamming_sinr;
                link.tx_power_watts = def.data_link_config.tx_power_watts;
                link.sinr_threshold_db = def.data_link_config.sinr_threshold_db;
                link.receiver_noise_floor_watts = def.data_link_config.receiver_noise_floor_watts;
            }
            e.set<DataLink>(link);
            e.set<CommQueue>({}); // Enable messaging with an explicit empty inbox
        } else {
            e.remove<DataLink>();
        }

        // Initialize Track Database
        e.set<TrackDatabase>({});
    }

    void spawn_embarked_helo(flecs::world &ecs, flecs::entity &e, const std::string &unit_name,
                             const UnitDefinition &def, const SpawnParams &params,
                             double heading_init) {
        if (def.has_embarked_air_ops && def.embarked_air_ops.enabled &&
            !def.embarked_air_ops.helo_unit_name.empty()) {
            auto helo_it = definitions_.find(def.embarked_air_ops.helo_unit_name);
            if (helo_it != definitions_.end()) {
                const double heading_rad = Math::to_radians(heading_init);
                const double right_rad = Math::to_radians(heading_init + 90.0);
                SpawnParams helo_params = params;
                helo_params.x +=
                    std::sin(heading_rad) * def.embarked_air_ops.launch_offset_forward_m +
                    std::sin(right_rad) * def.embarked_air_ops.launch_offset_starboard_m;
                helo_params.y +=
                    std::cos(heading_rad) * def.embarked_air_ops.launch_offset_forward_m +
                    std::cos(right_rad) * def.embarked_air_ops.launch_offset_starboard_m;
                helo_params.z = params.z;
                helo_params.vx = 0.0;
                helo_params.vy = 0.0;
                helo_params.vz = 0.0;
                auto helo = spawn(ecs, def.embarked_air_ops.helo_unit_name, helo_params);
                if (helo.is_valid()) {
                    // The embarked child is part of the SimObject transfer
                    // closure.  Tagging it here preserves its complete native
                    // truth (health, fuel, stores, and identity references)
                    // instead of reconstructing a lossy factory default.
                    helo.add<SimObject>();
                    helo.child_of(e);
                    MissionCommand helo_cmd{};
                    helo.set<MissionCommand>(helo_cmd);
                    set_mission_command_naval_projection(helo, helo_cmd, helo_cmd);
                    if (EmbarkedAirOps *ops = e.get_mut<EmbarkedAirOps>()) {
                        ops->active_helo_entity_id = helo.id();
                        ops->helo_airborne = false;
                    }
                } else {
                    spdlog::warn("Unit {} failed to pre-spawn embarked helo {}", unit_name,
                                 def.embarked_air_ops.helo_unit_name);
                }
            } else {
                spdlog::warn("Unit {} references unknown embarked helo {}", unit_name,
                             def.embarked_air_ops.helo_unit_name);
            }
        }
    }

    static void initialize_spawn_logistics_node(flecs::entity &e, const UnitDefinition &def) {
        // Initialize Logistics Node for Facilities/Carriers
        if (def.type == UnitType::Facility || def.name.find("Airbase") != std::string::npos) {
            e.set<LogisticsNode>({1000.0, // 1km radius
                                  true,   // infinite
                                  false, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0});
        } else if (def.has_naval_logistics) {
            e.set<LogisticsNode>({0.0, false, def.naval_logistics.underway_replenishment_enabled,
                                  def.naval_logistics.min_separation_m,
                                  def.naval_logistics.max_separation_m,
                                  def.naval_logistics.max_relative_speed_mps,
                                  def.naval_logistics.transfer_rate_fuel_units_per_s,
                                  def.naval_logistics.transfer_rate_missile_units_per_s,
                                  def.naval_logistics.transfer_rate_dry_cargo_units_per_s});
        }
    }

    HitboxConfig generate_default_hitboxes(const Airframe &af) const {
        HitboxConfig config;

        // Basic Dimensions
        double L = af.length_m;
        double W = af.wingspan_m;

        if (af.configuration == "Flanker") {
            // Widespread engines, heavy fighter
            // 1. Nose (Sensor, Cockpit)
            config.hitboxes.push_back(
                {0, L * 0.4, 0, 0, L * 0.2, 0.8, 0.8, 5.0, {"radar", "cockpit"}});

            // 2. Central Fuselage (Fuel, Ammo, Spine)
            config.hitboxes.push_back({1, 0, 0, 0, L * 0.5, 1.5, 1.0, 10.0, {"fuel", "ammo"}});

            // 3. Left Engine Nacelle
            config.hitboxes.push_back(
                {2, -L * 0.35, -1.0, -0.5, L * 0.25, 0.8, 0.8, 15.0, {"engine_left"}});

            // 4. Right Engine Nacelle
            config.hitboxes.push_back(
                {3, -L * 0.35, 1.0, -0.5, L * 0.25, 0.8, 0.8, 15.0, {"engine_right"}});

            // 5. Wings (Fuel, Flight Control)
            config.hitboxes.push_back(
                {4, -L * 0.1, 0, 0, L * 0.2, W, 0.2, 3.0, {"wings", "flight_control"}});

        } else {
            // "Conventional" (Default F-16 style)
            // 1. Nose
            config.hitboxes.push_back(
                {0, L * 0.4, 0, 0, L * 0.25, 0.8, 0.8, 5.0, {"radar", "cockpit"}});

            // 2. Fuselage
            config.hitboxes.push_back(
                {1,
                 0,
                 0,
                 0,
                 L * 0.5,
                 1.0,
                 1.0,
                 10.0,
                 {"fuel", "ammo", "engine"}}); // Single engine usually embedded

            // 3. Tail / Exhaust
            config.hitboxes.push_back({2, -L * 0.4, 0, 0, L * 0.2, 0.8, 0.8, 12.0, {"engine"}});

            // 4. Wings
            config.hitboxes.push_back(
                {3, -L * 0.05, 0, 0, L * 0.2, W, 0.2, 3.0, {"wings", "flight_control"}});
        }

        return config;
    }
};
