#include "core/engine/native_world_state_codec.h"

#include "core/engine/legacy_snapshot_migrator.h"
#include "core/engine/native_entity_reference.h"
#include "core/engine/native_reference_physics_transfer.h"
#include "core/engine/state_transfer_component_reflection.h"

#include "components/basic/stable_identity.h"
#include "components/basic/tags.h"
#include "components/command/common/comm_message.h"
#include "components/combat/common/damage_common.h"
#include "components/combat/common/weapon_common.h"
#include "components/domains/air/combat/damage_air.h"
#include "core/engine/simulation_kernel.h"
#include "core/interfaces/unit_factory.h"
#include "runtime/contracts/platform_capability_contracts.h"
#include "systems/domains/air/aero_state_system.h"
#include "systems/domains/air/aerodynamics_system.h"
#include "systems/systems/sensor_system.h"
#include "systems/domains/air/propulsion_system.h"
#include "systems/physics/force_system.h"
#include "systems/domains/naval/ship_motion_system.h"
#include "systems/domains/naval/submarine_motion_system.h"
#include "echelon_forge/kernel/hash.h"

#include <flecs/addons/json.h>
#include <nlohmann/json.hpp>

#include <algorithm>
#include <array>
#include <bit>
#include <charconv>
#include <cctype>
#include <cmath>
#include <functional>
#include <limits>
#include <optional>
#include <set>
#include <sstream>
#include <stdexcept>
#include <unordered_map>
#include <unordered_set>
#include <utility>
#include <vector>

// Added to the pinned flecs amalgamation by
// cmake/patches/flecs_exact_json_precision.cmake. It restores the double world
// time and the frame count exactly; ecs_frame_begin's float delta cannot.
extern "C" void ef_flecs_restore_clock(ecs_world_t *world, double world_time_total,
                                       int64_t frame_count_total);

