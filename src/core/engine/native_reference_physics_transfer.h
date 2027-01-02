#pragma once

#include "components/physics/reference_physics.h"

#include <flecs.h>
#include <nlohmann/json_fwd.hpp>

#include <cstddef>
#include <cstdint>
#include <optional>
#include <vector>

// Private extension of the native world codec, selected only after kernel
// profile admission. Never register reference-only ECS types in a default world.
namespace runtime::contracts::reference_transfer {

namespace physics = runtime::mechanisms::reference_physics;

struct Body {
    std::size_t row;
    physics::ReferencePhysicsSpawnPlan model;
    physics::ThermalState thermal;
    physics::MotionState motion;
};

struct Publication {
    std::optional<double> last_time_s;
    std::int64_t frame_count;
    double time_step;
    std::vector<Body> bodies;
};

void require_quiescent(flecs::world &world);
void capture(flecs::world &world, double time_step, nlohmann::json &document);
[[nodiscard]] Publication stage(const nlohmann::json &document);
void install(flecs::world &world, const std::vector<flecs::entity> &entities,
             Publication &&publication);

} // namespace runtime::contracts::reference_transfer
