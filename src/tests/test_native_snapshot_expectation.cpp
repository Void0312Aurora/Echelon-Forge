#include <doctest/doctest.h>

#include "components/basic/tags.h"
#include "core/engine/native_world_state_codec.h"
#include "runtime/contracts/composition/mechanism_reference_execution_plan.v1.generated.h"
#include "runtime/facade/internal/testing/runtime_facade_test_access.h"
#include "runtime/facade/runtime_facade.h"

#include <string>
#include <utility>
#include <vector>

namespace {
using ForkStatus = RuntimeNativeBranchForkStatus;
using runtime::facade::testing::RuntimeFacadeTestAccess;
const std::string kDigest(64, 'a');

RuntimeNativeBranchForkResult checked_fork(RuntimeFacade &facade, std::size_t world_index,
                                           const RuntimeNativeSnapshotExpectation &expected) {
    return facade.fork_native_branch_if_current(world_index, expected, kDigest, 1);
}
} // namespace

TEST_SUITE("NativeSnapshotExpectation") {
    TEST_CASE("actual branch and checkpoint inherit independent committed World lineage") {
        RuntimeFacade facade(1);
        facade.step_batch();
        auto &source = RuntimeFacadeTestAccess::world_batch_runtime(facade).world_raw_quarantine(0);
        REQUIRE(source.committed_world_step_index() == 1);

        const auto expected = facade.native_snapshot_expectation(0);
        auto forked = facade.fork_native_branch_if_current(0, expected, kDigest, 3);
        REQUIRE(forked.status == ForkStatus::Forked);
        REQUIRE(forked.branch != nullptr);
        auto &branch_kernel = RuntimeFacadeTestAccess::native_branch_kernel(*forked.branch);
        CHECK(source.committed_world_step_index() == 1);
        CHECK(branch_kernel.committed_world_step_index() == 1);
        CHECK(forked.branch->runtime_world_ref() != facade.runtime_world_ref(0));
        CHECK(forked.branch->snapshot_facts().step == 1);
        CHECK(forked.branch->snapshot_facts().event_cursor == 1);

        // Existing neutral empty-input advance uses the actual independent
        // kernel, with no raw entity capability or domain action.
        REQUIRE(forked.branch->step_pilot_actions({}));
        CHECK(branch_kernel.committed_world_step_index() == 2);
        CHECK(source.committed_world_step_index() == 1);
        CHECK(forked.branch->snapshot_facts().step == 2);
        CHECK(forked.branch->snapshot_facts().event_cursor == 2);

        auto checkpoint = forked.branch->checkpoint();
        REQUIRE(checkpoint != nullptr);
        auto &checkpoint_kernel = RuntimeFacadeTestAccess::native_branch_kernel(*checkpoint);
        CHECK(checkpoint_kernel.committed_world_step_index() == 2);
        CHECK(checkpoint->runtime_world_ref() != forked.branch->runtime_world_ref());
        REQUIRE(checkpoint->step_pilot_actions({}));
        CHECK(checkpoint_kernel.committed_world_step_index() == 3);
        CHECK(branch_kernel.committed_world_step_index() == 2);
        CHECK(source.committed_world_step_index() == 1);
    }

    TEST_CASE("unadmitted reference profile clone does not retire a genuine source count") {
        RuntimeFacade reference(
            1, std::string(
                   runtime::contracts::generated::kMechanismReferenceResolvedExecutionPlanJson));
        auto &source = RuntimeFacadeTestAccess::world_batch_runtime(reference).world_raw_quarantine(0);
        REQUIRE(source.committed_world_step_index() == 0);
        CHECK(reference.fork_native_branch(0, kDigest, 1) == nullptr);
        CHECK(source.committed_world_step_index() == 0);
        CHECK_NOTHROW(reference.step_batch());
        CHECK(source.committed_world_step_index() == 1);
    }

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
        CHECK_THROWS((void)reference.native_snapshot_expectation());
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
        CHECK(rejected.status == CheckStatus::SourceRejected);
        CHECK(rejected.diagnostic == "reference_physics.native_state_transfer_not_admitted");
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
        auto child = checked_fork(facade, 0, expected);
        REQUIRE(child.status == ForkStatus::Forked);
        REQUIRE(child.branch);
        auto &restored = RuntimeFacadeTestAccess::native_branch_kernel(*child.branch);
        CHECK(runtime::contracts::serialize_native_world_state(restored) == world);
        CHECK(runtime::contracts::serialize_native_rng_state(restored) == rng);
        CHECK(runtime::contracts::serialize_native_clock_state(restored, 1, 2) == clock);
        CHECK(runtime::contracts::serialize_native_scenario_settings(restored) == settings);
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
        CHECK_THROWS((void)reference.native_snapshot_expectation());
        auto rejected = checked_fork(reference, 0, expected);
        CHECK(rejected.status == ForkStatus::SourceRejected);
        CHECK(rejected.diagnostic == "reference_physics.native_state_transfer_not_admitted");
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
