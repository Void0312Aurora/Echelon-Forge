#pragma once

#include <flecs.h>
#include <cmath>
#include <algorithm>
#include <vector>
#include <limits>
#include "components/basic/common.h"
#include "components/systems/track_management.h"
#include "components/systems/sensor.h"
#include "components/systems/sonar.h"
#include "components/systems/data_link.h"
#include "components/systems/comm.h"

// Alliance of the entity a contact or data-link message refers to. A track may outlive its
// target: a contact list or link message can still name an entity destroyed earlier in the
// same step (a CIWS intercept, a platform loss). Such an id is not alive, and flecs asserts
// `ecs_is_alive` on `get` in debug builds, so the lookup checks liveness first. A dead or
// unknown target has no alliance, which classifies the track as Unknown.
inline const Alliance *referenced_entity_alliance(flecs::world world, uint64_t entity_id) {
    const flecs::entity entity = world.entity(entity_id);
    return entity.is_alive() ? entity.get<Alliance>() : nullptr;
}

inline TrackClass classify_track_from_alliance(const Alliance *owner_alliance,
                                               const Alliance *target_alliance) {
    if (!owner_alliance || !target_alliance) {
        return TrackClass::Unknown;
    }
    if (target_alliance->side == Side::Neutral || target_alliance->side == Side::Unknown) {
        return TrackClass::Neutral;
    }
    return owner_alliance->side == target_alliance->side ? TrackClass::Friendly
                                                         : TrackClass::Hostile;
}

// Helper to convert spherical relative (Sensor) to Cartesian world
// Note: This is an approximation assuming flat earth for short ranges
inline void spherical_to_cartesian(double own_x, double own_y, double own_z, double own_heading_deg,
                                   double range, double az_rel_deg, double el_deg, double &out_x,
                                   double &out_y, double &out_z) {

    // Convert to Rad
    double combined_az_deg = own_heading_deg + az_rel_deg;
    double az_rad = combined_az_deg * 3.1415926535 / 180.0;
    double el_rad = el_deg * 3.1415926535 / 180.0;

    // NAV frame: 0=North (Y+), 90=East (X+)
    // x = r * sin(az) * cos(el) ?? Check conventions.
    // Standard Math: 0=East (X+).
    // Let's stick to simple:
    // Y (North) = R * cos(Az)
    // X (East) = R * sin(Az)
    // Z (Up) = R * sin(El)

    double r_cos_el = range * std::cos(el_rad);
    double dy = r_cos_el * std::cos(az_rad);
    double dx = r_cos_el * std::sin(az_rad);
    double dz = range * std::sin(el_rad);

    out_x = own_x + dx; // East
    out_y = own_y + dy; // North
    out_z = own_z + dz; // Up
}

// Helper to convert Cartesian world to spherical relative
inline void cartesian_to_spherical(double own_x, double own_y, double own_z, double own_heading_deg,
                                   double target_x, double target_y, double target_z,
                                   double &out_range, double &out_az_rel_deg, double &out_el_deg) {

    double dx = target_x - own_x;
    double dy = target_y - own_y;
    double dz = target_z - own_z;

    out_range = std::sqrt(dx * dx + dy * dy + dz * dz);
    if (out_range < 1e-3) {
        out_az_rel_deg = 0.0;
        out_el_deg = 0.0;
        return;
    }

    // Elevation
    double el_arg = dz / out_range;
    el_arg = std::clamp(el_arg, -1.0, 1.0);
    out_el_deg = std::asin(el_arg) * 180.0 / 3.1415926535;

    // Azimuth (Global, 0=North, CW)
    // math_az (0=East, CCW) = atan2(dy, dx)
    // nav_az = 90 - math_az
    // But let's use atan2(x, y) for North-referenced?
    // atan2(x, y) -> returns angle from Y axis (North), CW positive?
    // atan2(dy, dx) is standard.

    // Let's use standard map:
    // Az = atan2(dx, dy) -> (East, North).
    // If dx=1, dy=0 (East) -> Az=PI/2 (90). Valid.
    // If dx=0, dy=1 (North) -> Az=0. Valid.
    double az_global_rad = std::atan2(dx, dy);
    double az_global_deg = az_global_rad * 180.0 / 3.1415926535;

    double az_rel = az_global_deg - own_heading_deg;

    // Wrap to [-180, 180]
    while (az_rel > 180.0)
        az_rel -= 360.0;
    while (az_rel < -180.0)
        az_rel += 360.0;

    out_az_rel_deg = az_rel;
}

