#include "core/engine/world_batch_runtime.h"
#include "core/engine/parallel_for_index.h"
#include "core/engine/testing/simulation_kernel_composition_test_access.h"
#include "core/engine/testing/world_batch_runtime_test_access.h"
#include "runtime/contracts/composition/resolved_execution_plan.v1.generated.h"
#include "runtime/contracts/platform_capability_contracts.h"
#include "components/basic/common.h"
#include "components/basic/stable_identity.h"
#include "components/command/common/mission_command_control_state.h"
#include "components/systems/data_link.h"
#include "components/systems/sensor.h"
#include "components/domains/naval/combat/weapon_naval.h"
#include "components/visual/visual_sensor.h"
#include "gpu/gpu_world_batch_visual_binding_compatibility.h"
#include "runtime/facade/runtime_facade.h"
#include "runtime/facade/internal/testing/runtime_facade_test_access.h"

#include <doctest/doctest.h>

#include <atomic>
#include <cmath>
#include <condition_variable>
#include <functional>
#include <limits>
#include <mutex>
#include <stdexcept>
#include <tuple>
#include <type_traits>
#include <utility>

static_assert(!std::is_polymorphic_v<WorldBatchRuntime>,
              "WorldBatchRuntime compatibility ABI must remain non-polymorphic");

namespace {
TypedPlatformSpawnRequest owner_backed_typed_request(WorldBatchRuntime &runtime) {
    namespace platform = runtime::platform_capabilities;
    TypedPlatformSpawnRequest request{};
    request.world_index = 0;
    request.side = Side::Blue;
    request.request_id = "owner-backed-typed-spawn";
    request.source_type_name = "Aircraft";
    request.z = 1000.0;
    request.resolved_spawn_plan = runtime.resolve_factory_platform_spawn_plan(0, "Aircraft");
    request.resolved_spawn_plan.source_request_kind =
        std::string(platform::kPlatformSpawnRequestKindTypedPlatformRequest);
    request.resolved_spawn_plan.materialization_strategy =
        std::string(platform::kPlatformMaterializationStrategyResolvedSpawnBridge);
    request.resolved_spawn_plan.type_name_projection_preserved = false;
    auto &bundle = request.capability_bundle;
    const auto &plan = request.resolved_spawn_plan;
    bundle.bundle_id = plan.capability_bundle_id;
    bundle.source_type_name = plan.source_type_name;
    bundle.capabilities = plan.resolved_capabilities;
    bundle.template_evidence_ref = plan.template_evidence_ref;
    bundle.evidence_refs = plan.evidence_refs;
    bundle.type_name_projection_preserved = false;
    request.facade_evidence_refs = {"native.owner-backed-fixture"};
    request.type_name_projection_preserved = false;
    return request;
}
} // namespace

