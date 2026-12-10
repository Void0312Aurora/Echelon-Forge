#pragma once

#include <flecs.h>
#include <algorithm>
#include <array>
#include <cctype>
#include <cstdint>
#include <cmath>
#include <limits>
#include <string>
#include <utility>
#include <spdlog/spdlog.h>

#include "components/basic/common.h"
#include "components/combat/common/damage_common.h"
#include "components/combat/health.h"
#include "components/combat/common/weapon_common.h"
#include "components/physics/dynamics.h"
#include "components/physics/forces.h"
#include "components/systems/ew.h"
#include "core/interfaces/engagement_effects_event_builder.h"
#include "core/interfaces/engagement_event_recorder.h"
#include "core/interfaces/effects_model.h"
#include "core/interfaces/stochastic_draw.h"

namespace {
inline double damage_rand_uniform01(uint64_t &state) {
    state = stochastic_draw::splitmix64_feedback_next(state);
    return stochastic_draw::stream_uniform01(state);
}

inline bool proximity_fuze_has_terminal_guidance_support(const Missile &missile) {
    if (missile.seeker_has_valid_track) {
        return true;
    }
    if (!missile.terminal_seeker_active) {
        return false;
    }
    return missile.seeker_mode == 1;
}

inline std::string damage_lower_ascii(std::string value) {
    std::transform(value.begin(), value.end(), value.begin(),
                   [](unsigned char ch) { return static_cast<char>(std::tolower(ch)); });
    return value;
}

inline std::string damage_resolved_fuze_type(const Missile &missile) {
    const std::string raw = damage_lower_ascii(fuze_profile_type(missile.fuze_profile));
    if (raw == "contact" || raw == "impact") {
        return "contact";
    }
    if (raw == "radarproximity" || raw == "radar_proximity" || raw == "rfproximity" ||
        raw == "rf_proximity") {
        return "radar_proximity";
    }
    if (raw == "laserproximity" || raw == "laser_proximity") {
        return "laser_proximity";
    }
    if (raw == "timed" || raw == "time") {
        return "timed";
    }
    return raw.empty() ? "proximity" : raw;
}

inline bool damage_fuze_is_contact(const std::string &fuze_type) {
    return fuze_type == "contact";
}

inline bool damage_fuze_is_timed(const std::string &fuze_type) {
    return fuze_type == "timed";
}

struct DamageFuzeSignatureEvidence {
    std::string source = "none";
    double target_signature = 0.0;
    double signature_scale = 1.0;
    double effective_reliability = 1.0;
};

struct DamageFuzeSurrogateEvidence {
    std::string sensor_opportunity_source = "none";
    double sensor_opportunity_score = 0.0;
    bool terminal_track_valid = false;
    bool target_detected = false;
    std::string target_detection_source = "none";
    double target_detection_confidence = 0.0;
    double target_detection_threshold = 0.0;
    std::string detonation_point_source = "unknown";
    double mechanism_coverage_score = 0.0;
};

inline bool damage_has_proximity_min_local_point(const Missile &missile);

inline double damage_target_rcs_from_aspect(const RCSProfile *rcs,
                                            const Transform &target_transform,
                                            const Transform &observer_transform) {
    if (!rcs) {
        return 5.0;
    }

    constexpr double kPi = 3.14159265358979323846;
    const double los_math_deg = std::atan2(observer_transform.y - target_transform.y,
                                           observer_transform.x - target_transform.x) *
                                180.0 / kPi;
    double los_nav_deg = 90.0 - los_math_deg;
    while (los_nav_deg < 0.0) {
        los_nav_deg += 360.0;
    }
    while (los_nav_deg >= 360.0) {
        los_nav_deg -= 360.0;
    }
    double aspect_deg = los_nav_deg - target_transform.heading;
    while (aspect_deg > 180.0) {
        aspect_deg -= 360.0;
    }
    while (aspect_deg < -180.0) {
        aspect_deg += 360.0;
    }

    const double aspect_abs = std::abs(aspect_deg);
    if (aspect_abs <= 45.0) {
        return std::max(1.0e-6, rcs->frontal_rcs);
    }
    if (aspect_abs >= 135.0) {
        return std::max(1.0e-6, rcs->rear_rcs);
    }
    return std::max(1.0e-6, rcs->side_rcs);
}

inline double damage_target_projected_size_signature(const HitboxConfig *hitboxes) {
    if (!hitboxes || hitboxes->hitboxes.empty()) {
        return 5.0;
    }

    double max_cross_section_m2 = 0.0;
    for (const Hitbox &box : hitboxes->hitboxes) {
        const double forward_area = std::max(0.0, box.dim_w * box.dim_h);
        const double side_area = std::max(0.0, box.dim_l * box.dim_h);
        const double plan_area = std::max(0.0, box.dim_l * box.dim_w);
        max_cross_section_m2 =
            std::max(max_cross_section_m2, std::max({forward_area, side_area, plan_area}));
    }
    return std::max(0.1, max_cross_section_m2);
}

inline DamageFuzeSignatureEvidence
damage_fuze_signature_evidence(const std::string &fuze_type, const Transform &missile_transform,
                               const Transform &target_transform, const RCSProfile *target_rcs,
                               const HitboxConfig *target_hitboxes, double fuze_reliability) {
    DamageFuzeSignatureEvidence evidence{};
    evidence.effective_reliability = std::clamp(fuze_reliability, 0.0, 1.0);

    if (fuze_type == "radar_proximity") {
        const double rcs_m2 =
            damage_target_rcs_from_aspect(target_rcs, target_transform, missile_transform);
        evidence.source = "target_rcs_aspect";
        evidence.target_signature = rcs_m2;
        evidence.signature_scale = std::clamp(std::sqrt(rcs_m2 / 5.0), 0.35, 1.25);
    } else if (fuze_type == "laser_proximity") {
        const double projected_area_m2 = damage_target_projected_size_signature(target_hitboxes);
        evidence.source = "target_projected_geometry";
        evidence.target_signature = projected_area_m2;
        evidence.signature_scale = std::clamp(std::sqrt(projected_area_m2 / 6.0), 0.45, 1.15);
    } else if (fuze_type == "proximity") {
        evidence.source = "generic_proximity";
        evidence.target_signature = 1.0;
        evidence.signature_scale = 1.0;
    }

    evidence.effective_reliability =
        std::clamp(fuze_reliability * evidence.signature_scale, 0.0, 1.0);
    return evidence;
}

inline double damage_fuze_detection_threshold(const std::string &fuze_type) {
    if (fuze_type == "radar_proximity") {
        return 0.18;
    }
    if (fuze_type == "laser_proximity") {
        return 0.22;
    }
    return 0.15;
}

inline double damage_mechanism_coverage_score(const Missile &missile, double range_score) {
    const double clamped_range = std::clamp(range_score, 0.0, 1.0);
    const std::string family = damage_lower_ascii(warhead_effect_family(missile.warhead_profile));

    // hit_to_kill: primary kill mechanism is direct structural penetration.
    // A proximity burst without direct hitbox intersection provides negligible
    // coverage because the kinetic penetrator missed the target.  Retain a
    // small residual (8%) for secondary blast/frag effects at very close range,
    // and preserve full coverage when the range score indicates a near-direct
    // hit (>=0.95, e.g. grazing contact or fuze triggering inside the hitbox).
    if (family == "hit_to_kill") {
        return clamped_range >= 0.95 ? clamped_range : clamped_range * 0.08;
    }

    if (family != "continuous_rod" || !damage_has_proximity_min_local_point(missile)) {
        return clamped_range;
    }

    const double lateral =
        std::sqrt(missile.proximity_min_local_right_m * missile.proximity_min_local_right_m +
                  missile.proximity_min_local_up_m * missile.proximity_min_local_up_m);
    const double axial = std::abs(missile.proximity_min_local_forward_m);
    const double side_sweep_score = lateral / std::max(1.0e-6, lateral + axial);
    return std::clamp(clamped_range * (0.25 + 0.75 * side_sweep_score), 0.0, 1.0);
}

inline DamageFuzeSurrogateEvidence
damage_fuze_surrogate_evidence(const Missile &missile, const std::string &fuze_type,
                               const DamageFuzeSignatureEvidence &signature,
                               double sensor_opportunity_score, double mechanism_range_quality,
                               double event_closure_mps, bool contact_fuze,
                               bool terminal_track_valid, bool online_sensor_trigger = false) {
    DamageFuzeSurrogateEvidence evidence{};
    evidence.sensor_opportunity_score = std::clamp(sensor_opportunity_score, 0.0, 1.0);
    evidence.terminal_track_valid = contact_fuze || terminal_track_valid;
    evidence.target_detection_source = contact_fuze ? "contact_surface" : signature.source;
    evidence.target_detection_threshold =
        contact_fuze ? 0.0 : damage_fuze_detection_threshold(fuze_type);
    evidence.mechanism_coverage_score =
        contact_fuze ? 1.0 : damage_mechanism_coverage_score(missile, mechanism_range_quality);

    if (contact_fuze) {
        evidence.sensor_opportunity_source = "contact_surface";
        evidence.target_detection_confidence = 1.0;
        evidence.target_detected = true;
        evidence.detonation_point_source = "contact_surface";
        return evidence;
    }

    const double closing_score =
        event_closure_mps > 1.0e-6 ? std::clamp(event_closure_mps / 150.0, 0.5, 1.0) : 1.0;
    const double signature_score = std::clamp(signature.signature_scale / 1.25, 0.0, 1.0);
    const double range_window_score = evidence.sensor_opportunity_score;
    evidence.sensor_opportunity_source = "proximity_sensor_window";
    evidence.target_detection_confidence =
        std::clamp(range_window_score * signature_score * closing_score *
                       (evidence.terminal_track_valid ? 1.0 : 0.0),
                   0.0, 1.0);
    evidence.target_detected =
        evidence.target_detection_confidence >= evidence.target_detection_threshold;
    if (online_sensor_trigger) {
        evidence.detonation_point_source = missile.fuze_profile.delay_s > 0.0
                                               ? "online_sensor_delay_solution"
                                               : "online_sensor_current_point";
    } else {
        evidence.detonation_point_source = missile.fuze_profile.delay_s > 0.0
                                               ? "sensor_window_delay_solution"
                                               : "nearest_point_fallback";
    }
    return evidence;
}

inline double damage_fuze_detonation_probability(bool contact_fuze, double fuze_reliability,
                                                 const DamageFuzeSurrogateEvidence &surrogate) {
    const double reliability = std::clamp(fuze_reliability, 0.0, 1.0);
    if (contact_fuze) {
        return reliability;
    }
    if (!surrogate.terminal_track_valid || !surrogate.target_detected) {
        return 0.0;
    }
    return reliability * std::clamp(surrogate.sensor_opportunity_score, 0.0, 1.0);
}

inline std::string damage_fuze_trigger_type(const Missile &missile) {
    const std::string fuze_type = damage_resolved_fuze_type(missile);
    if (damage_fuze_is_contact(fuze_type)) {
        return "contact_fuze";
    }
    if (damage_fuze_is_timed(fuze_type)) {
        return "timed_fuze";
    }
    return "proximity_fuze";
}

inline bool damage_fuze_uses_online_sensor_trigger(const Missile &missile) {
    return damage_lower_ascii(missile.fuze_profile.trigger_logic) == "online_sensor";
}

inline double damage_contact_fuze_surface_tolerance_m(const Missile &missile) {
    const double authored_trigger = missile.fuze_profile.trigger_radius_m;
    if (std::isfinite(authored_trigger) && authored_trigger > 0.0 && authored_trigger <= 2.0) {
        return authored_trigger;
    }
    return 0.25;
}

inline double damage_soft_proximity_trigger_radius_m(const Missile &missile,
                                                     double trigger_radius_m) {
    const double reliable_radius_m = std::max(1.0e-6, trigger_radius_m);
    double soft_radius_m = reliable_radius_m;
    const WarheadProfile &warhead = missile.warhead_profile;
    if (std::isfinite(warhead.projection_max_radius_m) && warhead.projection_max_radius_m > 0.0) {
        soft_radius_m = std::max(soft_radius_m, warhead.projection_max_radius_m);
    }
    if (std::isfinite(warhead.lethal_radius_m) && warhead.lethal_radius_m > 0.0) {
        soft_radius_m = std::max(soft_radius_m, warhead.lethal_radius_m);
    }

    const double max_tail_radius_m = std::max(reliable_radius_m, reliable_radius_m + 25.0);
    return std::clamp(soft_radius_m, reliable_radius_m, max_tail_radius_m);
}

inline double damage_proximity_sensor_opportunity_score(double miss_distance_m,
                                                        double reliable_radius_m,
                                                        double soft_radius_m) {
    if (!std::isfinite(miss_distance_m)) {
        return 0.0;
    }
    const double reliable = std::max(1.0e-6, reliable_radius_m);
    const double soft = std::max(reliable, soft_radius_m);
    if (miss_distance_m <= reliable) {
        return 1.0;
    }
    if (miss_distance_m >= soft || soft <= reliable + 1.0e-6) {
        return 0.0;
    }
    const double tail_fraction = (soft - miss_distance_m) / (soft - reliable);
    return std::clamp(tail_fraction * tail_fraction, 0.0, 1.0);
}

inline double damage_proximity_mechanism_range_quality(double miss_distance_m,
                                                       double reliable_radius_m,
                                                       double soft_radius_m) {
    if (!std::isfinite(miss_distance_m)) {
        return 0.0;
    }
    const double reliable = std::max(1.0e-6, reliable_radius_m);
    const double soft = std::max(reliable, soft_radius_m);
    const double quality_radius_m = soft > reliable + 1.0e-6 ? soft : reliable;
    return std::clamp(1.0 - miss_distance_m / quality_radius_m, 0.0, 1.0);
}

inline std::array<double, 3> damage_world_point_to_local_body(const Transform &target_transform,
                                                              double world_x, double world_y,
                                                              double world_z);

inline std::array<double, 3> damage_local_body_point_to_world(const Transform &target_transform,
                                                              double local_forward_m,
                                                              double local_right_m,
                                                              double local_up_m);

inline double damage_hitbox_surface_distance_local(const std::array<double, 3> &local_point,
                                                   const Hitbox &box) {
    const double min_x = box.offset_x - box.dim_l * 0.5;
    const double max_x = box.offset_x + box.dim_l * 0.5;
    const double min_y = box.offset_y - box.dim_w * 0.5;
    const double max_y = box.offset_y + box.dim_w * 0.5;
    const double min_z = box.offset_z - box.dim_h * 0.5;
    const double max_z = box.offset_z + box.dim_h * 0.5;

    const double dx = std::max({min_x - local_point[0], 0.0, local_point[0] - max_x});
    const double dy = std::max({min_y - local_point[1], 0.0, local_point[1] - max_y});
    const double dz = std::max({min_z - local_point[2], 0.0, local_point[2] - max_z});
    return std::sqrt(dx * dx + dy * dy + dz * dz);
}

inline bool damage_point_inside_hitbox_local(const std::array<double, 3> &local_point,
                                             const Hitbox &box) {
    return local_point[0] >= box.offset_x - box.dim_l * 0.5 &&
           local_point[0] <= box.offset_x + box.dim_l * 0.5 &&
           local_point[1] >= box.offset_y - box.dim_w * 0.5 &&
           local_point[1] <= box.offset_y + box.dim_w * 0.5 &&
           local_point[2] >= box.offset_z - box.dim_h * 0.5 &&
           local_point[2] <= box.offset_z + box.dim_h * 0.5;
}

inline double damage_hitbox_penetration_depth_local(const std::array<double, 3> &local_point,
                                                    const Hitbox &box) {
    if (!damage_point_inside_hitbox_local(local_point, box)) {
        return 0.0;
    }
    const double min_x = box.offset_x - box.dim_l * 0.5;
    const double max_x = box.offset_x + box.dim_l * 0.5;
    const double min_y = box.offset_y - box.dim_w * 0.5;
    const double max_y = box.offset_y + box.dim_w * 0.5;
    const double min_z = box.offset_z - box.dim_h * 0.5;
    const double max_z = box.offset_z + box.dim_h * 0.5;
    return std::max(0.0, std::min({
                             local_point[0] - min_x,
                             max_x - local_point[0],
                             local_point[1] - min_y,
                             max_y - local_point[1],
                             local_point[2] - min_z,
                             max_z - local_point[2],
                         }));
}

struct DamageContactFuzeEvidence {
    double surface_distance_m = 0.0;
    double penetration_depth_m = 0.0;
    bool inside_hitbox = false;
};

inline DamageContactFuzeEvidence damage_contact_fuze_evidence(const Transform &target_transform,
                                                              double world_x, double world_y,
                                                              double world_z,
                                                              const HitboxConfig *hitboxes) {
    DamageContactFuzeEvidence evidence{};
    if (!hitboxes || hitboxes->hitboxes.empty()) {
        const double dx = world_x - target_transform.x;
        const double dy = world_y - target_transform.y;
        const double dz = world_z - target_transform.z;
        evidence.surface_distance_m = std::sqrt(dx * dx + dy * dy + dz * dz);
        return evidence;
    }

    const auto local_point =
        damage_world_point_to_local_body(target_transform, world_x, world_y, world_z);
    double min_surface_distance_m = std::numeric_limits<double>::infinity();
    double max_penetration_depth_m = 0.0;
    bool inside_hitbox = false;
    for (const auto &box : hitboxes->hitboxes) {
        min_surface_distance_m = std::min(min_surface_distance_m,
                                          damage_hitbox_surface_distance_local(local_point, box));
        if (damage_point_inside_hitbox_local(local_point, box)) {
            inside_hitbox = true;
            max_penetration_depth_m = std::max(
                max_penetration_depth_m, damage_hitbox_penetration_depth_local(local_point, box));
        }
    }

    evidence.surface_distance_m =
        std::isfinite(min_surface_distance_m) ? min_surface_distance_m : 0.0;
    evidence.penetration_depth_m = max_penetration_depth_m;
    evidence.inside_hitbox = inside_hitbox;
    return evidence;
}

// Exact segment vs rounded AABB in target body axes. Splitting at slab crossings
// makes squared Euclidean surface distance quadratic on each interval; an
// expanded AABB alone would incorrectly admit points outside rounded corners.
inline double damage_segment_hitbox_fraction(const std::array<double, 3> &start,
                                             const std::array<double, 3> &finish, const Hitbox &box,
                                             double tolerance) {
    const std::array<double, 3> center{box.offset_x, box.offset_y, box.offset_z};
    const std::array<double, 3> half{box.dim_l * 0.5, box.dim_w * 0.5, box.dim_h * 0.5};
    std::array<double, 8> cuts{0.0, 1.0};
    size_t count = 2;
    for (size_t axis = 0; axis < 3; ++axis) {
        if (!std::isfinite(start[axis]) || !std::isfinite(finish[axis]) ||
            !std::isfinite(center[axis]) || !std::isfinite(half[axis]) || half[axis] < 0.0) {
            return std::numeric_limits<double>::infinity();
        }
        const double delta = finish[axis] - start[axis];
        if (delta == 0.0) continue;
        for (double face : {center[axis] - half[axis], center[axis] + half[axis]}) {
            const double tau = (face - start[axis]) / delta;
            if (tau > 0.0 && tau < 1.0) cuts[count++] = tau;
        }
    }
    if (tolerance == 0.0) {
        double enter = 0.0, leave = 1.0;
        for (size_t axis = 0; axis < 3; ++axis) {
            const double delta = finish[axis] - start[axis];
            if (delta == 0.0) {
                if (std::abs(start[axis] - center[axis]) > half[axis]) {
                    return std::numeric_limits<double>::infinity();
                }
                continue;
            }
            const double first = (center[axis] - half[axis] - start[axis]) / delta;
            const double last = (center[axis] + half[axis] - start[axis]) / delta;
            enter = std::max(enter, std::min(first, last));
            leave = std::min(leave, std::max(first, last));
            if (enter > leave) return std::numeric_limits<double>::infinity();
        }
        // An infinitesimal inset keeps the world/body round trip on the inside
        // of a crossing face, so the effects model sees the same intersection.
        return enter > 0.0 ? enter + (leave - enter) * 1.0e-9 : enter;
    }
    // At most two endpoints plus two slab crossings per axis. Insertion sort
    // keeps this tiny prefix explicitly bounded instead of sending a dynamic
    // end iterator through the general-purpose introsort implementation.
    for (size_t index = 1; index < count && index < cuts.size(); ++index) {
        const double cut = cuts[index];
        size_t position = index;
        while (position > 0 && cut < cuts[position - 1]) {
            cuts[position] = cuts[position - 1];
            --position;
        }
        cuts[position] = cut;
    }
    for (size_t index = 1; index < count; ++index) {
        const double lo = cuts[index - 1];
        const double hi = cuts[index];
        const double mid = (lo + hi) * 0.5;
        double a = 0.0, b = 0.0, c = -tolerance * tolerance;
        for (size_t axis = 0; axis < 3; ++axis) {
            const double delta = finish[axis] - start[axis];
            const double value = start[axis] + delta * mid;
            const double face =
                std::clamp(value, center[axis] - half[axis], center[axis] + half[axis]);
            if (value == face) continue;
            const double offset = start[axis] + delta * lo - face;
            a += delta * delta;
            b += 2.0 * offset * delta;
            c += offset * offset;
        }
        if (c <= 0.0) return lo;
        if (a <= 0.0) continue;
        const double minimum = std::clamp(-b / (2.0 * a), 0.0, hi - lo);
        if ((a * minimum + b) * minimum + c > 0.0) continue;
        // Bisection of this monotone side of the quadratic also handles a
        // tangent (zero discriminant) without catastrophic root cancellation.
        double left = 0.0, right = minimum;
        for (int iteration = 0; iteration < 60; ++iteration) {
            const double tau = (left + right) * 0.5;
            if ((a * tau + b) * tau + c <= 0.0)
                right = tau;
            else
                left = tau;
        }
        return lo + right;
    }
    return std::numeric_limits<double>::infinity();
}

inline double damage_target_surface_distance_m(const Transform &target_transform, double world_x,
                                               double world_y, double world_z,
                                               const HitboxConfig *hitboxes) {
    if (!hitboxes || hitboxes->hitboxes.empty()) {
        const double dx = world_x - target_transform.x;
        const double dy = world_y - target_transform.y;
        const double dz = world_z - target_transform.z;
        return std::sqrt(dx * dx + dy * dy + dz * dz);
    }

    const auto local_point =
        damage_world_point_to_local_body(target_transform, world_x, world_y, world_z);
    double min_surface_distance_m = std::numeric_limits<double>::infinity();
    for (const auto &box : hitboxes->hitboxes) {
        min_surface_distance_m = std::min(min_surface_distance_m,
                                          damage_hitbox_surface_distance_local(local_point, box));
    }
    return min_surface_distance_m;
}

inline void sync_platform_damage_loss_state(Health &health, PlatformDamageState &damage,
                                            bool force_lost = false) {
    damage.mission_capability = std::clamp(damage.mission_capability, 0.0, 1.0);
    damage.mobility_capability = std::clamp(damage.mobility_capability, 0.0, 1.0);
    damage.sensor_capability = std::clamp(damage.sensor_capability, 0.0, 1.0);
    damage.survivability_margin = std::clamp(damage.survivability_margin, 0.0, 1.0);

    damage.mission_kill = damage.mission_capability <= 0.25;
    damage.mobility_kill = damage.mobility_capability <= 0.25;
    damage.sensor_kill = damage.sensor_capability <= 0.25;

    if (force_lost || damage.survivability_margin <= 0.0 || health.current_hp <= 0.0) {
        damage.loss_state = PlatformLossState::Lost;
    } else if (damage.mobility_kill) {
        damage.loss_state = PlatformLossState::MobilityKill;
    } else if (damage.sensor_kill) {
        damage.loss_state = PlatformLossState::SensorKill;
    } else if (damage.mission_kill) {
        damage.loss_state = PlatformLossState::MissionKill;
    } else {
        damage.loss_state = PlatformLossState::CombatCapable;
    }

    health.mission_kill = damage.mission_kill;
    health.mobility_kill = damage.mobility_kill;
    health.sensor_kill = damage.sensor_kill;
}

inline bool engagement_damage_snapshot_changed(const EngagementDamageStateSnapshot &before,
                                               const EngagementDamageStateSnapshot &after) {
    constexpr double epsilon = 1.0e-6;
    const bool aircraft_damage_changed =
        before.has_aircraft_damage != after.has_aircraft_damage ||
        std::abs(before.flight_control_integrity - after.flight_control_integrity) > epsilon ||
        std::abs(before.hydraulic_integrity - after.hydraulic_integrity) > epsilon ||
        std::abs(before.hydraulic_pressure_availability - after.hydraulic_pressure_availability) >
            epsilon ||
        std::abs(before.propulsion_integrity - after.propulsion_integrity) > epsilon ||
        std::abs(before.fuel_system_integrity - after.fuel_system_integrity) > epsilon ||
        std::abs(before.fuel_leak_severity - after.fuel_leak_severity) > epsilon ||
        std::abs(before.avionics_integrity - after.avionics_integrity) > epsilon ||
        std::abs(before.structural_integrity - after.structural_integrity) > epsilon ||
        std::abs(before.crew_effectiveness - after.crew_effectiveness) > epsilon ||
        std::abs(before.pilot_effectiveness - after.pilot_effectiveness) > epsilon ||
        std::abs(before.mission_crew_effectiveness - after.mission_crew_effectiveness) > epsilon ||
        std::abs(before.command_navigation_integrity - after.command_navigation_integrity) >
            epsilon ||
        std::abs(before.fire_severity - after.fire_severity) > epsilon;
    return before.entity_active != after.entity_active ||
           std::abs(before.hp - after.hp) > epsilon ||
           std::abs(before.mission_capability - after.mission_capability) > epsilon ||
           std::abs(before.mobility_capability - after.mobility_capability) > epsilon ||
           std::abs(before.sensor_capability - after.sensor_capability) > epsilon ||
           std::abs(before.survivability_margin - after.survivability_margin) > epsilon ||
           before.mission_kill != after.mission_kill ||
           before.mobility_kill != after.mobility_kill || before.sensor_kill != after.sensor_kill ||
           before.forced_landing != after.forced_landing ||
           before.flight_control_kill != after.flight_control_kill ||
           before.propulsion_kill != after.propulsion_kill || before.crew_kill != after.crew_kill ||
           before.loss_state != after.loss_state || aircraft_damage_changed;
}

inline std::array<double, 3> damage_world_point_to_local_body(const Transform &target_transform,
                                                              double world_x, double world_y,
                                                              double world_z) {
    const Math::Vector3 local = Math::world_to_body(
        {
            world_x - target_transform.x,
            world_y - target_transform.y,
            world_z - target_transform.z,
        },
        target_transform);
    return {
        local.x,
        -local.y,
        local.z,
    };
}

inline std::array<double, 3> damage_local_body_point_to_world(const Transform &target_transform,
                                                              double local_forward_m,
                                                              double local_right_m,
                                                              double local_up_m) {
    const Math::Vector3 world_delta =
        Math::body_to_world({local_forward_m, -local_right_m, local_up_m}, target_transform);
    return {
        target_transform.x + world_delta.x,
        target_transform.y + world_delta.y,
        target_transform.z + world_delta.z,
    };
}

inline bool damage_has_proximity_min_local_point(const Missile &missile) {
    return std::isfinite(missile.proximity_min_local_forward_m) &&
           std::isfinite(missile.proximity_min_local_right_m) &&
           std::isfinite(missile.proximity_min_local_up_m);
}

inline bool damage_has_proximity_last_sample(const Missile &missile) {
    return std::isfinite(missile.proximity_last_sample_time_s) &&
           std::isfinite(missile.proximity_last_missile_x_m) &&
           std::isfinite(missile.proximity_last_missile_y_m) &&
           std::isfinite(missile.proximity_last_missile_z_m) &&
           std::isfinite(missile.proximity_last_target_x_m) &&
           std::isfinite(missile.proximity_last_target_y_m) &&
           std::isfinite(missile.proximity_last_target_z_m);
}

inline void damage_record_proximity_min_world_point(Missile &missile,
                                                    const Transform &target_transform,
                                                    double missile_world_x, double missile_world_y,
                                                    double missile_world_z, double current_time,
                                                    double distance_m) {
    missile.proximity_min_dist_m = distance_m;
    missile.proximity_min_time_s = current_time;
    const auto local_point = damage_world_point_to_local_body(target_transform, missile_world_x,
                                                              missile_world_y, missile_world_z);
    missile.proximity_min_local_forward_m = local_point[0];
    missile.proximity_min_local_right_m = local_point[1];
    missile.proximity_min_local_up_m = local_point[2];
}

inline void damage_record_proximity_min_point(Missile &missile, const Transform &target_transform,
                                              const Transform &missile_transform,
                                              double current_time, double distance_m) {
    damage_record_proximity_min_world_point(missile, target_transform, missile_transform.x,
                                            missile_transform.y, missile_transform.z, current_time,
                                            distance_m);
}

inline void damage_store_proximity_sample(Missile &missile, const Transform &target_transform,
                                          const Transform &missile_transform, double current_time,
                                          double distance_m) {
    missile.proximity_last_sample_time_s = current_time;
    missile.proximity_last_missile_x_m = missile_transform.x;
    missile.proximity_last_missile_y_m = missile_transform.y;
    missile.proximity_last_missile_z_m = missile_transform.z;
    missile.proximity_last_target_x_m = target_transform.x;
    missile.proximity_last_target_y_m = target_transform.y;
    missile.proximity_last_target_z_m = target_transform.z;
    missile.proximity_last_dist_m = distance_m;
}

// Samples carry translation, not angular history: hold the observed body basis
// fixed while interpolating relative translation. On a first observation only,
// velocity supplies the missing translation history when available.
inline Transform damage_pose_at_time(const Transform &now, const Velocity *velocity,
                                     const Missile &missile, bool target, double time,
                                     double current_time) {
    Transform pose = now;
    const double duration = current_time - missile.proximity_last_sample_time_s;
    if (damage_has_proximity_last_sample(missile) && duration > 0.0 &&
        time >= missile.proximity_last_sample_time_s && time <= current_time) {
        const double tau = (time - missile.proximity_last_sample_time_s) / duration;
        const double x =
            target ? missile.proximity_last_target_x_m : missile.proximity_last_missile_x_m;
        const double y =
            target ? missile.proximity_last_target_y_m : missile.proximity_last_missile_y_m;
        const double z =
            target ? missile.proximity_last_target_z_m : missile.proximity_last_missile_z_m;
        pose.x = x + (now.x - x) * tau;
        pose.y = y + (now.y - y) * tau;
        pose.z = z + (now.z - z) * tau;
    } else if (velocity) {
        pose.x += velocity->vx * (time - current_time);
        pose.y += velocity->vy * (time - current_time);
        pose.z += velocity->vz * (time - current_time);
    }
    return pose;
}

struct DamageContactSweep {
    bool hit = false;
    double time_s = 0.0;
    Transform missile_pose{};
    Transform target_pose{};
    DamageContactFuzeEvidence evidence{};
};

inline DamageContactSweep damage_contact_fuze_sweep(const Missile &missile, const Transform &target,
                                                    const Transform &munition,
                                                    const HitboxConfig *hitboxes,
                                                    double current_time, double step_s,
                                                    const Velocity *missile_velocity,
                                                    const Velocity *target_velocity) {
    DamageContactSweep result{};
    Transform target_start = target;
    Transform missile_start = munition;
    const bool has_segment = damage_has_proximity_last_sample(missile) &&
                             missile.proximity_last_sample_time_s < current_time;
    double start_time = current_time;
    if (has_segment) {
        start_time = missile.proximity_last_sample_time_s;
        target_start.x = missile.proximity_last_target_x_m;
        target_start.y = missile.proximity_last_target_y_m;
        target_start.z = missile.proximity_last_target_z_m;
        missile_start.x = missile.proximity_last_missile_x_m;
        missile_start.y = missile.proximity_last_missile_y_m;
        missile_start.z = missile.proximity_last_missile_z_m;
    } else if (missile_velocity || target_velocity) {
        start_time = std::min(current_time, std::max(missile.launch_time, current_time - step_s));
        missile_start = damage_pose_at_time(munition, missile_velocity, missile, false, start_time,
                                            current_time);
        target_start =
            damage_pose_at_time(target, target_velocity, missile, true, start_time, current_time);
    }
    const auto start = damage_world_point_to_local_body(target_start, missile_start.x,
                                                        missile_start.y, missile_start.z);
    const auto finish =
        damage_world_point_to_local_body(target, munition.x, munition.y, munition.z);
    const Hitbox fallback{}; // Preserve point-target fallback without invented geometry.
    const auto first_fraction = [&](double tolerance) {
        double tau = std::numeric_limits<double>::infinity();
        if (!hitboxes || hitboxes->hitboxes.empty()) {
            return damage_segment_hitbox_fraction(start, finish, fallback, tolerance);
        }
        for (const auto &box : hitboxes->hitboxes) {
            tau = std::min(tau, damage_segment_hitbox_fraction(start, finish, box, tolerance));
        }
        return tau;
    };
    // Prefer real authored-box intersection; surface tolerance is fallback,
    // never evidence of direct structural intersection.
    double tau = first_fraction(0.0);
    if (!std::isfinite(tau)) tau = first_fraction(damage_contact_fuze_surface_tolerance_m(missile));
    if (!std::isfinite(tau)) return result;
    // Select the representable point immediately inside an entering face.
    if (tau > 0.0 && tau < 1.0) tau = std::nextafter(tau, 1.0);
    result.hit = true;
    result.time_s = start_time + (current_time - start_time) * tau;
    result.target_pose = target;
    result.target_pose.x = target_start.x + (target.x - target_start.x) * tau;
    result.target_pose.y = target_start.y + (target.y - target_start.y) * tau;
    result.target_pose.z = target_start.z + (target.z - target_start.z) * tau;
    result.missile_pose = munition;
    result.missile_pose.x = missile_start.x + (munition.x - missile_start.x) * tau;
    result.missile_pose.y = missile_start.y + (munition.y - missile_start.y) * tau;
    result.missile_pose.z = missile_start.z + (munition.z - missile_start.z) * tau;
    result.evidence =
        damage_contact_fuze_evidence(result.target_pose, result.missile_pose.x,
                                     result.missile_pose.y, result.missile_pose.z, hitboxes);
    return result;
}

inline bool damage_record_proximity_segment_min_point(Missile &missile,
                                                      const Transform &target_transform,
                                                      const Transform &missile_transform,
                                                      double current_time,
                                                      double current_distance_m) {
    if (!damage_has_proximity_last_sample(missile)) {
        if (current_distance_m < missile.proximity_min_dist_m) {
            damage_record_proximity_min_point(missile, target_transform, missile_transform,
                                              current_time, current_distance_m);
            return true;
        }
        return false;
    }

    const std::array<double, 3> previous_missile{
        missile.proximity_last_missile_x_m,
        missile.proximity_last_missile_y_m,
        missile.proximity_last_missile_z_m,
    };
    const std::array<double, 3> previous_target{
        missile.proximity_last_target_x_m,
        missile.proximity_last_target_y_m,
        missile.proximity_last_target_z_m,
    };
    const std::array<double, 3> current_missile{
        missile_transform.x,
        missile_transform.y,
        missile_transform.z,
    };
    const std::array<double, 3> current_target{
        target_transform.x,
        target_transform.y,
        target_transform.z,
    };
    const std::array<double, 3> previous_relative{
        previous_missile[0] - previous_target[0],
        previous_missile[1] - previous_target[1],
        previous_missile[2] - previous_target[2],
    };
    const std::array<double, 3> current_relative{
        current_missile[0] - current_target[0],
        current_missile[1] - current_target[1],
        current_missile[2] - current_target[2],
    };
    const std::array<double, 3> segment{
        current_relative[0] - previous_relative[0],
        current_relative[1] - previous_relative[1],
        current_relative[2] - previous_relative[2],
    };
    const double segment_len_sq =
        segment[0] * segment[0] + segment[1] * segment[1] + segment[2] * segment[2];
    double tau = 1.0;
    if (segment_len_sq > 1.0e-12) {
        const double dot = previous_relative[0] * segment[0] + previous_relative[1] * segment[1] +
                           previous_relative[2] * segment[2];
        tau = std::clamp(-dot / segment_len_sq, 0.0, 1.0);
    }

    const std::array<double, 3> closest_relative{
        previous_relative[0] + segment[0] * tau,
        previous_relative[1] + segment[1] * tau,
        previous_relative[2] + segment[2] * tau,
    };
    const double closest_distance_m = std::sqrt(closest_relative[0] * closest_relative[0] +
                                                closest_relative[1] * closest_relative[1] +
                                                closest_relative[2] * closest_relative[2]);
    if (!(closest_distance_m < missile.proximity_min_dist_m)) {
        return false;
    }

    const double previous_time = missile.proximity_last_sample_time_s;
    const double closest_time_s = std::isfinite(previous_time)
                                      ? previous_time + (current_time - previous_time) * tau
                                      : current_time;
    const std::array<double, 3> closest_missile{
        previous_missile[0] + (current_missile[0] - previous_missile[0]) * tau,
        previous_missile[1] + (current_missile[1] - previous_missile[1]) * tau,
        previous_missile[2] + (current_missile[2] - previous_missile[2]) * tau,
    };
    const std::array<double, 3> closest_target{
        previous_target[0] + (current_target[0] - previous_target[0]) * tau,
        previous_target[1] + (current_target[1] - previous_target[1]) * tau,
        previous_target[2] + (current_target[2] - previous_target[2]) * tau,
    };
    Transform target_at_closest = target_transform;
    target_at_closest.x = closest_target[0];
    target_at_closest.y = closest_target[1];
    target_at_closest.z = closest_target[2];
    damage_record_proximity_min_world_point(missile, target_at_closest, closest_missile[0],
                                            closest_missile[1], closest_missile[2], closest_time_s,
                                            closest_distance_m);
    return true;
}

inline std::array<double, 3>
damage_effective_detonation_world_point(const Missile &missile, const Transform &target_transform,
                                        const Transform &fallback_missile_transform,
                                        bool contact_fuze, bool timed_fuze) {
    const bool online_sensor_trigger = damage_fuze_uses_online_sensor_trigger(missile);
    if (!contact_fuze && !timed_fuze && !online_sensor_trigger &&
        damage_has_proximity_min_local_point(missile)) {
        return damage_local_body_point_to_world(
            target_transform, missile.proximity_min_local_forward_m,
            missile.proximity_min_local_right_m, missile.proximity_min_local_up_m);
    }

    if (std::isfinite(missile.fuze_detonation_x) && std::isfinite(missile.fuze_detonation_y) &&
        std::isfinite(missile.fuze_detonation_z)) {
        return {
            missile.fuze_detonation_x,
            missile.fuze_detonation_y,
            missile.fuze_detonation_z,
        };
    }

    return {
        fallback_missile_transform.x,
        fallback_missile_transform.y,
        fallback_missile_transform.z,
    };
}

inline std::array<double, 3>
damage_online_sensor_detonation_world_point(const Missile &missile,
                                            const Transform &target_transform,
                                            const Transform &fallback_missile_transform) {
    if (!std::isfinite(missile.fuze_detonation_x) || !std::isfinite(missile.fuze_detonation_y) ||
        !std::isfinite(missile.fuze_detonation_z) ||
        !std::isfinite(missile.proximity_last_target_x_m) ||
        !std::isfinite(missile.proximity_last_target_y_m) ||
        !std::isfinite(missile.proximity_last_target_z_m)) {
        return damage_effective_detonation_world_point(missile, target_transform,
                                                       fallback_missile_transform, false, false);
    }

    Transform target_at_trigger = target_transform;
    target_at_trigger.x = missile.proximity_last_target_x_m;
    target_at_trigger.y = missile.proximity_last_target_y_m;
    target_at_trigger.z = missile.proximity_last_target_z_m;
    const auto local_point =
        damage_world_point_to_local_body(target_at_trigger, missile.fuze_detonation_x,
                                         missile.fuze_detonation_y, missile.fuze_detonation_z);
    return damage_local_body_point_to_world(target_transform, local_point[0], local_point[1],
                                            local_point[2]);
}

inline std::array<double, 3> damage_velocity_axis_in_target_body(const Transform &target_transform,
                                                                 const Velocity *missile_velocity) {
    if (!missile_velocity) {
        return {0.0, 0.0, 0.0};
    }
    const double norm = std::sqrt(missile_velocity->vx * missile_velocity->vx +
                                  missile_velocity->vy * missile_velocity->vy +
                                  missile_velocity->vz * missile_velocity->vz);
    if (norm <= 1.0e-9) {
        return {0.0, 0.0, 0.0};
    }
    const auto local_velocity = damage_world_point_to_local_body(
        target_transform, target_transform.x + missile_velocity->vx,
        target_transform.y + missile_velocity->vy, target_transform.z + missile_velocity->vz);
    return {
        local_velocity[0] / norm,
        local_velocity[1] / norm,
        local_velocity[2] / norm,
    };
}

inline double damage_closure_mps(const Transform &missile_transform,
                                 const Transform &target_transform,
                                 const Velocity *missile_velocity,
                                 const Velocity *target_velocity) {
    if (!missile_velocity) {
        return 0.0;
    }
    const double target_vx = target_velocity ? target_velocity->vx : 0.0;
    const double target_vy = target_velocity ? target_velocity->vy : 0.0;
    const double target_vz = target_velocity ? target_velocity->vz : 0.0;
    const double rel_vx = target_vx - missile_velocity->vx;
    const double rel_vy = target_vy - missile_velocity->vy;
    const double rel_vz = target_vz - missile_velocity->vz;
    const double dx = target_transform.x - missile_transform.x;
    const double dy = target_transform.y - missile_transform.y;
    const double dz = target_transform.z - missile_transform.z;
    const double range = std::sqrt(dx * dx + dy * dy + dz * dz);
    if (range <= 1.0e-6) {
        return std::sqrt(rel_vx * rel_vx + rel_vy * rel_vy + rel_vz * rel_vz);
    }
    const double ux = dx / range;
    const double uy = dy / range;
    const double uz = dz / range;
    return std::max(0.0, -(rel_vx * ux + rel_vy * uy + rel_vz * uz));
}

inline std::string damage_nearest_approach_aspect_bucket(double local_forward_m,
                                                         double local_right_m) {
    if (!std::isfinite(local_forward_m) || !std::isfinite(local_right_m)) {
        return "unknown";
    }
    if (std::abs(local_forward_m) >= std::abs(local_right_m)) {
        return local_forward_m >= 0.0 ? "nose" : "tail";
    }
    return "beam";
}

inline void damage_record_nearest_approach_event(flecs::entity munition_entity,
                                                 const Missile &missile,
                                                 const EngagementEventRecorderRef *recorder_ref,
                                                 const std::string &reason, double current_time,
                                                 double nearest_approach_time_s,
                                                 double miss_distance_m, double closure_mps) {
    if (!recorder_ref || !recorder_ref->recorder) {
        return;
    }
    if (!std::isfinite(miss_distance_m) || !damage_has_proximity_min_local_point(missile)) {
        return;
    }

    NearestApproachEvent event{};
    event.header.stage = std::string(kLethalityChainStageNearestApproach);
    event.header.status = "observed";
    event.header.reason = reason;
    event.header.source_time_s =
        std::isfinite(nearest_approach_time_s) ? nearest_approach_time_s : current_time;
    event.header.fidelity_mode = "runtime";
    event.header.evidence_level = "observed_runtime";
    event.header.confidence = 1.0;
    event.nearest_approach_time_s = event.header.source_time_s;
    event.miss_distance_m = miss_distance_m;
    event.local_forward_m = missile.proximity_min_local_forward_m;
    event.local_right_m = missile.proximity_min_local_right_m;
    event.local_up_m = missile.proximity_min_local_up_m;
    event.closure_mps = closure_mps;
    event.aspect_bucket =
        damage_nearest_approach_aspect_bucket(event.local_forward_m, event.local_right_m);

    EngagementNearestApproachEventRecord record{};
    record.munition_entity_id = static_cast<std::uint64_t>(munition_entity.id());
    record.shooter_id = missile.attacker_id;
    record.target_id = missile.target_id;
    record.event = std::move(event);
    (void)recorder_ref->recorder->record_nearest_approach_event(std::move(record));
}

inline void damage_record_fuze_evaluation_event(
    flecs::entity munition_entity, const Missile &missile,
    const EngagementEventRecorderRef *recorder_ref, const std::string &reason, bool armed,
    bool triggered, double current_time, double delay_s, double reliability, double sample,
    double trigger_radius_m, bool contact_fuze, const DamageContactFuzeEvidence &contact_evidence,
    bool direct_hitbox_intersection = false,
    const DamageFuzeSurrogateEvidence &surrogate = DamageFuzeSurrogateEvidence{}) {
    if (!recorder_ref || !recorder_ref->recorder) {
        return;
    }

    FuzeEvaluationEvent event{};
    event.header.stage = std::string(kLethalityChainStageFuze);
    event.header.status = "evaluated";
    event.header.reason = reason;
    event.header.source_time_s = current_time;
    event.header.fidelity_mode = "runtime";
    event.header.evidence_level = "observed_runtime";
    event.header.confidence = 1.0;
    event.fuze_type = fuze_profile_type(missile.fuze_profile);
    event.armed = armed;
    event.triggered = triggered;
    event.failure_reason = triggered ? "" : reason;
    event.delay_s = std::max(0.0, delay_s);
    event.reliability = std::clamp(reliability, 0.0, 1.0);
    event.sample = std::clamp(sample, 0.0, 1.0);
    event.expected_detonation_probability = armed ? event.reliability : 0.0;
    event.sampled_outcome = true;
    event.trigger_radius_m = trigger_radius_m;
    event.contact_surface_distance_m = contact_fuze ? contact_evidence.surface_distance_m : 0.0;
    event.contact_penetration_depth_m = contact_fuze ? contact_evidence.penetration_depth_m : 0.0;
    event.contact_surface_tolerance_m =
        contact_fuze ? damage_contact_fuze_surface_tolerance_m(missile) : 0.0;
    event.contact_inside_hitbox = contact_fuze && contact_evidence.inside_hitbox;
    event.sensor_opportunity_source = surrogate.sensor_opportunity_source;
    event.sensor_opportunity_score = surrogate.sensor_opportunity_score;
    event.terminal_track_valid = surrogate.terminal_track_valid;
    event.target_detected = surrogate.target_detected;
    event.target_detection_source = surrogate.target_detection_source;
    event.target_detection_confidence = surrogate.target_detection_confidence;
    event.target_detection_threshold = surrogate.target_detection_threshold;
    event.detonation_point_source = surrogate.detonation_point_source;
    event.mechanism_coverage_score = surrogate.mechanism_coverage_score;
    event.direct_hitbox_intersection = direct_hitbox_intersection;

    EngagementFuzeEvaluationEventRecord record{};
    record.munition_entity_id = static_cast<std::uint64_t>(munition_entity.id());
    record.shooter_id = missile.attacker_id;
    record.target_id = missile.target_id;
    record.event = std::move(event);
    (void)recorder_ref->recorder->record_fuze_evaluation_event(std::move(record));
}

inline void damage_record_fuze_no_detonation_event(
    flecs::entity munition_entity, const Missile &missile, const Transform &target_transform,
    const Transform &missile_transform, const EngagementEventRecorderRef *recorder_ref,
    const std::string &trigger_type, const std::string &outcome_state, double current_time,
    double nearest_approach_time_s, double miss_distance_m, double trigger_radius_m, double quality,
    double confidence, const DamageFuzeSignatureEvidence &fuze_signature, bool contact_fuze,
    const DamageContactFuzeEvidence &contact_evidence, double closure_mps,
    const std::array<double, 3> &missile_axis,
    const DamageFuzeSurrogateEvidence &surrogate = DamageFuzeSurrogateEvidence{}) {
    if (!recorder_ref || !recorder_ref->recorder) {
        return;
    }

    const EngagementDamageStateSnapshot snapshot =
        recorder_ref->recorder->capture_engagement_damage_state(missile.target_id);
    const bool timed_fuze = damage_fuze_is_timed(damage_resolved_fuze_type(missile));
    const auto event_world = damage_effective_detonation_world_point(
        missile, target_transform, missile_transform, contact_fuze, timed_fuze);
    const auto event_local = damage_world_point_to_local_body(target_transform, event_world[0],
                                                              event_world[1], event_world[2]);
    const double fuze_reliability = std::clamp(missile.fuze_profile.reliability, 0.0, 1.0);

    EngagementEffectsDamageEventRecord event_record{};
    event_record.munition_entity_id = static_cast<std::uint64_t>(munition_entity.id());
    event_record.target_id = missile.target_id;
    event_record.before = snapshot;
    event_record.after = snapshot;
    EffectsEvent &effects = event_record.effects;
    effects.trigger_type = trigger_type;
    effects.outcome_state = outcome_state;
    effects.detonation_time_s = current_time;
    effects.nearest_approach_time_s =
        std::isfinite(nearest_approach_time_s) ? nearest_approach_time_s : current_time;
    effects.miss_distance_m = miss_distance_m;
    effects.detonation_local_forward_m = event_local[0];
    effects.detonation_local_right_m = event_local[1];
    effects.detonation_local_up_m = event_local[2];
    effects.detonation_heading_deg = missile_transform.heading;
    effects.detonation_pitch_deg = missile_transform.pitch;
    effects.detonation_roll_deg = missile_transform.roll;
    effects.closure_mps = closure_mps;
    effects.missile_axis_forward = missile_axis[0];
    effects.missile_axis_right = missile_axis[1];
    effects.missile_axis_up = missile_axis[2];
    effects.quality = quality;
    effects.confidence = confidence;
    effects.effect_family = warhead_effect_family(missile.warhead_profile);
    effects.warhead_mass_kg =
        std::isfinite(missile.warhead_profile.mass_kg) ? missile.warhead_profile.mass_kg : 0.0;
    effects.warhead_lethal_radius_m = std::isfinite(missile.warhead_profile.lethal_radius_m)
                                          ? missile.warhead_profile.lethal_radius_m
                                          : missile.fuse_distance;
    effects.warhead_profile_synthetic = missile.warhead_profile.synthetic;
    effects.damage_scalar_synthetic = missile.warhead_profile.damage_scalar_synthetic;
    effects.fuze_type = fuze_profile_type(missile.fuze_profile);
    effects.fuze_trigger_radius_m = trigger_radius_m;
    effects.fuze_delay_s = std::max(0.0, missile.fuze_profile.delay_s);
    effects.fuze_reliability = fuze_reliability;
    effects.fuze_profile_synthetic = missile.fuze_profile.synthetic;
    effects.fuze_signature_source = fuze_signature.source;
    effects.fuze_target_signature = fuze_signature.target_signature;
    effects.fuze_signature_scale = fuze_signature.signature_scale;
    effects.fuze_effective_reliability = fuze_signature.effective_reliability;
    effects.fuze_contact_surface_distance_m =
        contact_fuze ? contact_evidence.surface_distance_m : 0.0;
    effects.fuze_contact_penetration_depth_m =
        contact_fuze ? contact_evidence.penetration_depth_m : 0.0;
    effects.fuze_contact_surface_tolerance_m =
        contact_fuze ? damage_contact_fuze_surface_tolerance_m(missile) : 0.0;
    effects.fuze_contact_inside_hitbox = contact_fuze && contact_evidence.inside_hitbox;
    effects.fuze_sensor_opportunity_source = surrogate.sensor_opportunity_source;
    effects.fuze_sensor_opportunity_score = surrogate.sensor_opportunity_score;
    effects.fuze_terminal_track_valid = surrogate.terminal_track_valid;
    effects.fuze_target_detected = surrogate.target_detected;
    effects.fuze_target_detection_source = surrogate.target_detection_source;
    effects.fuze_target_detection_confidence = surrogate.target_detection_confidence;
    effects.fuze_target_detection_threshold = surrogate.target_detection_threshold;
    effects.detonation_point_source = surrogate.detonation_point_source;
    effects.fuze_mechanism_coverage_score = surrogate.mechanism_coverage_score;
    (void)recorder_ref->recorder->record_effects_damage_event(std::move(event_record));
}
} // namespace

