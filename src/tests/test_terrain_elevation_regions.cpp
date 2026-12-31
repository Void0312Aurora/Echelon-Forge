#include <doctest/doctest.h>

#include "core/engine/native_world_state_codec.h"
#include "core/engine/testing/simulation_kernel_terrain_test_access.h"
#include "core/engine/world_batch_runtime.h"
#include "models/environment/eastern_plain_fixture_data.h"
#include "runtime/facade/internal/testing/runtime_facade_test_access.h"
#include "runtime/facade/runtime_facade.h"
#include "tests/terrain_raster_fixture.h"

#include <filesystem>
#include <limits>
#include <type_traits>

namespace {
using Bounds = runtime::environment::TerrainCellBounds;
using Region = runtime::environment::TerrainElevationRegion;
using Relation = runtime::environment::TerrainRegionRelation;
using Access = environment::DefaultEnvironmentTestAccess;
namespace frozen = environment::eastern_plain;

auto data() {
    auto v = terrain_raster_fixture::raster_data(
        terrain_raster_fixture::inclined_plane(67, 45, 2, 100, 0.25, -0.5));
    v.horizontal_frame = "fixture.local_xy_m";
    v.vertical_datum = "fixture.height_m";
    return v;
}
auto model() {
    auto env = make_default_environment_model();
    if (!Access::replace_raster(*env, data())) throw std::runtime_error("region fixture rejected");
    return env;
}
auto root() {
    return std::filesystem::path(EF_SOURCE_ROOT) / "tests/scenario/fixtures/environment_substrate/"
                                                   "arnis_bundle_v1/eastern_plain_infantry_phase1";
}
auto request() {
    return runtime::environment::TerrainResourceRequest{
        "eastern_plain.metric_terrain",
        "1",
        {"raw-file-sha256.v1", std::string(frozen::kExpectedBundleJson.sha256)},
        root().string(),
        std::string(frozen::kHorizontalFrame),
        std::string(frozen::kVerticalDatum),
        "metre",
        std::string(frozen::kTileId)};
}
} // namespace

