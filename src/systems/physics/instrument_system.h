#pragma once

#include <flecs.h>
#include <cmath>
#include <algorithm>
#include <numbers>
#include "components/basic/common.h"
#include "components/domains/air/command/control_input_resolution.h"
#include "components/physics/instruments.h"
#include "components/command/mission_command.h"
#include "components/physics/forces.h"      // AeroState, ForceAccumulator, AngularVelocity
#include "components/physics/dynamics.h"    // Mass, Propulsion
#include "components/physics/performance.h" // LandingGear
#include "components/physics/propulsion_readouts.h"
#include "components/systems/ew.h"                  // RWR
#include "components/combat/common/weapon_common.h" // Ammo
#include "components/systems/logistics.h"           // FuelSystem
#include "components/systems/navigation.h"          // EGI
#include "core/interfaces/environment_model.h"
#include "components/domains/naval/platform/ship_platform.h"
#include "systems/domains/naval/naval_instrument_projection.h"

namespace {
inline double inst_rad_to_deg(double rad) {
    return rad * 180.0 / std::numbers::pi_v<double>;
}

inline double inst_canonicalize_ground_track_deg(double value) {
    constexpr double kGroundTrackCanonicalQuantumDeg = 0x1p-32;
    if (!std::isfinite(value)) return 0.0;
    double rounded =
        std::nearbyint(value / kGroundTrackCanonicalQuantumDeg) * kGroundTrackCanonicalQuantumDeg;
    if (std::abs(rounded) <= (kGroundTrackCanonicalQuantumDeg * 0.5)) return 0.0;
    return rounded;
}

inline double inst_normalize_heading_deg(double heading_deg) {
    return Math::normalize_heading_deg(heading_deg);
}

inline bool inst_is_runway_like_surface(IEnvironmentModel::SurfaceType surface) {
    return surface == IEnvironmentModel::SurfaceType::Concrete ||
           surface == IEnvironmentModel::SurfaceType::Asphalt;
}

inline double inst_ground_track_deg_from_velocity(const Velocity &velocity,
                                                  double fallback_heading_deg) {
    return Math::ground_track_deg_from_velocity(velocity.vx, velocity.vy, fallback_heading_deg);
}

inline double inst_mission_heading_bug(const MissionCommand &mission, const Transform &transform,
                                       const Velocity &velocity,
                                       const EnvironmentModelRef *env_ref) {
    const double fallback_heading_deg =
        inst_ground_track_deg_from_velocity(velocity, transform.heading);
    if (mission.command_code == 4) {
        if (env_ref && env_ref->model) {
            const auto cell = env_ref->model->get_terrain_at(transform.x, transform.y);
            if (inst_is_runway_like_surface(cell.type) && std::isfinite(cell.runway_heading)) {
                return inst_normalize_heading_deg(cell.runway_heading);
            }
        }
    }
    if (std::isfinite(mission.cmd_heading_deg)) {
        return inst_normalize_heading_deg(mission.cmd_heading_deg);
    }
    return fallback_heading_deg;
}

inline double inst_mission_alt_bug(const MissionCommand &mission, double fallback_alt_m) {
    return std::isfinite(mission.cmd_altitude_m) ? mission.cmd_altitude_m : fallback_alt_m;
}

inline double inst_mission_speed_bug(const MissionCommand &mission, double fallback_speed_mps) {
    return std::isfinite(mission.cmd_speed_mps) ? mission.cmd_speed_mps : fallback_speed_mps;
}

// Body Frame acceleration projection
// Returns [ax, ay, az] in body frame
inline Math::Vector3 project_forces_to_body(const Math::Vector3 &f_world, const Transform &val) {
    const Math::Vector3 body = Math::world_to_body(f_world, val);
    return {body.x, 0.0, body.z};
}
} // namespace

