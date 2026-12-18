#pragma once

// Controlled source-test cells. The provider's private test accessor feeds
// these through the same validation and candidate commit as the fixed reader.

#include "models/environment/testing/default_environment_test_access.h"

#include <cstdint>
#include <functional>
#include <vector>

namespace terrain_raster_fixture {

struct SyntheticRaster {
    int width = 0;
    int height = 0;
    double origin_x = 0.0;
    double origin_y = 0.0;
    double step_x = 1.0;
    double step_y = -1.0;
    // Elevation by (column, row); row 0 is at origin_y, advancing by step_y.
    std::function<float(int, int)> elevation;
};

[[nodiscard]] inline environment::TerrainRasterData raster_data(const SyntheticRaster &raster) {
    environment::TerrainRasterData data;
    data.elevation_grid = {raster.height,   raster.width,  raster.origin_x,
                           raster.origin_y, raster.step_x, raster.step_y};
    data.landcover_grid = data.elevation_grid;
    const std::size_t cells =
        static_cast<std::size_t>(raster.width) * static_cast<std::size_t>(raster.height);
    data.elevation.resize(cells);
    data.landcover.assign(cells, 30); // ESA WorldCover grassland: open terrain.
    for (int row = 0; row < raster.height; ++row) {
        for (int col = 0; col < raster.width; ++col) {
            data.elevation[static_cast<std::size_t>(row) * raster.width + col] =
                raster.elevation(col, row);
        }
    }
    return data;
}

// 21 x 21 cells at 1 m: x in [0, 20], y in [0, 20] (row 0 at y = 20).
// `ridge_height_m` is added along the column x = 10; elsewhere the surface
// sits at `base_m`.
[[nodiscard]] inline SyntheticRaster east_west_ridge(float base_m, float ridge_height_m) {
    SyntheticRaster raster;
    raster.width = 21;
    raster.height = 21;
    raster.origin_x = 0.0;
    raster.origin_y = 20.0;
    raster.step_x = 1.0;
    raster.step_y = -1.0;
    raster.elevation = [base_m, ridge_height_m](int col, int) {
        return col == 10 ? base_m + ridge_height_m : base_m;
    };
    return raster;
}

// `width` x `height` cells at `step_m`, laid out like `east_west_ridge`:
// x in [0, (width - 1) * step_m], y in [0, (height - 1) * step_m], row 0 at the
// top. Each cell centre holds the plane
// `base_m + east_gradient * x + north_gradient * y`; choose dyadic values so the
// float32 cells are exact.
[[nodiscard]] inline SyntheticRaster inclined_plane(int width, int height, double step_m,
                                                    double base_m, double east_gradient,
                                                    double north_gradient) {
    SyntheticRaster raster;
    raster.width = width;
    raster.height = height;
    raster.origin_x = 0.0;
    raster.origin_y = static_cast<double>(height - 1) * step_m;
    raster.step_x = step_m;
    raster.step_y = -step_m;
    raster.elevation = [=](int col, int row) {
        const double x = static_cast<double>(col) * step_m;
        const double y = static_cast<double>(height - 1 - row) * step_m;
        return static_cast<float>(base_m + east_gradient * x + north_gradient * y);
    };
    return raster;
}

} // namespace terrain_raster_fixture
