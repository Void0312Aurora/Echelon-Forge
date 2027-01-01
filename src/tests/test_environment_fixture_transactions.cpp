#include "core/engine/simulation_kernel.h"
#include "components/physics/dynamics.h"
#include "components/physics/forces.h"
#include "core/engine/native_world_state_codec.h"
#include "core/engine/world_batch_runtime.h"
#include "core/engine/testing/simulation_kernel_terrain_test_access.h"
#include "models/environment/default_environment_resources.h"
#include "models/environment/terrain_transfer_bytes.h"
#include "models/environment/eastern_plain_fixture_data.h"
#include "models/environment/default_environment_snapshot.h"
#include "runtime/facade/runtime_facade.h"
#include "runtime/facade/internal/testing/runtime_facade_test_access.h"
#include "tests/terrain_raster_fixture.h"
#include "echelon_forge/kernel/hash.h"

#include <doctest/doctest.h>
#include <nlohmann/json.hpp>

#include <array>
#include <filesystem>
#include <fstream>
#include <limits>
#include <random>
#include <optional>
#include <string>
#include <type_traits>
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

runtime::environment::TerrainResourceRequest resource_request(const fs::path &root) {
    return {"eastern_plain.metric_terrain",
            "1",
            {"raw-file-sha256.v1", std::string(frozen::kExpectedBundleJson.sha256)},
            root.string(),
            std::string(frozen::kHorizontalFrame),
            std::string(frozen::kVerticalDatum),
            "metre",
            std::string(frozen::kTileId)};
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
        WorldBatchRuntime runtime(1);
        auto &kernel = runtime.world_raw_quarantine(0);
        const auto before = runtime.read_wind_field(0, 0);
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
            CHECK(runtime.wind_field_readout_is_current(before));
        }
        CHECK_THROWS_AS((void)runtime.read_wind_field(0, nan), std::invalid_argument);
    }

    TEST_CASE("wind is an independent metric Field with one current setup writer") {
        using namespace runtime::environment;
        static_assert(!std::is_default_constructible_v<WindFieldReadout>);
        static_assert(!std::is_default_constructible_v<WindFieldWriter>);
        WorldBatchRuntime runtime(2), foreign(2);
        const auto terrain = runtime.read_terrain_elevation(0, 0, 0);
        const auto initial = runtime.read_wind_field(0, 1000);
        const auto sibling = runtime.read_wind_field(1, 1000);
        CHECK(initial.source().kind() == runtime::state::StateKind::Field);
        CHECK(initial.source().state_id() == "environment.atmosphere.wind");
        CHECK(initial.source().state_id() != terrain.source().state_id());
        CHECK_FALSE(initial.source().same_state_instance(sibling.source()));
        CHECK(initial.wind_to_mps().x == doctest::Approx(14));
        CHECK(initial.wind_to_mps().y == doctest::Approx(0).epsilon(1e-12));
        const auto writer = runtime.bind_wind_field_writer("scenario.wind", initial);
        CHECK(writer.writer_id() == "scenario.wind");
        CHECK_THROWS_AS((void)runtime.bind_wind_field_writer("overlap", initial), std::logic_error);
        CHECK(foreign.commit_wind_field({10, 0, 0}, writer) ==
              WindFieldAdmission::SourceNotCurrent);
        auto &kernel = runtime.world_raw_quarantine(0);
        SimulationKernelTerrainTestAccess::clear_world_state_mutated(kernel);
        CHECK_THROWS_AS(kernel.set_wind(12, 30, 0), std::logic_error);
        CHECK_FALSE(SimulationKernelTerrainTestAccess::world_state_mutated(kernel));
        CHECK(runtime.commit_wind_field({std::numeric_limits<double>::quiet_NaN(), 0, 0}, writer) ==
              WindFieldAdmission::InvalidParameters);
        CHECK(runtime.wind_field_readout_is_current(initial));
        CHECK_FALSE(SimulationKernelTerrainTestAccess::world_state_mutated(kernel));
        CHECK(runtime.commit_wind_field({20, 270, 2}, writer) == WindFieldAdmission::Admitted);
        const auto current = runtime.read_wind_field(0, 1000);
        CHECK(current.wind_to_mps().x == doctest::Approx(22));
        CHECK(initial.source().same_state_instance(current.source()));
        CHECK_FALSE(initial.source().same_logical_revision(current.source()));
        CHECK_FALSE(runtime.wind_field_readout_is_current(initial));
        CHECK(runtime.wind_field_readout_is_current(sibling));
        CHECK(runtime.terrain_elevation_readout_is_current(terrain));
        CHECK(runtime.commit_wind_field({20, 270, 2}, writer) ==
              WindFieldAdmission::SourceNotCurrent);

        const auto wind_writer = runtime.bind_wind_field_writer("independent.wind", current);
        CHECK_THROWS_AS(kernel.set_geodetic_anchor(30, 120, 0), std::logic_error);
        const auto terrain_writer =
            runtime.bind_terrain_resource_writer("independent.terrain", terrain);
        CHECK(runtime.commit_terrain_resource(resource_request(eastern_root()), terrain_writer) ==
              TerrainResourceAdmission::Admitted);
        CHECK_FALSE(runtime.terrain_elevation_readout_is_current(terrain));
        CHECK(runtime.wind_field_readout_is_current(current));
        CHECK(runtime.commit_wind_field({5, 90, -10}, wind_writer) == WindFieldAdmission::Admitted);
        CHECK(runtime.read_wind_field(0, 1000).wind_to_mps().x == doctest::Approx(0));
    }

    TEST_CASE("destructive setup retires wind and terrain writers only in admitted Worlds") {
        using runtime::environment::WindFieldAdmission;
        for (bool layout : {false, true}) {
            for (bool change : {false, true}) {
                CAPTURE(layout);
                CAPTURE(change);
                RuntimeFacade facade(2);
                // Start with the same calm wind and default frame as an omitted setup row.
                facade.apply_world_setup_batch({42, 43}, {}, {}, {}, {}, {0.2});
                const auto before = facade.read_wind_field(0, 0);
                const auto sibling = facade.read_wind_field(1, 0);
                const auto writer = facade.bind_wind_field_writer("previous", before);
                const auto peer = facade.bind_wind_field_writer("peer", sibling);
                auto &batch =
                    runtime::facade::testing::RuntimeFacadeTestAccess::world_batch_runtime(facade);
                const auto terrain = batch.bind_terrain_resource_writer(
                    "previous.terrain", batch.read_terrain_elevation(0, 0, 0));
                const auto other = batch.bind_terrain_resource_writer(
                    "peer.terrain", batch.read_terrain_elevation(1, 0, 0));
                const auto previous = facade.native_snapshot_expectation(0);
                RuntimeWorldLayoutRequest one{};
                one.seed = 99;
                one.time_steps = {0.1};
                BatchWorldSetupRequest all{};
                all.seeds = {99, 100};
                all.time_steps = {0.1, 0.3};
                if (change) {
                    one.wind_speed_mps = 17;
                    one.wind_dir_from_deg = 270;
                    one.anchor_latitude_deg = 32;
                    one.anchor_longitude_deg = 115;
                    all.wind_assignments = {{0, 17, 270, 0}};
                    all.geodetic_anchor_assignments = {{0, 32, 115, 0}};
                }
                if (layout)
                    facade.apply_world_layout(one);
                else
                    facade.apply_world_setup(all);
                REQUIRE(facade.batch_failure_status().healthy);
                CHECK(facade.world_time_step(0) == 0.1);
                CHECK(facade.world_time_step(1) == (layout ? 0.2 : 0.3));
                CHECK_FALSE(facade.wind_field_readout_is_current(before));
                CHECK(facade.commit_wind_field({5, 270, 0}, writer) ==
                      WindFieldAdmission::SourceNotCurrent);
                const auto current = facade.read_wind_field(0, 0);
                CHECK_FALSE(current.source().same_state_instance(before.source()));
                CHECK(current.wind_to_mps().x == doctest::Approx(change ? 17 : 0));
                auto &kernel = batch.world_raw_quarantine(0);
                CHECK(kernel.get_geodetic_anchor().latitude_deg == one.anchor_latitude_deg);
                CHECK(kernel.get_geodetic_anchor().longitude_deg == one.anchor_longitude_deg);
                CHECK(facade.validate_native_snapshot_expectation(0, previous).status ==
                      RuntimeNativeSnapshotCheckStatus::RetiredExpectation);
                CHECK(facade.wind_field_readout_is_current(sibling) == layout);
                CHECK(
                    facade.commit_wind_field({4, 0, 0}, peer) ==
                    (layout ? WindFieldAdmission::Admitted : WindFieldAdmission::SourceNotCurrent));
                using runtime::environment::TerrainResourceAdmission;
                const auto resource = resource_request(eastern_root());
                CHECK(batch.commit_terrain_resource(resource, terrain) ==
                      TerrainResourceAdmission::SourceNotCurrent);
                CHECK(batch.commit_terrain_resource(resource, other) ==
                      (layout ? TerrainResourceAdmission::Admitted
                              : TerrainResourceAdmission::SourceNotCurrent));
                const auto replacement = facade.bind_wind_field_writer("replacement", current);
                CHECK(facade.commit_wind_field({3, 0, 0}, replacement) ==
                      WindFieldAdmission::Admitted);
            }
        }
    }

    TEST_CASE("wind writer scopes retire on reset restore release and destruction") {
        using namespace runtime::environment;
        WorldBatchRuntime runtime(2);
        auto before = runtime.read_wind_field(0, 0);
        {
            const auto a = runtime.bind_wind_field_writer("temporary", before);
            const auto copy = a;
            CHECK(copy.writer_id() == "temporary");
        }
        auto writer = runtime.bind_wind_field_writer("replacement", before);
        const auto sibling = runtime.read_wind_field(1, 0);
        runtime.reset_world(0);
        CHECK_FALSE(runtime.wind_field_readout_is_current(before));
        CHECK(runtime.wind_field_readout_is_current(sibling));
        CHECK(runtime.commit_wind_field({1, 2, 3}, writer) == WindFieldAdmission::SourceNotCurrent);
        before = runtime.read_wind_field(0, 0);
        writer = runtime.bind_wind_field_writer("restore", before);
        auto &kernel = runtime.world_raw_quarantine(0);
        const auto saved = runtime::contracts::serialize_native_scenario_settings(kernel);
        REQUIRE(runtime::contracts::restore_native_scenario_settings(kernel,
                                                                     {saved.begin(), saved.end()}));
        // Restoring identical static settings is not a new wind publication;
        // restoring a different actual wind source retires the binding.
        CHECK(runtime.wind_field_readout_is_current(before));
        CHECK(runtime.commit_wind_field({3, 270, 0}, writer) == WindFieldAdmission::Admitted);
        before = runtime.read_wind_field(0, 0);
        writer = runtime.bind_wind_field_writer("old.settings", before);
        REQUIRE(runtime::contracts::restore_native_scenario_settings(kernel,
                                                                     {saved.begin(), saved.end()}));
        CHECK_FALSE(runtime.wind_field_readout_is_current(before));
        CHECK(runtime.commit_wind_field({1, 2, 3}, writer) == WindFieldAdmission::SourceNotCurrent);
        std::optional<WindFieldWriter> retired;
        {
            RuntimeFacade transient(1);
            retired =
                transient.bind_wind_field_writer("destroyed", transient.read_wind_field(0, 0));
        }
        RuntimeFacade other(1);
        CHECK(other.commit_wind_field({1, 2, 3}, *retired) == WindFieldAdmission::SourceNotCurrent);
    }

    TEST_CASE("published wind reaches actual Air-relative physics and native branch futures") {
        using namespace runtime::environment;
        WorldBatchRuntime runtime(1);
        auto &kernel = runtime.world_raw_quarantine(0);
        auto lease = kernel.acquire_world_lease();
        auto &world = lease.world();
        const auto body = world.entity()
                              .set<Transform>({0, 0, 1000, 0, 0, 0})
                              .set<Velocity>({100, 0, 0})
                              .set<AeroState>({});
        REQUIRE(kernel.run_exact_stage_direct("ComputeAeroState"));
        const auto q_before = body.get<AeroState>()->dynamic_pressure;
        const auto writer =
            runtime.bind_wind_field_writer("actual.air.input", runtime.read_wind_field(0, 1000));
        REQUIRE(runtime.commit_wind_field({20, 270, 0}, writer) == WindFieldAdmission::Admitted);
        REQUIRE(kernel.run_exact_stage_direct("ComputeAeroState"));
        const auto q_after = body.get<AeroState>()->dynamic_pressure;
        CHECK(q_after / q_before == doctest::Approx((80.0 * 80.0) / (86.0 * 86.0)));

        RuntimeFacade facade(1);
        const auto input =
            facade.bind_wind_field_writer("fork.wind", facade.read_wind_field(0, 1000));
        REQUIRE(facade.commit_wind_field({17, 47, 2}, input) == WindFieldAdmission::Admitted);
        const auto source = facade.read_wind_field(0, 1000);
        auto child = facade.fork_native_branch(0, std::string(64, 'a'), 4);
        REQUIRE(child != nullptr);
        for (int i = 0; i < 3; ++i) {
            REQUIRE(child->step_pilot_actions({}));
            facade.step_batch();
            CHECK(child->snapshot_facts().state_digest ==
                  facade.native_snapshot_facts(0).state_digest);
            CHECK(facade.wind_field_readout_is_current(source));
        }
    }

    TEST_CASE("only a successful terrain restore supersedes the target setup writer") {
        using namespace runtime::contracts;
        using runtime::environment::TerrainResourceAdmission;
        SimulationKernel source;
        REQUIRE(source.load_eastern_plain_terrain_fixture(eastern_root().string()));
        const auto bytes = serialize_native_terrain_resource_closure(source);
        WorldBatchRuntime batch(2);
        auto &target = batch.world_raw_quarantine(0);
        const auto previous = batch.read_terrain_elevation(0, 0, 0);
        const auto sibling = batch.read_terrain_elevation(1, 0, 0);
        const auto writer = batch.bind_terrain_resource_writer("setup", previous);
        const auto peer = batch.bind_terrain_resource_writer("peer", sibling);
        const auto request = resource_request(eastern_root());
        REQUIRE_FALSE(
            restore_native_terrain_resource_closure(target, {bytes.begin(), bytes.end() - 1}));
        CHECK(batch.terrain_elevation_readout_is_current(previous));
        SUBCASE("a rejected restore preserves the right to commit") {
            CHECK(batch.commit_terrain_resource(request, writer) ==
                  TerrainResourceAdmission::Admitted);
        }
        SUBCASE("intentional replacement is not competing ordinary setup") {
            REQUIRE(restore_native_terrain_resource_closure(target, {bytes.begin(), bytes.end()}));
            CHECK_FALSE(batch.terrain_elevation_readout_is_current(previous));
            CHECK(batch.commit_terrain_resource(request, writer) ==
                  TerrainResourceAdmission::SourceNotCurrent);
        }
        CHECK(batch.terrain_elevation_readout_is_current(sibling));
        CHECK(batch.commit_terrain_resource(request, peer) == TerrainResourceAdmission::Admitted);
    }

    TEST_CASE("explicit terrain setup writer has exclusive current scope and one final publisher") {
        static_assert(
            !std::is_default_constructible_v<runtime::environment::TerrainResourceWriter>);
        using Admission = runtime::environment::TerrainResourceAdmission;
        WorldBatchRuntime runtime(2);
        WorldBatchRuntime foreign(2);
        const auto initial = runtime.read_terrain_elevation(0, 0.0, 0.0);
        const auto sibling = runtime.read_terrain_elevation(1, 0.0, 0.0);
        const auto request = resource_request(eastern_root());
        const auto writer = runtime.bind_terrain_resource_writer("scenario.terrain", initial);
        CHECK(writer.writer_id() == "scenario.terrain");
        CHECK(writer.world_index() == 0);
        CHECK_THROWS_AS((void)runtime.bind_terrain_resource_writer("other.producer", initial),
                        std::logic_error);
        CHECK(foreign.commit_terrain_resource(request, writer) == Admission::SourceNotCurrent);
        CHECK(runtime.admit_terrain_resource(request, initial) == Admission::ResourceRejected);
        CHECK(runtime.terrain_elevation_readout_is_current(initial));
        CHECK(runtime.terrain_elevation_readout_is_current(sibling));

        // A rejected candidate is no publication and does not consume the chosen
        // writer. The existing exact-population owner does the actual decoding.
        auto unsupported = request;
        unsupported.elevation_unit = "kilometre";
        CHECK(runtime.commit_terrain_resource(unsupported, writer) ==
              Admission::UnsupportedSelection);
        CHECK(runtime.terrain_elevation_readout_is_current(initial));
        RelocatedFixture broken;
        RelocatedFixture::change_one_byte(broken.root /
                                          frozen::kExpectedRastersLandcoverU8.relative_path);
        CHECK(runtime.commit_terrain_resource(resource_request(broken.root), writer) ==
              Admission::ResourceRejected);
        CHECK(runtime.terrain_elevation_readout_is_current(initial));
        REQUIRE(runtime.commit_terrain_resource(request, writer) == Admission::Admitted);
        CHECK_FALSE(runtime.terrain_elevation_readout_is_current(initial));
        CHECK(runtime.terrain_elevation_readout_is_current(sibling));
        CHECK(runtime.commit_terrain_resource(request, writer) == Admission::SourceNotCurrent);

        // The same native owner still serves actual height/slope consumers; this
        // write grant never grants a ground runtime or a numerical deformation.
        const auto published = runtime.read_terrain_elevation(0, 0.0, 0.0);
        auto &kernel = runtime.world_raw_quarantine(0);
        CHECK(kernel.get_ground_terrain_observation(0.0, 0.0)[0] == published.elevation_m());
        const auto next = runtime.bind_terrain_resource_writer("next.setup", published);
        REQUIRE(runtime.set_terrain_raster_layout(
            0, IEnvironmentModel::TerrainRasterLayout::ColumnMajor));
        CHECK(runtime.commit_terrain_resource(request, next) == Admission::SourceNotCurrent);
        const auto converted = runtime.read_terrain_elevation(0, 0.0, 0.0);
        const auto replacement =
            runtime.bind_terrain_resource_writer("after.representation", converted);
        runtime.reset_world(0);
        CHECK(runtime.commit_terrain_resource(request, replacement) == Admission::SourceNotCurrent);
        CHECK(runtime.terrain_elevation_readout_is_current(sibling));
        CHECK_THROWS_AS((void)runtime.bind_terrain_resource_writer("stale", initial),
                        std::invalid_argument);
    }

    TEST_CASE(
        "terrain writer lifetime releases only its selected authority and not sibling scopes") {
        using Writer = runtime::environment::TerrainResourceWriter;
        using Admission = runtime::environment::TerrainResourceAdmission;
        WorldBatchRuntime runtime(2);
        const auto initial = runtime.read_terrain_elevation(0, 0.0, 0.0);
        const auto other = runtime.read_terrain_elevation(1, 0.0, 0.0);
        const auto sibling_writer = runtime.bind_terrain_resource_writer("sibling.setup", other);
        {
            const auto temporary = runtime.bind_terrain_resource_writer("temporary", initial);
            const auto copy = temporary;
            CHECK(copy.writer_id() == temporary.writer_id());
            CHECK_THROWS_AS((void)runtime.bind_terrain_resource_writer("overlap", initial),
                            std::logic_error);
        }
        const auto replacement = runtime.bind_terrain_resource_writer("replacement", initial);
        CHECK(runtime.commit_terrain_resource(resource_request(eastern_root()), sibling_writer) ==
              Admission::Admitted);
        CHECK(runtime.terrain_elevation_readout_is_current(initial));
        CHECK(runtime.commit_terrain_resource(resource_request(eastern_root()), replacement) ==
              Admission::Admitted);
        std::optional<Writer> retired;
        {
            WorldBatchRuntime transient(1);
            retired = transient.bind_terrain_resource_writer(
                "retired", transient.read_terrain_elevation(0, 0.0, 0.0));
        }
        CHECK(runtime.commit_terrain_resource(resource_request(eastern_root()), *retired) ==
              Admission::SourceNotCurrent);
    }

    TEST_CASE("terrain closure and envelope share bounded little-endian fields") {
        namespace bytes = environment::terrain_bytes;
        const std::vector<std::uint8_t> expected{0xff, 0x34, 0x12, 0x80, 8, 7, 6,   5, 4,  3,
                                                 2,    1,    3,    0,    0, 0, 'a', 0, 'b'};
        const auto encode = [](auto &target) {
            bytes::append_u32(target, 0x801234ffU);
            bytes::append_u64(target, 0x0102030405060708ULL);
            bytes::append_string(target, std::string("a\0b", 3));
        };
        std::vector<std::uint8_t> closure;
        std::string envelope;
        encode(closure);
        encode(envelope);
        CHECK(closure == expected);
        CHECK(std::vector<std::uint8_t>(envelope.begin(), envelope.end()) == expected);
        std::size_t cursor = 0;
        std::uint32_t small = 0;
        std::uint64_t large = 0;
        std::string value;
        REQUIRE(bytes::read_u32(expected, cursor, small));
        CHECK(small == 0x801234ffU);
        REQUIRE(bytes::read_u64(expected, cursor, large));
        CHECK(large == 0x0102030405060708ULL);
        CHECK(cursor == 12);
        REQUIRE(bytes::read_string(expected, cursor, value));
        CHECK(value == std::string("a\0b", 3));
        CHECK(cursor == expected.size());
        for (std::size_t n = 0; n < expected.size(); ++n) {
            const std::vector<std::uint8_t> truncated(expected.begin(), expected.begin() + n);
            const std::size_t start = n < 4 ? 0 : n < 12 ? 4 : 12;
            cursor = start;
            if (n < 4)
                CHECK_FALSE(bytes::read_u32(truncated, cursor, small));
            else if (n < 12)
                CHECK_FALSE(bytes::read_u64(truncated, cursor, large));
            else
                CHECK_FALSE(bytes::read_string(truncated, cursor, value));
            CHECK(cursor == start);
        }
        cursor = 0;
        CHECK_FALSE(bytes::read_string({255, 255, 255, 255}, cursor, value));
        CHECK(cursor == 0);
        cursor = std::numeric_limits<std::size_t>::max();
        CHECK_FALSE(bytes::read_u32(expected, cursor, small));
        CHECK_FALSE(bytes::read_u64(expected, cursor, large));
        CHECK_FALSE(bytes::read_string(expected, cursor, value));
        CHECK(cursor == std::numeric_limits<std::size_t>::max());
        CHECK(value == std::string("a\0b", 3));
    }

    TEST_CASE("absent terrain is a no-op only on a settings-only receiver") {
        using namespace runtime::contracts;
        SimulationKernel source;
        const auto empty = serialize_native_terrain_resource_closure(source);
        REQUIRE(empty.empty());
        WorldBatchRuntime batch(1);
        auto &receiver = batch.world_raw_quarantine(0);
        for (int stage = 0; stage < 3; ++stage) {
            CAPTURE(stage);
            if (stage == 1)
                REQUIRE(receiver.load_eastern_plain_terrain_fixture(eastern_root().string()));
            if (stage == 2)
                REQUIRE(receiver.load_eastern_plain_field_overlay(eastern_root().string()));
            const auto state = observe(receiver);
            const auto terrain = batch.read_terrain_elevation(0, 0, 0);
            const auto wind = batch.read_wind_field(0, 0);
            SimulationKernelTerrainTestAccess::clear_world_state_mutated(receiver);
            CHECK(restore_native_terrain_resource_closure(receiver, {empty.begin(), empty.end()}) ==
                  (stage == 0));
            CHECK(batch.terrain_elevation_readout_is_current(terrain));
            CHECK(batch.wind_field_readout_is_current(wind));
            check_same_state(state, receiver);
        }
        CHECK_THROWS((void)serialize_native_terrain_resource_closure(receiver));
    }

    TEST_CASE(
        "paired terrain restore republishes even identical wind in just the receiving World") {
        using Codec = runtime::contracts::NativeWorldStateCodec;
        SimulationKernel source;
        REQUIRE(source.load_eastern_plain_terrain_fixture(eastern_root().string()));
        const auto pair = Codec::capture_scenario_transfer(source);
        WorldBatchRuntime batch(2);
        const auto wind = batch.read_wind_field(0, 0);
        const auto writer = batch.bind_wind_field_writer("target", wind);
        const auto peer = batch.read_wind_field(1, 0);
        REQUIRE(Codec::restore_scenario_transfer(batch.world_raw_quarantine(0), pair));
        const auto after = batch.read_wind_field(0, 0);
        CHECK(after.wind_to_mps().x == wind.wind_to_mps().x);
        CHECK(after.wind_to_mps().y == wind.wind_to_mps().y);
        CHECK_FALSE(batch.wind_field_readout_is_current(wind));
        CHECK(batch.commit_wind_field({1, 2, 3}, writer) ==
              runtime::environment::WindFieldAdmission::SourceNotCurrent);
        CHECK(batch.wind_field_readout_is_current(peer));
    }

    TEST_CASE("selected metric terrain closure round-trips through the native state owner") {
        SimulationKernel source;
        SimulationKernel target;
        const auto root = eastern_root().string();
        REQUIRE(source.load_eastern_plain_terrain_fixture(root));
        REQUIRE(
            source.set_terrain_raster_layout(IEnvironmentModel::TerrainRasterLayout::ColumnMajor));

        const auto encoded = runtime::contracts::serialize_native_terrain_resource_closure(source);
        CHECK_FALSE(encoded.empty());
        REQUIRE(runtime::contracts::restore_native_terrain_resource_closure(
            target, std::vector<std::uint8_t>(encoded.begin(), encoded.end())));
        CHECK(runtime::contracts::serialize_native_terrain_resource_closure(target) == encoded);
        for (const auto &[x, y] : std::array<std::pair<double, double>, 3>{
                 {{0.0, 0.0},
                  {frozen::kOriginXYM[0], frozen::kOriginXYM[1]},
                  {frozen::kOriginXYM[0] + 500.0, frozen::kOriginXYM[1] - 700.0}}}) {
            CHECK(target.get_ground_terrain_observation(x, y)[0] ==
                  doctest::Approx(source.get_ground_terrain_observation(x, y)[0]));
        }

        auto corrupted = std::vector<std::uint8_t>(encoded.begin(), encoded.end());
        corrupted.back() ^= 1U;
        const auto before = target.get_ground_terrain_observation(0.0, 0.0)[0];
        CHECK_FALSE(runtime::contracts::restore_native_terrain_resource_closure(target, corrupted));
        CHECK(target.get_ground_terrain_observation(0.0, 0.0)[0] == doctest::Approx(before));
    }

    TEST_CASE(
        "selected terrain transfer reconstructs query partitions instead of persisting caches") {
        using Access = environment::DefaultEnvironmentTestAccess;
        auto source = make_default_environment_model();
        auto receiver = make_default_environment_model();
        REQUIRE(environment::load_eastern_plain_terrain_fixture(*source, eastern_root()));
        runtime::environment::TerrainResourceClosure before, after;
        REQUIRE(environment::export_eastern_plain_terrain_closure(*source, &before));
        CHECK_FALSE(Access::cached_elevation_partitions(*source));
        REQUIRE(source->read_terrain_elevation_region({0, 0, 8, 8}));
        const auto cached = Access::cached_elevation_partitions(*source);
        REQUIRE(cached);
        REQUIRE(environment::export_eastern_plain_terrain_closure(*source, &after));
        CHECK(before.payload == after.payload);
        CHECK(before.payload_sha256 == after.payload_sha256);
        REQUIRE(environment::restore_eastern_plain_terrain_closure(*receiver, after));
        CHECK_FALSE(Access::cached_elevation_partitions(*receiver));
        REQUIRE(receiver->read_terrain_elevation_region({0, 0, 8, 8}));
        REQUIRE(Access::cached_elevation_partitions(*receiver));
        CHECK(Access::cached_elevation_partitions(*receiver) != cached);
    }

    TEST_CASE("paired terrain and settings restore validates before one Environment publication") {
        using Codec = runtime::contracts::NativeWorldStateCodec;
        SimulationKernel source;
        WorldBatchRuntime batch(1);
        auto &receiver = batch.world_raw_quarantine(0);
        REQUIRE(source.load_eastern_plain_terrain_fixture(eastern_root().string()));
        REQUIRE(
            source.set_terrain_raster_layout(IEnvironmentModel::TerrainRasterLayout::ColumnMajor));
        source.set_wind(14.0, 47.0, 2.0);
        source.set_sun_direction(17.0, 25.0);
        source.set_maritime_state(3.0, 45.0, 7.0);
        source.set_maritime_thermocline(80.0, 4.0);
        source.add_zone("retained", 10.0, 20.0, 100.0, 200.0, 45.0,
                        static_cast<int>(IEnvironmentModel::SurfaceType::Concrete));
        // Standalone settings never silently drops the resource.
        CHECK_THROWS((void)runtime::contracts::serialize_native_scenario_settings(source));
        const auto transfer = Codec::capture_scenario_transfer(source);
        REQUIRE_FALSE(transfer.terrain.empty());
        CHECK_FALSE(runtime::contracts::restore_native_scenario_settings(
            receiver, {transfer.settings.begin(), transfer.settings.end()}));
        const auto initial = batch.read_terrain_elevation(0, 0.0, 0.0);
        REQUIRE(Codec::restore_scenario_transfer(receiver, transfer));
        CHECK_FALSE(batch.terrain_elevation_readout_is_current(initial));
        CHECK(Codec::capture_scenario_transfer(receiver) == transfer);
        const auto before = Codec::capture_scenario_transfer(receiver);
        const auto facts = batch.read_terrain_elevation(0, 0.0, 0.0);
        SimulationKernelTerrainTestAccess::clear_world_state_mutated(receiver);
        auto broken = transfer;
        SUBCASE("missing companion") {
            broken.terrain.clear();
        }
        SUBCASE("truncated companion") {
            broken.terrain.pop_back();
        }
        SUBCASE("changed companion") {
            broken.terrain.back() ^= 1;
        }
        SUBCASE("resource schema must be a string") {
            auto value = nlohmann::json::parse(broken.settings);
            value["schema"] = 1;
            broken.settings = value.dump();
        }
        SUBCASE("terrain digest must be a string") {
            auto value = nlohmann::json::parse(broken.settings);
            value["terrain_sha256"] = nullptr;
            broken.settings = value.dump();
        }
        SUBCASE("unknown envelope field") {
            auto value = nlohmann::json::parse(broken.settings);
            value["unknown"] = true;
            broken.settings = value.dump();
        }
        SUBCASE("invalid settings fail before terrain publication") {
            auto value = nlohmann::json::parse(broken.settings);
            value["settings"]["missile_tuning"]["pn_los_rate_source"] = 99;
            broken.settings = value.dump();
        }
        SUBCASE("valid outer digest is not valid owner-defined terrain") {
            broken.terrain.back() ^= 1;
            auto value = nlohmann::json::parse(broken.settings);
            value["terrain_sha256"] = echelon_forge::kernel::sha256_hex(broken.terrain);
            broken.settings = value.dump();
        }
        SUBCASE("recomputed inner and outer hashes do not admit altered fixed geometry") {
            const auto body = broken.terrain.find("terrain-closure.v1");
            REQUIRE(body != std::string::npos);
            const auto old_digest =
                echelon_forge::kernel::sha256_hex(std::string_view(broken.terrain).substr(body));
            const auto digest_position = broken.terrain.find(old_digest);
            REQUIRE(digest_position < body);
            broken.terrain.back() ^= 1;
            broken.terrain.replace(
                digest_position, old_digest.size(),
                echelon_forge::kernel::sha256_hex(std::string_view(broken.terrain).substr(body)));
            auto value = nlohmann::json::parse(broken.settings);
            value["terrain_sha256"] = echelon_forge::kernel::sha256_hex(broken.terrain);
            broken.settings = value.dump();
        }
        CHECK_FALSE(Codec::restore_scenario_transfer(receiver, broken));
        CHECK(Codec::capture_scenario_transfer(receiver) == before);
        CHECK(batch.terrain_elevation_readout_is_current(facts));
        CHECK_FALSE(SimulationKernelTerrainTestAccess::world_state_mutated(receiver));
        CHECK(Codec::capture_scenario_transfer(source) == transfer);
    }

    TEST_CASE("held overlay history restores after the selected files and original owner retire") {
        using Codec = runtime::contracts::NativeWorldStateCodec;
        using Layout = IEnvironmentModel::TerrainRasterLayout;
        runtime::contracts::NativeLocalEntityIndex index;
        const auto [saved, initial] = [&] {
            SimulationKernel source;
            source.reset(817);
            RelocatedFixture copy;
            REQUIRE(source.load_eastern_plain_terrain_fixture(copy.root.string()));
            REQUIRE(source.load_eastern_plain_field_overlay(copy.root.string()));
            REQUIRE(source.set_terrain_raster_layout(Layout::ColumnMajor));
            source.set_wind(14.0, 47.0, 2.0);
            source.set_sun_direction(17.0, 25.0);
            source.add_zone("selected", 22, 14, 14, 80, 30,
                            static_cast<int>(IEnvironmentModel::SurfaceType::Concrete));
            const auto initial = observe(source);
            REQUIRE(initial.field[0] == 1.0);
            // Neither capture nor restore may resolve the original location again.
            REQUIRE(fs::remove(copy.root / frozen::kFieldOverlayJson.relative_path));
            REQUIRE(fs::remove(copy.root / frozen::kExpectedRastersElevationF32Le.relative_path));
            CHECK_THROWS((void)Codec::serialize_scenario_settings(source));
            CHECK_THROWS((void)Codec::serialize_terrain_resource_closure(source));
            CHECK_THROWS((void)Codec::capture_scenario_transfer(source));
            return std::pair{Codec::capture_transfer(source, 0, index), initial};
        }();
        REQUIRE_FALSE(saved.scenario.terrain.empty());
        SimulationKernel standalone;
        const auto original = Codec::capture_scenario_transfer(standalone);
        CHECK_FALSE(Codec::restore_scenario_transfer(standalone, saved.scenario));
        CHECK_FALSE(Codec::restore_terrain_resource_closure(
            standalone, {saved.scenario.terrain.begin(), saved.scenario.terrain.end()}));
        CHECK_FALSE(SimulationKernelTerrainTestAccess::world_state_mutated(standalone));
        CHECK(Codec::capture_scenario_transfer(standalone) == original);
        const auto epoch = Codec::snapshot_incarnation(standalone);
        auto mixed = Codec::capture_transfer(standalone, 0, index);
        mixed.scenario.terrain = saved.scenario.terrain;
        CHECK_THROWS_WITH_AS((void)Codec::restore_transfer(standalone, mixed),
                             "native_state_transfer.event_history_mismatch", std::invalid_argument);
        CHECK_FALSE(epoch.expired());
        CHECK(Codec::capture_scenario_transfer(standalone) == original);
        SimulationKernel first, second;
        (void)Codec::restore_transfer(first, saved);
        (void)Codec::restore_transfer(second, saved);
        CHECK(Codec::capture_transfer(first, 0, index).scenario == saved.scenario);
        CHECK(Codec::capture_transfer(second, 0, index).scenario == saved.scenario);
        CHECK(observe(first).field == initial.field);
        CHECK(observe(first).transition == initial.transition);
        CHECK(observe(first).terrain == initial.terrain);
        REQUIRE(first.set_terrain_raster_layout(Layout::ColumnMajor));
        CHECK(Codec::capture_transfer(first, 0, index).scenario == saved.scenario);
        REQUIRE(first.set_terrain_raster_layout(Layout::RowMajor));
        CHECK(observe(first).field == initial.field);
        REQUIRE(first.load_eastern_plain_terrain_fixture(eastern_root().string()));
        CHECK(observe(first).field[0] == 0.0);
        CHECK(observe(second).field == initial.field);
        CHECK(Codec::capture_transfer(second, 0, index).scenario == saved.scenario);
    }

    TEST_CASE("held overlay history survives a flat profile without becoming a terrain input") {
        using Codec = runtime::contracts::NativeWorldStateCodec;
        SimulationKernel source, receiver;
        REQUIRE(source.load_eastern_plain_terrain_fixture(eastern_root().string()));
        const auto raster = observe(source);
        source.set_terrain_type("flat");
        const auto flat = observe(source);
        REQUIRE(source.load_eastern_plain_field_overlay(eastern_root().string()));
        runtime::contracts::NativeLocalEntityIndex ids;
        const auto saved = Codec::capture_transfer(source, 0, ids);
        (void)Codec::restore_transfer(receiver, saved);
        const auto restored = observe(receiver);
        CHECK(restored.field[0] == 1.0);
        CHECK(restored.field == observe(source).field);
        CHECK(restored.terrain == flat.terrain);
        CHECK(restored.transition == flat.transition);
        CHECK_FALSE(receiver.set_terrain_raster_layout(
            IEnvironmentModel::TerrainRasterLayout::ColumnMajor));
        receiver.set_terrain_type("legacy");
        const auto active = observe(receiver);
        CHECK(active.field == restored.field);
        CHECK(active.terrain == raster.terrain);
        CHECK(active.transition == raster.transition);
        CHECK(Codec::capture_transfer(receiver, 0, ids).scenario != saved.scenario);
        CHECK(Codec::capture_transfer(source, 0, ids).scenario == saved.scenario);
    }

    TEST_CASE("held overlay history never grants a standalone restore or a different population") {
        using Scope = runtime::environment::TerrainTransferScope;
        using Closure = runtime::environment::TerrainResourceClosure;
        auto source = make_default_environment_model();
        auto receiver = make_default_environment_model();
        REQUIRE(environment::load_eastern_plain_terrain_fixture(*source, eastern_root()));
        Closure plain;
        REQUIRE(environment::export_eastern_plain_terrain_closure(*source, &plain));
        REQUIRE(environment::load_eastern_plain_field_overlay(*source, eastern_root()));
        IEnvironmentModel::Settings settings;
        Closure held;
        REQUIRE(
            environment::export_eastern_plain_terrain_closure(*source, &held, Scope::WorldHistory));
        REQUIRE(environment::export_eastern_plain_companion_settings(*source, &settings,
                                                                     Scope::WorldHistory));
        CHECK_FALSE(environment::restore_eastern_plain_terrain_closure(*source, plain));
        CHECK(source->get_ground_field_semantic_observation(0, 0).configured);
        const auto height = receiver->terrain_elevation_source_reference();
        const auto wind = receiver->wind_field_source_reference();
        REQUIRE(height);
        REQUIRE(wind);
        CHECK_FALSE(environment::restore_eastern_plain_terrain_closure(*receiver, held));
        CHECK_FALSE(environment::restore_eastern_plain_environment(*receiver, settings, held,
                                                                   Scope::TerrainOnly));
        auto reject = [&](Closure bad) {
            bad.payload_sha256 = echelon_forge::kernel::sha256_hex(
                {reinterpret_cast<const char *>(bad.payload.data()), bad.payload.size()});
            CHECK_FALSE(environment::restore_eastern_plain_environment(*receiver, settings, bad,
                                                                       Scope::WorldHistory));
            CHECK_FALSE(receiver->get_ground_field_semantic_observation(0, 0).configured);
            REQUIRE(receiver->terrain_elevation_source_reference());
            REQUIRE(receiver->wind_field_source_reference());
            CHECK(height->same_current_source(*receiver->terrain_elevation_source_reference()));
            CHECK(wind->same_current_source(*receiver->wind_field_source_reference()));
        };
        auto bad = held;
        bad.payload.pop_back();
        reject(std::move(bad));
        bad = held;
        bad.payload.push_back(0);
        reject(std::move(bad));
        bad = held;
        bad.payload.resize(held.payload.size() - frozen::kFieldOverlayJson.byte_length);
        reject(std::move(bad));
        bad = held;
        bad.descriptor_pin.digest = frozen::kFieldOverlayJson.sha256;
        reject(std::move(bad));
        bad = plain;
        bad.payload.insert(bad.payload.end(),
                           held.payload.end() - frozen::kFieldOverlayJson.byte_length,
                           held.payload.end());
        reject(std::move(bad));
        REQUIRE(environment::restore_eastern_plain_environment(*receiver, settings, held,
                                                               Scope::WorldHistory));
        CHECK(receiver->get_ground_field_semantic_observation(0, 0).configured);
        CHECK_FALSE(height->same_current_source(*receiver->terrain_elevation_source_reference()));
        CHECK_FALSE(wind->same_current_source(*receiver->wind_field_source_reference()));
        Closure current;
        REQUIRE(environment::export_eastern_plain_terrain_closure(*receiver, &current,
                                                                  Scope::WorldHistory));
        CHECK(current.payload == held.payload);
    }

    TEST_CASE("unsupported overlays reject paired capture and receiver publication") {
        using Codec = runtime::contracts::NativeWorldStateCodec;
        SimulationKernel source;
        SimulationKernel receiver;
        REQUIRE(source.load_eastern_plain_terrain_fixture(eastern_root().string()));
        const auto transfer = Codec::capture_scenario_transfer(source);
        REQUIRE(receiver.load_eastern_plain_terrain_fixture(eastern_root().string()));
        REQUIRE(receiver.load_eastern_plain_field_overlay(eastern_root().string()));
        const auto before = observe(receiver);
        SimulationKernelTerrainTestAccess::clear_world_state_mutated(receiver);
        CHECK_THROWS((void)Codec::capture_scenario_transfer(receiver));
        CHECK_FALSE(Codec::restore_scenario_transfer(receiver, transfer));
        check_same_state(before, receiver);
    }

    TEST_CASE("ordinary analytic setup replaces metric terrain but episode reset preserves it") {
        using namespace runtime::environment;
        const TerrainCellBounds cell{100, 100, 101, 101};
        const double x = frozen::kOriginXYM[0] + 100 * frozen::kStepXYM[0];
        const double y = frozen::kOriginXYM[1] + 100 * frozen::kStepXYM[1];
        for (const bool layout : {false, true}) {
            for (const std::string profile : {"flat", "legacy"}) {
                for (const bool held : {false, true}) {
                    CAPTURE(layout);
                    CAPTURE(profile);
                    CAPTURE(held);
                    RuntimeFacade fresh(2), reused(2);
                    auto request = resource_request(eastern_root());
                    if (held) {
                        request.field_overlay_pin = request.descriptor_pin;
                        request.field_overlay_pin->digest = frozen::kFieldOverlayJson.sha256;
                    }
                    for (auto index : {0U, 1U}) {
                        REQUIRE(reused.admit_terrain_resource(
                                    request, reused.read_terrain_elevation(index, x, y)) ==
                                TerrainResourceAdmission::Admitted);
                    }
                    REQUIRE(reused.read_terrain_elevation_region(0, cell));
                    reused.reset_batch();
                    const auto prior = reused.read_terrain_elevation_region(0, cell);
                    const auto peer = reused.read_terrain_elevation_region(1, cell);
                    REQUIRE(prior);
                    REQUIRE(peer);
                    const auto setup = [&](RuntimeFacade &facade, double dt) {
                        if (layout) {
                            RuntimeWorldLayoutRequest one{};
                            one.seed = 17;
                            one.terrain_type = profile;
                            one.time_steps = {dt};
                            facade.apply_world_layout(one);
                        } else {
                            facade.apply_world_setup_batch({17}, {{0, profile}}, {}, {}, {}, {dt});
                        }
                    };
                    CHECK_THROWS_AS(setup(reused, -1), std::invalid_argument);
                    CHECK(reused.terrain_elevation_region_is_current(*prior));
                    CHECK(reused.terrain_elevation_region_is_current(*peer));
                    REQUIRE(reused.batch_failure_status().healthy);
                    setup(fresh, 0.1);
                    setup(reused, 0.1);
                    const auto expected = fresh.read_terrain_elevation(0, x, y);
                    const auto actual = reused.read_terrain_elevation(0, x, y);
                    CHECK(actual.elevation_m() == expected.elevation_m());
                    CHECK(actual.source().representation_id() ==
                          expected.source().representation_id());
                    CHECK_FALSE(reused.terrain_elevation_region_is_current(*prior));
                    CHECK_FALSE(reused.read_terrain_elevation_region(0, cell));
                    CHECK_FALSE(
                        reused.set_terrain_raster_layout(0, TerrainRasterLayout::ColumnMajor));
                    CHECK(reused.terrain_elevation_region_is_current(*peer) == layout);
                    CHECK(reused.read_terrain_elevation_region(1, cell).has_value() == layout);
                    REQUIRE(reused.fork_native_branch(0, std::string(64, 'a'), 1) != nullptr);
                }
            }
        }
    }

    TEST_CASE("ordinary facade publishes only explicitly pinned held metadata with its raster") {
        using Admission = runtime::environment::TerrainResourceAdmission;
        RuntimeFacade facade(2);
        auto &kernel =
            runtime::facade::testing::RuntimeFacadeTestAccess::world_batch_runtime(facade)
                .world_raw_quarantine(0);
        RelocatedFixture files;
        auto request = resource_request(files.root);
        const auto initial = facade.read_terrain_elevation(0, 0, 0);
        const auto sibling = facade.read_terrain_elevation(1, 0, 0);
        REQUIRE(facade.admit_terrain_resource(request, initial) == Admission::Admitted);
        const auto base = observe(kernel);
        const auto current = facade.read_terrain_elevation(0, 0, 0);
        request.field_overlay_pin = request.descriptor_pin;
        CHECK(facade.admit_terrain_resource(request, current) == Admission::UnsupportedSelection);
        REQUIRE(facade.terrain_elevation_readout_is_current(current));
        request.field_overlay_pin->digest = frozen::kFieldOverlayJson.sha256;
        REQUIRE(facade.admit_terrain_resource(request, current) == Admission::Admitted);
        const auto held = observe(kernel);
        CHECK(held.field != base.field);
        CHECK(held.terrain == base.terrain);
        CHECK(held.transition == base.transition);
        const auto published = facade.read_terrain_elevation(0, 0, 0);
        RelocatedFixture::change_one_byte(files.root / frozen::kFieldOverlayJson.relative_path);
        CHECK(facade.admit_terrain_resource(request, published) == Admission::ResourceRejected);
        CHECK(facade.terrain_elevation_readout_is_current(published));
        CHECK(observe(kernel).field == held.field);
        request.field_overlay_pin.reset();
        REQUIRE(facade.admit_terrain_resource(request, published) == Admission::Admitted);
        CHECK(observe(kernel).field == base.field);
        CHECK(facade.terrain_elevation_readout_is_current(sibling));
    }

    TEST_CASE("ordinary facade admits and permutes every frozen cell with native consumer parity") {
        RuntimeFacade facade(2);
        const auto initial = facade.read_terrain_elevation(0, 0.0, 0.0);
        const auto sibling = facade.read_terrain_elevation(1, 0.0, 0.0);
        using Admission = runtime::environment::TerrainResourceAdmission;
        REQUIRE(facade.admit_terrain_resource(resource_request(eastern_root()), initial) ==
                Admission::Admitted);
        const auto published = facade.read_terrain_elevation(0, 0.0, 0.0);
        // Admission and every conversion above/below use only the ordinary facade.
        // Diagnostics inspect existing held consumers; no raw setup is performed.
        auto &kernel =
            runtime::facade::testing::RuntimeFacadeTestAccess::world_batch_runtime(facade)
                .world_raw_quarantine(0);
        const auto ground = observe(kernel);
        const auto slope = kernel.get_ground_slope_deg(0.0, 0.0);
        const auto before = SimulationKernelTerrainTestAccess::snapshot(kernel);
        std::vector<float> expected(static_cast<std::size_t>(frozen::kShape[0]) *
                                    frozen::kShape[1]);
        std::ifstream file(eastern_root() / frozen::kExpectedRastersElevationF32Le.relative_path,
                           std::ios::binary);
        REQUIRE(file.read(reinterpret_cast<char *>(expected.data()),
                          static_cast<std::streamsize>(expected.size() * sizeof(float))));
        using Layout = runtime::environment::TerrainRasterLayout;
        for (const auto layout : {Layout::RowMajor, Layout::ColumnMajor, Layout::RowMajor}) {
            REQUIRE(facade.set_terrain_raster_layout(0, layout));
            std::size_t mismatches = 0;
            for (int row = 0; row < frozen::kShape[0]; ++row) {
                for (int col = 0; col < frozen::kShape[1]; ++col) {
                    const double x = frozen::kOriginXYM[0] + col * frozen::kStepXYM[0];
                    const double y = frozen::kOriginXYM[1] + row * frozen::kStepXYM[1];
                    const auto actual = facade.read_terrain_elevation(0, x, y);
                    mismatches +=
                        actual.elevation_m() !=
                        static_cast<double>(
                            expected[static_cast<std::size_t>(row) * frozen::kShape[1] + col]);
                }
            }
            CHECK(mismatches == 0);
            const auto current = facade.read_terrain_elevation(0, 0.0, 0.0);
            CHECK(current.source().same_logical_revision(published.source()));
            CHECK(facade.terrain_elevation_readout_is_current(sibling));
            CHECK(observe(kernel).terrain == ground.terrain);
            CHECK(observe(kernel).field == ground.field);
            CHECK(observe(kernel).transition == ground.transition);
            CHECK(kernel.get_ground_slope_deg(0.0, 0.0) == slope);
            const auto after = SimulationKernelTerrainTestAccess::snapshot(kernel);
            CHECK(before.raster.surface_codes == after.raster.surface_codes);
        }
        CHECK_FALSE(facade.terrain_elevation_readout_is_current(published));
        // A failed candidate leaves the existing data, revisions and mutation flag.
        RelocatedFixture candidate;
        RelocatedFixture::change_one_byte(candidate.root /
                                          frozen::kExpectedRastersLandcoverU8.relative_path);
        const auto current = facade.read_terrain_elevation(0, 0.0, 0.0);
        SimulationKernelTerrainTestAccess::clear_world_state_mutated(kernel);
        CHECK(facade.admit_terrain_resource(resource_request(candidate.root), current) ==
              Admission::ResourceRejected);
        CHECK(facade.terrain_elevation_readout_is_current(current));
        check_same_state(ground, kernel);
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
        CHECK_FALSE(model->export_settings(&settings)); // standalone settings exclude raster state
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
