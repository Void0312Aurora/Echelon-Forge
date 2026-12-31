#pragma once

#include <flecs.h>

#include "systems/core/publication_latch.h"

/**
 * ForceSystem
 *
 * Prepares gravity and commanded thrust for the complete matched population,
 * then publishes its ForceAccumulator contribution. Aero lift/drag and ground
 * contact remain separate contributors with their own publication contracts.
 */
void register_force_system(flecs::world &ecs);

namespace force_projection {
void require_quiescent(const flecs::world &world);
[[nodiscard]] runtime::systems::PublicationLatch *prepare_reset(const flecs::world &world);
} // namespace force_projection
