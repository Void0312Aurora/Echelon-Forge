#pragma once

#include <flecs.h>

#include <cstdint>

#include "components/basic/common.h"

const Alliance *referenced_entity_alliance(flecs::world world, std::uint64_t entity_id);

void register_track_manager_system(flecs::world &ecs);