namespace runtime::contracts {

namespace {

// These X-macro field tables use deliberate continuation alignment. Keep the
// generated member lists stable instead of letting clang-format rewrite them.
// clang-format off
#define EF_WORLD_STATE_MISSILE_DOUBLE_FIELDS(X)                                                                                                    \
    X(max_speed)                                                                                                                           \
    X(turn_rate) X(fuse_distance) X(damage) X(seeker_fov_deg) X(seeker_lock_range) X(guidance_delay_s) X(                                  \
        guidance_update_period_s) X(last_guidance_time) X(launch_time) X(max_flight_time_s)                                                \
        X(nav_gain) X(proximity_min_dist_m) X(proximity_min_time_s) X(proximity_last_dist_m) X(                                            \
            proximity_min_local_forward_m) X(proximity_min_local_right_m) X(proximity_min_local_up_m)                                      \
            X(proximity_last_sample_time_s) X(proximity_last_missile_x_m) X(proximity_last_missile_y_m) X(                                 \
                proximity_last_missile_z_m) X(proximity_last_target_x_m) X(proximity_last_target_y_m)                                      \
                X(proximity_last_target_z_m) X(fuze_nearest_approach_time_s) X(fuze_detonation_time_s) X(                                  \
                    fuze_detonation_x) X(fuze_detonation_y) X(fuze_detonation_z) X(fuze_detonation_heading_deg)                            \
                    X(fuze_detonation_pitch_deg) X(fuze_detonation_roll_deg) X(fuze_quality) X(                                            \
                        fuze_hit_probability) X(fuze_closure_mps) X(fuze_missile_axis_forward) X(fuze_missile_axis_right)                  \
                        X(fuze_missile_axis_up) X(fuze_target_signature) X(fuze_signature_scale) X(                                        \
                            fuze_effective_reliability) X(fuze_contact_surface_distance_m) X(fuze_contact_penetration_depth_m)             \
                            X(fuze_contact_surface_tolerance_m) X(fuze_sensor_opportunity_score) X(                                        \
                                fuze_target_detection_confidence) X(fuze_target_detection_threshold) X(fuze_mechanism_coverage_score)      \
                                X(filtered_bearing_deg) X(filtered_elevation_deg) X(filtered_range_m) X(                                   \
                                    filtered_closing_speed_mps) X(bearing_rate_deg_s) X(elevation_rate_deg_s)                              \
                                    X(last_track_time_s) X(track_memory_timeout_s) X(current_speed_mps) X(                                 \
                                        commanded_lateral_accel_mps2) X(commanded_lateral_accel_x_mps2)                                    \
                                        X(commanded_lateral_accel_y_mps2) X(commanded_lateral_accel_z_mps2) X(                             \
                                            achieved_lateral_accel_mps2) X(burnout_time_s) X(boost_duration_s)                             \
                                            X(sustain_duration_s) X(guidance_bearing_filter_tau_s) X(                                      \
                                                guidance_elevation_filter_tau_s) X(guidance_range_filter_tau_s) X(guidance_boost_thrust_n) \
                                                X(guidance_sustain_thrust_n) X(guidance_cd0_subsonic) X(                                   \
                                                    guidance_cd0_supersonic) X(guidance_induced_drag_k)                                    \
                                                    X(guidance_max_lateral_g) X(guidance_autopilot_tau_s) X(                               \
                                                        guidance_max_accel_response_g_per_s) X(apn_target_accel_gain)                      \
                                                        X(prev_bearing_rate_deg_s) X(                                                      \
                                                            prev_elevation_rate_deg_s) X(filtered_bearing_accel_rad_s2)                    \
                                                            X(filtered_elevation_accel_rad_s2) X(                                          \
                                                                target_kinematics_time_s) X(target_track_x_m)                              \
                                                                X(                                                                         \
                                                                    target_track_y_m) X(target_track_z_m)                                  \
                                                                    X(target_track_vx_mps) X(                                              \
                                                                        target_track_vy_mps)                                               \
                                                                        X(target_track_vz_mps) X(                                          \
                                                                            target_track_ax_mps2) X(target_track_ay_mps2)                  \
                                                                            X(                                                             \
                                                                                target_track_az_mps2) X(guidance_lead_time_s)              \
                                                                                X(guidance_lead_blend) X(                                  \
                                                                                    guidance_apn_lateral_accel_mps2)                       \
                                                                                    X(autopilot_filter_state_mps2) X(                      \
                                                                                        autopilot_rate_state_mps3)                         \
                                                                                        X(autopilot_actuator_state_mps2)                   \
                                                                                            X(autopilot_damping) X(                        \
                                                                                                guidance_mach_transonic_start)             \
                                                                                                X(guidance_mach_transonic_end)             \
                                                                                                    X(guidance_cd0_power_on_ratio)         \
                                                                                                        X(seeker_activation_range_m)

#define EF_WORLD_STATE_MISSILE_BOOL_FIELDS(X)                                                              \
    X(active)                                                                                      \
    X(shared_launch_initialized) X(proximity_engaged) X(fuze_delay_armed)                          \
        X(fuze_contact_inside_hitbox) X(fuze_terminal_track_valid) X(fuze_target_detected)         \
            X(runtime_initialized) X(seeker_has_valid_track) X(seeker_has_range)                   \
                X(apn_rate_history_valid) X(target_kinematics_valid) X(use_kalman_seeker)          \
                    X(midcourse_datalink_supported) X(terminal_seeker_active)

#define EF_WORLD_STATE_MISSILE_STRING_FIELDS(X)                                                            \
    X(fuze_signature_source)                                                                       \
    X(fuze_sensor_opportunity_source) X(fuze_target_detection_source)                              \
        X(fuze_detonation_point_source)

#define EF_WORLD_STATE_MISSILE_VECTOR_FIELDS(X)                                                            \
    X(guidance_cd0_mach_breakpoints)                                                               \
    X(guidance_cd0_mach_values) X(guidance_induced_drag_k_mach_breakpoints)                        \
        X(guidance_induced_drag_k_mach_values)

// v3/v4 tables above are frozen. These members first belong to v5; migrations
// materialize their component defaults only after validating the exact old shape.
#define EF_MISSILE_V5_DOUBLE_FIELDS(X)                                                            \
    X(target_tracker_alpha) X(target_tracker_beta) X(target_tracker_gamma)                         \
    X(guidance_previous_world_los_x) X(guidance_previous_world_los_y)                              \
    X(guidance_previous_world_los_z) X(guidance_previous_world_los_time_s)                         \
    X(target_measurement_age_s) X(target_estimator_update_dt_s)                                    \
    X(target_measurement_x_m) X(target_measurement_y_m) X(target_measurement_z_m)                  \
    X(target_prediction_x_m) X(target_prediction_y_m) X(target_prediction_z_m)                     \
    X(target_residual_x_m) X(target_residual_y_m) X(target_residual_z_m) X(target_residual_norm_m)

#define EF_MISSILE_V5_BOOL_FIELDS(X)                                                              \
    X(guidance_previous_world_los_valid) X(target_measurement_fresh)                               \
    X(target_measurement_rejected_nonmonotonic)

#define EF_MISSILE_V5_INT_FIELDS(X)                                                               \
    X(pn_los_rate_source) X(target_kinematics_estimator) X(capture_guidance_mode)

#define EF_MISSILE_V5_OTHER_FIELDS(X)                                                             \
    X(target_duplicate_measurement_count) X(world_cv_target_tracker) X(world_cva_target_tracker)   \
    X(guidance_acceleration_diagnostics)

#define EF_TRACKER_VECTOR_FIELDS(X)                                                              \
    X(corrected_position_world_m) X(corrected_velocity_world_mps)                                  \
    X(last_measurement_position_world_m) X(first_measurement_position_world_m)                     \
    X(last_prediction_position_world_m) X(last_residual_world_m)

#define EF_TRACKER_DOUBLE_FIELDS(X)                                                              \
    X(correction_time_s) X(first_measurement_time_s) X(last_measurement_time_s) X(last_update_dt_s)

#define EF_GUIDANCE_DIAGNOSTIC_FIELDS(X) X(capture) X(pn) X(apn) X(preclamp) X(postclamp)

#define EF_WORLD_STATE_VULNERABILITY_ROW_STRING_FIELDS(X)                                                  \
    X(row_id)                                                                                      \
    X(source_ref) X(provenance) X(weapon_family) X(aspect_bucket) X(closure_bucket)                \
        X(miss_distance_bucket) X(component_name) X(component_system)                              \
            X(component_redundancy_group_id)

#define EF_WORLD_STATE_VULNERABILITY_ROW_DOUBLE_FIELDS(X)                                                  \
    X(family_scale)                                                                                \
    X(aspect_scale) X(closure_scale) X(miss_distance_scale) X(effect_scale)                        \
        X(component_failure_probability) X(min_fragment_energy_j) X(max_fragment_energy_j)         \
            X(min_fragment_areal_density_per_m2) X(max_fragment_areal_density_per_m2)              \
                X(min_penetration_margin) X(max_penetration_margin) X(min_blast_overpressure_kpa)  \
                    X(max_blast_overpressure_kpa) X(min_blast_impulse_kpa_ms)                      \
                        X(max_blast_impulse_kpa_ms) X(min_blast_scaled_distance_m_kg13)            \
                            X(max_blast_scaled_distance_m_kg13) X(min_rod_cut_margin)              \
                                X(max_rod_cut_margin) X(min_surface_incidence_cos)                 \
                                    X(max_surface_incidence_cos)

#define EF_WORLD_STATE_VULNERABILITY_ROW_BOOL_FIELDS(X)                                                    \
    X(has_component_failure_probability)                                                           \
    X(has_min_fragment_energy_j) X(has_max_fragment_energy_j)                                      \
        X(has_min_fragment_areal_density_per_m2) X(has_max_fragment_areal_density_per_m2)          \
            X(has_min_penetration_margin) X(has_max_penetration_margin)                            \
                X(has_min_blast_overpressure_kpa) X(has_max_blast_overpressure_kpa)                \
                    X(has_min_blast_impulse_kpa_ms) X(has_max_blast_impulse_kpa_ms)                \
                        X(has_min_blast_scaled_distance_m_kg13)                                    \
                            X(has_max_blast_scaled_distance_m_kg13) X(has_min_rod_cut_margin)      \
                                X(has_max_rod_cut_margin) X(has_min_surface_incidence_cos)         \
                                    X(has_max_surface_incidence_cos)

#define EF_WORLD_STATE_VULNERABILITY_PROFILE_STRING_FIELDS(X)                                              \
    X(provenance)                                                                                  \
    X(evidence_dataset_ref) X(calibration_status) X(evidence_schema_version)                       \
        X(evidence_source_kind) X(evidence_source_ref) X(evidence_validation_artifact_ref)         \
            X(evidence_validation_manifest_schema_version) X(evidence_validation_status)           \
                X(evidence_validation_artifact_sha256) X(evidence_validated_surrogate_model_ref)   \
                    X(evidence_validation_benchmark_ref) X(evidence_validation_metrics_ref)        \
                        X(evidence_validation_acceptance_criteria_ref)

#define EF_WORLD_STATE_VULNERABILITY_PROFILE_BOOL_FIELDS(X)                                                \
    X(synthetic)                                                                                   \
    X(calibrated) X(evidence_dataset_valid) X(effect_scale_authority)                              \
        X(component_failure_probability_authority) X(pk_authority) X(deterministic_fuze_authority)

#define EF_WORLD_STATE_VULNERABILITY_PROFILE_DOUBLE_FIELDS(X)                                              \
    X(blast_scale)                                                                                 \
    X(fragmentation_scale) X(continuous_rod_scale) X(hit_to_kill_scale) X(nose_aspect_scale)       \
        X(beam_aspect_scale) X(tail_aspect_scale) X(high_closure_scale) X(low_closure_scale)       \
            X(near_miss_scale) X(direct_hit_scale)

#define EF_WORLD_STATE_WARHEAD_DOUBLE_FIELDS(X)                                                    \
    X(mass_kg) X(lethal_radius_m) X(damage_scalar) X(explosive_mass_kg) X(case_mass_kg)            \
        X(gurney_constant_mps) X(fragment_mass_kg) X(fragment_count)                               \
            X(projection_radius_fraction) X(projection_min_radius_m) X(projection_max_radius_m)    \
                X(projection_min_effect_scale) X(projection_max_effect_scale)                      \
                    X(projection_falloff_exponent)

#define EF_WORLD_STATE_FUZE_DOUBLE_FIELDS(X) X(trigger_radius_m) X(delay_s) X(reliability)

#define EF_WORLD_STATE_DAMAGE_COMPONENT_DOUBLE_FIELDS(X)                                           \
    X(offset_x) X(offset_y) X(offset_z) X(dim_l) X(dim_w) X(dim_h) X(armor_mm)                     \
        X(threshold_scale) X(geometry_nominal_thickness_m) X(redundancy_group)                     \
            X(redundancy_weight)

#define EF_WORLD_STATE_DAMAGE_COMPONENT_STRING_FIELDS(X)                                           \
    X(name) X(system) X(redundancy_group_id) X(geometry_primitive) X(geometry_source_ref)          \
        X(geometry_source_region_id) X(geometry_surface_component_id) X(geometry_thin_axis)
// clang-format on

#define EF_COUNT_FIELD(name) +1
constexpr std::size_t kComponentDamageV3FieldCount = 13;
constexpr std::size_t kComponentDamageV2FieldCount = 12;
constexpr std::size_t kDamageComponentFieldCount =
    7 EF_WORLD_STATE_DAMAGE_COMPONENT_DOUBLE_FIELDS(EF_COUNT_FIELD)
        EF_WORLD_STATE_DAMAGE_COMPONENT_STRING_FIELDS(EF_COUNT_FIELD);
constexpr std::size_t kVulnerabilityRowFieldCount =
    0 EF_WORLD_STATE_VULNERABILITY_ROW_STRING_FIELDS(EF_COUNT_FIELD)
        EF_WORLD_STATE_VULNERABILITY_ROW_DOUBLE_FIELDS(EF_COUNT_FIELD)
            EF_WORLD_STATE_VULNERABILITY_ROW_BOOL_FIELDS(EF_COUNT_FIELD);
constexpr std::size_t kAircraftVulnerabilityFieldCount =
    2 EF_WORLD_STATE_VULNERABILITY_PROFILE_STRING_FIELDS(EF_COUNT_FIELD)
        EF_WORLD_STATE_VULNERABILITY_PROFILE_BOOL_FIELDS(EF_COUNT_FIELD)
            EF_WORLD_STATE_VULNERABILITY_PROFILE_DOUBLE_FIELDS(EF_COUNT_FIELD);
#undef EF_COUNT_FIELD

std::vector<std::uint8_t> bytes(const std::string &value) {
    return {value.begin(), value.end()};
}

std::string text(const std::vector<std::uint8_t> &value) {
    return {reinterpret_cast<const char *>(value.data()), value.size()};
}

struct DecodedRngState {
    std::uint64_t draw_position = 0;
    std::mt19937 engine;
};

struct DecodedClockState {
    double world_time = 0.0;
    double time_step = 0.0;
    std::uint64_t step_sequence = 0;
    std::uint64_t barrier_sequence = 0;
    // clock.v3 only; clock.v2 producers did not record it.
    bool has_frame_count = false;
    std::int64_t frame_count = 0;
};

std::string f64_bits(double value) {
    constexpr char hex[] = "0123456789abcdef";
    std::uint64_t bits = std::bit_cast<std::uint64_t>(value);
    std::string encoded(16, '0');
    for (std::size_t index = 0; index < encoded.size(); ++index) {
        encoded[encoded.size() - index - 1] = hex[bits & 0xfU];
        bits >>= 4U;
    }
    return encoded;
}

bool decode_f64_bits(const nlohmann::json &encoded, double *value) {
    if (value == nullptr || !encoded.is_string()) {
        return false;
    }
    const auto &text = encoded.get_ref<const std::string &>();
    if (text.size() != 16) {
        return false;
    }
    std::uint64_t bits = 0;
    const auto [end, error] = std::from_chars(text.data(), text.data() + text.size(), bits, 16);
    if (error != std::errc{} || end != text.data() + text.size()) {
        return false;
    }
    *value = std::bit_cast<double>(bits);
    return true;
}

bool only_object_keys(const nlohmann::json &encoded,
                      std::initializer_list<std::string_view> allowed) {
    if (!encoded.is_object()) {
        return false;
    }
    const std::set<std::string_view> allowed_keys(allowed);
    for (auto iterator = encoded.begin(); iterator != encoded.end(); ++iterator) {
        if (!allowed_keys.contains(iterator.key())) {
            return false;
        }
    }
    return true;
}

nlohmann::json encode_f64_vector(const std::vector<double> &values) {
    nlohmann::json encoded = nlohmann::json::array();
    for (const double value : values) {
        encoded.push_back(f64_bits(value));
    }
    return encoded;
}

bool decode_f64_vector(const nlohmann::json &encoded, std::vector<double> *values) {
    if (values == nullptr || !encoded.is_array()) {
        return false;
    }
    std::vector<double> candidate;
    candidate.reserve(encoded.size());
    for (const auto &element : encoded) {
        double value = 0.0;
        if (!decode_f64_bits(element, &value)) {
            return false;
        }
        candidate.push_back(value);
    }
    *values = std::move(candidate);
    return true;
}

bool same_object_keys(const nlohmann::json &encoded, const nlohmann::json &expected) {
    if (!encoded.is_object() || encoded.size() != expected.size()) return false;
    for (const auto &[key, unused] : expected.items()) {
        if (!encoded.contains(key)) return false;
    }
    return true;
}

template <typename Integer> bool decode_integer(const nlohmann::json &encoded, Integer *value) {
    if (!encoded.is_number_integer()) return false;
    if (encoded.is_number_unsigned()) {
        const auto raw = encoded.get<std::uint64_t>();
        if (raw > static_cast<std::uint64_t>(std::numeric_limits<Integer>::max())) return false;
    } else {
        const auto raw = encoded.get<std::int64_t>();
        if constexpr (std::numeric_limits<Integer>::is_signed) {
            if (raw < std::numeric_limits<Integer>::min() ||
                raw > std::numeric_limits<Integer>::max())
                return false;
        } else {
            if (raw < 0 || static_cast<std::uint64_t>(raw) > std::numeric_limits<Integer>::max())
                return false;
        }
    }
    *value = encoded.get<Integer>();
    return true;
}

nlohmann::json encode_world_vector(const Math::Vector3 &value) {
    return {f64_bits(value.x), f64_bits(value.y), f64_bits(value.z)};
}

bool decode_world_vector(const nlohmann::json &encoded, Math::Vector3 *value) {
    return encoded.is_array() && encoded.size() == 3 && decode_f64_bits(encoded.at(0), &value->x) &&
           decode_f64_bits(encoded.at(1), &value->y) && decode_f64_bits(encoded.at(2), &value->z);
}

template <typename Tracker> nlohmann::json encode_world_tracker(const Tracker &tracker) {
    nlohmann::json encoded{{"position_valid", tracker.position_valid},
                           {"velocity_valid", tracker.velocity_valid},
                           {"accepted_measurement_count", tracker.accepted_measurement_count}};
#define EF_ENCODE_TRACKER_VECTOR(name) encoded[#name] = encode_world_vector(tracker.name);
    EF_TRACKER_VECTOR_FIELDS(EF_ENCODE_TRACKER_VECTOR)
#undef EF_ENCODE_TRACKER_VECTOR
#define EF_ENCODE_TRACKER_DOUBLE(name) encoded[#name] = f64_bits(tracker.name);
    EF_TRACKER_DOUBLE_FIELDS(EF_ENCODE_TRACKER_DOUBLE)
#undef EF_ENCODE_TRACKER_DOUBLE
    if constexpr (requires { tracker.acceleration_valid; }) {
        encoded["acceleration_valid"] = tracker.acceleration_valid;
        encoded["corrected_acceleration_world_mps2"] =
            encode_world_vector(tracker.corrected_acceleration_world_mps2);
        encoded["measurement_history_count"] = tracker.measurement_history_count;
        encoded["measurement_history_next"] = tracker.measurement_history_next;
        encoded["measurement_history_positions"] = nlohmann::json::array();
        encoded["measurement_history_times"] = nlohmann::json::array();
        for (std::size_t i = 0; i < tracker.kMeasurementHistoryCapacity; ++i) {
            encoded["measurement_history_positions"].push_back(
                encode_world_vector(tracker.measurement_history_positions[i]));
            encoded["measurement_history_times"].push_back(
                f64_bits(tracker.measurement_history_times[i]));
        }
    }
    return encoded;
}

template <typename Tracker>
bool decode_world_tracker(const nlohmann::json &encoded, Tracker *tracker) {
    static const auto expected = encode_world_tracker(Tracker{});
    if (!same_object_keys(encoded, expected)) return false;
    tracker->position_valid = encoded.at("position_valid").get<bool>();
    tracker->velocity_valid = encoded.at("velocity_valid").get<bool>();
    if (!decode_integer(encoded.at("accepted_measurement_count"),
                        &tracker->accepted_measurement_count))
        return false;
#define EF_DECODE_TRACKER_VECTOR(name)                                                             \
    if (!decode_world_vector(encoded.at(#name), &tracker->name)) return false;
    EF_TRACKER_VECTOR_FIELDS(EF_DECODE_TRACKER_VECTOR)
#undef EF_DECODE_TRACKER_VECTOR
#define EF_DECODE_TRACKER_DOUBLE(name)                                                             \
    if (!decode_f64_bits(encoded.at(#name), &tracker->name)) return false;
    EF_TRACKER_DOUBLE_FIELDS(EF_DECODE_TRACKER_DOUBLE)
#undef EF_DECODE_TRACKER_DOUBLE
    if constexpr (requires { tracker->acceleration_valid; }) {
        tracker->acceleration_valid = encoded.at("acceleration_valid").get<bool>();
        if (!decode_world_vector(encoded.at("corrected_acceleration_world_mps2"),
                                 &tracker->corrected_acceleration_world_mps2) ||
            !decode_integer(encoded.at("measurement_history_count"),
                            &tracker->measurement_history_count) ||
            !decode_integer(encoded.at("measurement_history_next"),
                            &tracker->measurement_history_next) ||
            tracker->measurement_history_count > tracker->kMeasurementHistoryCapacity ||
            tracker->measurement_history_next >= tracker->kMeasurementHistoryCapacity)
            return false;
        const auto &positions = encoded.at("measurement_history_positions");
        const auto &times = encoded.at("measurement_history_times");
        if (!positions.is_array() || positions.size() != tracker->kMeasurementHistoryCapacity ||
            !times.is_array() || times.size() != tracker->kMeasurementHistoryCapacity)
            return false;
        for (std::size_t i = 0; i < tracker->kMeasurementHistoryCapacity; ++i) {
            if (!decode_world_vector(positions.at(i), &tracker->measurement_history_positions[i]) ||
                !decode_f64_bits(times.at(i), &tracker->measurement_history_times[i]))
                return false;
        }
    }
    return true;
}

nlohmann::json encode_guidance_diagnostics(const MissileGuidanceAccelerationDiagnostics &value) {
    nlohmann::json encoded = nlohmann::json::object();
#define EF_ENCODE_DIAGNOSTIC(name)                                                                 \
    encoded[#name] = {f64_bits(value.name.x_mps2), f64_bits(value.name.y_mps2),                    \
                      f64_bits(value.name.z_mps2), f64_bits(value.name.magnitude_mps2)};
    EF_GUIDANCE_DIAGNOSTIC_FIELDS(EF_ENCODE_DIAGNOSTIC)
#undef EF_ENCODE_DIAGNOSTIC
    return encoded;
}

bool decode_guidance_diagnostics(const nlohmann::json &encoded,
                                 MissileGuidanceAccelerationDiagnostics *value) {
    static const auto expected = encode_guidance_diagnostics({});
    if (!same_object_keys(encoded, expected)) return false;
#define EF_DECODE_DIAGNOSTIC(name)                                                                 \
    {                                                                                              \
        const auto &entry = encoded.at(#name);                                                     \
        if (!entry.is_array() || entry.size() != 4 ||                                              \
            !decode_f64_bits(entry.at(0), &value->name.x_mps2) ||                                  \
            !decode_f64_bits(entry.at(1), &value->name.y_mps2) ||                                  \
            !decode_f64_bits(entry.at(2), &value->name.z_mps2) ||                                  \
            !decode_f64_bits(entry.at(3), &value->name.magnitude_mps2))                            \
            return false;                                                                          \
    }
    EF_GUIDANCE_DIAGNOSTIC_FIELDS(EF_DECODE_DIAGNOSTIC)
#undef EF_DECODE_DIAGNOSTIC
    return true;
}

nlohmann::json encode_warhead_profile_legacy(const WarheadProfile &warhead) {
    nlohmann::json encoded_warhead{
        {"family", warhead.family},
        {"projection_max_projected_hitboxes", warhead.projection_max_projected_hitboxes},
        {"synthetic", warhead.synthetic},
        {"damage_scalar_synthetic", warhead.damage_scalar_synthetic},
        {"provenance", warhead.provenance},
    };
#define EF_ENCODE_WARHEAD_DOUBLE(name) encoded_warhead[#name] = f64_bits(warhead.name);
    EF_WORLD_STATE_WARHEAD_DOUBLE_FIELDS(EF_ENCODE_WARHEAD_DOUBLE)
#undef EF_ENCODE_WARHEAD_DOUBLE
    return encoded_warhead;
}

nlohmann::json encode_warhead_profile_full(const WarheadProfile &warhead) {
    nlohmann::json encoded_warhead = encode_warhead_profile_legacy(warhead);
    encoded_warhead["fragment_angular_distribution"] = warhead.fragment_angular_distribution;
    encoded_warhead["fragment_polar_concentration"] =
        f64_bits(warhead.fragment_polar_concentration);
    encoded_warhead["fragment_isotropic_fraction"] = f64_bits(warhead.fragment_isotropic_fraction);
    encoded_warhead["fragment_azimuthal_modulation"] =
        f64_bits(warhead.fragment_azimuthal_modulation);
    encoded_warhead["fragment_azimuthal_lobes"] = warhead.fragment_azimuthal_lobes;
    encoded_warhead["fragment_azimuthal_phase_deg"] =
        f64_bits(warhead.fragment_azimuthal_phase_deg);
    encoded_warhead["continuous_rod_spatial_model"] = warhead.continuous_rod_spatial_model;
    encoded_warhead["continuous_rod_band_half_angle_deg"] =
        f64_bits(warhead.continuous_rod_band_half_angle_deg);
    encoded_warhead["continuous_rod_azimuthal_samples"] = warhead.continuous_rod_azimuthal_samples;
    encoded_warhead["continuous_rod_polar_samples"] = warhead.continuous_rod_polar_samples;
    encoded_warhead["continuous_rod_azimuthal_phase_deg"] =
        f64_bits(warhead.continuous_rod_azimuthal_phase_deg);
    encoded_warhead["projection_curve_floor_effect_scale"] =
        f64_bits(warhead.projection_curve_floor_effect_scale);
    encoded_warhead["projection_near_field_floor_enabled"] =
        warhead.projection_near_field_floor_enabled;
    return encoded_warhead;
}

std::string warhead_profile_content_sha256(const WarheadProfile &warhead) {
    return echelon_forge::kernel::sha256_hex(encode_warhead_profile_full(warhead).dump());
}

bool decode_warhead_profile_legacy(const nlohmann::json &warhead, WarheadProfile *out) {
    static const auto default_legacy = encode_warhead_profile_legacy(WarheadProfile{});
    if (out == nullptr || !same_object_keys(warhead, default_legacy)) {
        return false;
    }
    WarheadProfile candidate{};
    try {
        candidate.family = warhead.at("family").get<std::string>();
#define EF_DECODE_WARHEAD_DOUBLE(name)                                                             \
    if (!decode_f64_bits(warhead.at(#name), &candidate.name)) return false;
        EF_WORLD_STATE_WARHEAD_DOUBLE_FIELDS(EF_DECODE_WARHEAD_DOUBLE)
#undef EF_DECODE_WARHEAD_DOUBLE
        if (!decode_integer(warhead.at("projection_max_projected_hitboxes"),
                            &candidate.projection_max_projected_hitboxes)) {
            return false;
        }
        candidate.synthetic = warhead.at("synthetic").get<bool>();
        candidate.damage_scalar_synthetic = warhead.at("damage_scalar_synthetic").get<bool>();
        candidate.provenance = warhead.at("provenance").get<std::string>();
    } catch (const nlohmann::json::exception &) {
        return false;
    }
    *out = std::move(candidate);
    return true;
}

bool decode_warhead_profile_full(const nlohmann::json &warhead, WarheadProfile *out) {
    static const auto default_full = encode_warhead_profile_full(WarheadProfile{});
    if (out == nullptr || !same_object_keys(warhead, default_full)) {
        return false;
    }
    WarheadProfile candidate{};
    try {
        candidate.family = warhead.at("family").get<std::string>();
#define EF_DECODE_WARHEAD_DOUBLE(name)                                                             \
    if (!decode_f64_bits(warhead.at(#name), &candidate.name)) return false;
        EF_WORLD_STATE_WARHEAD_DOUBLE_FIELDS(EF_DECODE_WARHEAD_DOUBLE)
#undef EF_DECODE_WARHEAD_DOUBLE
        if (!decode_integer(warhead.at("projection_max_projected_hitboxes"),
                            &candidate.projection_max_projected_hitboxes)) {
            return false;
        }
        candidate.synthetic = warhead.at("synthetic").get<bool>();
        candidate.damage_scalar_synthetic = warhead.at("damage_scalar_synthetic").get<bool>();
        candidate.provenance = warhead.at("provenance").get<std::string>();
        candidate.fragment_angular_distribution =
            warhead.at("fragment_angular_distribution").get<std::string>();
        if (!decode_f64_bits(warhead.at("fragment_polar_concentration"),
                             &candidate.fragment_polar_concentration) ||
            !decode_f64_bits(warhead.at("fragment_isotropic_fraction"),
                             &candidate.fragment_isotropic_fraction) ||
            !decode_f64_bits(warhead.at("fragment_azimuthal_modulation"),
                             &candidate.fragment_azimuthal_modulation) ||
            !decode_integer(warhead.at("fragment_azimuthal_lobes"),
                            &candidate.fragment_azimuthal_lobes) ||
            !decode_f64_bits(warhead.at("fragment_azimuthal_phase_deg"),
                             &candidate.fragment_azimuthal_phase_deg) ||
            !decode_f64_bits(warhead.at("continuous_rod_band_half_angle_deg"),
                             &candidate.continuous_rod_band_half_angle_deg) ||
            !decode_integer(warhead.at("continuous_rod_azimuthal_samples"),
                            &candidate.continuous_rod_azimuthal_samples) ||
            !decode_integer(warhead.at("continuous_rod_polar_samples"),
                            &candidate.continuous_rod_polar_samples) ||
            !decode_f64_bits(warhead.at("continuous_rod_azimuthal_phase_deg"),
                             &candidate.continuous_rod_azimuthal_phase_deg) ||
            !decode_f64_bits(warhead.at("projection_curve_floor_effect_scale"),
                             &candidate.projection_curve_floor_effect_scale)) {
            return false;
        }
        candidate.continuous_rod_spatial_model =
            warhead.at("continuous_rod_spatial_model").get<std::string>();
        candidate.projection_near_field_floor_enabled =
            warhead.at("projection_near_field_floor_enabled").get<bool>();
    } catch (const nlohmann::json::exception &) {
        return false;
    }
    *out = std::move(candidate);
    return true;
}

nlohmann::json encode_fuze_profile(const FuzeProfile &fuze) {
    nlohmann::json encoded_fuze{
        {"type", fuze.type},
        {"trigger_logic", fuze.trigger_logic},
        {"coverage_profile", fuze.coverage_profile},
        {"synthetic", fuze.synthetic},
        {"provenance", fuze.provenance},
    };
#define EF_ENCODE_FUZE_DOUBLE(name) encoded_fuze[#name] = f64_bits(fuze.name);
    EF_WORLD_STATE_FUZE_DOUBLE_FIELDS(EF_ENCODE_FUZE_DOUBLE)
#undef EF_ENCODE_FUZE_DOUBLE
    return encoded_fuze;
}

std::string fuze_profile_content_sha256(const FuzeProfile &fuze) {
    return echelon_forge::kernel::sha256_hex(encode_fuze_profile(fuze).dump());
}

bool decode_fuze_profile(const nlohmann::json &fuze, FuzeProfile *out) {
    static const auto default_fuze = encode_fuze_profile(FuzeProfile{});
    if (out == nullptr || !same_object_keys(fuze, default_fuze)) {
        return false;
    }
    FuzeProfile candidate{};
    try {
        candidate.type = fuze.at("type").get<std::string>();
#define EF_DECODE_FUZE_DOUBLE(name)                                                                \
    if (!decode_f64_bits(fuze.at(#name), &candidate.name)) return false;
        EF_WORLD_STATE_FUZE_DOUBLE_FIELDS(EF_DECODE_FUZE_DOUBLE)
#undef EF_DECODE_FUZE_DOUBLE
        candidate.trigger_logic = fuze.at("trigger_logic").get<std::string>();
        candidate.coverage_profile = fuze.at("coverage_profile").get<std::string>();
        candidate.synthetic = fuze.at("synthetic").get<bool>();
        candidate.provenance = fuze.at("provenance").get<std::string>();
    } catch (const nlohmann::json::exception &) {
        return false;
    }
    *out = std::move(candidate);
    return true;
}

nlohmann::json encode_warhead_profile_ref(const WarheadProfileRef &ref,
                                          const IUnitFactory *unit_factory) {
    if (!ref.catalog_unit_name.empty() && ref.profile && unit_factory != nullptr &&
        unit_factory->resolve_catalog_warhead_profile(ref.catalog_unit_name).get() ==
            ref.profile.get()) {
        return {{"schema", "catalog-ref.v1"},
                {"unit_name", ref.catalog_unit_name},
                {"content_sha256", warhead_profile_content_sha256(*ref.profile)}};
    }
    const WarheadProfile fallback{};
    const WarheadProfile &effective = ref.profile ? *ref.profile : fallback;
    return {{"schema", "inline-override.v1"}, {"payload", encode_warhead_profile_full(effective)}};
}

bool decode_warhead_profile_ref(const nlohmann::json &decoded_value,
                                const IUnitFactory *unit_factory, WarheadProfileRef *out) {
    if (!decoded_value.is_object() || out == nullptr || !decoded_value.contains("schema") ||
        !decoded_value.at("schema").is_string()) {
        return false;
    }
    const std::string &schema = decoded_value.at("schema").get_ref<const std::string &>();
    if (schema == "catalog-ref.v1") {
        if (decoded_value.size() != 3 || !decoded_value.contains("unit_name") ||
            !decoded_value.at("unit_name").is_string() ||
            !decoded_value.contains("content_sha256") ||
            !decoded_value.at("content_sha256").is_string() || unit_factory == nullptr) {
            return false;
        }
        const std::string &unit_name = decoded_value.at("unit_name").get_ref<const std::string &>();
        const std::string &expected_sha256 =
            decoded_value.at("content_sha256").get_ref<const std::string &>();
        if (!runtime::platform_capabilities::is_sha256_hex(expected_sha256)) {
            return false;
        }
        auto shared = unit_factory->resolve_catalog_warhead_profile(unit_name);
        if (!shared || warhead_profile_content_sha256(*shared) != expected_sha256) {
            return false;
        }
        *out = WarheadProfileRef{unit_name, std::move(shared)};
        return true;
    }
    if (schema == "inline-override.v1") {
        if (decoded_value.size() != 2 || !decoded_value.contains("payload")) {
            return false;
        }
        WarheadProfile profile{};
        if (!decode_warhead_profile_full(decoded_value.at("payload"), &profile)) {
            return false;
        }
        *out = WarheadProfileRef{{}, std::make_shared<const WarheadProfile>(std::move(profile))};
        return true;
    }
    return false;
}

nlohmann::json encode_fuze_profile_ref(const FuzeProfileRef &ref,
                                       const IUnitFactory *unit_factory) {
    if (!ref.catalog_unit_name.empty() && ref.profile && unit_factory != nullptr &&
        unit_factory->resolve_catalog_fuze_profile(ref.catalog_unit_name).get() ==
            ref.profile.get()) {
        return {{"schema", "catalog-ref.v1"},
                {"unit_name", ref.catalog_unit_name},
                {"content_sha256", fuze_profile_content_sha256(*ref.profile)}};
    }
    const FuzeProfile fallback{};
    const FuzeProfile &effective = ref.profile ? *ref.profile : fallback;
    return {{"schema", "inline-override.v1"}, {"payload", encode_fuze_profile(effective)}};
}

bool decode_fuze_profile_ref(const nlohmann::json &decoded_value, const IUnitFactory *unit_factory,
                             FuzeProfileRef *out) {
    if (!decoded_value.is_object() || out == nullptr || !decoded_value.contains("schema") ||
        !decoded_value.at("schema").is_string()) {
        return false;
    }
    const std::string &schema = decoded_value.at("schema").get_ref<const std::string &>();
    if (schema == "catalog-ref.v1") {
        if (decoded_value.size() != 3 || !decoded_value.contains("unit_name") ||
            !decoded_value.at("unit_name").is_string() ||
            !decoded_value.contains("content_sha256") ||
            !decoded_value.at("content_sha256").is_string() || unit_factory == nullptr) {
            return false;
        }
        const std::string &unit_name = decoded_value.at("unit_name").get_ref<const std::string &>();
        const std::string &expected_sha256 =
            decoded_value.at("content_sha256").get_ref<const std::string &>();
        if (!runtime::platform_capabilities::is_sha256_hex(expected_sha256)) {
            return false;
        }
        auto shared = unit_factory->resolve_catalog_fuze_profile(unit_name);
        if (!shared || fuze_profile_content_sha256(*shared) != expected_sha256) {
            return false;
        }
        *out = FuzeProfileRef{unit_name, std::move(shared)};
        return true;
    }
    if (schema == "inline-override.v1") {
        if (decoded_value.size() != 2 || !decoded_value.contains("payload")) {
            return false;
        }
        FuzeProfile profile{};
        if (!decode_fuze_profile(decoded_value.at("payload"), &profile)) {
            return false;
        }
        *out = FuzeProfileRef{{}, std::make_shared<const FuzeProfile>(std::move(profile))};
        return true;
    }
    return false;
}

nlohmann::json encode_missile(const Missile &missile, const IUnitFactory *unit_factory = nullptr) {
    nlohmann::json encoded{
        {"schema", "missile-runtime.v6"},     {"attacker_id", missile.attacker_id},
        {"target_id", missile.target_id},     {"rng_state", missile.rng_state},
        {"seeker_mode", missile.seeker_mode}, {"autopilot_order", missile.autopilot_order},
    };
#define EF_ENCODE_DOUBLE(name) encoded[#name] = f64_bits(missile.name);
    EF_WORLD_STATE_MISSILE_DOUBLE_FIELDS(EF_ENCODE_DOUBLE)
    EF_MISSILE_V5_DOUBLE_FIELDS(EF_ENCODE_DOUBLE)
#undef EF_ENCODE_DOUBLE
#define EF_ENCODE_BOOL(name) encoded[#name] = missile.name;
    EF_WORLD_STATE_MISSILE_BOOL_FIELDS(EF_ENCODE_BOOL)
    EF_MISSILE_V5_BOOL_FIELDS(EF_ENCODE_BOOL)
#undef EF_ENCODE_BOOL
#define EF_ENCODE_INT(name) encoded[#name] = missile.name;
    EF_MISSILE_V5_INT_FIELDS(EF_ENCODE_INT)
#undef EF_ENCODE_INT
    encoded["target_duplicate_measurement_count"] = missile.target_duplicate_measurement_count;
    encoded["world_cv_target_tracker"] = encode_world_tracker(missile.world_cv_target_tracker);
    encoded["world_cva_target_tracker"] = encode_world_tracker(missile.world_cva_target_tracker);
    encoded["guidance_acceleration_diagnostics"] =
        encode_guidance_diagnostics(missile.guidance_acceleration_diagnostics);
#define EF_ENCODE_STRING(name) encoded[#name] = missile.name;
    EF_WORLD_STATE_MISSILE_STRING_FIELDS(EF_ENCODE_STRING)
#undef EF_ENCODE_STRING
#define EF_ENCODE_VECTOR(name) encoded[#name] = encode_f64_vector(missile.name);
    EF_WORLD_STATE_MISSILE_VECTOR_FIELDS(EF_ENCODE_VECTOR)
#undef EF_ENCODE_VECTOR
    encoded["seeker_decoy_rejection"] = f64_bits(missile.seeker_decoy_rejection);
    encoded["seeker_resolution_cell_m"] = f64_bits(missile.seeker_resolution_cell_m);
    // Stable serials, not ECS ids: they are logical identity and need no remap.
    encoded["evaluated_decoy_serials"] = missile.evaluated_decoy_serials;

    auto &ekf_state = encoded["ekf_state"];
    ekf_state = {{"initialized", missile.ekf_state.initialized},
                 {"last_predict_time_s", f64_bits(missile.ekf_state.last_predict_time_s)},
                 {"x", nlohmann::json::array()},
                 {"P", nlohmann::json::array()}};
    for (const double value : missile.ekf_state.x) {
        ekf_state["x"].push_back(f64_bits(value));
    }
    for (const double value : missile.ekf_state.P) {
        ekf_state["P"].push_back(f64_bits(value));
    }
    encoded["ekf_params"] = {
        {"process_noise_sigma_a", f64_bits(missile.ekf_params.process_noise_sigma_a)},
        {"maneuver_tau_s", f64_bits(missile.ekf_params.maneuver_tau_s)},
        {"meas_noise_angle_rad", f64_bits(missile.ekf_params.meas_noise_angle_rad)},
        {"meas_noise_range_m", f64_bits(missile.ekf_params.meas_noise_range_m)},
        {"track_memory_timeout_s", f64_bits(missile.ekf_params.track_memory_timeout_s)},
    };
    encoded["warhead_profile"] =
        encode_warhead_profile_ref(missile.warhead_profile_ref, unit_factory);
    encoded["fuze_profile"] = encode_fuze_profile_ref(missile.fuze_profile_ref, unit_factory);
    return encoded;
}

// ECS truth migration implementation: decode_missile
bool decode_missile(const nlohmann::json &payload, const IUnitFactory *unit_factory,
                    Missile *missile) {
    if (missile == nullptr || !payload.is_object() || !payload.contains("schema") ||
        !payload.at("schema").is_string())
        return false;
    const auto schema = payload.at("schema").get<std::string>();
    const bool legacy_v3 = schema == "missile-runtime.v3";
    const bool legacy_v4 = schema == "missile-runtime.v4";
    const bool legacy_v5 = schema == "missile-runtime.v5";
    const bool legacy_inline_profiles = legacy_v3 || legacy_v4 || legacy_v5;
    if (!legacy_inline_profiles && schema != "missile-runtime.v6") return false;

    static const auto defaults = encode_missile(Missile{});
    static const auto v4_shape = [] {
        auto expected = defaults;
#define EF_REMOVE_V5_FIELD(name) expected.erase(#name);
        EF_MISSILE_V5_DOUBLE_FIELDS(EF_REMOVE_V5_FIELD)
        EF_MISSILE_V5_BOOL_FIELDS(EF_REMOVE_V5_FIELD)
        EF_MISSILE_V5_INT_FIELDS(EF_REMOVE_V5_FIELD)
        EF_MISSILE_V5_OTHER_FIELDS(EF_REMOVE_V5_FIELD)
#undef EF_REMOVE_V5_FIELD
        return expected;
    }();
    static const auto v3_shape = [] {
        auto expected = v4_shape;
        expected.erase("seeker_decoy_rejection");
        expected.erase("seeker_resolution_cell_m");
        expected.erase("evaluated_decoy_serials");
        return expected;
    }();
    // Validate the frozen generation before filling defaults: a partial v6 or
    // mixed old/new layout is malformed, not a legacy snapshot.
    const auto &expected = legacy_v3 ? v3_shape : legacy_v4 ? v4_shape : defaults;
    if (!same_object_keys(payload, expected)) return false;
    nlohmann::json migrated;
    if (legacy_v3 || legacy_v4) {
        migrated = payload;
        for (const auto &[key, value] : defaults.items()) {
            if (!migrated.contains(key)) migrated[key] = value;
        }
        migrated["schema"] = "missile-runtime.v5";
    }
    const auto &encoded = migrated.is_null() ? payload : migrated;
    Missile candidate{};
    try {
#define EF_DECODE_INTEGER(name)                                                                    \
    if (!decode_integer(encoded.at(#name), &candidate.name)) return false;
        EF_DECODE_INTEGER(attacker_id)
        EF_DECODE_INTEGER(target_id)
        EF_DECODE_INTEGER(rng_state)
        EF_DECODE_INTEGER(seeker_mode)
        EF_DECODE_INTEGER(autopilot_order)
        EF_MISSILE_V5_INT_FIELDS(EF_DECODE_INTEGER)
        EF_DECODE_INTEGER(target_duplicate_measurement_count)
#undef EF_DECODE_INTEGER
#define EF_DECODE_DOUBLE(name)                                                                     \
    if (!decode_f64_bits(encoded.at(#name), &candidate.name)) return false;
        EF_WORLD_STATE_MISSILE_DOUBLE_FIELDS(EF_DECODE_DOUBLE)
        EF_MISSILE_V5_DOUBLE_FIELDS(EF_DECODE_DOUBLE)
#undef EF_DECODE_DOUBLE
#define EF_DECODE_BOOL(name) candidate.name = encoded.at(#name).get<bool>();
        EF_WORLD_STATE_MISSILE_BOOL_FIELDS(EF_DECODE_BOOL)
        EF_MISSILE_V5_BOOL_FIELDS(EF_DECODE_BOOL)
#undef EF_DECODE_BOOL
        if (!decode_world_tracker(encoded.at("world_cv_target_tracker"),
                                  &candidate.world_cv_target_tracker) ||
            !decode_world_tracker(encoded.at("world_cva_target_tracker"),
                                  &candidate.world_cva_target_tracker) ||
            !decode_guidance_diagnostics(encoded.at("guidance_acceleration_diagnostics"),
                                         &candidate.guidance_acceleration_diagnostics))
            return false;
#define EF_DECODE_STRING(name) candidate.name = encoded.at(#name).get<std::string>();
        EF_WORLD_STATE_MISSILE_STRING_FIELDS(EF_DECODE_STRING)
#undef EF_DECODE_STRING
#define EF_DECODE_VECTOR(name)                                                                     \
    if (!decode_f64_vector(encoded.at(#name), &candidate.name)) return false;
        EF_WORLD_STATE_MISSILE_VECTOR_FIELDS(EF_DECODE_VECTOR)
#undef EF_DECODE_VECTOR
        if (legacy_v3) {
            // v3 predates decoy discrimination.  Keep its inert component
            // defaults so importing an active missile cannot invent a new
            // seduction behavior.
            candidate.seeker_decoy_rejection = 1.0;
            candidate.seeker_resolution_cell_m = 0.0;
        } else {
            if (!decode_f64_bits(encoded.at("seeker_decoy_rejection"),
                                 &candidate.seeker_decoy_rejection) ||
                !decode_f64_bits(encoded.at("seeker_resolution_cell_m"),
                                 &candidate.seeker_resolution_cell_m)) {
                return false;
            }
            const auto &decoy_serials = encoded.at("evaluated_decoy_serials");
            if (!decoy_serials.is_array()) {
                return false;
            }
            for (const auto &serial : decoy_serials) {
                if (!serial.is_number_unsigned()) {
                    return false;
                }
                candidate.evaluated_decoy_serials.push_back(serial.get<std::uint64_t>());
            }
        }

        const auto &ekf_state = encoded.at("ekf_state");
        if (!only_object_keys(ekf_state, {"initialized", "last_predict_time_s", "x", "P"}) ||
            ekf_state.size() != 4 || !ekf_state.at("x").is_array() ||
            ekf_state.at("x").size() != std::size(candidate.ekf_state.x) ||
            !ekf_state.at("P").is_array() ||
            ekf_state.at("P").size() != std::size(candidate.ekf_state.P)) {
            return false;
        }
        candidate.ekf_state.initialized = ekf_state.at("initialized").get<bool>();
        if (!decode_f64_bits(ekf_state.at("last_predict_time_s"),
                             &candidate.ekf_state.last_predict_time_s)) {
            return false;
        }
        for (std::size_t i = 0; i < std::size(candidate.ekf_state.x); ++i) {
            if (!decode_f64_bits(ekf_state.at("x").at(i), &candidate.ekf_state.x[i])) {
                return false;
            }
        }
        for (std::size_t i = 0; i < std::size(candidate.ekf_state.P); ++i) {
            if (!decode_f64_bits(ekf_state.at("P").at(i), &candidate.ekf_state.P[i])) {
                return false;
            }
        }
        const auto &params = encoded.at("ekf_params");
        if (!only_object_keys(params,
                              {"process_noise_sigma_a", "maneuver_tau_s", "meas_noise_angle_rad",
                               "meas_noise_range_m", "track_memory_timeout_s"}) ||
            params.size() != 5) {
            return false;
        }
#define EF_DECODE_EKF_PARAM(name)                                                                  \
    if (!decode_f64_bits(params.at(#name), &candidate.ekf_params.name)) return false;
        EF_DECODE_EKF_PARAM(process_noise_sigma_a)
        EF_DECODE_EKF_PARAM(maneuver_tau_s)
        EF_DECODE_EKF_PARAM(meas_noise_angle_rad)
        EF_DECODE_EKF_PARAM(meas_noise_range_m)
        EF_DECODE_EKF_PARAM(track_memory_timeout_s)
#undef EF_DECODE_EKF_PARAM
        if (legacy_inline_profiles) {
            WarheadProfile warhead{};
            if (!decode_warhead_profile_legacy(encoded.at("warhead_profile"), &warhead)) {
                return false;
            }
            candidate.set_warhead_profile_override(std::move(warhead));
            FuzeProfile fuze{};
            if (!decode_fuze_profile(encoded.at("fuze_profile"), &fuze)) {
                return false;
            }
            candidate.set_fuze_profile_override(std::move(fuze));
        } else {
            if (!decode_warhead_profile_ref(encoded.at("warhead_profile"), unit_factory,
                                            &candidate.warhead_profile_ref) ||
                !decode_fuze_profile_ref(encoded.at("fuze_profile"), unit_factory,
                                         &candidate.fuze_profile_ref)) {
                return false;
            }
        }
    } catch (const nlohmann::json::exception &) {
        return false;
    }
    *missile = std::move(candidate);
    return true;
}

nlohmann::json encode_double_map(const std::unordered_map<std::string, double> &values) {
    nlohmann::json encoded = nlohmann::json::object();
    for (const auto &[key, value] : values) {
        encoded[key] = f64_bits(value);
    }
    return encoded;
}

bool decode_double_map(const nlohmann::json &encoded,
                       std::unordered_map<std::string, double> *values) {
    if (values == nullptr || !encoded.is_object()) {
        return false;
    }
    std::unordered_map<std::string, double> candidate;
    for (const auto &[key, element] : encoded.items()) {
        double value = 0.0;
        if (!decode_f64_bits(element, &value)) {
            return false;
        }
        candidate.emplace(key, value);
    }
    *values = std::move(candidate);
    return true;
}

nlohmann::json encode_nested_double_map(
    const std::unordered_map<std::string, std::unordered_map<std::string, double>> &values) {
    nlohmann::json encoded = nlohmann::json::object();
    for (const auto &[key, value] : values) {
        encoded[key] = encode_double_map(value);
    }
    return encoded;
}

bool decode_nested_double_map(
    const nlohmann::json &encoded,
    std::unordered_map<std::string, std::unordered_map<std::string, double>> *values) {
    if (values == nullptr || !encoded.is_object()) {
        return false;
    }
    std::unordered_map<std::string, std::unordered_map<std::string, double>> candidate;
    for (const auto &[key, element] : encoded.items()) {
        std::unordered_map<std::string, double> nested;
        if (!decode_double_map(element, &nested)) {
            return false;
        }
        candidate.emplace(key, std::move(nested));
    }
    *values = std::move(candidate);
    return true;
}

nlohmann::json encode_system_health(const SystemHealth &health) {
    return {{"schema", "system-health.v2"},
            {"systems", encode_double_map(health.to_systems_map())}};
}

bool decode_system_health(const nlohmann::json &encoded, SystemHealth *health) {
    std::unordered_map<std::string, double> decoded_systems;
    if (health == nullptr || !encoded.is_object() || encoded.size() != 2 ||
        !only_object_keys(encoded, {"schema", "systems"}) || !encoded.contains("systems") ||
        encoded.value("schema", "") != "system-health.v2" ||
        !decode_double_map(encoded.value("systems", nlohmann::json{}), &decoded_systems)) {
        return false;
    }
    health->assign_from_systems_map(decoded_systems);
    return true;
}

nlohmann::json encode_component_damage(const ComponentDamageState &damage) {
    nlohmann::json pending = nlohmann::json::array();
    for (const auto &effect : damage.pending_dependency_effects) {
        pending.push_back({
            {"target_system", effect.target_system},
            {"edge_type", effect.edge_type},
            {"remaining_delay_s", f64_bits(effect.remaining_delay_s)},
            {"availability", f64_bits(effect.availability)},
            {"impulse", f64_bits(effect.impulse)},
            {"effective_scale", f64_bits(effect.effective_scale)},
            {"source_availability", f64_bits(effect.source_availability)},
            {"direction", effect.direction},
            {"provenance", effect.provenance},
        });
    }
    return {
        {"schema", "component-damage-state.v3"},
        {"structural_topology_profile", damage.structural_topology_profile},
        {"component_integrity", encode_double_map(damage.component_integrity)},
        {"component_redundancy_group", damage.component_redundancy_group},
        {"component_system", damage.component_system},
        {"component_redundancy_weight", encode_double_map(damage.component_redundancy_weight)},
        {"component_failure_mode_severity",
         encode_nested_double_map(damage.component_failure_mode_severity)},
        {"component_primary_failure_mode", damage.component_primary_failure_mode},
        {"redundancy_group_availability", encode_double_map(damage.redundancy_group_availability)},
        {"redundancy_group_member_count", damage.redundancy_group_member_count},
        {"redundancy_group_failed_count", damage.redundancy_group_failed_count},
        {"pending_dependency_effects", std::move(pending)},
        {"has_fire_suppression_components", damage.has_fire_suppression_components},
    };
}

bool decode_component_damage(const nlohmann::json &encoded, ComponentDamageState *damage) {
    if (damage == nullptr || !encoded.is_object()) {
        return false;
    }
    const auto schema = encoded.value("schema", "");
    const bool is_v2 = schema == "component-damage-state.v2";
    const bool is_v3 = schema == "component-damage-state.v3";
    if ((!is_v2 && !is_v3) ||
        encoded.size() != (is_v3 ? kComponentDamageV3FieldCount : kComponentDamageV2FieldCount) ||
        (is_v3 ? !only_object_keys(
                     encoded, {"schema", "structural_topology_profile", "component_integrity",
                               "component_redundancy_group", "component_system",
                               "component_redundancy_weight", "component_failure_mode_severity",
                               "component_primary_failure_mode", "redundancy_group_availability",
                               "redundancy_group_member_count", "redundancy_group_failed_count",
                               "pending_dependency_effects", "has_fire_suppression_components"})
               : !only_object_keys(
                     encoded, {"schema", "component_integrity", "component_redundancy_group",
                               "component_system", "component_redundancy_weight",
                               "component_failure_mode_severity", "component_primary_failure_mode",
                               "redundancy_group_availability", "redundancy_group_member_count",
                               "redundancy_group_failed_count", "pending_dependency_effects",
                               "has_fire_suppression_components"}))) {
        return false;
    }
    ComponentDamageState candidate;
    try {
        if (is_v3) {
            candidate.structural_topology_profile =
                encoded.at("structural_topology_profile").get<std::string>();
        }
        if (!decode_double_map(encoded.at("component_integrity"), &candidate.component_integrity) ||
            !decode_double_map(encoded.at("component_redundancy_weight"),
                               &candidate.component_redundancy_weight) ||
            !decode_nested_double_map(encoded.at("component_failure_mode_severity"),
                                      &candidate.component_failure_mode_severity) ||
            !decode_double_map(encoded.at("redundancy_group_availability"),
                               &candidate.redundancy_group_availability)) {
            return false;
        }
        candidate.component_redundancy_group =
            encoded.at("component_redundancy_group")
                .get<decltype(candidate.component_redundancy_group)>();
        candidate.component_system =
            encoded.at("component_system").get<decltype(candidate.component_system)>();
        candidate.component_primary_failure_mode =
            encoded.at("component_primary_failure_mode")
                .get<decltype(candidate.component_primary_failure_mode)>();
        candidate.redundancy_group_member_count =
            encoded.at("redundancy_group_member_count")
                .get<decltype(candidate.redundancy_group_member_count)>();
        candidate.redundancy_group_failed_count =
            encoded.at("redundancy_group_failed_count")
                .get<decltype(candidate.redundancy_group_failed_count)>();
        const auto &pending = encoded.at("pending_dependency_effects");
        if (!pending.is_array()) {
            return false;
        }
        for (const auto &element : pending) {
            if (!element.is_object() || element.size() != 9) {
                return false;
            }
            ComponentDamageState::PendingDependencyEffect effect;
            effect.target_system = element.at("target_system").get<std::string>();
            effect.edge_type = element.at("edge_type").get<std::string>();
            if (!decode_f64_bits(element.at("remaining_delay_s"), &effect.remaining_delay_s) ||
                !decode_f64_bits(element.at("availability"), &effect.availability) ||
                !decode_f64_bits(element.at("impulse"), &effect.impulse) ||
                !decode_f64_bits(element.at("effective_scale"), &effect.effective_scale) ||
                !decode_f64_bits(element.at("source_availability"), &effect.source_availability)) {
                return false;
            }
            effect.direction = element.at("direction").get<std::string>();
            effect.provenance = element.at("provenance").get<std::string>();
            candidate.pending_dependency_effects.push_back(std::move(effect));
        }
        candidate.has_fire_suppression_components =
            encoded.at("has_fire_suppression_components").get<bool>();
    } catch (const nlohmann::json::exception &) {
        return false;
    }
    recompute_component_damage_aggregates(candidate);
    *damage = std::move(candidate);
    return true;
}

nlohmann::json encode_damage_dependency(const DamageComponentDependency &dependency) {
    return {{"system", dependency.system},
            {"target_system", dependency.target_system},
            {"edge_type", dependency.edge_type},
            {"scale", f64_bits(dependency.scale)},
            {"threshold", f64_bits(dependency.threshold)},
            {"delay_s", f64_bits(dependency.delay_s)},
            {"direction", dependency.direction},
            {"provenance", dependency.provenance}};
}

bool decode_damage_dependency(const nlohmann::json &encoded,
                              DamageComponentDependency *dependency) {
    if (dependency == nullptr || !encoded.is_object() || encoded.size() != 8) {
        return false;
    }
    try {
        dependency->system = encoded.at("system").get<std::string>();
        dependency->target_system = encoded.at("target_system").get<std::string>();
        dependency->edge_type = encoded.at("edge_type").get<std::string>();
        dependency->direction = encoded.at("direction").get<std::string>();
        dependency->provenance = encoded.at("provenance").get<std::string>();
        return decode_f64_bits(encoded.at("scale"), &dependency->scale) &&
               decode_f64_bits(encoded.at("threshold"), &dependency->threshold) &&
               decode_f64_bits(encoded.at("delay_s"), &dependency->delay_s);
    } catch (const nlohmann::json::exception &) {
        return false;
    }
}

nlohmann::json encode_damage_component(const DamageComponent &component) {
    nlohmann::json dependencies = nlohmann::json::array();
    for (const auto &dependency : component.dependencies) {
        dependencies.push_back(encode_damage_dependency(dependency));
    }
    nlohmann::json axes = nlohmann::json::array();
    for (const auto &axis : component.geometry_axes) {
        axes.push_back({f64_bits(axis[0]), f64_bits(axis[1]), f64_bits(axis[2])});
    }
    nlohmann::json vertices = nlohmann::json::array();
    for (const auto &vertex : component.geometry_vertices_m) {
        vertices.push_back({f64_bits(vertex[0]), f64_bits(vertex[1]), f64_bits(vertex[2])});
    }
    nlohmann::json encoded{
        {"dependencies", std::move(dependencies)},
        {"geometry_axes", std::move(axes)},
        {"geometry_half_extents_m",
         {f64_bits(component.geometry_half_extents_m[0]),
          f64_bits(component.geometry_half_extents_m[1]),
          f64_bits(component.geometry_half_extents_m[2])}},
        {"geometry_vertices_m", std::move(vertices)},
        {"mechanism_threshold_scales", encode_double_map(component.mechanism_threshold_scales)},
        {"failure_mode_weights", encode_double_map(component.failure_mode_weights)},
        {"critical", component.critical},
    };
#define EF_ENCODE_DAMAGE_STRING(name) encoded[#name] = component.name;
    EF_WORLD_STATE_DAMAGE_COMPONENT_STRING_FIELDS(EF_ENCODE_DAMAGE_STRING)
#undef EF_ENCODE_DAMAGE_STRING
#define EF_ENCODE_DAMAGE_DOUBLE(name) encoded[#name] = f64_bits(component.name);
    EF_WORLD_STATE_DAMAGE_COMPONENT_DOUBLE_FIELDS(EF_ENCODE_DAMAGE_DOUBLE)
#undef EF_ENCODE_DAMAGE_DOUBLE
    return encoded;
}

bool decode_triplet(const nlohmann::json &encoded, std::array<double, 3> *values) {
    if (values == nullptr || !encoded.is_array() || encoded.size() != 3) {
        return false;
    }
    return decode_f64_bits(encoded.at(0), &(*values)[0]) &&
           decode_f64_bits(encoded.at(1), &(*values)[1]) &&
           decode_f64_bits(encoded.at(2), &(*values)[2]);
}

bool decode_damage_component(const nlohmann::json &encoded, DamageComponent *component) {
    if (component == nullptr || !encoded.is_object() ||
        encoded.size() != kDamageComponentFieldCount) {
        return false;
    }
    DamageComponent candidate;
    try {
#define EF_DECODE_DAMAGE_STRING(name) candidate.name = encoded.at(#name).get<std::string>();
        EF_WORLD_STATE_DAMAGE_COMPONENT_STRING_FIELDS(EF_DECODE_DAMAGE_STRING)
#undef EF_DECODE_DAMAGE_STRING
        const auto &dependencies = encoded.at("dependencies");
        if (!dependencies.is_array()) {
            return false;
        }
        for (const auto &element : dependencies) {
            DamageComponentDependency dependency;
            if (!decode_damage_dependency(element, &dependency)) {
                return false;
            }
            candidate.dependencies.push_back(std::move(dependency));
        }
#define EF_DECODE_DAMAGE_DOUBLE(name)                                                              \
    if (!decode_f64_bits(encoded.at(#name), &candidate.name)) return false;
        EF_WORLD_STATE_DAMAGE_COMPONENT_DOUBLE_FIELDS(EF_DECODE_DAMAGE_DOUBLE)
#undef EF_DECODE_DAMAGE_DOUBLE
        const auto &axes = encoded.at("geometry_axes");
        if (!axes.is_array() || axes.size() != candidate.geometry_axes.size()) {
            return false;
        }
        for (std::size_t index = 0; index < candidate.geometry_axes.size(); ++index) {
            if (!decode_triplet(axes.at(index), &candidate.geometry_axes[index])) {
                return false;
            }
        }
        if (!decode_triplet(encoded.at("geometry_half_extents_m"),
                            &candidate.geometry_half_extents_m)) {
            return false;
        }
        const auto &vertices = encoded.at("geometry_vertices_m");
        if (!vertices.is_array()) {
            return false;
        }
        for (const auto &element : vertices) {
            std::array<double, 3> vertex{};
            if (!decode_triplet(element, &vertex)) {
                return false;
            }
            candidate.geometry_vertices_m.push_back(vertex);
        }
        if (!decode_double_map(encoded.at("mechanism_threshold_scales"),
                               &candidate.mechanism_threshold_scales) ||
            !decode_double_map(encoded.at("failure_mode_weights"),
                               &candidate.failure_mode_weights)) {
            return false;
        }
        candidate.critical = encoded.at("critical").get<bool>();
    } catch (const nlohmann::json::exception &) {
        return false;
    }
    *component = std::move(candidate);
    return true;
}

nlohmann::json encode_hitbox_config(const HitboxConfig &config) {
    nlohmann::json hitboxes = nlohmann::json::array();
    for (const auto &hitbox : config.hitboxes) {
        nlohmann::json components = nlohmann::json::array();
        for (const auto &component : hitbox.components) {
            components.push_back(encode_damage_component(component));
        }
        hitboxes.push_back({
            {"id", hitbox.id},
            {"offset_x", f64_bits(hitbox.offset_x)},
            {"offset_y", f64_bits(hitbox.offset_y)},
            {"offset_z", f64_bits(hitbox.offset_z)},
            {"dim_l", f64_bits(hitbox.dim_l)},
            {"dim_w", f64_bits(hitbox.dim_w)},
            {"dim_h", f64_bits(hitbox.dim_h)},
            {"armor_mm", f64_bits(hitbox.armor_mm)},
            {"protected_systems", hitbox.protected_systems},
            {"components", std::move(components)},
        });
    }
    return {{"schema", "hitbox-config.v2"}, {"hitboxes", std::move(hitboxes)}};
}

std::string hitbox_config_content_sha256(const HitboxConfig &config) {
    nlohmann::json canonical = encode_hitbox_config(config);
    canonical["structural_topology_profile"] = config.structural_topology_profile;
    return echelon_forge::kernel::sha256_hex(canonical.dump());
}

bool decode_hitbox_config(const nlohmann::json &encoded, HitboxConfig *config) {
    if (config == nullptr || !encoded.is_object() ||
        encoded.value("schema", "") != "hitbox-config.v2" || encoded.size() != 2) {
        return false;
    }
    HitboxConfig candidate;
    try {
        const auto &hitboxes = encoded.at("hitboxes");
        if (!hitboxes.is_array()) {
            return false;
        }
        for (const auto &element : hitboxes) {
            if (!element.is_object() || element.size() != 10) {
                return false;
            }
            Hitbox hitbox;
            hitbox.id = element.at("id").get<int>();
#define EF_DECODE_HITBOX_DOUBLE(name)                                                              \
    if (!decode_f64_bits(element.at(#name), &hitbox.name)) return false;
            EF_DECODE_HITBOX_DOUBLE(offset_x)
            EF_DECODE_HITBOX_DOUBLE(offset_y)
            EF_DECODE_HITBOX_DOUBLE(offset_z)
            EF_DECODE_HITBOX_DOUBLE(dim_l)
            EF_DECODE_HITBOX_DOUBLE(dim_w)
            EF_DECODE_HITBOX_DOUBLE(dim_h)
            EF_DECODE_HITBOX_DOUBLE(armor_mm)
#undef EF_DECODE_HITBOX_DOUBLE
            hitbox.protected_systems =
                element.at("protected_systems").get<std::vector<std::string>>();
            const auto &components = element.at("components");
            if (!components.is_array()) {
                return false;
            }
            for (const auto &component_value : components) {
                DamageComponent component;
                if (!decode_damage_component(component_value, &component)) {
                    return false;
                }
                hitbox.components.push_back(std::move(component));
            }
            candidate.hitboxes.push_back(std::move(hitbox));
        }
    } catch (const nlohmann::json::exception &) {
        return false;
    }
    *config = std::move(candidate);
    return true;
}

nlohmann::json encode_vulnerability_row(const AircraftVulnerabilityEvidenceRow &row) {
    nlohmann::json encoded = nlohmann::json::object();
#define EF_ENCODE_VULNERABILITY_STRING(name) encoded[#name] = row.name;
    EF_WORLD_STATE_VULNERABILITY_ROW_STRING_FIELDS(EF_ENCODE_VULNERABILITY_STRING)
#undef EF_ENCODE_VULNERABILITY_STRING
#define EF_ENCODE_VULNERABILITY_DOUBLE(name) encoded[#name] = f64_bits(row.name);
    EF_WORLD_STATE_VULNERABILITY_ROW_DOUBLE_FIELDS(EF_ENCODE_VULNERABILITY_DOUBLE)
#undef EF_ENCODE_VULNERABILITY_DOUBLE
#define EF_ENCODE_VULNERABILITY_BOOL(name) encoded[#name] = row.name;
    EF_WORLD_STATE_VULNERABILITY_ROW_BOOL_FIELDS(EF_ENCODE_VULNERABILITY_BOOL)
#undef EF_ENCODE_VULNERABILITY_BOOL
    return encoded;
}

bool decode_vulnerability_row(const nlohmann::json &encoded,
                              AircraftVulnerabilityEvidenceRow *row) {
    if (row == nullptr || !encoded.is_object() || encoded.size() != kVulnerabilityRowFieldCount) {
        return false;
    }
    AircraftVulnerabilityEvidenceRow candidate;
    try {
#define EF_DECODE_VULNERABILITY_STRING(name) candidate.name = encoded.at(#name).get<std::string>();
        EF_WORLD_STATE_VULNERABILITY_ROW_STRING_FIELDS(EF_DECODE_VULNERABILITY_STRING)
#undef EF_DECODE_VULNERABILITY_STRING
#define EF_DECODE_VULNERABILITY_DOUBLE(name)                                                       \
    if (!decode_f64_bits(encoded.at(#name), &candidate.name)) return false;
        EF_WORLD_STATE_VULNERABILITY_ROW_DOUBLE_FIELDS(EF_DECODE_VULNERABILITY_DOUBLE)
#undef EF_DECODE_VULNERABILITY_DOUBLE
#define EF_DECODE_VULNERABILITY_BOOL(name) candidate.name = encoded.at(#name).get<bool>();
        EF_WORLD_STATE_VULNERABILITY_ROW_BOOL_FIELDS(EF_DECODE_VULNERABILITY_BOOL)
#undef EF_DECODE_VULNERABILITY_BOOL
    } catch (const nlohmann::json::exception &) {
        return false;
    }
    *row = std::move(candidate);
    return true;
}

nlohmann::json encode_aircraft_vulnerability(const AircraftVulnerabilityProfile &profile) {
    nlohmann::json encoded{{"schema", "aircraft-vulnerability.v2"},
                           {"evidence_rows", nlohmann::json::array()}};
#define EF_ENCODE_PROFILE_STRING(name) encoded[#name] = profile.name;
    EF_WORLD_STATE_VULNERABILITY_PROFILE_STRING_FIELDS(EF_ENCODE_PROFILE_STRING)
#undef EF_ENCODE_PROFILE_STRING
#define EF_ENCODE_PROFILE_BOOL(name) encoded[#name] = profile.name;
    EF_WORLD_STATE_VULNERABILITY_PROFILE_BOOL_FIELDS(EF_ENCODE_PROFILE_BOOL)
#undef EF_ENCODE_PROFILE_BOOL
#define EF_ENCODE_PROFILE_DOUBLE(name) encoded[#name] = f64_bits(profile.name);
    EF_WORLD_STATE_VULNERABILITY_PROFILE_DOUBLE_FIELDS(EF_ENCODE_PROFILE_DOUBLE)
#undef EF_ENCODE_PROFILE_DOUBLE
    for (const auto &row : profile.evidence_rows) {
        encoded["evidence_rows"].push_back(encode_vulnerability_row(row));
    }
    return encoded;
}

bool decode_aircraft_vulnerability(const nlohmann::json &encoded,
                                   AircraftVulnerabilityProfile *profile) {
    if (profile == nullptr || !encoded.is_object() ||
        encoded.value("schema", "") != "aircraft-vulnerability.v2" ||
        encoded.size() != kAircraftVulnerabilityFieldCount) {
        return false;
    }
    AircraftVulnerabilityProfile candidate;
    try {
#define EF_DECODE_PROFILE_STRING(name) candidate.name = encoded.at(#name).get<std::string>();
        EF_WORLD_STATE_VULNERABILITY_PROFILE_STRING_FIELDS(EF_DECODE_PROFILE_STRING)
#undef EF_DECODE_PROFILE_STRING
#define EF_DECODE_PROFILE_BOOL(name) candidate.name = encoded.at(#name).get<bool>();
        EF_WORLD_STATE_VULNERABILITY_PROFILE_BOOL_FIELDS(EF_DECODE_PROFILE_BOOL)
#undef EF_DECODE_PROFILE_BOOL
#define EF_DECODE_PROFILE_DOUBLE(name)                                                             \
    if (!decode_f64_bits(encoded.at(#name), &candidate.name)) return false;
        EF_WORLD_STATE_VULNERABILITY_PROFILE_DOUBLE_FIELDS(EF_DECODE_PROFILE_DOUBLE)
#undef EF_DECODE_PROFILE_DOUBLE
        const auto &rows = encoded.at("evidence_rows");
        if (!rows.is_array()) {
            return false;
        }
        for (const auto &element : rows) {
            AircraftVulnerabilityEvidenceRow row;
            if (!decode_vulnerability_row(element, &row)) {
                return false;
            }
            candidate.evidence_rows.push_back(std::move(row));
        }
    } catch (const nlohmann::json::exception &) {
        return false;
    }
    *profile = std::move(candidate);
    return true;
}

bool scalar_entity_reference_field(std::string_view field) {
    static const std::set<std::string_view> fields{
        "active_helo_entity_id",
        "assignee_id",
        "assigned_target_id",
        "assigned_target_source_id",
        "attacker_id",
        "embarked_helo_entity_id",
        "engagement_authority_grantor_id",
        "engagement_authority_holder_id",
        "entity_id",
        "entity_ref",
        "element_id",
        "ground_commander_id",
        "issuer_id",
        "lead_aircraft_id",
        "missile_id",
        "msg_recipient",
        "owner_id",
        "partner_entity_id",
        "provenance_entity_id",
        "receiver_id",
        "recovery_base_id",
        "recovery_site_id",
        "reference_entity_id",
        "sender_entity_id",
        "sender_id",
        "source_id",
        "supported_node_id",
        "supporting_node_id",
        "tactical_unit_id",
        "target_id",
        "target_receiver_id",
    };
    return fields.contains(field);
}

bool action_message_arg_is_entity_reference(const nlohmann::json &value) {
    if (!value.is_object() || !value.contains("msg_type") ||
        !value.at("msg_type").is_number_integer()) {
        return false;
    }
    const auto message_type = static_cast<CommMsgType>(value.at("msg_type").get<int>());
    switch (message_type) {
    case CommMsgType::REP_TALLY:
    case CommMsgType::REP_VISUAL:
    case CommMsgType::REP_BLIND:
    case CommMsgType::REP_ENGAGED:
    case CommMsgType::REP_SPLASH:
    case CommMsgType::ReportContact:
        return true;
    default:
        return false;
    }
}

bool vector_entity_reference_field(std::string_view field) {
    return field == "detected_radar_ids" || field == "locking_radar_ids" ||
           field == "missile_launch_source_ids";
}

bool encode_entity_references(nlohmann::json &value, const ecs_world_t *world,
                              const std::unordered_map<std::uint64_t, std::string> &entity_keys,
                              std::string_view field = {},
                              std::string *unresolved_detail = nullptr) {
    const auto encode_scalar = [world, &entity_keys,
                                unresolved_detail](nlohmann::json &candidate, bool require_remap,
                                                   std::string_view reference_field) {
        std::uint64_t raw = 0;
        if (candidate.is_string()) {
            // Flecs emits generation-bearing uint64 ids as decimal strings.
            // They still require logical rebinding after delete/recreate.
            const auto &encoded = candidate.get_ref<const std::string &>();
            const auto [end, error] =
                std::from_chars(encoded.data(), encoded.data() + encoded.size(), raw);
            if (error != std::errc{} || end != encoded.data() + encoded.size()) {
                return false;
            }
        } else if (candidate.is_number_unsigned() || candidate.is_number_integer()) {
            raw = candidate.get<std::uint64_t>();
        } else {
            return true;
        }
        if (raw == 0) {
            return true;
        }
        if (const auto found = entity_keys.find(raw); found != entity_keys.end()) {
            candidate = nlohmann::json{{"$entity", found->second}};
            return true;
        }
        // Combat and sensor memory tracks (e.g. expired decoys, detonated
        // missiles, or destroyed targets) may legitimately retain a recently
        // destructed entity id. Clear expired historical ids to 0 so they
        // cannot alias live target-world entities while still failing closed on
        // live non-SimObject escapes or out-of-range fabricated ids.
        if (entity_transfer::retired_in_range(world, raw)) {
            candidate = std::uint64_t{0};
            return true;
        }
        if (require_remap && unresolved_detail != nullptr && unresolved_detail->empty()) {
            // Name the offending field and raw id.  A fail-closed reference
            // guard is only actionable if it says which owner surface holds
            // the reference that escaped the logical-identity table.
            *unresolved_detail = std::string(reference_field) + "=" + std::to_string(raw);
        }
        return false;
    };
    if (scalar_entity_reference_field(field)) {
        // Every declared entity-bearing scalar must be remapped through the
        // logical-identity table. Preserving an unknown source-local ECS id
        // would let a target resolve it to an unrelated entity (or silently
        // retain a dangling reference), violating generation/logical binding.
        return encode_scalar(value, true, field);
    }
    if (vector_entity_reference_field(field)) {
        if (!value.is_array()) {
            throw std::runtime_error("entity-reference vector is not an array in the ECS snapshot");
        }
        for (auto &element : value) {
            if (!encode_scalar(element, true, field)) {
                return false;
            }
        }
        return true;
    }
    if (value.is_array()) {
        for (auto &element : value) {
            if (!encode_entity_references(element, world, entity_keys, {}, unresolved_detail)) {
                return false;
            }
        }
    } else if (value.is_object()) {
        const bool remap_action_message_arg = action_message_arg_is_entity_reference(value);
        for (auto &[key, element] : value.items()) {
            // ActionCommand.msg_arg is a typed compatibility payload: only
            // target-bearing message kinds carry an ECS entity reference.
            // Status, azimuth, threat and other message kinds retain their
            // numeric argument as a logical scalar.
            if (key == "msg_arg" && !remap_action_message_arg) {
                continue;
            }
            if (key == "msg_arg" && remap_action_message_arg) {
                if (!encode_scalar(element, true, key)) {
                    return false;
                }
                continue;
            }
            if (!encode_entity_references(element, world, entity_keys, key, unresolved_detail)) {
                return false;
            }
        }
    }
    return true;
}

bool decode_entity_references(
    nlohmann::json &value, const std::unordered_map<std::string, std::uint64_t> &target_entities) {
    if (value.is_object() && value.size() == 1 && value.contains("$entity")) {
        if (!value.at("$entity").is_string()) {
            return false;
        }
        const auto found = target_entities.find(value.at("$entity").get_ref<const std::string &>());
        if (found == target_entities.end()) {
            return false;
        }
        value = found->second;
        return true;
    }
    if (value.is_array()) {
        for (auto &element : value) {
            if (!decode_entity_references(element, target_entities)) {
                return false;
            }
        }
    } else if (value.is_object()) {
        for (auto &[key, element] : value.items()) {
            static_cast<void>(key);
            if (!decode_entity_references(element, target_entities)) {
                return false;
            }
        }
    }
    return true;
}

bool decode_rng_state(std::string_view encoded, DecodedRngState *decoded) {
    if (decoded == nullptr) {
        return false;
    }
    std::istringstream input{std::string(encoded)};
    std::string header;
    DecodedRngState candidate;
    if (!std::getline(input, header) || header != "rng.v2" || !(input >> candidate.draw_position) ||
        !(input >> candidate.engine)) {
        return false;
    }
    input >> std::ws;
    if (!input.eof()) {
        return false;
    }
    *decoded = std::move(candidate);
    return true;
}

bool decode_clock_state(std::string_view encoded, DecodedClockState *decoded) {
    if (decoded == nullptr) {
        return false;
    }
    std::istringstream input{std::string(encoded)};
    std::string header;
    DecodedClockState candidate;
    if (!std::getline(input, header) || (header != "clock.v3" && header != "clock.v2") ||
        !(input >> candidate.world_time >> candidate.time_step >> candidate.step_sequence >>
          candidate.barrier_sequence) ||
        !std::isfinite(candidate.world_time) || candidate.world_time < 0.0 ||
        !std::isfinite(candidate.time_step) || candidate.time_step <= 0.0 ||
        candidate.barrier_sequence == 0) {
        return false;
    }
    if (header == "clock.v3") {
        if (!(input >> candidate.frame_count) || candidate.frame_count < 0) {
            return false;
        }
        candidate.has_frame_count = true;
    }
    input >> std::ws;
    if (!input.eof()) {
        return false;
    }
    *decoded = candidate;
    return true;
}

} // namespace

// The world-level identity singleton travels with the entities it numbers:
// draw seeds hash `episode_seed`, and `next_serial` must stay ahead of every
// transferred StableEntitySerial or the next spawn reuses a serial.
static nlohmann::json encode_stable_identity(const StableIdentityState &identity) {
    return {{"next_serial", identity.next_serial}, {"episode_seed", identity.episode_seed}};
}

static bool decode_stable_identity(const nlohmann::json &encoded, StableIdentityState *out) {
    if (out == nullptr || !only_object_keys(encoded, {"next_serial", "episode_seed"}) ||
        !encoded.contains("next_serial") || !encoded.contains("episode_seed") ||
        !encoded["next_serial"].is_number_unsigned() ||
        !encoded["episode_seed"].is_number_unsigned()) {
        return false;
    }
    const auto next_serial = encoded["next_serial"].get<std::uint64_t>();
    if (next_serial == 0) {
        return false;
    }
    *out = StableIdentityState{.next_serial = next_serial,
                               .episode_seed = encoded["episode_seed"].get<std::uint64_t>()};
    return true;
}

// The same episode invariant applies to all admitted profiles in both
// directions. Inert SimObjects need not be keyed. A present serial, however,
// must denote exactly one row and leave the next allocation unambiguous.
static bool identity_covers_serials(const nlohmann::json &document,
                                    const StableIdentityState &identity) {
    if (identity.next_serial == 0) return false;
    std::unordered_set<std::uint64_t> serials;
    for (const auto &result : document.at("results")) {
        const auto components = result.find("components");
        if (components == result.end() || !components->is_object()) return false;
        const auto serial = components->find("StableEntitySerial");
        if (serial == components->end()) {
            if (components->contains("KeyEntity")) return false;
            continue;
        }
        if (!serial->is_object() || serial->size() != 1 || !serial->contains("value") ||
            !serial->at("value").is_number_unsigned())
            return false;
        const auto value = serial->at("value").get<std::uint64_t>();
        if (!identity.in_serial_range(value) || !serials.insert(value).second) return false;
    }
    return true;
}

namespace {
using Profile = runtime::composition_contracts::BuiltinExecutionProfile;

// Only tags whose records remain visible to the SimObject transfer query can
// enter a checkpoint. Check the resolved id, not a particular path spelling.
bool transferable_tag(ecs_world_t *world, ecs_entity_t id) {
    return id != 0 && id != EcsDisabled && id != EcsPrefab && ecs_id_is_tag(world, id);
}

void ensure_world_transfer_admitted(Profile profile, flecs::world &world) {
    if (profile == Profile::DefaultCompatibility) return;
    if (profile != Profile::MechanismReferenceV1)
        throw std::runtime_error("native_state_transfer.unsupported_profile");
    reference_transfer::require_quiescent(world);
}
} // namespace

std::unique_lock<std::recursive_mutex>
NativeWorldStateCodec::acquire_snapshot_operation(SimulationKernel &kernel) {
    auto lock = kernel.acquire_composition_operation();
    kernel.ensure_active("state_transfer_snapshot_operation");
    return lock;
}

std::weak_ptr<const void> NativeWorldStateCodec::snapshot_incarnation(SimulationKernel &kernel) {
    auto lock = kernel.acquire_composition_operation();
    kernel.ensure_active("state_transfer_snapshot_incarnation");
    ensure_world_transfer_admitted(kernel.execution_profile_, kernel.ecs);
    return kernel.native_snapshot_incarnation_;
}

std::string NativeWorldStateCodec::serialize_world(SimulationKernel &kernel) {
    return capture_world(kernel).payload;
}

NativeWorldCapture NativeWorldStateCodec::capture_world(SimulationKernel &kernel) {
    auto lock = kernel.acquire_composition_operation();
    kernel.ensure_active("state_transfer_export_world");
    return capture_world_locked(kernel);
}

NativeExecutionSelection NativeWorldStateCodec::capture_execution(SimulationKernel &kernel) {
    auto lock = acquire_snapshot_operation(kernel);
    if (kernel.exact_stage_trace_frame_active_ || kernel.ecs.is_readonly() ||
        kernel.ecs.is_deferred()) {
        throw std::runtime_error("native_state_transfer.uncommitted_pipeline");
    }
    kernel.require_transfer_population();
    auto topology = kernel.cpu_scheduler_topology_digest(nullptr);
    if (topology != kernel.admitted_scheduler_topology_) {
        throw std::runtime_error("native_state_transfer.scheduler_topology_mismatch");
    }
    return {kernel.resolved_composition_sha256(), kernel.executable_composition_graph_sha256(),
            std::move(topology), kernel.domain_mask(), kernel.pipeline_phase_policy()};
}

NativeWorldTransfer::CaptureIdentity NativeWorldTransfer::identity() const {
    using echelon_forge::kernel::sha256_hex;
    return {step,
            episode_seed,
            sha256_hex(world),
            sha256_hex(rng),
            clock,
            sha256_hex(scenario.settings),
            sha256_hex(scenario.terrain),
            catalog,
            execution,
            events.history};
}

NativeWorldTransfer NativeWorldStateCodec::capture_transfer(SimulationKernel &source,
                                                            std::uint64_t step,
                                                            NativeLocalEntityIndex &index) {
    auto lock = acquire_snapshot_operation(source);
    NativeWorldTransfer transfer{};
    transfer.execution = capture_execution(source);
    auto world = capture_world_locked(source);
    transfer.world = std::move(world.payload);
    transfer.episode_seed = world.episode_seed;
    transfer.step = step;
    // The nonzero barrier sequence is local to this transfer, including step zero.
    transfer.clock = serialize_clock(source, step, step + 1);
    transfer.events = capture_events(source, world.local_ids_by_key);
    transfer.rng = serialize_rng(source);
    transfer.catalog = retained_unit_catalog(source);
    transfer.scenario = capture_scenario(source, transfer.catalog,
                                         runtime::environment::TerrainTransferScope::WorldHistory);
    transfer.captured_ = transfer.identity();
    index = std::move(world.local_ids_by_key);
    return transfer;
}

NativeLocalEntityIndex
NativeWorldStateCodec::restore_transfer(SimulationKernel &receiver,
                                        const NativeWorldTransfer &transfer) {
    auto lock = acquire_snapshot_operation(receiver);
    // A mutable lease can create rows without setting the dirty flag. Use
    // the full owned population, as at the composition rebuild barrier.
    if (receiver.world_state_mutated_ || receiver.ecs.count<SimObject>() != 0 ||
        capture_execution(receiver) != transfer.execution) {
        throw std::invalid_argument("native transfer requires a matching pristine receiver");
    }
    require_event_receiver(receiver, transfer);
    // The selected factory prepares without publishing. A refused Environment
    // closure must not consume the receiver or install an unrelated catalog.
    // Entity decoding below needs the committed factory for immutable handles.
    std::unique_ptr<IUnitFactory::PreparedUnitCatalog> catalog;
    if (transfer.catalog) {
        auto *factory = receiver.unit_factory();
        if (!factory) throw std::invalid_argument("native child catalog requires a unit factory");
        catalog = factory->prepare_unit_catalog(transfer.catalog);
        if (!catalog)
            throw std::runtime_error("native child catalog admission produced no receiver");
    }
    if (!restore_scenario(receiver, transfer.scenario,
                          runtime::environment::TerrainTransferScope::WorldHistory)) {
        throw std::runtime_error("native receiver rejected scenario history");
    }
    if (catalog) catalog->commit();
    NativeLocalEntityIndex restored;
    if (!restore_world_with_index(receiver, bytes(transfer.world), {}, &restored) ||
        !restore_rng(receiver, bytes(transfer.rng)) ||
        !restore_clock(receiver, bytes(transfer.clock))) {
        throw std::runtime_error("native receiver could not restore complete transfer");
    }
    install_events(receiver, *transfer.events.history, restored);
    // Successful reads alone do not qualify a child. Require the actual canonical
    // state, resources and executable composition before publishing any owner.
    NativeLocalEntityIndex index;
    const auto actual = capture_transfer(receiver, transfer.step, index);
    if (actual.episode_seed != transfer.episode_seed ||
        actual.events.identity != transfer.events.identity || actual.catalog != transfer.catalog ||
        actual.world != transfer.world || actual.rng != transfer.rng ||
        actual.clock != transfer.clock || actual.scenario != transfer.scenario ||
        actual.execution != transfer.execution) {
        throw std::runtime_error("native receiver did not reproduce admitted source state");
    }
    return index;
}

NativeWorldCapture NativeWorldStateCodec::capture_world_locked(SimulationKernel &kernel) {
    ensure_world_transfer_admitted(kernel.execution_profile_, kernel.ecs);
    // Healthy dynamic owners retain their future history in supported components.
    // Failed/active callbacks are not a transferable or recoverable checkpoint.
    aero_state::require_quiescent(kernel.ecs);
    flight_dynamics::propulsion::require_quiescent(kernel.ecs);
    force_projection::require_quiescent(kernel.ecs);
    aerodynamics::require_quiescent(kernel.ecs);
    sensor_scan::require_quiescent(kernel.ecs);
    ship_motion::require_quiescent(kernel.ecs);
    submarine_motion::require_quiescent(kernel.ecs);
    // Register transfer reflection lazily so the ordinary simulation path
    // keeps its stable entity-id allocation. State-transfer admission owns
    // this additional Flecs schema surface and is the first path that needs
    // it.
    kernel.ensure_state_transfer_component_reflection();
    // Flecs' table JSON writer on this pinned version emits raw ChildOf pair
    // expressions that are not valid JSON.  Detach mutable hierarchy edges
    // while serializing, then restore them before returning; the transfer ABI
    // carries the validated logical edges in `child_of` below.
    struct DetachedChildOf {
        ecs_entity_t child = 0;
        ecs_entity_t parent = 0;
        std::string original_name;
        bool had_name = false;
    };
    std::vector<DetachedChildOf> detached_child_of;
    std::unordered_map<ecs_entity_t, std::size_t> detached_index_by_child;
    int visible_objects = 0;
    kernel.ecs.query<SimObject>().each([&](flecs::entity entity, const SimObject &) {
        ++visible_objects;
        const ecs_entity_t parent = ecs_get_target(kernel.ecs.c_ptr(), entity.id(), EcsChildOf, 0);
        if (parent != 0) {
            const char *existing_name = ecs_get_name(kernel.ecs.c_ptr(), entity.id());
            const bool had_name = existing_name != nullptr && *existing_name != '\0';
            detached_index_by_child.emplace(entity.id(), detached_child_of.size());
            detached_child_of.push_back(DetachedChildOf{
                .child = entity.id(),
                .parent = parent,
                .original_name = had_name ? std::string(existing_name) : std::string{},
                .had_name = had_name,
            });
        }
    });
    // A normal query excludes Disabled and Prefab tables. The Flecs id count
    // includes those owned rows. Reject before detaching any ChildOf edge:
    // comparing two exports with the same omission cannot prove completeness.
    if (visible_objects != kernel.ecs.count<SimObject>()) {
        throw std::runtime_error("native_state_transfer.hidden_sim_object");
    }
    // Query callbacks execute with table storage locked. Apply the temporary
    // relation changes only after enumeration has completed. Assign a unique
    // temporary name before moving named children into the root scope so
    // identically-named children under distinct parents (for example station
    // munitions across multiple identical aircraft) cannot collide in Flecs'
    // root name index.
    for (const auto &entry : detached_child_of) {
        if (entry.had_name) {
            const std::string temp_name =
                "__ef_detach_" + std::to_string(static_cast<std::uint64_t>(entry.child));
            ecs_set_name(kernel.ecs.c_ptr(), entry.child, temp_name.c_str());
        }
        ecs_remove_id(kernel.ecs.c_ptr(), entry.child, ecs_pair(EcsChildOf, entry.parent));
    }
    const auto restore_detached_child_of = [&]() {
        for (const auto &entry : detached_child_of) {
            if (ecs_is_alive(kernel.ecs.c_ptr(), entry.child) &&
                ecs_is_alive(kernel.ecs.c_ptr(), entry.parent)) {
                ecs_add_id(kernel.ecs.c_ptr(), entry.child, ecs_pair(EcsChildOf, entry.parent));
            }
        }
        for (const auto &entry : detached_child_of) {
            if (entry.had_name && ecs_is_alive(kernel.ecs.c_ptr(), entry.child)) {
                ecs_set_name(kernel.ecs.c_ptr(), entry.child, entry.original_name.c_str());
            }
        }
    };
    ecs_query_desc_t query_descriptor{};
    query_descriptor.terms[0].id = kernel.ecs.id<SimObject>();
    ecs_query_t *query = ecs_query_init(kernel.ecs.c_ptr(), &query_descriptor);
    if (query == nullptr) {
        restore_detached_child_of();
        throw std::runtime_error("Flecs SimObject query creation failed");
    }
    ecs_iter_t iterator = ecs_query_iter(kernel.ecs.c_ptr(), query);
    ecs_iter_to_json_desc_t descriptor{};
    descriptor.serialize_entity_ids = true;
    descriptor.serialize_values = true;
    descriptor.serialize_table = true;
    char *json = ecs_iter_to_json(&iterator, &descriptor);
    ecs_query_fini(query);
    restore_detached_child_of();
    if (json == nullptr) {
        throw std::runtime_error("Flecs world serialization failed");
    }
    std::string output(json);
    ecs_os_free(json);
    auto document = nlohmann::json::parse(output);
    std::vector<std::string> unreflected_components;
    NativeWorldCapture capture;
    if (!document.contains("results") || !document.at("results").is_array()) {
        throw std::runtime_error("Flecs SimObject snapshot has no entity rows");
    }
    {
        auto &results = document.at("results");
        if (results.size() != static_cast<std::size_t>(visible_objects)) {
            throw std::runtime_error("native_state_transfer.incomplete_sim_object_export");
        }
        std::unordered_map<std::uint64_t, std::string> entity_keys;
        entity_keys.reserve(results.size());
        nlohmann::json child_of = nlohmann::json::array();
        struct RawEntityEntry {
            std::uint64_t local_entity_id = 0;
            std::string base_name;
            std::uint64_t parent_id = 0;
        };
        std::vector<RawEntityEntry> raw_entries;
        raw_entries.reserve(results.size());
        std::unordered_map<std::uint64_t, std::size_t> raw_index_by_id;
        raw_index_by_id.reserve(results.size());
        std::unordered_map<std::string, std::size_t> base_name_counts;
        base_name_counts.reserve(results.size());
        for (auto &result : results) {
            // Flecs JSON emits the entity index, not its generation. Resolve
            // the live generation before querying components/relations or
            // matching native references after a compensated delete/recreate.
            const std::uint64_t local_entity_id =
                ecs_get_alive(kernel.ecs.c_ptr(), result.value("id", std::uint64_t{0}));
            if (local_entity_id == 0) {
                throw std::runtime_error("Flecs SimObject snapshot has no stable identity seed");
            }
            std::string local_name = result.value("name", "");
            std::uint64_t parent_id = 0;
            if (const auto detached_it = detached_index_by_child.find(local_entity_id);
                detached_it != detached_index_by_child.end()) {
                const auto &detached = detached_child_of[detached_it->second];
                local_name = detached.had_name ? detached.original_name : std::string{};
                parent_id = detached.parent;
            }
            if (local_name.empty() || local_name.starts_with('#')) {
                local_name = "p4b-simobject-" + std::to_string(local_entity_id);
            }
            if (!raw_index_by_id.emplace(local_entity_id, raw_entries.size()).second) {
                throw std::runtime_error("Flecs SimObject snapshot contains a duplicate entity id");
            }
            ++base_name_counts[local_name];
            raw_entries.push_back(RawEntityEntry{
                .local_entity_id = local_entity_id,
                .base_name = std::move(local_name),
                .parent_id = parent_id,
            });
        }
        std::unordered_set<std::uint64_t> visiting_ids;
        std::function<std::string(std::uint64_t)> resolve_logical_name =
            [&](std::uint64_t id) -> std::string {
            if (const auto found = entity_keys.find(id); found != entity_keys.end()) {
                return found->second;
            }
            if (!visiting_ids.insert(id).second) {
                throw std::runtime_error("ECS snapshot contains cyclic ChildOf hierarchy");
            }
            const auto idx_it = raw_index_by_id.find(id);
            if (idx_it == raw_index_by_id.end()) {
                throw std::runtime_error("ECS snapshot ChildOf parent is outside transfer closure");
            }
            const auto &entry = raw_entries[idx_it->second];
            std::string logical_name = entry.base_name;
            if (base_name_counts[entry.base_name] > 1 && entry.parent_id != 0) {
                logical_name = resolve_logical_name(entry.parent_id) + "::" + entry.base_name;
            }
            visiting_ids.erase(id);
            entity_keys.emplace(id, logical_name);
            return logical_name;
        };
        capture.local_ids_by_key.reserve(results.size());
        for (std::size_t idx = 0; idx < results.size(); ++idx) {
            auto &result = results[idx];
            const std::uint64_t local_entity_id = raw_entries[idx].local_entity_id;
            std::string logical_name = resolve_logical_name(local_entity_id);
            if (!capture.local_ids_by_key.emplace(logical_name, local_entity_id).second) {
                throw std::runtime_error(
                    "Flecs SimObject snapshot contains a duplicate entity name");
            }
            result["id"] = local_entity_id;
            result["name"] = std::move(logical_name);
        }
        // Flecs includes relation pairs in table serialization.  Keep the
        // transfer format strict and explicit by carrying only ChildOf edges
        // between transferred SimObjects in a dedicated logical-identity map;
        // non-hierarchical pairs remain unsupported rather than being silently
        // dropped.
        for (auto &result : results) {
            const auto local_entity_id = result.at("id").get<std::uint64_t>();
            const auto parent_id =
                ecs_get_target(kernel.ecs.c_ptr(), local_entity_id, EcsChildOf, 0);
            const ecs_type_t *type = ecs_get_type(kernel.ecs.c_ptr(), local_entity_id);
            for (int32_t index = 0; type != nullptr && index < type->count; ++index) {
                const ecs_id_t id = type->array[index];
                if (ecs_id_is_pair(id) && ECS_PAIR_FIRST(id) != EcsChildOf &&
                    id != ecs_pair(ecs_id(EcsIdentifier), EcsName)) {
                    throw std::runtime_error(
                        "ECS snapshot contains an unsupported non-hierarchical pair");
                }
            }
            if (parent_id != 0) {
                const auto parent = entity_keys.find(parent_id);
                if (parent == entity_keys.end()) {
                    throw std::runtime_error(
                        "ECS snapshot ChildOf parent is outside transfer closure");
                }
                child_of.push_back({{"child", result.at("name")}, {"parent", parent->second}});
            }
            if (result.contains("pairs") && result.at("pairs").is_array() &&
                !result.at("pairs").empty() && parent_id == 0) {
                const std::string entity_label = std::to_string(local_entity_id);
                throw std::runtime_error("ECS snapshot contains an unsupported pair on " +
                                         entity_label + ": " + result.at("pairs").dump());
            }
            // Restore applies the validated logical relation after all entity
            // components exist, so Flecs pair spellings never become part of
            // the public snapshot ABI.
            result.erase("pairs");
        }
        for (auto &result : results) {
            if (!result.contains("components") || !result.at("components").is_object()) {
                throw std::runtime_error("Flecs SimObject snapshot is missing its component map");
            }
            std::vector<std::string> derived_identity_components;
            const std::uint64_t local_entity_id = result.at("id").get<std::uint64_t>();
            for (auto &[component_name, component_value] : result.at("components").items()) {
                if (component_name == "(Identifier,Name)" ||
                    component_name == "(flecs.core.Identifier,flecs.core.Name)") {
                    derived_identity_components.push_back(component_name);
                    continue;
                }
                if (component_name == "Missile" && component_value.is_null()) {
                    const auto *missile = kernel.ecs.entity(local_entity_id).get<Missile>();
                    if (missile == nullptr) {
                        throw std::runtime_error(
                            "Flecs Missile component disappeared during snapshot");
                    }
                    component_value = encode_missile(*missile, kernel.unit_factory());
                    continue;
                }
                if (component_name == "SystemHealth" && component_value.is_null()) {
                    const auto *health = kernel.ecs.entity(local_entity_id).get<SystemHealth>();
                    if (health == nullptr) {
                        throw std::runtime_error(
                            "Flecs SystemHealth component disappeared during snapshot");
                    }
                    component_value = encode_system_health(*health);
                    continue;
                }
                if (component_name == "ComponentDamageState" && component_value.is_null()) {
                    const auto *damage =
                        kernel.ecs.entity(local_entity_id).get<ComponentDamageState>();
                    if (damage == nullptr) {
                        throw std::runtime_error(
                            "Flecs ComponentDamageState disappeared during snapshot");
                    }
                    component_value = encode_component_damage(*damage);
                    continue;
                }
                if (component_name == "HitboxConfig" && component_value.is_null()) {
                    const auto *config = kernel.ecs.entity(local_entity_id).get<HitboxConfig>();
                    if (config == nullptr) {
                        throw std::runtime_error("Flecs HitboxConfig disappeared during snapshot");
                    }
                    component_value = encode_hitbox_config(*config);
                    continue;
                }
                if (component_name == "HitboxConfigRef" && component_value.is_null()) {
                    const auto *ref = kernel.ecs.entity(local_entity_id).get<HitboxConfigRef>();
                    if (ref == nullptr || !ref->config) {
                        throw std::runtime_error(
                            "Flecs HitboxConfigRef missing target config during snapshot");
                    }
                    const IUnitFactory *factory = kernel.unit_factory();
                    if (!ref->catalog_unit_name.empty() && factory != nullptr &&
                        factory->resolve_catalog_hitbox_config(ref->catalog_unit_name).get() ==
                            ref->config.get()) {
                        component_value = {
                            {"schema", "catalog-ref.v1"},
                            {"unit_name", ref->catalog_unit_name},
                            {"content_sha256", hitbox_config_content_sha256(*ref->config)}};
                    } else {
                        component_value = {{"schema", "inline-override.v1"},
                                           {"payload", encode_hitbox_config(*ref->config)}};
                    }
                    continue;
                }
                if (component_name == "AircraftVulnerabilityProfile" && component_value.is_null()) {
                    const auto *profile =
                        kernel.ecs.entity(local_entity_id).get<AircraftVulnerabilityProfile>();
                    if (profile == nullptr) {
                        throw std::runtime_error(
                            "Flecs AircraftVulnerabilityProfile disappeared during snapshot");
                    }
                    component_value = encode_aircraft_vulnerability(*profile);
                    continue;
                }
                if (component_name == "AircraftVulnerabilityProfileRef" &&
                    component_value.is_null()) {
                    const auto *ref =
                        kernel.ecs.entity(local_entity_id).get<AircraftVulnerabilityProfileRef>();
                    if (ref == nullptr || !ref->profile) {
                        throw std::runtime_error(
                            "Flecs AircraftVulnerabilityProfileRef missing target profile during "
                            "snapshot");
                    }
                    const IUnitFactory *factory = kernel.unit_factory();
                    if (!ref->catalog_unit_name.empty() && factory != nullptr &&
                        factory->resolve_catalog_aircraft_vulnerability(ref->catalog_unit_name)
                                .get() == ref->profile.get()) {
                        component_value = {
                            {"schema", "catalog-ref.v1"},
                            {"unit_name", ref->catalog_unit_name},
                            {"content_sha256",
                             echelon_forge::kernel::sha256_hex(
                                 encode_aircraft_vulnerability(*ref->profile).dump())}};
                    } else {
                        component_value = {
                            {"schema", "inline-override.v1"},
                            {"payload", encode_aircraft_vulnerability(*ref->profile)}};
                    }
                    continue;
                }
            }
            for (const auto &component_name : derived_identity_components) {
                result.at("components").erase(component_name);
            }
            std::string unresolved_detail;
            if (!encode_entity_references(result.at("components"), kernel.ecs.c_ptr(), entity_keys,
                                          {}, &unresolved_detail)) {
                throw std::runtime_error("ECS snapshot contains an unresolved entity reference (" +
                                         unresolved_detail + ") on entity '" +
                                         result.value("name", "") + "'");
            }
        }
        if (kernel.execution_profile_ == Profile::MechanismReferenceV1) {
            reference_transfer::capture(kernel.ecs, kernel.time_step, document);
        }
        for (auto &result : results) {
            for (const auto &[key, value] : result.at("components").items()) {
                if (value.is_null()) unreflected_components.push_back(key);
            }
            result.erase("id");
        }
        std::sort(results.begin(), results.end(), [](const auto &lhs, const auto &rhs) {
            const std::string lhs_name = lhs.value("name", "");
            const std::string rhs_name = rhs.value("name", "");
            if (lhs_name != rhs_name) {
                return lhs_name < rhs_name;
            }
            return lhs.dump() < rhs.dump();
        });
        std::sort(child_of.begin(), child_of.end(), [](const auto &lhs, const auto &rhs) {
            if (lhs.at("parent") != rhs.at("parent")) {
                return lhs.at("parent") < rhs.at("parent");
            }
            return lhs.at("child") < rhs.at("child");
        });
        document["child_of"] = std::move(child_of);
    }
    if (!unreflected_components.empty()) {
        std::sort(unreflected_components.begin(), unreflected_components.end());
        unreflected_components.erase(
            std::unique(unreflected_components.begin(), unreflected_components.end()),
            unreflected_components.end());
        std::ostringstream detail;
        detail << "Flecs components are not reflected for durable state transfer:";
        for (const auto &component : unreflected_components) {
            detail << ' ' << component;
        }
        throw std::runtime_error(detail.str());
    }
    const auto *identity = kernel.ecs.get<StableIdentityState>();
    if (identity == nullptr) {
        throw std::runtime_error("ECS snapshot requires the StableIdentityState singleton");
    }
    if (!identity_covers_serials(document, *identity))
        throw std::runtime_error("native_state_transfer.invalid_stable_identity");
    document["identity"] = encode_stable_identity(*identity);
    capture.episode_seed = identity->episode_seed;
    capture.payload = document.dump();
    return capture;
}

static bool decode_hitbox_config_ref(const nlohmann::json &decoded_value,
                                     const IUnitFactory *unit_factory, HitboxConfigRef *out) {
    if (!decoded_value.is_object() || out == nullptr) {
        return false;
    }
    if (decoded_value.contains("schema")) {
        if (!decoded_value.at("schema").is_string()) {
            return false;
        }
        const std::string &schema = decoded_value.at("schema").get_ref<const std::string &>();
        if (schema == "catalog-ref.v1") {
            if (decoded_value.size() != 3 || !decoded_value.contains("unit_name") ||
                !decoded_value.at("unit_name").is_string() ||
                !decoded_value.contains("content_sha256") ||
                !decoded_value.at("content_sha256").is_string() || unit_factory == nullptr) {
                return false;
            }
            const std::string &unit_name =
                decoded_value.at("unit_name").get_ref<const std::string &>();
            const std::string &expected_sha256 =
                decoded_value.at("content_sha256").get_ref<const std::string &>();
            if (!runtime::platform_capabilities::is_sha256_hex(expected_sha256)) {
                return false;
            }
            auto shared = unit_factory->resolve_catalog_hitbox_config(unit_name);
            if (!shared || hitbox_config_content_sha256(*shared) != expected_sha256) {
                return false;
            }
            *out = HitboxConfigRef{unit_name, std::move(shared)};
            return true;
        }
        if (schema == "inline-override.v1") {
            if (decoded_value.size() != 2 || !decoded_value.contains("payload")) {
                return false;
            }
            HitboxConfig config;
            if (!decode_hitbox_config(decoded_value.at("payload"), &config)) {
                return false;
            }
            *out = HitboxConfigRef{{}, std::make_shared<const HitboxConfig>(std::move(config))};
            return true;
        }
        return false;
    }
    return false;
}

static bool decode_aircraft_vulnerability_ref(const nlohmann::json &decoded_value,
                                              const IUnitFactory *unit_factory,
                                              AircraftVulnerabilityProfileRef *out) {
    if (!decoded_value.is_object() || out == nullptr) {
        return false;
    }
    if (decoded_value.contains("schema")) {
        if (!decoded_value.at("schema").is_string()) {
            return false;
        }
        const std::string &schema = decoded_value.at("schema").get_ref<const std::string &>();
        if (schema == "catalog-ref.v1") {
            if (decoded_value.size() != 3 || !decoded_value.contains("unit_name") ||
                !decoded_value.at("unit_name").is_string() ||
                !decoded_value.contains("content_sha256") ||
                !decoded_value.at("content_sha256").is_string() || unit_factory == nullptr) {
                return false;
            }
            const std::string &unit_name =
                decoded_value.at("unit_name").get_ref<const std::string &>();
            const std::string &expected_sha256 =
                decoded_value.at("content_sha256").get_ref<const std::string &>();
            if (!runtime::platform_capabilities::is_sha256_hex(expected_sha256)) {
                return false;
            }
            auto shared = unit_factory->resolve_catalog_aircraft_vulnerability(unit_name);
            if (!shared || echelon_forge::kernel::sha256_hex(
                               encode_aircraft_vulnerability(*shared).dump()) != expected_sha256) {
                return false;
            }
            *out = AircraftVulnerabilityProfileRef{unit_name, std::move(shared)};
            return true;
        }
        if (schema == "inline-override.v1") {
            if (decoded_value.size() != 2 || !decoded_value.contains("payload")) {
                return false;
            }
            AircraftVulnerabilityProfile profile;
            if (!decode_aircraft_vulnerability(decoded_value.at("payload"), &profile)) {
                return false;
            }
            *out = AircraftVulnerabilityProfileRef{
                {}, std::make_shared<const AircraftVulnerabilityProfile>(std::move(profile))};
            return true;
        }
        return false;
    }
    return false;
}

static bool validate_component_payload(ecs_world_t *world, const IUnitFactory *unit_factory,
                                       std::string_view component_name,
                                       const nlohmann::json &decoded_value) {
    if (world == nullptr) {
        return false;
    }
    if (component_name == "Missile") {
        Missile value{};
        return decode_missile(decoded_value, unit_factory, &value);
    }
    if (component_name == "SystemHealth") {
        SystemHealth value;
        return decode_system_health(decoded_value, &value);
    }
    if (component_name == "ComponentDamageState") {
        ComponentDamageState value;
        return decode_component_damage(decoded_value, &value);
    }
    if (component_name == "HitboxConfig") {
        HitboxConfig value;
        return decode_hitbox_config(decoded_value, &value);
    }
    if (component_name == "HitboxConfigRef") {
        HitboxConfigRef value;
        return decode_hitbox_config_ref(decoded_value, unit_factory, &value);
    }
    if (component_name == "AircraftVulnerabilityProfile") {
        AircraftVulnerabilityProfile value;
        return decode_aircraft_vulnerability(decoded_value, &value);
    }
    if (component_name == "AircraftVulnerabilityProfileRef") {
        AircraftVulnerabilityProfileRef value;
        return decode_aircraft_vulnerability_ref(decoded_value, unit_factory, &value);
    }
    const std::string name(component_name);
    const ecs_entity_t component_id = ecs_lookup(world, name.c_str());
    const ecs_type_info_t *type_info =
        component_id == 0 ? nullptr : ecs_get_type_info(world, component_id);
    if (type_info == nullptr || type_info->size == 0 || decoded_value.is_null()) {
        return false;
    }
    void *candidate = ecs_value_new(world, component_id);
    if (candidate == nullptr) {
        return false;
    }
    ecs_from_json_desc_t descriptor{};
    descriptor.strict = true;
    const std::string value_json = decoded_value.dump();
    const char *end =
        ecs_ptr_from_json(world, component_id, candidate, value_json.c_str(), &descriptor);
    bool valid = end != nullptr;
    if (valid) {
        while (*end != '\0' && std::isspace(static_cast<unsigned char>(*end))) {
            ++end;
        }
        valid = *end == '\0';
    }
    if (ecs_value_free(world, component_id, candidate) != 0) {
        valid = false;
    }
    return valid;
}

bool NativeWorldStateCodec::restore_world(SimulationKernel &kernel,
                                          const std::vector<std::uint8_t> &payload) {
    return restore_world(kernel, payload, WorldRestoreOptions{});
}

bool NativeWorldStateCodec::restore_world(SimulationKernel &kernel,
                                          const std::vector<std::uint8_t> &payload,
                                          WorldRestoreOptions options) {
    return restore_world_with_index(kernel, payload, options, nullptr);
}

bool NativeWorldStateCodec::restore_world_with_index(SimulationKernel &kernel,
                                                     const std::vector<std::uint8_t> &payload,
                                                     WorldRestoreOptions options,
                                                     NativeLocalEntityIndex *restored_index) {
    // Validate and stage the complete document before mutating the live ECS.
    // Pre-image serialization is opt-in (WorldRestoreOptions::capture_rollback_preimage)
    // and deferred until after read-only validation succeeds, avoiding 2x happy-path
    // serialization overhead (#428).
    static thread_local bool rollback_in_progress = false;
    const bool rollback_enabled = options.capture_rollback_preimage && !rollback_in_progress;
    std::vector<std::uint8_t> before_payload;
    bool captured_preimage = false;
    auto lock = kernel.acquire_composition_operation();
    kernel.ensure_active("state_transfer_restore_world");
    ensure_world_transfer_admitted(kernel.execution_profile_, kernel.ecs);
    const bool reference = kernel.execution_profile_ == Profile::MechanismReferenceV1;
    aero_state::require_quiescent(kernel.ecs);
    flight_dynamics::propulsion::require_quiescent(kernel.ecs);
    force_projection::require_quiescent(kernel.ecs);
    aerodynamics::require_quiescent(kernel.ecs);
    sensor_scan::require_quiescent(kernel.ecs);
    ship_motion::require_quiescent(kernel.ecs);
    submarine_motion::require_quiescent(kernel.ecs);
    const bool restored = [&]() {
        const std::string json = text(payload);
        nlohmann::json document;
        try {
            document = nlohmann::json::parse(json);
        } catch (const nlohmann::json::exception &) {
            return false;
        }
        if (!only_object_keys(document, {"results", "child_of", "identity", "reference_physics"}) ||
            document.contains("reference_physics") != reference || !document.contains("results") ||
            !document.at("results").is_array() || !document.contains("child_of") ||
            !document.at("child_of").is_array()) {
            return false;
        }
        StableIdentityState restored_identity{};
        if (!document.contains("identity") ||
            !decode_stable_identity(document.at("identity"), &restored_identity) ||
            !identity_covers_serials(document, restored_identity)) {
            return false;
        }
        if (!legacy_snapshot_migrator::normalize_legacy_ecs_sensors(document)) return false;
        // Current producer bytes must contain the complete additive contract.
        // Missing N-1 members are materialized only by explicit generation admission.
        for (const auto &result : document.at("results")) {
            if (!result.is_object() || !result.contains("components") ||
                !result["components"].is_object())
                return false;
            const auto &components = result["components"];
            const auto valid_stance = [](const nlohmann::json &ground) {
                return ground.is_object() && ground.contains("stance") &&
                       ground["stance"].is_number_integer() &&
                       ground["stance"].get<std::int64_t>() >= 0 &&
                       ground["stance"].get<std::int64_t>() <= 2;
            };
            if (components.contains("MissionCommandGround") &&
                !valid_stance(components["MissionCommandGround"]))
                return false;
            if (components.contains("MissionCommand") &&
                (!components["MissionCommand"].is_object() ||
                 !components["MissionCommand"].contains("ground") ||
                 !valid_stance(components["MissionCommand"]["ground"])))
                return false;
            if (!components.contains("AeroTuning")) continue;
            const auto &tuning = components["AeroTuning"];
            for (const char *name : {"flap_lift_coefficient_per_full_deflection",
                                     "stores_drag_coefficient_per_drag_index",
                                     "landing_gear_drag_coefficient_per_extension",
                                     "speedbrake_drag_coefficient_per_full_extension",
                                     "flaps_drag_coefficient_per_full_deflection"}) {
                if (!tuning.is_object() || !tuning.contains(name)) return false;
            }
        }
        std::unordered_map<std::string, std::uint64_t> logical_entities;
        logical_entities.reserve(document.at("results").size());
        std::uint64_t next_logical_slot = 1;
        for (const auto &result : document.at("results")) {
            if (!only_object_keys(result,
                                  {"name", "tags", "pairs", "components", "reference_physics"}) ||
                (!reference && result.contains("reference_physics")) || !result.contains("name") ||
                !result.at("name").is_string() ||
                result.at("name").get_ref<const std::string &>().empty() ||
                !result.contains("components") || !result.at("components").is_object() ||
                !result.contains("tags") || !result.at("tags").is_array() ||
                (result.contains("pairs") &&
                 (!result.at("pairs").is_array() || !result.at("pairs").empty()))) {
                return false;
            }
            const bool sim_object_tagged =
                std::any_of(result.at("tags").begin(), result.at("tags").end(),
                            [](const auto &tag) { return tag.is_string() && tag == "SimObject"; });
            if (!sim_object_tagged) {
                return false;
            }
            if (!logical_entities
                     .emplace(result.at("name").get_ref<const std::string &>(), next_logical_slot++)
                     .second) {
                return false;
            }
            // Restoring the transferred SimObject set must not silently reuse or
            // mutate a static/database entity that merely shares a logical name.
            // Such an entity is outside the snapshot pre-image and therefore
            // cannot be compensated by the rollback serializer.
            const auto existing =
                kernel.ecs.lookup(result.at("name").get_ref<const std::string &>().c_str());
            if (existing != 0 && !kernel.ecs.entity(existing).has<SimObject>()) {
                return false;
            }
        }
        std::unordered_map<std::string, std::string> child_parents;
        if (document.contains("child_of")) {
            for (const auto &relation : document.at("child_of")) {
                if (!only_object_keys(relation, {"child", "parent"}) ||
                    !relation.contains("child") || !relation.contains("parent") ||
                    !relation.at("child").is_string() || !relation.at("parent").is_string() ||
                    !logical_entities.contains(relation.at("child").get<std::string>()) ||
                    !logical_entities.contains(relation.at("parent").get<std::string>())) {
                    return false;
                }
                const auto child = relation.at("child").get<std::string>();
                const auto parent = relation.at("parent").get<std::string>();
                if (child == parent || !child_parents.emplace(child, parent).second) {
                    return false;
                }
            }
            for (const auto &[start, unused] : child_parents) {
                static_cast<void>(unused);
                std::set<std::string> seen;
                std::string current = start;
                for (;;) {
                    const auto found = child_parents.find(current);
                    if (found == child_parents.end()) {
                        break;
                    }
                    if (!seen.insert(current).second) {
                        return false;
                    }
                    current = found->second;
                }
            }
        }
        std::optional<reference_transfer::Publication> publication;
        if (reference) {
            try {
                publication = reference_transfer::stage(document);
            } catch (const std::exception &) {
                return false;
            }
        }
        for (const auto &result : document.at("results")) {
            if (result.contains("tags")) {
                for (const auto &tag : result.at("tags")) {
                    if (!tag.is_string()) {
                        return false;
                    }
                    const ecs_entity_t tag_id =
                        ecs_lookup(kernel.ecs.c_ptr(), tag.get_ref<const std::string &>().c_str());
                    if (!transferable_tag(kernel.ecs.c_ptr(), tag_id)) {
                        return false;
                    }
                }
            }
            for (const auto &[component_name, component_value] : result.at("components").items()) {
                auto decoded_value = component_value;
                if (!decode_entity_references(decoded_value, logical_entities) ||
                    !validate_component_payload(kernel.ecs.c_ptr(), kernel.unit_factory(),
                                                component_name, decoded_value)) {
                    return false;
                }
            }
        }
        if (rollback_enabled) {
            try {
                before_payload = bytes(capture_world_locked(kernel).payload);
                captured_preimage = true;
            } catch (...) {
                return false;
            }
        }
        // All read-only preflight succeeded. Even a byte-identical world
        // restore replaces the owner incarnation. A partial failed transfer
        // cannot keep advertising an earlier identity.
        kernel.native_snapshot_incarnation_ =
            std::make_shared<const std::uint64_t>(next_native_runtime_lifecycle_generation());
        kernel.child_of_partition_cache_.clear();
        kernel.station_relation_cache_.clear();
        kernel.station_relation_writers_.clear();
        kernel.ecs.delete_with<SimObject>();
        std::vector<flecs::entity> entities;
        entities.reserve(document.at("results").size());
        std::unordered_map<std::string, std::uint64_t> target_entities;
        target_entities.reserve(document.at("results").size());
        for (auto &result : document.at("results")) {
            if (!result.contains("name") || !result.at("name").is_string() ||
                result.at("name").get_ref<const std::string &>().empty()) {
                return false;
            }
            const auto &name = result.at("name").get_ref<const std::string &>();
            auto entity = kernel.ecs.entity();
            ecs_set_name(kernel.ecs.c_ptr(), entity.id(), name.c_str());
            if (!target_entities.emplace(name, entity.id()).second) {
                return false;
            }
            entities.push_back(entity);
        }
        ecs_from_json_desc_t descriptor{};
        descriptor.strict = true;
        for (std::size_t index = 0; index < entities.size(); ++index) {
            const auto &result = document.at("results").at(index);
            const auto entity = entities[index];
            if (result.contains("tags")) {
                if (!result.at("tags").is_array()) {
                    return false;
                }
                for (const auto &tag : result.at("tags")) {
                    if (!tag.is_string()) {
                        return false;
                    }
                    const ecs_entity_t tag_id =
                        ecs_lookup(kernel.ecs.c_ptr(), tag.get_ref<const std::string &>().c_str());
                    if (!transferable_tag(kernel.ecs.c_ptr(), tag_id)) {
                        return false;
                    }
                    ecs_add_id(kernel.ecs.c_ptr(), entity.id(), tag_id);
                }
            }
            if (!result.contains("components") || !result.at("components").is_object()) {
                return false;
            }
            for (const auto &[component_name, component_value] : result.at("components").items()) {
                auto decoded_value = component_value;
                if (!decode_entity_references(decoded_value, target_entities)) {
                    return false;
                }
                if (component_name == "Missile") {
                    Missile missile{};
                    if (!decode_missile(decoded_value, kernel.unit_factory(), &missile)) {
                        return false;
                    }
                    entity.set<Missile>(missile);
                    continue;
                }
                if (component_name == "SystemHealth") {
                    SystemHealth health;
                    if (!decode_system_health(decoded_value, &health)) {
                        return false;
                    }
                    entity.set<SystemHealth>(health);
                    continue;
                }
                if (component_name == "ComponentDamageState") {
                    ComponentDamageState damage;
                    if (!decode_component_damage(decoded_value, &damage)) {
                        return false;
                    }
                    entity.set<ComponentDamageState>(damage);
                    continue;
                }
                if (component_name == "HitboxConfig") {
                    HitboxConfig config;
                    if (!decode_hitbox_config(decoded_value, &config)) {
                        return false;
                    }
                    entity.set<HitboxConfig>(config);
                    continue;
                }
                if (component_name == "HitboxConfigRef") {
                    HitboxConfigRef ref;
                    if (!decode_hitbox_config_ref(decoded_value, kernel.unit_factory(), &ref)) {
                        return false;
                    }
                    entity.set<HitboxConfigRef>(std::move(ref));
                    continue;
                }
                if (component_name == "AircraftVulnerabilityProfile") {
                    AircraftVulnerabilityProfile profile;
                    if (!decode_aircraft_vulnerability(decoded_value, &profile)) {
                        return false;
                    }
                    entity.set<AircraftVulnerabilityProfile>(profile);
                    continue;
                }
                if (component_name == "AircraftVulnerabilityProfileRef") {
                    AircraftVulnerabilityProfileRef ref;
                    if (!decode_aircraft_vulnerability_ref(decoded_value, kernel.unit_factory(),
                                                           &ref)) {
                        return false;
                    }
                    entity.set<AircraftVulnerabilityProfileRef>(std::move(ref));
                    continue;
                }
                const ecs_entity_t component_id =
                    ecs_lookup(kernel.ecs.c_ptr(), component_name.c_str());
                const ecs_type_info_t *type_info =
                    component_id == 0 ? nullptr
                                      : ecs_get_type_info(kernel.ecs.c_ptr(), component_id);
                if (type_info == nullptr || type_info->size == 0 || component_value.is_null()) {
                    return false;
                }
                void *destination = ecs_ensure_id(kernel.ecs.c_ptr(), entity.id(), component_id);
                if (destination == nullptr) {
                    return false;
                }
                // Flecs' JSON expression reader interprets exponent notation such
                // as 1e-6 as an arithmetic expression on this supported version.
                // Expand floating-point values to exact fixed notation before the
                // strict decode so source values remain bit-representable.
                const std::string value_json = decoded_value.dump();
                const char *end = ecs_ptr_from_json(kernel.ecs.c_ptr(), component_id, destination,
                                                    value_json.c_str(), &descriptor);
                if (end == nullptr) {
                    return false;
                }
                while (*end != '\0' && std::isspace(static_cast<unsigned char>(*end))) {
                    ++end;
                }
                if (*end != '\0') {
                    return false;
                }
                ecs_modified_id(kernel.ecs.c_ptr(), entity.id(), component_id);
            }
        }
        if (document.contains("child_of")) {
            std::vector<std::pair<flecs::entity, std::string>> scoped_local_names;
            for (const auto &relation : document.at("child_of")) {
                const auto child_key = relation.at("child").get<std::string>();
                const auto parent_key = relation.at("parent").get<std::string>();
                const auto child = entities.at(logical_entities.at(child_key) - 1);
                const auto parent = entities.at(logical_entities.at(parent_key) - 1);
                child.child_of(parent);
                const std::string prefix = parent_key + "::";
                if (child_key.starts_with(prefix) && child_key.size() > prefix.size()) {
                    scoped_local_names.emplace_back(child, child_key.substr(prefix.size()));
                }
            }
            for (const auto &[child, local_name] : scoped_local_names) {
                ecs_set_name(kernel.ecs.c_ptr(), child.id(), local_name.c_str());
            }
        }
        if (publication) {
            // Reference publication and its clock form one restore unit. A
            // standalone world import must never expose a rewound time with
            // an advanced publication or silently reset the high-water mark.
            ef_flecs_restore_clock(kernel.ecs.c_ptr(), publication->last_time_s.value_or(0),
                                   publication->frame_count);
            kernel.time_step = publication->time_step;
            reference_transfer::install(kernel.ecs, entities, std::move(*publication));
        }
        kernel.ecs.set<StableIdentityState>(restored_identity);
        if (restored_index) *restored_index = std::move(target_entities);
        kernel.world_state_mutated_ = true;
        return true;
    }();
    if (!restored && captured_preimage) {
        rollback_in_progress = true;
        lock.unlock();
        try {
            (void)restore_world(kernel, before_payload, WorldRestoreOptions{false});
        } catch (...) {
            // Keep the original failure; the host will quarantine the owner
            // if the compensating restore cannot be proven.
        }
        rollback_in_progress = false;
    }
    return restored;
}

std::string NativeWorldStateCodec::serialize_rng(SimulationKernel &kernel) {
    auto lock = kernel.acquire_composition_operation();
    kernel.ensure_active("state_transfer_export_rng");
    std::ostringstream output;
    output << "rng.v2\n" << kernel.rng.draw_position() << '\n' << kernel.rng.engine();
    return output.str();
}

bool NativeWorldStateCodec::restore_rng(SimulationKernel &kernel,
                                        const std::vector<std::uint8_t> &payload) {
    auto lock = kernel.acquire_composition_operation();
    kernel.ensure_active("state_transfer_restore_rng");
    DecodedRngState restored;
    if (!decode_rng_state(text(payload), &restored)) {
        return false;
    }
    kernel.rng.restore(restored.engine, restored.draw_position);
    kernel.world_state_mutated_ = true;
    return true;
}

std::string NativeWorldStateCodec::serialize_clock(SimulationKernel &kernel,
                                                   std::uint64_t step_sequence,
                                                   std::uint64_t barrier_sequence) {
    auto lock = kernel.acquire_composition_operation();
    kernel.ensure_active("state_transfer_export_clock");
    ensure_world_transfer_admitted(kernel.execution_profile_, kernel.ecs);
    const ecs_world_info_t *info = ecs_get_world_info(kernel.ecs.c_ptr());
    const double world_time = info ? static_cast<double>(info->world_time_total) : 0.0;
    const std::int64_t frame_count = info ? static_cast<std::int64_t>(info->frame_count_total) : 0;
    std::ostringstream output;
    output.precision(std::numeric_limits<double>::max_digits10);
    output << "clock.v3\n"
           << world_time << '\n'
           << kernel.time_step << '\n'
           << step_sequence << '\n'
           << barrier_sequence << '\n'
           << frame_count << '\n';
    return output.str();
}

bool NativeWorldStateCodec::restore_clock(SimulationKernel &kernel,
                                          const std::vector<std::uint8_t> &payload) {
    auto lock = kernel.acquire_composition_operation();
    kernel.ensure_active("state_transfer_restore_clock");
    ensure_world_transfer_admitted(kernel.execution_profile_, kernel.ecs);
    DecodedClockState restored;
    if (!decode_clock_state(text(payload), &restored)) {
        return false;
    }
    // Set the double world time and frame count directly. Advancing one frame
    // through ecs_frame_begin would round the time to float and add a frame.
    // A clock.v2 payload has no frame count; keep the target's, as before.
    const ecs_world_info_t *info = ecs_get_world_info(kernel.ecs.c_ptr());
    if (kernel.execution_profile_ == Profile::MechanismReferenceV1) {
        // The companion may confirm the already installed clock, not replace
        // it with a foreign timestamp, a v2 partial clock, or another cadence.
        return restored.has_frame_count && info && restored.world_time == info->world_time_total &&
               restored.frame_count == info->frame_count_total &&
               restored.time_step == kernel.time_step;
    }
    const std::int64_t frame_count =
        restored.has_frame_count ? restored.frame_count
                                 : (info ? static_cast<std::int64_t>(info->frame_count_total) : 0);
    ef_flecs_restore_clock(kernel.ecs.c_ptr(), restored.world_time, frame_count);
    kernel.time_step = restored.time_step;
    kernel.world_state_mutated_ = true;
    return true;
}

std::string serialize_native_world_state(SimulationKernel &kernel) {
    return NativeWorldStateCodec::serialize_world(kernel);
}

bool restore_native_world_state(SimulationKernel &kernel,
                                const std::vector<std::uint8_t> &payload) {
    return NativeWorldStateCodec::restore_world(kernel, payload);
}

bool restore_native_world_state(SimulationKernel &kernel, const std::vector<std::uint8_t> &payload,
                                WorldRestoreOptions options) {
    return NativeWorldStateCodec::restore_world(kernel, payload, options);
}

std::string serialize_native_rng_state(SimulationKernel &kernel) {
    return NativeWorldStateCodec::serialize_rng(kernel);
}

bool restore_native_rng_state(SimulationKernel &kernel, const std::vector<std::uint8_t> &payload) {
    return NativeWorldStateCodec::restore_rng(kernel, payload);
}

std::string serialize_native_clock_state(SimulationKernel &kernel, std::uint64_t step_sequence,
                                         std::uint64_t barrier_sequence) {
    return NativeWorldStateCodec::serialize_clock(kernel, step_sequence, barrier_sequence);
}

bool restore_native_clock_state(SimulationKernel &kernel,
                                const std::vector<std::uint8_t> &payload) {
    return NativeWorldStateCodec::restore_clock(kernel, payload);
}

std::string serialize_native_scenario_settings(SimulationKernel &kernel) {
    return NativeWorldStateCodec::serialize_scenario_settings(kernel);
}

bool restore_native_scenario_settings(SimulationKernel &kernel,
                                      const std::vector<std::uint8_t> &payload) {
    return NativeWorldStateCodec::restore_scenario_settings(kernel, payload);
}

std::string serialize_native_terrain_resource_closure(SimulationKernel &kernel) {
    return NativeWorldStateCodec::serialize_terrain_resource_closure(kernel);
}

bool restore_native_terrain_resource_closure(SimulationKernel &kernel,
                                             const std::vector<std::uint8_t> &payload) {
    return NativeWorldStateCodec::restore_terrain_resource_closure(kernel, payload);
}

} // namespace runtime::contracts
