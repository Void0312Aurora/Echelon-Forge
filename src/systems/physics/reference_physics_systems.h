#pragma once

#include "components/physics/reference_physics.h"

#include <flecs.h>

namespace runtime::mechanisms::reference_physics {

// Installed only by the selected native contribution profile. These six fixed
// systems lower the three exact known graphs; they do not interpret graph JSON.
void register_sample_environment(flecs::world &ecs);
void register_thermal_flow(flecs::world &ecs);
void register_thermal_integrate(flecs::world &ecs);
void register_motion_force(flecs::world &ecs);
void register_motion_integrate(flecs::world &ecs);
void register_publish(flecs::world &ecs);

} // namespace runtime::mechanisms::reference_physics
