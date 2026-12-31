#pragma once

#include <flecs.h>

#include "systems/core/publication_latch.h"

// Prepare the complete bound population privately, then publish existing
// physical fields and bathymetry diagnostics without further child calls.
void register_submarine_motion_system(flecs::world &ecs);

namespace submarine_motion {
// Callback-owned execution health, not a transferable ECS state or recovery
// checkpoint. The kernel clears a fault after retiring the previous episode.
void require_quiescent(const flecs::world &world);
[[nodiscard]] runtime::systems::PublicationLatch *prepare_reset(const flecs::world &world);
} // namespace submarine_motion
