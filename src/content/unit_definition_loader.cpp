#include "content/unit_definition_loader.h"

#include "content/content_compile_passes.h"
#include "content/unit_catalog.h"
#include "echelon_forge/kernel/declarations.h"
#include "echelon_forge/kernel/graph.h"

#include <unordered_set>

#include <fstream>
#include <nlohmann/json.hpp>
#include <spdlog/spdlog.h>

#include <algorithm>
#include <array>
#include <cmath>
#include <filesystem>
#include <limits>
#include <stdexcept>
#include <unordered_map>

#include "components/combat/common/missile_guidance_types.h"

namespace fs = std::filesystem;

namespace {

constexpr const char *kVulnerabilityEvidenceSchemaVersion = "a2.vulnerability_evidence.v1";
constexpr const char *kVulnerabilitySurrogateValidationManifestSchemaVersion =
    "a2.vulnerability_surrogate_validation.v1";

struct VulnerabilityEvidenceDescriptor {
    std::string dataset_id;
    std::string schema_version;
    std::string target_type;
    std::string weapon_family;
    std::string aspect_bucket;
    std::string closure_bucket;
    std::string miss_distance_bucket;
    std::string calibration_status = "unvalidated";
    std::string source_kind;
    std::string source_ref;
    std::string validation_artifact_ref;
    std::string validation_manifest_schema_version;
    std::string validation_status = "unvalidated";
    std::string validation_artifact_sha256;
    std::string validated_surrogate_model_ref;
    std::string validation_benchmark_ref;
    std::string validation_metrics_ref;
    std::string validation_acceptance_criteria_ref;
    std::string validation_scope_target_type;
    std::string validation_scope_weapon_family;
    std::string validation_scope_aspect_bucket;
    std::string validation_scope_closure_bucket;
    std::string validation_scope_miss_distance_bucket;
    std::string provenance;
    bool effect_scale_authority = false;
    bool component_failure_probability_authority = false;
    bool pk_authority = false;
    bool deterministic_fuze_authority = false;
    std::vector<AircraftVulnerabilityEvidenceRow> rows;
};

using VulnerabilityEvidenceDescriptorMap =
    std::unordered_map<std::string, VulnerabilityEvidenceDescriptor>;

std::array<double, 3> parse_vec3_array(const nlohmann::json &value,
                                       const std::array<double, 3> &fallback) {
    if (!value.is_array() || value.size() < 3) {
        return fallback;
    }
    std::array<double, 3> parsed = fallback;
    for (std::size_t index = 0; index < 3; ++index) {
        if (value[index].is_number()) {
            parsed[index] = value[index].get<double>();
        }
    }
    return parsed;
}

std::vector<std::array<double, 3>> parse_vec3_array_rows(const nlohmann::json &value) {
    std::vector<std::array<double, 3>> rows;
    if (!value.is_array()) {
        return rows;
    }
    for (const auto &row_json : value) {
        if (!row_json.is_array() || row_json.size() < 3) {
            continue;
        }
        rows.push_back(parse_vec3_array(row_json, {{0.0, 0.0, 0.0}}));
    }
    return rows;
}

void parse_damage_component_geometry_json_fields(const nlohmann::json &component_json,
                                                 DamageComponent *out_component) {
    if (!out_component || !component_json.is_object()) {
        return;
    }
    DamageComponent &component = *out_component;
    component.geometry_primitive =
        component_json.value("geometry_primitive", component.geometry_primitive);
    if (component_json.contains("geometry_source_ref") &&
        component_json["geometry_source_ref"].is_string()) {
        component.geometry_source_ref = component_json["geometry_source_ref"].get<std::string>();
    }
    if (component_json.contains("geometry_source_region_id") &&
        component_json["geometry_source_region_id"].is_string()) {
        component.geometry_source_region_id =
            component_json["geometry_source_region_id"].get<std::string>();
    }
    if (component_json.contains("geometry_surface_component_id") &&
        component_json["geometry_surface_component_id"].is_string()) {
        component.geometry_surface_component_id =
            component_json["geometry_surface_component_id"].get<std::string>();
    }

    const nlohmann::json *geometry_json = nullptr;
    if (component_json.contains("geometry") && component_json["geometry"].is_object()) {
        geometry_json = &component_json["geometry"];
    }
    if (geometry_json) {
        component.geometry_primitive =
            geometry_json->value("primitive", component.geometry_primitive);
        component.geometry_source_ref =
            geometry_json->value("source", component.geometry_source_ref);
        component.geometry_source_region_id =
            geometry_json->value("source_region_id", component.geometry_source_region_id);
        component.geometry_surface_component_id =
            geometry_json->value("surface_component_id", component.geometry_surface_component_id);
        if (geometry_json->contains("vertices_m")) {
            component.geometry_vertices_m = parse_vec3_array_rows((*geometry_json)["vertices_m"]);
        }
        if (geometry_json->contains("thin_prism") && (*geometry_json)["thin_prism"].is_object()) {
            const auto &thin_json = (*geometry_json)["thin_prism"];
            component.geometry_thin_axis =
                thin_json.value("thin_axis", component.geometry_thin_axis);
            component.geometry_nominal_thickness_m =
                thin_json.value("nominal_thickness_m", component.geometry_nominal_thickness_m);
        }
        const nlohmann::json *obb_json = geometry_json;
        if (geometry_json->contains("obb") && (*geometry_json)["obb"].is_object()) {
            obb_json = &(*geometry_json)["obb"];
        }
        if (obb_json->contains("axes") && (*obb_json)["axes"].is_array()) {
            const auto &axes_json = (*obb_json)["axes"];
            for (std::size_t index = 0; index < 3 && index < axes_json.size(); ++index) {
                component.geometry_axes[index] =
                    parse_vec3_array(axes_json[index], component.geometry_axes[index]);
            }
        }
        if (obb_json->contains("half_extents_m")) {
            component.geometry_half_extents_m =
                parse_vec3_array((*obb_json)["half_extents_m"], component.geometry_half_extents_m);
        }
    }
    if (component_json.contains("geometry_vertices_m")) {
        component.geometry_vertices_m =
            parse_vec3_array_rows(component_json["geometry_vertices_m"]);
    }
    if (component_json.contains("geometry_half_extents_m")) {
        component.geometry_half_extents_m = parse_vec3_array(
            component_json["geometry_half_extents_m"], component.geometry_half_extents_m);
    }
}

void parse_optional_evidence_row_number(const nlohmann::json &row_json, const char *key,
                                        bool *has_value, double *value) {
    if (!has_value || !value || !row_json.contains(key) || !row_json[key].is_number()) {
        return;
    }
    *has_value = true;
    *value = row_json[key].get<double>();
}

int parse_sensor_type_code(const std::string &type_str) {
    if (type_str == "Visual") return static_cast<int>(SensorType::Visual);
    if (type_str == "Infrared") return static_cast<int>(SensorType::Infrared);
    if (type_str == "Radar") return static_cast<int>(SensorType::Radar);
    if (type_str == "RWR") return static_cast<int>(SensorType::RWR);
    if (type_str == "MIDS") return static_cast<int>(SensorType::MIDS);
    if (type_str == "ESM") return static_cast<int>(SensorType::ESM);
    if (type_str == "Sonar") return static_cast<int>(SensorType::Sonar);
    return static_cast<int>(SensorType::Visual);
}

int parse_sensor_environment_domain_code(const std::string &domain_str) {
    if (domain_str == "SurfaceMaritime") {
        return static_cast<int>(SensorEnvironmentDomain::SurfaceMaritime);
    }
    if (domain_str == "Littoral") {
        return static_cast<int>(SensorEnvironmentDomain::Littoral);
    }
    return static_cast<int>(SensorEnvironmentDomain::Air);
}

bool parse_pn_los_rate_source(const nlohmann::json &src, int *out_source, std::string *error) {
    if (!out_source || !src.is_object() || !src.contains("pn_los_rate_source")) {
        return true;
    }
    const auto &value = src["pn_los_rate_source"];
    if (!value.is_string()) {
        if (error) *error = "pn_los_rate_source must be a string";
        return false;
    }
    const std::string name = value.get<std::string>();
    if (name == "legacy_body_rates") {
        *out_source = static_cast<int>(MissilePnLosRateSource::LegacyBodyRates);
        return true;
    }
    if (name == "world_los_history") {
        *out_source = static_cast<int>(MissilePnLosRateSource::WorldLosHistory);
        return true;
    }
    if (error) {
        *error = "Unknown pn_los_rate_source: " + name +
                 "; expected legacy_body_rates or world_los_history";
    }
    return false;
}

bool parse_target_kinematics_estimator(const nlohmann::json &src, int *out_estimator,
                                       std::string *error) {
    if (!out_estimator || !src.is_object() || !src.contains("target_kinematics_estimator")) {
        return true;
    }
    const auto &value = src["target_kinematics_estimator"];
    if (!value.is_string()) {
        if (error) *error = "target_kinematics_estimator must be a string";
        return false;
    }
    const std::string name = value.get<std::string>();
    if (name == "legacy_polar_difference") {
        *out_estimator = static_cast<int>(MissileTargetKinematicsEstimator::LegacyPolarDifference);
        return true;
    }
    if (name == "world_cv") {
        *out_estimator = static_cast<int>(MissileTargetKinematicsEstimator::WorldCv);
        return true;
    }
    if (name == "world_cva") {
        *out_estimator = static_cast<int>(MissileTargetKinematicsEstimator::WorldCva);
        return true;
    }
    if (error) {
        *error = "Unknown target_kinematics_estimator: " + name +
                 "; expected legacy_polar_difference, world_cv, or world_cva";
    }
    return false;
}

bool parse_capture_guidance_mode(const nlohmann::json &src, int *out_mode, std::string *error) {
    if (!out_mode || !src.is_object() || !src.contains("capture_guidance_mode")) {
        return true;
    }
    const auto &value = src["capture_guidance_mode"];
    if (!value.is_string()) {
        if (error) *error = "capture_guidance_mode must be a string";
        return false;
    }
    const std::string name = value.get<std::string>();
    if (name == "disabled") {
        *out_mode = static_cast<int>(MissileCaptureGuidanceMode::Disabled);
        return true;
    }
    if (name == "legacy_pursuit") {
        *out_mode = static_cast<int>(MissileCaptureGuidanceMode::LegacyPursuit);
        return true;
    }
    if (error) {
        *error = "Unknown capture_guidance_mode: " + name + "; expected disabled or legacy_pursuit";
    }
    return false;
}

NavalWeaponType parse_naval_weapon_type(const std::string &type_str) {
    if (type_str == "vls_sam") return NavalWeaponType::VlsSam;
    if (type_str == "gun_5in") return NavalWeaponType::DeckGun;
    if (type_str == "ciws") return NavalWeaponType::Ciws;
    if (type_str == "torpedo") return NavalWeaponType::Torpedo;
    return NavalWeaponType::Unknown;
}

void parse_aero_tuning_json_fields(const nlohmann::json &src, AeroTuning *out_tuning) {
    if (!out_tuning || !src.is_object()) return;
    AeroTuning tuning = *out_tuning;
    // Hand-written and deliberately NOT table-driven: `enabled` takes a literal
    // `true` default (not the "missing key keeps existing value" form the other
    // 49 keys use), which is load-bearing for the airframe.tuning / aero_tuning
    // codec escape hatch. See the scope note in the .inc header.
    tuning.enabled = src.value("enabled", true);

    // Table-driven reads over the single-source X-macro field list
    // (content/detail/aero_tuning_fields.inc). Each expansion is token-identical
    // to the previous hand-written body: scalar keys keep the
    // src.value(key, current) "missing key preserves existing value" semantics,
    // vector keys keep the parse_vector clear-then-fill semantics, and the read
    // order is unchanged. `enabled` is excluded above because its default is a
    // literal, not the current value.
    //
    // The list is consumed in TWO passes so the emitted statement order matches
    // the pre-change body exactly: the scalar reads came before the
    // parse_vector lambda declaration and the 7 vector reads after it. Pass 1
    // expands scalars only (vector rows to nothing), then the lambda is
    // declared, then pass 2 expands vectors only. A single pass would have to
    // hoist the lambda above every scalar read, reordering statements.
#define EF_AERO_TUNING_FIELD(cpp_type, name, default_value)                                        \
    tuning.name = src.value(#name, tuning.name);
#define EF_AERO_TUNING_VECTOR_FIELD(cpp_type, name, default_value)
#include "content/detail/aero_tuning_fields.inc"

    auto parse_vector = [&](const char *key, std::vector<double> *out_values) {
        if (!out_values || !src.contains(key) || !src[key].is_array()) {
            return;
        }
        out_values->clear();
        for (const auto &value : src[key]) {
            if (!value.is_number()) continue;
            out_values->push_back(value.get<double>());
        }
    };

#define EF_AERO_TUNING_FIELD(cpp_type, name, default_value)
#define EF_AERO_TUNING_VECTOR_FIELD(cpp_type, name, default_value)                                 \
    parse_vector(#name, &tuning.name);
#include "content/detail/aero_tuning_fields.inc"

    *out_tuning = tuning;
}

void parse_engine_tuning_json_fields(const nlohmann::json &src, EngineTuning *out_tuning) {
    if (!out_tuning || !src.is_object()) return;
    EngineTuning tuning = *out_tuning;
    // Hand-written and deliberately NOT table-driven: `enabled` takes a literal
    // `true` default (not the "missing key keeps existing value" form the other
    // 16 keys use), which is load-bearing for the engine.tuning / engine_tuning
    // codec escape hatch and for the top-level call site's re-seed branch. See
    // the scope note in the .inc header.
    tuning.enabled = src.value("enabled", true);

    // Table-driven reads over the single-source X-macro field list
    // (content/detail/engine_tuning_fields.inc). Each expansion is
    // token-identical to the previous hand-written body: every key keeps the
    // src.value(key, current) "missing key preserves existing value" semantics
    // and the read order (== declaration order) is unchanged. `enabled` is
    // excluded above because its default is a literal, not the current value.
    // EngineTuning has no vector members, so unlike the missile/aero siblings
    // there is no parse_vector lambda and the list is consumed in one pass.
#define EF_ENGINE_TUNING_FIELD(cpp_type, name, default_value)                                      \
    tuning.name = src.value(#name, tuning.name);
#include "content/detail/engine_tuning_fields.inc"

    *out_tuning = tuning;
}

void parse_stall_state_json_fields(const nlohmann::json &src, StallState *out_stall) {
    if (!out_stall || !src.is_object()) return;
    StallState stall = *out_stall;
    stall.stall_progress = src.value("stall_progress", stall.stall_progress);
    stall.time_in_stall_s = src.value("time_in_stall_s", stall.time_in_stall_s);
    stall.is_stalled = src.value("is_stalled", stall.is_stalled);
    stall.pitch_break_active = src.value("pitch_break_active", stall.pitch_break_active);
    *out_stall = stall;
}

void parse_sensor_json_fields(const nlohmann::json &s, Sensor *out_sensor,
                              const std::string &default_sensor_type = "Visual") {
    if (!out_sensor) return;
    Sensor sensor = *out_sensor;
    sensor.max_range = s.value("max_range", sensor.max_range);
    sensor.fov_deg = s.value("fov_deg", sensor.fov_deg);
    sensor.scan_period = s.value("scan_period", sensor.scan_period);
    sensor.last_scan_time = s.value("last_scan_time", sensor.last_scan_time);
    sensor.detection_prob = s.value("detection_prob", sensor.detection_prob);
    sensor.range_power = s.value("range_power", sensor.range_power);
    sensor.bearing_noise_std = s.value("bearing_noise_std", sensor.bearing_noise_std);
    sensor.range_noise_std = s.value("range_noise_std", sensor.range_noise_std);
    sensor.track_memory_s = s.value("track_memory_s", sensor.track_memory_s);
    sensor.aspect_influence = s.value("aspect_influence", sensor.aspect_influence);
    sensor.doppler_notch_width = s.value("doppler_notch_width", sensor.doppler_notch_width);
    sensor.reference_snr_db = s.value("reference_snr_db", sensor.reference_snr_db);
    sensor.reference_range_m = s.value("reference_range_m", sensor.reference_range_m);
    sensor.reference_rcs_m2 = s.value("reference_rcs_m2", sensor.reference_rcs_m2);
    sensor.pfa = s.value("pfa", sensor.pfa);
    sensor.confirm_hits_m = s.value("confirm_hits_m", sensor.confirm_hits_m);
    sensor.confirm_window_n = s.value("confirm_window_n", sensor.confirm_window_n);
    sensor.velocity_noise_std = s.value("velocity_noise_std", sensor.velocity_noise_std);
    sensor.alpha_beta_alpha = s.value("alpha_beta_alpha", sensor.alpha_beta_alpha);
    sensor.alpha_beta_beta = s.value("alpha_beta_beta", sensor.alpha_beta_beta);
    sensor.antenna_height_m = s.value("antenna_height_m", sensor.antenna_height_m);
    sensor.target_height_bias_m = s.value("target_height_bias_m", sensor.target_height_bias_m);
    sensor.sea_clutter_sensitivity =
        s.value("sea_clutter_sensitivity", sensor.sea_clutter_sensitivity);
    sensor.sea_state_loss_per_level =
        s.value("sea_state_loss_per_level", sensor.sea_state_loss_per_level);
    sensor.ducting_gain_factor = s.value("ducting_gain_factor", sensor.ducting_gain_factor);
    sensor.ducting_max_bonus_m = s.value("ducting_max_bonus_m", sensor.ducting_max_bonus_m);
    sensor.bearing_only_min_range_m =
        s.value("bearing_only_min_range_m", sensor.bearing_only_min_range_m);
    sensor.enable_ducting = s.value("enable_ducting", sensor.enable_ducting);
    sensor.sea_clutter_enabled = s.value("sea_clutter_enabled", sensor.sea_clutter_enabled);
    sensor.bearing_only = s.value("bearing_only", sensor.bearing_only);
    sensor.rf_eirp_watts = s.value("rf_eirp_watts", sensor.rf_eirp_watts);
    sensor.rf_frequency_mhz = s.value("rf_frequency_mhz", sensor.rf_frequency_mhz);
    sensor.rf_bandwidth_mhz = s.value("rf_bandwidth_mhz", sensor.rf_bandwidth_mhz);

    sensor.type = parse_sensor_type_code(s.value("type", default_sensor_type));
    sensor.environment_domain =
        parse_sensor_environment_domain_code(s.value("environment_domain", "Air"));

    *out_sensor = sensor;
}

void parse_missile_tuning_json_fields(const nlohmann::json &src,
                                      MissileTuningDefinition *out_tuning) {
    if (!out_tuning || !src.is_object()) return;
    MissileTuningDefinition tuning = *out_tuning;
    auto parse_vector = [&](const char *key, std::vector<double> *out_values) {
        if (!out_values || !src.contains(key) || !src[key].is_array()) {
            return;
        }
        out_values->clear();
        for (const auto &value : src[key]) {
            if (!value.is_number()) continue;
            out_values->push_back(value.get<double>());
        }
    };

    // Table-driven reads over the single-source X-macro field list
    // (content/detail/missile_tuning_fields.inc, I58). Each expansion is
    // token-identical to the previous hand-written body: scalar keys keep the
    // src.value(key, current) "missing key preserves existing value" semantics,
    // vector keys keep the parse_vector clear-then-fill semantics, and the
    // declared field order is unchanged.
#define EF_MISSILE_TUNING_FIELD(cpp_type, name, default_value)                                     \
    tuning.name = src.value(#name, tuning.name);
#define EF_MISSILE_TUNING_VECTOR_FIELD(cpp_type, name, default_value)                              \
    parse_vector(#name, &tuning.name);
#include "content/detail/missile_tuning_fields.inc"
    // These tracker gains were added after the X-macro list was frozen; keep
    // them explicit so the established field-list contract remains stable.
    tuning.target_tracker_alpha = src.value("target_tracker_alpha", tuning.target_tracker_alpha);
    tuning.target_tracker_beta = src.value("target_tracker_beta", tuning.target_tracker_beta);
    tuning.target_tracker_gamma = src.value("target_tracker_gamma", tuning.target_tracker_gamma);

    *out_tuning = tuning;
}

bool validate_missile_discrimination_json_fields(const nlohmann::json &src, const char *scope,
                                                 std::string *error) {
    if (!src.is_object()) {
        return true;
    }
    const auto validate = [&](const char *key, double minimum, double maximum,
                              bool inclusive_minimum) {
        if (!src.contains(key)) {
            return true;
        }
        const auto &value = src.at(key);
        const bool is_number = value.is_number();
        const double parsed = is_number ? value.get<double>() : 0.0;
        const bool lower_valid = inclusive_minimum ? parsed >= minimum : parsed > minimum;
        if (is_number && std::isfinite(parsed) && lower_valid && parsed <= maximum) {
            return true;
        }
        if (error) {
            *error = std::string(scope) + "." + key + " must be finite and in [" +
                     std::to_string(minimum) + ", " + std::to_string(maximum) + "]";
            if (!inclusive_minimum) {
                *error = std::string(scope) + "." + key + " must be finite and greater than " +
                         std::to_string(minimum);
            }
        }
        return false;
    };
    return validate("decoy_rejection", 0.0, 1.0, true) &&
           validate("resolution_cell_m", 0.0, std::numeric_limits<double>::max(), true);
}

bool validate_missile_tracker_gains(const MissileTuningDefinition &tuning, std::string *error) {
    const auto validate = [&](const char *field, double value, double minimum, double maximum) {
        if (!std::isfinite(value) || (value >= minimum && value <= maximum)) {
            return true;
        }
        if (error) {
            *error = std::string(field) + " must be in [" + std::to_string(minimum) + ", " +
                     std::to_string(maximum) + "]";
        }
        return false;
    };
    return validate("target_tracker_alpha", tuning.target_tracker_alpha, 0.0, 1.0) &&
           validate("target_tracker_beta", tuning.target_tracker_beta, 0.0, 2.0);
}

std::string normalize_warhead_family(const std::string &raw_type) {
    if (raw_type == "Frag" || raw_type == "Fragmentation" || raw_type == "blast_fragmentation") {
        return "blast_fragmentation";
    }
    if (raw_type == "ContinuousRod" || raw_type == "continuous_rod") {
        return "continuous_rod";
    }
    if (raw_type == "HitToKill" || raw_type == "hit_to_kill") {
        return "hit_to_kill";
    }
    if (raw_type == "Blast" || raw_type == "blast") {
        return "blast";
    }
    return raw_type.empty() ? "blast_fragmentation" : raw_type;
}

std::string normalize_fuze_type(const std::string &raw_type) {
    if (raw_type == "RadarProximity" || raw_type == "radar_proximity" ||
        raw_type == "RFProximity" || raw_type == "rf_proximity") {
        return "radar_proximity";
    }
    if (raw_type == "LaserProximity" || raw_type == "laser_proximity") {
        return "laser_proximity";
    }
    if (raw_type == "Contact" || raw_type == "impact" || raw_type == "contact") {
        return "contact";
    }
    if (raw_type == "Timed" || raw_type == "time" || raw_type == "timed") {
        return "timed";
    }
    if (raw_type == "Proximity" || raw_type == "proximity") {
        return "proximity";
    }
    return raw_type.empty() ? "proximity" : raw_type;
}

double synthetic_damage_from_warhead_mass(double mass_kg) {
    if (!std::isfinite(mass_kg) || mass_kg <= 0.0) {
        return std::numeric_limits<double>::quiet_NaN();
    }
    return std::clamp(mass_kg * 9.0, 40.0, 320.0);
}

void parse_fuze_json_fields(const nlohmann::json &src, MissileTuningDefinition *out_tuning) {
    if (!out_tuning || !src.is_object()) return;
    FuzeProfile profile = out_tuning->fuze_profile;
    profile.type = normalize_fuze_type(src.value("type", profile.type));
    if (src.contains("trigger_radius_m") && src["trigger_radius_m"].is_number()) {
        profile.trigger_radius_m = src["trigger_radius_m"].get<double>();
    } else if (src.contains("trigger_radius") && src["trigger_radius"].is_number()) {
        profile.trigger_radius_m = src["trigger_radius"].get<double>();
    } else if (src.contains("radius_m") && src["radius_m"].is_number()) {
        profile.trigger_radius_m = src["radius_m"].get<double>();
    }
    profile.delay_s = src.value("delay_s", profile.delay_s);
    profile.reliability = std::clamp(src.value("reliability", profile.reliability), 0.0, 1.0);
    profile.trigger_logic =
        src.value("trigger_logic", src.value("trigger_mode", profile.trigger_logic));
    profile.coverage_profile = src.value("coverage_profile", profile.coverage_profile);
    profile.synthetic = src.value("synthetic", false);
    profile.provenance = src.value("provenance", "authored_fuze_profile");

    out_tuning->fuze_profile = profile;
    out_tuning->has_fuze_profile = true;
    if (std::isfinite(profile.trigger_radius_m)) {
        out_tuning->fuse_distance = profile.trigger_radius_m;
    }
}

bool parse_warhead_json_fields(const nlohmann::json &src, MissileTuningDefinition *out_tuning,
                               std::string *error) {
    if (!out_tuning || !src.is_object()) return true;
    WarheadProfile profile = out_tuning->warhead_profile;
    profile.family = normalize_warhead_family(src.value("type", profile.family));
    profile.mass_kg = src.value("mass_kg", profile.mass_kg);
    profile.lethal_radius_m = src.value("lethal_radius", profile.lethal_radius_m);
    profile.explosive_mass_kg = src.value("explosive_mass_kg", profile.explosive_mass_kg);
    profile.case_mass_kg = src.value("case_mass_kg", profile.case_mass_kg);
    profile.gurney_constant_mps = src.value("gurney_constant_mps", profile.gurney_constant_mps);
    profile.fragment_mass_kg = src.value("fragment_mass_kg", profile.fragment_mass_kg);
    profile.fragment_count = src.value("fragment_count", profile.fragment_count);
    if (src.contains("fragment_angular_distribution")) {
        if (!src["fragment_angular_distribution"].is_string()) {
            if (error) *error = "warhead.fragment_angular_distribution must be a string";
            return false;
        }
        const std::string selector = src["fragment_angular_distribution"].get<std::string>();
        if (selector != "legacy_scalar" && selector != "polar_azimuthal") {
            if (error) {
                *error = "Unknown warhead.fragment_angular_distribution: " + selector;
            }
            return false;
        }
        profile.fragment_angular_distribution = selector;
    }
    profile.fragment_polar_concentration =
        src.value("fragment_polar_concentration", profile.fragment_polar_concentration);
    profile.fragment_isotropic_fraction =
        src.value("fragment_isotropic_fraction", profile.fragment_isotropic_fraction);
    profile.fragment_azimuthal_modulation =
        src.value("fragment_azimuthal_modulation", profile.fragment_azimuthal_modulation);
    if (src.contains("fragment_azimuthal_lobes") &&
        src["fragment_azimuthal_lobes"].is_number_unsigned()) {
        profile.fragment_azimuthal_lobes = src["fragment_azimuthal_lobes"].get<std::uint32_t>();
    }
    profile.fragment_azimuthal_phase_deg =
        src.value("fragment_azimuthal_phase_deg", profile.fragment_azimuthal_phase_deg);
    if (src.contains("continuous_rod_spatial_model")) {
        if (!src["continuous_rod_spatial_model"].is_string()) {
            if (error) *error = "warhead.continuous_rod_spatial_model must be a string";
            return false;
        }
        const std::string selector = src["continuous_rod_spatial_model"].get<std::string>();
        if (selector != "legacy_side_sweep" && selector != "expanding_ring_band") {
            if (error) {
                *error = "Unknown warhead.continuous_rod_spatial_model: " + selector;
            }
            return false;
        }
        profile.continuous_rod_spatial_model = selector;
    }
    profile.continuous_rod_band_half_angle_deg =
        src.value("continuous_rod_band_half_angle_deg", profile.continuous_rod_band_half_angle_deg);
    if (src.contains("continuous_rod_azimuthal_samples") &&
        src["continuous_rod_azimuthal_samples"].is_number_unsigned()) {
        profile.continuous_rod_azimuthal_samples =
            src["continuous_rod_azimuthal_samples"].get<std::uint32_t>();
    }
    if (src.contains("continuous_rod_polar_samples") &&
        src["continuous_rod_polar_samples"].is_number_unsigned()) {
        profile.continuous_rod_polar_samples =
            src["continuous_rod_polar_samples"].get<std::uint32_t>();
    }
    profile.continuous_rod_azimuthal_phase_deg =
        src.value("continuous_rod_azimuthal_phase_deg", profile.continuous_rod_azimuthal_phase_deg);
    profile.projection_radius_fraction =
        src.value("projection_radius_fraction", profile.projection_radius_fraction);
    profile.projection_min_radius_m =
        src.value("projection_min_radius_m", profile.projection_min_radius_m);
    profile.projection_max_radius_m =
        src.value("projection_max_radius_m", profile.projection_max_radius_m);
    profile.projection_min_effect_scale =
        src.value("projection_min_effect_scale", profile.projection_min_effect_scale);
    profile.projection_curve_floor_effect_scale = src.value(
        "projection_curve_floor_effect_scale", profile.projection_curve_floor_effect_scale);
    profile.projection_max_effect_scale =
        src.value("projection_max_effect_scale", profile.projection_max_effect_scale);
    profile.projection_falloff_exponent =
        src.value("projection_falloff_exponent", profile.projection_falloff_exponent);
    if (src.contains("projection_max_projected_hitboxes") &&
        src["projection_max_projected_hitboxes"].is_number_unsigned()) {
        profile.projection_max_projected_hitboxes =
            src["projection_max_projected_hitboxes"].get<std::uint32_t>();
    }
    profile.projection_near_field_floor_enabled = src.value(
        "projection_near_field_floor_enabled", profile.projection_near_field_floor_enabled);
    if (src.contains("damage") && src["damage"].is_number()) {
        profile.damage_scalar = src["damage"].get<double>();
        profile.damage_scalar_synthetic = false;
    } else if (!std::isfinite(profile.damage_scalar)) {
        profile.damage_scalar = synthetic_damage_from_warhead_mass(profile.mass_kg);
        profile.damage_scalar_synthetic = true;
    }
    profile.synthetic = src.value("synthetic", false);
    profile.provenance = src.value("provenance", profile.damage_scalar_synthetic
                                                     ? "warhead_mass_synthetic_damage_scalar"
                                                     : "authored_warhead_profile");

    out_tuning->warhead_profile = profile;
    out_tuning->has_warhead_profile = true;
    if (std::isfinite(profile.lethal_radius_m)) {
        out_tuning->fuse_distance = profile.lethal_radius_m;
    }
    if (std::isfinite(profile.damage_scalar)) {
        out_tuning->damage = profile.damage_scalar;
    }

    if (!out_tuning->has_fuze_profile && std::isfinite(profile.lethal_radius_m)) {
        out_tuning->fuze_profile = make_synthetic_fuze_profile(profile.lethal_radius_m,
                                                               "warhead_lethal_radius_fuze_compat");
        out_tuning->has_fuze_profile = true;
    }
    return true;
}

Sonar make_default_sonar_definition() {
    Sonar sonar{};
    sonar.max_range_m = 25000.0;
    sonar.scan_period_s = 5.0;
    sonar.last_scan_time_s = -1.0;
    sonar.detection_threshold_db = 6.0;
    sonar.track_memory_s = 20.0;
    sonar.bearing_noise_std_deg = 2.5;
    sonar.range_noise_std_m = 750.0;
    sonar.directivity_gain_db = 3.0;
    sonar.self_noise_per_speed_db = 1.2;
    sonar.ambient_noise_db = 72.0;
    sonar.source_level_reference_db = 118.0;
    sonar.source_level_speed_factor_db = 1.6;
    sonar.transmission_loss_alpha_db_per_km = 0.08;
    sonar.layer_break_penalty_db = 4.0;
    sonar.convergence_zone_bonus_m = 0.0;
    sonar.baffle_exclusion_deg = 40.0;
    sonar.ownship_quieting_speed_mps = 5.0;
    sonar.active_ping_source_level_db = 210.0;
    sonar.confirm_hits_m = 2;
    sonar.confirm_window_n = 3;
    sonar.mode = static_cast<int>(SonarMode::Passive);
    sonar.passive_only = true;
    sonar.bearing_only = false;
    return sonar;
}

bool parse_sonar_json_fields(const nlohmann::json &s, Sonar *out_sonar, std::string *error) {
    if (!out_sonar || !s.is_object()) return true;
    Sonar sonar = *out_sonar;
    sonar.max_range_m = s.value("max_range_m", sonar.max_range_m);
    sonar.scan_period_s = s.value("scan_period_s", sonar.scan_period_s);
    sonar.last_scan_time_s = s.value("last_scan_time_s", sonar.last_scan_time_s);
    sonar.detection_threshold_db = s.value("detection_threshold_db", sonar.detection_threshold_db);
    sonar.track_memory_s = s.value("track_memory_s", sonar.track_memory_s);
    sonar.bearing_noise_std_deg = s.value("bearing_noise_std_deg", sonar.bearing_noise_std_deg);
    sonar.range_noise_std_m = s.value("range_noise_std_m", sonar.range_noise_std_m);
    sonar.directivity_gain_db = s.value("directivity_gain_db", sonar.directivity_gain_db);
    sonar.self_noise_per_speed_db =
        s.value("self_noise_per_speed_db", sonar.self_noise_per_speed_db);
    sonar.ambient_noise_db = s.value("ambient_noise_db", sonar.ambient_noise_db);
    sonar.source_level_reference_db =
        s.value("source_level_reference_db", sonar.source_level_reference_db);
    sonar.source_level_speed_factor_db =
        s.value("source_level_speed_factor_db", sonar.source_level_speed_factor_db);
    sonar.transmission_loss_alpha_db_per_km =
        s.value("transmission_loss_alpha_db_per_km", sonar.transmission_loss_alpha_db_per_km);
    sonar.layer_break_penalty_db = s.value("layer_break_penalty_db", sonar.layer_break_penalty_db);
    sonar.convergence_zone_bonus_m =
        s.value("convergence_zone_bonus_m", sonar.convergence_zone_bonus_m);
    sonar.baffle_exclusion_deg = s.value("baffle_exclusion_deg", sonar.baffle_exclusion_deg);
    sonar.ownship_quieting_speed_mps =
        s.value("ownship_quieting_speed_mps", sonar.ownship_quieting_speed_mps);
    sonar.active_ping_source_level_db =
        s.value("active_ping_source_level_db", sonar.active_ping_source_level_db);
    sonar.confirm_hits_m = s.value("confirm_hits_m", sonar.confirm_hits_m);
    sonar.confirm_window_n = s.value("confirm_window_n", sonar.confirm_window_n);
    sonar.passive_only = s.value("passive_only", sonar.passive_only);
    sonar.bearing_only = s.value("bearing_only", sonar.bearing_only);
    std::string mode_str = sonar.passive_only ? "Passive" : "Active";
    if (s.contains("mode")) {
        if (!s["mode"].is_string()) {
            if (error) {
                *error = "sonar.mode must be either 'Passive' or 'Active'";
            }
            return false;
        }
        mode_str = s["mode"].get<std::string>();
    }
    if (mode_str != "Passive" && mode_str != "Active") {
        if (error) {
            *error = "sonar.mode must be either 'Passive' or 'Active'";
        }
        return false;
    }
    sonar.mode = static_cast<int>(mode_str == "Active" ? SonarMode::Active : SonarMode::Passive);
    *out_sonar = sonar;
    return true;
}

// `ground_infantry_posture`: authored per-stance heights above terrain. A
// present block must be complete and positive; a malformed block is a content
// error rather than a silent default, because the direct-fire sight line reads
// these heights.
bool parse_ground_infantry_posture_json(const nlohmann::json &src,
                                        GroundInfantryCapability *out_posture, std::string *error) {
    if (!out_posture) return false;
    if (!src.is_object()) {
        if (error) *error = "ground_infantry_posture must be an object";
        return false;
    }
    const auto parse_one = [&](const char *stance, GroundInfantryPostureGeometry *out) {
        if (!src.contains(stance) || !src[stance].is_object()) {
            if (error) *error = std::string("ground_infantry_posture.") + stance + " is required";
            return false;
        }
        const auto &node = src[stance];
        for (const char *key : {"eye_height_m", "center_of_mass_height_m"}) {
            if (!node.contains(key) || !node[key].is_number()) {
                if (error) {
                    *error = std::string("ground_infantry_posture.") + stance + "." + key +
                             " must be a number";
                }
                return false;
            }
        }
        GroundInfantryPostureGeometry geometry{};
        geometry.eye_height_m = node["eye_height_m"].get<double>();
        geometry.center_of_mass_height_m = node["center_of_mass_height_m"].get<double>();
        if (!ground_infantry_posture_geometry_valid(geometry)) {
            if (error) {
                *error = std::string("ground_infantry_posture.") + stance +
                         " heights must be finite and positive";
            }
            return false;
        }
        *out = geometry;
        return true;
    };
    GroundInfantryCapability parsed{};
    if (!parse_one("stand", &parsed.stand) || !parse_one("crouch", &parsed.crouch) ||
        !parse_one("prone", &parsed.prone)) {
        return false;
    }
    if (src.contains("max_speed_mps")) {
        if (!src["max_speed_mps"].is_number()) {
            if (error) *error = "ground_infantry_posture.max_speed_mps must be a number";
            return false;
        }
        const double max_speed_mps = src["max_speed_mps"].get<double>();
        if (!ground_infantry_max_speed_authored_valid(max_speed_mps)) {
            if (error) {
                *error = "ground_infantry_posture.max_speed_mps must be finite and positive";
            }
            return false;
        }
        parsed.max_speed_mps = max_speed_mps;
    }
    *out_posture = parsed;
    return true;
}

bool parse_ground_infantry_endurance_json(const nlohmann::json &src,
                                          GroundInfantryEnduranceProfile *out_profile,
                                          std::string *error) {
    if (!out_profile) return false;
    if (!src.is_object()) {
        if (error) *error = "ground_infantry_endurance must be an object";
        return false;
    }
    GroundInfantryEnduranceProfile profile{};
    const auto read_nonnegative = [&](const char *key, double *out) {
        if (!src.contains(key) || !src[key].is_number()) {
            if (error)
                *error = std::string("ground_infantry_endurance.") + key + " must be a number";
            return false;
        }
        const double value = src[key].get<double>();
        if (!std::isfinite(value) || value < 0.0) {
            if (error) {
                *error = std::string("ground_infantry_endurance.") + key +
                         " must be finite and nonnegative";
            }
            return false;
        }
        *out = value;
        return true;
    };
    if (!read_nonnegative("max_stamina_units", &profile.max_stamina_units) ||
        !read_nonnegative("initial_stamina_fraction", &profile.initial_stamina_fraction) ||
        !read_nonnegative("movement_cost_units_per_m", &profile.movement_cost_units_per_m) ||
        !read_nonnegative("stand_cost_units_per_s", &profile.stand_cost_units_per_s) ||
        !read_nonnegative("crouch_cost_units_per_s", &profile.crouch_cost_units_per_s) ||
        !read_nonnegative("prone_cost_units_per_s", &profile.prone_cost_units_per_s) ||
        !read_nonnegative("recovery_rate_units_per_s", &profile.recovery_rate_units_per_s) ||
        !read_nonnegative("recovery_delay_s", &profile.recovery_delay_s) ||
        !read_nonnegative("exhausted_speed_scale", &profile.exhausted_speed_scale)) {
        return false;
    }
    if (profile.max_stamina_units <= 0.0 || profile.initial_stamina_fraction > 1.0 ||
        profile.exhausted_speed_scale > 1.0) {
        if (error) {
            *error = "ground_infantry_endurance max_stamina_units must be positive, "
                     "initial_stamina_fraction and exhausted_speed_scale must be at most one";
        }
        return false;
    }
    *out_profile = profile;
    return true;
}

bool parse_unit_type(const std::string &value, UnitType *out_type) {
    if (!out_type) return false;
    // spdlog::info("Parsing unit type: '{}'", value);
    if (value == "Aircraft") {
        *out_type = UnitType::Aircraft;
        return true;
    }
    if (value == "Ship") {
        *out_type = UnitType::Ship;
        return true;
    }
    if (value == "Missile") {
        *out_type = UnitType::Missile;
        return true;
    }
    if (value == "Facility") {
        *out_type = UnitType::Facility;
        return true;
    }
    if (value == "C2Node") {
        *out_type = UnitType::C2Node;
        return true;
    }
    if (value == "Sensor") {
        *out_type = UnitType::Sensor;
        return true;
    }
    if (value == "Engine") {
        *out_type = UnitType::Engine;
        return true;
    }
    if (value == "EWSuite") {
        *out_type = UnitType::EWSuite;
        return true;
    }
    if (value == "RCSProfile") {
        *out_type = UnitType::RCSProfile;
        return true;
    }
    if (value == "Submarine") {
        *out_type = UnitType::Submarine;
        return true;
    }
    if (value == "Ground") {
        *out_type = UnitType::Ground;
        return true;
    }
    *out_type = UnitType::Unknown;
    return false;
}

bool validation_status_is_passed(const std::string &status) {
    return status == "validated" || status == "passed";
}

bool validated_physics_surrogate_has_auditable_manifest(
    const VulnerabilityEvidenceDescriptor &descriptor) {
    if (descriptor.validation_artifact_ref.empty() ||
        descriptor.validation_manifest_schema_version !=
            kVulnerabilitySurrogateValidationManifestSchemaVersion ||
        !validation_status_is_passed(descriptor.validation_status) ||
        descriptor.validation_artifact_sha256.empty() ||
        descriptor.validated_surrogate_model_ref.empty() ||
        descriptor.validation_benchmark_ref.empty() || descriptor.validation_metrics_ref.empty() ||
        descriptor.validation_acceptance_criteria_ref.empty()) {
        return false;
    }
    return descriptor.validation_scope_target_type == descriptor.target_type &&
           descriptor.validation_scope_weapon_family == descriptor.weapon_family &&
           descriptor.validation_scope_aspect_bucket == descriptor.aspect_bucket &&
           descriptor.validation_scope_closure_bucket == descriptor.closure_bucket &&
           descriptor.validation_scope_miss_distance_bucket == descriptor.miss_distance_bucket;
}

bool vulnerability_evidence_descriptor_has_authoritative_source(
    const VulnerabilityEvidenceDescriptor &descriptor) {
    if (descriptor.source_kind == "external_calibration_dataset") {
        return true;
    }
    if (descriptor.source_kind == "validated_physics_surrogate") {
        return validated_physics_surrogate_has_auditable_manifest(descriptor);
    }
    return false;
}

bool vulnerability_evidence_descriptor_is_calibrated_match(
    const VulnerabilityEvidenceDescriptorMap *descriptors,
    const AircraftVulnerabilityProfile &profile, const std::string &target_type) {
    if (!descriptors || profile.evidence_dataset_ref.empty()) {
        return false;
    }
    if (profile.synthetic || !profile.calibrated || profile.calibration_status != "calibrated") {
        return false;
    }
    const auto descriptor_it = descriptors->find(profile.evidence_dataset_ref);
    if (descriptor_it == descriptors->end()) {
        return false;
    }

    const VulnerabilityEvidenceDescriptor &descriptor = descriptor_it->second;
    if (descriptor.target_type != target_type) {
        return false;
    }
    if (descriptor.calibration_status != "calibrated") {
        return false;
    }
    if (descriptor.schema_version != kVulnerabilityEvidenceSchemaVersion ||
        descriptor.source_ref.empty() || descriptor.provenance.empty()) {
        return false;
    }
    if (descriptor.weapon_family.empty() || descriptor.aspect_bucket.empty() ||
        descriptor.closure_bucket.empty() || descriptor.miss_distance_bucket.empty()) {
        return false;
    }
    return vulnerability_evidence_descriptor_has_authoritative_source(descriptor);
}

const VulnerabilityEvidenceDescriptor *
find_vulnerability_evidence_descriptor(const VulnerabilityEvidenceDescriptorMap *descriptors,
                                       const AircraftVulnerabilityProfile &profile) {
    if (!descriptors || profile.evidence_dataset_ref.empty()) {
        return nullptr;
    }
    const auto descriptor_it = descriptors->find(profile.evidence_dataset_ref);
    if (descriptor_it == descriptors->end()) {
        return nullptr;
    }
    return &descriptor_it->second;
}

void copy_vulnerability_descriptor_metadata(const VulnerabilityEvidenceDescriptor *descriptor,
                                            AircraftVulnerabilityProfile *profile) {
    if (!descriptor || !profile) {
        return;
    }
    profile->evidence_schema_version = descriptor->schema_version;
    profile->evidence_source_kind = descriptor->source_kind;
    profile->evidence_source_ref = descriptor->source_ref;
    profile->evidence_validation_artifact_ref = descriptor->validation_artifact_ref;
    profile->evidence_validation_manifest_schema_version =
        descriptor->validation_manifest_schema_version;
    profile->evidence_validation_status = descriptor->validation_status;
    profile->evidence_validation_artifact_sha256 = descriptor->validation_artifact_sha256;
    profile->evidence_validated_surrogate_model_ref = descriptor->validated_surrogate_model_ref;
    profile->evidence_validation_benchmark_ref = descriptor->validation_benchmark_ref;
    profile->evidence_validation_metrics_ref = descriptor->validation_metrics_ref;
    profile->evidence_validation_acceptance_criteria_ref =
        descriptor->validation_acceptance_criteria_ref;
}

bool vulnerability_row_matches_descriptor(const AircraftVulnerabilityEvidenceRow &row,
                                          const VulnerabilityEvidenceDescriptor &descriptor) {
    return row.weapon_family == descriptor.weapon_family &&
           row.aspect_bucket == descriptor.aspect_bucket &&
           row.closure_bucket == descriptor.closure_bucket &&
           row.miss_distance_bucket == descriptor.miss_distance_bucket;
}

bool vulnerability_row_has_authority_metadata(const AircraftVulnerabilityEvidenceRow &row) {
    return !row.row_id.empty() && !row.source_ref.empty() && !row.provenance.empty();
}

void copy_authoritative_vulnerability_rows(const VulnerabilityEvidenceDescriptor *descriptor,
                                           AircraftVulnerabilityProfile *profile) {
    if (!descriptor || !profile || !profile->evidence_dataset_valid ||
        (!descriptor->effect_scale_authority &&
         !descriptor->component_failure_probability_authority)) {
        return;
    }

    for (const AircraftVulnerabilityEvidenceRow &row : descriptor->rows) {
        if (vulnerability_row_matches_descriptor(row, *descriptor) &&
            vulnerability_row_has_authority_metadata(row)) {
            profile->evidence_rows.push_back(row);
        }
    }
    profile->effect_scale_authority =
        descriptor->effect_scale_authority && !profile->evidence_rows.empty();
    profile->component_failure_probability_authority =
        descriptor->component_failure_probability_authority && !profile->evidence_rows.empty();
}

// ---------------------------------------------------------------------------
// parse_unit_json field-domain helpers. Each body is the corresponding field
// block of the historical monolithic parser moved verbatim: JSON key set,
// defaults, warning/error text, and key read order are unchanged.
// ---------------------------------------------------------------------------

void parse_engine_json_fields(const nlohmann::json &entry, UnitDefinition &def) {
    if (entry.contains("engine_ref")) {
        def.engine_ref = entry["engine_ref"].get<std::string>();
    }

    if (entry.contains("engine")) {
        const auto &e = entry["engine"];
        def.engine_data.mil_thrust_n = e.value("mil_thrust_n", 0.0);
        def.engine_data.ab_thrust_n = e.value("ab_thrust_n", 0.0);
        def.engine_data.sfc_mil = e.value("sfc_mil", 0.0);
        def.engine_data.sfc_ab = e.value("sfc_ab", 0.0);
        def.engine_data.bypass_ratio = e.value("bypass_ratio", 0.0);
        if (e.contains("tuning") && e["tuning"].is_object()) {
            def.engine_data.has_tuning = true;
            def.engine_data.tuning = flight_dynamics::default_engine_tuning();
            parse_engine_tuning_json_fields(e["tuning"], &def.engine_data.tuning);
        }
    }
    def.engine_data.mil_thrust_n = entry.value("mil_thrust_n", def.engine_data.mil_thrust_n);
    def.engine_data.ab_thrust_n = entry.value("ab_thrust_n", def.engine_data.ab_thrust_n);
    def.engine_data.sfc_mil = entry.value("sfc_mil", def.engine_data.sfc_mil);
    def.engine_data.sfc_ab = entry.value("sfc_ab", def.engine_data.sfc_ab);
    def.engine_data.bypass_ratio = entry.value("bypass_ratio", def.engine_data.bypass_ratio);
    if (entry.contains("engine_tuning") && entry["engine_tuning"].is_object()) {
        def.engine_data.has_tuning = true;
        if (!def.engine_data.tuning.enabled) {
            def.engine_data.tuning = flight_dynamics::default_engine_tuning();
        }
        parse_engine_tuning_json_fields(entry["engine_tuning"], &def.engine_data.tuning);
    }
}

void parse_hardpoints_and_loadout_json_fields(const nlohmann::json &entry, UnitDefinition &def) {
    if (entry.contains("hardpoints") && entry["hardpoints"].is_array()) {
        for (const auto &hp_json : entry["hardpoints"]) {
            Hardpoint hp;
            hp.station_id = hp_json.value("station_id", 0);
            hp.capacity_kg = hp_json.value("capacity_kg", 0.0);
            if (hp_json.contains("type") && hp_json["type"].is_array()) {
                for (const auto &t : hp_json["type"]) {
                    hp.supported_types.push_back(t.get<std::string>());
                }
            }
            def.hardpoints.push_back(hp);
        }
    }

    if (entry.contains("default_loadout") && entry["default_loadout"].is_object()) {
        for (auto &[key, val] : entry["default_loadout"].items()) {
            auto &stores = def.default_loadout[std::stoi(key)];
            if (val.is_string()) {
                // Versioned legacy content uses one weapon name per station.
                stores.push_back(val.get<std::string>());
                continue;
            }
            if (!val.is_array()) {
                throw std::invalid_argument("default_loadout entries must be strings or arrays");
            }
            stores.reserve(val.size());
            for (const auto &store : val) {
                if (!store.is_string()) {
                    throw std::invalid_argument("default_loadout store references must be strings");
                }
                stores.push_back(store.get<std::string>());
            }
        }
    }
}

void parse_health_json_fields(const nlohmann::json &entry, UnitDefinition &def) {
    def.health = {100.0, 100.0};
    if (entry.contains("health")) {
        const auto &h = entry["health"];
        def.health.current_hp = h.value("current_hp", def.health.current_hp);
        def.health.max_hp = h.value("max_hp", def.health.max_hp);
    }
}

bool parse_sensor_and_sonar_json_fields(const nlohmann::json &entry, UnitDefinition &def,
                                        std::string *error) {
    def.has_sensor = false;
    def.sensor = make_unit_definition_default_sensor();
    def.mounted_sensors.mounts.clear();
    def.has_sonar = false;
    def.sonar = make_default_sonar_definition();
    def.mounted_sonars.mounts.clear();

    if (entry.contains("sensor_ref")) {
        def.sensor_ref = entry["sensor_ref"].get<std::string>();
        // Note: We don't set has_sensor=true here yet, because the sensor isn't inline.
        // The factory will handle the assembly.
    }
    if (entry.contains("sensor_refs") && entry["sensor_refs"].is_array()) {
        for (const auto &sensor_ref_json : entry["sensor_refs"]) {
            if (!sensor_ref_json.is_string()) continue;
            def.sensor_refs.push_back(sensor_ref_json.get<std::string>());
        }
    } else if (entry.contains("sensor")) {
        def.has_sensor = true;
        const auto &s = entry["sensor"];
        const std::string default_sensor_type =
            (def.type == UnitType::Aircraft || def.type == UnitType::C2Node) ? "Radar" : "Radar";
        parse_sensor_json_fields(s, &def.sensor, default_sensor_type);
    } else if (entry.contains("has_sensor")) {
        def.has_sensor = entry.value("has_sensor", def.has_sensor);
    }

    if (entry.contains("mounted_sensors") && entry["mounted_sensors"].is_array()) {
        for (const auto &mount_json : entry["mounted_sensors"]) {
            if (!mount_json.is_object()) continue;
            SensorMount mount{};
            mount.label = mount_json.value("label", "");
            mount.sensor = make_unit_definition_default_sensor();
            if (mount_json.contains("sensor") && mount_json["sensor"].is_object()) {
                parse_sensor_json_fields(mount_json["sensor"], &mount.sensor, "Radar");
            }
            def.mounted_sensors.mounts.push_back(mount);
        }
    }

    if (entry.contains("sonar") && entry["sonar"].is_object()) {
        def.has_sonar = true;
        if (!parse_sonar_json_fields(entry["sonar"], &def.sonar, error)) return false;
    }
    if (entry.contains("mounted_sonars") && entry["mounted_sonars"].is_array()) {
        for (const auto &mount_json : entry["mounted_sonars"]) {
            if (!mount_json.is_object()) continue;
            SonarMount mount{};
            mount.label = mount_json.value("label", "");
            mount.sonar = make_default_sonar_definition();
            if (mount_json.contains("sonar") && mount_json["sonar"].is_object()) {
                if (!parse_sonar_json_fields(mount_json["sonar"], &mount.sonar, error)) {
                    return false;
                }
            }
            def.mounted_sonars.mounts.push_back(mount);
        }
    }
    return true;
}

void parse_flight_model_json_fields(const nlohmann::json &entry, UnitDefinition &def) {
    def.flight_model = {};
    if (entry.contains("flight_model")) {
        def.has_flight_model = true;
        const auto &fm = entry["flight_model"];
        def.flight_model.max_speed = fm.value("max_speed", def.flight_model.max_speed);
        def.flight_model.min_speed = fm.value("min_speed", def.flight_model.min_speed);
        def.flight_model.max_turn_rate = fm.value("max_turn_rate", def.flight_model.max_turn_rate);
        def.flight_model.max_accel = fm.value("max_accel", def.flight_model.max_accel);
        def.flight_model.max_climb_rate =
            fm.value("max_climb_rate", def.flight_model.max_climb_rate);
        def.flight_model.max_g = fm.value("max_g", def.flight_model.max_g);
        def.flight_model.min_g = fm.value("min_g", -3.0); // Default to -3.0

        def.flight_model.takeoff_speed = fm.value("takeoff_speed", 80.0);
        def.flight_model.landing_speed = fm.value("landing_speed", 70.0);
        def.flight_model.taxi_turn_rate = fm.value("taxi_turn_rate", 15.0);
    }
}

void parse_landing_gear_json_fields(const nlohmann::json &entry, UnitDefinition &def) {
    def.landing_gear = {false, 0.02, 3.0, 2.0, 1.0, false, 5.0}; // Default Paved Only
    if (entry.contains("landing_gear")) {
        def.has_landing_gear = true;
        const auto &lg = entry["landing_gear"];
        def.landing_gear.can_use_unpaved =
            lg.value("can_use_unpaved", def.landing_gear.can_use_unpaved);
        def.landing_gear.rolling_friction_coeff =
            lg.value("rolling_friction_coeff", def.landing_gear.rolling_friction_coeff);
        def.landing_gear.max_load_factor =
            lg.value("max_load_factor", def.landing_gear.max_load_factor);
        def.landing_gear.contact_height_m =
            lg.value("contact_height_m", def.landing_gear.contact_height_m);
    }
}

void parse_score_json_fields(const nlohmann::json &entry, UnitDefinition &def) {
    def.score = {0.0, 0, 0, 0};
    if (entry.contains("score")) {
        const auto &sc = entry["score"];
        def.score.total_reward = sc.value("total_reward", def.score.total_reward);
        def.score.missiles_fired = sc.value("missiles_fired", def.score.missiles_fired);
        def.score.hits_landed = sc.value("hits_landed", def.score.hits_landed);
        def.score.kills_confirmed = sc.value("kills_confirmed", def.score.kills_confirmed);
    }
}

void parse_airframe_nested_tuning_json_fields(const nlohmann::json &af, UnitDefinition &def) {
    if (af.contains("tuning") && af["tuning"].is_object()) {
        def.airframe.has_tuning = true;
        def.airframe.tuning = flight_dynamics::default_aero_tuning();
        parse_aero_tuning_json_fields(af["tuning"], &def.airframe.tuning);
    }
}

void parse_aero_tuning_and_stall_state_json_fields(const nlohmann::json &entry,
                                                   UnitDefinition &def) {
    if (entry.contains("aero_tuning") && entry["aero_tuning"].is_object()) {
        def.airframe.has_tuning = true;
        if (!def.airframe.tuning.enabled) {
            def.airframe.tuning = flight_dynamics::default_aero_tuning();
        }
        parse_aero_tuning_json_fields(entry["aero_tuning"], &def.airframe.tuning);
    }
    if (entry.contains("stall_state") && entry["stall_state"].is_object()) {
        def.has_stall_state = true;
        parse_stall_state_json_fields(entry["stall_state"], &def.stall_state);
    }
}

void parse_naval_stores_json_fields(const nlohmann::json &entry, UnitDefinition &def) {
    if (entry.contains("naval_stores") && entry["naval_stores"].is_object()) {
        def.has_naval_stores = true;
        const auto &stores = entry["naval_stores"];
        def.naval_stores.fuel_units_current =
            stores.value("fuel_units_current", def.naval_stores.fuel_units_current);
        def.naval_stores.fuel_units_max =
            stores.value("fuel_units_max", def.naval_stores.fuel_units_max);
        def.naval_stores.missile_units_current =
            stores.value("missile_units_current", def.naval_stores.missile_units_current);
        def.naval_stores.missile_units_max =
            stores.value("missile_units_max", def.naval_stores.missile_units_max);
        def.naval_stores.dry_cargo_units_current =
            stores.value("dry_cargo_units_current", def.naval_stores.dry_cargo_units_current);
        def.naval_stores.dry_cargo_units_max =
            stores.value("dry_cargo_units_max", def.naval_stores.dry_cargo_units_max);
        def.naval_stores.can_receive_underway =
            stores.value("can_receive_underway", def.naval_stores.can_receive_underway);
        def.naval_stores.can_provide_underway =
            stores.value("can_provide_underway", def.naval_stores.can_provide_underway);
    }
}

void parse_naval_logistics_json_fields(const nlohmann::json &entry, UnitDefinition &def) {
    def.has_naval_logistics = false;
    def.naval_logistics = {};
    if (entry.contains("naval_logistics") && entry["naval_logistics"].is_object()) {
        def.has_naval_logistics = true;
        const auto &logistics = entry["naval_logistics"];
        def.naval_logistics.underway_replenishment_enabled = logistics.value(
            "underway_replenishment_enabled", def.naval_logistics.underway_replenishment_enabled);
        def.naval_logistics.min_separation_m =
            logistics.value("min_separation_m", def.naval_logistics.min_separation_m);
        def.naval_logistics.max_separation_m =
            logistics.value("max_separation_m", def.naval_logistics.max_separation_m);
        def.naval_logistics.max_relative_speed_mps =
            logistics.value("max_relative_speed_mps", def.naval_logistics.max_relative_speed_mps);
        def.naval_logistics.transfer_rate_fuel_units_per_s = logistics.value(
            "transfer_rate_fuel_units_per_s", def.naval_logistics.transfer_rate_fuel_units_per_s);
        def.naval_logistics.transfer_rate_missile_units_per_s =
            logistics.value("transfer_rate_missile_units_per_s",
                            def.naval_logistics.transfer_rate_missile_units_per_s);
        def.naval_logistics.transfer_rate_dry_cargo_units_per_s =
            logistics.value("transfer_rate_dry_cargo_units_per_s",
                            def.naval_logistics.transfer_rate_dry_cargo_units_per_s);
    }
}

void parse_naval_weapon_system_json_fields(const nlohmann::json &entry, UnitDefinition &def) {
    def.has_naval_weapon_system = false;
    def.naval_weapon_system.mounts.clear();
    if (entry.contains("naval_weapon_system") && entry["naval_weapon_system"].is_object()) {
        const auto &nws = entry["naval_weapon_system"];
        if (nws.contains("mounts") && nws["mounts"].is_array()) {
            def.has_naval_weapon_system = true;
            for (const auto &mount_json : nws["mounts"]) {
                if (!mount_json.is_object()) continue;
                NavalWeaponMountDefinition mount{};
                mount.mount_id = mount_json.value("mount_id", "");
                mount.weapon_type = parse_naval_weapon_type(mount_json.value("weapon_type", ""));
                mount.ready_count = mount_json.value("ready_count", 0);
                mount.max_ready_count = mount_json.value("max_ready_count", mount.ready_count);
                mount.ammo_per_shot = mount_json.value("ammo_per_shot", 1);
                mount.cooldown_s = mount_json.value("cooldown_s", 0.0);
                mount.last_fire_time = mount_json.value("last_fire_time", -1.0);
                mount.engagement_range_m = mount_json.value("engagement_range_m", 0.0);
                mount.projectile_speed_mps = mount_json.value("projectile_speed_mps", 0.0);
                mount.hit_probability = mount_json.value("hit_probability", 0.0);
                mount.damage_per_hit = mount_json.value("damage_per_hit", 0.0);
                mount.consumes_ready_count = mount_json.value("consumes_ready_count", true);
                mount.can_intercept_missiles = mount_json.value("can_intercept_missiles", false);
                mount.fire_control_channel = mount_json.value("fire_control_channel", "");
                mount.target_domain = mount_json.value("target_domain", "");
                mount.provenance_note = mount_json.value("provenance_note", "");
                def.naval_weapon_system.mounts.push_back(mount);
            }
        }
    }
}

void parse_embarked_air_ops_json_fields(const nlohmann::json &entry, UnitDefinition &def) {
    def.has_embarked_air_ops = false;
    def.embarked_air_ops = {};
    if (entry.contains("embarked_air_ops") && entry["embarked_air_ops"].is_object()) {
        def.has_embarked_air_ops = true;
        const auto &ops = entry["embarked_air_ops"];
        def.embarked_air_ops.helo_unit_name =
            ops.value("helo_unit_name", def.embarked_air_ops.helo_unit_name);
        def.embarked_air_ops.launch_altitude_m =
            ops.value("launch_altitude_m", def.embarked_air_ops.launch_altitude_m);
        def.embarked_air_ops.launch_offset_forward_m =
            ops.value("launch_offset_forward_m", def.embarked_air_ops.launch_offset_forward_m);
        def.embarked_air_ops.launch_offset_starboard_m =
            ops.value("launch_offset_starboard_m", def.embarked_air_ops.launch_offset_starboard_m);
        def.embarked_air_ops.recover_range_m =
            ops.value("recover_range_m", def.embarked_air_ops.recover_range_m);
        def.embarked_air_ops.relay_refresh_s =
            ops.value("relay_refresh_s", def.embarked_air_ops.relay_refresh_s);
        def.embarked_air_ops.max_sorties_per_cycle = std::max(
            0, ops.value("max_sorties_per_cycle", def.embarked_air_ops.max_sorties_per_cycle));
        const auto nonnegative_finite = [](double value, double fallback) {
            return std::isfinite(value) && value >= 0.0 ? value : fallback;
        };
        def.embarked_air_ops.launch_interval_s = nonnegative_finite(
            ops.value("launch_interval_s", def.embarked_air_ops.launch_interval_s), 0.0);
        def.embarked_air_ops.recovery_interval_s = nonnegative_finite(
            ops.value("recovery_interval_s", def.embarked_air_ops.recovery_interval_s), 0.0);
        def.embarked_air_ops.turnaround_time_s = nonnegative_finite(
            ops.value("turnaround_time_s", def.embarked_air_ops.turnaround_time_s), 0.0);
        def.embarked_air_ops.enabled = ops.value("enabled", true);
        def.embarked_air_ops.relay_oth_targeting =
            ops.value("relay_oth_targeting", def.embarked_air_ops.relay_oth_targeting);
    }
}

void parse_damage_component_dependencies_json_fields(const nlohmann::json &component_json,
                                                     DamageComponent &component) {
    if (component_json.contains("dependencies") && component_json["dependencies"].is_array()) {
        for (const auto &dependency_json : component_json["dependencies"]) {
            DamageComponentDependency dependency{};
            if (dependency_json.is_string()) {
                dependency.system = dependency_json.get<std::string>();
                dependency.target_system = dependency.system;
            } else if (dependency_json.is_object()) {
                dependency.target_system =
                    dependency_json.value("target_system", dependency_json.value("system", ""));
                dependency.system = dependency_json.value("system", dependency.target_system);
                if (dependency.target_system.empty()) {
                    dependency.target_system = dependency.system;
                }
                dependency.scale = dependency_json.value("scale", dependency.scale);
                dependency.edge_type = dependency_json.value("edge_type", dependency.edge_type);
                dependency.threshold = dependency_json.value("threshold", dependency.threshold);
                dependency.delay_s = dependency_json.value("delay_s", dependency.delay_s);
                dependency.direction = dependency_json.value("direction", dependency.direction);
                dependency.provenance = dependency_json.value("provenance", dependency.provenance);
            }
            if (dependency.system.empty()) {
                dependency.system = dependency.target_system;
            }
            if (dependency.target_system.empty()) {
                dependency.target_system = dependency.system;
            }
            if (dependency.system.empty() && dependency.target_system.empty()) {
                continue;
            }
            component.dependencies.push_back(dependency);
        }
    }
}

bool parse_damage_component_thresholds_and_failure_modes_json_fields(
    const nlohmann::json &component_json, DamageComponent &component, const std::string &unit_name,
    std::size_t hitbox_index, std::size_t component_index, std::string *error) {
    const std::string context = "unit '" + unit_name + "', damage_model.hitboxes[" +
                                std::to_string(hitbox_index) + "].components[" +
                                std::to_string(component_index) + "] ('" +
                                damage_component_key(component) + "')";
    const auto invalid = [&](const std::string &field, const nlohmann::json &value,
                             const std::string &reason) {
        if (error) {
            *error = context + "." + field + " " + reason + ": " + value.dump();
        }
        return false;
    };
    const auto validate_mode = [&](const std::string &field, const std::string &mode,
                                   const nlohmann::json &value) {
        if (!is_known_part_failure_mode(mode)) {
            return invalid(field, value, "names unknown failure mode '" + mode + "'");
        }
        return true;
    };

    if (component_json.contains("mechanism_thresholds") &&
        component_json["mechanism_thresholds"].is_object()) {
        for (const auto &[family, value] : component_json["mechanism_thresholds"].items()) {
            if (value.is_number()) {
                component.mechanism_threshold_scales[family] = value.get<double>();
            }
        }
    }
    if (component_json.contains("failure_modes")) {
        const auto &failure_modes_json = component_json["failure_modes"];
        if (failure_modes_json.is_array()) {
            std::size_t mode_index = 0;
            for (const auto &mode_json : failure_modes_json) {
                if (!mode_json.is_string()) {
                    return invalid("failure_modes[" + std::to_string(mode_index) + "]", mode_json,
                                   "must be a string failure mode");
                }
                const std::string mode = canonical_part_failure_mode(mode_json.get<std::string>());
                if (!validate_mode("failure_modes[" + std::to_string(mode_index) + "]", mode,
                                   mode_json)) {
                    return false;
                }
                component.failure_mode_weights[mode] =
                    std::max(component.failure_mode_weights[mode], 1.0);
                ++mode_index;
            }
        } else if (failure_modes_json.is_object()) {
            for (const auto &[mode_key, value] : failure_modes_json.items()) {
                if (!value.is_number()) {
                    return invalid("failure_modes[\"" + mode_key + "\"]", value,
                                   "must have a numeric weight");
                }
                const std::string mode = canonical_part_failure_mode(mode_key);
                if (!validate_mode("failure_modes[\"" + mode_key + "\"]", mode,
                                   nlohmann::json(mode_key))) {
                    return false;
                }
                component.failure_mode_weights[mode] = std::clamp(value.get<double>(), 0.0, 2.0);
            }
        } else {
            return invalid("failure_modes", failure_modes_json, "must be an array or object");
        }
    }

    if (component_json.contains("failure_mode_weights")) {
        if (!component_json["failure_mode_weights"].is_object()) {
            return invalid("failure_mode_weights", component_json["failure_mode_weights"],
                           "must be an object");
        }
        for (const auto &[mode_key, value] : component_json["failure_mode_weights"].items()) {
            if (!value.is_number()) {
                return invalid("failure_mode_weights[\"" + mode_key + "\"]", value,
                               "must have a numeric weight");
            }
            const std::string mode = canonical_part_failure_mode(mode_key);
            if (!validate_mode("failure_mode_weights[\"" + mode_key + "\"]", mode,
                               nlohmann::json(mode_key))) {
                return false;
            }
            component.failure_mode_weights[mode] = std::clamp(value.get<double>(), 0.0, 2.0);
        }
    }
    return true;
}

bool parse_damage_component_json_fields(const nlohmann::json &component_json, const Hitbox &hb,
                                        DamageComponent &component, const std::string &unit_name,
                                        std::size_t hitbox_index, std::size_t component_index,
                                        std::string *error) {
    component.name = component_json.value("name", "");
    component.system = component_json.value("system", component.name);
    component.redundancy_group_id = component_json.value("redundancy_group_id", "");
    parse_damage_component_dependencies_json_fields(component_json, component);
    if (component.system.empty()) {
        return false;
    }
    if (component_json.contains("offset") && component_json["offset"].is_array() &&
        component_json["offset"].size() >= 3) {
        component.offset_x = component_json["offset"][0];
        component.offset_y = component_json["offset"][1];
        component.offset_z = component_json["offset"][2];
    } else {
        component.offset_x = hb.offset_x;
        component.offset_y = hb.offset_y;
        component.offset_z = hb.offset_z;
    }
    if (component_json.contains("size") && component_json["size"].is_array() &&
        component_json["size"].size() >= 3) {
        component.dim_l = component_json["size"][0];
        component.dim_w = component_json["size"][1];
        component.dim_h = component_json["size"][2];
    } else {
        component.dim_l = hb.dim_l;
        component.dim_w = hb.dim_w;
        component.dim_h = hb.dim_h;
    }
    component.armor_mm = component_json.value("armor", hb.armor_mm);
    component.threshold_scale = component_json.value("threshold_scale", component.threshold_scale);
    if (!parse_damage_component_thresholds_and_failure_modes_json_fields(
            component_json, component, unit_name, hitbox_index, component_index, error)) {
        return false;
    }
    component.redundancy_group =
        component_json.value("redundancy_group", component.redundancy_group);
    component.redundancy_weight =
        component_json.value("redundancy_weight", component.redundancy_weight);
    component.critical = component_json.value("critical", component.critical);
    parse_damage_component_geometry_json_fields(component_json, &component);
    if (component.geometry_half_extents_m[0] <= 0.0 &&
        component.geometry_half_extents_m[1] <= 0.0 &&
        component.geometry_half_extents_m[2] <= 0.0) {
        component.geometry_half_extents_m = {{
            component.dim_l * 0.5,
            component.dim_w * 0.5,
            component.dim_h * 0.5,
        }};
    }
    return true;
}

bool parse_damage_hitbox_json_fields(const nlohmann::json &hb_json, Hitbox &hb,
                                     const std::string &unit_name, std::size_t hitbox_index,
                                     std::string *error) {
    if (hb_json.contains("offset") && hb_json["offset"].is_array() &&
        hb_json["offset"].size() >= 3) {
        hb.offset_x = hb_json["offset"][0];
        hb.offset_y = hb_json["offset"][1];
        hb.offset_z = hb_json["offset"][2];
    }

    if (hb_json.contains("size") && hb_json["size"].is_array() && hb_json["size"].size() >= 3) {
        hb.dim_l = hb_json["size"][0];
        hb.dim_w = hb_json["size"][1];
        hb.dim_h = hb_json["size"][2];
    }

    hb.armor_mm = hb_json.value("armor", 0.0);

    if (hb_json.contains("systems") && hb_json["systems"].is_array()) {
        for (const auto &sys : hb_json["systems"]) {
            hb.protected_systems.push_back(sys.get<std::string>());
        }
    }
    if (hb_json.contains("components") && hb_json["components"].is_array()) {
        std::size_t component_index = 0;
        for (const auto &component_json : hb_json["components"]) {
            if (!component_json.is_object()) {
                ++component_index;
                continue;
            }
            DamageComponent component{};
            if (!parse_damage_component_json_fields(component_json, hb, component, unit_name,
                                                    hitbox_index, component_index, error)) {
                return false;
            }
            hb.components.push_back(component);
            ++component_index;
        }
    }
    return true;
}

void parse_aircraft_vulnerability_json_fields(
    const nlohmann::json &dm, UnitDefinition &def,
    const VulnerabilityEvidenceDescriptorMap *vulnerability_descriptors) {
    def.has_aircraft_vulnerability = false;
    def.aircraft_vulnerability = {};
    if (dm.contains("vulnerability") && dm["vulnerability"].is_object()) {
        const auto &vuln = dm["vulnerability"];
        def.has_aircraft_vulnerability = true;
        def.aircraft_vulnerability.synthetic =
            vuln.value("synthetic", def.aircraft_vulnerability.synthetic);
        def.aircraft_vulnerability.calibrated =
            vuln.value("calibrated", def.aircraft_vulnerability.calibrated);
        def.aircraft_vulnerability.pk_authority =
            vuln.value("pk_authority", def.aircraft_vulnerability.pk_authority);
        def.aircraft_vulnerability.deterministic_fuze_authority =
            vuln.value("deterministic_fuze_authority",
                       def.aircraft_vulnerability.deterministic_fuze_authority);
        def.aircraft_vulnerability.provenance =
            vuln.value("provenance", def.aircraft_vulnerability.provenance);
        def.aircraft_vulnerability.evidence_dataset_ref =
            vuln.value("evidence_dataset_ref", def.aircraft_vulnerability.evidence_dataset_ref);
        def.aircraft_vulnerability.calibration_status =
            vuln.value("calibration_status", def.aircraft_vulnerability.calibration_status);
        const bool requested_pk_authority = def.aircraft_vulnerability.pk_authority;
        const bool requested_deterministic_fuze_authority =
            def.aircraft_vulnerability.deterministic_fuze_authority;
        const VulnerabilityEvidenceDescriptor *descriptor = find_vulnerability_evidence_descriptor(
            vulnerability_descriptors, def.aircraft_vulnerability);
        def.aircraft_vulnerability.evidence_dataset_valid =
            vulnerability_evidence_descriptor_is_calibrated_match(
                vulnerability_descriptors, def.aircraft_vulnerability, def.name);
        copy_vulnerability_descriptor_metadata(descriptor, &def.aircraft_vulnerability);
        if (!aircraft_vulnerability_has_calibrated_evidence(def.aircraft_vulnerability)) {
            def.aircraft_vulnerability.effect_scale_authority = false;
            def.aircraft_vulnerability.component_failure_probability_authority = false;
            def.aircraft_vulnerability.pk_authority = false;
            def.aircraft_vulnerability.deterministic_fuze_authority = false;
        } else {
            def.aircraft_vulnerability.pk_authority =
                requested_pk_authority && descriptor && descriptor->pk_authority;
            def.aircraft_vulnerability.deterministic_fuze_authority =
                requested_deterministic_fuze_authority && descriptor &&
                descriptor->deterministic_fuze_authority;
            copy_authoritative_vulnerability_rows(descriptor, &def.aircraft_vulnerability);
        }
        def.aircraft_vulnerability.blast_scale =
            vuln.value("blast_scale", def.aircraft_vulnerability.blast_scale);
        def.aircraft_vulnerability.fragmentation_scale =
            vuln.value("fragmentation_scale", def.aircraft_vulnerability.fragmentation_scale);
        def.aircraft_vulnerability.continuous_rod_scale =
            vuln.value("continuous_rod_scale", def.aircraft_vulnerability.continuous_rod_scale);
        def.aircraft_vulnerability.hit_to_kill_scale =
            vuln.value("hit_to_kill_scale", def.aircraft_vulnerability.hit_to_kill_scale);
        def.aircraft_vulnerability.nose_aspect_scale =
            vuln.value("nose_aspect_scale", def.aircraft_vulnerability.nose_aspect_scale);
        def.aircraft_vulnerability.beam_aspect_scale =
            vuln.value("beam_aspect_scale", def.aircraft_vulnerability.beam_aspect_scale);
        def.aircraft_vulnerability.tail_aspect_scale =
            vuln.value("tail_aspect_scale", def.aircraft_vulnerability.tail_aspect_scale);
        def.aircraft_vulnerability.high_closure_scale =
            vuln.value("high_closure_scale", def.aircraft_vulnerability.high_closure_scale);
        def.aircraft_vulnerability.low_closure_scale =
            vuln.value("low_closure_scale", def.aircraft_vulnerability.low_closure_scale);
        def.aircraft_vulnerability.near_miss_scale =
            vuln.value("near_miss_scale", def.aircraft_vulnerability.near_miss_scale);
        def.aircraft_vulnerability.direct_hit_scale =
            vuln.value("direct_hit_scale", def.aircraft_vulnerability.direct_hit_scale);
    }
}

bool parse_damage_model_json_fields(
    const nlohmann::json &entry, UnitDefinition &def,
    const VulnerabilityEvidenceDescriptorMap *vulnerability_descriptors, std::string *error) {
    if (entry.contains("damage_model") && entry["damage_model"].is_object()) {
        const auto &dm = entry["damage_model"];
        if (dm.contains("structural_topology_profile")) {
            const auto &profile = dm["structural_topology_profile"];
            if (!profile.is_string()) {
                if (error) {
                    *error = "damage_model.structural_topology_profile must be a string";
                }
                return false;
            }
            def.damage_model.structural_topology_profile = profile.get<std::string>();
        }
        if (def.damage_model.structural_topology_profile != kDefaultStructuralTopologyProfile &&
            def.damage_model.structural_topology_profile != kSplitSurfaceTopologyProfile) {
            if (error) {
                *error = "unknown damage_model.structural_topology_profile: " +
                         def.damage_model.structural_topology_profile;
            }
            return false;
        }
        if (dm.contains("hitboxes") && dm["hitboxes"].is_array()) {
            int hb_idx = 0;
            for (const auto &hb_json : dm["hitboxes"]) {
                Hitbox hb;
                hb.id = hb_idx++;
                if (!parse_damage_hitbox_json_fields(hb_json, hb, def.name, hb_idx - 1, error)) {
                    return false;
                }
                def.damage_model.hitboxes.push_back(hb);
            }
        }
        parse_aircraft_vulnerability_json_fields(dm, def, vulnerability_descriptors);
    }
    return true;
}

void parse_ammo_json_fields(const nlohmann::json &entry, UnitDefinition &def) {
    def.ammo = {0, 0};
    if (entry.contains("ammo")) {
        def.has_ammo = true;
        const auto &ammo = entry["ammo"];
        def.ammo.missiles_remaining = ammo.value("missiles_remaining", def.ammo.missiles_remaining);
        def.ammo.max_missiles = ammo.value("max_missiles", def.ammo.max_missiles);
    }
}

bool parse_missile_definition_json_fields(const nlohmann::json &entry, UnitDefinition &def,
                                          std::string *error) {
    if (def.type == UnitType::Missile) {
        def.has_missile_tuning = true;
        auto &missile_tuning = def.missile_tuning;
        missile_tuning.max_speed = def.flight_model.max_speed;
        missile_tuning.turn_rate = def.flight_model.max_turn_rate;
        missile_tuning.max_lateral_g = def.flight_model.max_g;
        if (!parse_pn_los_rate_source(entry, &missile_tuning.pn_los_rate_source, error)) {
            return false;
        }
        if (!parse_target_kinematics_estimator(entry, &missile_tuning.target_kinematics_estimator,
                                               error)) {
            return false;
        }
        if (!parse_capture_guidance_mode(entry, &missile_tuning.capture_guidance_mode, error)) {
            return false;
        }
        if (!validate_missile_discrimination_json_fields(entry, "missile", error)) {
            return false;
        }
        parse_missile_tuning_json_fields(entry, &missile_tuning);

        if (entry.contains("missile_tuning") && entry["missile_tuning"].is_object()) {
            if (!validate_missile_discrimination_json_fields(entry["missile_tuning"],
                                                             "missile_tuning", error)) {
                return false;
            }
            if (!parse_pn_los_rate_source(entry["missile_tuning"],
                                          &missile_tuning.pn_los_rate_source, error)) {
                return false;
            }
            if (!parse_target_kinematics_estimator(
                    entry["missile_tuning"], &missile_tuning.target_kinematics_estimator, error)) {
                return false;
            }
            if (!parse_capture_guidance_mode(entry["missile_tuning"],
                                             &missile_tuning.capture_guidance_mode, error)) {
                return false;
            }
            parse_missile_tuning_json_fields(entry["missile_tuning"], &missile_tuning);
        }
        if (entry.contains("guidance") && entry["guidance"].is_object()) {
            const auto &guidance = entry["guidance"];
            if (!validate_missile_discrimination_json_fields(guidance, "guidance", error)) {
                return false;
            }
            if (!parse_pn_los_rate_source(guidance, &missile_tuning.pn_los_rate_source, error)) {
                return false;
            }
            if (!parse_target_kinematics_estimator(
                    guidance, &missile_tuning.target_kinematics_estimator, error)) {
                return false;
            }
            if (!parse_capture_guidance_mode(guidance, &missile_tuning.capture_guidance_mode,
                                             error)) {
                return false;
            }
            parse_missile_tuning_json_fields(guidance, &missile_tuning);

            const std::string guidance_type = guidance.value("type", "");
            if (missile_tuning.seeker_type < 0) {
                if (guidance_type == "IR" || guidance_type == "Infrared") {
                    missile_tuning.seeker_type = static_cast<int>(SensorType::Infrared);
                } else if (guidance_type == "ActiveRadar" || guidance_type == "Radar") {
                    missile_tuning.seeker_type = static_cast<int>(SensorType::Radar);
                }
            }

            missile_tuning.seeker_lock_range =
                guidance.value("active_seek_range", missile_tuning.seeker_lock_range);
            missile_tuning.sensor_max_range =
                guidance.value("sensor_max_range", missile_tuning.sensor_max_range);
            missile_tuning.max_launch_off_boresight_deg =
                guidance.value("off_boresight_cap", missile_tuning.max_launch_off_boresight_deg);
            missile_tuning.min_launch_range_m =
                guidance.value("min_launch_range_m", missile_tuning.min_launch_range_m);
            missile_tuning.midcourse_datalink_supported = guidance.value(
                "midcourse_datalink_supported", missile_tuning.midcourse_datalink_supported);
            missile_tuning.lobl_required =
                guidance.value("lobl_required", missile_tuning.lobl_required);
            missile_tuning.seeker_decoy_rejection =
                guidance.value("decoy_rejection", missile_tuning.seeker_decoy_rejection);
            missile_tuning.seeker_resolution_cell_m =
                guidance.value("resolution_cell_m", missile_tuning.seeker_resolution_cell_m);
        }
        if (entry.contains("warhead") && entry["warhead"].is_object()) {
            if (!parse_warhead_json_fields(entry["warhead"], &missile_tuning, error)) {
                return false;
            }
        }
        if (entry.contains("fuze") && entry["fuze"].is_object()) {
            parse_fuze_json_fields(entry["fuze"], &missile_tuning);
        }
        if (entry.contains("fuse") && entry["fuse"].is_object()) {
            parse_fuze_json_fields(entry["fuse"], &missile_tuning);
        }
        if (entry.contains("sensor") && entry["sensor"].is_object()) {
            Sensor missile_sensor = make_unit_definition_default_sensor();
            const std::string default_sensor_type =
                missile_tuning.seeker_type == static_cast<int>(SensorType::Infrared) ? "Infrared"
                                                                                     : "Radar";
            parse_sensor_json_fields(entry["sensor"], &missile_sensor, default_sensor_type);
            def.has_sensor = true;
            def.sensor = missile_sensor;
            missile_tuning.sensor_max_range =
                entry["sensor"].value("max_range", missile_tuning.sensor_max_range);
            missile_tuning.sensor_fov_deg =
                entry["sensor"].value("fov_deg", missile_tuning.sensor_fov_deg);
            missile_tuning.sensor_scan_period =
                entry["sensor"].value("scan_period", missile_tuning.sensor_scan_period);
            missile_tuning.sensor_detection_prob =
                entry["sensor"].value("detection_prob", missile_tuning.sensor_detection_prob);
            missile_tuning.sensor_bearing_noise_std =
                entry["sensor"].value("bearing_noise_std", missile_tuning.sensor_bearing_noise_std);
            missile_tuning.sensor_range_noise_std =
                entry["sensor"].value("range_noise_std", missile_tuning.sensor_range_noise_std);
            missile_tuning.sensor_track_memory_s =
                entry["sensor"].value("track_memory_s", missile_tuning.sensor_track_memory_s);
            if (missile_tuning.seeker_type < 0) {
                missile_tuning.seeker_type = def.sensor.type;
            }
        } else if (missile_tuning.seeker_type >= 0 ||
                   std::isfinite(missile_tuning.sensor_max_range)) {
            def.has_sensor = true;
        }
        if (!validate_missile_tracker_gains(missile_tuning, error)) {
            return false;
        }
    }
    return true;
}

bool validate_and_parse_link_ew_json_fields(const nlohmann::json &obj, const char *section,
                                            bool &enable_terrain_los, bool &enable_jamming_sinr,
                                            double &tx_power_watts, double &sinr_threshold_db,
                                            double &receiver_noise_floor_watts,
                                            std::string *error) {
    for (const auto &[key, target] : std::array<std::pair<const char *, bool *>, 2>{
             {{"enable_terrain_los", &enable_terrain_los},
              {"enable_jamming_sinr", &enable_jamming_sinr}}}) {
        if (!obj.contains(key)) {
            continue;
        }
        const auto &value = obj.at(key);
        if (!value.is_boolean()) {
            if (error) {
                *error = std::string(section) + "." + key + " must be a boolean when authored";
            }
            return false;
        }
        *target = value.get<bool>();
    }
    const auto parse_double = [&](const char *key, double &target, const auto &predicate,
                                  const char *constraint) {
        if (!obj.contains(key)) {
            return true;
        }
        const auto &value = obj.at(key);
        if (value.is_number()) {
            const double parsed = value.get<double>();
            if (std::isfinite(parsed) && predicate(parsed)) {
                target = parsed;
                return true;
            }
        }
        if (error) {
            *error = std::string(section) + "." + key + " must be " + constraint + " when authored";
        }
        return false;
    };
    if (!parse_double(
            "tx_power_watts", tx_power_watts, [](double v) { return v > 0.0; },
            "finite and greater than 0")) {
        return false;
    }
    if (!parse_double(
            "sinr_threshold_db", sinr_threshold_db, [](double) { return true; }, "finite")) {
        return false;
    }
    if (!parse_double(
            "receiver_noise_floor_watts", receiver_noise_floor_watts,
            [](double v) { return v > 0.0; }, "finite and greater than 0")) {
        return false;
    }
    return true;
}

bool parse_command_link_json_fields(const nlohmann::json &entry, UnitDefinition &def,
                                    std::string *error) {
    def.command_link = {0.0, 0.0};
    if (entry.contains("command_link")) {
        if (!entry["command_link"].is_object()) {
            if (error) *error = "command_link must be a JSON object when authored";
            return false;
        }
        def.has_command_link = true;
        const auto &link = entry["command_link"];
        def.command_link.latency_s = link.value("latency_s", def.command_link.latency_s);
        def.command_link.drop_prob = link.value("drop_prob", def.command_link.drop_prob);
        if (!validate_and_parse_link_ew_json_fields(
                link, "command_link", def.command_link.enable_terrain_los,
                def.command_link.enable_jamming_sinr, def.command_link.tx_power_watts,
                def.command_link.sinr_threshold_db, def.command_link.receiver_noise_floor_watts,
                error)) {
            return false;
        }
    }
    return true;
}

bool parse_data_link_config_json_fields(const nlohmann::json &entry, UnitDefinition &def,
                                        std::string *error) {
    def.has_data_link_config = false;
    def.data_link_config = DataLink{};
    def.data_link_config.max_range_km = 500.0;
    if (entry.contains("data_link")) {
        if (!entry["data_link"].is_object()) {
            if (error) *error = "data_link must be a JSON object when authored";
            return false;
        }
        def.has_data_link = true;
        def.has_data_link_config = true;
        const auto &dl = entry["data_link"];
        if (dl.contains("max_range_km")) {
            const auto &v = dl.at("max_range_km");
            const double parsed = v.is_number() ? v.get<double>() : -1.0;
            if (!(v.is_number() && std::isfinite(parsed) && parsed > 0.0)) {
                if (error) *error = "data_link.max_range_km must be finite and greater than 0";
                return false;
            }
            def.data_link_config.max_range_km = parsed;
        }
        if (!validate_and_parse_link_ew_json_fields(
                dl, "data_link", def.data_link_config.enable_terrain_los,
                def.data_link_config.enable_jamming_sinr, def.data_link_config.tx_power_watts,
                def.data_link_config.sinr_threshold_db,
                def.data_link_config.receiver_noise_floor_watts, error)) {
            return false;
        }
    }
    return true;
}

bool validate_countermeasure_json_fields(const nlohmann::json &cms, std::string *error) {
    if (!cms.is_object()) {
        return true;
    }
    for (const char *key :
         {"chaff_rcs_m2", "flare_ir_intensity", "chaff_lifetime_s", "flare_lifetime_s"}) {
        if (!cms.contains(key)) {
            continue;
        }
        const auto &value = cms.at(key);
        const double parsed = value.is_number() ? value.get<double>() : 0.0;
        if (value.is_number() && std::isfinite(parsed) && parsed > 0.0) {
            continue;
        }
        if (error) {
            *error = std::string("countermeasures.") + key +
                     " must be finite and greater than 0 when authored";
        }
        return false;
    }
    for (const char *key :
         {"chaff_drag_coeff_per_s", "flare_drag_coeff_per_s", "flare_gravity_mps2"}) {
        if (!cms.contains(key)) {
            continue;
        }
        const auto &value = cms.at(key);
        const double parsed = value.is_number() ? value.get<double>() : -1.0;
        if (value.is_number() && std::isfinite(parsed) && parsed >= 0.0) {
            continue;
        }
        if (error) {
            *error = std::string("countermeasures.") + key +
                     " must be finite and greater than or equal to 0 when authored";
        }
        return false;
    }
    if (cms.contains("chaff_wind_coupling")) {
        const auto &value = cms.at("chaff_wind_coupling");
        const double parsed = value.is_number() ? value.get<double>() : -1.0;
        if (!(value.is_number() && std::isfinite(parsed) && parsed >= 0.0 && parsed <= 1.0)) {
            if (error) {
                *error = "countermeasures.chaff_wind_coupling must be finite and in [0, 1] when "
                         "authored";
            }
            return false;
        }
    }
    return true;
}

bool parse_jammer_bandwidth_mode_value(const nlohmann::json &value, JammerBandwidthMode &out) {
    if (value.is_string()) {
        const std::string text = value.get<std::string>();
        if (text == "LegacyCoverageFraction" || text == "legacy_coverage_fraction") {
            out = JammerBandwidthMode::LegacyCoverageFraction;
            return true;
        }
        if (text == "FixedTotalPowerPSD" || text == "fixed_total_power_psd") {
            out = JammerBandwidthMode::FixedTotalPowerPSD;
            return true;
        }
        return false;
    }
    if (value.is_number_integer() && !value.is_boolean()) {
        const int code = value.get<int>();
        if (code == static_cast<int>(JammerBandwidthMode::LegacyCoverageFraction)) {
            out = JammerBandwidthMode::LegacyCoverageFraction;
            return true;
        }
        if (code == static_cast<int>(JammerBandwidthMode::FixedTotalPowerPSD)) {
            out = JammerBandwidthMode::FixedTotalPowerPSD;
            return true;
        }
    }
    return false;
}

bool validate_jammer_json_fields(const nlohmann::json &jammer, std::string *error) {
    if (!jammer.is_object()) {
        return true;
    }

    const auto validate_number = [&](const char *key, const auto &predicate,
                                     const char *constraint) {
        if (!jammer.contains(key)) {
            return true;
        }
        const auto &value = jammer.at(key);
        if (value.is_number()) {
            const double parsed = value.get<double>();
            if (std::isfinite(parsed) && predicate(parsed)) {
                return true;
            }
        }
        if (error) {
            *error = std::string("jammer.") + key + " must be " + constraint + " when authored";
        }
        return false;
    };

    if (!validate_number(
            "burn_through_reference_m", [](double value) { return value > 0.0; },
            "finite and greater than 0")) {
        return false;
    }
    if (!validate_number(
            "spot_power_gain", [](double value) { return value > 0.0; },
            "finite and greater than 0")) {
        return false;
    }
    if (!validate_number("drfm_range_offset_m", [](double) { return true; }, "finite")) {
        return false;
    }
    if (!validate_number(
            "escort_cone_half_angle_deg",
            [](double value) { return value >= 0.0 && value <= 180.0; },
            "finite and in [0, 180]")) {
        return false;
    }
    if (jammer.contains("bandwidth_mode")) {
        JammerBandwidthMode parsed_mode = JammerBandwidthMode::LegacyCoverageFraction;
        if (!parse_jammer_bandwidth_mode_value(jammer.at("bandwidth_mode"), parsed_mode)) {
            if (error) {
                *error =
                    "jammer.bandwidth_mode must be 'LegacyCoverageFraction'/'FixedTotalPowerPSD' "
                    "(or integer 0/1) when authored";
            }
            return false;
        }
    }
    if (jammer.contains("max_continuous_transmit_s") || jammer.contains("cooldown_s")) {
        if (!jammer.contains("max_continuous_transmit_s")) {
            if (error)
                *error = "jammer.max_continuous_transmit_s must be authored with the "
                         "burst/cooldown group";
            return false;
        }
        if (!validate_number(
                "max_continuous_transmit_s", [](double value) { return value > 0.0; },
                "finite and greater than 0")) {
            return false;
        }
        if (!jammer.contains("cooldown_s")) {
            if (error) *error = "jammer.cooldown_s must be authored with the burst/cooldown group";
            return false;
        }
        if (!validate_number(
                "cooldown_s", [](double value) { return value >= 0.0; },
                "finite and greater than or equal to 0")) {
            return false;
        }
    }
    return true;
}

bool parse_electronic_warfare_json_fields(const nlohmann::json &entry, UnitDefinition &def,
                                          std::string *error) {
    if (entry.contains("rwr") && entry["rwr"].is_object()) {
        const auto &rwr = entry["rwr"];
        def.rwr_data.sensitivity_dbm = rwr.value("sensitivity_dbm", def.rwr_data.sensitivity_dbm);
    }

    if (entry.contains("jammer") && entry["jammer"].is_object()) {
        const auto &jammer = entry["jammer"];
        if (!validate_jammer_json_fields(jammer, error)) {
            return false;
        }
        def.jammer_data.rf_eirp_watts =
            jammer.value("rf_eirp_watts", def.jammer_data.rf_eirp_watts);
        def.jammer_data.rf_frequency_mhz =
            jammer.value("rf_frequency_mhz", def.jammer_data.rf_frequency_mhz);
        def.jammer_data.is_active = jammer.value("is_active", def.jammer_data.is_active);
        def.jammer_data.power_watts = jammer.value("power_watts", def.jammer_data.power_watts);
        def.jammer_data.bandwidth_mhz =
            jammer.value("bandwidth_mhz", def.jammer_data.bandwidth_mhz);
        def.jammer_data.effective_angle =
            jammer.value("effective_angle", def.jammer_data.effective_angle);
        def.jammer_data.burn_through_reference_m =
            jammer.value("burn_through_reference_m", def.jammer_data.burn_through_reference_m);
        def.jammer_data.spot_power_gain =
            jammer.value("spot_power_gain", def.jammer_data.spot_power_gain);
        def.jammer_data.drfm_range_offset_m =
            jammer.value("drfm_range_offset_m", def.jammer_data.drfm_range_offset_m);
        def.jammer_data.max_continuous_transmit_s =
            jammer.value("max_continuous_transmit_s", def.jammer_data.max_continuous_transmit_s);
        def.jammer_data.cooldown_s = jammer.value("cooldown_s", def.jammer_data.cooldown_s);
        if (jammer.contains("bandwidth_mode")) {
            JammerBandwidthMode parsed_mode = def.jammer_data.bandwidth_mode;
            (void)parse_jammer_bandwidth_mode_value(jammer.at("bandwidth_mode"), parsed_mode);
            def.jammer_data.bandwidth_mode = parsed_mode;
        }
        def.jammer_data.escort_cone_half_angle_deg =
            jammer.value("escort_cone_half_angle_deg", def.jammer_data.escort_cone_half_angle_deg);
        const std::string jammer_type = jammer.value("type", "NoiseBarrage");
        if (jammer_type == "NoiseSpot") {
            def.jammer_data.type = JammingType::NoiseSpot;
        } else if (jammer_type == "DeceptionDRFM") {
            def.jammer_data.type = JammingType::DeceptionDRFM;
        } else {
            def.jammer_data.type = JammingType::NoiseBarrage;
        }
    }

    if (entry.contains("countermeasures") && entry["countermeasures"].is_object()) {
        const auto &cms = entry["countermeasures"];
        if (!validate_countermeasure_json_fields(cms, error)) {
            return false;
        }
        def.cms_data.chaff_count = cms.value("chaff_count", def.cms_data.chaff_count);
        def.cms_data.flare_count = cms.value("flare_count", def.cms_data.flare_count);
        def.cms_data.release_interval =
            cms.value("release_interval", def.cms_data.release_interval);
        def.cms_data.last_release_time =
            cms.value("last_release_time", def.cms_data.last_release_time);
        def.cms_data.last_chaff_release_time =
            cms.value("last_chaff_release_time", def.cms_data.last_release_time);
        def.cms_data.last_flare_release_time =
            cms.value("last_flare_release_time", def.cms_data.last_release_time);
        def.cms_data.auto_mode = cms.value("auto_mode", def.cms_data.auto_mode);
        def.cms_data.chaff_rcs_m2 = cms.value("chaff_rcs_m2", def.cms_data.chaff_rcs_m2);
        def.cms_data.flare_ir_intensity =
            cms.value("flare_ir_intensity", def.cms_data.flare_ir_intensity);
        def.cms_data.chaff_lifetime_s =
            cms.value("chaff_lifetime_s", def.cms_data.chaff_lifetime_s);
        def.cms_data.flare_lifetime_s =
            cms.value("flare_lifetime_s", def.cms_data.flare_lifetime_s);
        def.cms_data.chaff_drag_coeff_per_s =
            cms.value("chaff_drag_coeff_per_s", def.cms_data.chaff_drag_coeff_per_s);
        def.cms_data.chaff_wind_coupling =
            cms.value("chaff_wind_coupling", def.cms_data.chaff_wind_coupling);
        def.cms_data.flare_drag_coeff_per_s =
            cms.value("flare_drag_coeff_per_s", def.cms_data.flare_drag_coeff_per_s);
        def.cms_data.flare_gravity_mps2 =
            cms.value("flare_gravity_mps2", def.cms_data.flare_gravity_mps2);
    }
    // An absent expendable signature/lifetime resolves to the historical
    // engineering default. Present values were validated above and are retained.
    def.cms_data.chaff_rcs_m2 =
        countermeasure_positive_or(def.cms_data.chaff_rcs_m2, kDefaultChaffRcsM2);
    def.cms_data.flare_ir_intensity =
        countermeasure_positive_or(def.cms_data.flare_ir_intensity, kDefaultFlareIrIntensity);
    def.cms_data.chaff_lifetime_s =
        countermeasure_positive_or(def.cms_data.chaff_lifetime_s, kDefaultChaffLifetimeS);
    def.cms_data.flare_lifetime_s =
        countermeasure_positive_or(def.cms_data.flare_lifetime_s, kDefaultFlareLifetimeS);

    if (entry.contains("esm") && entry["esm"].is_object()) {
        const auto &esm = entry["esm"];
        def.has_esm_data = true;
        def.esm_data.frequency_min_mhz =
            esm.value("frequency_min_mhz", def.esm_data.frequency_min_mhz);
        def.esm_data.frequency_max_mhz =
            esm.value("frequency_max_mhz", def.esm_data.frequency_max_mhz);
        def.esm_data.memory_s = esm.value("memory_s", def.esm_data.memory_s);
        def.esm_data.confirmation_scans =
            esm.value("confirmation_scans", def.esm_data.confirmation_scans);
        def.esm_data.require_rf_contract =
            esm.value("require_rf_contract", def.esm_data.require_rf_contract);
        def.esm_data.sensitivity_dbm = esm.value("sensitivity_dbm", def.esm_data.sensitivity_dbm);
        def.esm_data.max_detection_range_m =
            esm.value("max_detection_range_m", def.esm_data.max_detection_range_m);
        def.esm_data.classify_emitters =
            esm.value("classify_emitters", def.esm_data.classify_emitters);
    }
    return true;
}
} // namespace

// Validate only runtime-consumed RF and ESM declarations. An absent RF group is legacy.
bool validate_rf_emission(const nlohmann::json &node, const char *band_key, std::string *error) {
    if (!node.is_object()) return true;
    if (!node.contains("rf_eirp_watts") && !node.contains("rf_frequency_mhz") &&
        !node.contains("rf_bandwidth_mhz"))
        return true;
    for (const char *key : {"rf_eirp_watts", "rf_frequency_mhz", band_key}) {
        if (!node.contains(key) || !node[key].is_number() ||
            !std::isfinite(node[key].get<double>()) || node[key].get<double>() <= 0.0) {
            if (error)
                *error =
                    std::string(key) + " must be authored, finite and positive for RF emission";
            return false;
        }
    }
    if (std::string(band_key) == "bandwidth_mhz" && node.contains("rf_bandwidth_mhz")) {
        if (error) *error = "jammer RF emission uses bandwidth_mhz, not rf_bandwidth_mhz";
        return false;
    }
    return true;
}

bool validate_rf_content(const nlohmann::json &entry, std::string *error) {
    if (entry.contains("sensor") &&
        !validate_rf_emission(entry["sensor"], "rf_bandwidth_mhz", error))
        return false;
    if (entry.contains("mounted_sensors") && entry["mounted_sensors"].is_array()) {
        for (const auto &mount : entry["mounted_sensors"]) {
            if (mount.is_object() && mount.contains("sensor") &&
                !validate_rf_emission(mount["sensor"], "rf_bandwidth_mhz", error))
                return false;
        }
    }
    if (entry.contains("jammer") && !validate_rf_emission(entry["jammer"], "bandwidth_mhz", error))
        return false;
    if (!entry.contains("esm")) return true;
    const auto &esm = entry["esm"];
    if (!esm.is_object()) {
        if (error) *error = "esm must be an object";
        return false;
    }
    for (const char *key : {"frequency_min_mhz", "frequency_max_mhz", "memory_s",
                            "max_detection_range_m", "sensitivity_dbm"}) {
        if (esm.contains(key) &&
            (!esm[key].is_number() || !std::isfinite(esm[key].get<double>()) ||
             (std::string(key) != "sensitivity_dbm" && esm[key].get<double>() < 0.0))) {
            if (error)
                *error =
                    std::string(key) + " must be finite (and nonnegative except sensitivity_dbm)";
            return false;
        }
    }
    for (const char *key : {"classify_emitters", "require_rf_contract"}) {
        if (esm.contains(key) && !esm[key].is_boolean()) {
            if (error) *error = std::string(key) + " must be boolean";
            return false;
        }
    }
    if (esm.contains("confirmation_scans") &&
        (!esm["confirmation_scans"].is_number_integer() ||
         esm["confirmation_scans"].get<double>() < 1.0 ||
         esm["confirmation_scans"].get<double>() > std::numeric_limits<int>::max())) {
        if (error) *error = "confirmation_scans must be a positive int";
        return false;
    }
    const double lo = esm.value("frequency_min_mhz", 0.0), hi = esm.value("frequency_max_mhz", 0.0);
    if (!(lo == 0.0 && hi == 0.0) && !(hi > lo && lo > 0.0)) {
        if (error) *error = "ESM frequency bounds must both be zero or positive and ordered";
        return false;
    }
    if (esm.value("confirmation_scans", 1) > 1 && esm.value("memory_s", 0.0) <= 0.0) {
        if (error) *error = "ESM multiple confirmation scans require positive memory_s";
        return false;
    }
    return true;
}

// Helper to parse a single JSON object (unit definition)
bool parse_unit_json(
    const nlohmann::json &entry, UnitDefinition &def, std::string *error,
    const VulnerabilityEvidenceDescriptorMap *vulnerability_descriptors = nullptr) {
    if (!entry.contains("type") || !entry["type"].is_string()) {
        if (error) *error = "Unit entry missing string 'type'.";
        return false;
    }

    if (!validate_rf_content(entry, error)) return false;
    std::string type_str = entry["type"].get<std::string>();
    if (!parse_unit_type(type_str, &def.type) || def.type == UnitType::Unknown) {
        if (error) *error = "Unknown unit type: " + type_str;
        return false;
    }

    def.name = entry.value("name", type_str);
    def.has_ground_infantry_capability = false;
    def.ground_infantry_posture = {};
    double capability_max_speed_mps = 0.0;
    if (entry.contains("ground_infantry_capability")) {
        const auto &cap_json = entry["ground_infantry_capability"];
        if (cap_json.is_boolean()) {
            def.has_ground_infantry_capability = cap_json.get<bool>();
        } else if (cap_json.is_object()) {
            def.has_ground_infantry_capability = cap_json.value("enabled", true);
            if (cap_json.contains("max_speed_mps")) {
                if (!cap_json["max_speed_mps"].is_number()) {
                    if (error) {
                        *error = "ground_infantry_capability.max_speed_mps must be a number";
                    }
                    return false;
                }
                capability_max_speed_mps = cap_json["max_speed_mps"].get<double>();
                if (!ground_infantry_max_speed_authored_valid(capability_max_speed_mps)) {
                    if (error) {
                        *error =
                            "ground_infantry_capability.max_speed_mps must be finite and positive";
                    }
                    return false;
                }
            }
        } else {
            if (error) *error = "ground_infantry_capability must be a boolean or object";
            return false;
        }
    }
    def.has_ground_infantry_endurance = false;
    def.ground_infantry_endurance = {};
    if (entry.contains("ground_infantry_endurance")) {
        if (!parse_ground_infantry_endurance_json(entry["ground_infantry_endurance"],
                                                  &def.ground_infantry_endurance, error)) {
            return false;
        }
        def.has_ground_infantry_endurance = true;
    }
    if (entry.contains("ground_infantry_posture")) {
        if (!parse_ground_infantry_posture_json(entry["ground_infantry_posture"],
                                                &def.ground_infantry_posture, error)) {
            return false;
        }
    }
    if (capability_max_speed_mps > 0.0 && def.ground_infantry_posture.max_speed_mps == 0.0) {
        def.ground_infantry_posture.max_speed_mps = capability_max_speed_mps;
    }
    // Table-driven purely-mechanical direct top-level scalar reads
    // (content/detail/unit_definition_direct_fields.inc, I61 / T11 slice 4
    // bundle 2). The list is expanded at each field's original parse phase so
    // malformed multi-key input keeps the same fail-first order. Each active
    // expansion is token-identical to the previous hand-written statement.
#define EF_UNIT_DIRECT_EARLY_FIELD(cpp_type, name, default_value)                                  \
    def.name = entry.value(#name, default_value);
#define EF_UNIT_DIRECT_DATA_LINK_FIELD(cpp_type, name, default_value)
#include "content/detail/unit_definition_direct_fields.inc"
    def.has_stall_state = false;
    def.stall_state = {};
    def.has_missile_tuning = false;
    def.missile_tuning = {};

    parse_engine_json_fields(entry, def);
    parse_hardpoints_and_loadout_json_fields(entry, def);
    parse_health_json_fields(entry, def);
    if (!parse_sensor_and_sonar_json_fields(entry, def, error)) {
        return false;
    }

    def.has_flight_model = entry.value("has_flight_model", false);
    parse_flight_model_json_fields(entry, def);

    def.has_landing_gear = entry.value("has_landing_gear", false);
    parse_landing_gear_json_fields(entry, def);

    def.has_score = entry.value("has_score", true);
    parse_score_json_fields(entry, def);

    if (entry.contains("airframe")) {
        const auto &af = entry["airframe"];
        def.airframe.empty_mass_kg = af.value("empty_mass_kg", 0.0);
        def.airframe.max_fuel_kg = af.value("max_fuel_kg", 0.0);
        def.airframe.drag_coefficient = af.value("drag_coefficient", 0.02);
        def.airframe.reference_area = af.value("reference_area", 27.0);

        def.airframe.length_m = af.value("length_m", 15.0);
        def.airframe.wingspan_m = af.value("wingspan_m", 10.0);
        def.airframe.height_m = af.value("height_m", 5.0);
        def.airframe.configuration = af.value("configuration", "Conventional");
        parse_airframe_nested_tuning_json_fields(af, def);
    }
    parse_aero_tuning_and_stall_state_json_fields(entry, def);

    def.has_ship_platform = false;
    def.ship_platform = {};
    if (entry.contains("ship_platform") && entry["ship_platform"].is_object()) {
        def.has_ship_platform = true;
        const auto &sp = entry["ship_platform"];
        // Table-driven ShipPlatform inner scalar reads
        // (content/detail/ship_platform_fields.inc, T11 loader table-drive
        // bundle, this iteration). Expanded at the original seam in the
        // original read order so malformed multi-key input keeps the same
        // fail-first order; each expansion is token-identical to the previous
        // hand-written statement. The presence flag and sp binding above stay
        // hand-written.
#define EF_SHIP_PLATFORM_FIELD(cpp_type, name, default_value)                                      \
    def.ship_platform.name = sp.value(#name, def.ship_platform.name);
#include "content/detail/ship_platform_fields.inc"
    }

    def.has_submarine_platform = false;
    def.submarine_platform = {};
    if (entry.contains("submarine_platform") && entry["submarine_platform"].is_object()) {
        def.has_submarine_platform = true;
        const auto &sp = entry["submarine_platform"];
        // Table-driven SubmarinePlatform inner scalar reads
        // (content/detail/submarine_platform_fields.inc, T11 loader
        // table-drive bundle, this iteration). Expanded at the original seam
        // in the original read order so malformed multi-key input keeps the
        // same fail-first order; each expansion is token-identical to the
        // previous hand-written statement. The presence flag and sp binding
        // above stay hand-written.
#define EF_SUBMARINE_PLATFORM_FIELD(cpp_type, name, default_value)                                 \
    def.submarine_platform.name = sp.value(#name, def.submarine_platform.name);
#include "content/detail/submarine_platform_fields.inc"
    }

    def.has_naval_stores = false;
    def.naval_stores = {};
    parse_naval_stores_json_fields(entry, def);
    parse_naval_logistics_json_fields(entry, def);
    parse_naval_weapon_system_json_fields(entry, def);
    parse_embarked_air_ops_json_fields(entry, def);
    if (!parse_damage_model_json_fields(entry, def, vulnerability_descriptors, error)) {
        return false;
    }

    def.has_ammo = entry.value("has_ammo", false);
    parse_ammo_json_fields(entry, def);
    if (!parse_missile_definition_json_fields(entry, def, error)) {
        return false;
    }

    def.has_command_link = entry.value("has_command_link", false);
    if (!parse_command_link_json_fields(entry, def, error)) {
        return false;
    }

    def.has_data_link = entry.value("has_data_link", false);
#define EF_UNIT_DIRECT_EARLY_FIELD(cpp_type, name, default_value)
#define EF_UNIT_DIRECT_DATA_LINK_FIELD(cpp_type, name, default_value)                              \
    def.name = entry.value(#name, default_value);
#include "content/detail/unit_definition_direct_fields.inc"
    if (!parse_data_link_config_json_fields(entry, def, error)) {
        return false;
    }
    // Keep the EW suite edge available for the factory's deferred materialize
    // lookup.  The reference remains unresolved until spawn, but the parsed
    // name must survive the content pass so native EW components can be
    // attached to runtime units.
    def.ew_suite_ref = entry.value("ew_suite_ref", "");
    def.data_link_max_reports_per_update =
        std::max(0, entry.value("data_link_max_reports_per_update", 16));
    def.data_link_max_messages_per_update =
        entry.contains("data_link_max_messages_per_update")
            ? std::max(0, entry.value("data_link_max_messages_per_update",
                                      def.data_link_max_reports_per_update))
            : def.data_link_max_reports_per_update;

    if (!parse_electronic_warfare_json_fields(entry, def, error)) {
        return false;
    }

    return true;
}

bool parse_unit_document(const nlohmann::json &root, std::vector<UnitDefinition> &out_definitions,
                         std::string *error,
                         const VulnerabilityEvidenceDescriptorMap *vulnerability_descriptors) {
    // Support both single object and array "units"
    // Case 1: Root is array (legacy units_demo.json structure inside "units" key)
    if (root.contains("units") && root["units"].is_array()) {
        for (const auto &entry : root["units"]) {
            UnitDefinition def{};
            if (parse_unit_json(entry, def, error, vulnerability_descriptors)) {
                out_definitions.push_back(def);
            } else {
                return false;
            }
        }
    }
    // Case 2: Root IS the unit object (single file per unit)
    else if (root.contains("name") && root.contains("type")) {
        UnitDefinition def{};
        if (parse_unit_json(root, def, error, vulnerability_descriptors)) {
            out_definitions.push_back(def);
        } else {
            return false;
        }
    } else {
        if (error)
            *error =
                "Invalid unit definition JSON: expected 'units' array or a single unit object.";
        return false;
    }

    return true;
}

bool load_file(const std::string &path, std::vector<UnitDefinition> &out_definitions,
               std::string *error,
               const VulnerabilityEvidenceDescriptorMap *vulnerability_descriptors = nullptr) {
    std::ifstream file(path);
    if (!file.is_open()) {
        if (error) *error = "Failed to open unit definition file: " + path;
        return false;
    }

    nlohmann::json root;
    try {
        file >> root;
    } catch (const std::exception &ex) {
        if (error) *error = std::string("Failed to parse JSON: ") + ex.what();
        return false;
    }

    return parse_unit_document(root, out_definitions, error, vulnerability_descriptors);
}

void parse_vulnerability_evidence_descriptor(const nlohmann::json &root,
                                             VulnerabilityEvidenceDescriptor &descriptor) {
    descriptor.dataset_id = root.value("dataset_id", "");
    descriptor.schema_version = root.value("schema_version", "");
    descriptor.target_type = root.value("target_type", "");
    descriptor.weapon_family = normalize_warhead_family(root.value("weapon_family", ""));
    descriptor.aspect_bucket = root.value("aspect_bucket", "");
    descriptor.closure_bucket = root.value("closure_bucket", "");
    descriptor.miss_distance_bucket = root.value("miss_distance_bucket", "");
    descriptor.calibration_status = root.value("calibration_status", descriptor.calibration_status);
    descriptor.source_kind = root.value("source_kind", "");
    descriptor.source_ref = root.value("source_ref", "");
    descriptor.validation_artifact_ref = root.value("validation_artifact_ref", "");
    if (root.contains("validation_manifest") && root["validation_manifest"].is_object()) {
        const auto &manifest = root["validation_manifest"];
        descriptor.validation_manifest_schema_version = manifest.value("schema_version", "");
        descriptor.validation_status =
            manifest.value("validation_status", descriptor.validation_status);
        descriptor.validation_artifact_sha256 = manifest.value("validation_artifact_sha256", "");
        descriptor.validated_surrogate_model_ref =
            manifest.value("validated_surrogate_model_ref", "");
        descriptor.validation_benchmark_ref = manifest.value("validation_benchmark_ref", "");
        descriptor.validation_metrics_ref = manifest.value("validation_metrics_ref", "");
        descriptor.validation_acceptance_criteria_ref =
            manifest.value("validation_acceptance_criteria_ref", "");
        if (manifest.contains("validation_scope") && manifest["validation_scope"].is_object()) {
            const auto &scope = manifest["validation_scope"];
            descriptor.validation_scope_target_type = scope.value("target_type", "");
            descriptor.validation_scope_weapon_family =
                normalize_warhead_family(scope.value("weapon_family", ""));
            descriptor.validation_scope_aspect_bucket = scope.value("aspect_bucket", "");
            descriptor.validation_scope_closure_bucket = scope.value("closure_bucket", "");
            descriptor.validation_scope_miss_distance_bucket =
                scope.value("miss_distance_bucket", "");
        }
    }
    descriptor.provenance = root.value("provenance", "");
    descriptor.effect_scale_authority = root.value("effect_scale_authority", false);
    descriptor.component_failure_probability_authority =
        root.value("component_failure_probability_authority", false);
    descriptor.pk_authority = root.value("pk_authority", false);
    descriptor.deterministic_fuze_authority = false;
    if (root.contains("rows") && root["rows"].is_array()) {
        for (const auto &row_json : root["rows"]) {
            if (!row_json.is_object()) {
                continue;
            }
            AircraftVulnerabilityEvidenceRow row{};
            row.row_id = row_json.value("row_id", "");
            row.source_ref = row_json.value("source_ref", "");
            row.provenance = row_json.value("provenance", "");
            row.weapon_family =
                normalize_warhead_family(row_json.value("weapon_family", descriptor.weapon_family));
            row.aspect_bucket = row_json.value("aspect_bucket", descriptor.aspect_bucket);
            row.closure_bucket = row_json.value("closure_bucket", descriptor.closure_bucket);
            row.miss_distance_bucket =
                row_json.value("miss_distance_bucket", descriptor.miss_distance_bucket);
            row.component_name = row_json.value("component_name", "");
            row.component_system = row_json.value("component_system", "");
            row.component_redundancy_group_id = row_json.value("component_redundancy_group_id", "");
            row.family_scale = row_json.value("family_scale", row.family_scale);
            row.aspect_scale = row_json.value("aspect_scale", row.aspect_scale);
            row.closure_scale = row_json.value("closure_scale", row.closure_scale);
            row.miss_distance_scale =
                row_json.value("miss_distance_scale", row.miss_distance_scale);
            row.effect_scale = row_json.value("effect_scale", row.effect_scale);
            if (row_json.contains("component_failure_probability") &&
                row_json["component_failure_probability"].is_number()) {
                row.has_component_failure_probability = true;
                row.component_failure_probability =
                    row_json["component_failure_probability"].get<double>();
            }
            parse_optional_evidence_row_number(row_json, "min_fragment_energy_j",
                                               &row.has_min_fragment_energy_j,
                                               &row.min_fragment_energy_j);
            parse_optional_evidence_row_number(row_json, "max_fragment_energy_j",
                                               &row.has_max_fragment_energy_j,
                                               &row.max_fragment_energy_j);
            parse_optional_evidence_row_number(row_json, "min_fragment_areal_density_per_m2",
                                               &row.has_min_fragment_areal_density_per_m2,
                                               &row.min_fragment_areal_density_per_m2);
            parse_optional_evidence_row_number(row_json, "max_fragment_areal_density_per_m2",
                                               &row.has_max_fragment_areal_density_per_m2,
                                               &row.max_fragment_areal_density_per_m2);
            parse_optional_evidence_row_number(row_json, "min_penetration_margin",
                                               &row.has_min_penetration_margin,
                                               &row.min_penetration_margin);
            parse_optional_evidence_row_number(row_json, "max_penetration_margin",
                                               &row.has_max_penetration_margin,
                                               &row.max_penetration_margin);
            parse_optional_evidence_row_number(row_json, "min_blast_overpressure_kpa",
                                               &row.has_min_blast_overpressure_kpa,
                                               &row.min_blast_overpressure_kpa);
            parse_optional_evidence_row_number(row_json, "max_blast_overpressure_kpa",
                                               &row.has_max_blast_overpressure_kpa,
                                               &row.max_blast_overpressure_kpa);
            parse_optional_evidence_row_number(row_json, "min_blast_impulse_kpa_ms",
                                               &row.has_min_blast_impulse_kpa_ms,
                                               &row.min_blast_impulse_kpa_ms);
            parse_optional_evidence_row_number(row_json, "max_blast_impulse_kpa_ms",
                                               &row.has_max_blast_impulse_kpa_ms,
                                               &row.max_blast_impulse_kpa_ms);
            parse_optional_evidence_row_number(row_json, "min_blast_scaled_distance_m_kg13",
                                               &row.has_min_blast_scaled_distance_m_kg13,
                                               &row.min_blast_scaled_distance_m_kg13);
            parse_optional_evidence_row_number(row_json, "max_blast_scaled_distance_m_kg13",
                                               &row.has_max_blast_scaled_distance_m_kg13,
                                               &row.max_blast_scaled_distance_m_kg13);
            parse_optional_evidence_row_number(row_json, "min_rod_cut_margin",
                                               &row.has_min_rod_cut_margin,
                                               &row.min_rod_cut_margin);
            parse_optional_evidence_row_number(row_json, "max_rod_cut_margin",
                                               &row.has_max_rod_cut_margin,
                                               &row.max_rod_cut_margin);
            parse_optional_evidence_row_number(row_json, "min_surface_incidence_cos",
                                               &row.has_min_surface_incidence_cos,
                                               &row.min_surface_incidence_cos);
            parse_optional_evidence_row_number(row_json, "max_surface_incidence_cos",
                                               &row.has_max_surface_incidence_cos,
                                               &row.max_surface_incidence_cos);
            descriptor.rows.push_back(row);
        }
    }
}

VulnerabilityEvidenceDescriptorMap
load_vulnerability_evidence_descriptors(const std::string &root_path, bool *success,
                                        std::string *error) {
    if (success) {
        *success = true;
    }
    VulnerabilityEvidenceDescriptorMap descriptors;
    const fs::path base_path(root_path);
    if (!fs::is_directory(base_path)) {
        return descriptors;
    }

    const fs::path evidence_dir = base_path / "damage" / "vulnerability_evidence";
    if (!fs::is_directory(evidence_dir)) {
        return descriptors;
    }

    for (const auto &entry : fs::directory_iterator(evidence_dir)) {
        if (!entry.is_regular_file() || entry.path().extension() != ".json") {
            continue;
        }
        try {
            std::ifstream file(entry.path());
            if (!file.is_open()) {
                if (success) {
                    *success = false;
                }
                if (error) {
                    *error = "Failed to open vulnerability evidence descriptor: " +
                             entry.path().string();
                }
                return {};
            }
            nlohmann::json root;
            file >> root;
            if (!root.is_object()) {
                if (success) {
                    *success = false;
                }
                if (error) {
                    *error = "Invalid vulnerability evidence descriptor object: " +
                             entry.path().string();
                }
                return {};
            }
            VulnerabilityEvidenceDescriptor descriptor{};
            parse_vulnerability_evidence_descriptor(root, descriptor);
            if (descriptor.dataset_id.empty() || descriptor.target_type.empty()) {
                if (success) {
                    *success = false;
                }
                if (error) {
                    *error =
                        "Vulnerability evidence descriptor requires dataset_id and target_type: " +
                        entry.path().string();
                }
                return {};
            }
            descriptors[descriptor.dataset_id] = descriptor;
        } catch (const std::exception &ex) {
            if (success) {
                *success = false;
            }
            if (error) {
                *error = "Failed to load vulnerability evidence descriptor " +
                         entry.path().string() + ": " + ex.what();
            }
            return {};
        }
    }
    return descriptors;
}

bool parse_selected_unit_catalog_members(const std::vector<content::UnitCatalogMember> &members,
                                         std::vector<UnitDefinition> &out_definitions,
                                         std::string *error) {
    const auto reject = [&](std::string message) {
        if (error) *error = std::move(message);
        return false;
    };
    VulnerabilityEvidenceDescriptorMap evidence;
    for (const auto &member : members) {
        if (member.kind != "vulnerability_evidence") continue;
        const auto root = nlohmann::json::parse(member.bytes);
        if (!root.is_object()) return reject("evidence_object_required:" + member.path);
        VulnerabilityEvidenceDescriptor descriptor{};
        parse_vulnerability_evidence_descriptor(root, descriptor);
        if (descriptor.dataset_id.empty() || descriptor.target_type.empty()) {
            return reject("evidence_identity_required:" + member.path);
        }
        if (!evidence.emplace(descriptor.dataset_id, std::move(descriptor)).second) {
            return reject("evidence_identity_duplicate:" + member.path);
        }
    }
    std::vector<UnitDefinition> definitions;
    for (const auto &member : members) {
        if (member.kind != "unit_definitions") continue;
        const auto root = nlohmann::json::parse(member.bytes);
        const auto strict_reference_fields = [&](const nlohmann::json &entry) {
            if (!entry.is_object() || !entry.contains("name") || !entry["name"].is_string() ||
                entry["name"].get<std::string>().empty())
                return false;
            for (const auto *field : {"sensor_ref", "engine_ref", "ew_suite_ref"}) {
                if (entry.contains(field) &&
                    (!entry[field].is_string() || entry[field].get<std::string>().empty()))
                    return false;
            }
            if (entry.contains("sensor_refs")) {
                if (!entry["sensor_refs"].is_array()) return false;
                for (const auto &ref : entry["sensor_refs"]) {
                    if (!ref.is_string() || ref.get<std::string>().empty()) return false;
                }
                // The legacy mapper's array branch skips the inline sensor.
                if (entry.contains("sensor")) return false;
            }
            if (entry.contains("embarked_air_ops")) {
                const auto &ops = entry["embarked_air_ops"];
                if (!ops.is_object()) return false;
                if (ops.contains("helo_unit_name") &&
                    (!ops["helo_unit_name"].is_string() ||
                     ops["helo_unit_name"].get<std::string>().empty()))
                    return false;
            }
            if (entry.contains("default_loadout")) {
                if (!entry["default_loadout"].is_object()) return false;
                for (const auto &[station, stores] : entry["default_loadout"].items()) {
                    if (station.empty() || station.front() == '0' ||
                        station.find_first_not_of("0123456789") != std::string::npos)
                        return false;
                    if (stores.is_string()) {
                        if (stores.get<std::string>().empty()) return false;
                    } else if (stores.is_array() && !stores.empty()) {
                        for (const auto &store : stores) {
                            if (!store.is_string() || store.get<std::string>().empty())
                                return false;
                        }
                    } else
                        return false;
                }
            }
            // The legacy mapper currently does not interpret these fields.
            // Strict selection must not quietly claim to have closed them.
            return !entry.contains("rcs_profile_ref") && !entry.contains("rcs");
        };
        if (!root.is_object()) return reject("definition_document_invalid:" + member.path);
        if (root.contains("units")) {
            if (!root["units"].is_array() || root["units"].empty() || root.contains("name") ||
                root.contains("type"))
                return reject("definition_document_invalid:" + member.path);
            for (const auto &entry : root["units"]) {
                if (!strict_reference_fields(entry))
                    return reject("definition_reference_shape_invalid:" + member.path);
            }
        } else if (!strict_reference_fields(root)) {
            return reject("definition_reference_shape_invalid:" + member.path);
        }
        if (!parse_unit_document(root, definitions, error, &evidence)) {
            return false;
        }
    }
    if (definitions.empty()) return reject("definitions_required");
    namespace kernel = echelon_forge::kernel;
    kernel::DeclarationIndex index;
    const auto key = [](const std::string &name) {
        return kernel::DeclarationKey{"content.unit_definition", name, std::nullopt};
    };
    for (std::size_t i = 0; i < definitions.size(); ++i) {
        const auto &def = definitions[i];
        if (def.name.empty()) return reject("definition_name_required");
        const auto added =
            index.register_raw({key(def.name), std::to_string(static_cast<int>(def.type)),
                                "content.unit_catalog", std::nullopt, i});
        if (!added) return reject("definition_duplicate:" + def.name);
    }
    const auto frozen = index.freeze();
    if (!frozen) throw std::logic_error("unit catalog declaration freeze failed");
    std::vector<kernel::ExplicitReference> references;
    std::vector<std::string> nodes;
    std::vector<kernel::DependencyEdge> materialization_edges;
    for (const auto &def : definitions) {
        nodes.push_back(def.name);
        const auto add = [&](const std::string &slot, const std::string &target, UnitType type) {
            references.push_back({key(def.name), slot, key(target),
                                  std::to_string(static_cast<int>(type)), std::nullopt});
        };
        if (!def.sensor_ref.empty()) add("sensor", def.sensor_ref, UnitType::Sensor);
        for (std::size_t i = 0; i < def.sensor_refs.size(); ++i) {
            add("sensor:" + std::to_string(i), def.sensor_refs[i], UnitType::Sensor);
        }
        if (!def.engine_ref.empty()) add("engine", def.engine_ref, UnitType::Engine);
        if (!def.ew_suite_ref.empty()) add("ew", def.ew_suite_ref, UnitType::EWSuite);
        if (!def.rcs_profile_ref.empty()) add("rcs", def.rcs_profile_ref, UnitType::RCSProfile);
        for (const auto &[station, stores] : def.default_loadout) {
            for (std::size_t i = 0; i < stores.size(); ++i) {
                add("store:" + std::to_string(station) + ":" + std::to_string(i), stores[i],
                    UnitType::Missile);
            }
        }
        if (def.has_embarked_air_ops && def.embarked_air_ops.enabled &&
            !def.embarked_air_ops.helo_unit_name.empty()) {
            const auto &target = def.embarked_air_ops.helo_unit_name;
            add("embarked_air", target, UnitType::Aircraft);
            materialization_edges.push_back({target, def.name});
        }
        if (def.has_aircraft_vulnerability &&
            !def.aircraft_vulnerability.evidence_dataset_ref.empty()) {
            const auto found = evidence.find(def.aircraft_vulnerability.evidence_dataset_ref);
            if (found == evidence.end() || found->second.target_type != def.name) {
                return reject("evidence_dependency_missing_or_wrong_target:" + def.name);
            }
        }
    }
    const auto bound = kernel::bind_explicit(frozen.value(), references);
    if (!bound.valid()) {
        return reject("definition_dependency_invalid:" + bound.issues.front().consumer.local_id +
                      ":" + bound.issues.front().slot);
    }
    // Only recursively materialized children need a DAG; ordinary name relations
    // are not automatically execution dependencies.
    if (!kernel::order_dependencies(nodes, materialization_edges).valid()) {
        return reject("materialization_cycle");
    }
    out_definitions = std::move(definitions);
    return true;
}

namespace content_compile {

// Parse pass (ContentCompile stage 1). This is the historical
// load_unit_definitions_json traversal body relocated verbatim behind a declared
// pass boundary: same directory-vs-single-file dispatch, the same
// vulnerability-evidence descriptor pre-load, the same recursive walk with the
// immediate-parent skip of damage/vulnerability_evidence/, the same first-failure
// error strings, and the same outer guard that catches only
// fs::filesystem_error (so std::stoi / get<std::string> throws still escape
// uncaught, exactly as before -- the unified error surface is a later slice).
// Explicit observability helpers are independent of this behavior-bearing parse.
bool parse_pass(const std::string &path, std::vector<UnitDefinition> &out_definitions,
                std::string *error) {
    try {
        if (fs::is_directory(path)) {
            const fs::path vulnerability_evidence_dir =
                fs::path(path) / "damage" / "vulnerability_evidence";
            bool vulnerability_descriptors_loaded = true;
            const VulnerabilityEvidenceDescriptorMap vulnerability_descriptors =
                load_vulnerability_evidence_descriptors(path, &vulnerability_descriptors_loaded,
                                                        error);
            if (!vulnerability_descriptors_loaded) {
                return false;
            }

            for (const auto &entry : fs::recursive_directory_iterator(path)) {
                if (!entry.is_regular_file() || entry.path().extension() != ".json") {
                    continue;
                }
                if (entry.path().parent_path() == vulnerability_evidence_dir) {
                    continue;
                }
                std::string file_error;
                if (!load_file(entry.path().string(), out_definitions, &file_error,
                               &vulnerability_descriptors)) {
                    if (error) {
                        *error = "Failed to load file " + entry.path().string() + ": " +
                                 (file_error.empty() ? "unknown error" : file_error);
                    }
                    return false;
                }
            }
        } else if (!load_file(path, out_definitions, error)) {
            return false;
        }
    } catch (const fs::filesystem_error &ex) {
        if (error) {
            *error = std::string("Failed to traverse unit definition path: ") + ex.what();
        }
        return false;
    }

    return true;
}

} // namespace content_compile

bool load_unit_definitions_json(const std::string &path,
                                std::vector<UnitDefinition> &out_definitions, std::string *error) {
    // Only parsing affects the maintained load result. Explicit callers can
    // request structural diagnostics or a deferred-reference report separately;
    // normal loading no longer allocates raw entries or discards those reports.
    // Preserve transactional publication, existing failure/error behavior and
    // deferred reference resolution at the independent materialization boundary.
    std::vector<UnitDefinition> loaded_definitions;
    if (!content_compile::parse_pass(path, loaded_definitions, error)) {
        return false;
    }

    out_definitions.insert(out_definitions.end(), loaded_definitions.begin(),
                           loaded_definitions.end());
    return true;
}
