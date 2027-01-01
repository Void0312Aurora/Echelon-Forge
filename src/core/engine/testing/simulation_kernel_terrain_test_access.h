#pragma once

#ifndef EF_ENVIRONMENT_TESTING
#error "Terrain test access requires the source-test target definition"
#endif

#include "models/environment/default_environment_resources.h"

class SimulationKernel;
struct DefaultEnvironmentSnapshot;

class SimulationKernelTerrainTestAccess {
  public:
    static bool replace_raster(SimulationKernel &kernel, environment::TerrainRasterData data);
    static bool world_state_mutated(const SimulationKernel &kernel);
    static void clear_world_state_mutated(SimulationKernel &kernel);
    static DefaultEnvironmentSnapshot snapshot(const SimulationKernel &kernel);
};
