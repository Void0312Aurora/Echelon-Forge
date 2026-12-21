#pragma once

#include <nlohmann/json.hpp>

namespace runtime::contracts::legacy_snapshot_migrator {

// Normalizes the retired N-1 Sensor reflection shape (which previously emitted
// a synthetic `enforce_radar_horizon` boolean slot ahead of enable_ducting /
// sea_clutter_enabled / bearing_only). Current RF shapes must never accept the
// retired field as a way to bypass strict schema checks.
[[nodiscard]] bool normalize_legacy_sensor_reflection(nlohmann::json &sensor);

// Applies N-1 legacy sensor normalization across all entities and MountedSensors
// entries in a decoded world snapshot document before strict validation.
[[nodiscard]] bool normalize_legacy_ecs_sensors(nlohmann::json &document);

} // namespace runtime::contracts::legacy_snapshot_migrator
