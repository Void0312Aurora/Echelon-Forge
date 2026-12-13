#include "core/engine/legacy_snapshot_migrator.h"

namespace runtime::contracts::legacy_snapshot_migrator {

bool normalize_legacy_sensor_reflection(nlohmann::json &sensor) {
    if (!sensor.is_object() || !sensor.contains("enforce_radar_horizon")) {
        return true;
    }
    for (const char *key :
         {"enforce_radar_horizon", "enable_ducting", "sea_clutter_enabled", "bearing_only"}) {
        if (!sensor.contains(key) || !sensor[key].is_boolean()) {
            return false;
        }
    }
    for (const char *key : {"rf_eirp_watts", "rf_frequency_mhz", "rf_bandwidth_mhz"}) {
        if (sensor.contains(key)) {
            return false;
        }
    }
    const bool enable = sensor["enforce_radar_horizon"].get<bool>();
    const bool sea = sensor["enable_ducting"].get<bool>();
    const bool bearing = sensor["sea_clutter_enabled"].get<bool>();
    sensor.erase("enforce_radar_horizon");
    sensor["enable_ducting"] = enable;
    sensor["sea_clutter_enabled"] = sea;
    sensor["bearing_only"] = bearing;
    return true;
}

bool normalize_legacy_ecs_sensors(nlohmann::json &document) {
    if (!document.is_object() || !document.contains("results") || !document["results"].is_array()) {
        return false;
    }
    for (auto &result : document.at("results")) {
        if (!result.is_object() || !result.contains("components") ||
            !result["components"].is_object()) {
            return false;
        }
        auto &components = result["components"];
        if (components.contains("Sensor") &&
            !normalize_legacy_sensor_reflection(components["Sensor"])) {
            return false;
        }
        if (components.contains("MountedSensors") && components["MountedSensors"].is_object() &&
            components["MountedSensors"].contains("mounts") &&
            components["MountedSensors"]["mounts"].is_array()) {
            for (auto &mount : components["MountedSensors"]["mounts"]) {
                if (mount.is_object() && mount.contains("sensor") &&
                    !normalize_legacy_sensor_reflection(mount["sensor"])) {
                    return false;
                }
            }
        }
    }
    return true;
}

} // namespace runtime::contracts::legacy_snapshot_migrator
