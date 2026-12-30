#pragma once

#include <flecs.h>

void register_aerodynamics_system(flecs::world &ecs);

namespace aerodynamics {
void require_quiescent(const flecs::world &world);
void require_resettable(const flecs::world &world);
void reset_execution(flecs::world &world);
} // namespace aerodynamics
