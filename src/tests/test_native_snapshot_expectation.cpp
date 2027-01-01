#include <doctest/doctest.h>

#include "components/basic/tags.h"
#include "components/command/command_link.h"
#include "core/engine/native_world_state_codec.h"
#include "core/interfaces/engagement_event_store.h"
#include "components/physics/forces.h"
#include "core/interfaces/acoustic_model.h"
#include "core/interfaces/control_model.h"
#include "core/interfaces/effects_model.h"
#include "core/interfaces/engagement_event_recorder.h"
#include "core/interfaces/environment_model.h"
#include "core/interfaces/guidance_model.h"
#include "core/interfaces/sensor_model.h"
#include "core/interfaces/weapon_release_service.h"
#include "runtime/contracts/composition/mechanism_reference_execution_plan.v1.generated.h"
#include "runtime/facade/internal/testing/runtime_facade_test_access.h"
#include "runtime/facade/runtime_facade.h"
#include "models/environment/eastern_plain_fixture_data.h"

#include <filesystem>
#include <string>
#include <utility>
#include <vector>

namespace {
using ForkStatus = RuntimeNativeBranchForkStatus;
using runtime::facade::testing::RuntimeFacadeTestAccess;
const std::string kDigest(64, 'a');
// Register the test-only type locally. Flecs caches C++ type IDs across
// worlds; an ad hoc ID from the default world can alias a reference model.
void add_unreflected_state(flecs::world &world, flecs::entity entity) {
    ecs_component_desc_t desc{};
    desc.entity = world.entity("UnreflectedPublicationState").id();
    desc.type.size = sizeof(double);
    desc.type.alignment = alignof(double);
    const auto component = ecs_component_init(world.c_ptr(), &desc);
    REQUIRE(component == desc.entity);
    const double value = 1.0;
    ecs_set_id(world.c_ptr(), entity.id(), component, sizeof(value), &value);
}

RuntimeNativeBranchForkResult checked_fork(RuntimeFacade &facade, std::size_t world_index,
                                           const RuntimeNativeSnapshotExpectation &expected) {
    return facade.fork_native_branch_if_current(world_index, expected, kDigest, 1);
}
} // namespace

TEST_SUITE("observation_publication") {
    TEST_CASE("native source, config, and lifecycle owners invalidate actual publications") {
        RuntimeFacade facade(2);
        BatchWorldSetupRequest setup;
        WorldSpawnRequest spawn;
        spawn.type_name = "Aircraft";
        spawn.entity_name = "PublicationPilot";
        spawn.z = 2000;
        spawn.vx = 150;
        setup.spawn_requests = {spawn};
        const auto spawned = facade.apply_world_setup(setup);
        REQUIRE(spawned.entity_ids.size() == 1);
        ObservationBatchRequest request;
        request.refs = {{0, spawned.entity_ids.front()}};
        auto first = facade.publish_observation_packet(request);
        const auto moved_receipt = std::move(first);
        CHECK(moved_receipt.publication_index() == first.publication_index());
        CHECK(facade.observation_publication_is_current(first));
        CHECK(first.source_step() == 0);
        CHECK(first.packet().source_time_s == 0);
        auto &batch = RuntimeFacadeTestAccess::world_batch_runtime(facade);
        auto &source = batch.world_raw_quarantine(0);
        // Changing a different World is not a source or binding mutation.
        batch.reset_world(1, 91);
        CHECK(facade.observation_publication_is_current(first));
        source.set_time_step(0.1);
        CHECK_FALSE(facade.observation_publication_is_current(first));
        const auto configured = facade.publish_observation_packet(request);
        CHECK(configured.binding_generation() == first.binding_generation());
        CHECK(configured.configuration_sha256() == first.configuration_sha256());
        CHECK(configured.packet().source_time_s == first.packet().source_time_s);
        CHECK(facade.observation_publication_is_current(configured));
        source.set_sun_direction(12, 34);
        CHECK_FALSE(facade.observation_publication_is_current(configured));
        const auto current = facade.publish_observation_packet(request);
        // Full native source validation catches raw supported component writes,
        // even when neither the facade sequence nor simulation clock advances.
        {
            auto lease = source.acquire_world_lease();
            auto *transform =
                lease.world().entity(request.refs.front().entity_id).get_mut<Transform>();
            REQUIRE(transform != nullptr);
            transform->x += 2.0;
        }
        CHECK_FALSE(facade.observation_publication_is_current(current));
        const auto changed = facade.publish_observation_packet(request);
        CHECK(changed.packet().agent_observations.front().x == 2.0);
        RuntimeFacade moved = std::move(facade);
        CHECK_FALSE(facade.observation_publication_is_current(changed));
        CHECK(moved.observation_publication_is_current(changed));
        // Successful destructive restore retires the actual source epoch even
        // when all of its canonical contents compare equal.
        const auto bytes = runtime::contracts::serialize_native_world_state(source);
        REQUIRE(runtime::contracts::restore_native_world_state(
            source, std::vector<std::uint8_t>(bytes.begin(), bytes.end())));
        CHECK_FALSE(moved.observation_publication_is_current(changed));
        // This fixture contains one unit; choose its actual restored handle.
        // Batch spawn's display label is not a native Flecs name. Neither label
        // nor detached selector is durable cross-restore entity authority.
        const auto restored_units = source.get_all_units();
        REQUIRE(restored_units.size() == 1);
        request.refs.front().entity_id = restored_units.front().id;
        const auto restored = moved.publish_observation_packet(request);
        CHECK(restored.binding_generation() != changed.binding_generation());
        CHECK(moved.observation_publication_is_current(restored));
        source.shutdown();
        CHECK_FALSE(moved.observation_publication_is_current(restored));
        CHECK_THROWS((void)moved.publish_observation_packet(request));
        CHECK(restored.packet().agent_observations.front().x == 2.0);
    }

    TEST_CASE("failed native batch fences publication even for a healthy selected World") {
        RuntimeFacade facade(2);
        BatchWorldSetupRequest setup;
        WorldSpawnRequest spawn;
        spawn.type_name = "Aircraft";
        spawn.z = 1500;
        setup.spawn_requests = {spawn};
        ObservationBatchRequest request;
        request.refs = {{0, facade.apply_world_setup(setup).entity_ids.front()}};
        const auto publication = facade.publish_observation_packet(request);
        RuntimeWorldLayoutRequest bad;
        bad.world_index = 1;
        bad.terrain_type = "qualification.invalid_terrain";
        CHECK_THROWS(facade.apply_world_layout(bad));
        CHECK_FALSE(facade.batch_failure_status().healthy);
        CHECK_FALSE(facade.observation_publication_is_current(publication));
        CHECK_THROWS((void)facade.publish_observation_packet(request));
        CHECK(publication.packet().agent_observations.front().z == 1500);
    }

    TEST_CASE("unsupported source closure never broadens legacy observation export") {
        RuntimeFacade facade(1);
        BatchWorldSetupRequest setup;
        WorldSpawnRequest spawn;
        spawn.type_name = "Aircraft";
        spawn.entity_name = "UnqualifiedPublication";
        spawn.z = 1000;
        setup.spawn_requests = {spawn};
        ObservationBatchRequest request;
        request.refs = {{0, facade.apply_world_setup(setup).entity_ids.front()}};
        const auto first = facade.publish_observation_packet(request);
        auto &source = RuntimeFacadeTestAccess::world_batch_runtime(facade).world_raw_quarantine(0);
        {
            auto lease = source.acquire_world_lease();
            // Existing transfer owner rejects an unreflected, future-affecting
            // component. A publication must not silently omit that dependency.
            add_unreflected_state(lease.world(),
                                  lease.world().entity(request.refs.front().entity_id));
        }
        CHECK_FALSE(facade.observation_publication_is_current(first));
        CHECK_THROWS((void)facade.publish_observation_packet(request));
        CHECK(facade.export_observation_packet(request).agent_observations.size() == 1);
        CHECK(first.packet().agent_observations.size() == 1);
    }
}

