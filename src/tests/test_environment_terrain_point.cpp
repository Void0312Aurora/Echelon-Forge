#include "core/interfaces/environment_model.h"
#include "models/environment/default_environment_snapshot.h"
#include "models/environment/testing/default_environment_test_access.h"

#include <doctest/doctest.h>

#include <array>
#include <cmath>
#include <cstdint>
#include <limits>
#include <optional>
#include <string>
#include <vector>

namespace {

using Availability = IEnvironmentModel::TerrainPointAvailability;
using Source = IEnvironmentModel::TerrainPointSource;
using Surface = IEnvironmentModel::TerrainSurfaceClass;
using Observation = IEnvironmentModel::TerrainPointObservation;
using environment::DefaultEnvironmentTestAccess;

// Exact controlled cells enter the same real validate/candidate/commit path.
// Optional absent metadata has an empty typed representation; serialized types
// and paths are no longer test input to a production generic decoder.
environment::TerrainRasterData make_raster(int width = 21, int height = 21, double step_x = 1.0,
                                           double step_y = -1.0) {
    environment::TerrainRasterData data;
    data.elevation_grid = {height, width, 0.0, 0.0, step_x, step_y};
    data.landcover_grid = data.elevation_grid;
    const std::size_t count = static_cast<std::size_t>(width) * height;
    data.elevation.resize(count);
    data.landcover.assign(count, 30);
    for (int row = 0; row < height; ++row) {
        for (int col = 0; col < width; ++col) {
            data.elevation[static_cast<std::size_t>(row) * width + col] =
                100.0F + static_cast<float>(col) * 0.25F + static_cast<float>(row) * 0.5F;
        }
    }
    data.horizontal_frame = "local_enu_m";
    data.vertical_datum = "source_provider_native_unspecified";
    data.elevation_source = "synthetic_dem_fixture";
    data.surface_source = "ESA_WorldCover_2021_v200";
    data.tile_id = "tile:synthetic-point";
    return data;
}

struct LegacyEnvironment final : IEnvironmentModel {
    AtmosphericData get_atmosphere_at(double, double, double) override { return {}; }
    double get_terrain_elevation(double, double) override { return 123.0; }
    bool check_line_of_sight(double, double, double, double, double, double) override {
        return true;
    }
    double get_weather_attenuation(double, double, double, double, double, double, int) override {
        return 0.0;
    }
    Vec3 get_sun_direction() override { return {}; }
    TerrainCell get_terrain_at(double, double) override {
        return {123.0, SurfaceType::Concrete, 1.0, 0.0, 0.0, 0.0};
    }
    void clear_zones() override {}
    void add_zone(const std::string &, double, double, double, double, double,
                  SurfaceType) override {}
};

void check_no_sample(const Observation &observation) {
    CHECK_FALSE(std::isfinite(observation.elevation_m));
    CHECK_FALSE(observation.surface.has_value());
}

void check_same_sample(const Observation &left, const Observation &right) {
    CHECK(left.availability == right.availability);
    CHECK(left.elevation_m == doctest::Approx(right.elevation_m));
    CHECK(left.surface == right.surface);
    CHECK(left.landcover_code == right.landcover_code);
    CHECK(left.source == right.source);
    CHECK(left.horizontal_frame == right.horizontal_frame);
    CHECK(left.vertical_datum == right.vertical_datum);
    CHECK(left.elevation_source == right.elevation_source);
    CHECK(left.surface_source == right.surface_source);
    CHECK(left.tile_id == right.tile_id);
    CHECK(left.grid_step_x_m == right.grid_step_x_m);
    CHECK(left.grid_step_y_m == right.grid_step_y_m);
}

} // namespace

