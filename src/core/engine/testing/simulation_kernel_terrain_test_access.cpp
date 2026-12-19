#include "core/engine/testing/simulation_kernel_terrain_test_access.h"

#include "core/engine/simulation_kernel.h"
#include "models/environment/testing/default_environment_test_access.h"

bool SimulationKernelTerrainTestAccess::replace_raster(SimulationKernel &kernel,
                                                       environment::TerrainRasterData data) {
    auto guard = kernel.acquire_composition_operation();
    kernel.ensure_active("testing_replace_terrain_raster");
    auto *model = kernel.environment_model();
    if (model == nullptr ||
        !environment::DefaultEnvironmentTestAccess::replace_raster(*model, std::move(data))) {
        return false;
    }
    kernel.world_state_mutated_ = true;
    return true;
}

bool SimulationKernelTerrainTestAccess::world_state_mutated(const SimulationKernel &kernel) {
    auto guard = kernel.acquire_composition_operation();
    kernel.ensure_active("testing_terrain_mutation_state");
    return kernel.world_state_mutated_;
}

void SimulationKernelTerrainTestAccess::clear_world_state_mutated(SimulationKernel &kernel) {
    auto guard = kernel.acquire_composition_operation();
    kernel.ensure_active("testing_clear_terrain_mutation_state");
    kernel.world_state_mutated_ = false;
}
