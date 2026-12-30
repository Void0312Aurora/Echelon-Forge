#pragma once

#include <flecs.h>

void register_sensor_system(flecs::world &ecs);

namespace sensor_scan {
void require_quiescent(const flecs::world &world);
void require_resettable(const flecs::world &world);
void reset_execution(flecs::world &world);
} // namespace sensor_scan
