#pragma once

#include <flecs.h>
#include <cstdint>

namespace runtime::contracts::entity_transfer {

// Existing SimObject history policy: a reference to a retired generation in
// the local allocation range becomes unbound. Never strip a generation to
// look up a replacement. A live escape or out-of-range index is not history.
[[nodiscard]] inline bool retired_in_range(const ecs_world_t *world, std::uint64_t raw) {
    if (world == nullptr || raw == 0 || ecs_is_alive(world, raw)) return false;
    const auto index = static_cast<std::uint32_t>(raw);
    return index > 0 && index <= static_cast<std::uint32_t>(ecs_get_max_id(world));
}

} // namespace runtime::contracts::entity_transfer
