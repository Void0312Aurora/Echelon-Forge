#include "interfaces/python/binding_utils.h"

#include "core/engine/simulation_kernel.h"
#include "core/engine/testing/simulation_kernel_terrain_test_access.h"

#include <bit>
#include <limits>

#if !defined(EF_GROUND_TERRAIN_PYTHON_TESTING) || defined(EF_PRODUCTION_FACADE_ONLY) ||            \
    defined(EF_PYTHON_DIAGNOSTICS_MODULE)
#error "Synthetic terrain binding belongs only to the non-installable raw source-test module"
#endif

void bind_ground_terrain_for_testing(nb::module_ &module) {
    module.def(
        "_replace_ground_terrain_for_testing",
        [](SimulationKernel &kernel, std::int64_t rows, std::int64_t columns,
           const std::array<double, 2> &origin, const std::array<double, 2> &step,
           const nb::bytes &elevation_f32_bytes, const nb::bytes &landcover_u8_bytes) {
            if (rows <= 0 || columns <= 0 || rows > std::numeric_limits<int>::max() ||
                columns > std::numeric_limits<int>::max()) {
                return false;
            }
            const auto row_count = static_cast<std::size_t>(rows);
            const auto column_count = static_cast<std::size_t>(columns);
            if (row_count > std::numeric_limits<std::size_t>::max() / column_count) return false;
            const auto cells = row_count * column_count;
            if (cells > std::numeric_limits<std::size_t>::max() / sizeof(float) ||
                elevation_f32_bytes.size() != cells * sizeof(float) ||
                landcover_u8_bytes.size() != cells) {
                return false;
            }
            static_assert(sizeof(float) == 4 && std::numeric_limits<float>::is_iec559);
            environment::TerrainRasterData data;
            data.elevation_grid = {rows, columns, origin[0], origin[1], step[0], step[1]};
            data.landcover_grid = data.elevation_grid;
            data.elevation.resize(cells);
            const auto *elevation =
                reinterpret_cast<const unsigned char *>(elevation_f32_bytes.c_str());
            const auto *landcover =
                reinterpret_cast<const std::uint8_t *>(landcover_u8_bytes.c_str());
            data.landcover.assign(landcover, landcover + cells);
            for (std::size_t i = 0; i < cells; ++i) {
                const auto offset = i * 4;
                const auto bits = static_cast<std::uint32_t>(elevation[offset]) |
                                  (static_cast<std::uint32_t>(elevation[offset + 1]) << 8) |
                                  (static_cast<std::uint32_t>(elevation[offset + 2]) << 16) |
                                  (static_cast<std::uint32_t>(elevation[offset + 3]) << 24);
                data.elevation[i] = std::bit_cast<float>(bits);
            }
            data.horizontal_frame = "local_enu_m";
            data.vertical_datum = "synthetic_source_test_datum";
            data.elevation_source = "synthetic_source_test_cells";
            data.surface_source = "ESA_WorldCover_2021_v200";
            return SimulationKernelTerrainTestAccess::replace_raster(kernel, std::move(data));
        },
        nb::arg("kernel"), nb::arg("rows"), nb::arg("columns"), nb::arg("origin_pair"),
        nb::arg("step_pair"), nb::arg("elevation_f32_bytes"), nb::arg("landcover_u8_bytes"));
}
