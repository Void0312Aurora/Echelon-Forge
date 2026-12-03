#include "runtime/host/integration/simulation_kernel_state_owner_adapters.h"
#include "runtime/host/runtime_branch_contract.h"
#include "runtime/host/runtime_host_candidate.h"

#include "components/command/common/comm_message.h"
#include "components/combat/health.h"
#include "components/combat/common/damage_common.h"
#include "components/combat/scoring.h"
#include "components/basic/tags.h"
#include "components/domains/air/platform/flight_dynamics_tuning.h"
#include "components/domains/naval/command/mission_command_naval.h"
#include "components/domains/naval/platform/ship_platform.h"
#include "components/domains/naval/platform/submarine_platform.h"
#include "components/physics/forces.h"
#include "components/physics/instruments.h"
#include "components/systems/track_management.h"
#include "components/systems/sonar.h"
#include "components/systems/ew.h"
#include "content/unit_definition.h"
#include "components/basic/stable_identity.h"
#include "core/engine/simulation_kernel.h"
#include "core/interfaces/environment_model.h"
#include "systems/system_contribution_registry.h"

#include <doctest/doctest.h>
#include <flecs/addons/meta.h>
#include <nlohmann/json.hpp>

#include <array>
#include <algorithm>
#include <atomic>
#include <cmath>
#include <filesystem>
#include <fstream>
#include <limits>
#include <memory>
#include <random>
#include <sstream>
#include <string>
#include <system_error>
#include <set>

namespace {

namespace host = runtime::host;
namespace integration = runtime::host::integration;
using echelon_forge::runtime_contracts::v1::RuntimeHostIdentity;
using echelon_forge::runtime_contracts::v1::RuntimeIdentity128;
using echelon_forge::runtime_contracts::v1::RuntimeIncarnationRef;

RuntimeIncarnationRef integration_slot() {
    return {.host = RuntimeHostIdentity{.host_id = {.high = 400, .low = 401},
                                        .boot_id = {.high = 402, .low = 403}},
            .incarnation_epoch = 1};
}

host::RuntimeEpisodeCoordinatorSnapshot integration_barrier() {
    return {
        .episode =
            {
                .world =
                    {
                        .incarnation = integration_slot(),
                        .world_slot = 0,
                        .world_generation = 5,
                    },
                .episode_id = {.high = 410, .low = 411},
                .episode_generation = 7,
            },
        .phase = host::RuntimeEpisodePhase::ReplacementBarrier,
        .step_sequence = 11,
        .barrier_sequence = 13,
        .snapshot_id = {.high = 412, .low = 413},
        .snapshot_sha256 = std::string(64, 'a'),
    };
}

host::RuntimeStateOwnerExportContext
integration_export_context(const host::RuntimeEpisodeCoordinatorSnapshot &barrier,
                           std::size_t source_read_only_result_leases = 0) {
    return {
        .barrier_snapshot = barrier,
        .source_read_only_result_leases = source_read_only_result_leases,
        .cooperative_cancellation_acknowledged = true,
    };
}

std::pair<std::uint64_t, std::mt19937> decode_rng_for_test(const std::string &encoded) {
    std::istringstream input(encoded);
    std::string header;
    std::uint64_t draw_position = 0;
    std::mt19937 engine;
    REQUIRE(std::getline(input, header));
    REQUIRE(header == "rng.v2");
    REQUIRE(static_cast<bool>(input >> draw_position));
    REQUIRE(static_cast<bool>(input >> engine));
    return {draw_position, engine};
}

class KernelReplacementEpisodeControl final : public host::RuntimeNativeEpisodeControl {
  public:
    explicit KernelReplacementEpisodeControl(RuntimeIdentity128 resource) : resource_(resource) {}

    [[nodiscard]] RuntimeIdentity128 resource_identity() const noexcept override {
        return resource_;
    }

    [[nodiscard]] host::RuntimeNativeEpisodeMutation
    apply(const host::RuntimeNativeEpisodeCommand &) noexcept override {
        return {.applied = true,
                .terminal = true,
                .snapshot_id = {.high = 430, .low = 431},
                .snapshot_sha256 = std::string(64, 'b')};
    }

  private:
    RuntimeIdentity128 resource_;
};

class KernelReplacementControl final : public host::RuntimeInstanceControl {
  public:
    KernelReplacementControl(RuntimeIdentity128 resource,
                             std::shared_ptr<host::RuntimeStateTransferOwnerRegistry> registry)
        : resource_(resource),
          episode_control_(std::make_shared<KernelReplacementEpisodeControl>(resource)),
          registry_(std::move(registry)) {}

    [[nodiscard]] RuntimeIdentity128 resource_identity() const noexcept override {
        return resource_;
    }

    [[nodiscard]] std::shared_ptr<host::RuntimeNativeEpisodeControl>
    native_episode_control() const noexcept override {
        return episode_control_;
    }

    [[nodiscard]] std::shared_ptr<host::RuntimeStateTransferOwnerRegistry>
    state_transfer_owner_registry() const noexcept override {
        return registry_;
    }

    [[nodiscard]] bool begin_state_transfer() noexcept override { return true; }
    void end_state_transfer() noexcept override {}

    [[nodiscard]] bool request_cooperative_cancel() noexcept override {
        cancellation_acknowledged_ = true;
        return true;
    }

    [[nodiscard]] bool release_resources() noexcept override {
        released_ = true;
        return true;
    }

    [[nodiscard]] bool resources_released() const noexcept override { return released_; }

    [[nodiscard]] bool cancellation_acknowledged() const noexcept {
        return cancellation_acknowledged_;
    }

  private:
    RuntimeIdentity128 resource_;
    std::shared_ptr<KernelReplacementEpisodeControl> episode_control_;
    std::shared_ptr<host::RuntimeStateTransferOwnerRegistry> registry_;
    bool cancellation_acknowledged_ = false;
    bool released_ = false;
};

StableIdentityState identity_of(SimulationKernel &kernel) {
    auto lease = kernel.acquire_world_lease();
    const auto *identity = lease.world().get<StableIdentityState>();
    REQUIRE(identity != nullptr);
    return *identity;
}

// Turns a current export into what a `generation` producer wrote: rows for
// categories introduced later are absent, and every remaining row, its
// artifact and the census carry that generation. Payload bytes are left to
// the caller, which edits them to the old schema first.
void restamp_as_producer(host::RuntimeStateOwnerExport &exported, std::uint32_t generation) {
    const auto later = [generation](host::RuntimeStateCategory category) {
        return !host::runtime_state_category_present(category, generation);
    };
    std::erase_if(exported.census.entries, [&](const auto &row) { return later(row.category); });
    std::erase_if(exported.artifacts, [&](const auto &row) { return later(row.category); });
    exported.census.contract_generation = generation;
    for (auto &row : exported.artifacts) {
        row.schema_generation = generation;
    }
    for (auto &row : exported.census.entries) {
        row.schema_generation = generation;
        if (!row.canonical_payload.empty()) {
            row.canonical_payload = host::runtime_state_canonical_payload(row);
            row.canonical_payload_sha256 =
                host::runtime_state_payload_sha256(row.canonical_payload);
        }
    }
}

ecs_world_info_t world_info_of(SimulationKernel &kernel) {
    auto lease = kernel.acquire_world_lease();
    const ecs_world_info_t *info = ecs_get_world_info(lease.world().c_ptr());
    REQUIRE(info != nullptr);
    return *info;
}

} // namespace

