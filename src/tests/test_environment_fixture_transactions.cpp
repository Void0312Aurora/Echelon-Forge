#include "core/engine/simulation_kernel.h"
#include "core/engine/world_batch_runtime.h"
#include "core/engine/testing/simulation_kernel_terrain_test_access.h"
#include "models/environment/default_environment_resources.h"
#include "models/environment/eastern_plain_fixture_data.h"
#include "tests/terrain_raster_fixture.h"

#include <doctest/doctest.h>

#include <array>
#include <filesystem>
#include <fstream>
#include <limits>
#include <random>
#include <string>
#include <vector>

namespace {

namespace fs = std::filesystem;
namespace frozen = environment::eastern_plain;

#ifdef _WIN32
// Windows creation requires a host privilege; report a skipped named test rather
// than a successful no-op subcase. Linux qualification executes confinement.
constexpr bool kSkipFileSymlinkTest = true;
#else
constexpr bool kSkipFileSymlinkTest = false;
#endif

fs::path eastern_root() {
    return fs::path(EF_SOURCE_ROOT) /
           "tests/scenario/fixtures/environment_substrate/arnis_bundle_v1/"
           "eastern_plain_infantry_phase1";
}

// Copies only exact members used by the native terrain/overlay operations.
// Every corruption below affects a private disposable copy, never the originals.
struct RelocatedFixture {
    fs::path root;
    fs::path outside;

    RelocatedFixture() {
        std::random_device random;
        const auto token = std::to_string(random()) + "_" + std::to_string(random());
        root = fs::temp_directory_path() / ("ef_eastern_resource_" + token);
        outside = fs::temp_directory_path() / ("ef_eastern_outside_" + token);
        fs::create_directories(root);
        fs::create_directories(outside);
        for (const auto &pin : frozen::kTerrainEvidenceFiles)
            copy(pin);
        copy(frozen::kExpectedRastersElevationF32Le);
        copy(frozen::kExpectedRastersLandcoverU8);
        copy(frozen::kFieldOverlayJson);
    }

    RelocatedFixture(const RelocatedFixture &) = delete;
    RelocatedFixture &operator=(const RelocatedFixture &) = delete;

    ~RelocatedFixture() {
        std::error_code ignored;
        fs::remove_all(root, ignored);
        fs::remove_all(outside, ignored);
    }

    void copy(const frozen::FilePin &pin) const {
        const auto destination = root / pin.relative_path;
        fs::create_directories(destination.parent_path());
        REQUIRE(fs::copy_file(eastern_root() / pin.relative_path, destination));
    }

    static void change_one_byte(const fs::path &path) {
        std::fstream file(path, std::ios::in | std::ios::out | std::ios::binary);
        REQUIRE(file.good());
        char first = 0;
        file.read(&first, 1);
        REQUIRE(file.good());
        first ^= 1;
        file.seekp(0);
        file.write(&first, 1);
        REQUIRE(file.good());
    }
};

struct GroundState {
    std::array<double, 5> terrain;
    std::array<double, 7> field;
    std::array<double, 7> transition;
};

GroundState observe(SimulationKernel &kernel) {
    return {kernel.get_ground_terrain_observation(0.0, 0.0),
            kernel.get_ground_field_semantic_observation(-600.0, -300.0),
            kernel.get_ground_transition_observation(-20.0, 0.0, 20.0, 0.0)};
}

void check_same_state(const GroundState &expected, SimulationKernel &kernel) {
    const auto actual = observe(kernel);
    CHECK(actual.terrain == expected.terrain);
    CHECK(actual.field == expected.field);
    CHECK(actual.transition == expected.transition);
    CHECK_FALSE(SimulationKernelTerrainTestAccess::world_state_mutated(kernel));
}

} // namespace

