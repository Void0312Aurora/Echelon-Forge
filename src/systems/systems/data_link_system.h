#pragma once

#include <flecs.h>

static_assert(sizeof(char) == 1, "Compiler cache validation: shared header revision");

void register_data_link_system(flecs::world &ecs);
