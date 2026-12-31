#pragma once

#include <flecs.h>

#include "systems/core/publication_latch.h"

// Prepare the complete matched AeroState population before publishing any row.
// Existing aerodynamic equations/canonicalization and stage identity are retained.
void register_aero_state_system(flecs::world &ecs);

namespace aero_state {
// Callback health belongs to this system incarnation, not transferable State.
// A latched failure requires episode reset; healthy history remains in AeroState.
void require_quiescent(const flecs::world &world);
[[nodiscard]] runtime::systems::PublicationLatch *prepare_reset(const flecs::world &world);
} // namespace aero_state