TEST_SUITE("environment_fixture_transactions") {
    TEST_CASE("wind source is independent of elevation and retires on changes to wind or frame") {
        auto model = make_default_environment_model();
        auto sibling = make_default_environment_model();
        const auto initial = model->wind_field_source_reference();
        const auto terrain = model->terrain_elevation_source_reference();
        REQUIRE(initial);
        REQUIRE(terrain);
        CHECK_FALSE(initial->same_current_source(*sibling->wind_field_source_reference()));
        model->set_wind(12, -90, 2);
        const auto selected = model->wind_field_source_reference();
        REQUIRE(selected);
        CHECK_FALSE(selected->same_current_source(*initial));
        CHECK(terrain->same_current_source(*model->terrain_elevation_source_reference()));
        CHECK(model->get_atmosphere_at(0, 0, 1000).wind_velocity.x == doctest::Approx(14));
        IEnvironmentModel::Settings settings;
        REQUIRE(model->export_settings(&settings));
        REQUIRE(model->restore_settings(settings));
        CHECK(selected->same_current_source(*model->wind_field_source_reference()));
        settings.wind_speed_mps = std::numeric_limits<double>::infinity();
        CHECK_FALSE(model->restore_settings(settings));
        CHECK(selected->same_current_source(*model->wind_field_source_reference()));
        settings.wind_speed_mps = 20;
        REQUIRE(model->restore_settings(settings));
        const auto restored = model->wind_field_source_reference();
        REQUIRE(restored);
        CHECK_FALSE(selected->same_current_source(*restored));
        auto anchor = model->get_geodetic_anchor();
        anchor.height_m += 1;
        model->set_geodetic_anchor(anchor);
        CHECK_FALSE(restored->same_current_source(*model->wind_field_source_reference()));
    }

    TEST_CASE("wind rejects nonfinite input before clipping or marking the World dirty") {
        SimulationKernel kernel;
        auto model = make_default_environment_model();
        const auto initial = model->wind_field_source_reference();
        REQUIRE(initial);
        const double nan = std::numeric_limits<double>::quiet_NaN();
        for (const auto args :
             {runtime::environment::WindFieldParameters{nan, 0, 0}, {0, nan, 0}, {0, 0, nan}}) {
            SimulationKernelTerrainTestAccess::clear_world_state_mutated(kernel);
            CHECK_THROWS_AS(
                kernel.set_wind(args.speed_mps, args.direction_from_deg, args.shear_mps_per_km),
                std::invalid_argument);
            CHECK_FALSE(SimulationKernelTerrainTestAccess::world_state_mutated(kernel));
            CHECK_THROWS_AS(
                model->set_wind(args.speed_mps, args.direction_from_deg, args.shear_mps_per_km),
                std::invalid_argument);
            CHECK(initial->same_current_source(*model->wind_field_source_reference()));
        }
    }

    TEST_CASE("native field readout scopes storage conversions and existing ground consumers") {
        WorldBatchRuntime runtime(2);
        auto &kernel = runtime.world_raw_quarantine(0);
        REQUIRE(kernel.load_eastern_plain_terrain_fixture(eastern_root().string()));
        REQUIRE(kernel.load_eastern_plain_field_overlay(eastern_root().string()));
        const auto initial = runtime.read_terrain_elevation(0, 0.0, 0.0);
        const auto other = runtime.read_terrain_elevation(1, 0.0, 0.0);
        CHECK(initial.source().state_id() == other.source().state_id());
        CHECK_FALSE(initial.source().same_state_instance(other.source()));
        CHECK(runtime.terrain_elevation_readout_is_current(initial));
        const auto ground = observe(kernel);
        const auto slope = kernel.get_ground_slope_deg(0.0, 0.0);
        using Layout = IEnvironmentModel::TerrainRasterLayout;
        REQUIRE(runtime.set_terrain_raster_layout(0, Layout::ColumnMajor));
        const auto column = runtime.read_terrain_elevation(0, 0.0, 0.0);
        CHECK(initial.source().same_logical_revision(column.source()));
        CHECK(initial.elevation_m() == column.elevation_m());
        CHECK_FALSE(runtime.terrain_elevation_readout_is_current(initial));
        CHECK(runtime.terrain_elevation_readout_is_current(column));
        CHECK(runtime.terrain_elevation_readout_is_current(other));
        CHECK(observe(kernel).terrain == ground.terrain);
        CHECK(observe(kernel).field == ground.field);
        CHECK(observe(kernel).transition == ground.transition);
        CHECK(kernel.get_ground_slope_deg(0.0, 0.0) == slope);
        REQUIRE(runtime.set_terrain_raster_layout(0, Layout::RowMajor));
        CHECK_FALSE(runtime.terrain_elevation_readout_is_current(initial));
        // Returning to the old layout must not resurrect an old revision.
        const auto row = runtime.read_terrain_elevation(0, 0.0, 0.0);
        CHECK(row.source().same_logical_revision(initial.source()));
        CHECK_FALSE(row.source().same_current_source(initial.source()));
        runtime.reset_world(0);
        const auto reset = runtime.read_terrain_elevation(0, 0.0, 0.0);
        CHECK_FALSE(reset.source().same_state_instance(row.source()));
        CHECK_FALSE(runtime.terrain_elevation_readout_is_current(row));
        CHECK(runtime.terrain_elevation_readout_is_current(other));
        WorldBatchRuntime foreign(1);
        CHECK_FALSE(foreign.terrain_elevation_readout_is_current(reset));
        kernel.shutdown();
        CHECK_THROWS_AS((void)runtime.read_terrain_elevation(0, 0.0, 0.0), std::logic_error);
    }

    TEST_CASE("fixed terrain and held overlay remain separate success-only commits") {
        SimulationKernel kernel;
        const auto root = eastern_root().string();
        CHECK_FALSE(kernel.load_eastern_plain_field_overlay(root));
        CHECK_FALSE(SimulationKernelTerrainTestAccess::world_state_mutated(kernel));
        REQUIRE(kernel.load_eastern_plain_terrain_fixture(root));
        CHECK(SimulationKernelTerrainTestAccess::world_state_mutated(kernel));
        const auto terrain_only = observe(kernel);
        CHECK(terrain_only.field[0] == 0.0);
        CHECK(terrain_only.transition[1] == 1.0); // frozen bridge remains passable
        CHECK(terrain_only.transition[5] == 1.0);
        const auto water = kernel.get_ground_transition_observation(-200.0, -100.0, 200.0, -100.0);
        CHECK(water[1] == 0.0);
        CHECK(water[3] == 1.0);

        SimulationKernelTerrainTestAccess::clear_world_state_mutated(kernel);
        REQUIRE(kernel.load_eastern_plain_field_overlay(root));
        CHECK(SimulationKernelTerrainTestAccess::world_state_mutated(kernel));
        const auto with_overlay = observe(kernel);
        CHECK(with_overlay.field[0] == 1.0);
        CHECK(with_overlay.field[1] >= 0.0);
        CHECK(with_overlay.field[3] >= 0.0);
        CHECK(with_overlay.terrain == terrain_only.terrain);
        CHECK(with_overlay.transition == terrain_only.transition);

        SimulationKernelTerrainTestAccess::clear_world_state_mutated(kernel);
        REQUIRE(kernel.load_eastern_plain_terrain_fixture(root));
        CHECK(SimulationKernelTerrainTestAccess::world_state_mutated(kernel));
        CHECK(kernel.get_ground_field_semantic_observation(0.0, 0.0)[0] == 0.0);
        REQUIRE(kernel.load_eastern_plain_field_overlay(root));
        CHECK(observe(kernel).field == with_overlay.field);
    }

    TEST_CASE("byte-identical relocated population keeps exact typed point provenance") {
        RelocatedFixture copy;
        auto model = make_default_environment_model();
        REQUIRE(environment::load_eastern_plain_terrain_fixture(*model, copy.root));
        const auto point =
            model->get_terrain_point_observation(frozen::kOriginXYM[0], frozen::kOriginXYM[1]);
        CHECK(point.source == IEnvironmentModel::TerrainPointSource::ArnisMetricRaster);
        CHECK(point.horizontal_frame == frozen::kHorizontalFrame);
        CHECK(point.vertical_datum == frozen::kVerticalDatum);
        const auto region = model->read_terrain_elevation_region({0, 0, 1, 1});
        REQUIRE(region);
        CHECK(region->semantics().vertical_datum == "source_provider_native_unspecified");
        CHECK(region->minimum_m() == point.elevation_m);
        CHECK(region->maximum_m() == point.elevation_m);
        // An explicit native label is local provenance, not a common datum.
        auto sibling = make_default_environment_model();
        REQUIRE(environment::load_eastern_plain_terrain_fixture(*sibling, copy.root));
        CHECK_FALSE(sibling->correspond_terrain_elevation_region(*region));
        CHECK(point.elevation_source == frozen::kElevationSource);
        CHECK(point.surface_source == frozen::kSurfaceSource);
        CHECK(point.tile_id == frozen::kTileId);
        CHECK(point.grid_step_x_m == frozen::kStepXYM[0]);
        CHECK(point.grid_step_y_m == frozen::kStepXYM[1]);
        REQUIRE(environment::load_eastern_plain_field_overlay(*model, copy.root));
        CHECK(model->get_ground_field_semantic_observation(0.0, 0.0).configured);
        IEnvironmentModel::Settings settings;
        CHECK_FALSE(model->export_settings(&settings)); // no lossless World raster format
    }

    TEST_CASE("missing truncated changed and redirected fixed files preserve raster overlay and "
              "mutation") {
        SimulationKernel kernel;
        REQUIRE(kernel.load_eastern_plain_terrain_fixture(eastern_root().string()));
        REQUIRE(kernel.load_eastern_plain_field_overlay(eastern_root().string()));
        const auto before = observe(kernel);
        SimulationKernelTerrainTestAccess::clear_world_state_mutated(kernel);
        RelocatedFixture candidate;
        const auto elevation =
            candidate.root / frozen::kExpectedRastersElevationF32Le.relative_path;
        SUBCASE("missing raster") {
            REQUIRE(fs::remove(elevation));
        }
        SUBCASE("truncated raster") {
            fs::resize_file(elevation, frozen::kExpectedRastersElevationF32Le.byte_length - 1);
        }
        SUBCASE("same-length elevation corruption") {
            RelocatedFixture::change_one_byte(elevation);
        }
        SUBCASE("same-length landcover corruption") {
            RelocatedFixture::change_one_byte(candidate.root /
                                              frozen::kExpectedRastersLandcoverU8.relative_path);
        }
        SUBCASE("malformed descriptor is identity failure, not alternate metadata") {
            RelocatedFixture::change_one_byte(candidate.root /
                                              frozen::kExpectedBundleJson.relative_path);
        }
        SUBCASE("vector original changed even though native geometry is literal") {
            RelocatedFixture::change_one_byte(
                candidate.root / frozen::kExpectedVectorsHydrologyCmoJson.relative_path);
        }
        SUBCASE("source original changed") {
            RelocatedFixture::change_one_byte(candidate.root /
                                              frozen::kInputOsmExtractSyntheticJson.relative_path);
        }
        CHECK_FALSE(kernel.load_eastern_plain_terrain_fixture(candidate.root.string()));
        check_same_state(before, kernel);
    }

    TEST_CASE("outside symlink to exact raster bytes is rejected without mutation" *
              doctest::skip(kSkipFileSymlinkTest)) {
        SimulationKernel kernel;
        REQUIRE(kernel.load_eastern_plain_terrain_fixture(eastern_root().string()));
        REQUIRE(kernel.load_eastern_plain_field_overlay(eastern_root().string()));
        const auto before = observe(kernel);
        SimulationKernelTerrainTestAccess::clear_world_state_mutated(kernel);
        RelocatedFixture candidate;
        const auto elevation =
            candidate.root / frozen::kExpectedRastersElevationF32Le.relative_path;
        const auto target = candidate.outside / "elevation.f32le";
        REQUIRE(fs::copy_file(elevation, target));
        REQUIRE(fs::remove(elevation));
        fs::create_symlink(target, elevation);
        REQUIRE(fs::is_symlink(elevation));
        CHECK_FALSE(kernel.load_eastern_plain_terrain_fixture(candidate.root.string()));
        check_same_state(before, kernel);
    }

    TEST_CASE(
        "invalid companion bytes and typed candidates preserve both already admitted layers") {
        SimulationKernel kernel;
        REQUIRE(kernel.load_eastern_plain_terrain_fixture(eastern_root().string()));
        REQUIRE(kernel.load_eastern_plain_field_overlay(eastern_root().string()));
        const auto before = observe(kernel);
        SimulationKernelTerrainTestAccess::clear_world_state_mutated(kernel);
        RelocatedFixture candidate;
        SUBCASE("missing overlay") {
            REQUIRE(fs::remove(candidate.root / frozen::kFieldOverlayJson.relative_path));
            CHECK_FALSE(kernel.load_eastern_plain_field_overlay(candidate.root.string()));
        }
        SUBCASE("same-length overlay corruption") {
            RelocatedFixture::change_one_byte(candidate.root /
                                              frozen::kFieldOverlayJson.relative_path);
            CHECK_FALSE(kernel.load_eastern_plain_field_overlay(candidate.root.string()));
        }
        SUBCASE("nonfinite final cell through the real commit path") {
            auto data = terrain_raster_fixture::raster_data(
                terrain_raster_fixture::east_west_ridge(100.0F, 0.0F));
            data.elevation.back() = std::numeric_limits<float>::quiet_NaN();
            CHECK_FALSE(SimulationKernelTerrainTestAccess::replace_raster(kernel, std::move(data)));
        }
        check_same_state(before, kernel);
    }

    TEST_CASE("test replacement success clears overlay and retains active lifecycle enforcement") {
        SimulationKernel kernel;
        REQUIRE(kernel.load_eastern_plain_terrain_fixture(eastern_root().string()));
        REQUIRE(kernel.load_eastern_plain_field_overlay(eastern_root().string()));
        SimulationKernelTerrainTestAccess::clear_world_state_mutated(kernel);
        auto data = terrain_raster_fixture::raster_data(
            terrain_raster_fixture::east_west_ridge(317.25F, 0.0F));
        REQUIRE(SimulationKernelTerrainTestAccess::replace_raster(kernel, data));
        CHECK(SimulationKernelTerrainTestAccess::world_state_mutated(kernel));
        CHECK(kernel.get_ground_terrain_observation(10.0, 10.0)[0] == 317.25);
        CHECK(kernel.get_ground_field_semantic_observation(10.0, 10.0)[0] == 0.0);
        CHECK_FALSE(kernel.load_eastern_plain_field_overlay(eastern_root().string()));
        kernel.shutdown();
        CHECK_THROWS_AS(kernel.load_eastern_plain_terrain_fixture(eastern_root().string()),
                        std::logic_error);
        CHECK_THROWS_AS(kernel.load_eastern_plain_field_overlay(eastern_root().string()),
                        std::logic_error);
        CHECK_THROWS_AS(SimulationKernelTerrainTestAccess::replace_raster(kernel, data),
                        std::logic_error);
    }
}
