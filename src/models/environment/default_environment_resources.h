#pragma once

#include <cstdint>
#include <filesystem>
#include <string>
#include <utility>
#include <vector>

class IEnvironmentModel;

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

} // namespace environment