inline void register_damage_system_common(flecs::world &ecs) {
    ecs.system<Transform, Missile>("ProximityFuze").kind(flecs::OnUpdate).run([](flecs::iter &it) {
        while (it.next()) {
            auto p = it.field<Transform>(0);
            auto m = it.field<Missile>(1);
            const EffectsModelRef *effects_ref = it.world().get<EffectsModelRef>();
            const EngagementEventRecorderRef *recorder_ref =
                it.world().get<EngagementEventRecorderRef>();
            const ecs_world_info_t *world_info = ecs_get_world_info(it.world().c_ptr());
            const double current_time =
                world_info ? static_cast<double>(world_info->world_time_total) : 0.0;

            for (auto i : it) {
                if (!m[i].active) continue;

                auto target_entity = it.world().entity(m[i].target_id);
                if (!target_entity.is_valid()) {
                    it.entity(i).destruct();
                    continue;
                }

                // A seeker seduced by a decoy keeps flying at it, but a decoy
                // is never a fuze target: it takes no damage and yields no
                // hit or kill credit. The missile ends through the existing
                // lost-target path when the decoy expires, or by timeout.
                if (target_entity.has<Decoy>()) continue;

                const Transform *t_pos = target_entity.get<Transform>();
                if (!t_pos) continue;

                double dx = p[i].x - t_pos->x;
                double dy = p[i].y - t_pos->y;
                double dz = p[i].z - t_pos->z;
                double dist_sq = dx * dx + dy * dy + dz * dz;
                double dist = std::sqrt(std::max(0.0, dist_sq));
                const std::string fuze_type = damage_resolved_fuze_type(m[i]);
                const bool contact_fuze = damage_fuze_is_contact(fuze_type);
                const bool timed_fuze = damage_fuze_is_timed(fuze_type);
                const bool online_sensor_trigger =
                    !contact_fuze && !timed_fuze && damage_fuze_uses_online_sensor_trigger(m[i]);
                const std::string trigger_type = damage_fuze_trigger_type(m[i]);

                const auto resolve_armed_fuze = [&](const Transform &event_target) {
                    if (!effects_ref || !effects_ref->model) {
                        spdlog::warn(
                            "Effects model not configured; skipping delayed fuze resolution.");
                        it.entity(i).destruct();
                        return;
                    }

                    const double trigger_radius_m =
                        std::isfinite(m[i].fuze_profile.trigger_radius_m)
                            ? m[i].fuze_profile.trigger_radius_m
                            : m[i].fuse_distance;
                    const double fuze_reliability =
                        std::clamp(m[i].fuze_profile.reliability, 0.0, 1.0);
                    const auto detonation_world =
                        online_sensor_trigger
                            ? damage_online_sensor_detonation_world_point(m[i], event_target, p[i])
                            : damage_effective_detonation_world_point(m[i], event_target, p[i],
                                                                      contact_fuze, timed_fuze);
                    p[i].x = detonation_world[0];
                    p[i].y = detonation_world[1];
                    p[i].z = detonation_world[2];
                    p[i].heading = std::isfinite(m[i].fuze_detonation_heading_deg)
                                       ? m[i].fuze_detonation_heading_deg
                                       : p[i].heading;
                    p[i].pitch = std::isfinite(m[i].fuze_detonation_pitch_deg)
                                     ? m[i].fuze_detonation_pitch_deg
                                     : p[i].pitch;
                    p[i].roll = std::isfinite(m[i].fuze_detonation_roll_deg)
                                    ? m[i].fuze_detonation_roll_deg
                                    : p[i].roll;

                    Missile effective = m[i];
                    EngagementDamageStateSnapshot before{};
                    const bool can_record_damage =
                        recorder_ref && recorder_ref->recorder != nullptr;
                    if (can_record_damage) {
                        before =
                            recorder_ref->recorder->capture_engagement_damage_state(m[i].target_id);
                    }
                    // Effects consume the same target-relative pose as the event, not
                    // the end-of-step target paired with a historical munition point.
                    const Transform live_target = *target_entity.get<Transform>();
                    *target_entity.get_mut<Transform>() = event_target;
                    const EffectsResult effects_result = effects_ref->model->on_proximity_hit(
                        it.world(), it.entity(i), effective, target_entity);
                    if (target_entity.is_alive()) {
                        *target_entity.get_mut<Transform>() = live_target;
                    }
                    if (can_record_damage) {
                        const EngagementDamageStateSnapshot after =
                            recorder_ref->recorder->capture_engagement_damage_state(m[i].target_id);
                        const double detonation_time_s = std::isfinite(m[i].fuze_detonation_time_s)
                                                             ? m[i].fuze_detonation_time_s
                                                             : current_time;
                        const auto detonation_local =
                            damage_world_point_to_local_body(event_target, p[i].x, p[i].y, p[i].z);
                        const double effects_miss_distance_m =
                            (online_sensor_trigger || contact_fuze || timed_fuze)
                                ? std::sqrt(detonation_local[0] * detonation_local[0] +
                                            detonation_local[1] * detonation_local[1] +
                                            detonation_local[2] * detonation_local[2])
                                : m[i].proximity_min_dist_m;
                        EngagementEffectsDamageEventRecord event_record{};
                        event_record.munition_entity_id =
                            static_cast<std::uint64_t>(it.entity(i).id());
                        event_record.target_id = m[i].target_id;
                        event_record.before = before;
                        event_record.after = after;
                        EffectsEvent &effects = event_record.effects;
                        effects.trigger_type = trigger_type;
                        effects.outcome_state = engagement_damage_snapshot_changed(before, after)
                                                    ? "damage_applied"
                                                    : "detonated_no_effect";
                        effects.detonation_time_s = detonation_time_s;
                        effects.nearest_approach_time_s =
                            std::isfinite(m[i].fuze_nearest_approach_time_s)
                                ? m[i].fuze_nearest_approach_time_s
                                : detonation_time_s;
                        effects.miss_distance_m = effects_miss_distance_m;
                        effects.detonation_local_forward_m = detonation_local[0];
                        effects.detonation_local_right_m = detonation_local[1];
                        effects.detonation_local_up_m = detonation_local[2];
                        effects.detonation_heading_deg = p[i].heading;
                        effects.detonation_pitch_deg = p[i].pitch;
                        effects.detonation_roll_deg = p[i].roll;
                        effects.closure_mps = m[i].fuze_closure_mps;
                        effects.missile_axis_forward = m[i].fuze_missile_axis_forward;
                        effects.missile_axis_right = m[i].fuze_missile_axis_right;
                        effects.missile_axis_up = m[i].fuze_missile_axis_up;
                        effects.quality = m[i].fuze_quality;
                        effects.confidence = m[i].fuze_hit_probability;
                        effects.effect_family = warhead_effect_family(effective.warhead_profile);
                        effects.warhead_mass_kg = std::isfinite(effective.warhead_profile.mass_kg)
                                                      ? effective.warhead_profile.mass_kg
                                                      : 0.0;
                        effects.warhead_lethal_radius_m =
                            std::isfinite(effective.warhead_profile.lethal_radius_m)
                                ? effective.warhead_profile.lethal_radius_m
                                : effective.fuse_distance;
                        effects.warhead_profile_synthetic = effective.warhead_profile.synthetic;
                        effects.damage_scalar_synthetic =
                            effective.warhead_profile.damage_scalar_synthetic;
                        effects.fuze_type = fuze_profile_type(effective.fuze_profile);
                        effects.fuze_trigger_radius_m = trigger_radius_m;
                        effects.fuze_delay_s = std::max(0.0, effective.fuze_profile.delay_s);
                        effects.fuze_reliability = fuze_reliability;
                        effects.fuze_profile_synthetic = effective.fuze_profile.synthetic;
                        effects.fuze_signature_source = m[i].fuze_signature_source;
                        effects.fuze_target_signature = m[i].fuze_target_signature;
                        effects.fuze_signature_scale = m[i].fuze_signature_scale;
                        effects.fuze_effective_reliability = m[i].fuze_effective_reliability;
                        effects.fuze_contact_surface_distance_m =
                            m[i].fuze_contact_surface_distance_m;
                        effects.fuze_contact_penetration_depth_m =
                            m[i].fuze_contact_penetration_depth_m;
                        effects.fuze_contact_surface_tolerance_m =
                            m[i].fuze_contact_surface_tolerance_m;
                        effects.fuze_contact_inside_hitbox = m[i].fuze_contact_inside_hitbox;
                        effects.fuze_sensor_opportunity_source =
                            m[i].fuze_sensor_opportunity_source;
                        effects.fuze_sensor_opportunity_score = m[i].fuze_sensor_opportunity_score;
                        effects.fuze_terminal_track_valid = m[i].fuze_terminal_track_valid;
                        effects.fuze_target_detected = m[i].fuze_target_detected;
                        effects.fuze_target_detection_source = m[i].fuze_target_detection_source;
                        effects.fuze_target_detection_confidence =
                            m[i].fuze_target_detection_confidence;
                        effects.fuze_target_detection_threshold =
                            m[i].fuze_target_detection_threshold;
                        effects.detonation_point_source = m[i].fuze_detonation_point_source;
                        effects.fuze_mechanism_coverage_score = m[i].fuze_mechanism_coverage_score;
                        engagement_events::apply_effects_result_fields(effects, effects_result);
                        (void)recorder_ref->recorder->record_effects_damage_event(
                            std::move(event_record));
                    }
                    it.entity(i).destruct();
                };

                if (m[i].fuze_delay_armed) {
                    if (!std::isfinite(m[i].fuze_detonation_time_s) ||
                        current_time < m[i].fuze_detonation_time_s) {
                        if (contact_fuze || timed_fuze) {
                            damage_store_proximity_sample(m[i], *t_pos, p[i], current_time, dist);
                        }
                        continue;
                    }
                    const Transform event_target =
                        (contact_fuze || timed_fuze)
                            ? damage_pose_at_time(*t_pos, target_entity.get<Velocity>(), m[i], true,
                                                  m[i].fuze_detonation_time_s, current_time)
                            : *t_pos;
                    resolve_armed_fuze(event_target);
                    continue;
                }

                if (contact_fuze || timed_fuze) {
                    const Velocity *missile_velocity = it.entity(i).get<Velocity>();
                    const Velocity *target_velocity = target_entity.get<Velocity>();
                    Transform trigger_missile = p[i];
                    Transform trigger_target = *t_pos;
                    double trigger_time = current_time;
                    DamageContactFuzeEvidence contact_evidence{};
                    const double delay_s = std::max(0.0, m[i].fuze_profile.delay_s);
                    if (timed_fuze) {
                        trigger_time = m[i].launch_time + delay_s;
                        if (current_time < trigger_time) {
                            damage_record_proximity_segment_min_point(m[i], *t_pos, p[i],
                                                                      current_time, dist);
                            damage_store_proximity_sample(m[i], *t_pos, p[i], current_time, dist);
                            continue;
                        }
                        trigger_missile = damage_pose_at_time(p[i], missile_velocity, m[i], false,
                                                              trigger_time, current_time);
                        trigger_target = damage_pose_at_time(*t_pos, target_velocity, m[i], true,
                                                             trigger_time, current_time);
                    } else {
                        const auto sweep = damage_contact_fuze_sweep(
                            m[i], *t_pos, p[i], target_entity.get<HitboxConfig>(), current_time,
                            static_cast<double>(it.delta_time()), missile_velocity,
                            target_velocity);
                        if (!sweep.hit) {
                            damage_record_proximity_segment_min_point(m[i], *t_pos, p[i],
                                                                      current_time, dist);
                            damage_store_proximity_sample(m[i], *t_pos, p[i], current_time, dist);
                            continue;
                        }
                        trigger_time = sweep.time_s;
                        trigger_missile = sweep.missile_pose;
                        trigger_target = sweep.target_pose;
                        contact_evidence = sweep.evidence;
                    }
                    const auto local = damage_world_point_to_local_body(
                        trigger_target, trigger_missile.x, trigger_missile.y, trigger_missile.z);
                    const double trigger_distance =
                        std::sqrt(local[0] * local[0] + local[1] * local[1] + local[2] * local[2]);
                    damage_record_proximity_segment_min_point(m[i], trigger_target, trigger_missile,
                                                              trigger_time, trigger_distance);
                    const auto missile_axis =
                        damage_velocity_axis_in_target_body(trigger_target, missile_velocity);
                    const double closure =
                        std::max(damage_closure_mps(trigger_missile, trigger_target,
                                                    missile_velocity, target_velocity),
                                 std::max(0.0, m[i].filtered_closing_speed_mps));
                    const double reliability = std::clamp(m[i].fuze_profile.reliability, 0.0, 1.0);
                    const double radius = std::isfinite(m[i].fuze_profile.trigger_radius_m)
                                              ? m[i].fuze_profile.trigger_radius_m
                                              : m[i].fuse_distance;
                    const double quality =
                        contact_fuze
                            ? std::clamp(1.0 - contact_evidence.surface_distance_m /
                                                   damage_contact_fuze_surface_tolerance_m(m[i]),
                                         0.0, 1.0)
                            : std::clamp(1.0 - trigger_distance / std::max(1.0e-6, radius), 0.0,
                                         1.0);
                    const std::string source = contact_fuze ? "contact_surface" : "timed_fuze";
                    DamageFuzeSignatureEvidence signature{
                        contact_fuze ? "contact_surface" : "timed", 0.0, 1.0, reliability};
                    DamageFuzeSurrogateEvidence surrogate{};
                    surrogate.sensor_opportunity_source = source;
                    surrogate.sensor_opportunity_score = 1.0;
                    surrogate.terminal_track_valid = true;
                    surrogate.target_detected = true;
                    surrogate.target_detection_source = source;
                    surrogate.target_detection_confidence = 1.0;
                    surrogate.detonation_point_source = source;
                    surrogate.mechanism_coverage_score = 1.0;
                    // Exactly one reliability draw per terminal decision, shared by
                    // the event and effects handoff. Component vulnerability remains
                    // the default effects model's independent calibrated authority.
                    const double sample = damage_rand_uniform01(m[i].rng_state);
                    const bool triggered = sample < reliability;
                    const std::string reason = triggered
                                                   ? std::string(kLethalityReasonFuzeArmed)
                                                   : std::string(kLethalityReasonFuzeNoDetonation);
                    damage_record_nearest_approach_event(it.entity(i), m[i], recorder_ref, reason,
                                                         trigger_time, m[i].proximity_min_time_s,
                                                         m[i].proximity_min_dist_m, closure);
                    damage_record_fuze_evaluation_event(
                        it.entity(i), m[i], recorder_ref, reason, true, triggered, trigger_time,
                        delay_s, reliability, sample, radius, contact_fuze, contact_evidence,
                        contact_fuze && contact_evidence.inside_hitbox, surrogate);
                    m[i].fuze_detonation_x = trigger_missile.x;
                    m[i].fuze_detonation_y = trigger_missile.y;
                    m[i].fuze_detonation_z = trigger_missile.z;
                    if (!triggered) {
                        damage_record_fuze_no_detonation_event(
                            it.entity(i), m[i], trigger_target, trigger_missile, recorder_ref,
                            trigger_type, reason, trigger_time, m[i].proximity_min_time_s,
                            trigger_distance, radius, quality, reliability, signature, contact_fuze,
                            contact_evidence, closure, missile_axis, surrogate);
                        it.entity(i).destruct();
                        continue;
                    }
                    m[i].fuze_delay_armed = true;
                    m[i].fuze_nearest_approach_time_s = m[i].proximity_min_time_s;
                    m[i].fuze_detonation_time_s = trigger_time + (contact_fuze ? delay_s : 0.0);
                    const double travel_time = m[i].fuze_detonation_time_s - trigger_time;
                    if (missile_velocity) {
                        m[i].fuze_detonation_x += missile_velocity->vx * travel_time;
                        m[i].fuze_detonation_y += missile_velocity->vy * travel_time;
                        m[i].fuze_detonation_z += missile_velocity->vz * travel_time;
                    }
                    m[i].fuze_detonation_heading_deg = trigger_missile.heading;
                    m[i].fuze_detonation_pitch_deg = trigger_missile.pitch;
                    m[i].fuze_detonation_roll_deg = trigger_missile.roll;
                    m[i].fuze_quality = quality;
                    m[i].fuze_hit_probability = reliability;
                    m[i].fuze_signature_source = signature.source;
                    m[i].fuze_target_signature = 0.0;
                    m[i].fuze_signature_scale = 1.0;
                    m[i].fuze_effective_reliability = reliability;
                    m[i].fuze_contact_surface_distance_m = contact_evidence.surface_distance_m;
                    m[i].fuze_contact_penetration_depth_m = contact_evidence.penetration_depth_m;
                    m[i].fuze_contact_surface_tolerance_m =
                        contact_fuze ? damage_contact_fuze_surface_tolerance_m(m[i]) : 0.0;
                    m[i].fuze_contact_inside_hitbox =
                        contact_fuze && contact_evidence.inside_hitbox;
                    m[i].fuze_sensor_opportunity_source = source;
                    m[i].fuze_sensor_opportunity_score = 1.0;
                    m[i].fuze_terminal_track_valid = true;
                    m[i].fuze_target_detected = true;
                    m[i].fuze_target_detection_source = source;
                    m[i].fuze_target_detection_confidence = 1.0;
                    m[i].fuze_target_detection_threshold = 0.0;
                    m[i].fuze_detonation_point_source = source;
                    m[i].fuze_mechanism_coverage_score = 1.0;
                    m[i].fuze_closure_mps = closure;
                    m[i].fuze_missile_axis_forward = missile_axis[0];
                    m[i].fuze_missile_axis_right = missile_axis[1];
                    m[i].fuze_missile_axis_up = missile_axis[2];
                    if (m[i].fuze_detonation_time_s <= current_time) {
                        const Transform event_target =
                            damage_pose_at_time(*t_pos, target_velocity, m[i], true,
                                                m[i].fuze_detonation_time_s, current_time);
                        resolve_armed_fuze(event_target);
                    } else {
                        damage_store_proximity_sample(m[i], *t_pos, p[i], current_time, dist);
                    }
                    continue;
                }

                if (!std::isfinite(m[i].proximity_last_dist_m)) {
                    damage_record_proximity_min_point(m[i], *t_pos, p[i], current_time, dist);
                    damage_store_proximity_sample(m[i], *t_pos, p[i], current_time, dist);
                    continue;
                }

                const double epsilon = 1e-3;
                const double previous_time = m[i].proximity_last_sample_time_s;
                const bool segment_min_updated = damage_record_proximity_segment_min_point(
                    m[i], *t_pos, p[i], current_time, dist);
                const bool closest_between_samples =
                    segment_min_updated && std::isfinite(previous_time) &&
                    std::isfinite(m[i].proximity_min_time_s) &&
                    m[i].proximity_min_time_s > previous_time + 1.0e-9 &&
                    m[i].proximity_min_time_s < current_time - 1.0e-9;
                const double previous_dist = m[i].proximity_last_dist_m;
                const bool closing = dist < previous_dist - epsilon;
                damage_store_proximity_sample(m[i], *t_pos, p[i], current_time, dist);
                if (closing || closest_between_samples) {
                    m[i].proximity_engaged = true;
                    if (!online_sensor_trigger) {
                        continue;
                    }
                }

                if (!m[i].proximity_engaged) {
                    continue;
                }

                const HitboxConfig *target_hitboxes = target_entity.get<HitboxConfig>();
                double min_dist = m[i].proximity_min_dist_m;
                const double trigger_radius_m = std::isfinite(m[i].fuze_profile.trigger_radius_m)
                                                    ? m[i].fuze_profile.trigger_radius_m
                                                    : m[i].fuse_distance;
                const double reliable_trigger_radius_m = std::max(1.0e-6, trigger_radius_m);
                const double fuze_reliability = std::clamp(m[i].fuze_profile.reliability, 0.0, 1.0);
                double detonation_metric_m = min_dist;
                double effective_trigger_radius_m = reliable_trigger_radius_m;
                DamageContactFuzeEvidence contact_evidence{};
                if (online_sensor_trigger) {
                    detonation_metric_m = dist;
                    effective_trigger_radius_m =
                        damage_soft_proximity_trigger_radius_m(m[i], reliable_trigger_radius_m);
                } else {
                    effective_trigger_radius_m =
                        damage_soft_proximity_trigger_radius_m(m[i], reliable_trigger_radius_m);
                }
                const bool opening_after_closest =
                    std::isfinite(previous_dist) && dist > previous_dist + epsilon;
                const bool online_entered_trigger_radius =
                    online_sensor_trigger && min_dist <= effective_trigger_radius_m;
                if (online_sensor_trigger && online_entered_trigger_radius &&
                    (opening_after_closest || closest_between_samples)) {
                    detonation_metric_m = min_dist;
                }
                const Velocity *missile_velocity = it.entity(i).get<Velocity>();
                const Velocity *target_velocity = target_entity.get<Velocity>();
                const auto missile_axis =
                    damage_velocity_axis_in_target_body(*t_pos, missile_velocity);
                const double closure_mps =
                    damage_closure_mps(p[i], *t_pos, missile_velocity, target_velocity);
                const double event_closure_mps =
                    std::max(closure_mps, std::max(0.0, m[i].filtered_closing_speed_mps));
                double quality_metric_m = min_dist;
                if (contact_fuze || online_sensor_trigger) {
                    quality_metric_m = detonation_metric_m;
                }
                const double sensor_opportunity_score =
                    contact_fuze
                        ? std::clamp(1.0 - quality_metric_m /
                                               std::max(1.0e-6, effective_trigger_radius_m),
                                     0.0, 1.0)
                        : damage_proximity_sensor_opportunity_score(quality_metric_m,
                                                                    reliable_trigger_radius_m,
                                                                    effective_trigger_radius_m);
                const double quality = contact_fuze
                                           ? sensor_opportunity_score
                                           : damage_proximity_mechanism_range_quality(
                                                 quality_metric_m, reliable_trigger_radius_m,
                                                 effective_trigger_radius_m);
                const DamageFuzeSignatureEvidence fuze_signature =
                    contact_fuze
                        ? DamageFuzeSignatureEvidence{"contact_surface", 0.0, 1.0, fuze_reliability}
                        : damage_fuze_signature_evidence(fuze_type, p[i], *t_pos,
                                                         target_entity.get<RCSProfile>(),
                                                         target_hitboxes, fuze_reliability);
                const bool terminal_track_valid =
                    contact_fuze || proximity_fuze_has_terminal_guidance_support(m[i]);
                const DamageFuzeSurrogateEvidence fuze_surrogate = damage_fuze_surrogate_evidence(
                    m[i], fuze_type, fuze_signature, sensor_opportunity_score, quality,
                    event_closure_mps, contact_fuze, terminal_track_valid, online_sensor_trigger);
                const bool online_sensor_missed_target = online_sensor_trigger &&
                                                         online_entered_trigger_radius &&
                                                         !fuze_surrogate.target_detected;
                if (detonation_metric_m > effective_trigger_radius_m) {
                    if (online_sensor_trigger && closing) {
                        continue;
                    }
                    if (!online_sensor_missed_target) {
                        damage_record_nearest_approach_event(
                            it.entity(i), m[i], recorder_ref,
                            std::string(kLethalityReasonMissOutsideTriggerRadius), current_time,
                            m[i].proximity_min_time_s, min_dist, event_closure_mps);
                        damage_record_fuze_evaluation_event(
                            it.entity(i), m[i], recorder_ref,
                            std::string(kLethalityReasonMissOutsideTriggerRadius), false, false,
                            current_time, m[i].fuze_profile.delay_s, fuze_reliability, 1.0,
                            trigger_radius_m, contact_fuze, contact_evidence, false,
                            fuze_surrogate);
                        it.entity(i).destruct();
                        continue;
                    }
                }

                if (!contact_fuze && !fuze_surrogate.terminal_track_valid) {
                    if (online_sensor_trigger && closing) {
                        continue;
                    }
                    damage_record_nearest_approach_event(
                        it.entity(i), m[i], recorder_ref,
                        std::string(kLethalityReasonFuzeNoTerminalTrack), current_time,
                        m[i].proximity_min_time_s, min_dist, event_closure_mps);
                    damage_record_fuze_evaluation_event(
                        it.entity(i), m[i], recorder_ref,
                        std::string(kLethalityReasonFuzeNoTerminalTrack), false, false,
                        current_time, m[i].fuze_profile.delay_s, fuze_reliability, 1.0,
                        trigger_radius_m, contact_fuze, contact_evidence, false, fuze_surrogate);
                    damage_record_fuze_no_detonation_event(
                        it.entity(i), m[i], *t_pos, p[i], recorder_ref, trigger_type,
                        std::string(kLethalityReasonFuzeNoTerminalTrack), current_time,
                        m[i].proximity_min_time_s, min_dist, trigger_radius_m, quality, 0.0,
                        fuze_signature, contact_fuze, contact_evidence, event_closure_mps,
                        missile_axis, fuze_surrogate);
                    it.entity(i).destruct();
                    continue;
                }

                if (!contact_fuze && fuze_reliability > 0.0 && !fuze_surrogate.target_detected) {
                    if (online_sensor_trigger && closing) {
                        continue;
                    }
                    const std::string detection_reason =
                        fuze_surrogate.sensor_opportunity_score <= 0.0
                            ? std::string(kLethalityReasonOutsideSensorWindow)
                            : std::string(kLethalityReasonTargetNotDetected);
                    damage_record_nearest_approach_event(
                        it.entity(i), m[i], recorder_ref, detection_reason, current_time,
                        m[i].proximity_min_time_s, min_dist, event_closure_mps);
                    damage_record_fuze_evaluation_event(
                        it.entity(i), m[i], recorder_ref, detection_reason, false, false,
                        current_time, m[i].fuze_profile.delay_s, fuze_reliability, 1.0,
                        trigger_radius_m, contact_fuze, contact_evidence, false, fuze_surrogate);
                    damage_record_fuze_no_detonation_event(
                        it.entity(i), m[i], *t_pos, p[i], recorder_ref, trigger_type,
                        detection_reason, current_time, m[i].proximity_min_time_s, min_dist,
                        trigger_radius_m, quality, 0.0, fuze_signature, contact_fuze,
                        contact_evidence, event_closure_mps, missile_axis, fuze_surrogate);
                    it.entity(i).destruct();
                    continue;
                }

                const double detonation_probability = damage_fuze_detonation_probability(
                    contact_fuze, fuze_reliability, fuze_surrogate);
                const double fuze_sample = damage_rand_uniform01(m[i].rng_state);
                if (fuze_sample > detonation_probability) {
                    damage_record_nearest_approach_event(
                        it.entity(i), m[i], recorder_ref,
                        std::string(kLethalityReasonFuzeNoDetonation), current_time,
                        m[i].proximity_min_time_s, min_dist, event_closure_mps);
                    damage_record_fuze_evaluation_event(
                        it.entity(i), m[i], recorder_ref,
                        std::string(kLethalityReasonFuzeNoDetonation), true, false, current_time,
                        m[i].fuze_profile.delay_s, detonation_probability, fuze_sample,
                        trigger_radius_m, contact_fuze, contact_evidence,
                        contact_fuze && contact_evidence.inside_hitbox, fuze_surrogate);
                    damage_record_fuze_no_detonation_event(
                        it.entity(i), m[i], *t_pos, p[i], recorder_ref, trigger_type,
                        std::string(kLethalityReasonFuzeNoDetonation), current_time,
                        m[i].proximity_min_time_s, min_dist, trigger_radius_m, quality,
                        detonation_probability, fuze_signature, contact_fuze, contact_evidence,
                        event_closure_mps, missile_axis, fuze_surrogate);
                    it.entity(i).destruct();
                    continue;
                }

                const double fuze_delay_s = std::max(0.0, m[i].fuze_profile.delay_s);
                damage_record_nearest_approach_event(
                    it.entity(i), m[i], recorder_ref, std::string(kLethalityReasonFuzeArmed),
                    current_time, m[i].proximity_min_time_s, min_dist, event_closure_mps);
                damage_record_fuze_evaluation_event(
                    it.entity(i), m[i], recorder_ref, std::string(kLethalityReasonFuzeArmed), true,
                    true, current_time, fuze_delay_s, detonation_probability, fuze_sample,
                    trigger_radius_m, contact_fuze, contact_evidence,
                    contact_fuze && contact_evidence.inside_hitbox, fuze_surrogate);
                m[i].fuze_delay_armed = true;
                m[i].fuze_nearest_approach_time_s = std::isfinite(m[i].proximity_min_time_s)
                                                        ? m[i].proximity_min_time_s
                                                        : current_time;
                m[i].fuze_detonation_time_s = m[i].fuze_nearest_approach_time_s + fuze_delay_s;
                if (online_sensor_trigger) {
                    // Preserve the sensor-trigger-frame burst candidate. Falling
                    // back to the next ECS frame's missile transform can move the
                    // burst tens of metres when the delay is shorter than the step.
                    m[i].fuze_detonation_x = p[i].x;
                    m[i].fuze_detonation_y = p[i].y;
                    m[i].fuze_detonation_z = p[i].z;
                } else {
                    const auto detonation_world = damage_effective_detonation_world_point(
                        m[i], *t_pos, p[i], contact_fuze, timed_fuze);
                    m[i].fuze_detonation_x = detonation_world[0];
                    m[i].fuze_detonation_y = detonation_world[1];
                    m[i].fuze_detonation_z = detonation_world[2];
                }
                m[i].fuze_detonation_heading_deg = p[i].heading;
                m[i].fuze_detonation_pitch_deg = p[i].pitch;
                m[i].fuze_detonation_roll_deg = p[i].roll;
                m[i].fuze_quality = quality;
                m[i].fuze_hit_probability = detonation_probability;
                m[i].fuze_signature_source = fuze_signature.source;
                m[i].fuze_target_signature = fuze_signature.target_signature;
                m[i].fuze_signature_scale = fuze_signature.signature_scale;
                m[i].fuze_effective_reliability = fuze_signature.effective_reliability;
                m[i].fuze_contact_surface_distance_m =
                    contact_fuze ? contact_evidence.surface_distance_m : 0.0;
                m[i].fuze_contact_penetration_depth_m =
                    contact_fuze ? contact_evidence.penetration_depth_m : 0.0;
                m[i].fuze_contact_surface_tolerance_m =
                    contact_fuze ? effective_trigger_radius_m : 0.0;
                m[i].fuze_contact_inside_hitbox = contact_fuze && contact_evidence.inside_hitbox;
                m[i].fuze_sensor_opportunity_source = fuze_surrogate.sensor_opportunity_source;
                m[i].fuze_sensor_opportunity_score = fuze_surrogate.sensor_opportunity_score;
                m[i].fuze_terminal_track_valid = fuze_surrogate.terminal_track_valid;
                m[i].fuze_target_detected = fuze_surrogate.target_detected;
                m[i].fuze_target_detection_source = fuze_surrogate.target_detection_source;
                m[i].fuze_target_detection_confidence = fuze_surrogate.target_detection_confidence;
                m[i].fuze_target_detection_threshold = fuze_surrogate.target_detection_threshold;
                m[i].fuze_detonation_point_source = fuze_surrogate.detonation_point_source;
                m[i].fuze_mechanism_coverage_score = fuze_surrogate.mechanism_coverage_score;
                m[i].fuze_closure_mps = event_closure_mps;
                m[i].fuze_missile_axis_forward = missile_axis[0];
                m[i].fuze_missile_axis_right = missile_axis[1];
                m[i].fuze_missile_axis_up = missile_axis[2];
                if (fuze_delay_s <= 0.0) {
                    continue;
                }
            }
        }
    });
}