inline double track_quality_from_counts(int hits, int window_n, double time_since_update) {
    const int clamped_window = std::max(window_n, 1);
    const double hit_term =
        std::clamp(static_cast<double>(hits) / static_cast<double>(clamped_window), 0.0, 1.0);
    const double age_term = std::clamp(1.0 - (time_since_update / 10.0), 0.0, 1.0);
    return std::clamp(0.7 * hit_term + 0.3 * age_term, 0.0, 1.0);
}

inline TrackSource local_track_source_from_contact(const Detection &contact) {
    if (contact.sensor_type == static_cast<int>(SensorType::ESM) || contact.range <= 0.0) {
        return TrackSource::RWR;
    }
    if (contact.sensor_type == static_cast<int>(SensorType::Sonar)) {
        return TrackSource::Sonar;
    }
    return TrackSource::Radar;
}

inline void predict_track(SystemTrack &track, double dt) {
    track.x += track.vx * dt;
    track.y += track.vy * dt;
    track.z += track.vz * dt;
}

inline void alpha_beta_update(SystemTrack &track, double meas_x, double meas_y, double meas_z,
                              double dt) {
    const double alpha = std::clamp(track.alpha_beta_alpha, 0.0, 1.0);
    const double beta = std::max(0.0, track.alpha_beta_beta);

    const double rx = meas_x - track.x;
    const double ry = meas_y - track.y;
    const double rz = meas_z - track.z;

    track.x += alpha * rx;
    track.y += alpha * ry;
    track.z += alpha * rz;

    if (dt > 1.0e-6) {
        const double beta_over_dt = beta / dt;
        track.vx += beta_over_dt * rx;
        track.vy += beta_over_dt * ry;
        track.vz += beta_over_dt * rz;
    }
}

inline SystemTrack make_track_from_contact(const Detection &contact, const Transform &own_transform,
                                           const Alliance *owner_alliance, flecs::world world,
                                           double current_time, const Sensor *sensor_cfg,
                                           TrackDatabase *db = nullptr) {
    SystemTrack track{};
    const bool kinematic_mode = db && db->kinematic_association_enabled;
    const bool independent_id = db && db->independent_iff_nctr_enabled;
    if (kinematic_mode) {
        track.track_id = db->next_local_track_id++;
        track.entity_id = 0;
        track.provenance_entity_id = contact.target_id;
    } else {
        track.entity_id = contact.target_id;
        track.track_id = contact.target_id;
        track.provenance_entity_id = contact.target_id;
    }
    track.range = contact.range;
    track.azimuth = contact.bearing;
    track.elevation = contact.elevation;
    track.main_source = local_track_source_from_contact(contact);
    track.local_source = track.main_source;
    if (independent_id) {
        track.classification = TrackClass::Unknown;
        track.id_state = TrackIdentificationState::PendingIFF;
        track.iff_known = false;
        track.classification_confidence = 0.0;
    } else {
        const Alliance *target_alliance = referenced_entity_alliance(world, contact.target_id);
        track.classification = classify_track_from_alliance(owner_alliance, target_alliance);
    }
    track.status = TrackStatus::Tentative;
    track.confidence = 0.25;
    track.quality = 0.25;
    track.time_since_update = 0.0;
    track.last_local_update_time = current_time;
    if (sensor_cfg) {
        track.alpha_beta_alpha =
            sensor_cfg->alpha_beta_alpha > 0.0 ? sensor_cfg->alpha_beta_alpha : 0.65;
        track.alpha_beta_beta =
            sensor_cfg->alpha_beta_beta > 0.0 ? sensor_cfg->alpha_beta_beta : 0.12;
        track.confirm_hit_count = 1;
        track.confirm_window_progress = 1;
    } else {
        track.confirm_hit_count = 1;
        track.confirm_window_progress = 1;
    }

    spherical_to_cartesian(own_transform.x, own_transform.y, own_transform.z, own_transform.heading,
                           track.range, track.azimuth, track.elevation, track.x, track.y, track.z);
    refresh_track_source(track, current_time,
                         sensor_cfg ? track_recent_local_support_window_s(sensor_cfg->scan_period)
                                    : 1.0);
    if (independent_id) {
        const bool nctr_obs = track.local_source == TrackSource::Radar && contact.range > 0.0;
        update_independent_iff_nctr_identification(track, current_time, false, false, nctr_obs,
                                                   db->nctr_max_range_m,
                                                   db->nctr_confirm_observations);
    } else {
        refresh_track_identification(track, current_time);
    }
    return track;
}