TEST_SUITE("terrain_elevation_regions") {
    TEST_CASE("facade regions follow their World and logical raster across storage changes") {
        RuntimeFacade facade(2);
        auto &batch =
            runtime::facade::testing::RuntimeFacadeTestAccess::world_batch_runtime(facade);
        const Bounds bounds{0, 0, 67, 45};
        CHECK_FALSE(facade.read_terrain_elevation_region(0, bounds));
        for (std::size_t i : {0U, 1U}) {
            REQUIRE(SimulationKernelTerrainTestAccess::replace_raster(batch.world_raw_quarantine(i),
                                                                      data()));
        }
        const auto whole = facade.read_terrain_elevation_region(0, bounds);
        const auto sibling = facade.read_terrain_elevation_region(1, bounds);
        REQUIRE(whole);
        REQUIRE(sibling);
        CHECK(whole->world_index() == 0);
        CHECK(whole->minimum_m() == 56);
        CHECK(whole->maximum_m() == 133);
        const auto child = facade.refine_terrain_elevation_region(*whole, {10, 10, 40, 30});
        REQUIRE(child);
        CHECK(child->relation_to(*whole) == Relation::StrictRefinement);
        CHECK_FALSE(facade.refine_terrain_elevation_region(*whole, bounds));
        REQUIRE(facade.set_terrain_raster_layout(
            0, runtime::environment::TerrainRasterLayout::ColumnMajor));
        CHECK_FALSE(facade.terrain_elevation_region_is_current(*whole));
        CHECK_FALSE(facade.refine_terrain_elevation_region(*whole, child->bounds()));
        const auto current = facade.correspond_terrain_elevation_region(*whole);
        REQUIRE(current);
        CHECK(current->same_logical_region(*whole));
        CHECK(facade.terrain_elevation_region_is_current(*current));
        batch.reset_world(0);
        CHECK_FALSE(facade.correspond_terrain_elevation_region(*current));
        CHECK(facade.terrain_elevation_region_is_current(*sibling));
    }

    TEST_CASE("owner regions preserve exact cell ranges and source frame datum through recursive "
              "refinement") {
        static_assert(!std::is_default_constructible_v<Region>);
        auto env = model();
        const auto whole = env->read_terrain_elevation_region({0, 0, 67, 45});
        REQUIRE(whole);
        CHECK(whole->source().kind() == runtime::state::StateKind::Field);
        CHECK(whole->source().state_id() == "environment.terrain.elevation");
        CHECK(whole->semantics().horizontal_frame == "fixture.local_xy_m");
        CHECK(whole->semantics().vertical_datum == "fixture.height_m");
        CHECK(whole->semantics().step_x_m == 2);
        CHECK(whole->semantics().step_y_m == -2);
        CHECK(whole->minimum_m() == 56);
        CHECK(whole->maximum_m() == 133);
        const auto child = env->refine_terrain_elevation_region(*whole, {10, 10, 40, 30});
        REQUIRE(child);
        const auto leaf = env->refine_terrain_elevation_region(*child, {17, 19, 18, 20});
        REQUIRE(leaf);
        CHECK(child->relation_to(*whole) == Relation::StrictRefinement);
        CHECK(whole->relation_to(*child) == Relation::Contains);
        CHECK(leaf->minimum_m() == 83.5);
        CHECK(leaf->minimum_m() == leaf->maximum_m());
        CHECK_FALSE(env->refine_terrain_elevation_region(*child, whole->bounds()));
        CHECK_FALSE(env->refine_terrain_elevation_region(*child, child->bounds()));
        CHECK_FALSE(env->refine_terrain_elevation_region(*leaf, child->bounds()));
        CHECK(leaf->proves_no_sample_above(83.5));
        CHECK_FALSE(leaf->proves_no_sample_above(83.49));
        CHECK_FALSE(leaf->proves_no_sample_above(std::numeric_limits<double>::infinity()));
        CHECK_FALSE(env->read_terrain_elevation_region({-1, 0, 1, 1}));
        CHECK_FALSE(env->read_terrain_elevation_region({0, 0, 68, 45}));
        CHECK_FALSE(env->read_terrain_elevation_region({0, 0, 0, 1}));
    }

    TEST_CASE("overlapping covering regions admit multiple refinement parents without a build DAG "
              "fiction") {
        auto env = model();
        const auto left = env->read_terrain_elevation_region({0, 0, 50, 45});
        const auto right = env->read_terrain_elevation_region({20, 0, 67, 45});
        REQUIRE(left);
        REQUIRE(right);
        CHECK(left->relation_to(*right) == Relation::Overlap);
        CHECK(right->relation_to(*left) == Relation::Overlap);
        const auto a = env->refine_terrain_elevation_region(*left, {25, 10, 30, 20});
        const auto b = env->refine_terrain_elevation_region(*right, {25, 10, 30, 20});
        REQUIRE(a);
        REQUIRE(b);
        CHECK(a->relation_to(*b) == Relation::SameCoverage);
        CHECK(a->minimum_m() == b->minimum_m());
        CHECK(a->maximum_m() == b->maximum_m());
        CHECK(a->relation_to(*right) == Relation::StrictRefinement);
        const auto disjoint = env->read_terrain_elevation_region({50, 0, 67, 45});
        REQUIRE(disjoint);
        CHECK(left->relation_to(*disjoint) == Relation::Disjoint);
    }

    TEST_CASE("exact storage correspondence requires the owner and never revives a prior "
              "representation") {
        auto env = model();
        const auto old = env->read_terrain_elevation_region({10, 10, 40, 30});
        REQUIRE(old);
        const auto cache = Access::cached_elevation_partitions(*env);
        REQUIRE(cache);
        REQUIRE(
            env->set_terrain_raster_layout(IEnvironmentModel::TerrainRasterLayout::ColumnMajor));
        CHECK_FALSE(env->terrain_elevation_region_is_current(*old));
        CHECK_FALSE(env->refine_terrain_elevation_region(*old, {11, 11, 20, 20}));
        const auto mapped = env->correspond_terrain_elevation_region(*old);
        REQUIRE(mapped);
        CHECK(mapped->source().same_logical_revision(old->source()));
        CHECK_FALSE(mapped->source().same_current_source(old->source()));
        CHECK(mapped->bounds() == old->bounds());
        CHECK(mapped->minimum_m() == old->minimum_m());
        CHECK(mapped->maximum_m() == old->maximum_m());
        CHECK(Access::cached_elevation_partitions(*env) == cache);
        CHECK(mapped->relation_to(*old) == Relation::Incompatible);
        REQUIRE(env->set_terrain_raster_layout(IEnvironmentModel::TerrainRasterLayout::RowMajor));
        CHECK_FALSE(env->terrain_elevation_region_is_current(*old));
        CHECK_FALSE(env->terrain_elevation_region_is_current(*mapped));
        const auto current = env->correspond_terrain_elevation_region(*old);
        REQUIRE(current);
        CHECK(env->terrain_elevation_region_is_current(*current));
    }

    TEST_CASE("region facts do not cross providers changed sources or semantic frames") {
        auto env = model(), other = model();
        const auto old = env->read_terrain_elevation_region({0, 0, 20, 20});
        REQUIRE(old);
        CHECK_FALSE(other->terrain_elevation_region_is_current(*old));
        CHECK_FALSE(other->correspond_terrain_elevation_region(*old));
        auto invalid = data();
        invalid.elevation.pop_back();
        CHECK_FALSE(Access::replace_raster(*env, std::move(invalid)));
        CHECK(env->terrain_elevation_region_is_current(*old));
        env->set_wind(20, 0, 0);
        env->add_zone("independent.surface", 0, 0, 10, 10, 0,
                      IEnvironmentModel::SurfaceType::Concrete);
        CHECK(env->terrain_elevation_region_is_current(*old));
        auto changed = data();
        changed.vertical_datum = "different.datum";
        REQUIRE(Access::replace_raster(*env, std::move(changed)));
        CHECK_FALSE(env->terrain_elevation_region_is_current(*old));
        CHECK_FALSE(env->correspond_terrain_elevation_region(*old));
        REQUIRE(Access::replace_raster(*env, data()));
        CHECK_FALSE(
            env->correspond_terrain_elevation_region(*old)); // Equal bytes, new publication.
    }

    TEST_CASE("unknown metadata and analytic fallback do not become measured region authority") {
        auto env = make_default_environment_model();
        CHECK_FALSE(env->read_terrain_elevation_region({0, 0, 1, 1}));
        auto v = data();
        v.horizontal_frame.clear();
        REQUIRE(Access::replace_raster(*env, std::move(v)));
        CHECK_FALSE(env->read_terrain_elevation_region({0, 0, 1, 1}));
        v = data();
        v.vertical_datum.clear();
        REQUIRE(Access::replace_raster(*env, std::move(v)));
        CHECK_FALSE(env->read_terrain_elevation_region({0, 0, 1, 1}));
        REQUIRE(Access::replace_raster(*env, data()));
        const auto old = env->read_terrain_elevation_region({0, 0, 1, 1});
        REQUIRE(old);
        env->set_terrain_type("flat");
        CHECK_FALSE(env->read_terrain_elevation_region({0, 0, 1, 1}));
        env->set_terrain_type("legacy");
        CHECK_FALSE(env->correspond_terrain_elevation_region(*old));
    }

    TEST_CASE("measured region extrema agree with the short ordered LOS walk") {
        auto env = make_default_environment_model();
        auto v =
            terrain_raster_fixture::raster_data(terrain_raster_fixture::east_west_ridge(100, 3));
        v.horizontal_frame = "fixture.local_xy_m";
        v.vertical_datum = "fixture.height_m";
        REQUIRE(Access::replace_raster(*env, std::move(v)));
        const auto region = env->read_terrain_elevation_region({2, 10, 19, 11});
        REQUIRE(region);
        CHECK(region->maximum_m() == 103);
        CHECK(region->proves_no_sample_above(104));
        const auto clear = env->get_terrain_line_of_sight_observation(2, 10, 4, 18, 10, 4);
        CHECK(clear.status == IEnvironmentModel::TerrainLineOfSightStatus::Visible);
        CHECK(clear.sample_count == 15);
        CHECK_FALSE(region->proves_no_sample_above(102));
        const auto blocked = env->get_terrain_line_of_sight_observation(2, 10, 2, 18, 10, 2);
        CHECK(blocked.status == IEnvironmentModel::TerrainLineOfSightStatus::Blocked);
        CHECK(blocked.blocking_x == 10);
        CHECK(blocked.blocking_terrain_height_m == 103);
        CHECK(blocked.blocking_ray_height_m == 102);
    }

    TEST_CASE(
        "kernel compatibility terrain and frame setters do not bypass a reserved final publisher") {
        WorldBatchRuntime batch(2);
        auto &kernel = batch.world_raw_quarantine(0);
        const auto prior = batch.read_terrain_elevation(0, 0, 0);
        const auto sibling = batch.read_terrain_elevation(1, 0, 0);
        const auto writer = batch.bind_terrain_resource_writer("scenario.terrain", prior);
        SimulationKernelTerrainTestAccess::clear_world_state_mutated(kernel);
        CHECK_THROWS_AS(kernel.set_terrain_type("flat"), std::logic_error);
        CHECK_THROWS_AS((void)kernel.load_eastern_plain_terrain_fixture(root().string()),
                        std::logic_error);
        CHECK_THROWS_AS(kernel.set_geodetic_anchor(30, 120, 0), std::logic_error);
        CHECK_FALSE(SimulationKernelTerrainTestAccess::world_state_mutated(kernel));
        CHECK(batch.terrain_elevation_readout_is_current(prior));
        kernel.set_wind(20, 0, 0);
        CHECK(batch.terrain_elevation_readout_is_current(prior));
        REQUIRE(batch.commit_terrain_resource(request(), writer) ==
                runtime::environment::TerrainResourceAdmission::Admitted);
        CHECK(batch.terrain_elevation_readout_is_current(sibling));
        const auto wind = batch.read_wind_field(0, 1000);
        const auto wind_writer = batch.bind_wind_field_writer("scenario.wind", wind);
        SimulationKernelTerrainTestAccess::clear_world_state_mutated(kernel);
        CHECK_THROWS_AS(kernel.set_geodetic_anchor(30, 120, 0), std::logic_error);
        CHECK_FALSE(SimulationKernelTerrainTestAccess::world_state_mutated(kernel));
        CHECK(batch.wind_field_readout_is_current(wind));
        CHECK(batch.commit_wind_field({10, 0, 0}, wind_writer) ==
              runtime::environment::WindFieldAdmission::Admitted);
        CHECK_NOTHROW(kernel.set_geodetic_anchor(30, 120, 0));
    }

    TEST_CASE("selected native receiver rebuilds regions without copying source handles or "
              "mutating resources") {
        auto source = make_default_environment_model(), receiver = make_default_environment_model();
        REQUIRE(environment::load_eastern_plain_terrain_fixture(*source, root()));
        runtime::environment::TerrainResourceClosure before, after;
        REQUIRE(environment::export_eastern_plain_terrain_closure(*source, &before));
        const auto region = source->read_terrain_elevation_region({0, 0, 10, 10});
        REQUIRE(region);
        REQUIRE(environment::export_eastern_plain_terrain_closure(*source, &after));
        CHECK(before.payload == after.payload);
        REQUIRE(environment::restore_eastern_plain_terrain_closure(*receiver, after));
        CHECK_FALSE(Access::cached_elevation_partitions(*receiver));
        CHECK_FALSE(receiver->correspond_terrain_elevation_region(*region));
        const auto own = receiver->read_terrain_elevation_region(region->bounds());
        REQUIRE(own);
        CHECK(own->minimum_m() == region->minimum_m());
        CHECK(own->maximum_m() == region->maximum_m());
        CHECK(own->semantics() == region->semantics());
        CHECK_FALSE(own->source().same_state_instance(region->source()));
        CHECK(receiver->terrain_elevation_region_is_current(*own));
    }
}