TEST_SUITE("NativeSnapshotExpectation") {
    TEST_CASE("public native identity certifies actual owner lifecycle, not copied values") {
        RuntimeFacade facade(2);
        RuntimeFacade other(1);
        const auto incarnation = facade.runtime_incarnation_ref();
        const auto first = facade.runtime_world_ref();
        const auto sibling = facade.runtime_world_ref(1);
        REQUIRE(incarnation.well_formed());
        CHECK(first.incarnation == incarnation);
        CHECK(sibling.incarnation == incarnation);
        CHECK(first.world_generation != sibling.world_generation);
        CHECK(first.world_slot == 0);
        CHECK(sibling.world_slot == 1);
        CHECK(facade.runtime_world_ref_is_current(first));
        CHECK(facade.runtime_world_ref_is_current(sibling));
        CHECK(other.runtime_incarnation_ref().host == incarnation.host);
        CHECK(other.runtime_incarnation_ref() != incarnation);
        CHECK_FALSE(other.runtime_world_ref_is_current(first));
        auto detached = first;
        ++detached.world_generation;
        CHECK(detached.well_formed());
        CHECK_FALSE(facade.runtime_world_ref_is_current(detached));
        detached.world_generation = 0;
        CHECK_FALSE(facade.runtime_world_ref_is_current(detached));

        // A state mutation is not an owner retirement.
        facade.step_batch();
        CHECK(facade.runtime_world_ref_is_current(first));
        auto &batch = RuntimeFacadeTestAccess::world_batch_runtime(facade);
        batch.reset_world(0, 42);
        CHECK_FALSE(facade.runtime_world_ref_is_current(first));
        CHECK(facade.runtime_world_ref_is_current(sibling));
        const auto reset = facade.runtime_world_ref();
        CHECK(reset.incarnation == incarnation);
        CHECK(reset.world_generation != first.world_generation);

        facade.resize(1);
        CHECK_FALSE(facade.runtime_world_ref_is_current(sibling));
        CHECK(facade.runtime_world_ref_is_current(reset));
        facade.resize(2);
        CHECK_FALSE(facade.runtime_world_ref_is_current(sibling));
        CHECK(facade.runtime_world_ref(1).world_generation != sibling.world_generation);
        CHECK(facade.runtime_world_ref_is_current(reset));

        RuntimeFacade moved = std::move(facade);
        CHECK_FALSE(facade.runtime_world_ref_is_current(reset));
        CHECK(moved.runtime_world_ref_is_current(reset));
        CHECK(moved.runtime_incarnation_ref() == incarnation);

        // Checkpoints and forks publish different native owners, not duplicate
        // host identities or a copied source incarnation.
        auto branch = moved.fork_native_branch(0, kDigest, 1);
        REQUIRE(branch != nullptr);
        const auto child = branch->runtime_world_ref();
        CHECK(child.incarnation.host == incarnation.host);
        CHECK(child.incarnation != incarnation);
        CHECK(child.world_generation != reset.world_generation);
        CHECK(branch->runtime_world_ref_is_current(child));
        CHECK_FALSE(branch->runtime_world_ref_is_current(reset));
        CHECK_FALSE(moved.runtime_world_ref_is_current(child));
        auto checkpoint = branch->checkpoint();
        REQUIRE(checkpoint != nullptr);
        const auto checked = checkpoint->runtime_world_ref();
        CHECK(checked.incarnation.host == incarnation.host);
        CHECK(checked.incarnation != child.incarnation);
        CHECK_FALSE(checkpoint->runtime_world_ref_is_current(child));

        // The exact existing destructive restore boundary retires the native
        // world's numeric reference and weak snapshot epoch together.
        auto &kernel = RuntimeFacadeTestAccess::native_branch_kernel(*branch);
        const auto prior_expectation = branch->snapshot_expectation();
        const auto bytes = runtime::contracts::serialize_native_world_state(kernel);
        CHECK_FALSE(runtime::contracts::restore_native_world_state(kernel, {'!'}));
        CHECK(branch->runtime_world_ref_is_current(child));
        REQUIRE(runtime::contracts::restore_native_world_state(
            kernel, std::vector<std::uint8_t>(bytes.begin(), bytes.end())));
        CHECK_FALSE(branch->runtime_world_ref_is_current(child));
        CHECK(branch->validate_snapshot_expectation(prior_expectation).status ==
              RuntimeNativeSnapshotCheckStatus::RetiredExpectation);
        CHECK(branch->runtime_world_ref().incarnation == child.incarnation);
        const auto restored = branch->runtime_world_ref();
        kernel.shutdown();
        CHECK_FALSE(branch->runtime_world_ref_is_current(restored));
        CHECK_FALSE(branch->runtime_world_ref_is_current(child));
        CHECK(other.runtime_world_ref_is_current(other.runtime_world_ref()));
    }

    TEST_CASE("public runtime world identity is distinct from transfer or batch availability") {
        RuntimeFacade reference(
            1, std::string(
                   runtime::contracts::generated::kMechanismReferenceResolvedExecutionPlanJson));
        const auto world = reference.runtime_world_ref();
        CHECK(world.well_formed());
        CHECK(reference.runtime_world_ref_is_current(world));
        const auto snapshot = reference.native_snapshot_expectation();
        reference.step_batch();
        CHECK(reference.runtime_world_ref_is_current(world));
        CHECK_FALSE(reference.validate_native_snapshot_expectation(0, snapshot).current());
        RuntimeFacade facade(2);
        const auto before = facade.runtime_world_ref();
        RuntimeWorldLayoutRequest layout;
        layout.world_index = 1;
        layout.terrain_type = "qualification.invalid_terrain";
        CHECK_THROWS(facade.apply_world_layout(layout));
        CHECK_FALSE(facade.runtime_world_ref_is_current(before));
        CHECK_THROWS((void)facade.runtime_incarnation_ref());
        facade.reset_batch();
        CHECK_FALSE(facade.runtime_world_ref_is_current(before));
        CHECK(facade.runtime_world_ref_is_current(facade.runtime_world_ref()));
    }

    TEST_CASE("native currentness query validates owner without constructing a branch") {
        using CheckStatus = RuntimeNativeSnapshotCheckStatus;
        RuntimeFacade facade(2);
        RuntimeFacade other(1);
        auto expected = facade.native_snapshot_expectation();
        const auto sibling = facade.native_snapshot_expectation(1);
        auto checked = facade.validate_native_snapshot_expectation(0, expected);
        CHECK(checked.current());
        CHECK(checked.status == CheckStatus::Current);
        CHECK(checked.diagnostic.empty());
        CHECK(facade.native_snapshot_facts() == expected.facts());
        CHECK(other.validate_native_snapshot_expectation(0, expected).status ==
              CheckStatus::WrongOwner);
        CHECK(facade.validate_native_snapshot_expectation(1, expected).status ==
              CheckStatus::WrongOwner);
        CHECK(facade.validate_native_snapshot_expectation(9, expected).status ==
              CheckStatus::InvalidRequest);

        // Rejecting another owner, a bad index, or merely querying does not
        // retire a still-current snapshot or make a transfer.
        CHECK(facade.validate_native_snapshot_expectation(0, expected).current());
        auto &kernel = RuntimeFacadeTestAccess::world_batch_runtime(facade).world_raw_quarantine(0);
        kernel.set_sun_direction(17.0, 25.0);
        CHECK(facade.native_snapshot_facts() == expected.facts());
        checked = facade.validate_native_snapshot_expectation(0, expected);
        CHECK_FALSE(checked.current());
        CHECK(checked.status == CheckStatus::StaleState);
        CHECK_FALSE(checked.diagnostic.empty());
        CHECK(facade.validate_native_snapshot_expectation(1, sibling).current());

        auto fresh = facade.native_snapshot_expectation();
        RuntimeFacade reference(
            1, std::string(
                   runtime::contracts::generated::kMechanismReferenceResolvedExecutionPlanJson));
        const auto rejected = reference.validate_native_snapshot_expectation(0, fresh);
        CHECK(rejected.status == CheckStatus::WrongOwner);
        CHECK_FALSE(rejected.diagnostic.empty());
        facade.reset_batch();
        CHECK(facade.validate_native_snapshot_expectation(0, fresh).status ==
              CheckStatus::RetiredExpectation);
        CHECK(facade.validate_native_snapshot_expectation(1, sibling).status ==
              CheckStatus::RetiredExpectation);

        const auto live = facade.native_snapshot_expectation();
        RuntimeFacade moved = std::move(facade);
        CHECK(facade.validate_native_snapshot_expectation(0, live).status ==
              CheckStatus::SourceRejected);
        CHECK(moved.validate_native_snapshot_expectation(0, live).current());
        RuntimeFacadeTestAccess::world_batch_runtime(moved).world_raw_quarantine(0).shutdown();
        CHECK(moved.validate_native_snapshot_expectation(0, live).status ==
              CheckStatus::SourceRejected);
    }

    TEST_CASE("held overlay history invalidates the expectation but not the elevation readout") {
        using CheckStatus = RuntimeNativeSnapshotCheckStatus;
        RuntimeFacade facade(1);
        BatchWorldSetupRequest setup;
        setup.seeds = {729};
        setup.time_steps = {0.125};
        WorldSpawnRequest spawn{};
        spawn.type_name = "Aircraft";
        spawn.entity_name = "HistoryPilot";
        spawn.z = 3000;
        spawn.vx = 150;
        setup.spawn_requests = {spawn};
        const auto ids = facade.apply_world_setup(setup).entity_ids;
        REQUIRE(ids.size() == 1);
        auto &source = RuntimeFacadeTestAccess::world_batch_runtime(facade).world_raw_quarantine(0);
        const auto root = std::filesystem::path(EF_SOURCE_ROOT) /
                          "tests/scenario/fixtures/environment_substrate/arnis_bundle_v1/"
                          "eastern_plain_infantry_phase1";
        REQUIRE(source.load_eastern_plain_terrain_fixture(root.string()));
        const auto raster = facade.native_snapshot_expectation();
        const auto terrain = facade.read_terrain_elevation(0, 0, 0);
        const auto plain = facade.capture_single_world(raster, ids);
        ObservationBatchRequest observations;
        observations.refs = {{0, ids.front()}};
        const auto prior = facade.publish_observation_packet(observations);
        REQUIRE(facade.observation_publication_is_current(prior));
        REQUIRE(source.load_eastern_plain_field_overlay(root.string()));
        CHECK_FALSE(facade.observation_publication_is_current(prior));
        const auto current = facade.publish_observation_packet(observations);
        CHECK(facade.observation_publication_is_current(current));
        CHECK(current.source_step() == prior.source_step());
        CHECK(current.publication_index() > prior.publication_index());
        CHECK(facade.terrain_elevation_readout_is_current(terrain));
        CHECK(facade.validate_native_snapshot_expectation(0, raster).status ==
              CheckStatus::StaleState);
        CHECK(checked_fork(facade, 0, raster).status == ForkStatus::StaleState);
        CHECK_THROWS((void)facade.capture_single_world(raster, ids));
        const auto expected = facade.native_snapshot_expectation();
        const auto saved = facade.capture_single_world(expected, ids);
        CHECK_FALSE(saved.same_state_as(plain));
        const auto field = source.get_ground_field_semantic_observation(-600, -300);
        REQUIRE(field[0] == 1.0);
        auto result = facade.fork_native_branch_if_current(0, expected, kDigest, 4);
        REQUIRE(result.status == ForkStatus::Forked);
        REQUIRE(result.branch);
        auto &child = RuntimeFacadeTestAccess::native_branch_kernel(*result.branch);
        CHECK(child.get_ground_field_semantic_observation(-600, -300) == field);
        auto nested = result.branch->checkpoint();
        REQUIRE(nested);
        CHECK(RuntimeFacadeTestAccess::native_branch_kernel(*nested)
                  .get_ground_field_semantic_observation(-600, -300) == field);
        auto [receiver, mapped] = RuntimeFacade::restore_single_world(saved);
        CHECK_FALSE(receiver.terrain_elevation_readout_is_current(terrain));
        CHECK_FALSE(receiver.observation_publication_is_current(current));
        auto &fresh =
            RuntimeFacadeTestAccess::world_batch_runtime(receiver).world_raw_quarantine(0);
        CHECK(fresh.get_ground_field_semantic_observation(-600, -300) == field);
        for (int i = 0; i < 3; ++i) {
            facade.step_batch();
            receiver.step_batch();
            REQUIRE(result.branch->step_pilot_actions({}));
            CHECK(facade.native_snapshot_facts() == result.branch->snapshot_facts());
            CHECK(facade.capture_single_world(facade.native_snapshot_expectation(), ids)
                      .same_state_as(receiver.capture_single_world(
                          receiver.native_snapshot_expectation(), mapped)));
            CHECK(fresh.get_ground_field_semantic_observation(-600, -300) == field);
        }
        REQUIRE(source.load_eastern_plain_terrain_fixture(root.string()));
        CHECK(source.get_ground_field_semantic_observation(-600, -300)[0] == 0.0);
        CHECK(fresh.get_ground_field_semantic_observation(-600, -300) == field);
        auto [plain_receiver, ignored] = RuntimeFacade::restore_single_world(plain);
        CHECK(RuntimeFacadeTestAccess::world_batch_runtime(plain_receiver)
                  .world_raw_quarantine(0)
                  .get_ground_field_semantic_observation(-600, -300)[0] == 0.0);
    }

    TEST_CASE("selected metric terrain branches retain full native future and independent epochs") {
        using Codec = runtime::contracts::NativeWorldStateCodec;
        using CheckStatus = RuntimeNativeSnapshotCheckStatus;
        namespace frozen = environment::eastern_plain;
        RuntimeFacade facade(2);
        BatchWorldSetupRequest setup;
        setup.seeds = {7, 13};
        setup.time_steps = {0.125};
        WorldSpawnRequest spawn;
        spawn.type_name = "Aircraft";
        spawn.entity_name = "TerrainPilot";
        spawn.z = 3000.0;
        spawn.vx = 150.0;
        setup.spawn_requests = {spawn};
        (void)facade.apply_world_setup(setup);
        const auto root = std::filesystem::path(EF_SOURCE_ROOT) /
                          "tests/scenario/fixtures/environment_substrate/arnis_bundle_v1/"
                          "eastern_plain_infantry_phase1";
        runtime::environment::TerrainResourceRequest request{
            "eastern_plain.metric_terrain",
            "1",
            {"raw-file-sha256.v1", std::string(frozen::kExpectedBundleJson.sha256)},
            root.string(),
            std::string(frozen::kHorizontalFrame),
            std::string(frozen::kVerticalDatum),
            "metre",
            std::string(frozen::kTileId)};
        REQUIRE(facade.admit_terrain_resource(request, facade.read_terrain_elevation(0, 0, 0)) ==
                runtime::environment::TerrainResourceAdmission::Admitted);
        auto &batch = RuntimeFacadeTestAccess::world_batch_runtime(facade);
        auto &source = batch.world_raw_quarantine(0);
        source.set_wind(12, 47, 2);
        source.set_sun_direction(17, 25);
        source.add_zone("retained.zone", 0, 0, 100, 200, 45,
                        static_cast<int>(IEnvironmentModel::SurfaceType::Concrete));
        REQUIRE(facade.set_terrain_raster_layout(
            0, IEnvironmentModel::TerrainRasterLayout::ColumnMajor));
        SUBCASE("selected raster is the effective profile") {}
        SUBCASE("raster remains selected while the flat effective profile is active") {
            source.set_terrain_type("flat");
        }
        const auto pair = Codec::capture_scenario_transfer(source);
        const auto settings =
            runtime::contracts::serialize_native_scenario_settings(batch.world_raw_quarantine(1));
        CHECK_FALSE(Codec::restore_scenario_transfer(source, {settings, pair.terrain}));
        CHECK_FALSE(Codec::restore_scenario_transfer(source, {pair.settings, {}}));
        auto mismatched = pair;
        mismatched.terrain.back() ^= 1;
        CHECK_FALSE(Codec::restore_scenario_transfer(source, mismatched));
        CHECK(Codec::capture_scenario_transfer(source) == pair);
        const auto expected = facade.native_snapshot_expectation();
        const auto sibling = facade.native_snapshot_expectation(1);
        auto result = facade.fork_native_branch_if_current(0, expected, kDigest, 8);
        REQUIRE(result.status == ForkStatus::Forked);
        REQUIRE(result.branch);
        auto &child = RuntimeFacadeTestAccess::native_branch_kernel(*result.branch);
        CHECK(Codec::capture_scenario_transfer(child) == pair);
        CHECK(child.get_ground_terrain_observation(0, 0) ==
              source.get_ground_terrain_observation(0, 0));
        const auto child_expected = result.branch->snapshot_expectation();
        CHECK(result.branch->validate_snapshot_expectation(expected).status ==
              CheckStatus::WrongOwner);
        auto checkpoint = result.branch->checkpoint();
        REQUIRE(checkpoint);
        auto nested = checkpoint->fork_native_branch(kDigest, 4);
        REQUIRE(nested);
        CHECK(Codec::capture_scenario_transfer(
                  RuntimeFacadeTestAccess::native_branch_kernel(*nested)) == pair);
        for (int step = 0; step < 3; ++step) {
            facade.step_batch();
            REQUIRE(result.branch->step_pilot_actions({}));
            CHECK(result.branch->snapshot_facts() == facade.native_snapshot_facts());
        }
        CHECK(result.branch->validate_snapshot_expectation(child_expected).status ==
              CheckStatus::StaleState);
        const auto fresh = facade.native_snapshot_expectation();
        source.set_terrain_type("legacy");
        REQUIRE(
            facade.set_terrain_raster_layout(0, IEnvironmentModel::TerrainRasterLayout::RowMajor));
        CHECK(facade.validate_native_snapshot_expectation(0, fresh).status ==
              CheckStatus::StaleState);
        CHECK_FALSE(
            facade.validate_native_snapshot_expectation(1, sibling).current()); // batch stepped
        const auto checkpoint_expected = checkpoint->snapshot_expectation();
        batch.reset_world(0, 23);
        CHECK(checkpoint->validate_snapshot_expectation(checkpoint_expected).current());
        CHECK(Codec::capture_scenario_transfer(
                  RuntimeFacadeTestAccess::native_branch_kernel(*checkpoint)) == pair);
    }

    TEST_CASE("native fork and checkpoint publish verified actual neutral transfer closure") {
        using CheckStatus = RuntimeNativeSnapshotCheckStatus;
        RuntimeFacade facade(1);
        auto &batch = RuntimeFacadeTestAccess::world_batch_runtime(facade);
        auto &kernel = batch.world_raw_quarantine(0);
        batch.set_time_step(0.125);
        kernel.set_sun_direction(17.0, 25.0);
        facade.step_batch();
        const auto expected = facade.native_snapshot_expectation();
        REQUIRE(facade.validate_native_snapshot_expectation(0, expected).current());
        // Check the actual admitted codecs of the restored owner, rather
        // than merely comparing detached snapshot DTOs or branch success.
        const auto world = runtime::contracts::serialize_native_world_state(kernel);
        const auto rng = runtime::contracts::serialize_native_rng_state(kernel);
        const auto clock = runtime::contracts::serialize_native_clock_state(kernel, 1, 2);
        const auto settings = runtime::contracts::serialize_native_scenario_settings(kernel);
        const auto terrain = runtime::contracts::serialize_native_terrain_resource_closure(kernel);
        auto child = checked_fork(facade, 0, expected);
        REQUIRE(child.status == ForkStatus::Forked);
        REQUIRE(child.branch);
        auto &restored = RuntimeFacadeTestAccess::native_branch_kernel(*child.branch);
        CHECK(runtime::contracts::serialize_native_world_state(restored) == world);
        CHECK(runtime::contracts::serialize_native_rng_state(restored) == rng);
        CHECK(runtime::contracts::serialize_native_clock_state(restored, 1, 2) == clock);
        CHECK(runtime::contracts::serialize_native_scenario_settings(restored) == settings);
        CHECK(runtime::contracts::serialize_native_terrain_resource_closure(restored) == terrain);
        CHECK(restored.executable_composition_graph_sha256() ==
              kernel.executable_composition_graph_sha256());
        CHECK(restored.domain_mask() == kernel.domain_mask());
        CHECK(restored.pipeline_phase_policy() == kernel.pipeline_phase_policy());

        const auto child_expected = child.branch->snapshot_expectation();
        CHECK(child.branch->validate_snapshot_expectation(child_expected).current());
        CHECK(child.branch->validate_snapshot_expectation(expected).status ==
              CheckStatus::WrongOwner);
        CHECK(facade.validate_native_snapshot_expectation(0, child_expected).status ==
              CheckStatus::WrongOwner);
        REQUIRE(facade.validate_native_snapshot_expectation(0, expected).current());
        auto checkpoint = child.branch->checkpoint();
        REQUIRE(checkpoint);
        auto &saved = RuntimeFacadeTestAccess::native_branch_kernel(*checkpoint);
        CHECK(runtime::contracts::serialize_native_world_state(saved) == world);
        CHECK(runtime::contracts::serialize_native_rng_state(saved) == rng);
        CHECK(runtime::contracts::serialize_native_clock_state(saved, 1, 2) == clock);
        CHECK(runtime::contracts::serialize_native_scenario_settings(saved) == settings);
        const auto saved_expected = checkpoint->snapshot_expectation();
        CHECK(checkpoint->validate_snapshot_expectation(child_expected).status ==
              CheckStatus::WrongOwner);
        CHECK(checkpoint->validate_snapshot_expectation(saved_expected).current());
        restored.set_sun_direction(18.0, 24.0);
        CHECK(child.branch->validate_snapshot_expectation(child_expected).status ==
              CheckStatus::StaleState);
        CHECK(checkpoint->validate_snapshot_expectation(saved_expected).current());
        CHECK(facade.validate_native_snapshot_expectation(0, expected).current());
        CHECK(runtime::contracts::serialize_native_scenario_settings(saved) == settings);
        CHECK(runtime::contracts::serialize_native_scenario_settings(kernel) == settings);
    }

    TEST_CASE("event history preserves nested evidence and receiver-side causal lookups") {
        RuntimeFacade facade(1);
        auto &source = RuntimeFacadeTestAccess::world_batch_runtime(facade).world_raw_quarantine(0);
        BatchWorldSetupRequest setup;
        WorldSpawnRequest spawn{};
        spawn.type_name = "Aircraft";
        spawn.entity_name = "EvidenceOwner";
        spawn.z = 1500;
        setup.spawn_requests = {spawn};
        const auto ids = facade.apply_world_setup(setup).entity_ids;
        REQUIRE(ids.size() == 1);
        facade.step_batch();
        const auto id = ids.front();
        const auto record = [&](double sample) {
            auto lease = source.acquire_world_lease();
            auto *store = dynamic_cast<IEngagementEventStore *>(
                lease.world().get<EngagementEventRecorderRef>()->recorder);
            REQUIRE(store);
            store->clear();
            const auto root =
                store->record_legacy_launch_event(0, 0, id, "record", "history", 0, 0.0, 0.0);
            store->record_nearest_approach_event(
                {.munition_entity_id = id, .shooter_id = id, .target_id = id});
            store->record_fuze_evaluation_event({.munition_entity_id = id, .target_id = id});
            store->record_component_load_event({.munition_entity_id = id, .target_id = id});
            EngagementEffectsDamageEventRecord effect{};
            effect.munition_entity_id = id;
            effect.target_id = id;
            ComponentResponseRow row{};
            row.component_name = "nested";
            row.failure_mode_names = {"a;b", "c"};
            row.failure_mode_severities = {0.25, sample};
            effect.effects.component_response_rows.push_back(row);
            store->record_effects_damage_event(effect);
            EngagementComponentDamageEventRecord component{};
            component.chain_id = root;
            component.target_id = id;
            component.event.component_name = "retained";
            const auto damage = store->record_component_damage_event(component);
            const auto parent = store->record_structural_breakup_event(
                {.target_id = id, .contributing_component_names = {"retained"}});
            EngagementLifecycleTransitionEventRecord transition{};
            transition.parent_event_id = parent;
            transition.target_id = id;
            transition.event.wreck_entity.entity_id = id;
            store->record_lifecycle_transition_event(transition);
            return damage;
        };
        const auto damage = record(0.75);
        const auto original = facade.native_snapshot_expectation();
        const auto saved = facade.capture_single_world(original, ids);
        REQUIRE(record(0.375) == damage);
        CHECK(original.facts() == facade.native_snapshot_facts());
        CHECK(checked_fork(facade, 0, original).status == ForkStatus::StaleState);
        CHECK_FALSE(saved.same_state_as(
            facade.capture_single_world(facade.native_snapshot_expectation(), ids)));
        source.reset(17);
        auto [receiver, mapped] = RuntimeFacade::restore_single_world(saved);
        REQUIRE(mapped.size() == 1);
        CHECK(saved.same_state_as(
            receiver.capture_single_world(receiver.native_snapshot_expectation(), mapped)));
        EngagementBatchRequest request;
        request.refs = {{0, mapped.front()}};
        request.include_track_packets = false;
        const auto packet = receiver.export_engagement_event_packet(request);
        REQUIRE(packet.launch_events.size() == 1);
        REQUIRE(packet.effects_events.size() == 1);
        REQUIRE(packet.nearest_approach_events.size() == 1);
        REQUIRE(packet.fuze_evaluation_events.size() == 1);
        REQUIRE_FALSE(packet.warhead_mechanism_events.empty());
        REQUIRE_FALSE(packet.spatial_coverage_events.empty());
        REQUIRE_FALSE(packet.component_load_events.empty());
        REQUIRE_FALSE(packet.component_damage_events.empty());
        REQUIRE_FALSE(packet.platform_consequence_events.empty());
        REQUIRE(packet.structural_breakup_events.size() == 1);
        REQUIRE(packet.lifecycle_transition_events.size() == 1);
        REQUIRE(packet.damage_reports.size() == 1);
        REQUIRE_FALSE(packet.diagnostics_traces.empty());
        CHECK(packet.damage_reports.front().target.entity_id == mapped.front());
        CHECK(packet.lifecycle_transition_events.front().wreck_entity.entity_id == mapped.front());
        CHECK(packet.structural_breakup_events.front().cause_event_id == damage);
        const auto &nested = packet.effects_events.front().component_response_rows;
        REQUIRE(nested.size() == 1);
        CHECK(nested.front().failure_mode_names == std::vector<std::string>{"a;b", "c"});
        CHECK(nested.front().failure_mode_severities == std::vector<double>{0.25, 0.75});
        auto &child =
            RuntimeFacadeTestAccess::world_batch_runtime(receiver).world_raw_quarantine(0);
        {
            auto lease = child.acquire_world_lease();
            auto *recorder = lease.world().get<EngagementEventRecorderRef>()->recorder;
            recorder->record_structural_breakup_event(
                {.target_id = mapped.front(), .contributing_component_names = {"retained"}});
        }
        const auto continued = receiver.export_engagement_event_packet(request);
        REQUIRE(continued.structural_breakup_events.size() == 2);
        const auto &next = continued.structural_breakup_events.back();
        CHECK(next.cause_event_id == damage);
        CHECK(next.header.parent_event_id == damage);
        CHECK(next.header.chain_id == packet.launch_events.front().event_id);
        CHECK(next.header.source_frame ==
              packet.structural_breakup_events.front().header.source_frame);
    }

    TEST_CASE("event history invalidates same-step expectations without changing legacy facts") {
        RuntimeFacade facade(1);
        auto &source = RuntimeFacadeTestAccess::world_batch_runtime(facade).world_raw_quarantine(0);
        std::uint64_t id = 0;
        {
            auto lease = source.acquire_world_lease();
            id = lease.world().entity("Participant").add<SimObject>().id();
        }
        const auto empty = facade.native_snapshot_expectation();
        const auto first = facade.capture_single_world(empty, {id});
        const auto publish = [&](const std::string &label, bool pending) {
            auto lease = source.acquire_world_lease();
            auto *binding = lease.world().get<EngagementEventRecorderRef>();
            REQUIRE(binding);
            auto *store = dynamic_cast<IEngagementEventStore *>(binding->recorder);
            REQUIRE(store);
            store->clear();
            const auto event =
                store->record_legacy_launch_event(0, 0, id, label, "history", -1, 0.5, 0.0);
            if (pending) store->set_pending_effects_launch_event_id(event);
        };
        publish("one", false);
        const auto recorded = facade.native_snapshot_expectation();
        CHECK(empty.facts() == recorded.facts());
        CHECK(checked_fork(facade, 0, empty).status == ForkStatus::StaleState);
        CHECK_THROWS((void)facade.capture_single_world(empty, {id}));
        const auto second = facade.capture_single_world(recorded, {id});
        CHECK_FALSE(first.same_state_as(second));
        publish("two", false);
        const auto relabelled = facade.native_snapshot_expectation();
        CHECK(checked_fork(facade, 0, recorded).status == ForkStatus::StaleState);
        CHECK_FALSE(second.same_state_as(facade.capture_single_world(relabelled, {id})));
        publish("two", true);
        const auto linked = facade.native_snapshot_expectation();
        CHECK(checked_fork(facade, 0, relabelled).status == ForkStatus::StaleState);
        CHECK(linked.facts() == empty.facts());
        CHECK(facade.validate_native_snapshot_expectation(0, linked).current());
        publish("one", false);
        CHECK(facade.validate_native_snapshot_expectation(0, recorded).current());
    }

    TEST_CASE("event history remaps live records and continues independently after source reset") {
        RuntimeFacade facade(1);
        auto &source = RuntimeFacadeTestAccess::world_batch_runtime(facade).world_raw_quarantine(0);
        std::uint64_t actor = 0, target = 0, last = 0, pending = 0;
        {
            auto lease = source.acquire_world_lease();
            auto &world = lease.world();
            // Keep *both* source ids outside the two-slot receiver allocation,
            // even when logical sorting reverses their creation order.
            for (int i = 0; i < 7; ++i)
                world.entity();
            actor = world.entity("Zulu").add<SimObject>().id();
            target = world.entity("Alpha").add<SimObject>().id();
            auto *store = dynamic_cast<IEngagementEventStore *>(
                world.get<EngagementEventRecorderRef>()->recorder);
            REQUIRE(store);
            for (int i = 0; i < 70; ++i) {
                last = store->record_legacy_launch_event(
                    0, target, actor, "record-" + std::to_string(i), "test", -1, 0.5, i);
                if (i == 64) pending = last;
            }
            store->set_pending_effects_launch_event_id(pending);
        }
        const auto before = facade.native_snapshot_expectation();
        const auto saved = facade.capture_single_world(before, {actor, target});
        auto fork = checked_fork(facade, 0, before);
        REQUIRE(fork.branch);
        auto child = fork.branch->checkpoint();
        REQUIRE(child);
        auto &child_kernel = RuntimeFacadeTestAccess::native_branch_kernel(*child);
        CHECK(child_kernel.export_recent_engagement_events().launch_events.size() == 64);
        source.reset(456);
        REQUIRE(source.export_recent_engagement_events().launch_events.empty());
        auto [left, ids] = RuntimeFacade::restore_single_world(saved);
        auto [right, right_ids] = RuntimeFacade::restore_single_world(saved);
        REQUIRE(ids.size() == 2);
        REQUIRE(ids.front() != actor);
        REQUIRE(ids.back() != target);
        CHECK(saved.same_state_as(
            left.capture_single_world(left.native_snapshot_expectation(), ids)));
        auto &kernel = RuntimeFacadeTestAccess::world_batch_runtime(left).world_raw_quarantine(0);
        auto &sibling = RuntimeFacadeTestAccess::world_batch_runtime(right).world_raw_quarantine(0);
        const auto restored = kernel.export_recent_engagement_events();
        REQUIRE(restored.launch_events.size() == 64);
        REQUIRE(restored.diagnostics_traces.size() == 64);
        CHECK(restored.launch_events.front().selected_launcher == "record-6");
        CHECK(restored.launch_events.back().event_id == last);
        CHECK(restored.launch_events.back().spawned_munition.entity_id == ids[0]);
        CHECK(restored.diagnostics_traces.back().munition.entity_id == ids[0]);
        const auto prior = left.native_snapshot_expectation();
        {
            auto lease = kernel.acquire_world_lease();
            auto *recorder = lease.world().get<EngagementEventRecorderRef>()->recorder;
            EngagementNearestApproachEventRecord record{};
            record.munition_entity_id = ids[0];
            record.target_id = ids[1];
            const auto follow = recorder->record_nearest_approach_event(record);
            CHECK(follow == last + 2);
            EngagementEffectsDamageEventRecord effect{};
            effect.target_id = ids[1];
            CHECK(recorder->record_effects_damage_event(effect) == follow + 1);
        }
        const auto continued = kernel.export_recent_engagement_events();
        REQUIRE(continued.nearest_approach_events.size() == 1);
        CHECK(continued.nearest_approach_events.front().header.parent_event_id == last);
        CHECK(continued.nearest_approach_events.front().header.target.entity_id == ids[1]);
        CHECK(continued.diagnostics_traces.back().launch_event_id == pending);
        CHECK_FALSE(left.validate_native_snapshot_expectation(0, prior).current());
        CHECK(sibling.export_recent_engagement_events().nearest_approach_events.empty());
        CHECK(saved.same_state_as(
            right.capture_single_world(right.native_snapshot_expectation(), right_ids)));
        left.step_batch();
        auto next = left.capture_single_world(left.native_snapshot_expectation(), ids);
        auto [continued_child, mapped] = RuntimeFacade::restore_single_world(next);
        CHECK(next.same_state_as(continued_child.capture_single_world(
            continued_child.native_snapshot_expectation(), mapped)));
        auto &later =
            RuntimeFacadeTestAccess::world_batch_runtime(continued_child).world_raw_quarantine(0);
        {
            auto lease = later.acquire_world_lease();
            lease.world().get<EngagementEventRecorderRef>()->recorder->record_effects_damage_event(
                {});
        }
        const auto twice = later.export_recent_engagement_events();
        CHECK(twice.diagnostics_traces.back().launch_event_id == 0);
        REQUIRE(twice.effects_events.size() == 2);
        CHECK(twice.effects_events.front().target.entity_id == mapped[1]);
    }

    TEST_CASE("event history refuses unbound or foreign references before a branch is published") {
        RuntimeFacade facade(1);
        auto &source = RuntimeFacadeTestAccess::world_batch_runtime(facade).world_raw_quarantine(0);
        const auto expected = facade.native_snapshot_expectation();
        {
            auto lease = source.acquire_world_lease();
            EngagementLifecycleTransitionEventRecord record{};
            SUBCASE("live non-simulation entity") {
                record.event.wreck_entity.entity_id = lease.world().entity("local_only").id();
            }
            SUBCASE("invented index") {
                record.event.wreck_entity.entity_id = 100000000;
            }
            SUBCASE("foreign world slot") {
                record.event.wreck_entity.world_index = 9;
            }
            lease.world()
                .get<EngagementEventRecorderRef>()
                ->recorder->record_lifecycle_transition_event(record);
        }
        const auto rejected = checked_fork(facade, 0, expected);
        CHECK(rejected.status == ForkStatus::SourceRejected);
        CHECK_FALSE(rejected.branch);
        CHECK_MESSAGE(rejected.diagnostic.find("event_reference") != std::string::npos,
                      rejected.diagnostic);
        CHECK(facade.fork_native_branch(0, kDigest, 1) == nullptr);
        CHECK_THROWS((void)facade.native_snapshot_expectation());
        CHECK(source.export_recent_engagement_events().lifecycle_transition_events.size() == 1);
        source.reset(42);
        CHECK(checked_fork(facade, 0, facade.native_snapshot_expectation()).status ==
              ForkStatus::Forked);
    }

    TEST_CASE("batch checkpoint retains all Worlds and an interleaved logical roster") {
        RuntimeFacade source(2), foreign(1);
        BatchWorldSetupRequest setup;
        setup.seeds = {17, 91};
        setup.time_steps = {0.05, 0.125};
        WorldSpawnRequest plane{};
        plane.type_name = "Aircraft";
        plane.z = 1500;
        plane.vy = 160;
        for (const std::uint64_t world : {0, 1, 0}) {
            plane.world_index = world;
            plane.x += 150;
            setup.spawn_requests.push_back(plane);
        }
        const auto ids = source.apply_world_setup(setup).entity_ids;
        REQUIRE(ids.size() == 3);
        source.step_batch();
        // The new sibling has no selected entity and an independent step cursor.
        source.resize(3);
        auto &batch = RuntimeFacadeTestAccess::world_batch_runtime(source);
        auto &metric = batch.world_raw_quarantine(1);
        const auto root = std::filesystem::path(EF_SOURCE_ROOT) /
                          "tests/scenario/fixtures/environment_substrate/arnis_bundle_v1/"
                          "eastern_plain_infantry_phase1";
        REQUIRE(metric.load_eastern_plain_terrain_fixture(root.string()));
        REQUIRE(metric.load_eastern_plain_field_overlay(root.string()));
        const auto field = metric.get_ground_field_semantic_observation(-600, -300);
        const auto expectations = [](const RuntimeFacade &owner) {
            std::vector<RuntimeNativeSnapshotExpectation> result;
            for (std::size_t i = 0; i < owner.world_count(); ++i) {
                result.push_back(owner.native_snapshot_expectation(i));
            }
            return result;
        };
        const std::vector<WorldEntityRef> roster{{0, ids[2]}, {1, ids[1]}, {0, ids[0]}};
        auto expected = expectations(source);
        REQUIRE(expected[0].facts().step == 1);
        REQUIRE(expected[2].facts().step == 0);
        CHECK_THROWS((void)source.capture_world_batch({expected[0], expected[1]}, roster));
        CHECK_THROWS(
            (void)source.capture_world_batch({expected[1], expected[0], expected[2]}, roster));
        CHECK_THROWS((void)source.capture_world_batch(
            {expected[0], expected[1], foreign.native_snapshot_expectation()}, roster));
        CHECK_THROWS((void)source.capture_world_batch(expected, {roster[0], roster[0]}));
        CHECK_THROWS((void)source.capture_world_batch(expected, {{3, ids[0]}}));
        CHECK_THROWS((void)source.capture_world_batch(expected, {{1, 0}}));
        CHECK_THROWS((void)source.capture_world_batch(expected, {}));
        const auto original = source.capture_world_batch(expected, roster);
        CHECK(original.world_count() == 3);
        CHECK_THROWS((void)RuntimeFacade::restore_single_world(original));
        CHECK_FALSE(original.same_state_as(
            source.capture_world_batch(expected, {roster[1], roster[0], roster[2]})));
        batch.world_raw_quarantine(2).set_sun_direction(13.0, 42.0);
        CHECK_THROWS((void)source.capture_world_batch(expected, roster));
        expected = expectations(source);
        const auto saved = source.capture_world_batch(expected, roster);
        CHECK_FALSE(original.same_state_as(saved));
        auto [child, mapped] = RuntimeFacade::restore_world_batch(saved);
        REQUIRE(mapped.size() == roster.size());
        REQUIRE(child.world_count() == source.world_count());
        for (std::size_t i = 0; i < child.world_count(); ++i) {
            CHECK(mapped[i].world_index == roster[i].world_index);
            CHECK(child.native_snapshot_facts(i) == expected[i].facts());
            CHECK_FALSE(child.validate_native_snapshot_expectation(i, expected[i]).current());
            CHECK_FALSE(child.runtime_world_ref_is_current(source.runtime_world_ref(i)));
        }
        auto &restored = RuntimeFacadeTestAccess::world_batch_runtime(child);
        CHECK(restored.world_raw_quarantine(1).get_ground_field_semantic_observation(-600, -300) ==
              field);
        CHECK(saved.same_state_as(child.capture_world_batch(expectations(child), mapped)));
        for (int tick = 0; tick < 3; ++tick) {
            source.step_batch();
            child.step_batch();
            CHECK(source.capture_world_batch(expectations(source), roster)
                      .same_state_as(child.capture_world_batch(expectations(child), mapped)));
        }
        auto [sibling, second] = RuntimeFacade::restore_world_batch(saved);
        CHECK(saved.same_state_as(sibling.capture_world_batch(expectations(sibling), second)));
    }

    TEST_CASE("single World checkpoints bind the ordered roster and full native history") {
        RuntimeFacade facade(1), other(1), batch(2);
        BatchWorldSetupRequest setup;
        setup.seeds = {37};
        setup.time_steps = {0.125};
        WorldSpawnRequest plane{};
        plane.type_name = "Aircraft";
        plane.z = 1250;
        plane.vy = 185;
        setup.spawn_requests.push_back(plane);
        plane.x = 150;
        setup.spawn_requests.push_back(plane);
        const auto ids = facade.apply_world_setup(setup).entity_ids;
        REQUIRE(ids.size() == 2);
        const auto original = facade.native_snapshot_expectation();
        CHECK_THROWS((void)facade.capture_single_world(other.native_snapshot_expectation(), ids));
        CHECK_THROWS((void)batch.capture_single_world(batch.native_snapshot_expectation(), ids));
        CHECK_THROWS((void)facade.capture_single_world(original, {}));
        CHECK_THROWS((void)facade.capture_single_world(original, {ids[0], ids[0]}));
        CHECK_THROWS((void)facade.capture_single_world(original, {0}));
        CHECK_THROWS((void)facade.capture_single_world(original, {ids[0] + 50000}));
        CHECK(facade.validate_native_snapshot_expectation(0, original).current());
        const auto history = facade.capture_single_world(original, ids);
        CHECK_FALSE(history.same_state_as(facade.capture_single_world(original, {ids[1], ids[0]})));
        auto &source = RuntimeFacadeTestAccess::world_batch_runtime(facade).world_raw_quarantine(0);
        source.set_sun_direction(17.0, 25.0);
        CHECK(original.facts() == facade.native_snapshot_facts());
        CHECK_THROWS((void)facade.capture_single_world(original, ids));
        const auto updated = facade.capture_single_world(facade.native_snapshot_expectation(), ids);
        CHECK_FALSE(history.same_state_as(updated));
        facade.reset_batch();
        auto [child, mapped] = RuntimeFacade::restore_single_world(updated);
        REQUIRE(mapped.size() == 2);
        const auto expected = child.native_snapshot_expectation();
        CHECK(updated.same_state_as(child.capture_single_world(expected, mapped)));
        CHECK_FALSE(child.runtime_world_ref_is_current(facade.runtime_world_ref(0)));
        auto [second, second_ids] = RuntimeFacade::restore_single_world(updated);
        CHECK_FALSE(second.validate_native_snapshot_expectation(0, expected).current());
        child.step_batch();
        CHECK_FALSE(updated.same_state_as(
            child.capture_single_world(child.native_snapshot_expectation(), mapped)));
        CHECK(updated.same_state_as(
            second.capture_single_world(second.native_snapshot_expectation(), second_ids)));
    }

    TEST_CASE("native branch maps nested ChildOf observations and writes by transferred identity") {
        RuntimeFacade facade(1);
        auto &source = RuntimeFacadeTestAccess::world_batch_runtime(facade).world_raw_quarantine(0);
        (void)runtime::contracts::serialize_native_world_state(source);
        {
            auto lease = source.acquire_world_lease();
            lease.world().entity("source_local_only");
        }
        BatchWorldSetupRequest setup;
        setup.seeds = {43};
        setup.time_steps = {0.125};
        for (const auto *name : {"Zulu", "Alpha", "One", "Two", "Three", "Four", "Unique"}) {
            WorldSpawnRequest spawn{};
            spawn.entity_name = name;
            spawn.type_name = "Aircraft";
            spawn.z = 1500;
            spawn.x = 100 * (setup.spawn_requests.size() + 1);
            spawn.vy = 150;
            setup.spawn_requests.push_back(spawn);
        }
        const auto ids = facade.apply_world_setup(setup).entity_ids;
        REQUIRE(ids.size() == 7);
        {
            auto lease = source.acquire_world_lease();
            auto &world = lease.world();
            for (std::size_t i = 0; i < 2; ++i) {
                // Request labels are not Flecs names. Deliberately reverse
                // the allocation and lexical root order for this fixture.
                world.entity(ids[i]).set_name(setup.spawn_requests[i].entity_name.c_str());
                world.entity(ids[i + 2]).child_of(ids[i]).set_name("Deck");
                world.entity(ids[i + 4]).child_of(ids[i + 2]).set_name("Observer");
            }
            world.entity(ids[6]).child_of(ids[2]).set_name("Unique");
            CommandLink link{};
            link.sender_entity_id = ids[5];
            world.entity(ids[4]).set<CommandLink>(link);
        }
        const auto partition = facade.read_child_of_partition({0, ids[0]});
        REQUIRE(partition.parent_of(ids[4]) == ids[2]);
        const auto before = facade.native_snapshot_expectation();
        auto fork = facade.fork_native_branch_if_current(0, before, kDigest, 6);
        REQUIRE_MESSAGE(fork.status == ForkStatus::Forked, fork.diagnostic);
        REQUIRE(fork.branch);
        const std::vector<WorldEntityRef> refs{{0, ids[5]}, {0, ids[4]}, {0, ids[6]}, {0, ids[2]},
                                               {0, ids[3]}, {0, ids[0]}, {0, ids[1]}};
        const auto history = facade.capture_single_world(before, {ids[5], ids[4], ids[0]});
        auto [receiver, remapped] = RuntimeFacade::restore_single_world(history);
        REQUIRE(remapped.size() == 3);
        CHECK(remapped[1] != ids[4]);
        CHECK(history.same_state_as(
            receiver.capture_single_world(receiver.native_snapshot_expectation(), remapped)));
        CHECK(receiver.get_agent_observations_batch({{0, remapped[1]}}).at(0).x ==
              facade.get_agent_observations_batch({{0, ids[4]}}).at(0).x);
        const auto check = [&](RuntimeFacadeNativeBranch &branch) {
            const auto packet = branch.read_observation_packet(refs);
            const auto parent = facade.get_agent_observations_batch(refs);
            REQUIRE(parent.size() == refs.size());
            REQUIRE(packet.agent_observations.size() == refs.size());
            for (std::size_t i = 0; i < refs.size(); ++i) {
                const auto &obs = packet.agent_observations[i];
                CHECK(obs.id == refs[i].entity_id);
                CHECK(obs.x == parent[i].x);
                CHECK(obs.speed == parent[i].speed);
                CHECK(obs.sim_time == parent[i].sim_time);
            }
            CHECK(branch.snapshot_facts() == facade.native_snapshot_facts());
        };
        check(*fork.branch);
        {
            auto &restored = RuntimeFacadeTestAccess::native_branch_kernel(*fork.branch);
            auto lease = restored.acquire_world_lease();
            const auto left = lease.world().lookup("Zulu::Deck::Observer");
            const auto right = lease.world().lookup("Alpha::Deck::Observer");
            REQUIRE(left.is_alive());
            REQUIRE(right.is_alive());
            CHECK(left.id() != ids[4]);
            REQUIRE(left.has<CommandLink>());
            CHECK(left.get<CommandLink>()->sender_entity_id == right.id());
        }
        auto saved = fork.branch->checkpoint();
        REQUIRE(saved);
        auto nested =
            saved->fork_native_branch_if_current(saved->snapshot_expectation(), kDigest, 3);
        REQUIRE(nested.branch);
        check(*nested.branch);
        CHECK(facade.validate_native_snapshot_expectation(0, before).current());
        const auto held = saved->snapshot_expectation();
        WorldPilotActionAssignment input{};
        input.entity_id = ids[4];
        input.action.active = true;
        input.action.throttle = 0.25;
        facade.set_pilot_actions_batch({input});
        facade.step_batch();
        REQUIRE(fork.branch->step_pilot_actions({input}));
        REQUIRE(nested.branch->step_pilot_actions({input}));
        input.entity_id = remapped[1];
        receiver.set_pilot_actions_batch({input});
        receiver.step_batch();
        CHECK(receiver.native_snapshot_facts() == facade.native_snapshot_facts());
        check(*fork.branch);
        check(*nested.branch);
        auto later = nested.branch->checkpoint();
        REQUIRE(later);
        check(*later);
        CHECK(saved->validate_snapshot_expectation(held).current());
        CHECK(facade.child_of_partition_is_current(partition));
    }

    TEST_CASE("transfer execution rejects foreign or missing published provider bindings") {
        RuntimeFacade facade(2);
        auto &batch = RuntimeFacadeTestAccess::world_batch_runtime(facade);
        auto &source = batch.world_raw_quarantine(0);
        auto &other = batch.world_raw_quarantine(1);
        const auto original = facade.native_snapshot_expectation();
        const auto sibling = facade.native_snapshot_expectation(1);
        const auto probe = [&]<typename Ref>(const char *name, auto member) {
            CAPTURE(std::string(name));
            Ref owned{}, foreign{};
            {
                auto lease = source.acquire_world_lease();
                auto other_lease = other.acquire_world_lease();
                REQUIRE(lease.world().get<Ref>() != nullptr);
                REQUIRE(other_lease.world().get<Ref>() != nullptr);
                owned = *lease.world().get<Ref>();
                foreign = *other_lease.world().get<Ref>();
                REQUIRE(owned.*member != nullptr);
                REQUIRE(foreign.*member != nullptr);
                REQUIRE(owned.*member != foreign.*member);
            }
            for (const bool missing : {false, true}) {
                CAPTURE(missing);
                {
                    auto lease = source.acquire_world_lease();
                    if (missing)
                        lease.world().remove<Ref>();
                    else
                        lease.world().set<Ref>(foreign);
                }
                const auto status = facade.validate_native_snapshot_expectation(0, original);
                CHECK(status.status == RuntimeNativeSnapshotCheckStatus::SourceRejected);
                CHECK_MESSAGE(status.diagnostic.find(name) != std::string::npos, status.diagnostic);
                auto rejected = checked_fork(facade, 0, original);
                CHECK(rejected.status == ForkStatus::SourceRejected);
                CHECK_FALSE(rejected.branch);
                CHECK_THROWS((void)facade.native_snapshot_expectation());
                CHECK(facade.fork_native_branch(0, kDigest, 1) == nullptr);
                CHECK(facade.validate_native_snapshot_expectation(1, sibling).current());
                {
                    auto lease = source.acquire_world_lease();
                    lease.world().set<Ref>(owned);
                }
                CHECK(facade.validate_native_snapshot_expectation(0, original).current());
            }
        };
        probe.operator()<EnvironmentModelRef>("EnvironmentModelRef", &EnvironmentModelRef::model);
        probe.operator()<EffectsModelRef>("EffectsModelRef", &EffectsModelRef::model);
        probe.operator()<SensorModelRef>("SensorModelRef", &SensorModelRef::model);
        probe.operator()<AcousticModelRef>("AcousticModelRef", &AcousticModelRef::model);
        probe.operator()<ControlModelRef>("ControlModelRef", &ControlModelRef::model);
        probe.operator()<GuidanceModelRef>("GuidanceModelRef", &GuidanceModelRef::model);
        probe.operator()<EngagementEventRecorderRef>("EngagementEventRecorderRef",
                                                     &EngagementEventRecorderRef::recorder);
        probe.operator()<WeaponReleaseServiceRef>("WeaponReleaseServiceRef",
                                                  &WeaponReleaseServiceRef::service);
        CHECK(checked_fork(facade, 0, original).status == ForkStatus::Forked);
    }

    TEST_CASE("transfer execution checks installed scheduler, not only registration rows") {
        RuntimeFacade facade(1);
        auto &source = RuntimeFacadeTestAccess::world_batch_runtime(facade).world_raw_quarantine(0);
        const auto before = facade.native_snapshot_expectation();
        const auto declared = source.executable_composition_graph_sha256();
        const auto prior = facade.fork_native_branch(0, kDigest, 2);
        REQUIRE(prior);
        SUBCASE("disabled system") {
            auto lease = source.acquire_world_lease();
            lease.world().lookup("ClearForces").disable();
        }
        SUBCASE("changed dependency") {
            auto lease = source.acquire_world_lease();
            lease.world()
                .lookup("ClearForces")
                .remove(flecs::DependsOn, flecs::OnLoad)
                .remove(flecs::OnLoad)
                .add(flecs::DependsOn, flecs::OnUpdate)
                .add(flecs::OnUpdate);
        }
        CHECK(source.executable_composition_graph_sha256() == declared);
        CHECK_THROWS((void)facade.native_snapshot_expectation());
        const auto rejected = checked_fork(facade, 0, before);
        CHECK(rejected.status == ForkStatus::SourceRejected);
        CHECK_FALSE(rejected.branch);
        CHECK_MESSAGE(rejected.diagnostic.find("scheduler_topology") != std::string::npos,
                      rejected.diagnostic);
        CHECK(facade.fork_native_branch(0, kDigest, 1) == nullptr);
        CHECK(prior->checkpoint() != nullptr);
    }

    TEST_CASE("transfer execution rejects an uncommitted exact trace window") {
        RuntimeFacade facade(1);
        auto &source = RuntimeFacadeTestAccess::world_batch_runtime(facade).world_raw_quarantine(0);
        const auto expected = facade.native_snapshot_expectation();
        source.begin_exact_stage_trace_frame();
        CHECK_THROWS((void)facade.native_snapshot_expectation());
        CHECK(facade.fork_native_branch(0, kDigest, 1) == nullptr);
        auto refused = checked_fork(facade, 0, expected);
        CHECK(refused.status == ForkStatus::SourceRejected);
        CHECK_FALSE(refused.branch);
        source.end_exact_stage_trace_frame();
        const auto after = facade.native_snapshot_expectation();
        CHECK(checked_fork(facade, 0, after).status == ForkStatus::Forked);
    }

    TEST_CASE("transfer execution rejects deferred command buffers without flushing the caller") {
        RuntimeFacade facade(1);
        auto &source = RuntimeFacadeTestAccess::world_batch_runtime(facade).world_raw_quarantine(0);
        const auto expected = facade.native_snapshot_expectation();
        auto lease = source.acquire_world_lease();
        auto &world = lease.world();
        auto row = world.entity("deferred_owner");
        REQUIRE(world.defer_begin());
        row.add<SimObject>();
        CHECK_THROWS((void)facade.native_snapshot_expectation());
        CHECK(facade.fork_native_branch(0, kDigest, 1) == nullptr);
        auto result = checked_fork(facade, 0, expected);
        CHECK(result.status == ForkStatus::SourceRejected);
        CHECK_FALSE(result.branch);
        CHECK(world.is_deferred());
        CHECK_FALSE(row.has<SimObject>());
        REQUIRE(world.defer_end());
        CHECK(row.has<SimObject>());
        CHECK(facade.validate_native_snapshot_expectation(0, expected).status ==
              RuntimeNativeSnapshotCheckStatus::StaleState);
        CHECK(checked_fork(facade, 0, facade.native_snapshot_expectation()).status ==
              ForkStatus::Forked);
    }

    TEST_CASE("transfer execution cannot drop registered state outside the SimObject population") {
        RuntimeFacade facade(1);
        auto &source = RuntimeFacadeTestAccess::world_batch_runtime(facade).world_raw_quarantine(0);
        const auto expected = facade.native_snapshot_expectation();
        {
            auto lease = source.acquire_world_lease();
            lease.world().entity("unowned").set<ForceAccumulator>({91, 23, 77, 4, 5, 6});
        }
        const auto rejected = checked_fork(facade, 0, expected);
        CHECK(rejected.status == ForkStatus::SourceRejected);
        CHECK_FALSE(rejected.branch);
        CHECK_MESSAGE(rejected.diagnostic.find("ForceAccumulator") != std::string::npos,
                      rejected.diagnostic);
        CHECK_THROWS((void)facade.native_snapshot_expectation());
        CHECK(facade.fork_native_branch(0, kDigest, 1) == nullptr);
        // Not inert metadata: the ordinary scheduler actually consumes this row.
        {
            auto lease = source.acquire_world_lease();
            REQUIRE(lease.world().lookup("unowned").get<ForceAccumulator>()->fx == 91);
        }
        facade.step_batch();
        {
            auto lease = source.acquire_world_lease();
            auto row = lease.world().lookup("unowned");
            CHECK(row.get<ForceAccumulator>()->fx == 0);
            row.remove<ForceAccumulator>();
        }
        CHECK(checked_fork(facade, 0, facade.native_snapshot_expectation()).status ==
              ForkStatus::Forked);
    }

    TEST_CASE("hidden SimObjects cannot disappear from an otherwise current native branch") {
        for (const bool reference : {false, true}) {
            for (const auto tag : {EcsDisabled, EcsPrefab}) {
                CAPTURE(reference);
                CAPTURE(tag);
                RuntimeFacade facade =
                    reference
                        ? RuntimeFacade(
                              1, std::string(runtime::contracts::generated::
                                                 kMechanismReferenceResolvedExecutionPlanJson))
                        : RuntimeFacade(1);
                auto &source =
                    RuntimeFacadeTestAccess::world_batch_runtime(facade).world_raw_quarantine(0);
                {
                    auto lease = source.acquire_world_lease();
                    lease.world().entity("local_only").add(tag);
                }
                const auto expected = facade.native_snapshot_expectation();
                REQUIRE(checked_fork(facade, 0, expected).status == ForkStatus::Forked);
                std::uint64_t hidden = 0;
                {
                    auto lease = source.acquire_world_lease();
                    hidden = lease.world().entity("not_disposable").add<SimObject>().add(tag).id();
                }
                CHECK_THROWS((void)facade.native_snapshot_expectation());
                CHECK(facade.validate_native_snapshot_expectation(0, expected).status ==
                      RuntimeNativeSnapshotCheckStatus::SourceRejected);
                auto rejected = checked_fork(facade, 0, expected);
                CHECK(rejected.status == ForkStatus::SourceRejected);
                CHECK(rejected.branch == nullptr);
                CHECK_MESSAGE(rejected.diagnostic.find("hidden_sim_object") != std::string::npos,
                              rejected.diagnostic);
                {
                    auto lease = source.acquire_world_lease();
                    const auto row = lease.world().lookup("not_disposable");
                    REQUIRE(row.id() == hidden);
                    CHECK(row.has<SimObject>());
                    CHECK(row.has(tag));
                    row.destruct();
                }
                CHECK(facade.validate_native_snapshot_expectation(0, expected).current());
            }
        }
    }

    TEST_CASE("native verified transfer preserves named inert record logical identity") {
        RuntimeFacade facade(1);
        auto &source = RuntimeFacadeTestAccess::world_batch_runtime(facade).world_raw_quarantine(0);
        // Materialize the existing transfer reflection before any inert data,
        // then keep one source-local non-SimObject entity outside the
        // transferable closure. No simulation model or behavior is involved.
        (void)runtime::contracts::serialize_native_world_state(source);
        std::uint64_t source_id = 0;
        {
            auto lease = source.acquire_world_lease();
            lease.world().entity("neutral_local_only");
            source_id = lease.world().entity("neutral_transfer_record").add<SimObject>().id();
        }
        const auto world = runtime::contracts::serialize_native_world_state(source);
        const auto expected = facade.native_snapshot_expectation();
        auto outcome = checked_fork(facade, 0, expected);
        REQUIRE(outcome.status == ForkStatus::Forked);
        REQUIRE(outcome.branch);
        auto &child = RuntimeFacadeTestAccess::native_branch_kernel(*outcome.branch);
        CHECK(runtime::contracts::serialize_native_world_state(child) == world);
        std::uint64_t child_id = 0;
        {
            auto lease = child.acquire_world_lease();
            const auto record = lease.world().lookup("neutral_transfer_record");
            REQUIRE(record.is_alive());
            CHECK(record.has<SimObject>());
            CHECK_FALSE(lease.world().lookup("neutral_local_only").is_alive());
            child_id = record.id();
        }
        // The logical record does not depend on a local allocator sequence.
        CHECK(source_id != 0);
        CHECK(child_id != 0);
        CHECK(child_id != source_id);
        {
            auto lease = source.acquire_world_lease();
            CHECK(lease.world().entity(source_id).has<SimObject>());
            CHECK(lease.world().lookup("neutral_local_only").is_alive());
        }
        CHECK(facade.validate_native_snapshot_expectation(0, expected).current());
        auto saved = outcome.branch->checkpoint();
        REQUIRE(saved);
        auto &restored = RuntimeFacadeTestAccess::native_branch_kernel(*saved);
        CHECK(runtime::contracts::serialize_native_world_state(restored) == world);
    }

    TEST_CASE("fresh native expectation is scoped to its live world and branch owner") {
        RuntimeFacade facade(2);
        RuntimeFacade other(1);
        const auto expected = facade.native_snapshot_expectation();
        // A fresh world requires no explicit reset and detached identity remains
        // equal across independently owned, empty, identically initialized worlds.
        CHECK(expected.facts() == other.native_snapshot_facts());
        CHECK(expected.facts() == facade.native_snapshot_facts(1));
        CHECK(checked_fork(other, 0, expected).status == ForkStatus::WrongOwner);
        CHECK(checked_fork(facade, 1, expected).status == ForkStatus::WrongOwner);

        auto child = checked_fork(facade, 0, expected);
        REQUIRE(child.status == ForkStatus::Forked);
        REQUIRE(child.branch != nullptr);
        CHECK(child.branch->snapshot_facts() == expected.facts());
        CHECK(child.branch->fork_native_branch_if_current(expected, kDigest, 1).status ==
              ForkStatus::WrongOwner);
        const auto child_expected = child.branch->snapshot_expectation();
        CHECK(checked_fork(facade, 0, child_expected).status == ForkStatus::WrongOwner);
        auto grandchild = child.branch->fork_native_branch_if_current(child_expected, kDigest, 1);
        REQUIRE(grandchild.status == ForkStatus::Forked);
        REQUIRE(grandchild.branch != nullptr);
        CHECK(grandchild.branch->snapshot_facts() == expected.facts());

        // An actual owner mutation, not packet/version inference, stales the
        // expectation. The independent child remains unchanged.
        facade.step_batch();
        auto stale = checked_fork(facade, 0, expected);
        CHECK(stale.status == ForkStatus::StaleState);
        CHECK(stale.branch == nullptr);
        CHECK(child.branch->snapshot_facts() == child_expected.facts());
        CHECK(child.branch->step_pilot_actions({}));
        CHECK(child.branch->fork_native_branch_if_current(child_expected, kDigest, 1).status ==
              ForkStatus::StaleState);
    }

    TEST_CASE("reset, setup, layout and resize retire the actual owner incarnation") {
        RuntimeFacade facade(2);
        facade.reset_batch({.seeds = {42, 42}});
        const auto reset_expected = facade.native_snapshot_expectation();
        CHECK_THROWS(facade.reset_batch({.seeds = {1, 2, 3}}));
        CHECK(checked_fork(facade, 0, reset_expected).status == ForkStatus::Forked);
        facade.reset_batch({.seeds = {42, 42}});
        CHECK(facade.native_snapshot_facts() == reset_expected.facts());
        CHECK(checked_fork(facade, 0, reset_expected).status == ForkStatus::RetiredExpectation);
        const auto setup_expected = facade.native_snapshot_expectation();
        BatchWorldSetupRequest setup;
        setup.seeds = {1, 2, 3};
        CHECK_THROWS(facade.apply_world_setup(setup));
        CHECK(checked_fork(facade, 0, setup_expected).status == ForkStatus::Forked);
        setup.seeds = {42, 42};
        facade.apply_world_setup(setup);
        CHECK(checked_fork(facade, 0, setup_expected).status == ForkStatus::RetiredExpectation);

        const auto layout_expected = facade.native_snapshot_expectation();
        const auto sibling_expected = facade.native_snapshot_expectation(1);
        RuntimeWorldLayoutRequest layout;
        layout.world_index = 9;
        CHECK_THROWS(facade.apply_world_layout(layout));
        CHECK(checked_fork(facade, 0, layout_expected).status == ForkStatus::Forked);
        layout.world_index = 0;
        facade.apply_world_layout(layout);
        CHECK(checked_fork(facade, 0, layout_expected).status == ForkStatus::RetiredExpectation);
        CHECK(checked_fork(facade, 1, sibling_expected).status == ForkStatus::Forked);

        const auto isolated_expected = facade.native_snapshot_expectation();
        RuntimeFacadeTestAccess::world_batch_runtime(facade).reset_world(0, 42);
        CHECK(checked_fork(facade, 0, isolated_expected).status == ForkStatus::RetiredExpectation);
        CHECK(checked_fork(facade, 1, sibling_expected).status == ForkStatus::Forked);

        const auto surviving_expected = facade.native_snapshot_expectation();
        facade.resize(1);
        facade.resize(2);
        CHECK(checked_fork(facade, 0, surviving_expected).status == ForkStatus::Forked);
        CHECK(checked_fork(facade, 1, sibling_expected).status == ForkStatus::RetiredExpectation);
    }

    TEST_CASE("clock state and native world restore are included in actual freshness") {
        RuntimeFacade facade(1);
        auto &batch = RuntimeFacadeTestAccess::world_batch_runtime(facade);
        auto &kernel = batch.world_raw_quarantine(0);
        const auto clock_expected = facade.native_snapshot_expectation();
        batch.set_time_step(kernel.get_time_step() * 2);
        CHECK(facade.native_snapshot_facts() == clock_expected.facts());
        CHECK(checked_fork(facade, 0, clock_expected).status == ForkStatus::StaleState);

        const auto settings_expected = facade.native_snapshot_expectation();
        kernel.set_sun_direction(10, 20);
        CHECK(facade.native_snapshot_facts() == settings_expected.facts());
        CHECK(checked_fork(facade, 0, settings_expected).status == ForkStatus::StaleState);

        const auto restore_expected = facade.native_snapshot_expectation();
        const auto serialized = runtime::contracts::serialize_native_world_state(kernel);
        CHECK_FALSE(runtime::contracts::restore_native_world_state(kernel, {'!'}));
        CHECK(checked_fork(facade, 0, restore_expected).status == ForkStatus::Forked);
        REQUIRE(runtime::contracts::restore_native_world_state(
            kernel, std::vector<std::uint8_t>(serialized.begin(), serialized.end())));
        CHECK(facade.native_snapshot_facts() == restore_expected.facts());
        CHECK(checked_fork(facade, 0, restore_expected).status == ForkStatus::RetiredExpectation);
    }

    TEST_CASE("actual failed batch source rejects expectations even for a healthy sibling") {
        RuntimeFacade facade(2);
        const auto expected = facade.native_snapshot_expectation(0);
        RuntimeWorldLayoutRequest layout;
        layout.world_index = 1;
        layout.terrain_type = "qualification.invalid_terrain";
        CHECK_THROWS(facade.apply_world_layout(layout));
        REQUIRE_FALSE(facade.batch_failure_status().healthy);
        CHECK_THROWS((void)facade.native_snapshot_expectation(0));
        auto rejected = checked_fork(facade, 0, expected);
        CHECK(rejected.status == ForkStatus::SourceRejected);
        CHECK(rejected.diagnostic.find("failed-closed") != std::string::npos);
        CHECK(rejected.branch == nullptr);
        facade.reset_batch();
        CHECK(checked_fork(facade, 0, expected).status == ForkStatus::RetiredExpectation);
        CHECK(checked_fork(facade, 0, facade.native_snapshot_expectation()).status ==
              ForkStatus::Forked);
    }

    TEST_CASE("invalid request, stopped owner and unadmitted dependency fail closed") {
        RuntimeFacade facade(1);
        const auto expected = facade.native_snapshot_expectation();
        CHECK(facade.fork_native_branch_if_current(0, expected, kDigest, 0).status ==
              ForkStatus::InvalidRequest);
        CHECK(facade.fork_native_branch_if_current(0, expected, "bad", 1).status ==
              ForkStatus::InvalidRequest);
        CHECK(checked_fork(facade, 1, expected).status == ForkStatus::InvalidRequest);
        CHECK(checked_fork(facade, 0, expected).status == ForkStatus::Forked);

        RuntimeFacade reference(
            1, std::string(
                   runtime::contracts::generated::kMechanismReferenceResolvedExecutionPlanJson));
        const auto own = reference.native_snapshot_expectation();
        CHECK(checked_fork(reference, 0, own).status == ForkStatus::Forked);
        CHECK(checked_fork(reference, 0, expected).status == ForkStatus::WrongOwner);
        auto &kernel =
            RuntimeFacadeTestAccess::world_batch_runtime(reference).world_raw_quarantine(0);
        auto lease = kernel.acquire_world_lease();
        add_unreflected_state(lease.world(), lease.world().entity().add<SimObject>());
        CHECK_THROWS((void)reference.native_snapshot_expectation());
        auto rejected = checked_fork(reference, 0, own);
        CHECK(rejected.status == ForkStatus::SourceRejected);
        CHECK_MESSAGE(rejected.diagnostic.find("UnreflectedPublicationState") != std::string::npos,
                      rejected.diagnostic);
        CHECK(rejected.branch == nullptr);

        RuntimeFacade moved = std::move(facade);
        CHECK(checked_fork(facade, 0, expected).status == ForkStatus::SourceRejected);
        CHECK(checked_fork(moved, 0, expected).status == ForkStatus::Forked);
        RuntimeFacadeTestAccess::world_batch_runtime(moved).world_raw_quarantine(0).shutdown();
        CHECK_THROWS((void)moved.native_snapshot_expectation());
        auto stopped = checked_fork(moved, 0, expected);
        CHECK(stopped.status == ForkStatus::SourceRejected);
        CHECK(stopped.branch == nullptr);
    }
}
