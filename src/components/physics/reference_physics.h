#pragma once

#include "components/basic/environment_data.h"

#include <cstdint>
#include <optional>
#include <string>

namespace runtime::mechanisms::reference_physics {

// The native parameter digest covers the supplied *spelling*, not a number
// round trip. The only selected artifact is byte-identical to the owner's
// pinned room package. Retain that selection separately from graph identity.
struct BindingSource {
    std::string graph_id;
    std::string parameter_overrides_json;
    bool selected_room_artifact = false;
    bool operator==(const BindingSource &) const = default;
};

// Immutable owner-admitted entity parameters/identity. These are not providers,
// executable graph descriptors, or an alternate runtime dispatch surface.
struct ThermalModel {
    double conductance_w_per_k = 500.0;
    double thermal_capacity_j_per_k = 120000.0;
    double initial_temperature_k = 285.15;
    double heater_power_w = 0.0;
    std::string binding_id;
    std::string graph_identity_digest;
    std::string parameter_overrides_sha256;
    std::string identity_digest;
    BindingSource source;
    bool operator==(const ThermalModel &) const = default;
};

struct ThermalState {
    double temperature_k = 285.15;
    std::uint64_t publication_index = 0;
    // Derived from the actual accepted native publication window, committed
    // alongside its version and temperature. The initializer is not a
    // numerical publication and has no previous interval.
    std::optional<double> last_publication_interval_seconds = std::nullopt;
};

// Step scratch is entity-local, never the published state. Only the final
// publish system commits after validating every entity's pending candidate.
struct ThermalWorkspace {
    double dt_seconds = 0.0;
    double ambient_temperature_k = 0.0;
    double wall_heat_flow_w = 0.0;
    double candidate_temperature_k = 0.0;
    std::uint64_t previous_publication_index = 0;
    double previous_temperature_k = 0.0;
    std::optional<double> previous_publication_interval_seconds = std::nullopt;
    bool sample_ready = false;
    bool flow_ready = false;
    bool candidate_ready = false;
    // Immutable sampled binding/configuration and actual native window. These
    // are disposable preconditions, not an independently evolving model copy.
    ThermalModel source_model;
    Vec3 source_position{};
    double window_time_s = 0.0;
};

struct MotionModel {
    double drag_coefficient_kg_per_s = 2.0;
    double mass_kg = 10.0;
    std::string binding_id;
    std::string graph_identity_digest;
    std::string parameter_overrides_sha256;
    std::string identity_digest;
    BindingSource source;
    bool operator==(const MotionModel &) const = default;
};

struct MotionState {
    Vec3 position{};
    Vec3 velocity{};
    std::uint64_t publication_index = 0;
};

struct MotionWorkspace {
    double dt_seconds = 0.0;
    Vec3 wind_velocity_mps{};
    Vec3 force_n{};
    Vec3 candidate_position{};
    Vec3 candidate_velocity{};
    std::uint64_t previous_publication_index = 0;
    bool sample_ready = false;
    bool force_ready = false;
    bool candidate_ready = false;
    MotionModel source_model;
    Vec3 previous_position{}, previous_velocity{};
    Vec3 source_position{}, source_velocity{};
    double window_time_s = 0.0;
};

// A persistent world singleton. Callbacks record the first failure instead of
// throwing across Flecs. The kernel consumes it after progress and applies its
// existing fail-stop/batch poison contract; reset owns clearing it.
struct FailureState {
    // Set before best-effort diagnostic formatting, including allocation faults.
    bool failed = false;
    std::string reason;
    std::uint64_t failed_entity_id = 0;
    // Reset clears the high-water mark. A branch restores it with the native
    // clock; a prepared but unpublished window is never a checkpoint.
    std::optional<double> last_publication_time_s;
    bool window_open = false;
};

// Owner token payload, not an eighth ECS component and not a graph executor.
struct ReferencePhysicsSpawnPlan {
    std::optional<ThermalModel> thermal;
    std::optional<MotionModel> motion;
};

} // namespace runtime::mechanisms::reference_physics
