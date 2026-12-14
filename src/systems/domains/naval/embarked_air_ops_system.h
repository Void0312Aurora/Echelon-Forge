#pragma once

#include <algorithm>
#include <cmath>
#include <cstdint>

#include <flecs.h>

#include "components/basic/common.h"
#include "components/command/legacy_command_bridge.h"
#include "components/domains/naval/command/mission_command_naval.h"
#include "components/domains/naval/platform/embarked_air_ops.h"
#include "components/systems/ew.h"
#include "components/systems/logistics.h"
#include "components/systems/sensor.h"
#include "components/systems/track_management.h"

namespace {

inline double embarked_distance_m(const Transform &a, const Transform &b) {
    const double dx = a.x - b.x;
    const double dy = a.y - b.y;
    const double dz = a.z - b.z;
    return std::sqrt(dx * dx + dy * dy + dz * dz);
}

inline double embarked_local_support_window_s(flecs::entity entity) {
    double window_s = 1.0;
    const auto include_sensor = [&](const Sensor &sensor) {
        window_s =
            std::max(window_s, std::min(track_recent_local_support_window_s(sensor.scan_period),
                                        std::max(1.0, sensor.track_memory_s)));
    };
    if (const Sensor *sensor = entity.get<Sensor>()) {
        include_sensor(*sensor);
    }
    if (const MountedSensors *sensors = entity.get<MountedSensors>()) {
        for (const auto &mount : sensors->mounts) {
            include_sensor(mount.sensor);
        }
    }
    return window_s;
}

inline void embarked_clear_sortie_contacts(flecs::entity helo) {
    // Stowage ends this sortie's sensor/MAWS evidence, not its damage or stores history.
    if (ContactList *contacts = helo.get_mut<ContactList>()) {
        contacts->contacts.clear();
    }
    if (TrackDatabase *tracks = helo.get_mut<TrackDatabase>()) {
        tracks->tracks.clear();
        tracks->tentative_tracks.clear();
    }
    if (RWR *rwr = helo.get_mut<RWR>()) {
        rwr->detected_radar_ids.clear();
        rwr->locking_radar_ids.clear();
        rwr->missile_launch_source_ids.clear();
        rwr->missile_approach_warnings.clear();
        rwr->is_missile_launch = false;
    }
}

} // namespace