TEST_SUITE("world_batch_runtime") {

    TEST_CASE("committed World steps use actual per-owner reset and advance boundaries") {
        WorldBatchRuntime runtime(2);
        CHECK(runtime.committed_world_step_index(0) == 0);
        CHECK(runtime.committed_world_step_index(1) == 0);

        runtime.world_raw_quarantine(0).set_time_step(0.25);
        runtime.world_raw_quarantine(1).set_time_step(0.125);
        runtime.step_worlds({1});
        CHECK(runtime.committed_world_step_index(0) == 0);
        CHECK(runtime.committed_world_step_index(1) == 1);

        runtime.step_world_isolated(0);
        runtime.step_batch();
        CHECK(runtime.committed_world_step_index(0) == 2);
        CHECK(runtime.committed_world_step_index(1) == 2);
        CHECK(runtime.world_elapsed_simulation_time_seconds(0) == 0.5);
        CHECK(runtime.world_elapsed_simulation_time_seconds(1) == 0.25);

        const auto prior_generation =
            runtime.world_raw_quarantine(1).native_runtime_world_generation();
        runtime.reset_world(0, 66);
        CHECK(runtime.committed_world_step_index(0) == 0);
        CHECK(runtime.committed_world_step_index(1) == 2);
        runtime.resize(1);
        runtime.resize(2);
        CHECK(runtime.committed_world_step_index(0) == 0);
        CHECK(runtime.committed_world_step_index(1) == 0);
        CHECK(runtime.world_raw_quarantine(1).native_runtime_world_generation() !=
              prior_generation);
        runtime.step_batch();
        runtime.reset_batch({1, 2});
        CHECK(runtime.committed_world_step_index(0) == 0);
        CHECK(runtime.committed_world_step_index(1) == 0);
    }

    TEST_CASE("geometry reads actual selected owner without acquiring raw World lease") {
        WorldBatchRuntime runtime(2);
        auto &source = runtime.world_raw_quarantine(0);
        const auto generation = source.native_runtime_world_generation();
        source.set_terrain_type("flat");
        source.set_geodetic_anchor(12.5, 123.0, 6.0);
        source.set_wind(7.0, -30.0, -1.5);
        source.set_sun_direction(-40.0, 27.0);
        source.set_maritime_state(0.0, 390.0, 5.5);
        source.clear_zones();
        source.add_zone("garden", 3.0, -2.0, 6.0, 7.0, 31.0, 3);
        source.add_zone("path", 4.0, 1.0, 2.0, 3.0, 12.0, 0);
        const auto prior_step = runtime.committed_world_step_index(0);
        const auto read = runtime.read_world_geometry(0, generation);
        CHECK(read.flat_terrain);
        CHECK(read.frame_anchor.latitude_deg == 12.5);
        CHECK(read.frame_anchor.longitude_deg == 123.0);
        CHECK(read.frame_anchor.height_m == 6.0);
        CHECK(read.wind_speed_mps == 7.0);
        CHECK(read.wind_dir_from_deg == 330.0);
        CHECK(read.wind_shear_mps_per_km == -1.5);
        CHECK(read.sun_azimuth_deg == 320.0);
        CHECK(read.sun_elevation_deg == 27.0);
        CHECK(read.maritime_configured); // explicit calm sea is an override
        CHECK(read.sea_state == 0.0);
        CHECK(read.wave_heading_deg == 30.0);
        CHECK(read.wave_period_s == 5.5);
        CHECK_FALSE(read.thermocline_configured);
        REQUIRE(read.zones.size() == 2);
        // The maintained provider keeps higher-priority surfaces first, not
        // necessarily authored insertion order.
        CHECK(read.zones[0].name == "path");
        CHECK(read.zones[1].name == "garden");
        CHECK(read.zones[1].world_index == 0);
        CHECK(read.zones[1].x == 3.0);
        CHECK(read.zones[1].y == -2.0);
        CHECK(read.zones[1].width == 6.0);
        CHECK(read.zones[1].length == 7.0);
        CHECK(read.zones[1].heading == 31.0);
        CHECK(read.zones[1].surface_type == 3);
        CHECK(runtime.committed_world_step_index(0) == prior_step);
        const auto sibling = runtime.read_world_geometry(
            1, runtime.world_raw_quarantine(1).native_runtime_world_generation());
        CHECK(sibling.zones.empty());
        CHECK_FALSE(sibling.maritime_configured);
        CHECK(sibling.wind_speed_mps != read.wind_speed_mps);
        CHECK(sibling.sun_azimuth_deg != read.sun_azimuth_deg);
        CHECK(sibling.frame_anchor.latitude_deg == geodesy::kDefaultGeodeticAnchor.latitude_deg);
        CHECK(sibling.frame_anchor.longitude_deg == geodesy::kDefaultGeodeticAnchor.longitude_deg);
        source.set_geodetic_anchor(13.5, -27.0, 8.0);
        source.set_wind(8.0, 90.0, 1.0);
        source.clear_maritime_state();
        const auto updated = runtime.read_world_geometry(0, generation);
        CHECK(updated.frame_anchor.latitude_deg == 13.5);
        CHECK(updated.wind_speed_mps == 8.0);
        CHECK_FALSE(updated.maritime_configured);
        CHECK(read.wind_speed_mps == 7.0);
        CHECK(read.maritime_configured);
        CHECK(read.frame_anchor.latitude_deg == 12.5); // detached previous observation
        {
            auto lease = source.acquire_world_lease();
            CHECK_THROWS_AS(runtime.read_world_geometry(0, generation), std::logic_error);
        }
        runtime.reset_world(0, 73);
        CHECK_THROWS_AS(runtime.read_world_geometry(0, generation), std::invalid_argument);
        CHECK(read.zones[1].name == "garden"); // detached, not a live handle
    }

    TEST_CASE("raw World access invalidates committed step evidence until a fresh reset") {
        SimulationKernel kernel;
        CHECK(kernel.committed_world_step_index() == 0);
        kernel.step();
        CHECK(kernel.committed_world_step_index() == 1);
        {
            auto lease = kernel.acquire_world_lease();
            auto moved_lease = std::move(lease);
            CHECK_FALSE(kernel.committed_world_step_index().has_value());
            // Reentrant owner access cannot certify a new lineage while
            // another raw capability remains live under the recursive lock.
            kernel.reset(42);
            CHECK_FALSE(kernel.committed_world_step_index().has_value());
        }
        kernel.step();
        CHECK_FALSE(kernel.committed_world_step_index().has_value());
        kernel.reset(42);
        CHECK(kernel.committed_world_step_index() == 0);
        {
            auto lease = std::as_const(kernel).acquire_world_lease();
            CHECK_FALSE(kernel.committed_world_step_index().has_value());
        }
        kernel.reset(42);
        CHECK(kernel.committed_world_step_index() == 0);

        kernel.restore_exact_replay_world_time(2.0);
        CHECK_FALSE(kernel.committed_world_step_index().has_value());
        kernel.reset(42);
        kernel.begin_exact_stage_trace_frame();
        kernel.end_exact_stage_trace_frame();
        CHECK_FALSE(kernel.committed_world_step_index().has_value());
    }

    TEST_CASE("native branch retires when stepping fails after pilot action publication") {
        RuntimeFacade facade(1);
        BatchWorldSetupRequest setup{};
        WorldSpawnRequest spawn{};
        spawn.type_name = "Aircraft";
        spawn.entity_name = "BranchFault";
        spawn.is_agent = true;
        spawn.z = 3000.0;
        spawn.vx = 150.0;
        setup.spawn_requests = {spawn};
        const auto result = facade.apply_world_setup(setup);
        REQUIRE(result.entity_ids.size() == 1);
        auto branch = facade.fork_native_branch(0, std::string(64, 'a'), 2);
        REQUIRE(branch != nullptr);
        const auto parent_before = facade.native_snapshot_facts();
        auto &kernel =
            runtime::facade::testing::RuntimeFacadeTestAccess::native_branch_kernel(*branch);
        unsigned published = 0;
        {
            auto lease = kernel.acquire_world_lease();
            lease.world().observer<PilotAction>().event(flecs::OnSet).each([&](PilotAction &) {
                ++published;
            });
        }
        // The existing trace guard rejects the native step after the command
        // write. Keep the fixture paired; no exception unwinds through Flecs.
        struct TraceFrame {
            SimulationKernel &kernel;
            explicit TraceFrame(SimulationKernel &value) : kernel(value) {
                kernel.begin_exact_stage_trace_frame();
            }
            ~TraceFrame() { kernel.end_exact_stage_trace_frame(); }
        } trace_frame(kernel);
        WorldPilotActionAssignment action{};
        action.entity_id = result.entity_ids.front();
        action.action.active = true;
        CHECK_FALSE(branch->step_pilot_actions({action}));
        CHECK(published == 1);
        CHECK_FALSE(branch->valid());
        CHECK_FALSE(branch->snapshot_facts().well_formed());
        CHECK(branch->checkpoint() == nullptr);
        CHECK(branch->fork_native_branch(std::string(64, 'b'), 1) == nullptr);
        CHECK_FALSE(branch->step_pilot_actions({action}));
        CHECK(published == 1);
        CHECK(facade.native_snapshot_facts() == parent_before);
    }

    TEST_CASE("world batch launch copies recorded ammo delta and rejects unsupported selectors") {
        WorldBatchRuntime runtime(1);
        REQUIRE(runtime.load_database("examples/config/database"));
        runtime.reset_batch({423});

        const auto shooter = runtime.world_raw_quarantine(0).spawn_unit(
            Side::Blue, "DDG-51_Flight_I_USS_Arleigh_Burke", 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0,
            0.0);
        const auto target = runtime.world_raw_quarantine(0).spawn_unit(
            Side::Red, "Aircraft", 0.0, 8000.0, 3000.0, 180.0, 0.0, 0.0, 0.0, -180.0, 0.0);
        REQUIRE(shooter.is_valid());
        REQUIRE(target.is_valid());
        {
            auto lease = runtime.world_raw_quarantine(0).acquire_world_lease();
            auto entity = lease.world().entity(shooter.id());
            auto *weapons = entity.get_mut<NavalWeaponSystem>();
            REQUIRE(weapons != nullptr);
            REQUIRE_FALSE(weapons->mounts.empty());
            auto &vls = weapons->mounts.front();
            vls.ammo_per_shot = 3;
            vls.ready_count = 6;
            vls.cooldown_s = 0.0;
            vls.consumes_ready_count = true;
        }

        Detection track{};
        track.target_id = target;
        track.range = 8000.0;
        track.signal_strength = 1.0;
        track.local_sensor_hit = true;
        runtime.world_raw_quarantine(0).set_contact_list(shooter.id(), {track});

        LaunchRequest request{};
        request.request_id = 42301;
        request.shooter = EngagementEntityRef{0, shooter.id()};
        request.target_entity = EngagementEntityRef{0, target.id()};
        request.has_target_entity = true;
        request.requested_munition_family = "missile";

        const auto events = runtime.apply_launch_requests_batch({request});
        REQUIRE(events.size() == 1);
        CHECK(events.front().accepted);
        CHECK(events.front().ammo_delta == -3);
        CHECK(events.front().has_spawned_munition);
        {
            auto lease = runtime.world_raw_quarantine(0).acquire_world_lease();
            const auto *weapons = lease.world().entity(shooter.id()).get<NavalWeaponSystem>();
            REQUIRE(weapons != nullptr);
            CHECK(weapons->mounts.front().ready_count == 3);
        }

        // ammo_per_shot describes the recorded resource delta. The independent
        // consumes_ready_count flag controls whether the mount's ready queue is
        // decremented by that shot.
        {
            auto lease = runtime.world_raw_quarantine(0).acquire_world_lease();
            auto *weapons = lease.world().entity(shooter).get_mut<NavalWeaponSystem>();
            REQUIRE(weapons != nullptr);
            weapons->mounts.front().ammo_per_shot = 2;
            weapons->mounts.front().consumes_ready_count = false;
        }
        LaunchRequest non_consuming = request;
        non_consuming.request_id = 42304;
        const auto non_consuming_events = runtime.apply_launch_requests_batch({non_consuming});
        REQUIRE(non_consuming_events.size() == 1);
        CHECK(non_consuming_events.front().accepted);
        CHECK(non_consuming_events.front().ammo_delta == -2);
        {
            auto lease = runtime.world_raw_quarantine(0).acquire_world_lease();
            const auto *weapons = lease.world().entity(shooter.id()).get<NavalWeaponSystem>();
            REQUIRE(weapons != nullptr);
            CHECK(weapons->mounts.front().ready_count == 3);
        }

        LaunchRequest unsupported = request;
        unsupported.request_id = 42302;
        unsupported.mount_id = "forward_vls_sam";
        unsupported.station_id = "naval:vls";
        const auto rejected = runtime.apply_launch_requests_batch({unsupported});
        REQUIRE(rejected.size() == 1);
        CHECK_FALSE(rejected.front().accepted);
        CHECK(rejected.front().rejection_reason == "unsupported_mount_id");

        LaunchRequest unsupported_family = request;
        unsupported_family.request_id = 42303;
        unsupported_family.requested_munition_family = "gun_5in";
        const auto rejected_family = runtime.apply_launch_requests_batch({unsupported_family});
        REQUIRE(rejected_family.size() == 1);
        CHECK_FALSE(rejected_family.front().accepted);
        CHECK(rejected_family.front().rejection_reason == "unsupported_munition_family");
    }

    TEST_CASE("world batch applies gravity without an active command") {
        WorldBatchRuntime runtime(1);
        BatchWorldSetupRequest setup{};
        setup.seeds = {42};
        setup.time_steps = {0.05};
        WorldSpawnRequest spawn{};
        spawn.world_index = 0;
        spawn.side = Side::Blue;
        spawn.type_name = "Aircraft";
        spawn.entity_name = "GravityNoCommand";
        spawn.is_agent = false;
        spawn.z = 1000.0;
        setup.spawn_requests = {spawn};
        const auto entity_ids = runtime.apply_world_setup_batch(
            setup.seeds, {}, {{0, 0.0, 0.0, 0.0}}, {}, setup.spawn_requests, setup.time_steps);
        REQUIRE(entity_ids.size() == 1);

        // Use the quarantine seam only to prepare the missing-input fixture;
        // WorldBatchRuntime remains the execution and observation owner.
        auto &kernel = runtime.world_raw_quarantine(0);
        {
            auto lease = kernel.acquire_world_lease();
            const auto entity = lease.world().entity(entity_ids.front());
            REQUIRE(entity.is_valid());
            auto *control = entity.get_mut<MissionCommandControlState>();
            REQUIRE(control != nullptr);
            *control = MissionCommandControlState{};
        }
        constexpr double gravity = 9.80665;
        constexpr double dt = 0.05;
        runtime.step_batch();
        const auto observations = runtime.get_agent_observations_batch({{0, entity_ids.front()}});
        REQUIRE(observations.size() == 1);
        CHECK(observations.front().vz == doctest::Approx(-gravity * dt));
        CHECK(observations.front().z == doctest::Approx(1000.0 - 0.5 * gravity * dt * dt));
    }

    TEST_CASE("factory plan query uses the native owner without mutation") {
        WorldBatchRuntime runtime(1);

        const auto aircraft = runtime.resolve_factory_platform_spawn_plan(0, "Aircraft");
        CHECK(aircraft.admitted);
        CHECK(aircraft.source_type_name == "Aircraft");
        CHECK(aircraft.type_name_projection_preserved);
        CHECK(
            runtime::platform_capabilities::validate_resolved_platform_spawn_plan(aircraft).valid);

        const auto missing = runtime.resolve_factory_platform_spawn_plan(0, "Missing_Type");
        CHECK_FALSE(missing.admitted);
        CHECK(missing.rejection_reason == "resolved_platform_spawn_plan_type_name_not_found");
        CHECK(runtime.batch_healthy());
    }

    TEST_CASE("maintained stage manifest query returns the native owner snapshot") {
        WorldBatchRuntime runtime(1);

        const auto manifests = runtime.maintained_stage_node_manifests();
        REQUIRE(manifests.size() >= 3);
        CHECK(std::none_of(manifests.begin(), manifests.end(), [](const auto &manifest) {
            return manifest.facade_visibility ==
                       runtime::scheduler::kFacadeVisibilityAdapterProjection ||
                   manifest.facade_visibility ==
                       runtime::scheduler::kFacadeVisibilityDiagnosticsOnly;
        }));
        const auto it = std::find_if(manifests.begin(), manifests.end(), [](const auto &manifest) {
            return manifest.node_id == "fire_control_launch.v1";
        });
        REQUIRE(it != manifests.end());
        CHECK(it->owner_module == "src/core/engine/simulation_kernel_weapon_api.cpp");
        CHECK(runtime::scheduler::validate_stage_node_manifest_registry(manifests).valid);
        CHECK(runtime.batch_healthy());
    }

    TEST_CASE("batch worker launch failure fences exports and failed recovery until reset") {
        for (const std::size_t world_count : {std::size_t{3}, std::size_t{4}}) {
            for (const std::size_t failed_launch : {std::size_t{0}, std::size_t{1}}) {
                WorldBatchRuntime batch(world_count);
                batch.set_worker_threads(world_count);
                std::atomic<std::size_t> launch_count{0};
                std::atomic<std::size_t> finished_count{0};
                auto clock = [&](std::size_t index) {
                    auto lease = batch.world_raw_quarantine(index).acquire_world_lease();
                    return ecs_get_world_info(lease.world().c_ptr())->world_time_total;
                };
                WorldBatchRuntimeTestAccess::set_worker_thread_factory(
                    batch, [&](std::function<void()> task) -> std::jthread {
                        if (launch_count.fetch_add(1) == failed_launch) {
                            throw std::runtime_error("injected batch worker launch failure");
                        }
                        return std::jthread([&, task = std::move(task)] {
                            task();
                            finished_count.fetch_add(1);
                        });
                    });
                CHECK_THROWS_WITH(batch.step_batch(), "injected batch worker launch failure");
                CHECK(launch_count.load() == failed_launch + 1);
                CHECK(finished_count.load() == failed_launch);
                CHECK_FALSE(batch.batch_healthy());
                const auto failed_generation = batch.batch_generation();
                CHECK(batch.batch_failure_reason() == "injected batch worker launch failure");
                CHECK((clock(0) > 0.0) == (failed_launch == 1));
                for (std::size_t index = 1; index < world_count; ++index) {
                    CHECK(clock(index) == 0.0);
                }
                // Clocks are diagnostics, never per-world commit/rollback evidence.
                CHECK_THROWS_AS(batch.step_batch(), std::logic_error);
                CHECK_THROWS_AS((void)batch.composition_diagnostics(), std::logic_error);
                CHECK_THROWS_AS(batch.get_agent_observations_batch({}), std::logic_error);
                CHECK(launch_count.load() == failed_launch + 1);
                // A recovery launch exception also leaves the generation fenced.
                WorldBatchRuntimeTestAccess::set_worker_thread_factory(
                    batch, [](std::function<void()>) -> std::jthread {
                        throw std::runtime_error("injected recovery launch failure");
                    });
                CHECK_THROWS_WITH(batch.reset_batch({31}), "injected recovery launch failure");
                CHECK_FALSE(batch.batch_healthy());
                CHECK_THROWS_AS(batch.step_batch(), std::logic_error);
                WorldBatchRuntimeTestAccess::set_worker_thread_factory(batch, {});
                REQUIRE_NOTHROW(batch.reset_batch({31}));
                CHECK(batch.batch_healthy());
                CHECK(batch.batch_generation() == failed_generation + 1);
                CHECK(batch.batch_failure_reason().empty());
                for (std::size_t index = 0; index < world_count; ++index) {
                    CHECK(clock(index) == 0.0);
                }
                CHECK_NOTHROW(batch.step_batch());
                CHECK_NOTHROW((void)batch.composition_diagnostics());
            }
        }
    }

    TEST_CASE("worker launch failure joins already started workers before propagating") {
        std::atomic<std::size_t> launch_count{0};
        std::atomic<bool> worker_finished{false};
        auto thread_factory = [&](std::function<void()> task) -> std::jthread {
            if (launch_count.fetch_add(1) == 1) {
                throw std::runtime_error("injected worker launch failure");
            }
            return std::jthread(std::move(task));
        };

        CHECK_THROWS_AS(
            runtime::detail::parallel_for_index(
                4, 4, [&](std::size_t) { worker_finished.store(true, std::memory_order_release); },
                thread_factory),
            std::runtime_error);
        CHECK(worker_finished.load(std::memory_order_acquire));
        CHECK(launch_count.load() == 2);
    }

    TEST_CASE("state-mutating batch failure is fail-closed until reset") {
        for (const std::size_t worker_threads : {std::size_t{1}, std::size_t{2}}) {
            WorldBatchRuntime runtime(2);
            runtime.set_worker_threads(worker_threads);
            runtime.world_raw_quarantine(1).begin_exact_stage_trace_frame();

            CHECK(runtime.batch_healthy());
            CHECK_THROWS_AS(runtime.step_batch(), std::logic_error);
            CHECK_FALSE(runtime.batch_healthy());
            const auto failed_generation = runtime.batch_generation();
            CHECK(runtime.batch_failure_reason().find("exact-stage trace frame") !=
                  std::string::npos);

            // The failed batch cannot be retried as if all worlds had advanced.
            CHECK_THROWS_AS(runtime.step_batch(), std::logic_error);

            runtime.world_raw_quarantine(1).end_exact_stage_trace_frame();
            CHECK_NOTHROW(runtime.reset_batch({11, 17}));
            CHECK(runtime.batch_healthy());
            CHECK(runtime.batch_generation() == failed_generation + 1);
            CHECK(runtime.batch_failure_reason().empty());
            CHECK_NOTHROW(runtime.step_batch());
        }
    }

    TEST_CASE("fatal reset rejects before changing any world or replacing failure evidence") {
        for (const std::size_t worker_threads : {std::size_t{1}, std::size_t{3}}) {
            WorldBatchRuntime runtime(3);
            runtime.set_worker_threads(worker_threads);
            runtime.reset_batch({11, 17, 23});
            for (std::size_t index = 0; index < runtime.world_count(); ++index) {
                auto lease = runtime.world_raw_quarantine(index).acquire_world_lease();
                lease.world().entity("FatalResetMarker").add<SimObject>();
            }
            using Facts = std::tuple<std::uint64_t, std::uint64_t, double, double, std::int64_t,
                                     bool, std::string>;
            auto facts = [&] {
                std::vector<Facts> result;
                for (std::size_t index = 0; index < runtime.world_count(); ++index) {
                    auto &kernel = runtime.world_raw_quarantine(index);
                    const auto rng =
                        SimulationKernelCompositionTestAccess::rng_state_for_testing(kernel);
                    auto lease = kernel.acquire_world_lease();
                    const auto *identity = lease.world().get<StableIdentityState>();
                    REQUIRE(identity != nullptr);
                    const auto *clock = ecs_get_world_info(lease.world().c_ptr());
                    result.emplace_back(identity->episode_seed, identity->next_serial,
                                        clock->world_time_total, clock->world_time_total_raw,
                                        clock->frame_count_total,
                                        lease.world().lookup("FatalResetMarker").is_alive(), rng);
                }
                return result;
            };
            // This fixture owns a paired defer scope; no C++ exception escapes a
            // Flecs callback. Only that test-owned scope is closed at teardown.
            struct PairedDeferScope {
                SimulationKernel &kernel;
                explicit PairedDeferScope(SimulationKernel &value) : kernel(value) {
                    auto lease = kernel.acquire_world_lease();
                    lease.world().defer_begin();
                }
                ~PairedDeferScope() {
                    auto lease = kernel.acquire_world_lease();
                    lease.world().defer_end();
                }
            } deferred(runtime.world_raw_quarantine(1));
            CHECK_THROWS_AS(runtime.step_batch(), std::logic_error);
            REQUIRE_FALSE(runtime.batch_healthy());
            REQUIRE(runtime.batch_requires_host_recreate());
            const auto generation = runtime.batch_generation();
            const auto failure = runtime.batch_failure_reason();
            const auto before = facts();
            // Input rejection retains its existing preflight precedence.
            CHECK_THROWS_AS(runtime.reset_batch({101, 103}), std::invalid_argument);
            CHECK(facts() == before);
            for (unsigned attempt = 0; attempt < 2; ++attempt) {
                CHECK_THROWS_AS(runtime.reset_batch({101, 103, 107}), std::logic_error);
                CHECK(facts() == before);
                CHECK(runtime.batch_failure_reason() == failure);
                CHECK(runtime.batch_generation() == generation);
                CHECK_FALSE(runtime.batch_healthy());
                CHECK(runtime.batch_requires_host_recreate());
                CHECK_THROWS_AS(runtime.step_batch(), std::logic_error);
            }
        }
    }

    TEST_CASE("mixed world advancement remains diagnostic until explicit generation reset") {
        for (const std::size_t world_count : {std::size_t{3}, std::size_t{4}}) {
            for (const std::size_t worker_threads : {std::size_t{1}, std::size_t{2}, world_count}) {
                WorldBatchRuntime runtime(world_count);
                runtime.set_worker_threads(worker_threads);
                auto clock = [&](std::size_t index) {
                    auto lease = runtime.world_raw_quarantine(index).acquire_world_lease();
                    return ecs_get_world_info(lease.world().c_ptr())->world_time_total;
                };
                runtime.world_raw_quarantine(1).begin_exact_stage_trace_frame();
                // The trace probe opens a Flecs frame and advances its clock.
                // Isolate that probe mutation from the subsequent batch call.
                const double fault_world_clock_before_step = clock(1);
                CHECK_THROWS_AS(runtime.step_batch(), std::logic_error);
                CHECK_FALSE(runtime.batch_healthy());
                // The first chunk advances world 0 before world 1 throws. Other
                // chunks finish in parallel; serial execution leaves 2+ skipped.
                CHECK(clock(0) > 0.0);
                CHECK(clock(1) == fault_world_clock_before_step);
                for (std::size_t index = 2; index < world_count; ++index) {
                    CHECK((clock(index) > 0.0) == (worker_threads > 1));
                }
                // None of these clock observations proves effect commit or
                // rollback. Maintained exports must not publish a valid batch.
                CHECK_THROWS_AS((void)runtime.composition_diagnostics(), std::logic_error);
                CHECK_THROWS_AS(runtime.get_agent_observations_batch({}), std::logic_error);
                CHECK_THROWS_AS(runtime.resize(world_count + 1), std::logic_error);
                CHECK(runtime.world_count() == world_count);
                CHECK_THROWS_AS(runtime.reset_batch({11, 17}), std::invalid_argument);
                CHECK_FALSE(runtime.batch_healthy());
                runtime.world_raw_quarantine(1).end_exact_stage_trace_frame();
                REQUIRE_NOTHROW(runtime.reset_batch({23}));
                CHECK(runtime.batch_healthy());
                for (std::size_t index = 0; index < world_count; ++index) {
                    CHECK(clock(index) == 0.0);
                }
                CHECK_NOTHROW(runtime.step_batch());
            }
        }
    }

    TEST_CASE("batch reset and setup resolve documented effective seeds") {
        WorldBatchRuntime runtime(4);
        auto effective_seed = [&](std::size_t index) {
            auto lease = runtime.world_raw_quarantine(index).acquire_world_lease();
            const auto *state = lease.world().get<StableIdentityState>();
            REQUIRE(state != nullptr);
            return state->episode_seed;
        };
        const std::vector<std::vector<std::uint32_t>> modes{
            {}, {11}, {11, 22, 33, 44}, {UINT32_MAX}};
        const std::vector<std::vector<std::uint32_t>> expected{
            {42, 43, 44, 45}, {11, 12, 13, 14}, {11, 22, 33, 44}, {UINT32_MAX, 0, 1, 2}};
        for (std::size_t mode = 0; mode < modes.size(); ++mode) {
            runtime.reset_batch(modes[mode]);
            for (std::size_t i = 0; i < 4; ++i)
                CHECK(effective_seed(i) == expected[mode][i]);
            runtime.apply_world_setup_batch(modes[mode], {}, {}, {}, {});
            for (std::size_t i = 0; i < 4; ++i)
                CHECK(effective_seed(i) == expected[mode][i]);
        }
    }

    TEST_CASE("unsupported seed counts reject reset and setup before any mutation") {
        WorldBatchRuntime runtime(4);
        runtime.set_worker_threads(4);
        runtime.reset_batch({11, 22, 33, 44});
        std::vector<flecs::entity> entities;
        for (std::size_t i = 0; i < 4; ++i) {
            auto &world = runtime.world_raw_quarantine(i);
            world.set_time_step(0.2);
            entities.push_back(
                world.spawn_unit(Side::Blue, "Aircraft", 0, 0, 1000, 0, 0, 0, 0, 0, 0));
        }
        for (const auto &invalid : std::vector<std::vector<std::uint32_t>>{
                 {11, 22}, {11, 22, 33}, {11, 22, 33, 44, 55}}) {
            CHECK_THROWS_AS(runtime.reset_batch(invalid), std::invalid_argument);
            CHECK_THROWS_AS(runtime.apply_world_setup_batch(invalid, {}, {}, {}, {}, {0.1}),
                            std::invalid_argument);
            for (std::size_t i = 0; i < 4; ++i) {
                auto lease = runtime.world_raw_quarantine(i).acquire_world_lease();
                CHECK(lease.world().get<StableIdentityState>()->episode_seed == (i + 1) * 11);
                CHECK(entities[i].is_alive());
                CHECK(runtime.world_time_step(i) == 0.2);
            }
        }
        WorldBatchRuntime single(1);
        CHECK_THROWS_AS(single.reset_batch({11, 22}), std::invalid_argument);
        WorldBatchRuntime empty(0);
        CHECK_NOTHROW(empty.reset_batch({}));
        CHECK_NOTHROW(empty.reset_batch({11}));
        CHECK_THROWS_AS(empty.reset_batch({11, 22}), std::invalid_argument);
    }

    TEST_CASE("full setup restores canonical timestep for absent native values") {
        WorldBatchRuntime runtime(2);
        const double default_dt = SimulationKernel::kDefaultTimeStepS;
        CHECK(runtime.world_time_step(0) == default_dt);
        for (const auto &values :
             std::vector<std::vector<double>>{{0.2, 0.3}, {}, {0.0}, {0.2, 0.3}}) {
            runtime.apply_world_setup_batch({11, 17}, {}, {}, {}, {}, values);
            for (std::size_t i = 0; i < 2; ++i) {
                CHECK(runtime.world_time_step(i) == (values.size() == 2 ? values[i] : default_dt));
            }
        }
        runtime.apply_world_layout(0, 17, "flat", 0, 0, 0, false, 0, 0, 8, {}, {});
        CHECK(runtime.world_time_step(0) == default_dt);
        CHECK(runtime.world_time_step(1) == 0.3);
    }

    TEST_CASE("invalid setup timesteps reject before changing or resetting any world") {
        WorldBatchRuntime runtime(2);
        runtime.apply_world_setup_batch({11, 17}, {}, {}, {}, {}, {0.2, 0.3});
        auto &world = runtime.world_raw_quarantine(0);
        const auto entity = world.spawn_unit(Side::Blue, "Aircraft", 0, 0, 1000, 0, 0, 0, 0, 0, 0);
        REQUIRE(entity.is_alive());
        for (double invalid : {-0.1, std::numeric_limits<double>::quiet_NaN(),
                               std::numeric_limits<double>::infinity()}) {
            CHECK_THROWS_AS(
                runtime.apply_world_setup_batch({11, 17}, {}, {}, {}, {}, {0.1, invalid}),
                std::invalid_argument);
            CHECK_THROWS_AS(runtime.apply_world_layout(0, 17, "flat", 0, 0, 0, false, 0, 0, 8, {},
                                                       {}, {invalid}),
                            std::invalid_argument);
            CHECK(runtime.world_time_step(0) == 0.2);
            CHECK(runtime.world_time_step(1) == 0.3);
            CHECK(entity.is_alive());
        }
        CHECK_THROWS_AS(runtime.apply_world_setup_batch({}, {}, {}, {}, {}, {0.1, 0.2, 0.3}),
                        std::invalid_argument);
        CHECK(entity.is_alive());
    }

    TEST_CASE("layout failure after timestep mutation fail-closes the batch") {
        WorldBatchRuntime runtime(1);
        runtime.apply_world_setup_batch({11}, {}, {}, {}, {}, {0.2});

        CHECK_THROWS_AS(runtime.apply_world_layout(0, 17, "not-a-terrain", 0.0, 0.0, 0.0, false,
                                                   0.0, 0.0, 8.0, {}, {}, {0.1}),
                        std::invalid_argument);
        CHECK_FALSE(runtime.batch_healthy());
        CHECK(runtime.batch_failure_reason().find("Unknown terrain_type") != std::string::npos);
        CHECK(runtime.world_raw_quarantine(0).get_time_step() == 0.1);
        CHECK_THROWS_AS(runtime.step_batch(), std::logic_error);

        runtime.reset_batch({23});
        CHECK(runtime.batch_healthy());
        CHECK_NOTHROW(runtime.step_batch());
    }

    TEST_CASE("invalid layout world index preserves healthy batch") {
        WorldBatchRuntime runtime(1);
        runtime.apply_world_setup_batch({11}, {}, {}, {}, {}, {0.2});

        CHECK_THROWS_AS(runtime.apply_world_layout(99, 17, "flat", 0.0, 0.0, 0.0, false, 0.0, 0.0,
                                                   8.0, {}, {}, {0.1}),
                        std::out_of_range);
        CHECK(runtime.batch_healthy());
        CHECK(runtime.batch_failure_reason().empty());
        CHECK(runtime.world_time_step(0) == 0.2);
        CHECK_NOTHROW(runtime.step_batch());
    }

    TEST_CASE("batch setup applies maritime overrides and clears absent worlds") {
        WorldBatchRuntime runtime(2);
        const std::vector<WorldMaritimeAssignment> assignments{{0, true, 3.0, 45.0, 7.0},
                                                               {1, true, 6.0, 90.0, 9.0}};
        runtime.apply_world_setup_batch({11, 17}, {}, {}, {}, {}, {}, {}, {}, assignments);
        WorldBatchRuntime single(1);
        single.apply_world_layout(0, 17, "flat", 0.0, 0.0, 0.0, true, 6.0, 90.0, 9.0, {}, {});
        const auto single_state = single.world_raw_quarantine(0).get_maritime_state();
        const auto batch_state = runtime.world_raw_quarantine(1).get_maritime_state();
        CHECK(batch_state.configured == single_state.configured);
        CHECK(batch_state.sea_state == single_state.sea_state);
        CHECK(batch_state.wave_heading_deg == single_state.wave_heading_deg);
        CHECK(batch_state.wave_period_s == single_state.wave_period_s);
        for (std::size_t i = 0; i < 2; ++i) {
            const auto state = runtime.world_raw_quarantine(i).get_maritime_state();
            CHECK(state.configured);
            CHECK(state.sea_state == doctest::Approx(assignments[i].sea_state));
            CHECK(state.wave_heading_deg == doctest::Approx(assignments[i].wave_heading_deg));
            CHECK(state.wave_period_s == doctest::Approx(assignments[i].wave_period_s));
        }
        runtime.apply_world_setup_batch({11, 17}, {}, {}, {}, {}, {}, {}, {}, {{0, false}});
        CHECK_FALSE(runtime.world_raw_quarantine(0).get_maritime_state().configured);
        CHECK_FALSE(runtime.world_raw_quarantine(1).get_maritime_state().configured);
        runtime.apply_world_setup_batch({11, 17}, {}, {}, {}, {}, {}, {}, {}, assignments);
        CHECK(runtime.world_raw_quarantine(1).get_maritime_state().sea_state == 6.0);
        runtime.apply_world_setup_batch({11, 17}, {}, {}, {}, {});
        CHECK_FALSE(runtime.world_raw_quarantine(1).get_maritime_state().configured);
    }

    TEST_CASE("invalid maritime assignment rejects before resetting any world") {
        WorldBatchRuntime runtime(2);
        runtime.world_raw_quarantine(0).set_maritime_state(3.0);
        CHECK_THROWS_AS(runtime.apply_world_setup_batch({1, 2}, {}, {}, {}, {}, {}, {}, {},
                                                        {{0, true}, {0, true}}),
                        std::invalid_argument);
        CHECK_THROWS_AS(
            runtime.apply_world_setup_batch({1, 2}, {}, {}, {}, {}, {}, {}, {}, {{2, true}}),
            std::out_of_range);
        CHECK_THROWS_AS(
            runtime.apply_world_setup_batch({1, 2}, {}, {}, {}, {}, {}, {}, {},
                                            {{1, true, std::numeric_limits<double>::quiet_NaN()}}),
            std::invalid_argument);
        CHECK(runtime.world_raw_quarantine(0).get_maritime_state().sea_state == 3.0);
    }

    TEST_CASE("typed facade setup preserves maritime truth in CPU environment snapshots") {
        RuntimeFacade facade(2);
        BatchWorldSetupRequest request{};
        request.seeds = {11, 17};
        request.maritime_assignments = {{0, true, 3.0, 45.0, 7.0}, {1, true, 6.0, 90.0, 9.0}};
        for (std::uint64_t i = 0; i < 2; ++i) {
            WorldSpawnRequest spawn{};
            spawn.world_index = i;
            spawn.type_name = "Aircraft";
            spawn.z = 1000.0;
            request.spawn_requests.push_back(spawn);
        }
        auto result = facade.apply_world_setup(request);
        REQUIRE(result.entity_ids.size() == 2);
        auto scenes = facade.collect_visual_binding_compatibility_scenes_batch(
            {{0, result.entity_ids[0]}, {1, result.entity_ids[1]}}, 4, false);
        REQUIRE(scenes.size() == 2);
        for (std::size_t i = 0; i < 2; ++i) {
            CHECK(scenes[i].environment_snapshot.maritime_state_configured);
            CHECK(scenes[i].environment_snapshot.sea_state ==
                  request.maritime_assignments[i].sea_state);
            CHECK(scenes[i].environment_snapshot.wave_heading_deg ==
                  request.maritime_assignments[i].wave_heading_deg);
            CHECK(scenes[i].environment_snapshot.wave_period_s ==
                  request.maritime_assignments[i].wave_period_s);
        }
        request.maritime_assignments.clear();
        result = facade.apply_world_setup(request);
        scenes = facade.collect_visual_binding_compatibility_scenes_batch(
            {{0, result.entity_ids[0]}, {1, result.entity_ids[1]}}, 4, false);
        REQUIRE(scenes.size() == 2);
        CHECK_FALSE(scenes[0].environment_snapshot.maritime_state_configured);
        CHECK_FALSE(scenes[1].environment_snapshot.maritime_state_configured);
    }

    TEST_CASE("facade exposes the native batch failure status and reset boundary") {
        RuntimeFacade facade(2);
        const auto initial = facade.batch_failure_status();
        CHECK(initial.healthy);
        CHECK(initial.generation == 1);
        CHECK_FALSE(initial.requires_host_recreate);
        CHECK(initial.failure_reason.empty());

        RuntimeWorldLayoutRequest request{};
        request.world_index = 1;
        request.terrain_type = "qualification.invalid_terrain";
        request.time_steps = {0.1};
        CHECK_THROWS_AS(facade.apply_world_layout(request), std::invalid_argument);

        const auto failed = facade.batch_failure_status();
        CHECK_FALSE(failed.healthy);
        CHECK(failed.generation == initial.generation);
        CHECK_FALSE(failed.requires_host_recreate);
        CHECK(failed.failure_reason.find("Unknown terrain_type") != std::string::npos);
        CHECK_THROWS_AS(facade.step_batch(), std::logic_error);
        // Branching reads raw world state, so it must honor the same fence.
        const std::string intervention_digest(64, 'a');
        CHECK_THROWS_AS(static_cast<void>(facade.native_snapshot_facts(0)), std::logic_error);
        CHECK_THROWS_AS(static_cast<void>(facade.fork_native_branch(0, intervention_digest, 1)),
                        std::logic_error);

        facade.reset_batch();
        const auto recovered = facade.batch_failure_status();
        CHECK(recovered.healthy);
        CHECK(recovered.generation == initial.generation + 1);
        CHECK_FALSE(recovered.requires_host_recreate);
        CHECK(recovered.failure_reason.empty());
        CHECK_NOTHROW(facade.step_batch());
        CHECK_NOTHROW(static_cast<void>(facade.native_snapshot_facts(0)));
        CHECK(facade.fork_native_branch(0, intervention_digest, 1) != nullptr);
    }

    TEST_CASE("facade worker launch failure fences the native generation") {
        RuntimeFacade facade(3);
        facade.set_worker_threads(3);
        WorldBatchRuntime test_access_anchor(0);
        std::atomic<std::size_t> launch_count{0};
        std::atomic<std::size_t> finished_count{0};
        WorldBatchRuntimeTestAccess::set_worker_thread_factory(
            test_access_anchor, [&](std::function<void()> task) -> std::jthread {
                if (launch_count.fetch_add(1) == 1) {
                    throw std::runtime_error("injected facade worker launch failure");
                }
                return std::jthread([&, task = std::move(task)] {
                    task();
                    finished_count.fetch_add(1);
                });
            });

        CHECK_THROWS_WITH(facade.step_batch(), "injected facade worker launch failure");
        CHECK(launch_count.load() == 2);
        CHECK(finished_count.load() == 1);
        const auto failed = facade.batch_failure_status();
        CHECK_FALSE(failed.healthy);
        CHECK_FALSE(failed.requires_host_recreate);
        CHECK(failed.failure_reason == "injected facade worker launch failure");
        CHECK_THROWS_AS(facade.step_batch(), std::logic_error);

        WorldBatchRuntimeTestAccess::set_worker_thread_factory(test_access_anchor, {});
        facade.reset_batch();
        const auto recovered = facade.batch_failure_status();
        CHECK(recovered.healthy);
        CHECK(recovered.generation == failed.generation + 1);
        CHECK_NOTHROW(facade.step_batch());
    }

    TEST_CASE("facade mutation failure fences setup exports until reset") {
        RuntimeFacade facade(1);
        WorldBatchRuntime test_access_anchor(0);
        WorldBatchRuntimeTestAccess::set_mutation_hook(test_access_anchor, [] {
            throw std::runtime_error("injected facade mutation failure");
        });

        RuntimeWorldLayoutRequest request{};
        request.terrain_type = "flat";
        WorldSpawnRequest spawn{};
        spawn.world_index = 0;
        spawn.type_name = "Aircraft";
        spawn.entity_name = "FacadeMutationFault";
        request.spawn_requests = {spawn};
        CHECK_THROWS_WITH(facade.apply_world_layout(request), "injected facade mutation failure");
        WorldBatchRuntimeTestAccess::set_mutation_hook(test_access_anchor, {});

        const auto failed = facade.batch_failure_status();
        CHECK_FALSE(failed.healthy);
        CHECK_FALSE(failed.requires_host_recreate);
        CHECK(failed.failure_reason == "injected facade mutation failure");
        CHECK_THROWS_AS(facade.step_batch(), std::logic_error);
        CHECK_THROWS_AS((void)facade.export_composition_evidence(), std::logic_error);

        facade.reset_batch();
        const auto recovered = facade.batch_failure_status();
        CHECK(recovered.healthy);
        CHECK(recovered.generation == failed.generation + 1);
        CHECK_NOTHROW(facade.step_batch());
    }

    TEST_CASE("worker thread controls clamp to available batch work") {
        WorldBatchRuntime runtime(3);

        CHECK(runtime.world_count() == 3);
        CHECK(runtime.worker_threads() == 1);
        CHECK(runtime.effective_worker_threads() == 1);

        runtime.set_worker_threads(8);
        CHECK(runtime.worker_threads() == 8);
        CHECK(runtime.effective_worker_threads() == 3);

        runtime.resize(0);
        CHECK(runtime.world_count() == 0);
        CHECK(runtime.effective_worker_threads() == 1);
    }

    TEST_CASE("resize preserves existing world references") {
        WorldBatchRuntime runtime(1);
        SimulationKernel *world0 = &runtime.world_raw_quarantine(0);

        runtime.resize(1);
        CHECK(&runtime.world_raw_quarantine(0) == world0);

        runtime.resize(3);
        CHECK(runtime.world_count() == 3);
        CHECK(&runtime.world_raw_quarantine(0) == world0);

        SimulationKernel *world1 = &runtime.world_raw_quarantine(1);
        runtime.resize(2);
        CHECK(runtime.world_count() == 2);
        CHECK(&runtime.world_raw_quarantine(0) == world0);
        CHECK(&runtime.world_raw_quarantine(1) == world1);
        CHECK_THROWS_AS(runtime.world_raw_quarantine(2), std::out_of_range);
    }

    TEST_CASE("world index guards fail closed for out of range batch access") {
        WorldBatchRuntime runtime(1);

        CHECK_NOTHROW(runtime.step_worlds({}));
        CHECK_THROWS_AS(runtime.world_raw_quarantine(1), std::out_of_range);
        CHECK_THROWS_AS(runtime.world_time_step(1), std::out_of_range);
        CHECK_THROWS_AS(runtime.step_worlds({1}), std::out_of_range);
        CHECK_THROWS_AS(runtime.step_worlds({0, 0}), std::invalid_argument);
        CHECK_THROWS_AS(runtime.clear_zones_batch({0, 0}), std::invalid_argument);
        CHECK_THROWS_AS(runtime.apply_world_layout(0, 1, "flat", 0.0, 0.0, 0.0, false, 0.0, 0.0,
                                                   8.0, {}, {}, {0.1, 0.2}),
                        std::invalid_argument);
    }

    TEST_CASE("kinematics helpers reject null output and missing entities without mutation") {
        WorldBatchRuntime runtime(1);
        WorldEntityRef missing_ref{};
        missing_ref.world_index = 0;
        missing_ref.entity_id = 999999;
        WorldEntityKinematics state{};
        state.x = 12.0;

        CHECK_FALSE(runtime.try_get_entity_kinematics(missing_ref, nullptr));
        CHECK_FALSE(runtime.try_get_entity_kinematics(missing_ref, &state));
        CHECK_FALSE(runtime.try_set_entity_kinematics(missing_ref, state));
        CHECK(state.x == doctest::Approx(12.0));

        WorldEntityRef bad_world_ref = missing_ref;
        bad_world_ref.world_index = 3;
        CHECK_THROWS_AS(runtime.try_get_entity_kinematics(bad_world_ref, &state),
                        std::out_of_range);
        CHECK_THROWS_AS(runtime.try_set_entity_kinematics(bad_world_ref, state), std::out_of_range);
    }

    TEST_CASE("mutation callback failure poisons the batch after a partial kinematics write") {
        WorldBatchRuntime runtime(1);
        WorldSpawnRequest spawn{};
        spawn.world_index = 0;
        spawn.side = Side::Blue;
        spawn.type_name = "Aircraft";
        spawn.z = 1000.0;
        const auto entity_ids = runtime.apply_world_setup_batch({}, {}, {}, {}, {spawn});
        REQUIRE(entity_ids.size() == 1);

        WorldBatchRuntimeTestAccess::set_mutation_hook(
            runtime, [] { throw std::runtime_error("injected velocity callback failure"); });
        WorldEntityKinematics state{};
        state.x = 17.0;
        state.vx = 3.0;
        const WorldEntityRef ref{0, entity_ids.front()};
        CHECK_THROWS_AS(runtime.try_set_entity_kinematics(ref, state), std::runtime_error);
        CHECK_FALSE(runtime.batch_healthy());
        CHECK(runtime.batch_failure_reason().find("injected velocity callback failure") !=
              std::string::npos);
        CHECK_THROWS_AS(runtime.step_batch(), std::logic_error);
        WorldBatchRuntimeTestAccess::set_mutation_hook(runtime, {});
        CHECK_NOTHROW(runtime.reset_batch());
        CHECK(runtime.batch_healthy());
    }

    TEST_CASE("direct native spawn callback failure poisons the batch") {
        WorldBatchRuntime runtime(1);
        auto request = owner_backed_typed_request(runtime);
        request.request_id = "direct-spawn-failure";
        request.entity_name = "DirectSpawnFailure";
        WorldBatchRuntimeTestAccess::set_mutation_hook(
            runtime, [] { throw std::runtime_error("injected direct spawn callback failure"); });
        CHECK_THROWS_AS(runtime.spawn_typed_platform_unit(request), std::runtime_error);
        CHECK_FALSE(runtime.batch_healthy());
        CHECK(runtime.batch_failure_reason().find("injected direct spawn callback failure") !=
              std::string::npos);
        CHECK_THROWS_AS(runtime.step_batch(), std::logic_error);
        WorldBatchRuntimeTestAccess::set_mutation_hook(runtime, {});
    }

    TEST_CASE("direct typed preflight rejection does not reserve an entity or poison the batch") {
        using runtime::platform_capabilities::PlatformSpawnAdmissionError;
        WorldBatchRuntime runtime(1);
        auto request = owner_backed_typed_request(runtime);
        auto &kernel = runtime.world_raw_quarantine(0);
        auto lease = kernel.acquire_world_lease();
        const auto next_serial = lease.world().get<StableIdentityState>()->next_serial;
        const auto reservation_id =
            lease.world().lookup("__echelon_forge_transfer_reflection_spawn_reservation").id();
        const auto generation = runtime.batch_generation();

        SUBCASE("missing request id") {
            request.request_id.clear();
        }
        SUBCASE("source name drift") {
            request.source_type_name = "Ship";
        }
        SUBCASE("nonfinite placement") {
            request.x = std::numeric_limits<double>::quiet_NaN();
        }
        SUBCASE("self-consistent authored capability is not owner admission") {
            request.capability_bundle.capabilities.front().implementation_ref = "fictional";
            request.resolved_spawn_plan.resolved_capabilities.front().implementation_ref =
                "fictional";
        }
        SUBCASE("authored capability dependency is not silently dropped") {
            request.capability_bundle.capabilities.front().requires_capability_ids = {"missing"};
            request.resolved_spawn_plan.resolved_capabilities.front().requires_capability_ids = {
                "missing"};
        }
        SUBCASE("unknown native mechanism") {
            runtime::platform_capabilities::MechanismBindingDescriptor binding;
            binding.binding_id = "unadmitted-binding";
            binding.graph_id = "unadmitted-graph";
            binding.graph_identity_digest = std::string(64, 'a');
            binding.parameter_overrides_sha256 = std::string(64, 'b');
            binding.identity_digest = std::string(64, 'c');
            request.resolved_spawn_plan.mechanism_bindings = {binding};
        }

        CHECK_THROWS_AS(runtime.spawn_typed_platform_unit(request), PlatformSpawnAdmissionError);
        CHECK(runtime.batch_healthy());
        CHECK(runtime.batch_generation() == generation);
        CHECK(lease.world().get<StableIdentityState>()->next_serial == next_serial);
        CHECK(lease.world().lookup("__echelon_forge_transfer_reflection_spawn_reservation").id() ==
              reservation_id);
        // No mutation hook runs during rejected preflight; a later valid spawn
        // still succeeds without episode reset and receives the first serial.
        const auto entity_id =
            runtime.spawn_typed_platform_unit(owner_backed_typed_request(runtime));
        REQUIRE(entity_id != 0);
        CHECK(lease.world().entity(entity_id).get<StableEntitySerial>()->value == next_serial);
    }

    TEST_CASE("admission exception from a post-spawn callback still poisons the batch") {
        using runtime::platform_capabilities::PlatformSpawnAdmissionError;
        WorldBatchRuntime runtime(1);
        auto request = owner_backed_typed_request(runtime);
        WorldBatchRuntimeTestAccess::set_mutation_hook(
            runtime, [] { throw PlatformSpawnAdmissionError("wrong-phase admission exception"); });
        CHECK_THROWS_AS(runtime.spawn_typed_platform_unit(request), std::runtime_error);
        CHECK_FALSE(runtime.batch_healthy());
        CHECK_THROWS_AS(runtime.step_batch(), std::logic_error);
        WorldBatchRuntimeTestAccess::set_mutation_hook(runtime, {});
    }

    TEST_CASE("maintained typed materialization preserves default state and agent command link") {
        WorldBatchRuntime typed(1);
        WorldBatchRuntime legacy(1);
        auto request = owner_backed_typed_request(typed);
        request.is_agent = true;
        request.x = 15.0;
        request.vx = 20.0;
        const auto typed_id = typed.spawn_typed_platform_unit(request);
        const auto legacy_entity = legacy.world_raw_quarantine(0).spawn_unit(
            request.side, request.source_type_name, request.x, request.y, request.z,
            request.heading, request.pitch, request.roll, request.vx, request.vy, request.vz);
        REQUIRE(typed_id != 0);
        REQUIRE(legacy_entity.is_valid());
        auto &typed_kernel = typed.world_raw_quarantine(0);
        CHECK(typed_kernel.has_command_link(typed_id));
        WorldEntityKinematics actual{}, expected{};
        REQUIRE(typed.try_get_entity_kinematics({0, typed_id}, &actual));
        REQUIRE(legacy.try_get_entity_kinematics({0, legacy_entity.id()}, &expected));
        CHECK(actual.x == expected.x);
        CHECK(actual.z == expected.z);
        CHECK(actual.vx == expected.vx);
        CHECK(typed_kernel.executable_composition_graph_sha256() ==
              legacy.world_raw_quarantine(0).executable_composition_graph_sha256());
    }

    TEST_CASE("complete world setup with missing wind resets calm") {
        WorldBatchRuntime runtime(1);
        auto &world = runtime.world_raw_quarantine(0);
        world.set_wind(25.0, 270.0, 5.0);

        auto world_lease = world.acquire_world_lease();
        const auto *env_ref = world_lease.world().get<EnvironmentModelRef>();
        REQUIRE(env_ref != nullptr);
        REQUIRE(env_ref->model != nullptr);
        const auto windy = env_ref->model->get_atmosphere_at(0.0, 0.0, 1000.0);
        CHECK(std::hypot(windy.wind_velocity.x, windy.wind_velocity.y) > 1.0);

        runtime.apply_world_setup_batch({123}, {}, {}, {}, {});

        const auto calm = env_ref->model->get_atmosphere_at(0.0, 0.0, 1000.0);
        CHECK(calm.wind_velocity.x == doctest::Approx(0.0));
        CHECK(calm.wind_velocity.y == doctest::Approx(0.0));
        CHECK(calm.wind_velocity.z == doctest::Approx(0.0));
    }

    TEST_CASE("world setup applies a per-world geodetic anchor and resets undeclared worlds") {
        WorldBatchRuntime runtime(2);
        WorldGeodeticAnchorAssignment south_china_sea{};
        south_china_sea.world_index = 1;
        south_china_sea.latitude_deg = 18.2;
        south_china_sea.longitude_deg = 109.5;
        runtime.apply_world_setup_batch({1, 2}, {}, {}, {}, {}, {}, {}, {south_china_sea});

        const auto world0 = runtime.world_raw_quarantine(0).get_geodetic_anchor();
        const auto world1 = runtime.world_raw_quarantine(1).get_geodetic_anchor();
        CHECK(world0.latitude_deg == doctest::Approx(geodesy::kDefaultGeodeticAnchor.latitude_deg));
        CHECK(world1.latitude_deg == doctest::Approx(18.2));
        CHECK(world1.longitude_deg == doctest::Approx(109.5));

        // A re-setup without an anchor returns every world to the default.
        runtime.apply_world_setup_batch({3, 4}, {}, {}, {}, {});
        CHECK(runtime.world_raw_quarantine(1).get_geodetic_anchor().latitude_deg ==
              doctest::Approx(geodesy::kDefaultGeodeticAnchor.latitude_deg));

        // A non-finite anchor fails closed instead of producing NaN positions.
        WorldGeodeticAnchorAssignment polar{};
        polar.latitude_deg = 90.0;
        CHECK_THROWS_AS(runtime.apply_world_setup_batch({5, 6}, {}, {}, {}, {}, {}, {}, {polar}),
                        std::invalid_argument);
    }

    TEST_CASE("sensor candidates include mounted-only and mixed sensor ranges") {
        for (const bool use_gpu : {false, true}) {
            WorldBatchRuntime runtime(1);
            auto &world = runtime.world_raw_quarantine(0);
            std::uint64_t mounted_only_id = 0;
            std::uint64_t mixed_id = 0;
            std::uint64_t target_id = 0;
            {
                auto lease = world.acquire_world_lease();
                auto make_sensor = [](double max_range_m) {
                    Sensor sensor{};
                    sensor.max_range = max_range_m;
                    sensor.type = static_cast<int>(SensorType::Radar);
                    return sensor;
                };
                const auto target = lease.world()
                                        .entity()
                                        .set<KeyEntity>({UnitType::Aircraft})
                                        .set<Transform>({5500.0, 0.0, 0.0, 0.0, 0.0, 0.0});
                target_id = target.id();
                mounted_only_id = lease.world()
                                      .entity()
                                      .set<KeyEntity>({UnitType::Aircraft})
                                      .set<Transform>({0.0, 0.0, 0.0, 0.0, 0.0, 0.0})
                                      .set<MountedSensors>({{{make_sensor(6000.0), "mounted"}}})
                                      .id();
                mixed_id = lease.world()
                               .entity()
                               .set<KeyEntity>({UnitType::Aircraft})
                               .set<Transform>({0.0, 100.0, 0.0, 0.0, 0.0, 0.0})
                               .set<Sensor>(make_sensor(1000.0))
                               .set<MountedSensors>({{{make_sensor(6000.0), "mounted"}}})
                               .id();
            }

            const auto mounted_candidates =
                runtime.get_sensor_candidate_ids_batch({{0, mounted_only_id}}, use_gpu);
            REQUIRE(mounted_candidates.size() == 1);
            CHECK(std::find(mounted_candidates.front().begin(), mounted_candidates.front().end(),
                            target_id) != mounted_candidates.front().end());

            const auto mixed_candidates =
                runtime.get_sensor_candidate_ids_batch({{0, mixed_id}}, use_gpu);
            REQUIRE(mixed_candidates.size() == 1);
            CHECK(std::find(mixed_candidates.front().begin(), mixed_candidates.front().end(),
                            target_id) != mixed_candidates.front().end());
        }
    }

    TEST_CASE("communication candidates reject an inactive owner") {
        for (const bool use_gpu : {false, true}) {
            WorldBatchRuntime runtime(1);
            auto &world = runtime.world_raw_quarantine(0);
            std::uint64_t owner_id = 0;
            std::uint64_t candidate_id = 0;
            {
                auto lease = world.acquire_world_lease();
                owner_id = lease.world()
                               .entity()
                               .set<KeyEntity>({UnitType::Aircraft})
                               .set<Transform>({0.0, 0.0, 0.0, 0.0, 0.0, 0.0})
                               .set<Alliance>({Side::Blue})
                               .set<DataLink>({false, 7, LinkType::Link16, 20.0, 10, 10})
                               .id();
                candidate_id = lease.world()
                                   .entity()
                                   .set<KeyEntity>({UnitType::Aircraft})
                                   .set<Transform>({1000.0, 0.0, 0.0, 0.0, 0.0, 0.0})
                                   .set<Alliance>({Side::Blue})
                                   .set<DataLink>({true, 7, LinkType::Link16, 20.0, 10, 10})
                                   .id();
            }

            const auto candidates = runtime.get_comm_candidate_ids_batch({{0, owner_id}}, use_gpu);
            REQUIRE(candidates.size() == 1);
            CHECK(std::find(candidates.front().begin(), candidates.front().end(), candidate_id) ==
                  candidates.front().end());
        }
    }

    TEST_CASE("visual compatibility scenes own snapshots across world shutdown") {
        WorldBatchRuntime runtime(1);
        auto &world = runtime.world_raw_quarantine(0);
        const auto camera = world.spawn_unit(Side::Blue, "Aircraft", 0.0, 0.0, 1000.0, 0.0, 0.0,
                                             0.0, 0.0, 0.0, 0.0);
        REQUIRE(camera.is_valid());

        WorldEntityRef ref{};
        ref.world_index = 0;
        ref.entity_id = camera.id();
        auto scenes = runtime.collect_visual_binding_compatibility_scenes_batch({ref}, 4, false);
        REQUIRE(scenes.size() == 1);
        CHECK(scenes.front().environment == nullptr);
        CHECK(scenes.front().environment_snapshot.valid);
        CHECK(scenes.front().environment_snapshot.raster.width == 200);
        CHECK(scenes.front().environment_snapshot.raster.height == 200);
        CHECK(scenes.front().environment_snapshot.raster.surface_codes.size() == 40000);
        CHECK(scenes.front().request.out_height == arb::ARB_HEIGHT / 4);
        CHECK(scenes.front().request.out_width == arb::ARB_WIDTH / 4);

        const auto before_shutdown =
            gpu::render_world_batch_visual_binding_compatibility(scenes, false);
        CHECK(before_shutdown.batch_size == 1);

        world.shutdown();
        WorldBatchVisualObservationCompatibilityExport rendered{};
        CHECK_NOTHROW(rendered =
                          gpu::render_world_batch_visual_binding_compatibility(scenes, false));
        CHECK(rendered.batch_size == 1);
        CHECK(rendered.flat.size() == rendered.frame_size);
        CHECK(rendered.flat == before_shutdown.flat);
    }

    TEST_CASE("native branch fork, checkpoint, and nested fork preserve admitted composition") {
        struct CompositionCase {
            const char *domain_spec;
            const char *policy_spec;
            const char *expected_domain;
            const char *expected_policy;
            runtime::systems::ContributionDomain expected_mask;
            runtime::systems::PipelinePhasePolicy expected_phase_policy;
        };
        const CompositionCase cases[] = {
            {"core,air,ew", "legacy", "core,air,ew", "legacy_registration_order",
             runtime::systems::ContributionDomain::Core |
                 runtime::systems::ContributionDomain::Air |
                 runtime::systems::ContributionDomain::EW,
             runtime::systems::PipelinePhasePolicy::LegacyRegistrationOrder},
            {"core,ground", "semantic", "core,ground", "semantic_causal_phases",
             runtime::systems::ContributionDomain::Core |
                 runtime::systems::ContributionDomain::Ground,
             runtime::systems::PipelinePhasePolicy::SemanticCausalPhases},
            {"all", "legacy", "all", "legacy_registration_order",
             runtime::systems::ContributionDomain::All,
             runtime::systems::PipelinePhasePolicy::LegacyRegistrationOrder},
        };

        for (const auto &cfg : cases) {
            RuntimeFacade facade =
                RuntimeFacade::create_development_composition(1, cfg.domain_spec, cfg.policy_spec);
            CHECK(facade.domain_profile() == cfg.expected_domain);
            CHECK(facade.pipeline_phase_policy() == cfg.expected_policy);
            CHECK(facade.composition_certification_status() == "uncertified_development");

            const auto evidence = facade.export_composition_evidence();
            CHECK_FALSE(evidence.available);
            CHECK(evidence.error_code ==
                  "composition_evidence.uncertified_development_composition");

            BatchWorldSetupRequest setup{};
            setup.seeds = {19};
            setup.time_steps = {1.0 / 60.0};
            WorldSpawnRequest spawn{};
            spawn.type_name = "Aircraft";
            spawn.entity_name = "BranchCompAircraft";
            spawn.is_agent = true;
            spawn.z = 3000.0;
            spawn.vx = 150.0;
            setup.spawn_requests = {spawn};
            const auto setup_result = facade.apply_world_setup(setup);
            REQUIRE(setup_result.entity_ids.size() == 1);
            for (int tick = 0; tick < 3; ++tick) {
                facade.step_batch();
            }

            auto &parent_kernel =
                runtime::facade::testing::RuntimeFacadeTestAccess::world_batch_runtime(facade)
                    .world_raw_quarantine(0);
            const std::string parent_graph = parent_kernel.executable_composition_graph_sha256();
            const std::string parent_topology =
                parent_kernel.realized_cpu_scheduler_topology_json();

            auto verify_branch_composition = [&](RuntimeFacadeNativeBranch &branch) {
                REQUIRE(branch.valid());
                CHECK(branch.domain_profile() == cfg.expected_domain);
                CHECK(branch.pipeline_phase_policy() == cfg.expected_policy);
                CHECK(branch.composition_certification_status() == "uncertified_development");
                auto &branch_kernel =
                    runtime::facade::testing::RuntimeFacadeTestAccess::native_branch_kernel(branch);
                CHECK(branch_kernel.domain_mask() == cfg.expected_mask);
                CHECK(branch_kernel.pipeline_phase_policy() == cfg.expected_phase_policy);
                CHECK(branch_kernel.executable_composition_graph_sha256() == parent_graph);
                CHECK(branch_kernel.realized_cpu_scheduler_topology_json() == parent_topology);
            };

            auto child = facade.fork_native_branch(0, std::string(64, 'a'), 4);
            REQUIRE(child != nullptr);
            verify_branch_composition(*child);
            CHECK(child->snapshot_facts() == facade.native_snapshot_facts(0));

            auto ckpt = child->checkpoint();
            REQUIRE(ckpt != nullptr);
            verify_branch_composition(*ckpt);
            CHECK(ckpt->snapshot_facts() == child->snapshot_facts());

            auto nested = ckpt->fork_native_branch(std::string(64, 'b'), 3);
            REQUIRE(nested != nullptr);
            verify_branch_composition(*nested);
            CHECK(nested->snapshot_facts() == ckpt->snapshot_facts());

            for (int tick = 0; tick < 3; ++tick) {
                facade.step_batch();
                REQUIRE(child->step_pilot_actions({}));
                REQUIRE(ckpt->step_pilot_actions({}));
                REQUIRE(nested->step_pilot_actions({}));
                const auto parent_facts = facade.native_snapshot_facts(0);
                CHECK(child->snapshot_facts() == parent_facts);
                CHECK(ckpt->snapshot_facts() == parent_facts);
                CHECK(nested->snapshot_facts() == parent_facts);
            }
        }
    }

    TEST_CASE("RuntimeFacade distinguishes omission from explicit empty plan and closes "
              "certified vs uncertified development boundaries") {
        // Default construction and explicit certified default plan both produce certified
        // admission.
        RuntimeFacade default_facade(1);
        CHECK(default_facade.composition_certification_status() == "certified_maintained");
        CHECK(default_facade.export_composition_evidence().available);
        auto certified_branch = default_facade.fork_native_branch(0, std::string(64, 'c'), 1);
        REQUIRE(certified_branch != nullptr);
        CHECK(certified_branch->composition_certification_status() == "certified_maintained");

        RuntimeFacade explicit_plan_facade(
            1, std::string(runtime::contracts::generated::kDefaultResolvedExecutionPlanJson));
        CHECK(explicit_plan_facade.composition_certification_status() == "certified_maintained");
        CHECK(explicit_plan_facade.export_composition_evidence().available);

        // Explicit empty plan must NEVER silently select the default plan (R5-02).
        CHECK_THROWS_AS(RuntimeFacade(1, std::string{}), std::invalid_argument);
        CHECK_THROWS_AS(RuntimeFacade::create_development_composition(1, "", "semantic"),
                        std::invalid_argument);
        CHECK_THROWS_AS(RuntimeFacade::create_development_composition(1, "all", ""),
                        std::invalid_argument);

        // Exact baseline options on create_development_composition delegate to certified admission.
        RuntimeFacade baseline_dev =
            RuntimeFacade::create_development_composition(1, "all", "semantic");
        CHECK(baseline_dev.composition_certification_status() == "certified_maintained");
        CHECK(baseline_dev.export_composition_evidence().available);

        // Both domain subsets AND full-graph alternate phase policies are uncertified_development
        // and cannot present certified v1 composition evidence (R5-03).
        RuntimeFacade subset_dev =
            RuntimeFacade::create_development_composition(1, "core,air", "semantic");
        CHECK(subset_dev.composition_certification_status() == "uncertified_development");
        const auto subset_ev = subset_dev.export_composition_evidence();
        CHECK_FALSE(subset_ev.available);
        CHECK(subset_ev.error_code == "composition_evidence.uncertified_development_composition");

        RuntimeFacade legacy_full_dev =
            RuntimeFacade::create_development_composition(1, "all", "legacy");
        CHECK(legacy_full_dev.composition_certification_status() == "uncertified_development");
        const auto legacy_ev = legacy_full_dev.export_composition_evidence();
        CHECK_FALSE(legacy_ev.available);
        CHECK(legacy_ev.error_code == "composition_evidence.uncertified_development_composition");
    }

    TEST_CASE("per-world fault isolation allows healthy sibling stepping and single-world reset") {
        WorldBatchRuntime runtime(2);
        runtime.reset_batch({11, 22});
        REQUIRE(runtime.batch_healthy());
        REQUIRE(runtime.world_healthy(0));
        REQUIRE(runtime.world_healthy(1));

        WorldSpawnRequest req0{};
        req0.world_index = 0;
        req0.side = Side::Blue;
        req0.type_name = "Aircraft";
        req0.z = 1000.0;
        req0.vx = 200.0;
        const auto id0 = runtime.spawn_unit_from_world_spawn_request(req0);
        REQUIRE(id0 != 0);

        WorldSpawnRequest req1 = req0;
        req1.world_index = 1;
        const auto id1 = runtime.spawn_unit_from_world_spawn_request(req1);
        REQUIRE(id1 != 0);

        // Inject a deterministic failure scoped to world 0.
        WorldBatchRuntimeTestAccess::set_mutation_hook(
            runtime, []() { throw std::runtime_error("injected_world0_fault"); });
        WorldEntityKinematics kin{};
        kin.z = 1200.0;
        kin.vx = 200.0;
        CHECK_THROWS_AS(runtime.try_set_entity_kinematics({0, id0}, kin), std::runtime_error);
        WorldBatchRuntimeTestAccess::set_mutation_hook(runtime, {});

        // World 0 is failed-closed, while sibling world 1 remains healthy and can step in
        // isolation.
        CHECK_FALSE(runtime.world_healthy(0));
        CHECK(runtime.world_failure_reason(0).find("injected_world0_fault") != std::string::npos);
        CHECK(runtime.world_healthy(1));
        CHECK(runtime.world_failure_reason(1).empty());
        CHECK_FALSE(runtime.batch_healthy());

        auto world_time = [&](size_t idx) {
            auto lease = runtime.world_raw_quarantine(idx).acquire_world_lease();
            return static_cast<double>(ecs_get_world_info(lease.world().c_ptr())->world_time_total);
        };

        CHECK_THROWS_AS(runtime.step_world_isolated(0), std::logic_error);
        const double w1_t_before = world_time(1);
        CHECK_NOTHROW(runtime.step_world_isolated(1));
        CHECK(world_time(1) > w1_t_before);

        // Resetting only world 0 restores world 0 and batch health without resetting world 1.
        const double w1_t_after_step = world_time(1);
        CHECK_NOTHROW(runtime.reset_world(0, 101));
        CHECK(runtime.world_healthy(0));
        CHECK(runtime.world_failure_reason(0).empty());
        CHECK(runtime.world_healthy(1));
        CHECK(runtime.batch_healthy());
        CHECK(world_time(1) == doctest::Approx(w1_t_after_step));
    }

    TEST_CASE("concurrent multi-worker world failures record both faults deterministically without "
              "data races") {
        // Repeat multiple rounds with a 2-worker rendezvous barrier to exercise
        // simultaneous worker exception capture across distinct OS threads.
        for (int round = 0; round < 6; ++round) {
            WorldBatchRuntime runtime(3);
            runtime.set_worker_threads(3);
            runtime.reset_batch({11, 22, 33});

            auto world_time = [&](size_t idx) {
                auto lease = runtime.world_raw_quarantine(idx).acquire_world_lease();
                return static_cast<double>(
                    ecs_get_world_info(lease.world().c_ptr())->world_time_total);
            };

            // Worlds 0 and 1 execute on the two spawned worker threads while
            // world 2 executes on the caller thread and stays healthy.
            runtime.world_raw_quarantine(0).begin_exact_stage_trace_frame();
            runtime.world_raw_quarantine(1).begin_exact_stage_trace_frame();

            std::mutex barrier_mutex;
            std::condition_variable barrier_cv;
            int arrived = 0;
            WorldBatchRuntimeTestAccess::set_worker_thread_factory(
                runtime, [&](std::function<void()> task) -> std::jthread {
                    return std::jthread([&, task = std::move(task)] {
                        {
                            std::unique_lock<std::mutex> lock(barrier_mutex);
                            ++arrived;
                            if (arrived >= 2) {
                                barrier_cv.notify_all();
                            } else {
                                barrier_cv.wait(lock, [&] { return arrived >= 2; });
                            }
                        }
                        task();
                    });
                });

            if (round % 2 == 0) {
                CHECK_THROWS_AS(runtime.step_batch(), std::logic_error);
            } else {
                // Non-ascending order must still select world 0 deterministically.
                CHECK_THROWS_AS(runtime.step_worlds({2, 1, 0}), std::logic_error);
            }
            WorldBatchRuntimeTestAccess::set_worker_thread_factory(runtime, {});

            CHECK(arrived == 2);
            CHECK_FALSE(runtime.batch_healthy());
            CHECK_FALSE(runtime.batch_requires_host_recreate());

            // Both failing workers must have independent failure records, while
            // sibling world 2 remains healthy and advanced.
            CHECK_FALSE(runtime.world_healthy(0));
            CHECK_FALSE(runtime.world_healthy(1));
            CHECK(runtime.world_healthy(2));
            CHECK(runtime.world_failure_reason(0).find("exact-stage trace frame") !=
                  std::string::npos);
            CHECK(runtime.world_failure_reason(1).find("exact-stage trace frame") !=
                  std::string::npos);
            CHECK(runtime.world_failure_reason(2).empty());
            CHECK(runtime.batch_failure_reason() == runtime.world_failure_reason(0));
            CHECK(world_time(2) > 0.0);

            // Maintained batch entry points remain fail-closed; healthy sibling
            // world 2 can still advance explicitly via step_world_isolated().
            CHECK_THROWS_AS(runtime.step_batch(), std::logic_error);
            const double w2_before_iso = world_time(2);
            CHECK_NOTHROW(runtime.step_world_isolated(2));
            CHECK(world_time(2) > w2_before_iso);

            runtime.world_raw_quarantine(0).end_exact_stage_trace_frame();
            runtime.world_raw_quarantine(1).end_exact_stage_trace_frame();

            // Resetting only world 0 promotes world 1's failure as batch_failure_.
            CHECK_NOTHROW(runtime.reset_world(0, 101));
            CHECK(runtime.world_healthy(0));
            CHECK_FALSE(runtime.world_healthy(1));
            CHECK_FALSE(runtime.batch_healthy());
            CHECK(runtime.batch_failure_reason() == runtime.world_failure_reason(1));

            // Resetting world 1 restores full batch health without resetting world 2.
            const double w2_after_iso = world_time(2);
            CHECK_NOTHROW(runtime.reset_world(1, 102));
            CHECK(runtime.world_healthy(1));
            CHECK(runtime.batch_healthy());
            CHECK(runtime.batch_failure_reason().empty());
            CHECK(world_time(2) == doctest::Approx(w2_after_iso));
        }

        // Preserve unfinished-native-pipeline host-recreation fence under concurrent failure.
        {
            WorldBatchRuntime runtime(3);
            runtime.set_worker_threads(3);
            runtime.reset_batch({41, 42, 43});

            struct PairedDeferScope {
                SimulationKernel &kernel;
                explicit PairedDeferScope(SimulationKernel &value) : kernel(value) {
                    auto lease = kernel.acquire_world_lease();
                    lease.world().defer_begin();
                }
                ~PairedDeferScope() {
                    auto lease = kernel.acquire_world_lease();
                    lease.world().defer_end();
                }
            } deferred(runtime.world_raw_quarantine(1));

            runtime.world_raw_quarantine(0).begin_exact_stage_trace_frame();
            CHECK_THROWS_AS(runtime.step_batch(), std::logic_error);
            runtime.world_raw_quarantine(0).end_exact_stage_trace_frame();

            CHECK_FALSE(runtime.batch_healthy());
            CHECK(runtime.batch_requires_host_recreate());
            CHECK_FALSE(runtime.world_healthy(0));
            CHECK_FALSE(runtime.world_healthy(1));
            CHECK(runtime.world_healthy(2));
            auto world_time = [&](size_t idx) {
                auto lease = runtime.world_raw_quarantine(idx).acquire_world_lease();
                return static_cast<double>(
                    ecs_get_world_info(lease.world().c_ptr())->world_time_total);
            };
            const double w2_t_before = world_time(2);
            // Terminal host failure must reject ALL sibling operations (not only world 1).
            CHECK_THROWS_AS(runtime.step_world_isolated(2), std::logic_error);
            CHECK(world_time(2) == doctest::Approx(w2_t_before));
            CHECK_THROWS_AS(runtime.reset_world(2, 202), std::logic_error);
            CHECK_THROWS_AS(runtime.reset_world(0, 200), std::logic_error);
            CHECK_THROWS_AS(runtime.reset_world(1, 201), std::logic_error);
            CHECK_THROWS_AS(runtime.reset_batch({201, 202, 203}), std::logic_error);
        }

        // Unlocalized global batch failure (unknown per-world health) must block isolated
        // sibling stepping and single-world reset until a full reset_batch() restores the batch.
        {
            WorldBatchRuntime runtime(2);
            runtime.set_worker_threads(2);
            runtime.reset_batch({51, 52});
            REQUIRE(runtime.batch_healthy());
            REQUIRE(runtime.world_healthy(0));
            REQUIRE(runtime.world_healthy(1));

            // Inject a worker-dispatch failure in step_batch() so global_batch_failure_ is set
            // while individual world_healthy_ slots were not individually faulted.
            WorldBatchRuntimeTestAccess::set_worker_thread_factory(
                runtime, [](std::function<void()>) -> std::jthread {
                    throw std::runtime_error("injected_global_dispatch_fault");
                });
            CHECK_THROWS_AS(runtime.step_batch(), std::runtime_error);
            WorldBatchRuntimeTestAccess::set_worker_thread_factory(runtime, {});

            CHECK_FALSE(runtime.batch_healthy());
            CHECK_FALSE(runtime.batch_requires_host_recreate());
            CHECK(runtime.batch_failure_reason().find("injected_global_dispatch_fault") !=
                  std::string::npos);
            CHECK_FALSE(runtime.world_healthy(0));
            CHECK_FALSE(runtime.world_healthy(1));
            CHECK_THROWS_AS(runtime.step_world_isolated(0), std::logic_error);
            CHECK_THROWS_AS(runtime.step_world_isolated(1), std::logic_error);
            CHECK_THROWS_AS(runtime.reset_world(0, 61), std::logic_error);
            CHECK_THROWS_AS(runtime.reset_world(1, 62), std::logic_error);

            // Full reset_batch() clears the global failure and restores healthy stepping.
            CHECK_NOTHROW(runtime.reset_batch({61, 62}));
            CHECK(runtime.batch_healthy());
            CHECK(runtime.world_healthy(0));
            CHECK(runtime.world_healthy(1));
            CHECK_NOTHROW(runtime.step_world_isolated(1));
        }
    }

} // TEST_SUITE("world_batch_runtime")