TEST_SUITE("simulation_kernel_state_owner_adapters") {

    TEST_CASE("opt-in bathymetry policy and diagnostic provenance survive native world restore") {
        using Bridge = integration::SimulationKernelStateOwnerBridge;
        SimulationKernel source;
        SimulationKernel target;
        source.reset(271);
        target.reset(999);
        SubmarineBathymetryPolicy policy{};
        policy.enabled = true;
        policy.min_keel_clearance_m = 5.25;
        policy.hull_reference_to_keel_m = 8.5;
        policy.horizontal_frame = "local_xy";
        policy.vertical_datum = "MSL";
        policy.last_status = SubmarineDepthConstraintStatus::LimitedBySeabed;
        policy.last_requested_depth_m = 100.0;
        policy.last_allowed_depth_m = 66.25;
        policy.last_availability =
            static_cast<std::uint8_t>(IEnvironmentModel::BathymetryAvailability::Valid);
        policy.last_source = "synthetic_shoal.v1";
        {
            auto lease = source.acquire_world_lease();
            lease.world()
                .entity("BathymetryRestore")
                .add<SimObject>()
                .set<Transform>({0.0, 0.0, -20.0, 0.0, 0.0, 0.0})
                .set<Velocity>({0.0, 0.0, 0.0})
                .set<SubmarinePlatform>({})
                .set<SubmarineBathymetryPolicy>(policy);
        }
        const auto serialized = Bridge::serialize_world(source);
        REQUIRE(Bridge::restore_world(target, {serialized.begin(), serialized.end()}));
        {
            auto lease = target.acquire_world_lease();
            auto restored = lease.world().lookup("BathymetryRestore");
            REQUIRE(restored.is_alive());
            const auto *actual = restored.get<SubmarineBathymetryPolicy>();
            REQUIRE(actual != nullptr);
            CHECK(actual->enabled == policy.enabled);
            CHECK(actual->min_keel_clearance_m == policy.min_keel_clearance_m);
            CHECK(actual->hull_reference_to_keel_m == policy.hull_reference_to_keel_m);
            CHECK(actual->horizontal_frame == policy.horizontal_frame);
            CHECK(actual->vertical_datum == policy.vertical_datum);
            CHECK(actual->last_status == policy.last_status);
            CHECK(actual->last_requested_depth_m == policy.last_requested_depth_m);
            CHECK(actual->last_allowed_depth_m == policy.last_allowed_depth_m);
            CHECK(actual->last_availability == policy.last_availability);
            CHECK(actual->last_source == policy.last_source);
        }
        // The default environment has no bathymetry. Both resumed and source
        // worlds must take the same conservative path without inventing data.
        source.step();
        target.step();
        {
            auto lease = target.acquire_world_lease();
            const auto *actual =
                lease.world().lookup("BathymetryRestore").get<SubmarineBathymetryPolicy>();
            REQUIRE(actual != nullptr);
            CHECK(actual->last_status == SubmarineDepthConstraintStatus::UnknownBathymetry);
            CHECK(
                actual->last_availability ==
                static_cast<std::uint8_t>(IEnvironmentModel::BathymetryAvailability::Unavailable));
            CHECK(actual->last_source.empty());
        }
        const bool resumed_world_matches = nlohmann::json::parse(Bridge::serialize_world(target)) ==
                                           nlohmann::json::parse(Bridge::serialize_world(source));
        CHECK(resumed_world_matches);
    }

    TEST_CASE("real SimulationKernel owner registry exports and imports every row") {
        SimulationKernel source;
        SimulationKernel target;
        source.reset(123);
        target.reset(456);
        source.step();
        const auto target_python_applied = std::make_shared<std::atomic<bool>>(false);

        const auto journal_path =
            std::filesystem::temp_directory_path() / "echelon_forge_p4b_simulation_owner_test.wal";
        const auto target_journal_path = std::filesystem::temp_directory_path() /
                                         "echelon_forge_p4b_simulation_owner_target_test.wal";
        std::error_code remove_error;
        std::filesystem::remove(journal_path, remove_error);
        std::filesystem::remove(target_journal_path, remove_error);
        auto journal =
            std::make_shared<host::RuntimeStateTransferFileJournal>(journal_path.string());
        auto registry = integration::SimulationKernelStateOwnerBridge::create_registry({
            .kernel = &source,
            .journal = journal,
            .transaction_namespace = "source-kernel",
        });
        REQUIRE(registry != nullptr);
        auto target_registry = integration::SimulationKernelStateOwnerBridge::create_registry({
            .kernel = &target,
            .journal = std::make_shared<host::RuntimeStateTransferFileJournal>(
                target_journal_path.string()),
            .transaction_namespace = "target-kernel",
            .rederive_python_caches =
                [target_python_applied] {
                    target_python_applied->store(true);
                    return true;
                },
            .snapshot_python_caches =
                [target_python_applied] {
                    return std::vector<std::uint8_t>{target_python_applied->load() ? 1U : 0U};
                },
            .rollback_python_caches =
                [target_python_applied](const auto &before) {
                    if (before.size() != 1) return false;
                    target_python_applied->store(before.front() != 0);
                    return true;
                },
            .recover_python_caches =
                [target_python_applied](const auto &) {
                    return target_python_applied->load()
                               ? host::RuntimeStateOwnerImportTransactionPhase::Committed
                               : host::RuntimeStateOwnerImportTransactionPhase::Aborted;
                },
        });
        REQUIRE(target_registry != nullptr);

        const std::string plan_sha256 = source.resolved_composition_sha256();
        const auto profile = host::runtime_state_transfer_profile_from_decoder_matrix(
            "simulation-kernel-owner.v2", 1, plan_sha256, plan_sha256);
        const host::RuntimeEpisodeCoordinatorSnapshot barrier = integration_barrier();
        const auto exported =
            registry->export_source(profile, integration_slot(),
                                    {.barrier_snapshot = barrier,
                                     .source_read_only_result_leases = 3,
                                     .cooperative_cancellation_acknowledged = true});
        REQUIRE(exported.status);
        CHECK(exported.artifacts.size() == host::kRuntimeStateCategoryCount);
        CHECK(exported.census.entries.size() == host::kRuntimeStateCategoryCount);
        auto branch_barrier = barrier;
        branch_barrier.phase = host::RuntimeEpisodePhase::BranchBarrier;
        const auto branch_export =
            registry->export_source(profile, integration_slot(),
                                    {.barrier_snapshot = branch_barrier,
                                     .source_read_only_result_leases = 0,
                                     .cooperative_cancellation_acknowledged = true});
        INFO(branch_export.status.detail);
        REQUIRE(branch_export.status);
        CHECK(branch_export.artifacts.size() == host::kRuntimeStateCategoryCount);
        const auto in_flight = std::find_if(
            exported.census.entries.begin(), exported.census.entries.end(), [](const auto &entry) {
                return entry.category == host::RuntimeStateCategory::InFlightRequestsResults;
            });
        REQUIRE(in_flight != exported.census.entries.end());
        CHECK(in_flight->item_count == 3);
        CHECK(in_flight->settled_item_count == 3);
        auto imported =
            target_registry->import_and_observe(profile, exported, {.high = 420, .low = 421});
        INFO(imported.status.detail);
        REQUIRE(imported.status);
        REQUIRE(imported.observations.size() == host::kRuntimeStateCategoryCount);
        REQUIRE(imported.transaction != nullptr);
        const auto committed = imported.transaction->commit_with_deadline(20, 100);
        CHECK(committed.phase == host::RuntimeStateOwnerImportTransactionPhase::Committed);
        CHECK(committed.durable);
        imported.transaction.reset();
        target_registry.reset();
        target_registry = integration::SimulationKernelStateOwnerBridge::create_registry({
            .kernel = &target,
            .journal = std::make_shared<host::RuntimeStateTransferFileJournal>(
                target_journal_path.string()),
            .transaction_namespace = "target-kernel",
            .rederive_python_caches =
                [target_python_applied] {
                    target_python_applied->store(true);
                    return true;
                },
            .snapshot_python_caches =
                [target_python_applied] {
                    return std::vector<std::uint8_t>{target_python_applied->load() ? 1U : 0U};
                },
            .rollback_python_caches =
                [target_python_applied](const auto &before) {
                    if (before.size() != 1) return false;
                    target_python_applied->store(before.front() != 0);
                    return true;
                },
            .recover_python_caches =
                [target_python_applied](const auto &) {
                    return target_python_applied->load()
                               ? host::RuntimeStateOwnerImportTransactionPhase::Committed
                               : host::RuntimeStateOwnerImportTransactionPhase::Aborted;
                },
        });
        REQUIRE(target_registry != nullptr);
        auto reopened =
            target_registry->import_and_observe(profile, exported, {.high = 420, .low = 421});
        REQUIRE(reopened.status);
        REQUIRE(reopened.transaction != nullptr);
        const auto recovered = reopened.transaction->recover_with_deadline(21, 100);
        CHECK(recovered.phase == host::RuntimeStateOwnerImportTransactionPhase::Committed);
        CHECK(recovered.durable);
        reopened.transaction.reset();
        target_registry.reset();
        std::filesystem::remove(journal_path, remove_error);
        std::filesystem::remove(target_journal_path, remove_error);
    }

    TEST_CASE("native sibling executor uses the maintained SimulationKernel owner registries") {
        using Bridge = integration::SimulationKernelStateOwnerBridge;
        using BranchExecutor = host::RuntimeNativeSiblingBranchExecutor;

        SimulationKernel source;
        SimulationKernel child;
        source.reset(123);
        child.reset(456);
        source.step();

        const RuntimeIdentity128 source_resource{.high = 700, .low = 701};
        const RuntimeIdentity128 child_resource{.high = 702, .low = 703};
        const auto source_journal_path =
            std::filesystem::temp_directory_path() / "echelon_forge_routeb_real_branch_source.wal";
        const auto child_journal_path =
            std::filesystem::temp_directory_path() / "echelon_forge_routeb_real_branch_child.wal";
        std::error_code remove_error;
        std::filesystem::remove(source_journal_path, remove_error);
        std::filesystem::remove(child_journal_path, remove_error);

        auto source_registry = Bridge::create_registry({
            .kernel = &source,
            .journal = std::make_shared<host::RuntimeStateTransferFileJournal>(
                source_journal_path.string()),
            .transaction_namespace = "routeb-real-source",
            .bound_resource_identity = source_resource,
            .sample_tick = [] { return std::uint64_t{1}; },
            .rederive_python_caches = [] { return true; },
            .snapshot_python_caches = [] { return std::vector<std::uint8_t>{0}; },
            .rollback_python_caches = [](const auto &) { return true; },
            .recover_python_caches =
                [](const auto &) {
                    return host::RuntimeStateOwnerImportTransactionPhase::Committed;
                },
        });
        auto child_registry = Bridge::create_registry({
            .kernel = &child,
            .journal = std::make_shared<host::RuntimeStateTransferFileJournal>(
                child_journal_path.string()),
            .transaction_namespace = "routeb-real-child",
            .bound_resource_identity = child_resource,
            .sample_tick = [] { return std::uint64_t{1}; },
            .rederive_python_caches = [] { return true; },
            .snapshot_python_caches = [] { return std::vector<std::uint8_t>{0}; },
            .rollback_python_caches = [](const auto &) { return true; },
            .recover_python_caches =
                [](const auto &) {
                    return host::RuntimeStateOwnerImportTransactionPhase::Committed;
                },
        });
        REQUIRE(source_registry != nullptr);
        REQUIRE(child_registry != nullptr);

        const std::string plan_sha256 = source.resolved_composition_sha256();
        auto profile = host::runtime_state_transfer_profile_from_decoder_matrix(
            "simulation-kernel-native-branch.v2", 1, plan_sha256, plan_sha256);
        auto parent = integration_barrier();
        parent.phase = host::RuntimeEpisodePhase::Running;
        REQUIRE(parent.barrier_sequence > 0);
        --parent.barrier_sequence;

        auto parent_created = host::RuntimeEpisodeCoordinatorCandidate::create({
            .initial_episode = parent.episode,
            .initial_phase = host::RuntimeEpisodePhase::Running,
            .initial_snapshot_id = parent.snapshot_id,
            .initial_snapshot_sha256 = parent.snapshot_sha256,
            .initial_step_sequence = parent.step_sequence,
            .initial_barrier_sequence = parent.barrier_sequence,
        });
        REQUIRE(parent_created.status);
        auto child_episode = parent.episode;
        child_episode.world.incarnation.incarnation_epoch += 1;
        std::atomic<int> child_begin_count{0};
        std::atomic<int> child_end_count{0};

        host::RuntimeNativeSiblingBranchRequest request{
            .admission = {.parent_snapshot = parent,
                          .branch_id = {.high = 704, .low = 705},
                          .parent_plan_sha256 = plan_sha256,
                          .intervention_sha256 = std::string(64, 'c'),
                          .horizon = 1},
            .parent_coordinator = parent_created.coordinator.get(),
            .transfer_profile = profile,
            .census = {.profile_id = profile.profile_id,
                       .profile_generation = profile.profile_generation,
                       .source_slot = integration_slot(),
                       .source_plan_sha256 = plan_sha256,
                       .target_plan_sha256 = plan_sha256},
            .derive_census_from_source = true,
            .evidence = {.source_final_mutation_fence_sequence = 1},
            .source_owner_registry = source_registry,
            .child_owner_registry = child_registry,
            .source_resource_identity = source_resource,
            .child_resource_identity = child_resource,
            .branch_authority_nonce = {.high = 706, .low = 707},
            .child_episode = child_episode,
            .child_snapshot_id = {.high = 708, .low = 709},
            .child_snapshot_sha256 = std::string(64, 'd'),
            .begin_child_state_transfer =
                [&child_begin_count] {
                    ++child_begin_count;
                    return true;
                },
            .end_child_state_transfer = [&child_end_count] { ++child_end_count; },
        };

        const auto result = BranchExecutor::execute(std::move(request));
        INFO(result.status.detail);
        REQUIRE(result.status);
        REQUIRE(result.child_coordinator != nullptr);
        CHECK(result.parent_snapshot.phase == host::RuntimeEpisodePhase::Running);
        CHECK(result.child_snapshot.phase == host::RuntimeEpisodePhase::Running);
        CHECK(result.child_snapshot.episode.world.incarnation !=
              result.parent_snapshot.episode.world.incarnation);
        CHECK(Bridge::serialize_world(child) == Bridge::serialize_world(source));
        CHECK(child_begin_count.load() == 1);
        CHECK(child_end_count.load() == 1);

        std::filesystem::remove(source_journal_path, remove_error);
        std::filesystem::remove(child_journal_path, remove_error);
    }

    TEST_CASE("Python cache owner durably recovers failed rederive and compensates commit") {
        SimulationKernel kernel;
        kernel.reset(903);
        const auto journal_path =
            std::filesystem::temp_directory_path() / "echelon_forge_p4b_python_owner_recovery.wal";
        std::error_code remove_error;
        std::filesystem::remove(journal_path, remove_error);
        const auto applied = std::make_shared<std::atomic<bool>>(false);
        const auto fail_rederive = std::make_shared<std::atomic<bool>>(true);
        auto registry = integration::SimulationKernelStateOwnerBridge::create_registry({
            .kernel = &kernel,
            .journal =
                std::make_shared<host::RuntimeStateTransferFileJournal>(journal_path.string()),
            .transaction_namespace = "python-owner-recovery",
            .rederive_python_caches =
                [applied, fail_rederive] {
                    if (fail_rederive->load()) {
                        return false;
                    }
                    applied->store(true);
                    return true;
                },
            .snapshot_python_caches =
                [applied] { return std::vector<std::uint8_t>{applied->load() ? 1U : 0U}; },
            .rollback_python_caches =
                [applied](const auto &before) {
                    if (before.size() != 1) return false;
                    applied->store(before.front() != 0);
                    return true;
                },
            .recover_python_caches =
                [applied](const auto &) {
                    return applied->load()
                               ? host::RuntimeStateOwnerImportTransactionPhase::Committed
                               : host::RuntimeStateOwnerImportTransactionPhase::Aborted;
                },
        });
        REQUIRE(registry != nullptr);
        const auto adapter =
            std::dynamic_pointer_cast<host::RuntimeStateOwnerAdapterRegistry>(registry);
        REQUIRE(adapter != nullptr);
        const auto *owner =
            adapter->registration(host::RuntimeStateCategory::PythonLoaderControllerCaches);
        REQUIRE(owner != nullptr);
        const auto barrier = integration_barrier();
        const auto plan_sha256 = kernel.resolved_composition_sha256();
        const auto profile = host::runtime_state_transfer_profile_from_decoder_matrix(
            "simulation-kernel-python-owner.v2", 1, plan_sha256, plan_sha256);
        const auto exported =
            owner->export_state(profile, integration_slot(), integration_export_context(barrier));
        const RuntimeIdentity128 failed_candidate{.high = 460, .low = 461};
        auto failed = owner->import_state(profile, integration_slot(), exported.census_entry,
                                          exported.artifact, exported.artifact, failed_candidate);
        REQUIRE(failed.transaction != nullptr);
        CHECK(failed.transaction->commit_with_deadline(20, 100).phase ==
              host::RuntimeStateOwnerImportTransactionPhase::Ambiguous);
        const auto failed_recovery = failed.transaction->recover_with_deadline(21, 100);
        REQUIRE(failed_recovery.phase == host::RuntimeStateOwnerImportTransactionPhase::Aborted);
        CHECK_FALSE(applied->load());

        fail_rederive->store(false);
        const RuntimeIdentity128 committed_candidate{.high = 462, .low = 463};
        auto committed =
            owner->import_state(profile, integration_slot(), exported.census_entry,
                                exported.artifact, exported.artifact, committed_candidate);
        REQUIRE(committed.transaction != nullptr);
        REQUIRE(committed.transaction->commit_with_deadline(22, 100).phase ==
                host::RuntimeStateOwnerImportTransactionPhase::Committed);
        REQUIRE(applied->load());
        REQUIRE(committed.transaction->rollback_committed());
        CHECK_FALSE(applied->load());
        CHECK(committed.transaction->status().phase ==
              host::RuntimeStateOwnerImportTransactionPhase::Aborted);
        std::filesystem::remove(journal_path, remove_error);
    }

    TEST_CASE("host replacement commits every real SimulationKernel owner row") {
        SimulationKernel source;
        SimulationKernel target;
        source.reset(901);
        target.reset(902);
        const auto source_unit = source.spawn_unit(Side::Blue, "Aircraft", 100.0, 200.0, 3000.0,
                                                   45.0, 0.0, 0.0, 150.0, 0.0, 0.0);
        REQUIRE(source_unit.is_valid());
        MissionCommand command{};
        command.active = true;
        command.command_code = 73;
        command.cmd_heading_deg = 123.0;
        source.set_command_link(source_unit.id(), 1.5, 0.0);
        source.set_mission_command(source_unit.id(), command);
        {
            auto lease = source.acquire_world_lease();
            auto entity = lease.world().entity(source_unit.id());
            entity.set<Score>({.total_reward = 17.25,
                               .missiles_fired = 2,
                               .hits_landed = 1,
                               .kills_confirmed = 1});
            entity.set<Health>({.current_hp = 63.0,
                                .max_hp = 100.0,
                                .mission_kill = true,
                                .mobility_kill = false,
                                .sensor_kill = true});
        }
        source.step();

        const auto source_python_applied = std::make_shared<std::atomic<bool>>(false);
        const auto target_python_applied = std::make_shared<std::atomic<bool>>(false);

        const auto source_journal_path =
            std::filesystem::temp_directory_path() / "echelon_forge_p4b_host_source.wal";
        const auto target_journal_path =
            std::filesystem::temp_directory_path() / "echelon_forge_p4b_host_target.wal";
        std::error_code remove_error;
        std::filesystem::remove(source_journal_path, remove_error);
        std::filesystem::remove(target_journal_path, remove_error);
        auto source_registry = integration::SimulationKernelStateOwnerBridge::create_registry({
            .kernel = &source,
            .journal = std::make_shared<host::RuntimeStateTransferFileJournal>(
                source_journal_path.string()),
            .transaction_namespace = "host-source",
            .bound_resource_identity = {.high = 452, .low = 453},
            .sample_tick = [] { return std::uint64_t{0}; },
            .rederive_python_caches =
                [source_python_applied] {
                    source_python_applied->store(true);
                    return true;
                },
            .snapshot_python_caches =
                [source_python_applied] {
                    return std::vector<std::uint8_t>{source_python_applied->load() ? 1U : 0U};
                },
            .rollback_python_caches =
                [source_python_applied](const auto &before) {
                    if (before.size() != 1) return false;
                    source_python_applied->store(before.front() != 0);
                    return true;
                },
            .recover_python_caches =
                [source_python_applied](const auto &) {
                    return source_python_applied->load()
                               ? host::RuntimeStateOwnerImportTransactionPhase::Committed
                               : host::RuntimeStateOwnerImportTransactionPhase::Aborted;
                },
        });
        auto target_registry = integration::SimulationKernelStateOwnerBridge::create_registry({
            .kernel = &target,
            .journal = std::make_shared<host::RuntimeStateTransferFileJournal>(
                target_journal_path.string()),
            .transaction_namespace = "host-target",
            .bound_resource_identity = {.high = 454, .low = 455},
            .sample_tick = [] { return std::uint64_t{0}; },
            .rederive_python_caches =
                [target_python_applied] {
                    target_python_applied->store(true);
                    return true;
                },
            .snapshot_python_caches =
                [target_python_applied] {
                    return std::vector<std::uint8_t>{target_python_applied->load() ? 1U : 0U};
                },
            .rollback_python_caches =
                [target_python_applied](const auto &before) {
                    if (before.size() != 1) return false;
                    target_python_applied->store(before.front() != 0);
                    return true;
                },
            .recover_python_caches =
                [target_python_applied](const auto &) {
                    return target_python_applied->load()
                               ? host::RuntimeStateOwnerImportTransactionPhase::Committed
                               : host::RuntimeStateOwnerImportTransactionPhase::Aborted;
                },
        });
        REQUIRE(source_registry != nullptr);
        REQUIRE(target_registry != nullptr);

        const std::string plan_sha256 = source.resolved_composition_sha256();
        REQUIRE(plan_sha256 == target.resolved_composition_sha256());
        auto runtime = std::make_unique<host::RuntimeHostCandidate>(host::RuntimeHostConfig{
            .host_id = {.high = 450, .low = 451},
            .mode = host::RuntimeHostMode::Dark,
        });
        auto source_control = std::make_shared<KernelReplacementControl>(
            RuntimeIdentity128{.high = 452, .low = 453}, source_registry);
        const host::RuntimePlanBinding source_plan{
            .plan_id = "p4b-real-source",
            .plan_sha256 = plan_sha256,
        };
        auto source_owner_handle = runtime->issue_owner_handle(
            source_control, {.transaction_kind = host::RuntimeHostTransactionKind::Initial,
                             .plan = source_plan,
                             .world_slot_count = 1});
        REQUIRE(source_owner_handle.valid());
        const auto initial =
            runtime->begin_candidate({.transaction_kind = host::RuntimeHostTransactionKind::Initial,
                                      .plan = source_plan,
                                      .lifecycle_deadline_tick = 200,
                                      .world_slot_count = 1},
                                     source_owner_handle);
        REQUIRE(initial.status);
        REQUIRE(runtime->validate_candidate(initial.handle, {.static_plan_validated = true,
                                                             .resources_ready = true,
                                                             .shadow_probe_passed = true,
                                                             .unreachable_from_production = true}));
        const auto initial_publication = runtime->commit_initial(
            initial.handle,
            {.lifecycle_evidence_sha256 = std::string(64, 'c'), .dark_evidence_sealed = true});
        REQUIRE(initial_publication.status);
        const auto source_slot = initial_publication.published_slot;

        auto target_control = std::make_shared<KernelReplacementControl>(
            RuntimeIdentity128{.high = 454, .low = 455}, target_registry);
        const host::RuntimePlanBinding target_plan{
            .plan_id = "p4b-real-target",
            .plan_sha256 = plan_sha256,
        };
        auto target_owner_handle = runtime->issue_owner_handle(
            target_control, {.transaction_kind = host::RuntimeHostTransactionKind::Replacement,
                             .expected_slot = source_slot,
                             .plan = target_plan,
                             .world_slot_count = 1});
        REQUIRE(target_owner_handle.valid());
        const auto candidate = runtime->begin_candidate(
            {.transaction_kind = host::RuntimeHostTransactionKind::Replacement,
             .expected_slot = source_slot,
             .plan = target_plan,
             .lifecycle_deadline_tick = 200,
             .world_slot_count = 1},
            target_owner_handle);
        REQUIRE(candidate.status);
        REQUIRE(
            runtime->validate_candidate(candidate.handle, {.static_plan_validated = true,
                                                           .resources_ready = true,
                                                           .shadow_probe_passed = true,
                                                           .unreachable_from_production = true}));

        const auto episode_admission = runtime->issue_shadow_episode(0);
        REQUIRE(episode_admission.status);
        auto late_result = runtime->acquire_lease(episode_admission.capability,
                                                  host::RuntimeLeaseKind::ReadOnlyResult);
        REQUIRE(late_result.status);
        const auto terminal = runtime->submit_shadow_episode(
            episode_admission.capability,
            {.kind = host::RuntimeEpisodeIntentKind::Action,
             .expected_episode = episode_admission.capability.episode(),
             .expected_step_sequence = 0,
             .idempotency_key = {.high = 456, .low = 457},
             .payload_sha256 = std::string(64, 'd')});
        REQUIRE(terminal.status);
        REQUIRE(terminal.receipt.terminal);

        auto quiescence = runtime->quiesce_replacement_source(candidate.handle);
        REQUIRE(quiescence.status);
        REQUIRE(source_control->cancellation_acknowledged());
        auto barrier = runtime->open_shadow_replacement_barrier(
            terminal.receipt.episode_after, terminal.receipt.resulting_step_sequence);
        REQUIRE(barrier.status);
        const auto barrier_snapshot = barrier.capability.snapshot();
        const auto profile = host::runtime_state_transfer_profile_from_decoder_matrix(
            "p4b-real-host-replacement.v2", 1, plan_sha256, plan_sha256);
        const auto source_export =
            source_registry->export_source(profile, source_slot,
                                           {.barrier_snapshot = barrier_snapshot,
                                            .source_read_only_result_leases = 1,
                                            .cooperative_cancellation_acknowledged = true});
        REQUIRE(source_export.status);
        auto validated = host::RuntimeStateTransferValidator::validate({
            .profile = profile,
            .census = source_export.census,
            .evidence =
                {
                    .source_final_mutation_fence_sequence =
                        quiescence.capability.mutation_fence_sequence(),
                },
            .host_quiescence = std::move(quiescence.capability),
            .episode_barrier = std::move(barrier.capability),
        });
        REQUIRE(validated.status);
        REQUIRE(validated.transfer.valid());
        REQUIRE(runtime->prepare_replacement(
            candidate.handle,
            {.validated_transfer = std::move(validated.transfer), .drain_deadline_tick = 180}));
        const auto publication = runtime->commit_prepared_candidate(candidate.handle, 20);
        REQUIRE(publication.status);
        CHECK(publication.published_slot.incarnation_epoch == source_slot.incarnation_epoch + 1);
        CHECK(integration::SimulationKernelStateOwnerBridge::serialize_world(target) ==
              integration::SimulationKernelStateOwnerBridge::serialize_world(source));
        CHECK(integration::SimulationKernelStateOwnerBridge::serialize_rng(target) ==
              integration::SimulationKernelStateOwnerBridge::serialize_rng(source));

        REQUIRE(runtime->validate_result(late_result.lease, {.request = late_result.request_ref}));
        late_result.lease.settle();
        REQUIRE(runtime->poll(30));
        CHECK_FALSE(runtime->snapshot().draining.has_value());
        REQUIRE(runtime->snapshot().active.has_value());
        CHECK(runtime->snapshot().active->incarnation == publication.published_slot);

        const auto shutdown = runtime->begin_shutdown(40, 160);
        REQUIRE(shutdown.status);
        runtime.reset();
        source_control.reset();
        target_control.reset();
        source_registry.reset();
        target_registry.reset();
        std::filesystem::remove(source_journal_path, remove_error);
        std::filesystem::remove(target_journal_path, remove_error);
    }

    TEST_CASE("failed real SimulationKernel replacement compensates owners and restores the active "
              "epoch") {
        SimulationKernel source;
        SimulationKernel target;
        source.reset(931);
        target.reset(932);
        const auto source_unit = source.spawn_unit(Side::Blue, "Aircraft", 100.0, 200.0, 3000.0,
                                                   45.0, 0.0, 0.0, 150.0, 0.0, 0.0);
        REQUIRE(source_unit.is_valid());
        source.set_command_link(source_unit.id(), 2.5, 0.0);
        source.step();

        const std::string target_world_before =
            integration::SimulationKernelStateOwnerBridge::serialize_world(target);
        const std::string target_rng_before =
            integration::SimulationKernelStateOwnerBridge::serialize_rng(target);
        const auto target_python_applied = std::make_shared<std::atomic<bool>>(false);
        const auto target_tick_calls = std::make_shared<std::atomic<std::uint64_t>>(0);
        const auto target_rollback_calls = std::make_shared<std::atomic<std::uint64_t>>(0);

        const auto source_journal_path =
            std::filesystem::temp_directory_path() / "echelon_forge_p4c_rollback_source.wal";
        const auto target_journal_path =
            std::filesystem::temp_directory_path() / "echelon_forge_p4c_rollback_target.wal";
        std::error_code remove_error;
        std::filesystem::remove(source_journal_path, remove_error);
        std::filesystem::remove(target_journal_path, remove_error);

        const auto source_python_applied = std::make_shared<std::atomic<bool>>(false);
        auto source_registry = integration::SimulationKernelStateOwnerBridge::create_registry({
            .kernel = &source,
            .journal = std::make_shared<host::RuntimeStateTransferFileJournal>(
                source_journal_path.string()),
            .transaction_namespace = "p4c-rollback-source",
            .bound_resource_identity = {.high = 932, .low = 933},
            .sample_tick = [] { return std::uint64_t{0}; },
            .rederive_python_caches =
                [source_python_applied] {
                    source_python_applied->store(true);
                    return true;
                },
            .snapshot_python_caches =
                [source_python_applied] {
                    return std::vector<std::uint8_t>{source_python_applied->load() ? 1U : 0U};
                },
            .rollback_python_caches =
                [source_python_applied](const auto &before) {
                    if (before.size() != 1) {
                        return false;
                    }
                    source_python_applied->store(before.front() != 0);
                    return true;
                },
            .recover_python_caches =
                [source_python_applied](const auto &) {
                    return source_python_applied->load()
                               ? host::RuntimeStateOwnerImportTransactionPhase::Committed
                               : host::RuntimeStateOwnerImportTransactionPhase::Aborted;
                },
        });

        // Each real owner transaction samples this clock before and after its
        // native apply.  Trigger the deadline on the post-apply sample of the
        // final row so every earlier row has a durable commit that must be
        // compensated, while no synthetic owner is involved.
        auto target_registry = integration::SimulationKernelStateOwnerBridge::create_registry({
            .kernel = &target,
            .journal = std::make_shared<host::RuntimeStateTransferFileJournal>(
                target_journal_path.string()),
            .transaction_namespace = "p4c-rollback-target",
            .bound_resource_identity = {.high = 934, .low = 935},
            .sample_tick =
                [target_tick_calls] {
                    const std::uint64_t call =
                        target_tick_calls->fetch_add(1, std::memory_order_relaxed) + 1;
                    return call >= 24 ? std::uint64_t{180} : std::uint64_t{0};
                },
            .rederive_python_caches =
                [target_python_applied] {
                    target_python_applied->store(true);
                    return true;
                },
            .snapshot_python_caches =
                [target_python_applied] {
                    return std::vector<std::uint8_t>{target_python_applied->load() ? 1U : 0U};
                },
            .rollback_python_caches =
                [target_python_applied, target_rollback_calls](const auto &before) {
                    if (before.size() != 1) {
                        return false;
                    }
                    target_rollback_calls->fetch_add(1, std::memory_order_relaxed);
                    target_python_applied->store(before.front() != 0);
                    return true;
                },
            .recover_python_caches =
                [target_python_applied](const auto &) {
                    return target_python_applied->load()
                               ? host::RuntimeStateOwnerImportTransactionPhase::Committed
                               : host::RuntimeStateOwnerImportTransactionPhase::Aborted;
                },
        });
        REQUIRE(source_registry != nullptr);
        REQUIRE(target_registry != nullptr);
        const std::string plan_sha256 = source.resolved_composition_sha256();
        REQUIRE(plan_sha256 == target.resolved_composition_sha256());

        const std::size_t orphaned_before = host::RuntimeHostCandidate::orphaned_host_count();
        auto runtime = std::make_unique<host::RuntimeHostCandidate>(host::RuntimeHostConfig{
            .host_id = {.high = 930, .low = 931},
            .mode = host::RuntimeHostMode::Dark,
        });
        auto source_control = std::make_shared<KernelReplacementControl>(
            RuntimeIdentity128{.high = 932, .low = 933}, source_registry);
        const host::RuntimePlanBinding source_plan{
            .plan_id = "p4c-rollback-source",
            .plan_sha256 = plan_sha256,
        };
        auto source_owner_handle = runtime->issue_owner_handle(
            source_control, {.transaction_kind = host::RuntimeHostTransactionKind::Initial,
                             .plan = source_plan,
                             .world_slot_count = 1});
        REQUIRE(source_owner_handle.valid());
        const auto initial =
            runtime->begin_candidate({.transaction_kind = host::RuntimeHostTransactionKind::Initial,
                                      .plan = source_plan,
                                      .lifecycle_deadline_tick = 200,
                                      .world_slot_count = 1},
                                     source_owner_handle);
        REQUIRE(initial.status);
        REQUIRE(runtime->validate_candidate(initial.handle, {.static_plan_validated = true,
                                                             .resources_ready = true,
                                                             .shadow_probe_passed = true,
                                                             .unreachable_from_production = true}));
        REQUIRE(
            runtime
                ->commit_initial(initial.handle, {.lifecycle_evidence_sha256 = std::string(64, 'c'),
                                                  .dark_evidence_sealed = true})
                .status);
        const auto source_slot = runtime->snapshot().active->incarnation;

        auto target_control = std::make_shared<KernelReplacementControl>(
            RuntimeIdentity128{.high = 934, .low = 935}, target_registry);
        const host::RuntimePlanBinding target_plan{
            .plan_id = "p4c-rollback-target",
            .plan_sha256 = plan_sha256,
        };
        auto target_owner_handle = runtime->issue_owner_handle(
            target_control, {.transaction_kind = host::RuntimeHostTransactionKind::Replacement,
                             .expected_slot = source_slot,
                             .plan = target_plan,
                             .world_slot_count = 1});
        REQUIRE(target_owner_handle.valid());
        const auto candidate = runtime->begin_candidate(
            {.transaction_kind = host::RuntimeHostTransactionKind::Replacement,
             .expected_slot = source_slot,
             .plan = target_plan,
             .lifecycle_deadline_tick = 200,
             .world_slot_count = 1},
            target_owner_handle);
        REQUIRE(candidate.status);
        REQUIRE(
            runtime->validate_candidate(candidate.handle, {.static_plan_validated = true,
                                                           .resources_ready = true,
                                                           .shadow_probe_passed = true,
                                                           .unreachable_from_production = true}));

        const auto episode_admission = runtime->issue_shadow_episode(0);
        REQUIRE(episode_admission.status);
        auto old_result = runtime->acquire_lease(episode_admission.capability,
                                                 host::RuntimeLeaseKind::ReadOnlyResult);
        REQUIRE(old_result.status);
        const auto terminal = runtime->submit_shadow_episode(
            episode_admission.capability,
            {.kind = host::RuntimeEpisodeIntentKind::Action,
             .expected_episode = episode_admission.capability.episode(),
             .expected_step_sequence = 0,
             .idempotency_key = {.high = 936, .low = 937},
             .payload_sha256 = std::string(64, 'd')});
        REQUIRE(terminal.status);
        REQUIRE(terminal.receipt.terminal);
        auto quiescence = runtime->quiesce_replacement_source(candidate.handle);
        REQUIRE(quiescence.status);
        auto barrier = runtime->open_shadow_replacement_barrier(
            terminal.receipt.episode_after, terminal.receipt.resulting_step_sequence);
        REQUIRE(barrier.status);
        const auto profile = host::runtime_state_transfer_profile_from_decoder_matrix(
            "p4c-real-rollback.v2", 1, plan_sha256, plan_sha256);
        const auto source_export =
            source_registry->export_source(profile, source_slot,
                                           {.barrier_snapshot = barrier.capability.snapshot(),
                                            .source_read_only_result_leases = 1,
                                            .cooperative_cancellation_acknowledged = true});
        REQUIRE(source_export.status);
        auto validated = host::RuntimeStateTransferValidator::validate({
            .profile = profile,
            .census = source_export.census,
            .evidence =
                {
                    .source_final_mutation_fence_sequence =
                        quiescence.capability.mutation_fence_sequence(),
                },
            .host_quiescence = std::move(quiescence.capability),
            .episode_barrier = std::move(barrier.capability),
        });
        REQUIRE(validated.status);
        REQUIRE(validated.transfer.valid());
        REQUIRE(runtime->prepare_replacement(
            candidate.handle,
            {.validated_transfer = std::move(validated.transfer), .drain_deadline_tick = 180}));

        const auto publication = runtime->commit_prepared_candidate(candidate.handle, 20);
        CHECK(publication.status.error == host::RuntimeHostError::InvalidCommitProof);
        REQUIRE(runtime->snapshot().active.has_value());
        CHECK(runtime->snapshot().active->incarnation == source_slot);
        CHECK(runtime->snapshot().active->admission_open);
        CHECK_FALSE(runtime->snapshot().candidate.has_value());
        CHECK_FALSE(runtime->snapshot().draining.has_value());
        CHECK(runtime->snapshot().quarantined.empty());

        // The target actually imported native truth before the final deadline
        // crossed; compensation must restore the exact target pre-image.
        CHECK(target_tick_calls->load(std::memory_order_relaxed) >= 24);
        CHECK(target_rollback_calls->load(std::memory_order_relaxed) > 0);
        CHECK_FALSE(target_python_applied->load(std::memory_order_relaxed));
        CHECK(integration::SimulationKernelStateOwnerBridge::serialize_world(target) ==
              target_world_before);
        CHECK(integration::SimulationKernelStateOwnerBridge::serialize_rng(target) ==
              target_rng_before);

        std::ifstream target_wal(target_journal_path, std::ios::binary);
        const std::string wal_bytes((std::istreambuf_iterator<char>(target_wal)),
                                    std::istreambuf_iterator<char>());
        std::size_t aborted_records = 0;
        for (std::size_t offset = wal_bytes.find("\taborted\t"); offset != std::string::npos;
             offset = wal_bytes.find("\taborted\t", offset + 1)) {
            ++aborted_records;
        }
        CHECK(aborted_records >= 12);

        // The source result lease and source epoch remain valid after the failed
        // replacement, while no candidate epoch escaped the host authority table.
        REQUIRE(runtime->validate_result(old_result.lease, {.request = old_result.request_ref}));
        const auto restored_episode = runtime->issue_shadow_episode(0);
        REQUIRE(restored_episode.status);
        CHECK(restored_episode.capability.episode().world.incarnation == source_slot);
        REQUIRE(runtime->release_shadow_episode(restored_episode.capability));
        old_result.lease.settle();

        const auto shutdown = runtime->begin_shutdown(40, 200);
        REQUIRE(shutdown.status);
        runtime.reset();
        source_control.reset();
        target_control.reset();
        source_registry.reset();
        target_registry.reset();
        CHECK(host::RuntimeHostCandidate::orphaned_host_count() <= orphaned_before);
        std::filesystem::remove(source_journal_path, remove_error);
        std::filesystem::remove(target_journal_path, remove_error);
    }

    TEST_CASE("real SimulationKernel ECS truth round trips and rolls back") {
        SimulationKernel source;
        SimulationKernel target;
        source.reset(123);
        target.reset(456);
        const auto source_lead = source.spawn_unit(Side::Blue, "Aircraft", 100.0, 200.0, 3000.0,
                                                   45.0, 0.0, 0.0, 150.0, 0.0, 0.0);
        const auto source_target = source.spawn_unit(Side::Red, "Aircraft", 5100.0, 200.0, 3000.0,
                                                     225.0, 0.0, 0.0, -150.0, 0.0, 0.0);
        REQUIRE(source_lead.is_valid());
        REQUIRE(source_target.is_valid());
        {
            auto lease = source.acquire_world_lease();
            Jammer jammer{};
            jammer.is_active = true;
            jammer.power_watts = 1000.0;
            jammer.bandwidth_mhz = 2000.0;
            jammer.type = JammingType::DeceptionDRFM;
            jammer.effective_angle = 60.0;
            jammer.transmit_start_time_s = 0.0;
            jammer.max_continuous_transmit_s = 30.0;
            jammer.cooldown_s = 4.0;
            lease.world()
                .entity(source_lead.id())
                .set<Jammer>(jammer)
                .set<InstrumentState>(InstrumentState{});
        }
        REQUIRE(source.run_exact_stage_direct("EW_Jammer_Control"));
        Detection detection{};
        detection.target_id = source_target.id();
        detection.range = 5000.0;
        detection.local_sensor_hit = true;
        source.set_contact_list(source_lead.id(), {detection});
        {
            auto lease = source.acquire_world_lease();
            SystemTrack track{};
            track.track_id = 6101;
            track.entity_id = source_target.id();
            lease.world().entity(source_lead.id()).set<SystemTrack>(track);
        }
        MissionCommand command{};
        command.active = true;
        command.assigned_target_id = source_target.id();
        command.assigned_target_track_id = 88001;
        command.engagement_authority_holder_id = source_lead.id();
        source.set_command_link(source_lead.id(), 0.0, 0.0);
        source.set_mission_command(source_lead.id(), command);
        TaskOrder task_order{};
        task_order.active = true;
        task_order.issuer_id = source_lead.id();
        task_order.assignee_id = source_target.id();
        task_order.lead_aircraft_id = source_target.id();
        source.set_task_order(source_lead.id(), task_order);
        LeaderIntent intent{};
        intent.active = true;
        intent.tactical_unit_id = source_lead.id();
        intent.assigned_target_id = source_target.id();
        intent.assigned_target_track_id = 88002;
        source.set_leader_intent(source_lead.id(), intent);
        PilotReport report{};
        report.active = true;
        report.sender_id = source_lead.id();
        report.entity_ref = source_target.id();
        report.element_id = source_lead.id();
        source.set_pilot_report(source_lead.id(), report);
        {
            auto lease = source.acquire_world_lease();
            auto status_message = make_action_command();
            status_message.send_msg = true;
            status_message.msg_type = static_cast<int>(CommMsgType::STATUS_FUEL);
            status_message.msg_arg = 99;
            lease.world().entity(source_lead.id()).set<ActionCommand>(status_message);
            auto target_message = make_action_command();
            target_message.send_msg = true;
            target_message.msg_type = static_cast<int>(CommMsgType::ReportContact);
            target_message.msg_arg = source_lead.id();
            lease.world().entity(source_target.id()).set<ActionCommand>(target_message);
        }

        // Consume target-local ids so a correct transfer cannot accidentally pass
        // by retaining source Flecs ids.
        {
            auto lease = target.acquire_world_lease();
            REQUIRE(lease.world().entity().is_valid());
            REQUIRE(lease.world().entity().is_valid());
            REQUIRE(lease.world().entity().is_valid());
        }

        const auto journal_path = std::filesystem::temp_directory_path() /
                                  "echelon_forge_p4b_simulation_owner_reject_test.wal";
        std::error_code remove_error;
        std::filesystem::remove(journal_path, remove_error);
        auto registry = integration::SimulationKernelStateOwnerBridge::create_registry({
            .kernel = &source,
            .journal =
                std::make_shared<host::RuntimeStateTransferFileJournal>(journal_path.string()),
            .transaction_namespace = "source-reject",
        });
        REQUIRE(registry != nullptr);
        const auto profile = host::runtime_state_transfer_profile_from_decoder_matrix(
            "simulation-kernel-reject.v2", 1, source.resolved_composition_sha256(),
            source.resolved_composition_sha256());
        const std::string source_world =
            integration::SimulationKernelStateOwnerBridge::serialize_world(source);
        const std::string target_before =
            integration::SimulationKernelStateOwnerBridge::serialize_world(target);
        const std::vector<std::uint8_t> source_bytes(source_world.begin(), source_world.end());
        const std::vector<std::uint8_t> target_before_bytes(target_before.begin(),
                                                            target_before.end());
        auto unknown_document = nlohmann::json::parse(source_world);
        unknown_document["unknown_truth"] = true;
        const auto unknown_json = unknown_document.dump();
        const std::vector<std::uint8_t> unknown_payload(unknown_json.begin(), unknown_json.end());
        CHECK_FALSE(
            integration::SimulationKernelStateOwnerBridge::restore_world(target, unknown_payload));
        CHECK(integration::SimulationKernelStateOwnerBridge::serialize_world(target) ==
              target_before);
        const std::vector<std::uint8_t> malformed_payload{'{', 'n', 'o', 't', '-',
                                                          'j', 's', 'o', 'n'};
        CHECK_FALSE(integration::SimulationKernelStateOwnerBridge::restore_world(
            target, malformed_payload));
        CHECK(integration::SimulationKernelStateOwnerBridge::serialize_world(target) ==
              target_before);
        REQUIRE(integration::SimulationKernelStateOwnerBridge::restore_world(target, source_bytes));
        CHECK(integration::SimulationKernelStateOwnerBridge::serialize_world(target) ==
              source_world);
        std::uint64_t target_lead_id = 0;
        std::uint64_t target_target_id = 0;
        {
            auto lease = target.acquire_world_lease();
            const auto target_lead =
                lease.world().lookup(("p4b-simobject-" + std::to_string(source_lead.id())).c_str());
            const auto target_target = lease.world().lookup(
                ("p4b-simobject-" + std::to_string(source_target.id())).c_str());
            REQUIRE(target_lead.is_valid());
            REQUIRE(target_target.is_valid());
            target_lead_id = target_lead.id();
            target_target_id = target_target.id();
            const auto *restored_track = target_lead.get<SystemTrack>();
            REQUIRE(restored_track != nullptr);
            CHECK(restored_track->track_id == 6101);
            CHECK(restored_track->entity_id == target_target.id());
            const auto *restored_jammer = target_lead.get<Jammer>();
            REQUIRE(restored_jammer != nullptr);
            CHECK(restored_jammer->is_active);
            CHECK(restored_jammer->type == JammingType::DeceptionDRFM);
            CHECK(restored_jammer->max_continuous_transmit_s == 30.0);
            CHECK(restored_jammer->cooldown_s == 4.0);
            const auto *restored_instrument = target_lead.get<InstrumentState>();
            REQUIRE(restored_instrument != nullptr);
            CHECK(restored_instrument->jammer_transmitting);
            CHECK(restored_instrument->jammer_mode == static_cast<int>(JammingType::DeceptionDRFM));
            CHECK(restored_instrument->jammer_transmit_start_time_s == doctest::Approx(0.0));
            CHECK(restored_instrument->jammer_budget_enabled);
            CHECK(restored_instrument->jammer_transmit_remaining_s == doctest::Approx(30.0));
            CHECK(restored_instrument->jammer_snapshot_time_s == doctest::Approx(0.0));
        }
        CHECK(target_lead_id != source_lead.id());
        CHECK(target_target_id != source_target.id());
        const auto restored_detections = target.get_detections(target_lead_id);
        REQUIRE(restored_detections.size() == 1);
        CHECK(restored_detections.front().target_id == target_target_id);
        const auto restored_command = target.get_mission_command(target_lead_id);
        CHECK(restored_command.assigned_target_id == target_target_id);
        CHECK(restored_command.assigned_target_track_id == 88001);
        CHECK(restored_command.engagement_authority_holder_id == target_lead_id);
        const auto restored_order = target.get_task_order(target_lead_id);
        CHECK(restored_order.issuer_id == target_lead_id);
        CHECK(restored_order.assignee_id == target_target_id);
        CHECK(restored_order.lead_aircraft_id == target_target_id);
        const auto restored_intent = target.get_leader_intent(target_lead_id);
        CHECK(restored_intent.tactical_unit_id == target_lead_id);
        CHECK(restored_intent.assigned_target_id == target_target_id);
        CHECK(restored_intent.assigned_target_track_id == 88002);
        {
            auto lease = target.acquire_world_lease();
            const auto *status_message = lease.world().entity(target_lead_id).get<ActionCommand>();
            REQUIRE(status_message != nullptr);
            CHECK(status_message->msg_arg == 99);
            const auto *target_message =
                lease.world().entity(target_target_id).get<ActionCommand>();
            REQUIRE(target_message != nullptr);
            CHECK(target_message->msg_arg == target_lead_id);
        }
        const auto restored_report = target.get_pilot_report(target_lead_id);
        CHECK(restored_report.sender_id == target_lead_id);
        CHECK(restored_report.entity_ref == target_target_id);
        CHECK(restored_report.element_id == target_lead_id);
        REQUIRE(integration::SimulationKernelStateOwnerBridge::restore_world(target,
                                                                             target_before_bytes));
        CHECK(integration::SimulationKernelStateOwnerBridge::serialize_world(target) ==
              target_before);
        std::filesystem::remove(journal_path, remove_error);
    }

    TEST_CASE("real ECS owner imports N-1 through its durable transaction") {
        SimulationKernel source;
        SimulationKernel target;
        source.reset(123);
        target.reset(456);
        REQUIRE(source
                    .spawn_unit(Side::Blue, "Aircraft", 100.0, 200.0, 3000.0, 45.0, 0.0, 0.0, 150.0,
                                0.0, 0.0)
                    .is_valid());
        REQUIRE(target
                    .spawn_unit(Side::Red, "Aircraft", -100.0, -200.0, 5000.0, 180.0, 0.0, 0.0,
                                220.0, 0.0, 0.0)
                    .is_valid());

        const auto source_path =
            std::filesystem::temp_directory_path() / "echelon_forge_p4b_ecs_source_owner.wal";
        const auto target_path =
            std::filesystem::temp_directory_path() / "echelon_forge_p4b_ecs_target_owner.wal";
        std::error_code remove_error;
        std::filesystem::remove(source_path, remove_error);
        std::filesystem::remove(target_path, remove_error);
        auto source_registry_base = integration::SimulationKernelStateOwnerBridge::create_registry({
            .kernel = &source,
            .journal =
                std::make_shared<host::RuntimeStateTransferFileJournal>(source_path.string()),
            .transaction_namespace = "ecs-source",
        });
        auto target_registry_base = integration::SimulationKernelStateOwnerBridge::create_registry({
            .kernel = &target,
            .journal =
                std::make_shared<host::RuntimeStateTransferFileJournal>(target_path.string()),
            .transaction_namespace = "ecs-target",
        });
        auto source_registry =
            std::dynamic_pointer_cast<host::RuntimeStateOwnerAdapterRegistry>(source_registry_base);
        auto target_registry =
            std::dynamic_pointer_cast<host::RuntimeStateOwnerAdapterRegistry>(target_registry_base);
        REQUIRE(source_registry != nullptr);
        REQUIRE(target_registry != nullptr);
        const auto *source_owner =
            source_registry->registration(host::RuntimeStateCategory::EcsComponentTruth);
        const auto *target_owner =
            target_registry->registration(host::RuntimeStateCategory::EcsComponentTruth);
        REQUIRE(source_owner != nullptr);
        REQUIRE(target_owner != nullptr);

        const auto barrier = integration_barrier();
        const std::string plan_sha256 = source.resolved_composition_sha256();
        const auto profile = host::runtime_state_transfer_profile_from_decoder_matrix(
            "simulation-kernel-ecs-n-minus-one.v2", 1, plan_sha256, plan_sha256);
        auto exported = source_owner->export_state(profile, integration_slot(),
                                                   integration_export_context(barrier));
        // A generation-5 producer wrote no identity singleton.
        auto previous_document = nlohmann::json::parse(exported.artifact.payload);
        REQUIRE(previous_document.erase("identity") == 1);
        const auto previous_text = previous_document.dump();
        auto previous_artifact = exported.artifact;
        previous_artifact.schema_generation = host::kRuntimeStateTransferPreviousGeneration;
        previous_artifact.payload = {previous_text.begin(), previous_text.end()};
        previous_artifact.payload_sha256 =
            host::runtime_state_payload_sha256(previous_artifact.payload);
        auto previous_entry = exported.census_entry;
        previous_entry.schema_generation = host::kRuntimeStateTransferPreviousGeneration;
        previous_entry.state_content_sha256 = previous_artifact.payload_sha256;
        previous_entry.canonical_payload = host::runtime_state_canonical_payload(previous_entry);
        previous_entry.canonical_payload_sha256 =
            host::runtime_state_payload_sha256(previous_entry.canonical_payload);
        // The importing owner migrates, so the derived identity keeps the target's seed.
        const auto migrated = target_owner->migrate_previous(previous_artifact);
        auto migrated_document = nlohmann::json::parse(migrated.payload);
        const auto migrated_identity = migrated_document.at("identity");
        CHECK(migrated_identity.at("episode_seed") == 456);
        CHECK(migrated_identity.at("next_serial") ==
              nlohmann::json::parse(integration::SimulationKernelStateOwnerBridge::serialize_world(
                  source))["identity"]["next_serial"]);
        migrated_document.erase("identity");
        REQUIRE(migrated_document == previous_document);

        const std::string target_before =
            integration::SimulationKernelStateOwnerBridge::serialize_world(target);
        auto aborted =
            target_owner->import_state(profile, integration_slot(), previous_entry,
                                       previous_artifact, migrated, {.high = 416, .low = 417});
        REQUIRE(aborted.transaction != nullptr);
        const auto aborted_status = aborted.transaction->abort_with_deadline(20, 100);
        CHECK(aborted_status.phase == host::RuntimeStateOwnerImportTransactionPhase::Aborted);
        CHECK(aborted_status.durable);
        CHECK(integration::SimulationKernelStateOwnerBridge::serialize_world(target) ==
              target_before);

        const RuntimeIdentity128 candidate_identity{.high = 418, .low = 419};
        auto imported = target_owner->import_state(profile, integration_slot(), previous_entry,
                                                   previous_artifact, migrated, candidate_identity);
        REQUIRE(imported.transaction != nullptr);
        CHECK(imported.transaction->status().phase ==
              host::RuntimeStateOwnerImportTransactionPhase::Prepared);
        const auto committed = imported.transaction->commit_with_deadline(20, 100);
        CHECK(committed.phase == host::RuntimeStateOwnerImportTransactionPhase::Committed);
        CHECK(committed.durable);
        // Entities match the source; the identity is the migrated one above.
        auto committed_document = nlohmann::json::parse(
            integration::SimulationKernelStateOwnerBridge::serialize_world(target));
        CHECK(committed_document.at("identity") == migrated_identity);
        committed_document.erase("identity");
        CHECK(committed_document == previous_document);

        auto reopened = target_owner->import_state(profile, integration_slot(), previous_entry,
                                                   previous_artifact, migrated, candidate_identity);
        REQUIRE(reopened.transaction != nullptr);
        CHECK(reopened.transaction->status().phase ==
              host::RuntimeStateOwnerImportTransactionPhase::Committed);
        CHECK(reopened.transaction->status().durable);

        aborted.transaction.reset();
        imported.transaction.reset();
        reopened.transaction.reset();
        source_registry_base.reset();
        target_registry_base.reset();
        source_registry.reset();
        target_registry.reset();
        std::filesystem::remove(source_path, remove_error);
        std::filesystem::remove(target_path, remove_error);
    }

    TEST_CASE("expired generation-2 ship producer is refused before mutation") {
        using Bridge = integration::SimulationKernelStateOwnerBridge;
        using json = nlohmann::json;
        // Audited pre-#117 producer: main@cedfa01c35cb9b9c0b03f2ee9b3f211c893cd8a5,
        // runtime_state_transfer_candidate.h: kRuntimeStateTransferContractGeneration = 2.
        // Freeze the producer's wire generation independently of the target reader.
        constexpr std::uint32_t kPreNavalS1ProducerGeneration = 2;
        CHECK(kPreNavalS1ProducerGeneration < host::kRuntimeStateTransferPreviousGeneration);
        double economic_speed = 10.29;
        double turn_rate = 2.4;
        bool retained_yaw = false;
        SUBCASE("economic speed defines the old turn-rate reference") {}
        SUBCASE("absent economic speed falls back to maximum speed") {
            economic_speed = 0.0;
        }
        SUBCASE("zero turn rate preserves no steering authority") {
            turn_rate = 0.0;
        }
        SUBCASE("an existing angular state is retained") {
            retained_yaw = true;
        }

        SimulationKernel source;
        SimulationKernel target;
        source.reset(123);
        target.reset(456);
        const auto ship = source.spawn_unit(Side::Blue, "Ship", 100, 200, 0, 0, 0, 0, 0, 8, 0);
        REQUIRE(ship.is_valid());
        {
            auto lease = source.acquire_world_lease();
            ShipPlatform platform{};
            platform.length_m = 153.8;
            platform.max_speed_mps = 15.43;
            platform.economical_speed_mps = economic_speed;
            platform.max_accel_mps2 = 0.3646;
            platform.max_decel_mps2 = 0.1436;
            NavalCommandIntent order{};
            order.active = true;
            order.cmd_heading_deg = 90.0;
            order.cmd_speed_mps = 8.0;
            lease.world()
                .entity(ship.id())
                .set_name("LegacyShip")
                .set<ShipPlatform>(platform)
                .set<AngularVelocity>({0.01, 0.02, 0.03})
                .set<NavalCommandIntent>(order);
        }
        const auto source_path = std::filesystem::temp_directory_path() / "ef_s1_ship_source.wal";
        const auto target_path = std::filesystem::temp_directory_path() / "ef_s1_ship_target.wal";
        std::error_code remove_error;
        std::filesystem::remove(source_path, remove_error);
        std::filesystem::remove(target_path, remove_error);
        auto source_registry = Bridge::create_registry({
            .kernel = &source,
            .journal =
                std::make_shared<host::RuntimeStateTransferFileJournal>(source_path.string()),
            .transaction_namespace = "s1-ship-source",
        });
        auto target_registry = Bridge::create_registry({
            .kernel = &target,
            .journal =
                std::make_shared<host::RuntimeStateTransferFileJournal>(target_path.string()),
            .transaction_namespace = "s1-ship-target",
        });
        const auto plan = source.resolved_composition_sha256();
        const auto profile = host::runtime_state_transfer_profile_from_decoder_matrix(
            "s1-ship-n-minus-one.v2", 1, plan, plan);
        auto exported = source_registry->export_source(
            profile, integration_slot(), integration_export_context(integration_barrier()));
        REQUIRE(exported.status);
        auto artifact =
            std::find_if(exported.artifacts.begin(), exported.artifacts.end(), [](const auto &row) {
                return row.category == host::RuntimeStateCategory::EcsComponentTruth;
            });
        REQUIRE(artifact != exported.artifacts.end());
        auto previous = json::parse(artifact->payload);
        REQUIRE(previous["results"].size() == 1);
        // The generation-2 producer wrote no identity singleton.
        REQUIRE(previous.erase("identity") == 1);
        auto &components = previous["results"][0]["components"];
        auto &platform = components["ShipPlatform"];
        // Exact pre-#117 reflected shape: 22 hull fields and no ship yaw state.
        REQUIRE(platform.erase("steady_turning_diameter_m") == 1);
        REQUIRE(platform.erase("nomoto_time_constant") == 1);
        REQUIRE(platform.erase("steady_turn_speed_ratio") == 1);
        platform["max_turn_rate_deg_s"] = turn_rate;
        platform["low_speed_turn_factor"] = 0.25;
        REQUIRE(platform.size() == 22);
        if (!retained_yaw) REQUIRE(components.erase("AngularVelocity") == 1);
        const auto previous_text = previous.dump();
        artifact->payload = {previous_text.begin(), previous_text.end()};
        artifact->payload_sha256 = host::runtime_state_payload_sha256(artifact->payload);
        auto entry = std::find_if(
            exported.census.entries.begin(), exported.census.entries.end(), [](const auto &row) {
                return row.category == host::RuntimeStateCategory::EcsComponentTruth;
            });
        REQUIRE(entry != exported.census.entries.end());
        entry->state_content_sha256 = artifact->payload_sha256;
        const auto legacy_ecs_payload = artifact->payload;
        // A real old producer stamps the whole census and every owner it had
        // with 2, not just the changed ECS row. Unchanged owners still need
        // reader promotion.
        restamp_as_producer(exported, kPreNavalS1ProducerGeneration);

        const auto before = Bridge::serialize_world(target);
        // The N reader remains strict. Only explicit N-1 admission may translate it.
        CHECK_FALSE(Bridge::restore_world(target, legacy_ecs_payload));
        CHECK(Bridge::serialize_world(target) == before);
        auto expired = exported;
        expired.census.contract_generation = kPreNavalS1ProducerGeneration - 1;
        const auto refused =
            target_registry->import_and_observe(profile, expired, {.high = 478, .low = 479});
        CHECK_FALSE(refused.status);
        CHECK(refused.transaction == nullptr);
        CHECK(Bridge::serialize_world(target) == before);
        const auto old_producer =
            target_registry->import_and_observe(profile, exported, {.high = 480, .low = 481});
        CHECK_FALSE(old_producer.status);
        CHECK(old_producer.transaction == nullptr);
        CHECK(Bridge::serialize_world(target) == before);
        source_registry.reset();
        target_registry.reset();
        std::filesystem::remove(source_path, remove_error);
        std::filesystem::remove(target_path, remove_error);
    }

    TEST_CASE("N-1 ship migration rejects mixed or malformed legacy fields before mutation") {
        using Bridge = integration::SimulationKernelStateOwnerBridge;
        using json = nlohmann::json;
        SimulationKernel kernel;
        kernel.reset(123);
        REQUIRE(kernel.spawn_unit(Side::Blue, "Ship", 100, 200, 0, 0, 0, 0, 0, 8, 0).is_valid());
        const auto before = Bridge::serialize_world(kernel);
        auto previous = json::parse(before);
        // N-1 producers wrote no identity singleton.
        REQUIRE(previous.erase("identity") == 1);
        auto &platform = previous["results"][0]["components"]["ShipPlatform"];
        // A malformed N-1 wire fixture must not be repaired into accepted truth.
        platform = {{"max_turn_rate_deg_s", 2.4},
                    {"low_speed_turn_factor", 0.25},
                    {"economical_speed_mps", 10.29},
                    {"max_speed_mps", 15.43}};
        bool unknown_field = false;
        bool wrong_generation = false;
        SUBCASE("mixed legacy and current hull") {
            platform["steady_turning_diameter_m"] = 491.0;
        }
        SUBCASE("incomplete legacy hull") {
            platform.erase("low_speed_turn_factor");
        }
        SUBCASE("non-numeric retired field") {
            platform["low_speed_turn_factor"] = "0.25";
        }
        SUBCASE("negative rate") {
            platform["max_turn_rate_deg_s"] = -2.4;
        }
        SUBCASE("overflowing circle") {
            platform["max_turn_rate_deg_s"] = 1e-310;
        }
        SUBCASE("unknown fields still reach the strict decoder") {
            unknown_field = true;
            platform["unknown_truth"] = 1.0;
        }
        SUBCASE("N payload cannot request the N-1 migration") {
            wrong_generation = true;
        }
        const auto journal_path = std::filesystem::temp_directory_path() / "ef_s1_ship_invalid.wal";
        std::error_code remove_error;
        std::filesystem::remove(journal_path, remove_error);
        auto registry_base = Bridge::create_registry({
            .kernel = &kernel,
            .journal =
                std::make_shared<host::RuntimeStateTransferFileJournal>(journal_path.string()),
            .transaction_namespace = "s1-ship-invalid",
        });
        auto registry =
            std::dynamic_pointer_cast<host::RuntimeStateOwnerAdapterRegistry>(registry_base);
        REQUIRE(registry != nullptr);
        const auto *owner = registry->registration(host::RuntimeStateCategory::EcsComponentTruth);
        REQUIRE(owner != nullptr);
        const auto previous_text = previous.dump();
        host::RuntimeStateOwnerArtifact artifact{
            .category = host::RuntimeStateCategory::EcsComponentTruth,
            .schema_id = owner->schema_id,
            .schema_generation = wrong_generation ? host::kRuntimeStateTransferContractGeneration
                                                  : host::kRuntimeStateTransferPreviousGeneration,
            .payload = {previous_text.begin(), previous_text.end()},
        };
        artifact.payload_sha256 = host::runtime_state_payload_sha256(artifact.payload);
        if (unknown_field) {
            const auto migrated = owner->migrate_previous(artifact);
            CHECK_FALSE(Bridge::restore_world(kernel, migrated.payload));
        } else {
            CHECK_THROWS_AS((void)owner->migrate_previous(artifact), std::runtime_error);
        }
        CHECK(Bridge::serialize_world(kernel) == before);
        registry.reset();
        registry_base.reset();
        std::filesystem::remove(journal_path, remove_error);
    }

    TEST_CASE(
        "Flecs JSON numbers preserve signed exponents and reject invalid or oversized tokens") {
        flecs::world world;
        const std::array<std::pair<const char *, double>, 6> values{{
            {"1e+20", 1e20},
            {"-1E-20", -1e-20},
            {"7.88e-308", 7.88e-308},
            {"4.9406564584124654e-324", std::numeric_limits<double>::denorm_min()},
            {"1.7976931348623157e+308", std::numeric_limits<double>::max()},
            {"-0.0", -0.0},
        }};
        for (const auto &[encoded, expected] : values) {
            INFO(encoded);
            double actual = 42.0;
            const char *end =
                ecs_ptr_from_json(world.c_ptr(), ecs_id(ecs_f64_t), &actual, encoded, nullptr);
            REQUIRE(end != nullptr);
            CHECK(*end == '\0');
            CHECK(actual == expected);
            CHECK(std::signbit(actual) == std::signbit(expected));
        }
        for (const auto &encoded :
             std::vector<std::string>{"-", "01", "1.", "1e", "1e+", "1e-", "1e+-2", "1.2.3", "1x",
                                      std::string(300, '1')}) {
            INFO(encoded);
            double actual = 42.0;
            CHECK(ecs_ptr_from_json(world.c_ptr(), ecs_id(ecs_f64_t), &actual, encoded.c_str(),
                                    nullptr) == nullptr);
            CHECK(actual == 42.0);
        }
    }

    TEST_CASE(
        "ECS owner preserves current additive AeroTuning fields and rejects incomplete truth") {
        using Bridge = integration::SimulationKernelStateOwnerBridge;
        using json = nlohmann::json;
        SimulationKernel source;
        SimulationKernel target;
        source.reset(51);
        target.reset(52);
        const auto aircraft =
            source.spawn_unit(Side::Blue, "Aircraft", 0, 0, 3000, 0, 0, 0, 150, 0, 0);
        REQUIRE(aircraft.is_valid());
        AeroTuning tuning;
        tuning.enabled = true;
        tuning.flap_lift_coefficient_per_full_deflection = 0.45;
        SUBCASE("ordinary double survives state transfer") {}
        SUBCASE("small normal double survives state transfer") {
            tuning.flap_lift_coefficient_per_full_deflection = 7.88e-308;
        }
        SUBCASE("smallest subnormal double survives state transfer") {
            tuning.flap_lift_coefficient_per_full_deflection =
                std::numeric_limits<double>::denorm_min();
        }
        SUBCASE("largest finite double survives state transfer") {
            tuning.flap_lift_coefficient_per_full_deflection = std::numeric_limits<double>::max();
        }
        SUBCASE("large integral double survives state transfer") {
            tuning.flap_lift_coefficient_per_full_deflection = 1e20;
        }
        SUBCASE("negative zero survives state transfer") {
            tuning.flap_lift_coefficient_per_full_deflection = -0.0;
        }
        tuning.stores_drag_coefficient_per_drag_index = 0.003;
        tuning.landing_gear_drag_coefficient_per_extension = 0.07;
        tuning.speedbrake_drag_coefficient_per_full_extension = 0.11;
        tuning.flaps_drag_coefficient_per_full_deflection = 0.09;
        {
            auto lease = source.acquire_world_lease();
            lease.world().entity(aircraft.id()).set_name("TuningAircraft").set<AeroTuning>(tuning);
        }
        auto document = json::parse(Bridge::serialize_world(source));
        REQUIRE(document["results"].size() == 1);
        auto &encoded = document["results"][0]["components"]["AeroTuning"];
        const std::array<std::pair<const char *, double AeroTuning::*>, 5> fields{{
            {"flap_lift_coefficient_per_full_deflection",
             &AeroTuning::flap_lift_coefficient_per_full_deflection},
            {"stores_drag_coefficient_per_drag_index",
             &AeroTuning::stores_drag_coefficient_per_drag_index},
            {"landing_gear_drag_coefficient_per_extension",
             &AeroTuning::landing_gear_drag_coefficient_per_extension},
            {"speedbrake_drag_coefficient_per_full_extension",
             &AeroTuning::speedbrake_drag_coefficient_per_full_extension},
            {"flaps_drag_coefficient_per_full_deflection",
             &AeroTuning::flaps_drag_coefficient_per_full_deflection},
        }};
        for (const auto &[name, member] : fields) {
            REQUIRE(encoded.contains(name));
            CHECK(encoded[name].get<double>() == tuning.*member);
            CHECK(std::signbit(encoded[name].get<double>()) == std::signbit(tuning.*member));
        }
        const auto wire = document.dump();
        REQUIRE(Bridge::restore_world(target, {wire.begin(), wire.end()}));
        {
            auto lease = target.acquire_world_lease();
            const auto entity = lease.world().lookup("TuningAircraft");
            REQUIRE(entity.is_valid());
            const auto *restored = entity.get<AeroTuning>();
            REQUIRE(restored != nullptr);
            CHECK(restored->enabled);
            for (const auto &[name, member] : fields) {
                INFO(name);
                CHECK(restored->*member == tuning.*member);
                CHECK(std::signbit(restored->*member) == std::signbit(tuning.*member));
            }
        }
        const auto before = Bridge::serialize_world(target);
        for (const auto &[name, member] : fields) {
            const auto value = encoded[name];
            encoded.erase(name);
            const auto incomplete_wire = document.dump();
            CHECK_FALSE(
                Bridge::restore_world(target, {incomplete_wire.begin(), incomplete_wire.end()}));
            CHECK(Bridge::serialize_world(target) == before);
            encoded[name] = value;
        }
        encoded["unknown_truth"] = 1.0;
        const auto invalid_wire = document.dump();
        CHECK_FALSE(Bridge::restore_world(target, {invalid_wire.begin(), invalid_wire.end()}));
        CHECK(Bridge::serialize_world(target) == before);
    }

    TEST_CASE("sonar scan outcomes survive inline and mounted state transfer") {
        using Bridge = integration::SimulationKernelStateOwnerBridge;
        using json = nlohmann::json;
        SimulationKernel source;
        SimulationKernel target;
        SimulationKernel legacy_target;
        source.reset(51);
        target.reset(52);
        legacy_target.reset(53);
        const auto aircraft =
            source.spawn_unit(Side::Blue, "Aircraft", 0, 0, 3000, 0, 0, 0, 150, 0, 0);
        REQUIRE(aircraft.is_valid());
        Sonar inline_sonar{};
        inline_sonar.mode = static_cast<int>(SonarMode::Active);
        inline_sonar.last_scan_status = static_cast<int>(AcousticScanStatus::UnsupportedMode);
        inline_sonar.last_scan_time_s = 4.5;
        Sonar mounted_sonar{};
        mounted_sonar.last_scan_status = static_cast<int>(AcousticScanStatus::Completed);
        mounted_sonar.last_scan_time_s = 5.0;
        {
            auto lease = source.acquire_world_lease();
            lease.world()
                .entity(aircraft.id())
                .set_name("SonarStateUnit")
                .set(inline_sonar)
                .set<MountedSonars>({{{mounted_sonar, "PassiveMount"}}});
        }
        auto document = json::parse(Bridge::serialize_world(source));
        auto &components = document["results"][0]["components"];
        CHECK(components["Sonar"]["last_scan_status"] == inline_sonar.last_scan_status);
        CHECK(components["MountedSonars"]["mounts"][0]["sonar"]["last_scan_status"] ==
              mounted_sonar.last_scan_status);
        const auto wire = document.dump();
        REQUIRE(Bridge::restore_world(target, {wire.begin(), wire.end()}));
        {
            auto lease = target.acquire_world_lease();
            const auto entity = lease.world().lookup("SonarStateUnit");
            REQUIRE(entity.is_valid());
            REQUIRE(entity.get<Sonar>() != nullptr);
            REQUIRE(entity.get<MountedSonars>() != nullptr);
            CHECK(entity.get<Sonar>()->last_scan_status == inline_sonar.last_scan_status);
            CHECK(entity.get<Sonar>()->last_scan_time_s == inline_sonar.last_scan_time_s);
            const auto &mounted = entity.get<MountedSonars>()->mounts;
            REQUIRE(mounted.size() == 1);
            CHECK(mounted.front().sonar.last_scan_status == mounted_sonar.last_scan_status);
            CHECK(mounted.front().sonar.last_scan_time_s == mounted_sonar.last_scan_time_s);
        }
        // Historical attempts did not encode whether their provider completed.
        // Preserve the attempt time, but never invent a successful scan outcome.
        components["Sonar"].erase("last_scan_status");
        components["MountedSonars"]["mounts"][0]["sonar"].erase("last_scan_status");
        const auto legacy_wire = document.dump();
        REQUIRE(Bridge::restore_world(legacy_target, {legacy_wire.begin(), legacy_wire.end()}));
        auto lease = legacy_target.acquire_world_lease();
        const auto entity = lease.world().lookup("SonarStateUnit");
        REQUIRE(entity.is_valid());
        CHECK(entity.get<Sonar>()->last_scan_status ==
              static_cast<int>(AcousticScanStatus::NotScanned));
        CHECK(entity.get<MountedSonars>()->mounts.front().sonar.last_scan_status ==
              static_cast<int>(AcousticScanStatus::NotScanned));
    }

    TEST_CASE("ComponentDamageState codec preserves topology and migrates v2 default") {
        using Bridge = integration::SimulationKernelStateOwnerBridge;
        using json = nlohmann::json;
        SimulationKernel source;
        SimulationKernel target;
        SimulationKernel legacy_target;
        source.reset(51);
        target.reset(52);
        legacy_target.reset(53);
        const auto aircraft =
            source.spawn_unit(Side::Blue, "Aircraft", 0, 0, 3000, 0, 0, 0, 150, 0, 0);
        REQUIRE(aircraft.is_valid());
        {
            auto lease = source.acquire_world_lease();
            ComponentDamageState damage;
            damage.structural_topology_profile = std::string(kTgP7SplitSurfaceTopologyProfile);
            lease.world().entity(aircraft.id()).set_name("TopologyAircraft").set(damage);
        }

        auto document = json::parse(Bridge::serialize_world(source));
        auto &encoded = document["results"][0]["components"]["ComponentDamageState"];
        REQUIRE(encoded["schema"] == "component-damage-state.v3");
        CHECK(encoded["structural_topology_profile"].get<std::string>() ==
              kTgP7SplitSurfaceTopologyProfile);
        const auto wire = document.dump();
        REQUIRE(Bridge::restore_world(target, {wire.begin(), wire.end()}));
        {
            auto lease = target.acquire_world_lease();
            const auto entity = lease.world().lookup("TopologyAircraft");
            REQUIRE(entity.is_valid());
            REQUIRE(entity.get<ComponentDamageState>() != nullptr);
            CHECK(entity.get<ComponentDamageState>()->structural_topology_profile ==
                  kTgP7SplitSurfaceTopologyProfile);
        }

        auto legacy_document = document;
        auto &legacy_encoded = legacy_document["results"][0]["components"]["ComponentDamageState"];
        legacy_encoded["schema"] = "component-damage-state.v2";
        legacy_encoded.erase("structural_topology_profile");
        const auto legacy_wire = legacy_document.dump();
        REQUIRE(Bridge::restore_world(legacy_target, {legacy_wire.begin(), legacy_wire.end()}));
        auto lease = legacy_target.acquire_world_lease();
        const auto entity = lease.world().lookup("TopologyAircraft");
        REQUIRE(entity.is_valid());
        REQUIRE(entity.get<ComponentDamageState>() != nullptr);
        CHECK(entity.get<ComponentDamageState>()->structural_topology_profile ==
              kDefaultStructuralTopologyProfile);
    }

    TEST_CASE("generation-5 ECS bytes import identity, commit and recover after journal reopen") {
        using Bridge = integration::SimulationKernelStateOwnerBridge;
        using json = nlohmann::json;
        // The audited generation-5 producer wrote no StableIdentityState. Stance was
        // already present, so stripping it also checks the older normalizer still holds.
        constexpr std::uint32_t producer_generation = 5;
        REQUIRE(host::kRuntimeStateTransferPreviousGeneration == producer_generation);
        SimulationKernel source;
        SimulationKernel target;
        source.reset(51);
        target.reset(52);
        const auto aircraft =
            source.spawn_unit(Side::Blue, "Aircraft", 0, 0, 3000, 0, 0, 0, 150, 0, 0);
        REQUIRE(aircraft.is_valid());
        {
            auto lease = source.acquire_world_lease();
            AeroTuning tuning;
            tuning.enabled = true;
            tuning.cd0_clean = 0.031;
            lease.world()
                .entity(aircraft.id())
                .set_name("LegacyTuningAircraft")
                .set<AeroTuning>(tuning)
                .set<MissionCommandGround>({.ground_task_mode = GroundTaskMode::OccupyStatic,
                                            .objective_area_id = 4242,
                                            .objective_node_id = 7777,
                                            .tactical_cadence_hz = 0.125});
        }
        const auto source_path =
            std::filesystem::temp_directory_path() / "ef_identity_v5_source.wal";
        const auto target_path =
            std::filesystem::temp_directory_path() / "ef_identity_v5_target.wal";
        std::error_code remove_error;
        std::filesystem::remove(source_path, remove_error);
        std::filesystem::remove(target_path, remove_error);
        auto source_registry = Bridge::create_registry({
            .kernel = &source,
            .journal =
                std::make_shared<host::RuntimeStateTransferFileJournal>(source_path.string()),
            .transaction_namespace = "identity-v5-source",
        });
        const auto caches_applied = std::make_shared<bool>(false);
        const auto make_target_registry = [&] {
            return Bridge::create_registry({
                .kernel = &target,
                .journal =
                    std::make_shared<host::RuntimeStateTransferFileJournal>(target_path.string()),
                .transaction_namespace = "identity-v5-target",
                .rederive_python_caches =
                    [caches_applied] {
                        *caches_applied = true;
                        return true;
                    },
                .snapshot_python_caches =
                    [caches_applied] {
                        return std::vector<std::uint8_t>{*caches_applied ? 1U : 0U};
                    },
                .rollback_python_caches =
                    [caches_applied](const auto &before) {
                        if (before.size() != 1) return false;
                        *caches_applied = before.front() != 0;
                        return true;
                    },
                .recover_python_caches =
                    [caches_applied](const auto &) {
                        return *caches_applied
                                   ? host::RuntimeStateOwnerImportTransactionPhase::Committed
                                   : host::RuntimeStateOwnerImportTransactionPhase::Aborted;
                    },
            });
        };
        auto target_registry = make_target_registry();
        REQUIRE(source_registry != nullptr);
        REQUIRE(target_registry != nullptr);
        const auto plan = source.resolved_composition_sha256();
        const auto profile = host::runtime_state_transfer_profile_from_decoder_matrix(
            "identity-v5-recovery.v1", 1, plan, plan);
        auto exported = source_registry->export_source(
            profile, integration_slot(), integration_export_context(integration_barrier()));
        REQUIRE(exported.status);
        auto artifact =
            std::find_if(exported.artifacts.begin(), exported.artifacts.end(), [](const auto &row) {
                return row.category == host::RuntimeStateCategory::EcsComponentTruth;
            });
        REQUIRE(artifact != exported.artifacts.end());
        auto document = json::parse(artifact->payload);
        auto &components = document["results"][0]["components"];
        auto &ground = components["MissionCommandGround"];
        REQUIRE(ground.erase("stance") == 1);
        REQUIRE(ground.size() == 5);
        if (components.contains("MissionCommand"))
            REQUIRE(components["MissionCommand"]["ground"].erase("stance") == 1);
        REQUIRE(components["AeroTuning"].size() == 50);
        const std::uint64_t source_next_serial = document["identity"]["next_serial"];
        REQUIRE(document.erase("identity") == 1);
        const auto legacy_text = document.dump();
        artifact->payload = {legacy_text.begin(), legacy_text.end()};
        artifact->payload_sha256 = host::runtime_state_payload_sha256(artifact->payload);
        auto entry = std::find_if(
            exported.census.entries.begin(), exported.census.entries.end(), [](const auto &row) {
                return row.category == host::RuntimeStateCategory::EcsComponentTruth;
            });
        REQUIRE(entry != exported.census.entries.end());
        entry->state_content_sha256 = artifact->payload_sha256;
        restamp_as_producer(exported, producer_generation);
        REQUIRE(exported.census.entries.size() ==
                host::runtime_state_category_count(producer_generation));
        auto expired = exported;
        expired.census.contract_generation = 4; // N-2 no longer admitted
        const auto before = Bridge::serialize_world(target);
        // A generation-5 producer had no scenario-settings owner; the target
        // keeps its own settings.
        const auto target_settings = Bridge::serialize_scenario_settings(target);
        CHECK_FALSE(target_registry->import_and_observe(profile, expired, {.high = 480, .low = 481})
                        .status);
        CHECK(Bridge::serialize_world(target) == before);
        const RuntimeIdentity128 candidate_identity{.high = 482, .low = 483};
        auto imported = target_registry->import_and_observe(profile, exported, candidate_identity);
        INFO(imported.status.detail);
        REQUIRE(imported.status);
        REQUIRE(imported.transaction != nullptr);
        REQUIRE(imported.observations.size() ==
                host::runtime_state_category_count(producer_generation));
        CHECK(imported.categories_not_carried_by_source ==
              std::vector{host::RuntimeStateCategory::ScenarioSettings});
        for (const auto &observation : imported.observations) {
            CHECK(observation.source_schema_generation == producer_generation);
            CHECK(observation.schema_generation == host::kRuntimeStateTransferContractGeneration);
        }
        const auto committed = imported.transaction->commit_with_deadline(20, 100);
        REQUIRE(committed.phase == host::RuntimeStateOwnerImportTransactionPhase::Committed);
        REQUIRE(committed.durable);
        CHECK(Bridge::serialize_scenario_settings(target) == target_settings);
        const auto restored = json::parse(Bridge::serialize_world(target));
        auto source_document = json::parse(Bridge::serialize_world(source));
        CHECK(restored["results"] == source_document["results"]);
        CHECK(restored["identity"]["next_serial"] == source_next_serial);
        CHECK(restored["identity"]["episode_seed"] == 52);
        const auto &tuning = restored["results"][0]["components"]["AeroTuning"];
        CHECK(tuning["flap_lift_coefficient_per_full_deflection"] == 0.35);
        CHECK(tuning["stores_drag_coefficient_per_drag_index"] == 0.001);
        CHECK(tuning["landing_gear_drag_coefficient_per_extension"] == 0.04);
        CHECK(tuning["speedbrake_drag_coefficient_per_full_extension"] == 0.08);
        CHECK(tuning["flaps_drag_coefficient_per_full_deflection"] == 0.02);
        CHECK(tuning["cd0_clean"] == 0.031);
        CHECK(restored["results"][0]["components"]["MissionCommandGround"]["stance"] == 0);
        CHECK(restored["results"][0]["components"]["MissionCommandGround"]["objective_area_id"] ==
              4242);

        imported.transaction.reset();
        target_registry.reset();
        target_registry = make_target_registry();
        auto reopened = target_registry->import_and_observe(profile, exported, candidate_identity);
        INFO(reopened.status.detail);
        REQUIRE(reopened.status);
        REQUIRE(reopened.transaction != nullptr);
        const auto recovered = reopened.transaction->recover_with_deadline(21, 100);
        CHECK(recovered.phase == host::RuntimeStateOwnerImportTransactionPhase::Committed);
        CHECK(recovered.durable);
        CHECK(json::parse(Bridge::serialize_world(target))["results"] ==
              source_document["results"]);
        reopened.transaction.reset();
        source_registry.reset();
        target_registry.reset();
        std::filesystem::remove(source_path, remove_error);
        std::filesystem::remove(target_path, remove_error);
    }

    TEST_CASE("whole world transfer carries the episode identity of a non-default seed") {
        using Bridge = integration::SimulationKernelStateOwnerBridge;
        using json = nlohmann::json;
        SimulationKernel source;
        SimulationKernel target;
        // The review found branches kept the fresh kernel's identity: seed 42
        // and next_serial 1. Use a seed and spawn count that cannot match it.
        source.reset(7);
        target.reset(42);
        for (int index = 0; index < 3; ++index) {
            REQUIRE(
                source
                    .spawn_unit(Side::Blue, "Aircraft", 100.0 * index, 0, 3000, 0, 0, 0, 150, 0, 0)
                    .is_valid());
        }
        source.step();
        const auto source_identity = identity_of(source);
        REQUIRE(source_identity.episode_seed == 7);
        REQUIRE(source_identity.next_serial > 3);

        const auto bytes = Bridge::serialize_world(source);
        REQUIRE(Bridge::restore_world(target, {bytes.begin(), bytes.end()}));
        const auto restored = identity_of(target);
        CHECK(restored.episode_seed == 7);
        CHECK(restored.next_serial == source_identity.next_serial);
        CHECK(Bridge::serialize_world(target) == bytes);

        // The next spawn on each side receives the same, previously unused serial.
        const auto source_next =
            source.spawn_unit(Side::Red, "Aircraft", 0, 900, 3000, 0, 0, 0, 150, 0, 0);
        const auto target_next =
            target.spawn_unit(Side::Red, "Aircraft", 0, 900, 3000, 0, 0, 0, 150, 0, 0);
        REQUIRE(source_next.is_valid());
        REQUIRE(target_next.is_valid());
        {
            auto source_lease = source.acquire_world_lease();
            auto target_lease = target.acquire_world_lease();
            const auto *source_serial =
                source_lease.world().entity(source_next.id()).get<StableEntitySerial>();
            const auto *target_serial =
                target_lease.world().entity(target_next.id()).get<StableEntitySerial>();
            REQUIRE(source_serial != nullptr);
            REQUIRE(target_serial != nullptr);
            CHECK(source_serial->value == target_serial->value);
            CHECK(source_serial->value == source_identity.next_serial);
        }
    }

    TEST_CASE("whole world transfer rejects identity that is missing or behind its serials") {
        using Bridge = integration::SimulationKernelStateOwnerBridge;
        using json = nlohmann::json;
        SimulationKernel source;
        SimulationKernel target;
        source.reset(7);
        target.reset(11);
        REQUIRE(
            source.spawn_unit(Side::Blue, "Aircraft", 0, 0, 3000, 0, 0, 0, 150, 0, 0).is_valid());
        const auto document = json::parse(Bridge::serialize_world(source));
        const auto before = Bridge::serialize_world(target);
        const auto reject = [&](json changed) {
            const auto wire = changed.dump();
            CHECK_FALSE(Bridge::restore_world(target, {wire.begin(), wire.end()}));
            CHECK(Bridge::serialize_world(target) == before);
        };
        auto missing = document;
        missing.erase("identity");
        reject(missing);
        auto behind = document;
        behind["identity"]["next_serial"] = 1; // an existing entity already holds serial 1
        reject(behind);
        auto extra = document;
        extra["identity"]["unknown"] = 0;
        reject(extra);
    }

    TEST_CASE("clock transfer restores double world time and frame count exactly") {
        using Bridge = integration::SimulationKernelStateOwnerBridge;
        SimulationKernel source;
        SimulationKernel target;
        source.reset(7);
        target.reset(7);
        // 1/60 is not exact in float; the review measured drift by step 3 when
        // the restored time went through ecs_frame_begin's float delta.
        source.set_time_step(1.0 / 60.0);
        for (int step = 0; step < 37; ++step) {
            source.step();
        }
        const ecs_world_info_t source_info = world_info_of(source);
        const double source_time = source_info.world_time_total;
        const auto source_frames = source_info.frame_count_total;
        REQUIRE(static_cast<double>(static_cast<float>(source_time)) != source_time);

        const auto clock = Bridge::serialize_clock(source, 37, 38);
        REQUIRE(clock.rfind("clock.v3\n", 0) == 0);
        REQUIRE(Bridge::restore_clock(target, {clock.begin(), clock.end()}));
        const ecs_world_info_t target_info = world_info_of(target);
        CHECK(target_info.world_time_total == source_time);
        CHECK(target_info.frame_count_total == source_frames);
        CHECK(target.get_time_step() == source.get_time_step());
        CHECK(Bridge::serialize_clock(target, 37, 38) == clock);

        // The same step from the same clock lands on the same time.
        source.step();
        target.step();
        CHECK(world_info_of(target).world_time_total == world_info_of(source).world_time_total);
    }

    TEST_CASE("clock reader still accepts N-1 clock.v2 payloads") {
        using Bridge = integration::SimulationKernelStateOwnerBridge;
        SimulationKernel target;
        target.reset(7);
        const std::string legacy = "clock.v2\n0.25\n0.05\n5\n6\n";
        REQUIRE(Bridge::restore_clock(target, {legacy.begin(), legacy.end()}));
        CHECK(world_info_of(target).world_time_total == 0.25);
        CHECK(target.get_time_step() == 0.05);
        const std::string negative_frames = "clock.v3\n0.25\n0.05\n5\n6\n-1\n";
        CHECK_FALSE(
            Bridge::restore_clock(target, {negative_frames.begin(), negative_frames.end()}));
    }

    // Puts every scenario setting off its default, so a branch that keeps a
    // fresh kernel's settings cannot pass by accident.
    void apply_non_default_scenario_settings(SimulationKernel & kernel) {
        kernel.set_wind(3.25, 45.5, 1.75);
        kernel.set_sun_direction(123.0, 12.5);
        kernel.set_maritime_state(4.0, 33.0, 9.5);
        kernel.set_geodetic_anchor(21.3, -157.9, 12.0);
        kernel.set_terrain_type("flat");
        // Two zones with equal z_order: their stored order must survive.
        kernel.add_zone("dirt-a", 10.0, 20.0, 300.0, 40.0, 15.0, 3);
        kernel.add_zone("dirt-b", -50.0, 5.0, 120.0, 60.0, 90.0, 3);
        kernel.add_zone("runway", 0.0, 0.0, 2500.0, 45.0, 270.0, 0);
        MissileTuning tuning = kernel.get_missile_tuning();
        tuning.max_speed = 1234.5;
        tuning.nav_gain = 4.25;
        tuning.pn_los_rate_source = 1;
        tuning.cd0_mach_breakpoints = {0.8, 1.2, 2.0};
        tuning.cd0_mach_values = {0.3, 0.55, 0.4};
        tuning.set_kalman_seeker_override(false);
        tuning.warhead_profile.fragment_angular_distribution = "polar_band";
        tuning.warhead_profile.fragment_azimuthal_lobes = 3;
        tuning.warhead_profile.projection_near_field_floor_enabled = false;
        tuning.has_warhead_profile = true;
        tuning.fuze_profile.delay_s = 0.002;
        tuning.has_fuze_profile = true;
        kernel.set_missile_tuning(tuning);
    }

    TEST_CASE("scenario settings refuse a partial export of loaded terrain content") {
        SimulationKernel kernel;
        IEnvironmentModel *environment = nullptr;
        {
            auto lease = kernel.acquire_world_lease();
            const auto *reference = lease.world().get<EnvironmentModelRef>();
            REQUIRE(reference != nullptr);
            environment = reference->model;
        }
        REQUIRE(environment != nullptr);
        IEnvironmentModel::Settings settings;
        REQUIRE(environment->export_settings(&settings));
        const auto root = std::filesystem::path(__FILE__).parent_path().parent_path().parent_path();
        const auto bundle = root / "tests/scenario/fixtures/environment_substrate/arnis_bundle_v1/"
                                   "eastern_plain_infantry_phase1/expected";
        REQUIRE(environment->load_arnis_terrain_bundle(bundle.string()));
        const auto before = environment->get_terrain_elevation(0.0, 0.0);
        CHECK_FALSE(environment->export_settings(&settings));
        CHECK_FALSE(environment->load_arnis_terrain_bundle((bundle / "missing").string()));
        CHECK_FALSE(environment->export_settings(&settings));
        using Bridge = integration::SimulationKernelStateOwnerBridge;
        CHECK_THROWS(Bridge::serialize_scenario_settings(kernel));
        CHECK(environment->get_terrain_elevation(0.0, 0.0) == before);
    }

    TEST_CASE("scenario settings round trip exactly and the target keeps none of its own") {
        using Bridge = integration::SimulationKernelStateOwnerBridge;
        SimulationKernel source;
        SimulationKernel target;
        source.reset(7);
        target.reset(7);
        apply_non_default_scenario_settings(source);
        const auto bytes = Bridge::serialize_scenario_settings(source);
        // A fresh kernel differs in every field set above.
        REQUIRE(Bridge::serialize_scenario_settings(target) != bytes);
        REQUIRE(Bridge::restore_scenario_settings(target, {bytes.begin(), bytes.end()}));
        CHECK(Bridge::serialize_scenario_settings(target) == bytes);
        CHECK(target.get_maritime_state().sea_state == source.get_maritime_state().sea_state);
        CHECK(target.get_geodetic_anchor().latitude_deg == 21.3);
        CHECK(target.get_missile_tuning().max_speed == 1234.5);
        CHECK(target.get_missile_tuning().has_kalman_seeker_override());
        // Environment queries agree, not just the bytes.
        for (const auto &[x, y] :
             std::array<std::pair<double, double>, 3>{{{10.0, 20.0}, {-50.0, 5.0}, {900.0, 0.0}}}) {
            CHECK(target.get_ground_terrain_observation(x, y) ==
                  source.get_ground_terrain_observation(x, y));
        }
        CHECK(target.get_sun_direction().x == source.get_sun_direction().x);
    }

    TEST_CASE("scenario settings reject malformed payloads without touching the target") {
        using Bridge = integration::SimulationKernelStateOwnerBridge;
        using json = nlohmann::json;
        SimulationKernel source;
        SimulationKernel target;
        source.reset(7);
        target.reset(11);
        apply_non_default_scenario_settings(source);
        const auto document = json::parse(Bridge::serialize_scenario_settings(source));
        const auto before = Bridge::serialize_scenario_settings(target);
        const auto reject = [&](const json &changed) {
            const auto wire = changed.dump();
            const std::vector<std::uint8_t> payload(wire.begin(), wire.end());
            CHECK_FALSE(Bridge::scenario_settings_well_formed(payload));
            CHECK_FALSE(Bridge::restore_scenario_settings(target, payload));
            CHECK(Bridge::serialize_scenario_settings(target) == before);
        };
        auto unknown = document;
        unknown["environment"]["unknown_truth"] = true;
        reject(unknown);
        auto missing = document;
        missing["missile_tuning"].erase("seeker_resolution_cell_m");
        reject(missing);
        auto schema = document;
        schema["schema"] = "scenario-settings.v0";
        reject(schema);
        auto upper_hex = document;
        std::string wind = upper_hex["environment"]["wind_speed_mps"];
        std::transform(wind.begin(), wind.end(), wind.begin(),
                       [](unsigned char c) { return static_cast<char>(std::toupper(c)); });
        upper_hex["environment"]["wind_speed_mps"] = wind;
        reject(upper_hex);
        auto surface = document;
        surface["environment"]["zones"][0]["surface"] = 99;
        reject(surface);
        // set_missile_tuning rejects this; the environment must not change either.
        auto invalid_tuning = document;
        invalid_tuning["missile_tuning"]["pn_los_rate_source"] = 7;
        const auto wire = invalid_tuning.dump();
        CHECK_FALSE(Bridge::restore_scenario_settings(target, {wire.begin(), wire.end()}));
        CHECK(Bridge::serialize_scenario_settings(target) == before);
    }

    TEST_CASE("scenario settings owner imports, aborts and recovers through its WAL") {
        using Bridge = integration::SimulationKernelStateOwnerBridge;
        SimulationKernel source;
        SimulationKernel target;
        source.reset(61);
        target.reset(62);
        apply_non_default_scenario_settings(source);
        const auto source_path = std::filesystem::temp_directory_path() / "ef_scenario_source.wal";
        const auto target_path = std::filesystem::temp_directory_path() / "ef_scenario_target.wal";
        std::error_code remove_error;
        std::filesystem::remove(source_path, remove_error);
        std::filesystem::remove(target_path, remove_error);
        auto source_registry = std::dynamic_pointer_cast<host::RuntimeStateOwnerAdapterRegistry>(
            Bridge::create_registry({
                .kernel = &source,
                .journal =
                    std::make_shared<host::RuntimeStateTransferFileJournal>(source_path.string()),
                .transaction_namespace = "scenario-source",
            }));
        auto target_registry = std::dynamic_pointer_cast<host::RuntimeStateOwnerAdapterRegistry>(
            Bridge::create_registry({
                .kernel = &target,
                .journal =
                    std::make_shared<host::RuntimeStateTransferFileJournal>(target_path.string()),
                .transaction_namespace = "scenario-target",
            }));
        REQUIRE(source_registry != nullptr);
        REQUIRE(target_registry != nullptr);
        const auto *source_owner =
            source_registry->registration(host::RuntimeStateCategory::ScenarioSettings);
        const auto *target_owner =
            target_registry->registration(host::RuntimeStateCategory::ScenarioSettings);
        REQUIRE(source_owner != nullptr);
        REQUIRE(target_owner != nullptr);
        const auto profile = host::runtime_state_transfer_profile_from_decoder_matrix(
            "scenario-settings.v1", 1, source.resolved_composition_sha256(),
            target.resolved_composition_sha256());
        const auto exported = source_owner->export_state(
            profile, integration_slot(), integration_export_context(integration_barrier()));
        CHECK(exported.census_entry.schema_generation ==
              host::kRuntimeStateTransferContractGeneration);
        const auto target_before = Bridge::serialize_scenario_settings(target);

        auto aborted = target_owner->import_state(profile, integration_slot(),
                                                  exported.census_entry, exported.artifact,
                                                  exported.artifact, {.high = 610, .low = 611});
        REQUIRE(aborted.transaction != nullptr);
        CHECK(aborted.transaction->abort_with_deadline(20, 100).phase ==
              host::RuntimeStateOwnerImportTransactionPhase::Aborted);
        CHECK(Bridge::serialize_scenario_settings(target) == target_before);

        const RuntimeIdentity128 candidate{.high = 612, .low = 613};
        auto imported =
            target_owner->import_state(profile, integration_slot(), exported.census_entry,
                                       exported.artifact, exported.artifact, candidate);
        REQUIRE(imported.transaction != nullptr);
        const auto committed = imported.transaction->commit_with_deadline(20, 100);
        CHECK(committed.phase == host::RuntimeStateOwnerImportTransactionPhase::Committed);
        CHECK(committed.durable);
        CHECK(Bridge::serialize_scenario_settings(target) ==
              Bridge::serialize_scenario_settings(source));

        auto reopened =
            target_owner->import_state(profile, integration_slot(), exported.census_entry,
                                       exported.artifact, exported.artifact, candidate);
        REQUIRE(reopened.transaction != nullptr);
        CHECK(reopened.transaction->status().phase ==
              host::RuntimeStateOwnerImportTransactionPhase::Committed);

        aborted.transaction.reset();
        imported.transaction.reset();
        reopened.transaction.reset();
        source_registry.reset();
        target_registry.reset();
        std::filesystem::remove(source_path, remove_error);
        std::filesystem::remove(target_path, remove_error);
    }

    TEST_CASE("a generation-5 census without scenario settings keeps the target's settings") {
        using Bridge = integration::SimulationKernelStateOwnerBridge;
        SimulationKernel source;
        SimulationKernel target;
        source.reset(71);
        target.reset(72);
        apply_non_default_scenario_settings(target);
        const auto source_path = std::filesystem::temp_directory_path() / "ef_gen5_source.wal";
        const auto target_path = std::filesystem::temp_directory_path() / "ef_gen5_target.wal";
        std::error_code remove_error;
        std::filesystem::remove(source_path, remove_error);
        std::filesystem::remove(target_path, remove_error);
        auto source_registry = Bridge::create_registry({
            .kernel = &source,
            .journal =
                std::make_shared<host::RuntimeStateTransferFileJournal>(source_path.string()),
            .transaction_namespace = "gen5-source",
        });
        auto target_registry = Bridge::create_registry({
            .kernel = &target,
            .journal =
                std::make_shared<host::RuntimeStateTransferFileJournal>(target_path.string()),
            .transaction_namespace = "gen5-target",
        });
        const auto plan = source.resolved_composition_sha256();
        const auto profile = host::runtime_state_transfer_profile_from_decoder_matrix(
            "gen5-census.v1", 1, plan, plan);
        auto exported = source_registry->export_source(
            profile, integration_slot(), integration_export_context(integration_barrier()));
        REQUIRE(exported.status);
        REQUIRE(exported.census.entries.size() == host::kRuntimeStateCategoryCount);
        const auto target_settings = Bridge::serialize_scenario_settings(target);

        // A generation-5 census that still carries the new row is not what any
        // producer wrote; it must be rejected, not silently imported.
        auto mislabelled = exported;
        mislabelled.census.contract_generation = host::kRuntimeStateTransferPreviousGeneration;
        CHECK_FALSE(
            target_registry->import_and_observe(profile, mislabelled, {.high = 720, .low = 721})
                .status);

        auto previous = exported;
        // The ECS row needs real generation-5 bytes: no identity singleton.
        auto ecs =
            std::find_if(previous.artifacts.begin(), previous.artifacts.end(), [](const auto &row) {
                return row.category == host::RuntimeStateCategory::EcsComponentTruth;
            });
        REQUIRE(ecs != previous.artifacts.end());
        auto document = nlohmann::json::parse(ecs->payload);
        REQUIRE(document.erase("identity") == 1);
        const auto legacy = document.dump();
        ecs->payload = {legacy.begin(), legacy.end()};
        ecs->payload_sha256 = host::runtime_state_payload_sha256(ecs->payload);
        for (auto &row : previous.census.entries) {
            if (row.category == host::RuntimeStateCategory::EcsComponentTruth) {
                row.state_content_sha256 = ecs->payload_sha256;
            }
        }
        restamp_as_producer(previous, host::kRuntimeStateTransferPreviousGeneration);
        REQUIRE(previous.census.entries.size() == host::kRuntimeStateCategoryCount - 1);

        auto imported =
            target_registry->import_and_observe(profile, previous, {.high = 722, .low = 723});
        INFO(imported.status.detail);
        REQUIRE(imported.status);
        CHECK(imported.categories_not_carried_by_source ==
              std::vector{host::RuntimeStateCategory::ScenarioSettings});
        REQUIRE(imported.transaction != nullptr);
        CHECK(imported.transaction->commit_with_deadline(20, 100).phase ==
              host::RuntimeStateOwnerImportTransactionPhase::Committed);
        CHECK(Bridge::serialize_scenario_settings(target) == target_settings);

        imported.transaction.reset();
        source_registry.reset();
        target_registry.reset();
        std::filesystem::remove(source_path, remove_error);
        std::filesystem::remove(target_path, remove_error);
    }

    TEST_CASE("ground stance and complete command members survive whole world transfer") {
        using Bridge = integration::SimulationKernelStateOwnerBridge;
        for (const auto stance : {GroundStance::Stand, GroundStance::Crouch, GroundStance::Prone}) {
            SimulationKernel source;
            SimulationKernel target;
            source.reset(51);
            target.reset(52);
            const auto unit =
                source.spawn_unit(Side::Blue, "Aircraft", 0, 0, 3000, 0, 0, 0, 150, 0, 0);
            REQUIRE(unit.is_valid());
            MissionCommandGround ground{.ground_task_mode = GroundTaskMode::OccupyStatic,
                                        .objective_area_id = 4242,
                                        .objective_node_id = 7777,
                                        .ground_commander_id = unit.id(),
                                        .tactical_cadence_hz = 0.125,
                                        .stance = stance};
            {
                auto lease = source.acquire_world_lease();
                MissionCommand command{};
                static_cast<MissionCommandGround &>(command) = ground;
                lease.world()
                    .entity(unit.id())
                    .set_name("GroundCommandUnit")
                    .set<MissionCommandGround>(ground)
                    .set<MissionCommand>(command);
            }
            const auto wire = Bridge::serialize_world(source);
            auto document = nlohmann::json::parse(wire);
            const auto &encoded = document["results"][0]["components"]["MissionCommandGround"];
            REQUIRE(encoded.size() == 6);
            CHECK(encoded["stance"] == static_cast<int>(stance));
            CHECK(encoded["ground_task_mode"] == static_cast<int>(ground.ground_task_mode));
            CHECK(encoded["objective_area_id"] == ground.objective_area_id);
            CHECK(encoded["objective_node_id"] == ground.objective_node_id);
            CHECK(encoded["ground_commander_id"]["$entity"] == "GroundCommandUnit");
            CHECK(encoded["tactical_cadence_hz"] == ground.tactical_cadence_hz);
            REQUIRE(Bridge::restore_world(target, {wire.begin(), wire.end()}));
            CHECK(Bridge::serialize_world(target) == wire);
            {
                auto lease = target.acquire_world_lease();
                const auto entity = lease.world().lookup("GroundCommandUnit");
                REQUIRE(entity.is_valid());
                REQUIRE(entity.get<MissionCommandGround>() != nullptr);
                REQUIRE(entity.get<MissionCommand>() != nullptr);
                auto expected = ground;
                expected.ground_commander_id = entity.id();
                CHECK(mission_command_ground_static_task_directive(
                          *entity.get<MissionCommandGround>()) ==
                      mission_command_ground_static_task_directive(expected));
                CHECK(entity.get<MissionCommand>()->stance == stance);
            }
            for (bool nested : {false, true}) {
                auto malformed = document;
                auto &components = malformed["results"][0]["components"];
                auto &slice = nested ? components["MissionCommand"]["ground"]
                                     : components["MissionCommandGround"];
                slice.erase("stance");
                const auto invalid = malformed.dump();
                CHECK_FALSE(Bridge::restore_world(target, {invalid.begin(), invalid.end()}));
                CHECK(Bridge::serialize_world(target) == wire);
            }
        }
    }

    TEST_CASE("ECS owner covers every generic platform family") {
        SimulationKernel source;
        SimulationKernel target;
        source.reset(51);
        target.reset(52);
        REQUIRE(source
                    .spawn_unit(Side::Blue, "Aircraft", 0.0, 0.0, 3000.0, 0.0, 0.0, 0.0, 150.0, 0.0,
                                0.0)
                    .is_valid());
        REQUIRE(
            source.spawn_unit(Side::Blue, "Ship", 1000.0, 0.0, 0.0, 0.0, 0.0, 0.0, 10.0, 0.0, 0.0)
                .is_valid());
        REQUIRE(source
                    .spawn_unit(Side::Blue, "Submarine", 2000.0, 0.0, -50.0, 0.0, 0.0, 0.0, 5.0,
                                0.0, 0.0)
                    .is_valid());
        REQUIRE(source
                    .spawn_unit(Side::Red, "Missile", 3000.0, 0.0, 3000.0, 180.0, 0.0, 0.0, -600.0,
                                0.0, 0.0)
                    .is_valid());
        REQUIRE(source
                    .spawn_unit(Side::Neutral, "Facility", 4000.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0,
                                0.0, 0.0)
                    .is_valid());
        const auto source_world =
            integration::SimulationKernelStateOwnerBridge::serialize_world(source);
        const std::vector<std::uint8_t> payload(source_world.begin(), source_world.end());
        auto unknown_codec_document = nlohmann::json::parse(source_world);
        bool missile_codec_found = false;
        for (auto &result : unknown_codec_document.at("results")) {
            auto &components = result.at("components");
            if (components.contains("Missile")) {
                components.at("Missile")["unknown_truth"] = true;
                missile_codec_found = true;
                break;
            }
        }
        REQUIRE(missile_codec_found);
        const auto unknown_codec_json = unknown_codec_document.dump();
        const std::vector<std::uint8_t> unknown_codec_payload(unknown_codec_json.begin(),
                                                              unknown_codec_json.end());
        CHECK_FALSE(integration::SimulationKernelStateOwnerBridge::restore_world(
            target, unknown_codec_payload));

        auto previous_missile_document = nlohmann::json::parse(source_world);
        std::string previous_missile_name;
        bool previous_missile_found = false;
        for (auto &result : previous_missile_document.at("results")) {
            auto &components = result.at("components");
            if (!components.contains("Missile")) {
                continue;
            }
            previous_missile_name = result.at("name").get<std::string>();
            auto &missile = components.at("Missile");
            missile["schema"] = "missile-runtime.v3";
            missile.erase("seeker_decoy_rejection");
            missile.erase("seeker_resolution_cell_m");
            missile.erase("evaluated_decoy_serials");
            previous_missile_found = true;
            break;
        }
        REQUIRE(previous_missile_found);
        const auto previous_missile_json = previous_missile_document.dump();
        const std::vector<std::uint8_t> previous_missile_payload(previous_missile_json.begin(),
                                                                 previous_missile_json.end());
        REQUIRE(integration::SimulationKernelStateOwnerBridge::restore_world(
            target, previous_missile_payload));
        {
            auto lease = target.acquire_world_lease();
            const auto restored_missile = lease.world().lookup(previous_missile_name.c_str());
            REQUIRE(restored_missile.is_valid());
            const auto *missile = restored_missile.get<Missile>();
            REQUIRE(missile != nullptr);
            CHECK(missile->seeker_decoy_rejection == doctest::Approx(1.0));
            CHECK(missile->seeker_resolution_cell_m == doctest::Approx(0.0));
            CHECK(missile->evaluated_decoy_serials.empty());
        }
        REQUIRE(integration::SimulationKernelStateOwnerBridge::restore_world(target, payload));
        CHECK(integration::SimulationKernelStateOwnerBridge::serialize_world(target) ==
              source_world);
    }

    TEST_CASE("ECS owner covers maintained database platform definitions") {
        SimulationKernel source;
        SimulationKernel target;
        source.reset(61);
        target.reset(62);
        REQUIRE(source.load_database("examples/config/database"));
        REQUIRE(target.load_database("examples/config/database"));
        const auto source_aircraft = source.spawn_unit(Side::Blue, "F-16C_Block50", 0.0, 0.0,
                                                       5000.0, 0.0, 0.0, 0.0, 250.0, 0.0, 0.0);
        REQUIRE(source_aircraft.is_valid());
        ecs_entity_t source_munition = 0;
        {
            auto lease = source.acquire_world_lease();
            lease.world().entity(source_aircraft.id()).children([&](flecs::entity child) {
                const auto *candidate = child.get<Munition>();
                if (candidate != nullptr && candidate->station_id == 1 && source_munition == 0) {
                    source_munition = child.id();
                }
            });
            REQUIRE(source_munition != 0);
            REQUIRE(lease.world().entity(source_munition).has<SimObject>());
            auto *munition = lease.world().entity(source_munition).get_mut<Munition>();
            REQUIRE(munition != nullptr);
            munition->is_fired = true;
            lease.world().entity(source_munition).modified<Munition>();
            CHECK(lease.world().entity(source_munition).get<Munition>()->is_fired);
        }
        const auto source_destroyer =
            source.spawn_unit(Side::Blue, "DDG-51_Flight_I_ASW_Helo_MVP", 10000.0, 0.0, 0.0, 0.0,
                              0.0, 0.0, 12.0, 0.0, 0.0);
        REQUIRE(source_destroyer.is_valid());
        const auto source_helo = source.debug_get_embarked_helo(source_destroyer.id());
        REQUIRE(source_helo != 0);
        {
            auto lease = source.acquire_world_lease();
            REQUIRE(lease.world().entity(source_helo).has<SimObject>());
            lease.world().entity(source_helo).set<Health>({37.0, 100.0});
        }
        REQUIRE(source
                    .spawn_unit(Side::Blue, "Kilo_Class_MVP", 20000.0, 0.0, -100.0, 0.0, 0.0, 0.0,
                                8.0, 0.0, 0.0)
                    .is_valid());
        REQUIRE(source
                    .spawn_unit(Side::Red, "Ground_Platoon_MVP", 30000.0, 0.0, 0.0, 0.0, 0.0, 0.0,
                                5.0, 0.0, 0.0)
                    .is_valid());
        REQUIRE(source
                    .spawn_unit(Side::Neutral, "Generic_Airbase", 40000.0, 0.0, 0.0, 0.0, 0.0, 0.0,
                                0.0, 0.0, 0.0)
                    .is_valid());

        const auto source_world =
            integration::SimulationKernelStateOwnerBridge::serialize_world(source);
        const auto source_document = nlohmann::json::parse(source_world);
        bool source_munition_fired = false;
        for (const auto &result : source_document.at("results")) {
            if (result.at("components").contains("Munition") &&
                result.at("components").at("Munition").at("station_id").get<int>() == 1) {
                source_munition_fired =
                    result.at("components").at("Munition").at("is_fired").get<bool>();
                break;
            }
        }
        REQUIRE(source_munition_fired);
        const auto target_before =
            integration::SimulationKernelStateOwnerBridge::serialize_world(target);
        auto missing_sim_object_tag = nlohmann::json::parse(source_world);
        missing_sim_object_tag.at("results").front().erase("tags");
        const auto missing_sim_object_tag_json = missing_sim_object_tag.dump();
        CHECK_FALSE(integration::SimulationKernelStateOwnerBridge::restore_world(
            target, std::vector<std::uint8_t>(missing_sim_object_tag_json.begin(),
                                              missing_sim_object_tag_json.end())));
        CHECK(integration::SimulationKernelStateOwnerBridge::serialize_world(target) ==
              target_before);
        auto missing_child_of = nlohmann::json::parse(source_world);
        missing_child_of.erase("child_of");
        const auto missing_child_of_json = missing_child_of.dump();
        CHECK_FALSE(integration::SimulationKernelStateOwnerBridge::restore_world(
            target,
            std::vector<std::uint8_t>(missing_child_of_json.begin(), missing_child_of_json.end())));
        CHECK(integration::SimulationKernelStateOwnerBridge::serialize_world(target) ==
              target_before);
        auto duplicate_parent = nlohmann::json::parse(source_world);
        REQUIRE_FALSE(duplicate_parent.at("child_of").empty());
        duplicate_parent["child_of"].push_back(duplicate_parent.at("child_of").front());
        const auto duplicate_parent_json = duplicate_parent.dump();
        CHECK_FALSE(integration::SimulationKernelStateOwnerBridge::restore_world(
            target,
            std::vector<std::uint8_t>(duplicate_parent_json.begin(), duplicate_parent_json.end())));
        CHECK(integration::SimulationKernelStateOwnerBridge::serialize_world(target) ==
              target_before);

        auto cyclic_parent = nlohmann::json::parse(source_world);
        const auto first_relation = cyclic_parent.at("child_of").front();
        cyclic_parent["child_of"].push_back(
            {{"child", first_relation.at("parent")}, {"parent", first_relation.at("child")}});
        const auto cyclic_parent_json = cyclic_parent.dump();
        CHECK_FALSE(integration::SimulationKernelStateOwnerBridge::restore_world(
            target,
            std::vector<std::uint8_t>(cyclic_parent_json.begin(), cyclic_parent_json.end())));
        CHECK(integration::SimulationKernelStateOwnerBridge::serialize_world(target) ==
              target_before);

        auto hidden_pair = nlohmann::json::parse(source_world);
        hidden_pair.at("results").front()["pairs"] = {"(Unsupported,Pair)"};
        const auto hidden_pair_json = hidden_pair.dump();
        CHECK_FALSE(integration::SimulationKernelStateOwnerBridge::restore_world(
            target, std::vector<std::uint8_t>(hidden_pair_json.begin(), hidden_pair_json.end())));
        CHECK(integration::SimulationKernelStateOwnerBridge::serialize_world(target) ==
              target_before);
        const std::vector<std::uint8_t> payload(source_world.begin(), source_world.end());
        REQUIRE(integration::SimulationKernelStateOwnerBridge::restore_world(target, payload));
        CHECK(integration::SimulationKernelStateOwnerBridge::serialize_world(target) ==
              source_world);
        {
            auto lease = target.acquire_world_lease();
            flecs::entity target_munition;
            lease.world().query<Munition>().each([&](flecs::entity child, Munition &munition) {
                if (!target_munition.is_valid() && child.has<SimObject>() &&
                    munition.station_id == 1) {
                    target_munition = child;
                }
            });
            REQUIRE(target_munition.is_valid());
            const auto *restored_munition = target_munition.get<Munition>();
            REQUIRE(restored_munition != nullptr);
            CHECK(restored_munition->station_id == 1);
            CHECK(restored_munition->is_fired);
            const auto target_destroyer = lease.world().lookup(
                ("p4b-simobject-" + std::to_string(source_destroyer.id())).c_str());
            REQUIRE(target_destroyer.is_valid());
            const auto target_helo = target.debug_get_embarked_helo(target_destroyer.id());
            REQUIRE(target_helo != 0);
            CHECK(lease.world().entity(target_helo).is_alive());
            const auto *target_helo_health = lease.world().entity(target_helo).get<Health>();
            REQUIRE(target_helo_health != nullptr);
            CHECK(target_helo_health->current_hp == doctest::Approx(37.0));
            CHECK(ecs_get_target(lease.world().c_ptr(), target_helo, EcsChildOf, 0) ==
                  target_destroyer.id());
        }

        // Destroyed is distinct from stowed: transfer must not resurrect a child
        // merely because both states carry a target-local id of zero.
        {
            auto lease = source.acquire_world_lease();
            lease.world().entity(source_helo).destruct();
        }
        source.step();
        CHECK(source.debug_get_embarked_helo(source_destroyer.id()) == 0);
        const auto empty_bay_world =
            integration::SimulationKernelStateOwnerBridge::serialize_world(source);
        const std::vector<std::uint8_t> empty_bay_payload(empty_bay_world.begin(),
                                                          empty_bay_world.end());
        REQUIRE(integration::SimulationKernelStateOwnerBridge::restore_world(target,
                                                                             empty_bay_payload));
        {
            auto lease = target.acquire_world_lease();
            const auto target_destroyer = lease.world().lookup(
                ("p4b-simobject-" + std::to_string(source_destroyer.id())).c_str());
            REQUIRE(target_destroyer.is_valid());
            CHECK(target.debug_get_embarked_helo(target_destroyer.id()) == 0);
        }
    }

    TEST_CASE("every registered component has transfer or explicit rederive policy") {
        SimulationKernel kernel;
        kernel.reset(71);
        const std::set<std::string_view> dedicated_codecs{"Missile", "HitboxConfig",
                                                          "AircraftVulnerabilityProfile",
                                                          "SystemHealth", "ComponentDamageState"};
        const std::set<std::string_view> target_rederived_services{
            "EffectsModelRef", "EngagementEventRecorderRef", "SensorModelRef", "AcousticModelRef",
            "ControlModelRef", "GuidanceModelRef", "EnvironmentModelRef", "WeaponReleaseServiceRef",
            // Authored ground capabilities are rederived from unit content;
            // the zero-sized Flecs tag has no transfer payload.
            "GroundInfantryCapability"};
        std::vector<std::string> missing;
        auto lease = kernel.acquire_world_lease();
        for (const auto &row : runtime::systems::default_component_contributions()) {
            const ecs_entity_t component_id =
                ecs_lookup(lease.world().c_ptr(), std::string(row.component_id).c_str());
            REQUIRE(component_id != 0);
            const bool reflected = ecs_has(lease.world().c_ptr(), component_id, EcsType);
            if (!reflected && !dedicated_codecs.contains(row.component_id) &&
                !target_rederived_services.contains(row.component_id)) {
                missing.emplace_back(row.component_id);
            }
        }
        std::ostringstream detail;
        for (const auto &name : missing) {
            detail << ' ' << name;
        }
        INFO("registered transfer codec coverage missing:" << detail.str());
        CHECK(missing.empty());
    }

    TEST_CASE("real SimulationKernel RNG and clock codecs round trip and roll back") {
        SimulationKernel source;
        SimulationKernel target;
        source.reset(17);
        target.reset(29);
        source.step();
        const std::string target_rng_before =
            integration::SimulationKernelStateOwnerBridge::serialize_rng(target);
        const std::string target_clock_before =
            integration::SimulationKernelStateOwnerBridge::serialize_clock(target, 0, 3);
        const auto source_rng =
            integration::SimulationKernelStateOwnerBridge::serialize_rng(source);
        const auto source_clock =
            integration::SimulationKernelStateOwnerBridge::serialize_clock(source, 1, 3);
        const std::vector<std::uint8_t> source_rng_bytes(source_rng.begin(), source_rng.end());
        const std::vector<std::uint8_t> source_clock_bytes(source_clock.begin(),
                                                           source_clock.end());
        const std::vector<std::uint8_t> target_rng_before_bytes(target_rng_before.begin(),
                                                                target_rng_before.end());
        const std::vector<std::uint8_t> target_clock_before_bytes(target_clock_before.begin(),
                                                                  target_clock_before.end());
        REQUIRE(
            integration::SimulationKernelStateOwnerBridge::restore_rng(target, source_rng_bytes));
        REQUIRE(integration::SimulationKernelStateOwnerBridge::restore_clock(target,
                                                                             source_clock_bytes));
        CHECK(integration::SimulationKernelStateOwnerBridge::serialize_rng(target) == source_rng);
        CHECK(integration::SimulationKernelStateOwnerBridge::serialize_clock(target, 1, 3) ==
              source_clock);

        REQUIRE(integration::SimulationKernelStateOwnerBridge::restore_rng(
            target, target_rng_before_bytes));
        REQUIRE(integration::SimulationKernelStateOwnerBridge::restore_clock(
            target, target_clock_before_bytes));
        CHECK(integration::SimulationKernelStateOwnerBridge::serialize_rng(target) ==
              target_rng_before);
        CHECK(integration::SimulationKernelStateOwnerBridge::serialize_clock(target, 0, 3) ==
              target_clock_before);
    }

    TEST_CASE("real RNG owner imports N-1 through the durable adapter journal") {
        SimulationKernel source;
        SimulationKernel target;
        source.reset(17);
        target.reset(29);
        const auto shooter = source.spawn_unit(Side::Blue, "Aircraft", 0.0, 0.0, 1000.0, 0.0, 0.0,
                                               0.0, 150.0, 0.0, 0.0);
        const auto victim = source.spawn_unit(Side::Red, "Aircraft", 12000.0, 0.0, 1000.0, 180.0,
                                              0.0, 0.0, -200.0, 0.0, 0.0);
        REQUIRE(shooter.is_valid());
        REQUIRE(victim.is_valid());
        source.set_unit_ammo(shooter.id(), 1, 1);
        source.set_weapon_cooldown(shooter.id(), 0.0, -1.0);
        Detection track{};
        track.target_id = victim.id();
        track.range = 12000.0;
        track.bearing = 0.0;
        track.elevation = 0.0;
        track.closing_speed = 350.0;
        track.signal_strength = 1.0;
        track.local_sensor_hit = true;
        source.set_contact_list(shooter.id(), {track});
        REQUIRE(source.fire_missile(shooter.id(), victim.id()).is_valid());

        const auto source_path =
            std::filesystem::temp_directory_path() / "echelon_forge_p4b_rng_source_owner.wal";
        const auto target_path =
            std::filesystem::temp_directory_path() / "echelon_forge_p4b_rng_target_owner.wal";
        std::error_code remove_error;
        std::filesystem::remove(source_path, remove_error);
        std::filesystem::remove(target_path, remove_error);
        auto source_registry_base = integration::SimulationKernelStateOwnerBridge::create_registry({
            .kernel = &source,
            .journal =
                std::make_shared<host::RuntimeStateTransferFileJournal>(source_path.string()),
            .transaction_namespace = "rng-source",
        });
        auto target_registry_base = integration::SimulationKernelStateOwnerBridge::create_registry({
            .kernel = &target,
            .journal =
                std::make_shared<host::RuntimeStateTransferFileJournal>(target_path.string()),
            .transaction_namespace = "rng-target",
        });
        auto source_registry =
            std::dynamic_pointer_cast<host::RuntimeStateOwnerAdapterRegistry>(source_registry_base);
        auto target_registry =
            std::dynamic_pointer_cast<host::RuntimeStateOwnerAdapterRegistry>(target_registry_base);
        REQUIRE(source_registry != nullptr);
        REQUIRE(target_registry != nullptr);
        const auto *source_owner =
            source_registry->registration(host::RuntimeStateCategory::RngState);
        const auto *target_owner =
            target_registry->registration(host::RuntimeStateCategory::RngState);
        REQUIRE(source_owner != nullptr);
        REQUIRE(target_owner != nullptr);

        const auto barrier = integration_barrier();
        const std::string plan_sha256 = source.resolved_composition_sha256();
        const auto profile = host::runtime_state_transfer_profile_from_decoder_matrix(
            "simulation-kernel-rng-n-minus-one.v2", 1, plan_sha256, plan_sha256);
        auto exported = source_owner->export_state(profile, integration_slot(),
                                                   integration_export_context(barrier));
        auto previous_entry = exported.census_entry;
        previous_entry.schema_generation = host::kRuntimeStateTransferPreviousGeneration;
        previous_entry.canonical_payload = host::runtime_state_canonical_payload(previous_entry);
        previous_entry.canonical_payload_sha256 =
            host::runtime_state_payload_sha256(previous_entry.canonical_payload);
        auto previous_artifact = exported.artifact;
        previous_artifact.schema_generation = host::kRuntimeStateTransferPreviousGeneration;
        const auto migrated = source_owner->migrate_previous(previous_artifact);
        CHECK(migrated.schema_generation == host::kRuntimeStateTransferContractGeneration);
        CHECK(migrated.payload == previous_artifact.payload);

        const RuntimeIdentity128 candidate_identity{.high = 420, .low = 421};
        auto imported = target_owner->import_state(profile, integration_slot(), previous_entry,
                                                   previous_artifact, migrated, candidate_identity);
        REQUIRE(imported.transaction != nullptr);
        const auto prepared = imported.transaction->status();
        CHECK(prepared.phase == host::RuntimeStateOwnerImportTransactionPhase::Prepared);
        CHECK(prepared.durable);
        const auto committed = imported.transaction->commit_with_deadline(20, 100);
        CHECK(committed.phase == host::RuntimeStateOwnerImportTransactionPhase::Committed);
        CHECK(committed.durable);

        const std::string source_rng =
            integration::SimulationKernelStateOwnerBridge::serialize_rng(source);
        const std::string target_rng =
            integration::SimulationKernelStateOwnerBridge::serialize_rng(target);
        CHECK(target_rng == source_rng);
        auto [source_position, source_engine] = decode_rng_for_test(source_rng);
        auto [target_position, target_engine] = decode_rng_for_test(target_rng);
        CHECK(source_position == 2);
        CHECK(target_position == source_position);
        for (int index = 0; index < 16; ++index) {
            CHECK(target_engine() == source_engine());
        }

        auto reopened = target_owner->import_state(profile, integration_slot(), previous_entry,
                                                   previous_artifact, migrated, candidate_identity);
        REQUIRE(reopened.transaction != nullptr);
        CHECK(reopened.transaction->status().phase ==
              host::RuntimeStateOwnerImportTransactionPhase::Committed);
        CHECK(reopened.transaction->status().durable);
        imported.transaction.reset();
        reopened.transaction.reset();
        source_registry_base.reset();
        target_registry_base.reset();
        source_registry.reset();
        target_registry.reset();
        std::filesystem::remove(source_path, remove_error);
        std::filesystem::remove(target_path, remove_error);
    }

    TEST_CASE("clock owner imports N-1 and rejects trailing or stale barrier metadata") {
        SimulationKernel source;
        SimulationKernel target;
        source.reset(17);
        target.reset(29);
        source.step();
        const auto journal_path =
            std::filesystem::temp_directory_path() / "echelon_forge_p4b_clock_owner_reject.wal";
        std::error_code remove_error;
        std::filesystem::remove(journal_path, remove_error);
        auto registry_base = integration::SimulationKernelStateOwnerBridge::create_registry({
            .kernel = &target,
            .journal =
                std::make_shared<host::RuntimeStateTransferFileJournal>(journal_path.string()),
            .transaction_namespace = "clock-target",
        });
        auto registry =
            std::dynamic_pointer_cast<host::RuntimeStateOwnerAdapterRegistry>(registry_base);
        REQUIRE(registry != nullptr);
        const auto *owner = registry->registration(host::RuntimeStateCategory::ClockCadence);
        REQUIRE(owner != nullptr);
        const auto barrier = integration_barrier();
        const std::string plan_sha256 = source.resolved_composition_sha256();
        const auto profile = host::runtime_state_transfer_profile_from_decoder_matrix(
            "simulation-kernel-clock-reject.v2", 1, plan_sha256, plan_sha256);
        auto artifact = host::RuntimeStateOwnerArtifact{
            .category = host::RuntimeStateCategory::ClockCadence,
            .schema_id = std::string(
                host::runtime_state_schema_id(host::RuntimeStateCategory::ClockCadence)),
            .schema_generation = host::kRuntimeStateTransferContractGeneration,
            .payload = {},
        };
        const std::string encoded = integration::SimulationKernelStateOwnerBridge::serialize_clock(
            source, barrier.step_sequence, barrier.barrier_sequence);
        artifact.payload.assign(encoded.begin(), encoded.end());
        artifact.payload_sha256 = host::runtime_state_payload_sha256(artifact.payload);
        auto entry = host::RuntimeStateCensusEntry{
            .category = host::RuntimeStateCategory::ClockCadence,
            .disposition = host::RuntimeStateDisposition::Transfer,
            .owner_id =
                std::string(host::runtime_state_owner_id(host::RuntimeStateCategory::ClockCadence)),
            .schema_id = artifact.schema_id,
            .schema_generation = host::kRuntimeStateTransferContractGeneration,
            .state_content_sha256 = artifact.payload_sha256,
            .step_sequence = barrier.step_sequence,
            .barrier_sequence = barrier.barrier_sequence,
        };
        entry.canonical_payload = host::runtime_state_canonical_payload(entry);
        entry.canonical_payload_sha256 =
            host::runtime_state_payload_sha256(entry.canonical_payload);

        auto trailing = artifact;
        trailing.payload.push_back('x');
        trailing.payload_sha256 = host::runtime_state_payload_sha256(trailing.payload);
        CHECK_THROWS_AS((void)owner->import_state(profile, integration_slot(), entry, trailing,
                                                  trailing, {.high = 430, .low = 431}),
                        std::runtime_error);
        auto stale_entry = entry;
        ++stale_entry.barrier_sequence;
        stale_entry.canonical_payload = host::runtime_state_canonical_payload(stale_entry);
        stale_entry.canonical_payload_sha256 =
            host::runtime_state_payload_sha256(stale_entry.canonical_payload);
        CHECK_THROWS_AS((void)owner->import_state(profile, integration_slot(), stale_entry,
                                                  artifact, artifact, {.high = 432, .low = 433}),
                        std::runtime_error);

        auto previous_entry = entry;
        previous_entry.schema_generation = host::kRuntimeStateTransferPreviousGeneration;
        previous_entry.canonical_payload = host::runtime_state_canonical_payload(previous_entry);
        previous_entry.canonical_payload_sha256 =
            host::runtime_state_payload_sha256(previous_entry.canonical_payload);
        auto previous_artifact = artifact;
        previous_artifact.schema_generation = host::kRuntimeStateTransferPreviousGeneration;
        const auto migrated = owner->migrate_previous(previous_artifact);
        auto imported = owner->import_state(profile, integration_slot(), previous_entry,
                                            previous_artifact, migrated, {.high = 434, .low = 435});
        REQUIRE(imported.transaction != nullptr);
        const auto committed = imported.transaction->commit_with_deadline(20, 100);
        CHECK(committed.phase == host::RuntimeStateOwnerImportTransactionPhase::Committed);
        CHECK(committed.durable);
        CHECK(integration::SimulationKernelStateOwnerBridge::serialize_clock(
                  target, barrier.step_sequence, barrier.barrier_sequence) == encoded);
        imported.transaction.reset();
        registry_base.reset();
        registry.reset();
        std::filesystem::remove(journal_path, remove_error);
    }

    TEST_CASE("episode owner binds the exact host replacement barrier to its WAL") {
        SimulationKernel target;
        target.reset(29);
        const auto journal_path =
            std::filesystem::temp_directory_path() / "echelon_forge_p4b_episode_owner.wal";
        std::error_code remove_error;
        std::filesystem::remove(journal_path, remove_error);
        auto registry_base = integration::SimulationKernelStateOwnerBridge::create_registry({
            .kernel = &target,
            .journal =
                std::make_shared<host::RuntimeStateTransferFileJournal>(journal_path.string()),
            .transaction_namespace = "episode-target",
        });
        auto registry =
            std::dynamic_pointer_cast<host::RuntimeStateOwnerAdapterRegistry>(registry_base);
        REQUIRE(registry != nullptr);
        const auto *owner =
            registry->registration(host::RuntimeStateCategory::EpisodeRewardTermination);
        REQUIRE(owner != nullptr);
        const auto barrier = integration_barrier();
        const std::string plan_sha256 = target.resolved_composition_sha256();
        const auto profile = host::runtime_state_transfer_profile_from_decoder_matrix(
            "simulation-kernel-episode-owner.v2", 1, plan_sha256, plan_sha256);
        auto exported =
            owner->export_state(profile, integration_slot(), integration_export_context(barrier));
        const std::string episode_payload(exported.artifact.payload.begin(),
                                          exported.artifact.payload.end());
        CHECK(episode_payload.find("\"owner_schema\":\"episode-owner.v3\"") != std::string::npos);
        CHECK(episode_payload.find("\"episode_barrier\"") != std::string::npos);
        CHECK(exported.census_entry.step_sequence == barrier.step_sequence);
        CHECK(exported.census_entry.barrier_sequence == barrier.barrier_sequence);
        auto foreign_barrier = barrier;
        ++foreign_barrier.episode.world.incarnation.incarnation_epoch;
        CHECK_THROWS_AS((void)owner->export_state(profile, integration_slot(),
                                                  integration_export_context(foreign_barrier)),
                        std::runtime_error);

        const RuntimeIdentity128 candidate_identity{.high = 440, .low = 441};
        auto previous_entry = exported.census_entry;
        previous_entry.schema_generation = host::kRuntimeStateTransferPreviousGeneration;
        previous_entry.canonical_payload = host::runtime_state_canonical_payload(previous_entry);
        previous_entry.canonical_payload_sha256 =
            host::runtime_state_payload_sha256(previous_entry.canonical_payload);
        auto previous_artifact = exported.artifact;
        previous_artifact.schema_generation = host::kRuntimeStateTransferPreviousGeneration;
        const auto migrated = owner->migrate_previous(previous_artifact);
        auto imported = owner->import_state(profile, integration_slot(), previous_entry,
                                            previous_artifact, migrated, candidate_identity);
        REQUIRE(imported.transaction != nullptr);
        CHECK(imported.transaction->status().phase ==
              host::RuntimeStateOwnerImportTransactionPhase::Prepared);
        const auto committed = imported.transaction->commit_with_deadline(20, 100);
        CHECK(committed.phase == host::RuntimeStateOwnerImportTransactionPhase::Committed);
        CHECK(committed.durable);

        auto stale_entry = exported.census_entry;
        ++stale_entry.step_sequence;
        stale_entry.canonical_payload = host::runtime_state_canonical_payload(stale_entry);
        stale_entry.canonical_payload_sha256 =
            host::runtime_state_payload_sha256(stale_entry.canonical_payload);
        CHECK_THROWS_AS((void)owner->import_state(profile, integration_slot(), stale_entry,
                                                  previous_artifact, migrated,
                                                  {.high = 442, .low = 443}),
                        std::runtime_error);
        auto trailing = exported.artifact;
        trailing.payload.push_back('x');
        trailing.payload_sha256 = host::runtime_state_payload_sha256(trailing.payload);
        CHECK_THROWS_AS((void)owner->import_state(profile, integration_slot(),
                                                  exported.census_entry, trailing, trailing,
                                                  {.high = 444, .low = 445}),
                        std::runtime_error);
        imported.transaction.reset();
        registry_base.reset();
        registry.reset();
        std::filesystem::remove(journal_path, remove_error);
    }

    TEST_CASE("delayed and command owners import N-1 through separate WAL rows") {
        SimulationKernel source;
        SimulationKernel target;
        source.reset(81);
        target.reset(82);
        const auto source_unit = source.spawn_unit(Side::Blue, "Aircraft", 0.0, 0.0, 3000.0, 0.0,
                                                   0.0, 0.0, 180.0, 0.0, 0.0);
        REQUIRE(source_unit.is_valid());
        source.set_command_link(source_unit.id(), 2.0, 0.0);
        MissionCommand pending{};
        pending.active = true;
        pending.command_code = 91;
        pending.cmd_heading_deg = 137.0;
        source.set_mission_command(source_unit.id(), pending);

        const auto source_path =
            std::filesystem::temp_directory_path() / "echelon_forge_p4b_subset_source.wal";
        const auto target_path =
            std::filesystem::temp_directory_path() / "echelon_forge_p4b_subset_target.wal";
        std::error_code remove_error;
        std::filesystem::remove(source_path, remove_error);
        std::filesystem::remove(target_path, remove_error);
        auto source_registry_base = integration::SimulationKernelStateOwnerBridge::create_registry({
            .kernel = &source,
            .journal =
                std::make_shared<host::RuntimeStateTransferFileJournal>(source_path.string()),
            .transaction_namespace = "subset-source",
        });
        auto target_registry_base = integration::SimulationKernelStateOwnerBridge::create_registry({
            .kernel = &target,
            .journal =
                std::make_shared<host::RuntimeStateTransferFileJournal>(target_path.string()),
            .transaction_namespace = "subset-target",
        });
        auto source_registry =
            std::dynamic_pointer_cast<host::RuntimeStateOwnerAdapterRegistry>(source_registry_base);
        auto target_registry =
            std::dynamic_pointer_cast<host::RuntimeStateOwnerAdapterRegistry>(target_registry_base);
        REQUIRE(source_registry != nullptr);
        REQUIRE(target_registry != nullptr);
        const auto barrier = integration_barrier();
        const auto profile = host::runtime_state_transfer_profile_from_decoder_matrix(
            "simulation-kernel-subset-n-minus-one.v2", 1, source.resolved_composition_sha256(),
            target.resolved_composition_sha256());

        const auto import_category = [&](host::RuntimeStateCategory category,
                                         RuntimeIdentity128 identity) {
            const auto *source_owner = source_registry->registration(category);
            const auto *target_owner = target_registry->registration(category);
            REQUIRE(source_owner != nullptr);
            REQUIRE(target_owner != nullptr);
            auto exported = source_owner->export_state(profile, integration_slot(),
                                                       integration_export_context(barrier));
            if (category == host::RuntimeStateCategory::DelayedEventsQueues) {
                const auto collision_document = nlohmann::json::parse(std::string(
                    exported.artifact.payload.begin(), exported.artifact.payload.end()));
                REQUIRE_FALSE(collision_document.at("results").empty());
                const auto collision_name =
                    collision_document.at("results").front().at("name").get<std::string>();
                flecs::entity collision_entity;
                {
                    auto lease = target.acquire_world_lease();
                    collision_entity = lease.world().lookup(collision_name.c_str());
                    REQUIRE(collision_entity.is_valid());
                    collision_entity.remove<SimObject>();
                    CHECK_FALSE(collision_entity.has<SimObject>());
                }
                auto collision_import = target_owner->import_state(
                    profile, integration_slot(), exported.census_entry, exported.artifact,
                    exported.artifact, {.high = 459, .low = 461});
                REQUIRE(collision_import.transaction != nullptr);
                const auto collision_status =
                    collision_import.transaction->commit_with_deadline(20, 100);
                CHECK(collision_status.phase ==
                      host::RuntimeStateOwnerImportTransactionPhase::Ambiguous);
                {
                    auto lease = target.acquire_world_lease();
                    const auto retained = lease.world().lookup(collision_name.c_str());
                    REQUIRE(retained.is_valid());
                    CHECK_FALSE(retained.has<SimObject>());
                    retained.add<SimObject>();
                }
            }
            if (category == host::RuntimeStateCategory::DelayedEventsQueues) {
                auto unknown_document = nlohmann::json::parse(std::string(
                    exported.artifact.payload.begin(), exported.artifact.payload.end()));
                unknown_document["unknown_truth"] = true;
                const auto unknown_json = unknown_document.dump();
                auto unknown_artifact = exported.artifact;
                unknown_artifact.payload.assign(unknown_json.begin(), unknown_json.end());
                unknown_artifact.payload_sha256 =
                    host::runtime_state_payload_sha256(unknown_artifact.payload);
                CHECK_THROWS_AS((void)target_owner->import_state(
                                    profile, integration_slot(), exported.census_entry,
                                    unknown_artifact, unknown_artifact, {.high = 459, .low = 460}),
                                std::runtime_error);
            }
            auto previous_artifact = exported.artifact;
            previous_artifact.schema_generation = host::kRuntimeStateTransferPreviousGeneration;
            const bool ecs = category == host::RuntimeStateCategory::EcsComponentTruth;
            auto previous_entry = exported.census_entry;
            if (ecs) {
                // A generation-5 producer wrote no identity singleton.
                auto legacy = nlohmann::json::parse(previous_artifact.payload);
                REQUIRE(legacy.erase("identity") == 1);
                const auto legacy_text = legacy.dump();
                previous_artifact.payload.assign(legacy_text.begin(), legacy_text.end());
                previous_artifact.payload_sha256 =
                    host::runtime_state_payload_sha256(previous_artifact.payload);
                previous_entry.state_content_sha256 = previous_artifact.payload_sha256;
            }
            previous_entry.schema_generation = host::kRuntimeStateTransferPreviousGeneration;
            previous_entry.canonical_payload =
                host::runtime_state_canonical_payload(previous_entry);
            previous_entry.canonical_payload_sha256 =
                host::runtime_state_payload_sha256(previous_entry.canonical_payload);
            // The importing side migrates, as the registry import path does.
            const auto migrated = target_owner->migrate_previous(previous_artifact);
            auto imported = target_owner->import_state(profile, integration_slot(), previous_entry,
                                                       previous_artifact, migrated, identity);
            REQUIRE(imported.transaction != nullptr);
            const auto committed = imported.transaction->commit_with_deadline(20, 100);
            CHECK(committed.phase == host::RuntimeStateOwnerImportTransactionPhase::Committed);
            CHECK(committed.durable);
            const auto target_export = target_owner->export_state(
                profile, integration_slot(), integration_export_context(barrier));
            if (ecs) {
                // Entities match the source. The derived identity keeps the
                // target's seed and starts after the highest transferred serial.
                auto restored = nlohmann::json::parse(target_export.artifact.payload);
                auto expected = nlohmann::json::parse(exported.artifact.payload);
                std::uint64_t max_serial = 0;
                for (const auto &result : expected.at("results")) {
                    const auto &components = result.at("components");
                    if (components.contains("StableEntitySerial")) {
                        max_serial = std::max(
                            max_serial,
                            components.at("StableEntitySerial").at("value").get<std::uint64_t>());
                    }
                }
                REQUIRE(max_serial > 0);
                CHECK(restored.at("identity").at("episode_seed") == 82);
                CHECK(restored.at("identity").at("next_serial") == max_serial + 1);
                restored.erase("identity");
                expected.erase("identity");
                CHECK(restored == expected);
            } else {
                CHECK(target_export.artifact.payload == exported.artifact.payload);
            }
            imported.transaction.reset();
        };

        import_category(host::RuntimeStateCategory::EcsComponentTruth, {.high = 460, .low = 461});
        import_category(host::RuntimeStateCategory::DelayedEventsQueues, {.high = 462, .low = 463});
        import_category(host::RuntimeStateCategory::CommandsLinksPendingIntent,
                        {.high = 464, .low = 465});

        const auto target_name = "p4b-simobject-" + std::to_string(source_unit.id());
        std::uint64_t target_unit_id = 0;
        {
            auto lease = target.acquire_world_lease();
            const auto entity = lease.world().lookup(target_name.c_str());
            REQUIRE(entity.is_valid());
            target_unit_id = entity.id();
            const auto *pending_state = entity.get<PendingMissionCommand>();
            REQUIRE(pending_state != nullptr);
            CHECK(pending_state->active);
            CHECK(pending_state->command.command_code == 91);
            CHECK(pending_state->command.cmd_heading_deg == 137.0);
        }
        const auto restored_link = [&] {
            auto lease = target.acquire_world_lease();
            const auto *link = lease.world().entity(target_unit_id).get<CommandLink>();
            REQUIRE(link != nullptr);
            return *link;
        }();
        CHECK(restored_link.latency_s == 2.0);
        CHECK(restored_link.drop_prob == 0.0);

        source_registry_base.reset();
        target_registry_base.reset();
        source_registry.reset();
        target_registry.reset();
        std::filesystem::remove(source_path, remove_error);
        std::filesystem::remove(target_path, remove_error);
    }

    TEST_CASE("composition and explicit policy owners import N-1 durably") {
        SimulationKernel source;
        SimulationKernel target;
        source.reset(17);
        target.reset(29);
        const auto source_path =
            std::filesystem::temp_directory_path() / "echelon_forge_p4b_policy_source_owner.wal";
        const auto target_path =
            std::filesystem::temp_directory_path() / "echelon_forge_p4b_policy_target_owner.wal";
        std::error_code remove_error;
        std::filesystem::remove(source_path, remove_error);
        std::filesystem::remove(target_path, remove_error);
        auto source_registry_base = integration::SimulationKernelStateOwnerBridge::create_registry({
            .kernel = &source,
            .journal =
                std::make_shared<host::RuntimeStateTransferFileJournal>(source_path.string()),
            .transaction_namespace = "policy-source",
        });
        auto target_registry_base = integration::SimulationKernelStateOwnerBridge::create_registry({
            .kernel = &target,
            .journal =
                std::make_shared<host::RuntimeStateTransferFileJournal>(target_path.string()),
            .transaction_namespace = "policy-target",
        });
        auto source_registry =
            std::dynamic_pointer_cast<host::RuntimeStateOwnerAdapterRegistry>(source_registry_base);
        auto target_registry =
            std::dynamic_pointer_cast<host::RuntimeStateOwnerAdapterRegistry>(target_registry_base);
        REQUIRE(source_registry != nullptr);
        REQUIRE(target_registry != nullptr);
        const auto barrier = integration_barrier();
        const std::string plan_sha256 = source.resolved_composition_sha256();
        const auto profile = host::runtime_state_transfer_profile_from_decoder_matrix(
            "simulation-kernel-policy-owners.v2", 1, plan_sha256, plan_sha256);

        const std::array categories{
            host::RuntimeStateCategory::CompositionProviderSystemGraph,
            host::RuntimeStateCategory::PythonLoaderControllerCaches,
            host::RuntimeStateCategory::BackendDeviceAllocationsLeases,
            host::RuntimeStateCategory::InFlightRequestsResults,
            host::RuntimeStateCategory::ExternalSideEffects,
            host::RuntimeStateCategory::DiagnosticsTelemetry,
        };
        std::uint64_t candidate_low = 451;
        for (const auto category : categories) {
            const auto *source_owner = source_registry->registration(category);
            const auto *target_owner = target_registry->registration(category);
            REQUIRE(source_owner != nullptr);
            REQUIRE(target_owner != nullptr);
            auto exported = source_owner->export_state(profile, integration_slot(),
                                                       integration_export_context(barrier));
            const std::string encoded(exported.artifact.payload.begin(),
                                      exported.artifact.payload.end());
            if (category == host::RuntimeStateCategory::CompositionProviderSystemGraph) {
                CHECK(encoded.starts_with("composition.v2\n"));
                CHECK(encoded.find(plan_sha256) != std::string::npos);
            } else if (category == host::RuntimeStateCategory::PythonLoaderControllerCaches) {
                CHECK(encoded.starts_with("python-mirror-rederive.v2\n"));
                CHECK(encoded.find("cache_transfer=forbidden") != std::string::npos);
            } else if (category == host::RuntimeStateCategory::BackendDeviceAllocationsLeases) {
                CHECK(encoded.starts_with("backend-resource-rederive.v2\n"));
                CHECK(encoded.find("backend_profile_id=cpu_exact.reference") != std::string::npos);
                CHECK(encoded.find("raw_handle_transfer=forbidden") != std::string::npos);
            } else if (category == host::RuntimeStateCategory::InFlightRequestsResults) {
                CHECK(encoded.starts_with("in-flight-drain.v2\n"));
                CHECK(encoded.find("truth_mutating_remaining=0") != std::string::npos);
                CHECK(encoded.find("cancellation_acknowledged=1") != std::string::npos);
            } else if (category == host::RuntimeStateCategory::ExternalSideEffects) {
                CHECK(encoded.find("disposition=not-applicable") != std::string::npos);
                CHECK(encoded.find("external_receipt_count=0") != std::string::npos);
            } else {
                CHECK(encoded.find("disposition=rederive") != std::string::npos);
                CHECK(encoded.find("continuity=reset-at-target") != std::string::npos);
            }

            auto previous_entry = exported.census_entry;
            previous_entry.schema_generation = host::kRuntimeStateTransferPreviousGeneration;
            previous_entry.canonical_payload =
                host::runtime_state_canonical_payload(previous_entry);
            previous_entry.canonical_payload_sha256 =
                host::runtime_state_payload_sha256(previous_entry.canonical_payload);
            auto previous_artifact = exported.artifact;
            previous_artifact.schema_generation = host::kRuntimeStateTransferPreviousGeneration;
            const auto migrated = source_owner->migrate_previous(previous_artifact);
            auto imported = target_owner->import_state(profile, integration_slot(), previous_entry,
                                                       previous_artifact, migrated,
                                                       {.high = 450, .low = candidate_low++});
            REQUIRE(imported.transaction != nullptr);
            const auto committed = imported.transaction->commit_with_deadline(20, 100);
            CHECK(committed.phase == host::RuntimeStateOwnerImportTransactionPhase::Committed);
            CHECK(committed.durable);
            imported.transaction.reset();

            if (category == host::RuntimeStateCategory::CompositionProviderSystemGraph) {
                const auto mismatched_profile =
                    host::runtime_state_transfer_profile_from_decoder_matrix(
                        "simulation-kernel-policy-mismatch.v2", 1, plan_sha256,
                        std::string(64, 'b'));
                CHECK_THROWS_AS(
                    (void)target_owner->import_state(mismatched_profile, integration_slot(),
                                                     previous_entry, previous_artifact, migrated,
                                                     {.high = 450, .low = candidate_low++}),
                    std::runtime_error);
            } else if (category == host::RuntimeStateCategory::ExternalSideEffects) {
                auto trailing = migrated;
                trailing.payload.push_back('x');
                trailing.payload_sha256 = host::runtime_state_payload_sha256(trailing.payload);
                CHECK_THROWS_AS((void)target_owner->import_state(
                                    profile, integration_slot(), previous_entry, previous_artifact,
                                    trailing, {.high = 450, .low = candidate_low++}),
                                std::runtime_error);
            } else {
                auto stale_entry = previous_entry;
                ++stale_entry.barrier_sequence;
                stale_entry.canonical_payload = host::runtime_state_canonical_payload(stale_entry);
                stale_entry.canonical_payload_sha256 =
                    host::runtime_state_payload_sha256(stale_entry.canonical_payload);
                CHECK_THROWS_AS((void)target_owner->import_state(
                                    profile, integration_slot(), stale_entry, previous_artifact,
                                    migrated, {.high = 450, .low = candidate_low++}),
                                std::runtime_error);
            }
        }
        source_registry_base.reset();
        target_registry_base.reset();
        source_registry.reset();
        target_registry.reset();
        std::filesystem::remove(source_path, remove_error);
        std::filesystem::remove(target_path, remove_error);
    }

    TEST_CASE("RWR approach warnings rebind all entity references in the destination world") {
        using Bridge = integration::SimulationKernelStateOwnerBridge;
        using json = nlohmann::json;
        SimulationKernel source;
        SimulationKernel target;
        source.reset(71);
        target.reset(72);
        auto owner = source.spawn_unit(Side::Blue, "Aircraft", 0, 0, 5000, 0, 0, 0, 0, 0, 0);
        auto launcher = source.spawn_unit(Side::Red, "Aircraft", 1000, 0, 5000, 0, 0, 0, 0, 0, 0);
        auto inbound = source.spawn_unit(Side::Red, "Aircraft", 500, 0, 5000, 0, 0, 0, 0, 0, 0);
        REQUIRE(owner.is_valid());
        REQUIRE(launcher.is_valid());
        REQUIRE(inbound.is_valid());
        {
            auto lease = source.acquire_world_lease();
            lease.world().entity(launcher.id()).set_name("EWLauncher");
            lease.world().entity(inbound.id()).set_name("EWInbound");
            RWR rwr{};
            rwr.sensitivity_dbm = -82.0;
            rwr.detected_radar_ids = {launcher.id()};
            rwr.locking_radar_ids = {launcher.id()};
            rwr.missile_launch_source_ids = {launcher.id()};
            rwr.is_missile_launch = true;
            rwr.missile_approach_warnings = {{launcher.id(), inbound.id(), 37.5}};
            lease.world().entity(owner.id()).set_name("EWOwner").set<RWR>(rwr);
        }
        // Consume destination ids to distinguish rebinding from retaining source ids.
        {
            auto lease = target.acquire_world_lease();
            for (int index = 0; index < 3; ++index) {
                REQUIRE(lease.world().entity().is_valid());
            }
        }
        const auto current = Bridge::serialize_world(source);
        REQUIRE(Bridge::restore_world(target, {current.begin(), current.end()}));
        // Reimport to exercise recycled, generation-bearing destination ids too.
        REQUIRE(Bridge::restore_world(target, {current.begin(), current.end()}));
        {
            auto lease = target.acquire_world_lease();
            const auto target_owner = lease.world().lookup("EWOwner");
            const auto target_launcher = lease.world().lookup("EWLauncher");
            const auto target_inbound = lease.world().lookup("EWInbound");
            REQUIRE(target_owner.is_valid());
            REQUIRE(target_launcher.is_valid());
            REQUIRE(target_inbound.is_valid());
            CHECK(target_launcher.id() != launcher.id());
            CHECK(target_inbound.id() != inbound.id());
            const auto *rwr = target_owner.get<RWR>();
            REQUIRE(rwr != nullptr);
            CHECK(rwr->sensitivity_dbm == -82.0);
            CHECK(rwr->is_missile_launch);
            REQUIRE(rwr->detected_radar_ids.size() == 1);
            CHECK(rwr->detected_radar_ids.front() == target_launcher.id());
            REQUIRE(rwr->locking_radar_ids.size() == 1);
            CHECK(rwr->locking_radar_ids.front() == target_launcher.id());
            REQUIRE(rwr->missile_launch_source_ids.size() == 1);
            CHECK(rwr->missile_launch_source_ids.front() == target_launcher.id());
            REQUIRE(rwr->missile_approach_warnings.size() == 1);
            const auto &warning = rwr->missile_approach_warnings.front();
            CHECK(warning.source_id == target_launcher.id());
            CHECK(warning.missile_id == target_inbound.id());
            CHECK(warning.bearing_deg == 37.5);
        }
        CHECK(json::parse(Bridge::serialize_world(target)) == json::parse(current));
    }

    TEST_CASE(
        "legacy RWR reflection defaults new warning vectors without retaining live warnings") {
        using Bridge = integration::SimulationKernelStateOwnerBridge;
        using json = nlohmann::json;
        bool launch_warning = true;
        SUBCASE("legacy launch flag set") {
            launch_warning = true;
        }
        SUBCASE("legacy launch flag clear") {
            launch_warning = false;
        }
        SimulationKernel kernel;
        kernel.reset(71);
        auto unit = kernel.spawn_unit(Side::Blue, "Aircraft", 0, 0, 5000, 0, 0, 0, 0, 0, 0);
        REQUIRE(unit.is_valid());
        {
            auto lease = kernel.acquire_world_lease();
            RWR rwr{};
            rwr.sensitivity_dbm = -82.0;
            rwr.detected_radar_ids = {unit.id()};
            rwr.locking_radar_ids = {unit.id()};
            rwr.missile_launch_source_ids = {unit.id()};
            rwr.is_missile_launch = launch_warning;
            rwr.missile_approach_warnings = {{unit.id(), unit.id(), 37.5}};
            lease.world().entity(unit.id()).set_name("EWLegacyRWR").set<RWR>(rwr);
        }
        auto legacy = json::parse(Bridge::serialize_world(kernel));
        bool found_rwr = false;
        for (auto &result : legacy["results"]) {
            if (result["name"] != "EWLegacyRWR") continue;
            found_rwr = true;
            auto &rwr = result["components"]["RWR"];
            REQUIRE(rwr.erase("missile_launch_source_ids") == 1);
            REQUIRE(rwr.erase("missile_approach_warnings") == 1);
        }
        REQUIRE(found_rwr);
        const auto legacy_text = legacy.dump();
        REQUIRE(Bridge::restore_world(kernel, {legacy_text.begin(), legacy_text.end()}));
        {
            auto lease = kernel.acquire_world_lease();
            const auto restored = lease.world().lookup("EWLegacyRWR");
            REQUIRE(restored.is_valid());
            const auto *rwr = restored.get<RWR>();
            REQUIRE(rwr != nullptr);
            CHECK(rwr->sensitivity_dbm == -82.0);
            CHECK(rwr->is_missile_launch == launch_warning);
            REQUIRE(rwr->detected_radar_ids.size() == 1);
            CHECK(rwr->detected_radar_ids.front() == restored.id());
            REQUIRE(rwr->locking_radar_ids.size() == 1);
            CHECK(rwr->locking_radar_ids.front() == restored.id());
            CHECK(rwr->missile_launch_source_ids.empty());
            CHECK(rwr->missile_approach_warnings.empty());
        }
        for (auto &result : legacy["results"]) {
            if (result["name"] != "EWLegacyRWR") continue;
            auto &rwr = result["components"]["RWR"];
            rwr["missile_launch_source_ids"] = json::array();
            rwr["missile_approach_warnings"] = json::array();
        }
        const auto delta = json::diff(legacy, json::parse(Bridge::serialize_world(kernel)));
        INFO(delta.dump());
        CHECK(delta.empty());
    }

    TEST_CASE("legacy sensor reflection imports inline and mounted flags without permitting mixed "
              "RF shapes") {
        using Bridge = runtime::host::integration::SimulationKernelStateOwnerBridge;
        using json = nlohmann::json;
        SimulationKernel kernel;
        kernel.reset(71);
        auto unit = kernel.spawn_unit(Side::Blue, "Aircraft", 0, 0, 5000, 0, 0, 0, 0, 0, 0);
        REQUIRE(unit.is_valid());
        {
            auto lease = kernel.acquire_world_lease();
            auto entity = lease.world().entity(unit.id());
            entity.set_name("EWLegacy");
            auto sensor = make_unit_definition_default_sensor();
            sensor.enable_ducting = true;
            sensor.sea_clutter_enabled = false;
            sensor.bearing_only = true;
            sensor.rf_eirp_watts = sensor.rf_frequency_mhz = sensor.rf_bandwidth_mhz = 0.0;
            entity.set<Sensor>(sensor).set<MountedSensors>({{{sensor, "LegacyMount"}}});
        }
        const auto current = json::parse(Bridge::serialize_world(kernel));
        auto legacy = current;
        for (auto &result : legacy["results"]) {
            if (result["name"] != "EWLegacy") continue;
            auto &components = result["components"];
            const auto legacy_shape = [](json &sensor) {
                sensor.erase("rf_eirp_watts");
                sensor.erase("rf_frequency_mhz");
                sensor.erase("rf_bandwidth_mhz");
                sensor["enforce_radar_horizon"] = true;
                sensor["enable_ducting"] = false;
                sensor["sea_clutter_enabled"] = true;
                sensor["bearing_only"] = false; // Historical padding byte, discarded.
            };
            legacy_shape(components["Sensor"]);
            legacy_shape(components["MountedSensors"]["mounts"][0]["sensor"]);
        }
        const auto legacy_text = legacy.dump();
        REQUIRE(Bridge::restore_world(kernel, {legacy_text.begin(), legacy_text.end()}));
        CHECK(json::parse(Bridge::serialize_world(kernel)) == current);
        // An old field plus new RF fields is ambiguous and rejected atomically.
        for (auto &result : legacy["results"]) {
            if (result["name"] == "EWLegacy")
                result["components"]["Sensor"]["rf_eirp_watts"] = 100.0;
        }
        const auto mixed_text = legacy.dump();
        CHECK_FALSE(Bridge::restore_world(kernel, {mixed_text.begin(), mixed_text.end()}));
        CHECK(json::parse(Bridge::serialize_world(kernel)) == current);
    }

    TEST_CASE("world serialization preserves identically named ChildOf station children across "
              "multiple aircraft without Flecs name collisions") {
        using Bridge = runtime::host::integration::SimulationKernelStateOwnerBridge;
        using json = nlohmann::json;
        const std::string db_path = "examples/config/database";
        SimulationKernel source;
        REQUIRE(source.load_database(db_path));
        source.reset(239);
        const auto blue = source.spawn_unit(Side::Blue, "F-16C_Block50", 0.0, 0.0, 1200.0, 0.0, 0.0,
                                            0.0, 0.0, 180.0, 0.0);
        const auto red = source.spawn_unit(Side::Red, "F-16C_Block50", 0.0, 8000.0, 1200.0, 180.0,
                                           0.0, 0.0, 0.0, -180.0, 0.0);
        REQUIRE(blue.is_valid());
        REQUIRE(red.is_valid());

        const std::string serialized = Bridge::serialize_world(source);
        const auto parsed = json::parse(serialized);
        REQUIRE(parsed.contains("child_of"));
        CHECK(parsed.at("child_of").size() >= 4);

        // Live source aircraft retain their original relative station child names.
        std::size_t blue_station_children = 0;
        std::size_t red_station_children = 0;
        {
            auto lease = source.acquire_world_lease();
            lease.world().entity(blue.id()).children([&](flecs::entity child) {
                const char *cname = ecs_get_name(lease.world().c_ptr(), child.id());
                if (cname != nullptr && std::string(cname).find("F-16C_Block50_Stn_") == 0) {
                    ++blue_station_children;
                }
            });
            lease.world().entity(red.id()).children([&](flecs::entity child) {
                const char *cname = ecs_get_name(lease.world().c_ptr(), child.id());
                if (cname != nullptr && std::string(cname).find("F-16C_Block50_Stn_") == 0) {
                    ++red_station_children;
                }
            });
        }
        CHECK(blue_station_children >= 2);
        CHECK(red_station_children == blue_station_children);

        SimulationKernel target;
        REQUIRE(target.load_database(db_path));
        target.reset(999);
        const std::vector<std::uint8_t> payload(serialized.begin(), serialized.end());
        REQUIRE(Bridge::restore_world(target, payload));
        CHECK(json::parse(Bridge::serialize_world(target)) == parsed);

        // Restored target children regain their exact relative station names under each parent.
        std::size_t restored_station_children = 0;
        {
            auto lease = target.acquire_world_lease();
            lease.world().query<SimObject, Munition>().each(
                [&](flecs::entity child, const SimObject &, const Munition &) {
                    const char *cname = ecs_get_name(lease.world().c_ptr(), child.id());
                    if (cname != nullptr && std::string(cname).find("F-16C_Block50_Stn_") == 0 &&
                        ecs_get_target(lease.world().c_ptr(), child.id(), EcsChildOf, 0) != 0) {
                        ++restored_station_children;
                    }
                });
        }
        CHECK(restored_station_children == blue_station_children + red_station_children);
    }

    TEST_CASE("world serialization clears destroyed entity track references while rejecting live "
              "non-SimObject escapes and fabricated ids") {
        using Bridge = runtime::host::integration::SimulationKernelStateOwnerBridge;
        using json = nlohmann::json;
        SimulationKernel source;
        source.reset(239);
        const auto blue = source.spawn_unit(Side::Blue, "Aircraft", 0.0, 0.0, 1200.0, 0.0, 0.0, 0.0,
                                            0.0, 180.0, 0.0);
        const auto ephemeral = source.spawn_unit(Side::Red, "Aircraft", 0.0, 5000.0, 1200.0, 180.0,
                                                 0.0, 0.0, 0.0, -180.0, 0.0);
        REQUIRE(blue.is_valid());
        REQUIRE(ephemeral.is_valid());
        Detection track{};
        track.target_id = ephemeral.id();
        track.range = 5000.0;
        track.signal_strength = 1.0;
        source.set_contact_list(blue.id(), {track});
        {
            auto lease = source.acquire_world_lease();
            lease.world().entity(ephemeral.id()).destruct();
        }

        const std::string serialized = Bridge::serialize_world(source);
        SimulationKernel target;
        target.reset(999);
        const std::vector<std::uint8_t> payload(serialized.begin(), serialized.end());
        REQUIRE(Bridge::restore_world(target, payload));
        CHECK(json::parse(Bridge::serialize_world(target)) == json::parse(serialized));

        // A live entity outside SimObject transfer closure must still fail closed.
        std::uint64_t non_sim_id = 0;
        {
            auto lease = source.acquire_world_lease();
            non_sim_id = lease.world().entity().id();
        }
        track.target_id = non_sim_id;
        source.set_contact_list(blue.id(), {track});
        CHECK_THROWS_AS((void)Bridge::serialize_world(source), std::runtime_error);

        // An out-of-range fabricated entity id must still fail closed.
        track.target_id = 999999999ULL;
        source.set_contact_list(blue.id(), {track});
        CHECK_THROWS_AS((void)Bridge::serialize_world(source), std::runtime_error);
    }

} // TEST_SUITE