TEST_SUITE("environment_terrain_point") {
    TEST_CASE("effective elevation state identifies independent owners and semantic changes") {
        auto first = make_default_environment_model();
        auto second = make_default_environment_model();
        const auto initial = first->terrain_elevation_source_reference();
        const auto foreign = second->terrain_elevation_source_reference();
        REQUIRE(initial.has_value());
        REQUIRE(foreign.has_value());
        CHECK(initial->kind() == runtime::state::StateKind::Field);
        CHECK(initial->state_id() == foreign->state_id());
        CHECK_FALSE(initial->same_state_instance(*foreign));
        CHECK_FALSE(
            first->set_terrain_raster_layout(IEnvironmentModel::TerrainRasterLayout::ColumnMajor));
        CHECK(initial->same_current_source(*first->terrain_elevation_source_reference()));
        first->set_wind(25.0, 80.0, 2.0);
        first->add_zone("surface.only", 0.0, 0.0, 20.0, 20.0, 0.0,
                        IEnvironmentModel::SurfaceType::Concrete);
        CHECK(initial->same_current_source(*first->terrain_elevation_source_reference()));
        CHECK_THROWS_AS(first->set_terrain_type("unselected"), std::invalid_argument);
        CHECK(initial->same_current_source(*first->terrain_elevation_source_reference()));
        first->set_terrain_type("flat");
        const auto flat = *first->terrain_elevation_source_reference();
        CHECK(initial->same_state_instance(flat));
        CHECK_FALSE(initial->same_logical_revision(flat));
        first->set_terrain_type("flat");
        CHECK(flat.same_current_source(*first->terrain_elevation_source_reference()));
        first.reset();
        CHECK(initial->state_id() == "environment.terrain.elevation");
        CHECK_FALSE(initial->same_state_instance(*initial));
    }

    TEST_CASE("metric raster storage permutation preserves all cells and bounded slopes exactly") {
        auto model = make_default_environment_model();
        auto data = make_raster(7, 11, 2.0, -3.0);
        const std::array<std::uint8_t, 4> landcovers{10, 30, 50, 80};
        for (std::size_t index = 0; index < data.landcover.size(); ++index) {
            data.landcover[index] = landcovers[index % landcovers.size()];
        }
        REQUIRE(DefaultEnvironmentTestAccess::replace_raster(*model, data));
        DefaultEnvironmentSnapshot before;
        REQUIRE(extract_default_environment_snapshot(model.get(), &before));
        const auto original = *model->terrain_elevation_source_reference();
        std::vector<Observation> observations;
        std::vector<double> slopes;
        for (int row = 0; row < 11; ++row) {
            for (int col = 0; col < 7; ++col) {
                observations.push_back(model->get_terrain_point_observation(col * 2.0, row * -3.0));
                slopes.push_back(model->get_ground_slope_deg(col * 2.0, row * -3.0));
            }
        }
        using Layout = IEnvironmentModel::TerrainRasterLayout;
        REQUIRE(model->set_terrain_raster_layout(Layout::ColumnMajor));
        const auto column = *model->terrain_elevation_source_reference();
        CHECK(original.same_state_instance(column));
        CHECK(original.same_logical_revision(column));
        CHECK_FALSE(original.same_current_source(column));
        CHECK(column.representation_revision() == original.representation_revision() + 1);
        CHECK(column.representation_id() != original.representation_id());
        for (const auto layout : {Layout::ColumnMajor, Layout::RowMajor, Layout::ColumnMajor}) {
            REQUIRE(model->set_terrain_raster_layout(layout));
            for (int row = 0; row < 11; ++row) {
                for (int col = 0; col < 7; ++col) {
                    const auto index = static_cast<std::size_t>(row) * 7 + col;
                    check_same_sample(observations[index],
                                      model->get_terrain_point_observation(col * 2.0, row * -3.0));
                    CHECK(model->get_ground_slope_deg(col * 2.0, row * -3.0) == slopes[index]);
                    CHECK(model->get_terrain_elevation(col * 2.0, row * -3.0) ==
                          observations[index].elevation_m);
                }
            }
            DefaultEnvironmentSnapshot after;
            REQUIRE(extract_default_environment_snapshot(model.get(), &after));
            CHECK(after.raster.surface_codes == before.raster.surface_codes);
            const auto unchanged = *model->terrain_elevation_source_reference();
            REQUIRE(model->set_terrain_raster_layout(layout));
            CHECK(unchanged.same_current_source(*model->terrain_elevation_source_reference()));
        }
        const auto before_failure = *model->terrain_elevation_source_reference();
        CHECK_FALSE(model->set_terrain_raster_layout(static_cast<Layout>(255)));
        auto bad = data;
        bad.elevation.pop_back();
        CHECK_FALSE(DefaultEnvironmentTestAccess::replace_raster(*model, bad));
        CHECK(before_failure.same_current_source(*model->terrain_elevation_source_reference()));
        REQUIRE(DefaultEnvironmentTestAccess::replace_raster(*model, data));
        const auto replaced = *model->terrain_elevation_source_reference();
        CHECK(original.same_state_instance(replaced));
        CHECK_FALSE(original.same_logical_revision(replaced));
        // Successful input replacement is a new publication, even if equal.
        CHECK(replaced.logical_revision() == original.logical_revision() + 1);
    }

    TEST_CASE("unsupported and synthetic scalar providers do not fabricate a typed raster sample") {
        LegacyEnvironment legacy;
        CHECK_FALSE(legacy.terrain_elevation_source_reference().has_value());
        const auto inherited = legacy.get_terrain_point_observation(0.0, 0.0);
        CHECK(inherited.availability == Availability::Unavailable);
        CHECK(inherited.source == Source::None);
        check_no_sample(inherited);

        auto model = make_default_environment_model();
        for (const auto *profile : {"legacy", "flat"}) {
            model->set_terrain_type(profile);
            const auto observation = model->get_terrain_point_observation(0.0, 0.0);
            CHECK(observation.availability == Availability::Unavailable);
            CHECK(observation.source == Source::None);
            check_no_sample(observation);
        }
    }

    TEST_CASE("all raster cells and their edge interiors pair elevation with the source surface") {
        auto model = make_default_environment_model();
        REQUIRE(DefaultEnvironmentTestAccess::replace_raster(*model, make_raster()));
        for (int row = 0; row < 21; ++row) {
            for (int col = 0; col < 21; ++col) {
                for (const double offset : {0.0, -0.4, 0.4}) {
                    const double x = static_cast<double>(col) + offset;
                    const double y = -static_cast<double>(row) + offset;
                    INFO("x=" << x << " y=" << y);
                    const auto observation = model->get_terrain_point_observation(x, y);
                    CHECK(observation.availability == Availability::Available);
                    CHECK(observation.elevation_m ==
                          doctest::Approx(100.0 + col * 0.25 + row * 0.5));
                    CHECK(observation.surface == Surface::Grassland);
                    CHECK(observation.landcover_code == 30);
                    CHECK(observation.elevation_m == model->get_terrain_elevation(x, y));
                }
            }
        }
        const auto observation = model->get_terrain_point_observation(2.0, -3.0);
        CHECK(observation.source == Source::ArnisMetricRaster);
        CHECK(observation.horizontal_frame == "local_enu_m");
        CHECK(observation.vertical_datum == "source_provider_native_unspecified");
        CHECK(observation.elevation_source == "synthetic_dem_fixture");
        CHECK(observation.surface_source == "ESA_WorldCover_2021_v200");
        CHECK(observation.tile_id == "tile:synthetic-point");
        CHECK(observation.grid_step_x_m == 1.0);
        CHECK(observation.grid_step_y_m == -1.0);
    }

    TEST_CASE("out of coverage retains provenance without a hill or obstacle fallback") {
        auto model = make_default_environment_model();
        REQUIRE(DefaultEnvironmentTestAccess::replace_raster(*model, make_raster()));
        for (const auto &[x, y] :
             {std::pair{-1.0, -10.0}, std::pair{21.0, -10.0}, std::pair{10.0, 1.0},
              std::pair{10.0, -21.0}, std::pair{-0.5, 0.0}, std::pair{20.5, 0.0},
              std::pair{std::numeric_limits<double>::max(), 0.0}}) {
            const auto observation = model->get_terrain_point_observation(x, y);
            CHECK(observation.availability == Availability::OutOfCoverage);
            CHECK(observation.source == Source::ArnisMetricRaster);
            CHECK(observation.vertical_datum == "source_provider_native_unspecified");
            check_no_sample(observation);
        }
        // Compatibility callers retain their existing scalar fallback.
        CHECK(std::isfinite(model->get_terrain_elevation(-1.0, -10.0)));
        CHECK(model->get_terrain_at(-1.0, -10.0).type == IEnvironmentModel::SurfaceType::Obstacle);
    }

    TEST_CASE("nonfinite inputs are invalid before any raster lookup") {
        auto model = make_default_environment_model();
        for (const bool load_raster : {false, true}) {
            if (load_raster)
                REQUIRE(DefaultEnvironmentTestAccess::replace_raster(*model, make_raster()));
            for (const double invalid :
                 {std::numeric_limits<double>::quiet_NaN(), std::numeric_limits<double>::infinity(),
                  -std::numeric_limits<double>::infinity()}) {
                for (const auto &[x, y] : {std::pair{invalid, 0.0}, std::pair{0.0, invalid}}) {
                    const auto observation = model->get_terrain_point_observation(x, y);
                    CHECK(observation.availability == Availability::InvalidInput);
                    check_no_sample(observation);
                }
            }
        }
    }

    TEST_CASE("non-square signed metric steps and a single-cell raster remain queryable") {
        auto model = make_default_environment_model();
        REQUIRE(DefaultEnvironmentTestAccess::replace_raster(*model, make_raster(3, 2, -2.0, 4.0)));
        const auto observation = model->get_terrain_point_observation(-4.0, 4.0);
        CHECK(observation.availability == Availability::Available);
        CHECK(observation.elevation_m == doctest::Approx(101.0));
        CHECK(observation.grid_step_x_m == -2.0);
        CHECK(observation.grid_step_y_m == 4.0);
        CHECK(model->get_terrain_point_observation(-6.0, 4.0).availability ==
              Availability::OutOfCoverage);

        REQUIRE(DefaultEnvironmentTestAccess::replace_raster(*model, make_raster(1, 1)));
        CHECK(model->get_terrain_point_observation(0.0, 0.0).availability ==
              Availability::Available);
    }

    TEST_CASE("declared unspecified empty and absent typed datums retain their meaning") {
        auto data = make_raster();
        auto model = make_default_environment_model();
        for (const auto *datum :
             {"fixture_local_datum", "source_provider_native_unspecified", ""}) {
            data.vertical_datum = datum;
            REQUIRE(DefaultEnvironmentTestAccess::replace_raster(*model, data));
            const auto observation = model->get_terrain_point_observation(0.0, 0.0);
            CHECK(observation.availability == Availability::Available);
            CHECK(observation.vertical_datum == datum);
            CHECK(observation.elevation_m == 100.0);
        }
        const std::optional<std::string> absent_datum;
        data.vertical_datum = absent_datum.value_or("");
        REQUIRE(DefaultEnvironmentTestAccess::replace_raster(*model, data));
        CHECK(model->get_terrain_point_observation(0.0, 0.0).vertical_datum.empty());
    }

    TEST_CASE("raw WorldCover classes are not movement policy or scenario overlays") {
        auto data = make_raster(13, 1);
        const std::array<std::uint8_t, 13> codes = {10, 20, 30, 40,  50, 60, 70,
                                                    80, 90, 95, 100, 0,  255};
        const std::array<Surface, 11> surfaces = {
            Surface::TreeCover, Surface::Shrubland,  Surface::Grassland, Surface::Cropland,
            Surface::BuiltUp,   Surface::BareGround, Surface::SnowIce,   Surface::Water,
            Surface::Wetland,   Surface::Mangroves,  Surface::MossLichen};
        data.landcover.assign(codes.begin(), codes.end());
        auto model = make_default_environment_model();
        REQUIRE(DefaultEnvironmentTestAccess::replace_raster(*model, data));
        model->add_zone("compatibility_runway", 0.0, 0.0, 100.0, 100.0, 0.0,
                        IEnvironmentModel::SurfaceType::Concrete);
        for (std::size_t index = 0; index < codes.size(); ++index) {
            const auto observation =
                model->get_terrain_point_observation(static_cast<double>(index), 0.0);
            CHECK(observation.landcover_code == codes[index]);
            if (index < surfaces.size()) {
                CHECK(observation.availability == Availability::Available);
                CHECK(observation.surface == surfaces[index]);
                CHECK(observation.elevation_m ==
                      doctest::Approx(100.0 + static_cast<double>(index) * 0.25));
            } else {
                CHECK(observation.availability == Availability::NoData);
                check_no_sample(observation);
            }
        }
        CHECK(model->get_terrain_at(0.0, 0.0).type == IEnvironmentModel::SurfaceType::Concrete);
    }

    TEST_CASE("unknown frames and classification schemes are not silently relabeled") {
        auto data = make_raster();
        auto model = make_default_environment_model();
        data.horizontal_frame = "fixture_source_local_grid";
        REQUIRE(DefaultEnvironmentTestAccess::replace_raster(*model, data));
        CHECK(model->get_terrain_point_observation(0.0, 0.0).horizontal_frame ==
              "fixture_source_local_grid");
        data.horizontal_frame.clear();
        for (const auto *scheme : {"undeclared_fixture_classification", ""}) {
            data.surface_source = scheme;
            REQUIRE(DefaultEnvironmentTestAccess::replace_raster(*model, data));
            const auto observation = model->get_terrain_point_observation(0.0, 0.0);
            CHECK(observation.horizontal_frame.empty());
            CHECK(observation.surface_source == scheme);
            CHECK(observation.landcover_code == 30);
            CHECK(observation.availability == Availability::NoData);
            check_no_sample(observation);
        }
        data.surface_source.clear();
        REQUIRE(DefaultEnvironmentTestAccess::replace_raster(*model, data));
        const auto observation = model->get_terrain_point_observation(0.0, 0.0);
        CHECK(observation.horizontal_frame.empty());
        CHECK(observation.surface_source.empty());
        CHECK(observation.availability == Availability::NoData);
        check_no_sample(observation);
    }

    TEST_CASE("malformed typed replacements preserve the active sample and its provenance") {
        auto model = make_default_environment_model();
        REQUIRE(DefaultEnvironmentTestAccess::replace_raster(*model, make_raster()));
        const auto before = model->get_terrain_point_observation(2.0, -3.0);
        auto bad = make_raster();
        SUBCASE("elevation count mismatch") {
            bad.elevation.pop_back();
        }
        SUBCASE("landcover count mismatch") {
            bad.landcover.push_back(30);
        }
        SUBCASE("nonfinite last elevation") {
            bad.elevation.back() = std::numeric_limits<float>::quiet_NaN();
        }
        SUBCASE("infinite elevation") {
            bad.elevation.front() = std::numeric_limits<float>::infinity();
        }
        SUBCASE("inconsistent shape") {
            bad.landcover_grid.rows = 20;
        }
        SUBCASE("inconsistent step") {
            bad.landcover_grid.step_x_m = 2.0;
        }
        SUBCASE("inconsistent origin") {
            bad.landcover_grid.origin_y_m = 1.0e-5;
        }
        SUBCASE("nonfinite landcover origin") {
            bad.landcover_grid.origin_x_m = std::numeric_limits<double>::quiet_NaN();
        }
        SUBCASE("nonfinite elevation step") {
            bad.elevation_grid.step_y_m = std::numeric_limits<double>::infinity();
        }
        SUBCASE("zero step") {
            bad.elevation_grid.step_x_m = 0.0;
        }
        SUBCASE("negative dimension") {
            bad.elevation_grid.columns = -1;
        }
        SUBCASE("zero dimension") {
            bad.elevation_grid.rows = 0;
        }
        SUBCASE("dimension exceeds native grid") {
            bad.elevation_grid.rows = std::numeric_limits<std::int64_t>::max();
        }
        SUBCASE("overflowing byte count") {
            bad.elevation_grid.rows = std::numeric_limits<int>::max();
            bad.elevation_grid.columns = std::numeric_limits<int>::max();
        }
        SUBCASE("invalid feature points") {
            bad.rivers.push_back({{{std::nan(""), 0.0}, {1.0, 0.0}}, 1.0, false});
        }
        SUBCASE("negative feature width") {
            bad.bridges.push_back({{{0.0, 0.0}, {1.0, 0.0}}, -1.0, false});
        }
        SUBCASE("line with zero width") {
            bad.rivers.push_back({{{0.0, 0.0}, {1.0, 0.0}}, 0.0, false});
        }
        SUBCASE("polygon needs three points") {
            bad.rivers.push_back({{{0.0, 0.0}, {1.0, 0.0}}, 0.0, true});
        }
        CHECK_FALSE(DefaultEnvironmentTestAccess::replace_raster(*model, std::move(bad)));
        check_same_sample(before, model->get_terrain_point_observation(2.0, -3.0));
    }
}