inline void register_instrument_system(flecs::world &ecs) {
    ecs.system<InstrumentState, const Transform, const Velocity, const AeroState,
               const ForceAccumulator, const Mass, const Propulsion, const AngularVelocity>(
           "UpdateInstruments")
        .term_at(3)
        .optional()
        .term_at(4)
        .optional()
        .term_at(5)
        .optional()
        .term_at(6)
        .optional()
        .term_at(7)
        .optional()
        .kind(flecs::OnUpdate) // Runs after physics loop
        .run([](flecs::iter &it) {
            const EnvironmentModelRef *env_ref = it.world().get<EnvironmentModelRef>();

            while (it.next()) {
                auto inst = it.field<InstrumentState>(0);
                auto transform = it.field<const Transform>(1);
                auto velocity = it.field<const Velocity>(2);
                for (auto i : it) {
                    const auto entity = it.entity(i);
                    if (entity.has<ShipPlatform>() || entity.has<SubmarinePlatform>()) {
                        project_naval_instruments(entity, inst[i], transform[i], velocity[i]);
                        continue;
                    }
                    const auto *aero = entity.get<AeroState>();
                    const auto *forces = entity.get<ForceAccumulator>();
                    const auto *mass = entity.get<Mass>();
                    const auto *propulsion = entity.get<Propulsion>();
                    const auto *ang_vel = entity.get<AngularVelocity>();
                    if (!aero || !forces || !mass || !propulsion || !ang_vel) continue;
                    // 1. Flight Dynamics
                    inst[i].alt_baro_m = transform[i].z;

                    // Radar Alt
                    double terrain_z = 0.0;
                    if (env_ref && env_ref->model) {
                        auto cell = env_ref->model->get_terrain_at(transform[i].x, transform[i].y);
                        terrain_z = cell.elevation;
                    }
                    inst[i].alt_radar_m = std::max(0.0, transform[i].z - terrain_z);

                    // Attitude
                    inst[i].pitch_deg = transform[i].pitch;
                    inst[i].roll_deg = transform[i].roll;
                    inst[i].heading_deg = transform[i].heading;

                    // Speed
                    inst[i].mach = aero->mach_number;
                    inst[i].ias_mps = std::sqrt(2.0 * aero->dynamic_pressure / 1.225); // IAS approx
                    inst[i].vvi_mps = velocity[i].vz;

                    inst[i].aoa_deg = aero->angle_of_attack;
                    inst[i].beta_deg = aero->sideslip_angle;

                    // Rates
                    inst[i].p_deg_s = inst_rad_to_deg(ang_vel->p);
                    inst[i].q_deg_s = inst_rad_to_deg(ang_vel->q);
                    inst[i].r_deg_s = inst_rad_to_deg(ang_vel->r);

                    // G-Load
                    double total_mass = mass->get_total_kg();
                    if (total_mass < 1.0) total_mass = 1.0;

                    // Remove gravity from Fz (ForceAccumulator includes gravity)
                    // F_sensor = F_total - F_gravity
                    // F_gravity = (0, 0, -mg)
                    // F_sensor = F_total - (0,0,-mg) = F_total + (0,0,mg)
                    // Wait, ForceAccumulator stores F_total.
                    // If F_total has gravity (-mg), then removing it means - (-mg) = +mg.
                    // Correct.
                    Math::Vector3 f_contact = {forces->fx, forces->fy,
                                               forces->fz + (total_mass * 9.80665)};

                    Math::Vector3 f_body = project_forces_to_body(f_contact, transform[i]);

                    // Gs usually defined as Load / Weight. Load = f_sensor.
                    inst[i].g_load_normal = f_body.z / (total_mass * 9.80665);
                    inst[i].g_load_axial = f_body.x / (total_mass * 9.80665);

                    // 2. Propulsion
                    double fuel_flow_kg_s = 0.0;
                    if (const FuelSystem *fuel = it.entity(i).get<FuelSystem>()) {
                        fuel_flow_kg_s = fuel->current_flow_rate;
                    } else {
                        fuel_flow_kg_s = propulsion_readouts::fuel_flow_kg_per_s(*propulsion);
                    }
                    inst[i].fuel_flow_kg_h = fuel_flow_kg_s * 3600.0;
                    inst[i].engine_rpm_pct = propulsion_readouts::engine_rpm_pct(*propulsion);
                    inst[i].engine_temp_c = 600.0 + inst[i].engine_rpm_pct * 3.0; // Mocked EGT

                    if (const FuelSystem *fuel = it.entity(i).get<FuelSystem>()) {
                        inst[i].fuel_internal_kg = fuel->internal_fuel_kg;
                        inst[i].fuel_external_kg = fuel->external_fuel_kg;
                    } else {
                        inst[i].fuel_internal_kg = mass->fuel_mass_kg;
                        inst[i].fuel_external_kg = 0.0;
                    }

                    // 3. Configuration / Switches (Pilot-visible)
                    if (const LandingGear *gear = it.entity(i).get<LandingGear>()) {
                        inst[i].gear_pos =
                            static_cast<float>(std::clamp(gear->extension_state, 0.0, 1.0));
                    } else {
                        inst[i].gear_pos = 0.0f;
                    }

                    const ResolvedAirControlInput control_input = resolve_air_control_input(
                        it.entity(i).get<PilotAction>(),
                        it.entity(i).get<MissionCommandControlState>(), nullptr);

                    inst[i].throttle_pos = propulsion->throttle_command;
                    inst[i].flaps_pos = control_input.instrument_control.flaps_pos;
                    inst[i].speedbrake_pos = control_input.instrument_control.speedbrake_pos;
                    inst[i].master_arm = control_input.instrument_control.master_arm;
                    inst[i].weapon_selected = control_input.instrument_control.weapon_selected;

                    // 3. Env
                    if (env_ref && env_ref->model) {
                        AtmosphericData atm = env_ref->model->get_atmosphere_at(
                            transform[i].x, transform[i].y, transform[i].z);
                        inst[i].oat_c = atm.temperature - 273.15;

                        double wx = atm.wind_velocity.x;
                        double wy = atm.wind_velocity.y;
                        inst[i].wind_speed_mps = std::sqrt(wx * wx + wy * wy);
                        // Wind direction is conventionally "from" (deg NAV, CW from North).
                        double wind_to_deg =
                            std::atan2(wx, wy) * 180.0 / std::numbers::pi_v<double>;
                        double wind_from_deg = wind_to_deg + 180.0;
                        while (wind_from_deg < 0.0)
                            wind_from_deg += 360.0;
                        while (wind_from_deg >= 360.0)
                            wind_from_deg -= 360.0;
                        inst[i].wind_dir_deg = wind_from_deg;
                    } else {
                        inst[i].oat_c = 15.0 - (transform[i].z / 1000.0) * 6.5;
                        inst[i].wind_speed_mps = 0.0;
                        inst[i].wind_dir_deg = 0.0;
                    }

                    // Command Bugs
                    const MissionCommand *mission = it.entity(i).get<MissionCommand>();
                    if (mission && mission->active) {
                        // The instrument bugs must reflect command-bound semantics:
                        // route commands expose an LNAV/track bug, while landing commands
                        // prefer the active runway / recovery course instead of a free heading
                        // hold.
                        inst[i].cmd_heading_deg =
                            inst_mission_heading_bug(*mission, transform[i], velocity[i], env_ref);
                        inst[i].cmd_alt_m = inst_mission_alt_bug(*mission, inst[i].alt_baro_m);
                        inst[i].cmd_speed_mps = inst_mission_speed_bug(*mission, inst[i].ias_mps);
                    } else {
                        // Fallback to legacy or hold current
                        inst[i].cmd_heading_deg = inst[i].heading_deg; // Center bug
                        inst[i].cmd_alt_m = inst[i].alt_baro_m;
                        inst[i].cmd_speed_mps = inst[i].ias_mps;
                    }

                    // 4. EW
                    const RWR *rwr = it.entity(i).get<RWR>();
                    inst[i].rwr_active = (rwr && !rwr->detected_radar_ids.empty());

                    const Ammo *ammo = it.entity(i).get<Ammo>();
                    inst[i].missiles_remaining = ammo ? ammo->missiles_remaining : 0;

                    const ecs_world_info_t *world_info = ecs_get_world_info(it.world().c_ptr());
                    const double countermeasure_snapshot_time_s =
                        world_info ? static_cast<double>(world_info->world_time_total) : -1.0;
                    const bool released_this_tick =
                        inst[i].countermeasure_snapshot_stage ==
                            static_cast<int>(
                                CountermeasureSnapshotProducer::CountermeasureReleaseProjection) &&
                        std::abs(inst[i].countermeasure_snapshot_time_s -
                                 countermeasure_snapshot_time_s) <= 1.0e-9;
                    if (!released_this_tick) {
                        inst[i].set_countermeasure_snapshot_producer(
                            CountermeasureSnapshotProducer::InstrumentProjection,
                            countermeasure_snapshot_time_s);
                    }

                    const Countermeasures *countermeasures = it.entity(i).get<Countermeasures>();
                    if (countermeasures) {
                        inst[i].countermeasure_chaff_remaining = countermeasures->chaff_count;
                        inst[i].countermeasure_flare_remaining = countermeasures->flare_count;
                        inst[i].countermeasure_release_interval_s =
                            countermeasures->release_interval;
                        inst[i].countermeasure_last_release_time_s =
                            countermeasures->last_release_time;
                        inst[i].countermeasure_auto_mode = countermeasures->auto_mode;
                    } else {
                        inst[i].countermeasure_chaff_remaining = -1;
                        inst[i].countermeasure_flare_remaining = -1;
                        inst[i].countermeasure_release_interval_s = -1.0;
                        inst[i].countermeasure_last_release_time_s = -1.0;
                        inst[i].countermeasure_auto_mode = false;
                    }

                    // 5. EGI / Navigation
                    const EGI *egi = it.entity(i).get<EGI>();
                    if (egi) {
                        const InstrumentNavigationProjection nav_projection =
                            project_egi_to_instrument_navigation(*egi, inst[i].heading_deg);
                        inst[i].lat_deg = nav_projection.lat_deg;
                        inst[i].lon_deg = nav_projection.lon_deg;
                        inst[i].vn_mps = nav_projection.vn_mps;
                        inst[i].ve_mps = nav_projection.ve_mps;
                        inst[i].vd_mps = nav_projection.vd_mps;
                        inst[i].ground_speed_mps = nav_projection.ground_speed_mps;
                        if (inst[i].ground_speed_mps > 0.1) {
                            inst[i].ground_track_deg = nav_projection.ground_track_deg;
                            inst[i].ground_track_deg =
                                inst_canonicalize_ground_track_deg(inst[i].ground_track_deg);
                        } else {
                            inst[i].ground_track_deg =
                                inst_normalize_heading_deg(inst[i].heading_deg);
                        }

                        // GPS status
                        inst[i].gps_available = nav_projection.gps_available;
                        inst[i].position_uncertainty_m = nav_projection.position_uncertainty_m;
                    } else {
                        // Fallback: no EGI data
                        inst[i].lat_deg = 0.0;
                        inst[i].lon_deg = 0.0;
                        inst[i].vn_mps = 0.0;
                        inst[i].ve_mps = 0.0;
                        inst[i].vd_mps = 0.0;
                        inst[i].ground_speed_mps = 0.0;
                        inst[i].ground_track_deg = inst_normalize_heading_deg(inst[i].heading_deg);
                        inst[i].gps_available = false;
                        inst[i].position_uncertainty_m = 1000.0; // Large uncertainty
                    }

                    // 6. Gear State (for RL penalty - NOT for observation)
                    const GearState *gear = it.entity(i).get<GearState>();
                    if (gear) {
                        inst[i].gear_stress = gear->stress;
                        inst[i].gear_collapsed = gear->collapsed;
                        inst[i].on_runway = gear->on_runway;
                    } else {
                        inst[i].gear_stress = 0.0;
                        inst[i].gear_collapsed = false;
                        inst[i].on_runway = true;
                    }
                }
            }
        });
}
