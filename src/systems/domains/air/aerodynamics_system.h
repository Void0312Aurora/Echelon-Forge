#pragma once

#include <flecs.h>

#include "systems/core/publication_latch.h"

void register_aerodynamics_system(flecs::world &ecs);

namespace aerodynamics {
void require_quiescent(const flecs::world &world);
[[nodiscard]] runtime::systems::PublicationLatch *prepare_reset(const flecs::world &world);
} // namespace aerodynamics