inline SystemTrack make_track_from_report(const CommPacket &msg, const Transform &own_transform,
                                          const Alliance *owner_alliance, flecs::world world,
                                          double current_time) {
    SystemTrack track{};
    track.entity_id = msg.entity_ref;
    track.track_id = msg.track_ref != 0 ? msg.track_ref : msg.entity_ref;
    track.x = msg.location_x;
    track.y = msg.location_y;
    track.z = msg.location_z;
    track.vx = msg.velocity_x;
    track.vy = msg.velocity_y;
    track.vz = msg.velocity_z;
    track.main_source = TrackSource::DataLink;
    track.local_source = TrackSource::None;
    const Alliance *target_alliance = referenced_entity_alliance(world, msg.entity_ref);
    track.classification = classify_track_from_alliance(owner_alliance, target_alliance);
    track.status = TrackStatus::Confirmed;
    track.confidence = std::max(0.5, msg.quality);
    track.quality = std::max(0.5, msg.quality);
    track.time_since_update = 0.0;
    track.last_datalink_update_time = current_time;
    track.confirm_hit_count = 2;
    track.confirm_window_progress = 2;

    cartesian_to_spherical(own_transform.x, own_transform.y, own_transform.z, own_transform.heading,
                           track.x, track.y, track.z, track.range, track.azimuth, track.elevation);
    refresh_track_source(track, current_time, 1.0);
    refresh_track_identification(track, current_time);
    return track;
}

inline void rebuild_public_tracks(TrackDatabase &db) {
    std::erase_if(db.tracks,
                  [](const SystemTrack &track) { return track.status == TrackStatus::Tentative; });
}