inline void register_embarked_air_ops_system(flecs::world &ecs) {
    ecs.system<EmbarkedAirOps, const Transform>("EmbarkedAirOpsSystem")
        .kind(flecs::OnUpdate)
        // Child writes/removals must merge before velocity consumers such as ResupplyLogic.
        .write<Velocity>()
        .write<ResupplyState>()
        .run([](flecs::iter &it) {
            const ecs_world_info_t *info = ecs_get_world_info(it.world().c_ptr());
            const double current_time = info ? static_cast<double>(info->world_time_total) : 0.0;

            while (it.next()) {
                auto ops = it.field<EmbarkedAirOps>(0);
                auto host_transform = it.field<const Transform>(1);
                for (auto i : it) {
                    flecs::entity host = it.entity(i);
                    auto &state = ops[i];
                    if (!state.enabled || state.active_helo_entity_id == 0) {
                        continue;
                    }

                    flecs::entity helo = it.world().entity(state.active_helo_entity_id);
                    if (!helo.is_alive()) {
                        state.active_helo_entity_id = 0;
                        state.helo_airborne = false;
                        continue;
                    }

                    Transform *helo_transform = helo.get_mut<Transform>();
                    Velocity *helo_velocity = helo.get_mut<Velocity>();
                    NavalCommandIntent *helo_mission = helo.get_mut<NavalCommandIntent>();
                    const NavalCommandIntent *host_mission = host.get<NavalCommandIntent>();
                    if (!helo_transform || !helo_velocity || !helo_mission) {
                        continue;
                    }

                    // Admit recovery against guidance's incoming position,
                    // before token airborne altitude maintenance changes it.
                    const Transform incoming_helo_transform = *helo_transform;
                    if (state.helo_airborne) {
                        if (helo_transform->z < state.launch_altitude_m * 0.5) {
                            helo_transform->z = state.launch_altitude_m;
                        }
                    } else {
                        helo_transform->x = host_transform[i].x;
                        helo_transform->y = host_transform[i].y;
                        helo_transform->z = host_transform[i].z;
                        helo_transform->heading = host_transform[i].heading;
                        helo_velocity->vx = 0.0;
                        helo_velocity->vy = 0.0;
                        helo_velocity->vz = 0.0;
                    }

                    if (!host_mission || !host_mission->active) {
                        continue;
                    }

                    const auto embarked_helo =
                        mission_command_naval_embarked_helo_directive(*host_mission);
                    if (embarked_helo.embarked_helo_entity_id != 0 &&
                        embarked_helo.embarked_helo_entity_id != state.active_helo_entity_id) {
                        continue;
                    }
                    helo_mission->active = state.helo_airborne;

                    // command_code 31/32/33 are reserved for naval embarked-air token MVP.
                    if (embarked_helo.launch_helo || host_mission->command_code == 31) {
                        if (state.helo_airborne) {
                            continue;
                        }
                        const bool timing_valid = std::isfinite(current_time) &&
                                                  std::isfinite(state.launch_interval_s) &&
                                                  state.launch_interval_s >= 0.0 &&
                                                  std::isfinite(state.turnaround_time_s) &&
                                                  state.turnaround_time_s >= 0.0 &&
                                                  std::isfinite(state.last_launch_time_s) &&
                                                  std::isfinite(state.last_recovery_time_s);
                        const bool launch_interval_ready =
                            state.launch_interval_s <= 0.0 || state.last_launch_time_s < 0.0 ||
                            (current_time - state.last_launch_time_s) >= state.launch_interval_s;
                        const bool sortie_budget_available =
                            state.max_sorties_per_cycle <= 0 ||
                            state.sorties_started < state.max_sorties_per_cycle;
                        const bool turnaround_ready =
                            state.last_recovery_time_s < 0.0 || state.turnaround_time_s <= 0.0 ||
                            (current_time - state.last_recovery_time_s) >= state.turnaround_time_s;
                        if (!timing_valid || !launch_interval_ready || !sortie_budget_available ||
                            !turnaround_ready) {
                            continue;
                        }
                        state.helo_airborne = true;
                        state.sorties_started += 1;
                        state.last_launch_time_s = current_time;
                        helo_mission->active = true;
                        if (GroundState *ground = helo.get_mut<GroundState>()) {
                            ground->on_ground = false;
                        }
                        // A deck launch disconnects ground service and its idle/brake controls.
                        // Remove the connection, rather than leaving an inactive refill carrier.
                        helo.remove<ResupplyState>();
                        reset_mission_command_typed_air_control_state(
                            ensure_mission_command_control_state(helo));
                        const double heading_rad = Math::to_radians(host_transform[i].heading);
                        const double right_rad = Math::to_radians(host_transform[i].heading + 90.0);
                        helo_transform->x = host_transform[i].x +
                                            std::sin(heading_rad) * state.launch_offset_forward_m +
                                            std::sin(right_rad) * state.launch_offset_starboard_m;
                        helo_transform->y = host_transform[i].y +
                                            std::cos(heading_rad) * state.launch_offset_forward_m +
                                            std::cos(right_rad) * state.launch_offset_starboard_m;
                        helo_transform->z = std::max(state.launch_altitude_m,
                                                     host_transform[i].z + state.launch_altitude_m);
                        const double speed_mps =
                            host_mission->cmd_speed_mps > 0.0 ? host_mission->cmd_speed_mps : 55.0;
                        helo_velocity->vx = std::sin(heading_rad) * speed_mps;
                        helo_velocity->vy = std::cos(heading_rad) * speed_mps;
                        helo_velocity->vz = 0.0;
                        set_compatibility_autopilot_movement_command(
                            helo, host_transform[i].heading, speed_mps, helo_transform->z);
                    } else if (embarked_helo.recover_helo || host_mission->command_code == 32) {
                        // Bounded token recovery, not an approach controller: a held request
                        // waits until the aircraft enters the configured 3D host envelope and
                        // respects any configured minimum recovery interval.
                        const bool recovery_timing_valid =
                            std::isfinite(current_time) &&
                            std::isfinite(state.recovery_interval_s) &&
                            state.recovery_interval_s >= 0.0 &&
                            std::isfinite(state.last_recovery_time_s);
                        const bool recovery_interval_ready =
                            state.recovery_interval_s <= 0.0 || state.last_recovery_time_s < 0.0 ||
                            (current_time - state.last_recovery_time_s) >=
                                state.recovery_interval_s;
                        if (!state.helo_airborne || !recovery_timing_valid ||
                            !recovery_interval_ready || !std::isfinite(state.recover_range_m) ||
                            state.recover_range_m < 0.0 ||
                            !(embarked_distance_m(incoming_helo_transform, host_transform[i]) <=
                              state.recover_range_m)) {
                            continue;
                        }
                        state.helo_airborne = false;
                        state.last_recovery_time_s = current_time;
                        helo_transform->x = host_transform[i].x;
                        helo_transform->y = host_transform[i].y;
                        helo_transform->z = host_transform[i].z;
                        helo_transform->heading = host_transform[i].heading;
                        helo_velocity->vx = 0.0;
                        helo_velocity->vy = 0.0;
                        helo_velocity->vz = 0.0;
                        helo_mission->active = false;
                        helo_mission->last_relay_refresh_time_s = 0.0;
                        if (GroundState *ground = helo.get_mut<GroundState>()) {
                            ground->on_ground = true;
                            ground->terrain_elevation = host_transform[i].z;
                        }
                        deactivate_compatibility_movement_command(helo);
                        embarked_clear_sortie_contacts(helo);
                    } else if ((embarked_helo.relay_oth_targeting ||
                                host_mission->command_code == 33) &&
                               state.relay_oth_targeting && state.helo_airborne) {
                        if ((current_time - helo_mission->last_relay_refresh_time_s) <
                            state.relay_refresh_s) {
                            continue;
                        }
                        TrackDatabase *helo_tracks = helo.get_mut<TrackDatabase>();
                        TrackDatabase *host_tracks = host.get_mut<TrackDatabase>();
                        if (!helo_tracks || !host_tracks || host_mission->assigned_target_id == 0) {
                            continue;
                        }
                        const double local_support_window_s = embarked_local_support_window_s(helo);
                        for (const auto &track : helo_tracks->tracks) {
                            if (track.entity_id != host_mission->assigned_target_id ||
                                track.status != TrackStatus::Confirmed ||
                                track.classification != TrackClass::Hostile ||
                                !std::isfinite(track.last_local_update_time) ||
                                track.last_local_update_time > current_time ||
                                !track_has_recent_local_support(track, current_time,
                                                                local_support_window_s)) {
                                continue;
                            }
                            auto existing =
                                std::find_if(host_tracks->tracks.begin(), host_tracks->tracks.end(),
                                             [&](const SystemTrack &current) {
                                                 return cross_database_tracks_match(
                                                     current, *host_tracks, track, *helo_tracks);
                                             });
                            SystemTrack relayed = track;
                            if (existing != host_tracks->tracks.end()) {
                                relayed.track_id = existing->track_id;
                                if (host_tracks->kinematic_association_enabled) {
                                    relayed.entity_id = 0;
                                }
                            } else if (host_tracks->kinematic_association_enabled ||
                                       track.entity_id == 0) {
                                relayed.track_id = allocate_unique_local_track_id(*host_tracks);
                                if (host_tracks->kinematic_association_enabled) {
                                    relayed.entity_id = 0;
                                }
                            }
                            // The helicopter's local scan is remote evidence at the host.
                            // Retain only the host's own local provenance, if it has any.
                            relayed.local_source = existing == host_tracks->tracks.end()
                                                       ? TrackSource::None
                                                       : existing->local_source;
                            relayed.last_local_update_time = existing == host_tracks->tracks.end()
                                                                 ? -1.0
                                                                 : existing->last_local_update_time;
                            relayed.main_source = TrackSource::DataLink;
                            relayed.last_datalink_update_time = current_time;
                            relayed.time_since_update = 0.0;
                            relayed.status = TrackStatus::Confirmed;
                            relayed.quality = std::max(relayed.quality, 0.7);
                            relayed.confidence = std::max(relayed.confidence, 0.7);
                            if (existing == host_tracks->tracks.end()) {
                                host_tracks->tracks.push_back(relayed);
                            } else {
                                *existing = relayed;
                            }
                            helo_mission->last_relay_refresh_time_s = current_time;
                            break;
                        }
                    }
                }
            }
        });
}
