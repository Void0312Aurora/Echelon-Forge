#pragma once

#include <flecs.h>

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
void require_resettable(const flecs::world &world);
void reset_execution(flecs::world &world);
} // namespace force_projection