inline void register_track_manager_system(flecs::world &ecs) {
    // Support platforms with primary radar/EO Sensor, acoustic MountedSonars
    // (e.g. submarines), and/or DataLink CommQueue.
    ecs.system<TrackDatabase, const Transform, const ContactList>("TrackManagerSystem")
        .kind(flecs::OnUpdate)
        .run([](flecs::iter &it) {
            while (it.next()) {
                auto tracks_comp = it.field<TrackDatabase>(0);
                auto trans = it.field<const Transform>(1);
                auto contact_list = it.field<const ContactList>(2);
                const double dt = it.delta_time();
                const ecs_world_info_t *info = ecs_get_world_info(it.world().c_ptr());
                const double current_time =
                    info ? static_cast<double>(info->world_time_total) : 0.0;

                for (auto i : it) {
                    const flecs::entity entity = it.entity(i);
                    const Sensor *sensor_cfg = entity.get<Sensor>();
                    const MountedSonars *mounted_sonars = entity.get<MountedSonars>();
                    const CommQueue *comm_queue = entity.get<CommQueue>();
                    const bool has_sonar = mounted_sonars && !mounted_sonars->mounts.empty();
                    if (!sensor_cfg && !has_sonar && !comm_queue) {
                        continue;
                    }

                    double scan_period = 1.0;
                    double track_memory_s = 15.0;
                    int confirm_hits_m = 2;
                    int confirm_window_n = 3;
                    if (sensor_cfg) {
                        scan_period = sensor_cfg->scan_period;
                        track_memory_s = sensor_cfg->track_memory_s;
                        confirm_hits_m = sensor_cfg->confirm_hits_m;
                        confirm_window_n = sensor_cfg->confirm_window_n;
                    } else if (has_sonar) {
                        scan_period = mounted_sonars->mounts.front().sonar.scan_period_s;
                        track_memory_s = mounted_sonars->mounts.front().sonar.track_memory_s;
                        confirm_hits_m =
                            std::max(1, mounted_sonars->mounts.front().sonar.confirm_hits_m);
                        confirm_window_n =
                            std::max(1, mounted_sonars->mounts.front().sonar.confirm_window_n);
                        for (const auto &mount : mounted_sonars->mounts) {
                            if (mount.sonar.scan_period_s > 0.0) {
                                scan_period = std::min(scan_period, mount.sonar.scan_period_s);
                            }
                            track_memory_s = std::max(track_memory_s, mount.sonar.track_memory_s);
                            confirm_hits_m =
                                std::min(confirm_hits_m, std::max(1, mount.sonar.confirm_hits_m));
                            confirm_window_n = std::max(confirm_window_n,
                                                        std::max(1, mount.sonar.confirm_window_n));
                        }
                    }

                    auto &db = tracks_comp[i];
                    const auto &contacts = contact_list[i].contacts;
                    const Alliance *owner_alliance = entity.get<Alliance>();

                    const double local_support_window_s =
                        track_recent_local_support_window_s(scan_period);

                    // 1. Age existing public tracks
                    for (auto &track : db.tracks) {
                        track.time_since_update += dt;
                        predict_track(track, dt);
                        if (track.status == TrackStatus::Confirmed &&
                            track.time_since_update > track_memory_s) {
                            track.status = TrackStatus::Coasted;
                        }
                        track.quality = track_quality_from_counts(track.confirm_hit_count,
                                                                  std::max(confirm_window_n, 1),
                                                                  track.time_since_update);
                        track.confidence = track.quality;
                        refresh_track_source(track, current_time, local_support_window_s);
                        if (!db.independent_iff_nctr_enabled) {
                            refresh_track_identification(track, current_time);
                        }
                    }
                    for (auto &track : db.tentative_tracks) {
                        track.time_since_update += dt;
                        predict_track(track, dt);
                        track.quality = track_quality_from_counts(track.confirm_hit_count,
                                                                  std::max(confirm_window_n, 1),
                                                                  track.time_since_update);
                        track.confidence = track.quality;
                        refresh_track_source(track, current_time, local_support_window_s);
                        if (!db.independent_iff_nctr_enabled) {
                            refresh_track_identification(track, current_time);
                        }
                    }

                    double own_heading = trans[i].heading;

                    // 2. Process Local Sensor Contacts
                    if (db.kinematic_association_enabled) {
                        struct ProjectedContact {
                            size_t index = 0;
                            double x = 0.0;
                            double y = 0.0;
                            double z = 0.0;
                            bool fresh = false;
                        };
                        std::vector<ProjectedContact> projected;
                        projected.reserve(contacts.size());
                        for (size_t ci = 0; ci < contacts.size(); ++ci) {
                            const auto &contact = contacts[ci];
                            ProjectedContact pc{};
                            pc.index = ci;
                            pc.fresh =
                                contact.timestamp > (current_time - std::max(1.0e-6, dt * 0.5));
                            spherical_to_cartesian(trans[i].x, trans[i].y, trans[i].z, own_heading,
                                                   contact.range, contact.bearing,
                                                   contact.elevation, pc.x, pc.y, pc.z);
                            projected.push_back(pc);
                        }

                        const double sigma = std::max(1.0, db.association_pos_sigma_m);
                        const double inv_var = 1.0 / (sigma * sigma);
                        const double gate_maha_sq =
                            std::max(1.0e-6, db.association_gate_mahalanobis_sq);
                        const double max_euclid =
                            std::max(db.fusion_radius_m, sigma * std::sqrt(gate_maha_sq));
                        const double max_euclid_sq = max_euclid * max_euclid;

                        struct AssocPair {
                            double maha_sq = 0.0;
                            size_t contact_idx = 0;
                            bool is_tentative = false;
                            size_t track_idx = 0;
                        };
                        std::vector<AssocPair> candidates;
                        auto eval_pool = [&](const std::vector<SystemTrack> &pool,
                                             bool is_tentative) {
                            for (size_t ti = 0; ti < pool.size(); ++ti) {
                                const auto &tr = pool[ti];
                                for (const auto &pc : projected) {
                                    const double dx = pc.x - tr.x;
                                    const double dy = pc.y - tr.y;
                                    const double dz = pc.z - tr.z;
                                    const double dist_sq = dx * dx + dy * dy + dz * dz;
                                    const double maha_sq = dist_sq * inv_var;
                                    if (maha_sq <= gate_maha_sq && dist_sq <= max_euclid_sq) {
                                        candidates.push_back({maha_sq, pc.index, is_tentative, ti});
                                    }
                                }
                            }
                        };
                        eval_pool(db.tracks, false);
                        eval_pool(db.tentative_tracks, true);

                        std::sort(candidates.begin(), candidates.end(),
                                  [](const AssocPair &a, const AssocPair &b) {
                                      if (a.maha_sq != b.maha_sq) return a.maha_sq < b.maha_sq;
                                      if (a.is_tentative != b.is_tentative) {
                                          return !a.is_tentative;
                                      }
                                      if (a.contact_idx != b.contact_idx) {
                                          return a.contact_idx < b.contact_idx;
                                      }
                                      return a.track_idx < b.track_idx;
                                  });

                        std::vector<bool> contact_assigned(contacts.size(), false);
                        std::vector<bool> confirmed_assigned(db.tracks.size(), false);
                        std::vector<bool> tentative_assigned(db.tentative_tracks.size(), false);
                        std::vector<size_t> promoted_tentative_indices;

                        for (const auto &cand : candidates) {
                            auto &tr_assigned =
                                cand.is_tentative ? tentative_assigned : confirmed_assigned;
                            if (contact_assigned[cand.contact_idx] || tr_assigned[cand.track_idx]) {
                                continue;
                            }
                            // Detect close-formation association ambiguity: another gated candidate
                            // exists for this contact or track within 1.5x Mahalanobis cost.
                            bool ambiguous = false;
                            for (const auto &other : candidates) {
                                const bool same_contact = other.contact_idx == cand.contact_idx;
                                const bool same_track = other.is_tentative == cand.is_tentative &&
                                                        other.track_idx == cand.track_idx;
                                if (same_contact && same_track) {
                                    continue;
                                }
                                if ((same_contact || same_track) &&
                                    other.maha_sq <= std::max(1.0, cand.maha_sq * 1.5)) {
                                    ambiguous = true;
                                    break;
                                }
                            }

                            contact_assigned[cand.contact_idx] = true;
                            tr_assigned[cand.track_idx] = true;

                            const auto &contact = contacts[cand.contact_idx];
                            const auto &pc = projected[cand.contact_idx];
                            SystemTrack &track = cand.is_tentative
                                                     ? db.tentative_tracks[cand.track_idx]
                                                     : db.tracks[cand.track_idx];
                            if (contact.timestamp <= track.last_local_update_time + 1.0e-6) {
                                continue;
                            }
                            track.time_since_update = 0.0;
                            track.range = contact.range;
                            track.azimuth = contact.bearing;
                            track.elevation = contact.elevation;
                            track.local_source = local_track_source_from_contact(contact);
                            track.provenance_entity_id = contact.target_id;
                            track.last_local_update_time = current_time;
                            track.confirm_hit_count = std::min(track.confirm_hit_count + 1,
                                                               std::max(confirm_window_n, 1));
                            track.confirm_window_progress = std::min(
                                track.confirm_window_progress + 1, std::max(confirm_window_n, 1));
                            alpha_beta_update(track, pc.x, pc.y, pc.z, std::max(dt, scan_period));
                            track.quality = track_quality_from_counts(track.confirm_hit_count,
                                                                      std::max(confirm_window_n, 1),
                                                                      track.time_since_update);
                            track.confidence = track.quality;
                            refresh_track_source(track, current_time, local_support_window_s);

                            if (db.independent_iff_nctr_enabled) {
                                const bool nctr_obs =
                                    track.local_source == TrackSource::Radar && contact.range > 0.0;
                                update_independent_iff_nctr_identification(
                                    track, current_time, ambiguous, false, nctr_obs,
                                    db.nctr_max_range_m, db.nctr_confirm_observations);
                            } else {
                                const Alliance *target_alliance =
                                    referenced_entity_alliance(it.world(), contact.target_id);
                                track.classification =
                                    classify_track_from_alliance(owner_alliance, target_alliance);
                                refresh_track_identification(track, current_time);
                            }

                            if (!cand.is_tentative) {
                                track.status = TrackStatus::Confirmed;
                            } else if (track.confirm_hit_count >= std::max(confirm_hits_m, 1) &&
                                       track.confirm_window_progress <=
                                           std::max(confirm_window_n, 1)) {
                                track.status = TrackStatus::Confirmed;
                                promoted_tentative_indices.push_back(cand.track_idx);
                            }
                        }

                        std::sort(promoted_tentative_indices.rbegin(),
                                  promoted_tentative_indices.rend());
                        for (const size_t idx : promoted_tentative_indices) {
                            db.tracks.push_back(db.tentative_tracks[idx]);
                            db.tentative_tracks.erase(db.tentative_tracks.begin() +
                                                      static_cast<std::ptrdiff_t>(idx));
                        }

                        for (const auto &pc : projected) {
                            if (contact_assigned[pc.index] || !pc.fresh) {
                                continue;
                            }
                            if ((db.tracks.size() + db.tentative_tracks.size()) >=
                                static_cast<size_t>(db.max_tracks)) {
                                break;
                            }
                            auto created_track = make_track_from_contact(
                                contacts[pc.index], trans[i], owner_alliance, it.world(),
                                current_time, sensor_cfg, &db);
                            refresh_track_source(created_track, current_time,
                                                 local_support_window_s);
                            db.tentative_tracks.push_back(std::move(created_track));
                        }
                    } else {
                        for (const auto &contact : contacts) {
                            const bool fresh_contact_for_new_track =
                                contact.timestamp > (current_time - std::max(1.0e-6, dt * 0.5));
                            double meas_x = 0.0;
                            double meas_y = 0.0;
                            double meas_z = 0.0;
                            spherical_to_cartesian(trans[i].x, trans[i].y, trans[i].z, own_heading,
                                                   contact.range, contact.bearing,
                                                   contact.elevation, meas_x, meas_y, meas_z);

                            bool found = false;
                            for (auto &track : db.tracks) {
                                if (track.entity_id == contact.target_id) {
                                    if (contact.timestamp <=
                                        track.last_local_update_time + 1.0e-6) {
                                        found = true;
                                        break;
                                    }
                                    track.time_since_update = 0.0;
                                    track.range = contact.range;
                                    track.azimuth = contact.bearing;
                                    track.elevation = contact.elevation;
                                    track.local_source = local_track_source_from_contact(contact);
                                    track.status = TrackStatus::Confirmed;
                                    track.last_local_update_time = current_time;
                                    track.confirm_hit_count = std::min(
                                        track.confirm_hit_count + 1, std::max(confirm_window_n, 1));
                                    track.confirm_window_progress =
                                        std::min(track.confirm_window_progress + 1,
                                                 std::max(confirm_window_n, 1));
                                    alpha_beta_update(track, meas_x, meas_y, meas_z,
                                                      std::max(dt, scan_period));
                                    track.quality = track_quality_from_counts(
                                        track.confirm_hit_count, std::max(confirm_window_n, 1),
                                        track.time_since_update);
                                    track.confidence = track.quality;
                                    refresh_track_source(track, current_time,
                                                         local_support_window_s);
                                    if (db.independent_iff_nctr_enabled) {
                                        const bool nctr_obs =
                                            track.local_source == TrackSource::Radar &&
                                            contact.range > 0.0;
                                        update_independent_iff_nctr_identification(
                                            track, current_time, false, false, nctr_obs,
                                            db.nctr_max_range_m, db.nctr_confirm_observations);
                                    } else {
                                        const Alliance *target_alliance =
                                            referenced_entity_alliance(it.world(),
                                                                       contact.target_id);
                                        track.classification = classify_track_from_alliance(
                                            owner_alliance, target_alliance);
                                        refresh_track_identification(track, current_time);
                                    }

                                    found = true;
                                    break;
                                }
                            }
                            if (found) {
                                continue;
                            }

                            for (auto it_tent = db.tentative_tracks.begin();
                                 it_tent != db.tentative_tracks.end(); ++it_tent) {
                                auto &track = *it_tent;
                                if (track.entity_id != contact.target_id) {
                                    continue;
                                }
                                if (contact.timestamp <= track.last_local_update_time + 1.0e-6) {
                                    found = true;
                                    break;
                                }

                                track.time_since_update = 0.0;
                                track.range = contact.range;
                                track.azimuth = contact.bearing;
                                track.elevation = contact.elevation;
                                track.local_source = local_track_source_from_contact(contact);
                                track.last_local_update_time = current_time;
                                track.confirm_hit_count += 1;
                                track.confirm_window_progress =
                                    std::min(track.confirm_window_progress + 1,
                                             std::max(confirm_window_n, 1));
                                alpha_beta_update(track, meas_x, meas_y, meas_z,
                                                  std::max(dt, scan_period));
                                track.quality = track_quality_from_counts(
                                    track.confirm_hit_count, std::max(confirm_window_n, 1),
                                    track.time_since_update);
                                track.confidence = track.quality;
                                refresh_track_source(track, current_time, local_support_window_s);
                                if (db.independent_iff_nctr_enabled) {
                                    const bool nctr_obs =
                                        track.local_source == TrackSource::Radar &&
                                        contact.range > 0.0;
                                    update_independent_iff_nctr_identification(
                                        track, current_time, false, false, nctr_obs,
                                        db.nctr_max_range_m, db.nctr_confirm_observations);
                                } else {
                                    const Alliance *target_alliance =
                                        referenced_entity_alliance(it.world(), contact.target_id);
                                    track.classification = classify_track_from_alliance(
                                        owner_alliance, target_alliance);
                                    refresh_track_identification(track, current_time);
                                }

                                if (track.confirm_hit_count >= std::max(confirm_hits_m, 1) &&
                                    track.confirm_window_progress <=
                                        std::max(confirm_window_n, 1)) {
                                    track.status = TrackStatus::Confirmed;
                                    db.tracks.push_back(track);
                                    db.tentative_tracks.erase(it_tent);
                                }
                                found = true;
                                break;
                            }

                            if (!found && (db.tracks.size() + db.tentative_tracks.size()) <
                                              static_cast<size_t>(db.max_tracks)) {
                                if (!fresh_contact_for_new_track) {
                                    continue;
                                }
                                auto created_track = make_track_from_contact(
                                    contact, trans[i], owner_alliance, it.world(), current_time,
                                    sensor_cfg, &db);
                                refresh_track_source(created_track, current_time,
                                                     local_support_window_s);
                                db.tentative_tracks.push_back(std::move(created_track));
                            }
                        }
                    }

                    // 3. Process DataLink Messages (Strict Filtering)
                    if (comm_queue) {
                        for (const auto &msg : comm_queue->inbox) {
                            if (msg.type == CommMsgType::ReportTrack ||
                                msg.type == CommMsgType::ReportContact) {
                                bool found = false;
                                const TrackClass msg_classification =
                                    msg.status_code >= static_cast<int>(TrackClass::Unknown) &&
                                            msg.status_code <= static_cast<int>(TrackClass::Neutral)
                                        ? static_cast<TrackClass>(msg.status_code)
                                        : TrackClass::Unknown;
                                for (auto &track : db.tracks) {
                                    const bool matched =
                                        db.kinematic_association_enabled
                                            ? ((msg.track_ref != 0 &&
                                                track.track_id == msg.track_ref) ||
                                               ((track.x - msg.location_x) *
                                                    (track.x - msg.location_x) +
                                                (track.y - msg.location_y) *
                                                    (track.y - msg.location_y) +
                                                (track.z - msg.location_z) *
                                                    (track.z - msg.location_z)) <=
                                                   db.fusion_radius_m * db.fusion_radius_m)
                                            : (track.entity_id == msg.entity_ref ||
                                               track.track_id == msg.track_ref);
                                    if (matched) {
                                        if (msg.timestamp <=
                                            track.last_datalink_update_time + 1.0e-6) {
                                            found = true;
                                            break;
                                        }
                                        track.time_since_update = 0.0;
                                        if (!track_has_local_geometry_this_update(track,
                                                                                  current_time)) {
                                            track.x = msg.location_x;
                                            track.y = msg.location_y;
                                            track.z = msg.location_z;
                                        } else {
                                            track.x = 0.75 * track.x + 0.25 * msg.location_x;
                                            track.y = 0.75 * track.y + 0.25 * msg.location_y;
                                            track.z = 0.75 * track.z + 0.25 * msg.location_z;
                                        }
                                        if (!track_has_local_geometry_this_update(track,
                                                                                  current_time)) {
                                            track.vx = msg.velocity_x;
                                            track.vy = msg.velocity_y;
                                            track.vz = msg.velocity_z;
                                        } else {
                                            track.vx = 0.75 * track.vx + 0.25 * msg.velocity_x;
                                            track.vy = 0.75 * track.vy + 0.25 * msg.velocity_y;
                                            track.vz = 0.75 * track.vz + 0.25 * msg.velocity_z;
                                        }
                                        if (db.independent_iff_nctr_enabled) {
                                            if (msg_classification != TrackClass::Unknown) {
                                                track.classification = msg_classification;
                                            }
                                            track.status = TrackStatus::Confirmed;
                                            track.last_datalink_update_time = current_time;
                                            track.quality = std::max(track.quality, msg.quality);
                                            track.confidence =
                                                std::max(track.confidence, msg.quality);
                                            track.confirm_hit_count =
                                                std::max(track.confirm_hit_count,
                                                         std::max(confirm_hits_m, 1));
                                            cartesian_to_spherical(trans[i].x, trans[i].y,
                                                                   trans[i].z, own_heading, track.x,
                                                                   track.y, track.z, track.range,
                                                                   track.azimuth, track.elevation);
                                            refresh_track_source(track, current_time,
                                                                 local_support_window_s);
                                            update_independent_iff_nctr_identification(
                                                track, current_time, false,
                                                msg_classification == TrackClass::Friendly, false,
                                                db.nctr_max_range_m, db.nctr_confirm_observations);
                                        } else {
                                            const Alliance *target_alliance =
                                                referenced_entity_alliance(it.world(),
                                                                           msg.entity_ref);
                                            const TrackClass local_classification =
                                                classify_track_from_alliance(owner_alliance,
                                                                             target_alliance);
                                            if (track_has_recent_local_support(
                                                    track, current_time, local_support_window_s) &&
                                                local_classification != TrackClass::Unknown) {
                                                track.classification = local_classification;
                                            } else if (msg_classification != TrackClass::Unknown) {
                                                track.classification = msg_classification;
                                            } else {
                                                track.classification = local_classification;
                                            }
                                            track.status = TrackStatus::Confirmed;
                                            track.last_datalink_update_time = current_time;
                                            track.quality = std::max(track.quality, msg.quality);
                                            track.confidence =
                                                std::max(track.confidence, msg.quality);
                                            track.confirm_hit_count =
                                                std::max(track.confirm_hit_count,
                                                         std::max(confirm_hits_m, 1));

                                            cartesian_to_spherical(trans[i].x, trans[i].y,
                                                                   trans[i].z, own_heading, track.x,
                                                                   track.y, track.z, track.range,
                                                                   track.azimuth, track.elevation);
                                            refresh_track_source(track, current_time,
                                                                 local_support_window_s);
                                            refresh_track_identification(track, current_time);
                                        }

                                        found = true;
                                        break;
                                    }
                                }

                                if (!found) {
                                    for (auto it_tent = db.tentative_tracks.begin();
                                         it_tent != db.tentative_tracks.end(); ++it_tent) {
                                        auto &track = *it_tent;
                                        if (track.entity_id != msg.entity_ref &&
                                            track.track_id != msg.track_ref) {
                                            continue;
                                        }
                                        if (msg.timestamp <=
                                            track.last_datalink_update_time + 1.0e-6) {
                                            found = true;
                                            break;
                                        }

                                        track.time_since_update = 0.0;
                                        if (!track_has_local_geometry_this_update(track,
                                                                                  current_time)) {
                                            track.x = msg.location_x;
                                            track.y = msg.location_y;
                                            track.z = msg.location_z;
                                            track.vx = msg.velocity_x;
                                            track.vy = msg.velocity_y;
                                            track.vz = msg.velocity_z;
                                        }
                                        track.last_datalink_update_time = current_time;
                                        track.quality =
                                            std::max(track.quality, std::max(0.5, msg.quality));
                                        track.confidence =
                                            std::max(track.confidence, std::max(0.5, msg.quality));
                                        track.confirm_hit_count = std::max(
                                            track.confirm_hit_count, std::max(confirm_hits_m, 1));
                                        track.confirm_window_progress =
                                            std::max(track.confirm_window_progress,
                                                     std::max(confirm_hits_m, 1));
                                        const Alliance *target_alliance =
                                            referenced_entity_alliance(it.world(), msg.entity_ref);
                                        const TrackClass local_classification =
                                            classify_track_from_alliance(owner_alliance,
                                                                         target_alliance);
                                        if (track_has_recent_local_support(
                                                track, current_time, local_support_window_s) &&
                                            local_classification != TrackClass::Unknown) {
                                            track.classification = local_classification;
                                        } else if (msg_classification != TrackClass::Unknown) {
                                            track.classification = msg_classification;
                                        } else {
                                            track.classification = local_classification;
                                        }
                                        track.status = TrackStatus::Confirmed;

                                        cartesian_to_spherical(trans[i].x, trans[i].y, trans[i].z,
                                                               own_heading, track.x, track.y,
                                                               track.z, track.range, track.azimuth,
                                                               track.elevation);
                                        refresh_track_source(track, current_time,
                                                             local_support_window_s);
                                        refresh_track_identification(track, current_time);

                                        db.tracks.push_back(track);
                                        db.tentative_tracks.erase(it_tent);
                                        found = true;
                                        break;
                                    }
                                }

                                if (!found &&
                                    db.tracks.size() < static_cast<size_t>(db.max_tracks)) {
                                    auto track = make_track_from_report(
                                        msg, trans[i], owner_alliance, it.world(), current_time);
                                    if (msg_classification != TrackClass::Unknown) {
                                        track.classification = msg_classification;
                                    }
                                    refresh_track_source(track, current_time,
                                                         local_support_window_s);
                                    refresh_track_identification(track, current_time);
                                    db.tracks.push_back(track);
                                }
                            }
                        }
                    }

                    std::erase_if(db.tentative_tracks, [&](const SystemTrack &tr) {
                        return tr.time_since_update >
                               std::max(track_memory_s,
                                        scan_period * std::max(confirm_window_n, 1));
                    });

                    auto &t = db.tracks;
                    t.erase(std::remove_if(t.begin(), t.end(),
                                           [&](const SystemTrack &tr) {
                                               return tr.time_since_update >
                                                      track_drop_timeout_s(track_memory_s,
                                                                           scan_period);
                                           }),
                            t.end());
                    rebuild_public_tracks(db);
                }
            }
        });
}
