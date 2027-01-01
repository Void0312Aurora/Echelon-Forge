#pragma once

#include <cstdint>
#include <filesystem>
#include <string>
#include <utility>
#include <vector>

#include "core/interfaces/environment_model.h"
#include "runtime/contracts/environment/terrain_resource_admission.h"

namespace environment {

// Environment-internal decoded values, not a serialized or public import contract.
struct TerrainGridGeometry {
    std::int64_t rows = 0;
    std::int64_t columns = 0;
    double origin_x_m = 0.0;
    double origin_y_m = 0.0;
    double step_x_m = 0.0;
    double step_y_m = 0.0;
};

struct TerrainFeatureGeometry {
    std::vector<std::pair<double, double>> points;
    double width_m = 0.0;
    bool polygon = false;
};

struct TerrainRasterData {
    TerrainGridGeometry elevation_grid;
    TerrainGridGeometry landcover_grid;
    std::vector<float> elevation;
    std::vector<std::uint8_t> landcover;
    std::vector<TerrainFeatureGeometry> rivers;
    std::vector<TerrainFeatureGeometry> bridges;
    std::string horizontal_frame;
    std::string vertical_datum;
    std::string elevation_source;
    std::string surface_source;
    std::string tile_id;
};

// Only the exact frozen Eastern population is admitted, including relocated copies.
// The root never selects a descriptor, schema, vector payload or different population.
bool load_eastern_plain_terrain_fixture(IEnvironmentModel &model,
                                        const std::filesystem::path &fixture_root);
bool load_eastern_plain_field_overlay(IEnvironmentModel &model,
                                      const std::filesystem::path &fixture_root);

// Only destructive analytic setup replaces the selected resource. An episode
// reset or an in-place profile switch keeps the existing raster and metadata.
void discard_selected_terrain_for_setup(IEnvironmentModel &model);

// Standalone operations never carry or overwrite an active companion. Only
// complete history retains the exact, separately admitted held metadata.
// Neither path accepts a different raster or promotes Ground behavior.
bool export_eastern_plain_terrain_closure(
    IEnvironmentModel &model, runtime::environment::TerrainResourceClosure *out,
    runtime::environment::TerrainTransferScope scope =
        runtime::environment::TerrainTransferScope::TerrainOnly);
bool restore_eastern_plain_terrain_closure(
    IEnvironmentModel &model, const runtime::environment::TerrainResourceClosure &closure);

// Companion settings are available only to the paired native transfer owner.
// Ordinary export_settings() continues rejecting loaded resource state. Restore
// prepares the complete selected Environment privately before publishing once.
bool export_eastern_plain_companion_settings(IEnvironmentModel &model,
                                             IEnvironmentModel::Settings *out,
                                             runtime::environment::TerrainTransferScope scope);
bool restore_eastern_plain_environment(IEnvironmentModel &model,
                                       const IEnvironmentModel::Settings &settings,
                                       const runtime::environment::TerrainResourceClosure &closure,
                                       runtime::environment::TerrainTransferScope scope);

// Typed production setup reuses the same exact-population decoder/transaction.
// Only explicitly pinned companion metadata; no arbitrary descriptors, alternate
// rasters, or Ground capability admission.
runtime::environment::TerrainResourceAdmission
admit_terrain_resource(IEnvironmentModel &model,
                       const runtime::environment::TerrainResourceRequest &request);

} // namespace environment
