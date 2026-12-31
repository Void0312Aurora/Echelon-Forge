// Terrain line-of-sight query on the default environment provider
// (docs/systems/environment/work/active/terrain_line_of_sight_v1/README.md).

#include "core/interfaces/environment_model.h"
#include "tests/terrain_raster_fixture.h"

#include <doctest/doctest.h>

#include <cmath>
#include <memory>
#include <algorithm>
#include <array>
#include <limits>

namespace {

using Status = IEnvironmentModel::TerrainLineOfSightStatus;
using Reason = IEnvironmentModel::TerrainLineOfSightUnknownReason;
using Source = IEnvironmentModel::TerrainElevationSource;

std::unique_ptr<IEnvironmentModel>
model_over(const terrain_raster_fixture::SyntheticRaster &raster) {
    auto model = make_default_environment_model();
    REQUIRE(environment::DefaultEnvironmentTestAccess::replace_raster(
        *model, terrain_raster_fixture::raster_data(raster)));
    return model;
}

} // namespace

TEST_SUITE("terrain_line_of_sight") {
    TEST_CASE("recursive elevation summaries partition actual logical cells with exact extrema") {
        using Index = environment::ElevationPartitionIndex;
        const auto at = [](int col, int row) {
            return static_cast<double>((col * 19 + row * 7) % 31 - 15);
        };
        Index index(67, 45, at);
        const auto &nodes = index.nodes();
        REQUIRE(nodes.size() > 7);
        CHECK(nodes.front().bounds == Index::Bounds{0, 0, 67, 45});
        for (const auto &node : nodes) {
            const auto b = node.bounds;
            double minimum = std::numeric_limits<double>::infinity();
            double maximum = -minimum;
            for (int row = b.first_row; row < b.end_row; ++row) {
                for (int col = b.first_column; col < b.end_column; ++col) {
                    minimum = std::min(minimum, at(col, row));
                    maximum = std::max(maximum, at(col, row));
                }
            }
            CHECK(node.minimum_m == minimum);
            CHECK(node.maximum_m == maximum);
            REQUIRE(index.range(b, at).has_value());
            CHECK(*index.range(b, at) == std::array<double, 2>{minimum, maximum});
            if (node.leaf()) continue;
            REQUIRE(node.children[0] < nodes.size());
            REQUIRE(node.children[1] < nodes.size());
            const auto left = nodes[node.children[0]].bounds;
            const auto right = nodes[node.children[1]].bounds;
            const bool horizontal = left.first_row == b.first_row && left.end_row == b.end_row &&
                                    right.first_row == b.first_row && right.end_row == b.end_row &&
                                    left.first_column == b.first_column &&
                                    right.end_column == b.end_column &&
                                    left.end_column == right.first_column;
            const bool vertical =
                left.first_column == b.first_column && left.end_column == b.end_column &&
                right.first_column == b.first_column && right.end_column == b.end_column &&
                left.first_row == b.first_row && right.end_row == b.end_row &&
                left.end_row == right.first_row;
            CHECK((horizontal || vertical));
        }
        for (int row = 0; row < 45; row += 3) {
            for (int col = 0; col < 67; col += 5) {
                const auto bounds =
                    Index::Bounds{col, row, std::min(67, col + 19), std::min(45, row + 11)};
                double minimum = std::numeric_limits<double>::infinity();
                double maximum = -minimum;
                for (int y = row; y < bounds.end_row; ++y) {
                    for (int x = col; x < bounds.end_column; ++x) {
                        minimum = std::min(minimum, at(x, y));
                        maximum = std::max(maximum, at(x, y));
                    }
                }
                CHECK(*index.range(bounds, at) == std::array<double, 2>{minimum, maximum});
            }
        }
        int reads = 0;
        const auto counted = [&](int col, int row) {
            ++reads;
            return at(col, row);
        };
        REQUIRE(index.range({0, 0, 67, 45}, counted).has_value());
        CHECK(reads == 0); // a complete summary is used, not another raster scan
        CHECK_FALSE(index.range({-1, 0, 1, 1}, at).has_value());
        CHECK_FALSE(index.range({0, 0, 68, 45}, at).has_value());
        CHECK_FALSE(index.range({1, 1, 1, 2}, at).has_value());
        Index single(1, 1, at);
        CHECK(single.nodes().size() == 1);
        CHECK((*single.range({0, 0, 1, 1}, at))[0] == at(0, 0));
    }

    TEST_CASE("LOS has bounded work without building or scanning exact region partitions") {
        using Access = environment::DefaultEnvironmentTestAccess;
        auto raster = terrain_raster_fixture::inclined_plane(257, 33, 1, 100, 0, 0);
        raster.elevation = [](int col, int row) { return col == 1 && row == 0 ? 105.0F : 100.0F; };
        auto model = make_default_environment_model();
        auto data = terrain_raster_fixture::raster_data(raster);
        data.horizontal_frame = "fixture.local_xy_m";
        data.vertical_datum = "fixture.height_m";
        REQUIRE(Access::replace_raster(*model, std::move(data)));
        const auto check = [&](double y, double height, double end, Status status, unsigned samples,
                               std::size_t reads) {
            const auto before = Access::elevation_reads(*model);
            const auto result =
                model->get_terrain_line_of_sight_observation(0, y, height, end, y, height);
            CHECK(result.status == status);
            CHECK(result.sample_count == samples);
            CHECK(Access::elevation_reads(*model) - before == reads + 2); // Both endpoints.
            if (status == Status::Blocked) CHECK(result.blocking_x == 1);
        };
        check(0, 5, 3, Status::Visible, 2, 2); // Cold short ray.
        CHECK_FALSE(Access::cached_elevation_partitions(*model));
        check(0, 5, 256, Status::Visible, 255, 0); // Root proof includes equality.
        check(32, 2, 256, Status::Blocked, 1, 1);  // The first interior cell blocks.
        CHECK_FALSE(Access::cached_elevation_partitions(*model));
        const auto whole = model->read_terrain_elevation_region({0, 0, 257, 33});
        REQUIRE(whole);
        CHECK(whole->minimum_m() == 100);
        CHECK(whole->maximum_m() == 105);
        CHECK_FALSE(Access::cached_elevation_partitions(*model));
        REQUIRE(model->read_terrain_elevation_region({0, 0, 2, 2}));
        const auto cached = Access::cached_elevation_partitions(*model);
        REQUIRE(cached);
        check(0, 5, 3, Status::Visible, 2, 2); // Warm short ray.
        check(0, 5, 256, Status::Visible, 255, 0);
        check(32, 2, 256, Status::Blocked, 1, 1);
        check(0, 2, 256, Status::Visible, 255, 255); // Off-ray peak: inconclusive.
        CHECK(Access::cached_elevation_partitions(*model) == cached);
    }

    TEST_CASE("exact region index is disposable layout-independent and replacement-sensitive") {
        using Access = environment::DefaultEnvironmentTestAccess;
        auto raster = terrain_raster_fixture::east_west_ridge(100.0F, 0.0F);
        const auto install = [&](IEnvironmentModel &env) {
            auto data = terrain_raster_fixture::raster_data(raster);
            data.horizontal_frame = "fixture.local_xy_m";
            data.vertical_datum = "fixture.height_m";
            REQUIRE(Access::replace_raster(env, std::move(data)));
        };
        auto model = make_default_environment_model();
        auto sibling = make_default_environment_model();
        install(*model);
        install(*sibling);
        CHECK_FALSE(Access::cached_elevation_partitions(*model));
        const auto source = *model->terrain_elevation_source_reference();
        REQUIRE(model->read_terrain_elevation_region({2, 10, 19, 11}));
        CHECK(model->get_terrain_line_of_sight_observation(2, 10, 2, 18, 10, 2).status ==
              Status::Visible);
        const auto cached = Access::cached_elevation_partitions(*model);
        REQUIRE(cached);
        CHECK(source.same_current_source(*model->terrain_elevation_source_reference()));
        CHECK_FALSE(Access::cached_elevation_partitions(*sibling));
        model->set_wind(5, 20, 1);
        model->add_zone("surface.only", 10, 10, 5, 5, 0, IEnvironmentModel::SurfaceType::Concrete);
        REQUIRE(
            model->set_terrain_raster_layout(IEnvironmentModel::TerrainRasterLayout::ColumnMajor));
        CHECK(Access::cached_elevation_partitions(*model) == cached);
        CHECK(model->get_terrain_line_of_sight_observation(2, 10, 2, 18, 10, 2).status ==
              Status::Visible);
        auto invalid = terrain_raster_fixture::raster_data(raster);
        invalid.elevation.pop_back();
        CHECK_FALSE(Access::replace_raster(*model, std::move(invalid)));
        CHECK(Access::cached_elevation_partitions(*model) == cached);
        model->set_terrain_type("flat");
        CHECK(model->get_terrain_line_of_sight_observation(2, 10, 2, 18, 10, 2).status ==
              Status::Unknown);
        model->set_terrain_type("legacy");
        CHECK(Access::cached_elevation_partitions(*model) == cached);
        raster = terrain_raster_fixture::east_west_ridge(100.0F, 3.0F);
        install(*model);
        CHECK_FALSE(Access::cached_elevation_partitions(*model));
        const auto blocked = model->get_terrain_line_of_sight_observation(2, 10, 2, 18, 10, 2);
        CHECK(blocked.status == Status::Blocked);
        CHECK(blocked.blocking_x == 10.0);
        REQUIRE(model->read_terrain_elevation_region({2, 10, 19, 11}));
        REQUIRE(Access::cached_elevation_partitions(*model));
        CHECK(Access::cached_elevation_partitions(*model) != cached);
        REQUIRE(sibling->get_terrain_line_of_sight_observation(2, 10, 2, 18, 10, 2).status ==
                Status::Visible);
        REQUIRE(sibling->read_terrain_elevation_region({2, 10, 19, 11}));
        CHECK(Access::cached_elevation_partitions(*model) !=
              Access::cached_elevation_partitions(*sibling));
    }

    TEST_CASE(
        "bounded LOS matches original sampled first-blocker semantics on signed metric grids") {
        for (const double step_y : {-3.0, 3.0}) {
            auto raster = terrain_raster_fixture::inclined_plane(67, 45, 1.0, 100.0, 0.25, -0.5);
            raster.origin_x = 10.0;
            raster.origin_y = -20.0;
            raster.step_x = 2.0;
            raster.step_y = step_y;
            raster.elevation = [](int col, int row) {
                return 100.0F + static_cast<float>((col * 7 + row * 3) % 13) * 0.5F;
            };
            auto model = make_default_environment_model();
            auto data = terrain_raster_fixture::raster_data(raster);
            // The independent oracle uses the paired point contract, whose
            // surface half requires its original declared WorldCover scheme.
            data.surface_source = "ESA_WorldCover_2021_v200";
            REQUIRE(
                environment::DefaultEnvironmentTestAccess::replace_raster(*model, std::move(data)));
            for (int trial = 0; trial < 150; ++trial) {
                const double x1 = 10 + 2.0 * ((trial * 7) % 67);
                const double y1 = -20 + step_y * ((trial * 11) % 45);
                const double x2 = 10 + 2.0 * ((trial * 13 + 5) % 67);
                const double y2 = -20 + step_y * ((trial * 17 + 3) % 45);
                const double height = trial % 2 ? 0.25 : 20.0;
                const double start =
                    model->get_terrain_point_observation(x1, y1).elevation_m + height;
                const double end =
                    model->get_terrain_point_observation(x2, y2).elevation_m + height;
                const auto intervals = std::max<std::size_t>(
                    1, static_cast<std::size_t>(std::ceil(std::hypot(x2 - x1, y2 - y1) / 2.0)));
                std::size_t evaluated = 0;
                bool blocked = false;
                double bx = 0, by = 0, bh = 0, br = 0, bd = 0;
                for (std::size_t index = 1; index < intervals; ++index) {
                    const double fraction =
                        static_cast<double>(index) / static_cast<double>(intervals);
                    const double x = x1 + (x2 - x1) * fraction;
                    const double y = y1 + (y2 - y1) * fraction;
                    const auto point = model->get_terrain_point_observation(x, y);
                    REQUIRE(point.availability ==
                            IEnvironmentModel::TerrainPointAvailability::Available);
                    ++evaluated;
                    const double ray = start + (end - start) * fraction;
                    if (point.elevation_m > ray) {
                        blocked = true;
                        bx = x;
                        by = y;
                        bh = point.elevation_m;
                        br = ray;
                        bd = std::hypot(x2 - x1, y2 - y1) * fraction;
                        break;
                    }
                }
                for (const auto layout : {IEnvironmentModel::TerrainRasterLayout::RowMajor,
                                          IEnvironmentModel::TerrainRasterLayout::ColumnMajor}) {
                    REQUIRE(model->set_terrain_raster_layout(layout));
                    const auto actual = model->get_terrain_line_of_sight_observation(
                        x1, y1, height, x2, y2, height);
                    CHECK(actual.status == (blocked ? Status::Blocked : Status::Visible));
                    CHECK(actual.sample_count == evaluated);
                    CHECK(actual.has_blocking_sample == blocked);
                    if (blocked) {
                        CHECK(actual.blocking_x == bx);
                        CHECK(actual.blocking_y == by);
                        CHECK(actual.blocking_terrain_height_m == bh);
                        CHECK(actual.blocking_ray_height_m == br);
                        CHECK(actual.blocking_distance_m == bd);
                    }
                }
            }
        }
    }

    TEST_CASE("no measured raster is unknown, never visible") {
        auto model = make_default_environment_model();
        const auto procedural =
            model->get_terrain_line_of_sight_observation(0.0, 0.0, 1.6, 100.0, 0.0, 1.0);
        CHECK(procedural.status == Status::Unknown);
        CHECK(procedural.unknown_reason == Reason::NoMeasuredElevation);
        CHECK(procedural.elevation_source == Source::None);

        model->set_terrain_type("flat");
        const auto flat =
            model->get_terrain_line_of_sight_observation(0.0, 0.0, 1.6, 100.0, 0.0, 1.0);
        CHECK(flat.status == Status::Unknown);
        CHECK(flat.unknown_reason == Reason::NoMeasuredElevation);
    }

    TEST_CASE("flat raster is visible with raster-derived sampling provenance") {
        auto model = model_over(terrain_raster_fixture::east_west_ridge(100.0F, 0.0F));
        const auto los =
            model->get_terrain_line_of_sight_observation(2.0, 10.0, 1.6, 18.0, 10.0, 1.0);
        CHECK(los.status == Status::Visible);
        CHECK(los.unknown_reason == Reason::None);
        CHECK(los.elevation_source == Source::ArnisMetricRaster);
        CHECK(los.sample_spacing_m == doctest::Approx(1.0));
        CHECK(los.distance_m == doctest::Approx(16.0));
        // 16 m at the 1 m cell size: 16 intervals, 15 interior samples.
        CHECK(los.sample_count == 15);
        CHECK(los.from_absolute_height_m == doctest::Approx(101.6));
        CHECK(los.to_absolute_height_m == doctest::Approx(101.0));
        CHECK_FALSE(los.has_blocking_sample);
    }

    TEST_CASE("a ridge above the ray blocks and reports the first blocking sample") {
        auto model = model_over(terrain_raster_fixture::east_west_ridge(100.0F, 3.0F));
        const auto los =
            model->get_terrain_line_of_sight_observation(2.0, 10.0, 1.6, 18.0, 10.0, 1.0);
        CHECK(los.status == Status::Blocked);
        CHECK(los.unknown_reason == Reason::None);
        REQUIRE(los.has_blocking_sample);
        CHECK(los.blocking_x == doctest::Approx(10.0));
        CHECK(los.blocking_y == doctest::Approx(10.0));
        CHECK(los.blocking_distance_m == doctest::Approx(8.0));
        CHECK(los.blocking_terrain_height_m == doctest::Approx(103.0));
        CHECK(los.blocking_ray_height_m == doctest::Approx(101.3));
        // Seven interior samples precede the crest at 1 m spacing.
        CHECK(los.sample_count == 8);
        // The same crest is symmetric: the reverse sight line is blocked too.
        CHECK(
            model->get_terrain_line_of_sight_observation(18.0, 10.0, 1.0, 2.0, 10.0, 1.6).status ==
            Status::Blocked);
    }

    TEST_CASE("endpoint heights decide a low ridge: stand clears, prone does not") {
        auto model = model_over(terrain_raster_fixture::east_west_ridge(100.0F, 0.5F));
        CHECK(
            model->get_terrain_line_of_sight_observation(2.0, 10.0, 1.6, 18.0, 10.0, 1.0).status ==
            Status::Visible);
        CHECK(
            model->get_terrain_line_of_sight_observation(2.0, 10.0, 0.3, 18.0, 10.0, 0.15).status ==
            Status::Blocked);
    }

    TEST_CASE("raster edge: last cell is measured, one cell beyond is unknown") {
        auto model = model_over(terrain_raster_fixture::east_west_ridge(100.0F, 0.0F));
        const auto on_edge =
            model->get_terrain_line_of_sight_observation(12.0, 10.0, 1.6, 20.0, 10.0, 1.0);
        CHECK(on_edge.status == Status::Visible);
        const auto beyond =
            model->get_terrain_line_of_sight_observation(12.0, 10.0, 1.6, 21.0, 10.0, 1.0);
        CHECK(beyond.status == Status::Unknown);
        CHECK(beyond.unknown_reason == Reason::EndpointOutsideRaster);
        CHECK(beyond.elevation_source == Source::ArnisMetricRaster);
    }

    TEST_CASE("non-finite coordinates and negative heights are invalid input") {
        auto model = model_over(terrain_raster_fixture::east_west_ridge(100.0F, 0.0F));
        CHECK(model->get_terrain_line_of_sight_observation(2.0, 10.0, -0.1, 18.0, 10.0, 1.0)
                  .unknown_reason == Reason::InvalidInput);
        CHECK(model->get_terrain_line_of_sight_observation(2.0, std::nan(""), 1.6, 18.0, 10.0, 1.0)
                  .unknown_reason == Reason::InvalidInput);
    }

    TEST_CASE("coincident endpoints are visible with no interior samples") {
        auto model = model_over(terrain_raster_fixture::east_west_ridge(100.0F, 0.0F));
        const auto los = model->get_terrain_line_of_sight_observation(5.0, 5.0, 1.6, 5.0, 5.0, 1.0);
        CHECK(los.status == Status::Visible);
        CHECK(los.sample_count == 0);
    }
}
