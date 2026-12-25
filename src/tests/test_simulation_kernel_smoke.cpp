// Smoke tests for SimulationKernel lifecycle, basic operations, and release admission.
//
// These tests verify the kernel can be constructed, reset, stepped, and can spawn /
// query units without crashing. Release-admission cases pin rejection ordering and
// inventory side effects; they do not attempt to calibrate physics or combat outcomes.

#include "core/engine/simulation_kernel.h"
#include "core/engine/native_runtime_lifecycle_generation.h"
#include "components/basic/stable_identity.h"
#include "components/combat/common/damage_common.h"
#include "components/combat/common/weapon_common.h"
#include "components/combat/health.h"
#include "components/combat/scoring.h"
#include "components/domains/ground/combat/weapon_ground.h"
#include "core/interfaces/weapon_release_service.h"
#include "core/interfaces/weapon_release_damage_bridge.h"
#include "core/engine/simulation_kernel_command_surface.h"
#include "core/engine/simulation_kernel_engagement_event_store.h"
#include "core/engine/simulation_kernel_services.h"
#include "core/engine/testing/simulation_kernel_composition_test_access.h"
#include "models/core/default_unit_factory.h"
#include "runtime/contracts/composition/composition_error.h"
#include "runtime/contracts/composition/default_compatibility_manifest.v1.generated.h"
#include "components/command/command_link.h"
#include "components/command/command_link_qos.h"
#include "components/domains/naval/combat/weapon_naval.h"
#include "components/domains/naval/command/mission_command_naval.h"
#include "components/systems/track_management.h"
#include "systems/domains/naval/naval_mission_weapon_release_system.h"
#include "components/physics/control_surface.h"
#include "components/physics/dynamics.h"
#include "components/physics/forces.h"

#include <doctest/doctest.h>
#include <spdlog/spdlog.h>

#include <algorithm>
#include <atomic>
#include <barrier>
#include <chrono>
#include <cmath>
#include <future>
#include <limits>
#include <string>
#include <stdexcept>
#include <vector>
#include <thread>

namespace native_runtime_lifecycle {

// Test only an independent local instance; never reset the actual process-wide
// identity allocator or add a production timing/fault-injection hook.
struct GenerationCounterTestAccess {
    static std::uint64_t observe(const GenerationCounter &counter) {
        return counter.next_.load(std::memory_order_relaxed);
    }

    static std::uint64_t claim(GenerationCounter &counter, std::uint64_t observed) {
        return counter.claim(observed);
    }

    static void seed(GenerationCounter &counter, std::uint64_t value) {
        counter.next_.store(value, std::memory_order_relaxed);
    }
};

} // namespace native_runtime_lifecycle

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

namespace {

/// Return true when every element of `v` is finite.
bool all_finite(const std::vector<double> &v) {
    for (double x : v) {
        if (!std::isfinite(x)) return false;
    }
    return true;
}

enum class ReleaseKind { AirMissile, Vls, DeckGun, Ciws, Ground };

struct ReleaseAdmissionFixture {
    SimulationKernel kernel;
    flecs::entity shooter;
    flecs::entity target;
    ReleaseKind kind;
    std::uint64_t target_id = 0;

    explicit ReleaseAdmissionFixture(ReleaseKind release_kind) : kind(release_kind) {
        REQUIRE(kernel.load_database("examples/config/database"));
        kernel.reset(418420);
        const bool ground = kind == ReleaseKind::Ground;
        const bool air = kind == ReleaseKind::AirMissile;
        if (ground) {
            REQUIRE(kernel.load_eastern_plain_terrain_fixture(
                "tests/scenario/fixtures/environment_substrate/arnis_bundle_v1/"
                "eastern_plain_infantry_phase1"));
        }
        const char *unit =
            ground ? "Ground_Infantry_Soldier_MVP" : (air ? "F-16C_Block50" : "Ship");
        const double range = air ? 20000.0 : (ground ? 50.0 : 1000.0);
        shooter = kernel.spawn_unit(Side::Blue, unit, 0.0, 0.0, air ? 5000.0 : 0.0, 0.0, 0.0, 0.0,
                                    air ? 200.0 : 0.0, 0.0, 0.0);
        target = kernel.spawn_unit(Side::Red, unit, 0.0, range, air ? 5000.0 : 0.0, 180.0, 0.0, 0.0,
                                   0.0, 0.0, 0.0);
        REQUIRE(shooter.is_alive());
        REQUIRE(target.is_alive());
        target_id = target.id();
        shooter.set<Score>({12.0, 3, 2, 1});
        shooter.set<Ammo>({4, 4});
        shooter.set<WeaponCooldown>({5.0, -1.0});
        Detection track{};
        track.target_id = target_id;
        track.range = range;
        track.local_sensor_hit = true;
        shooter.set<ContactList>({{track}});
        if (!air && !ground) {
            NavalWeaponMountDefinition mount{};
            mount.mount_id = "release_test_mount";
            mount.weapon_type = kind == ReleaseKind::Vls    ? NavalWeaponType::VlsSam
                                : kind == ReleaseKind::Ciws ? NavalWeaponType::Ciws
                                                            : NavalWeaponType::DeckGun;
            mount.ready_count = 4;
            mount.ammo_per_shot = 1;
            mount.cooldown_s = 5.0;
            mount.engagement_range_m = 10000.0;
            mount.projectile_speed_mps = 800.0;
            mount.hit_probability = 0.5;
            mount.damage_per_hit = 10.0;
            mount.can_intercept_missiles = kind == ReleaseKind::Ciws;
            shooter.set<NavalWeaponSystem>({{mount}});
        }
    }

    bool fire() {
        switch (kind) {
        case ReleaseKind::AirMissile:
        case ReleaseKind::Vls:
            return kernel.fire_missile(shooter.id(), target_id).is_alive();
        case ReleaseKind::DeckGun:
        case ReleaseKind::Ciws:
            return kernel.fire_naval_weapon(shooter.id(), target_id,
                                            static_cast<int>(kind == ReleaseKind::Ciws
                                                                 ? NavalWeaponType::Ciws
                                                                 : NavalWeaponType::DeckGun));
        case ReleaseKind::Ground:
            return kernel.fire_ground_weapon(shooter.id(), target_id,
                                             static_cast<int>(GroundWeaponType::Rifle));
        }
        return false;
    }

    void check_rejected_without_side_effects() {
        const auto rng = SimulationKernelCompositionTestAccess::rng_state_for_testing(kernel);
        const auto score = *shooter.get<Score>();
        const auto ammo = *shooter.get<Ammo>();
        const auto cooldown = *shooter.get<WeaponCooldown>();
        const auto *naval = shooter.get<NavalWeaponSystem>();
        const auto mounts = naval ? naval->mounts : std::vector<NavalWeaponMountDefinition>{};
        const auto *ground = shooter.get<GroundWeaponState>();
        const auto weapons = ground ? ground->weapons : std::vector<GroundWeapon>{};
        std::vector<std::pair<flecs::entity, bool>> stations;
        shooter.children([&](flecs::entity child) {
            if (const auto *munition = child.get<Munition>()) {
                stations.emplace_back(child, munition->is_fired);
            }
        });
        if (kind == ReleaseKind::AirMissile) {
            REQUIRE_FALSE(stations.empty());
        }
        auto lease = kernel.acquire_world_lease();
        const auto serial = lease.world().get<StableIdentityState>()->next_serial;
        const auto missile_count = lease.world().count<Missile>();
        CHECK_FALSE(fire());
        CHECK(SimulationKernelCompositionTestAccess::rng_state_for_testing(kernel) == rng);
        CHECK(shooter.get<Ammo>()->missiles_remaining == ammo.missiles_remaining);
        CHECK(shooter.get<WeaponCooldown>()->last_fire_time == cooldown.last_fire_time);
        CHECK(shooter.get<Score>()->total_reward == score.total_reward);
        CHECK(shooter.get<Score>()->missiles_fired == score.missiles_fired);
        CHECK(shooter.get<Score>()->hits_landed == score.hits_landed);
        CHECK(shooter.get<Score>()->kills_confirmed == score.kills_confirmed);
        for (std::size_t i = 0; i < mounts.size(); ++i) {
            CHECK(shooter.get<NavalWeaponSystem>()->mounts[i].ready_count == mounts[i].ready_count);
            CHECK(shooter.get<NavalWeaponSystem>()->mounts[i].last_fire_time ==
                  mounts[i].last_fire_time);
        }
        for (std::size_t i = 0; i < weapons.size(); ++i) {
            CHECK(shooter.get<GroundWeaponState>()->weapons[i].ammunition == weapons[i].ammunition);
            CHECK(shooter.get<GroundWeaponState>()->weapons[i].last_fire_time_s ==
                  weapons[i].last_fire_time_s);
        }
        for (const auto &[station, fired] : stations) {
            CHECK(station.get<Munition>()->is_fired == fired);
        }
        CHECK(lease.world().get<StableIdentityState>()->next_serial == serial);
        CHECK(lease.world().count<Missile>() == missile_count);
        const auto events = kernel.export_recent_engagement_events();
        CHECK(events.launch_events.empty());
        CHECK(events.effects_events.empty());
        CHECK(events.component_damage_events.empty());
    }
};

constexpr ReleaseKind kReleaseKinds[] = {ReleaseKind::AirMissile, ReleaseKind::Vls,
                                         ReleaseKind::DeckGun, ReleaseKind::Ciws,
                                         ReleaseKind::Ground};

struct RejectingReleaseDamageBridge final : IWeaponReleaseDamageBridge {
    struct Hit {
        std::uint64_t attacker_id;
        std::uint64_t target_id;
        double damage;
        double fuse_distance;
    };
    std::vector<Hit> direct_hits;
    std::vector<Hit> proximity_hits;

    bool apply_direct_hit(std::uint64_t attacker_id, std::uint64_t target_id,
                          double damage) override {
        direct_hits.push_back({attacker_id, target_id, damage, 0.0});
        return false;
    }

    bool apply_proximity_hit(std::uint64_t attacker_id, std::uint64_t target_id, double damage,
                             double fuse_distance) override {
        proximity_hits.push_back({attacker_id, target_id, damage, fuse_distance});
        return false;
    }
};

} // namespace

// ---------------------------------------------------------------------------
// TEST_SUITE: simulation_kernel_smoke
// ---------------------------------------------------------------------------

TEST_SUITE("simulation_kernel_smoke") {

    TEST_CASE("repeated_construct_and_destroy") {
        // P2-B evidence: the production composition root must be reusable,
        // not merely valid for one process-lifetime construction.
        for (int iteration = 0; iteration < 8; ++iteration) {
            SimulationKernel kernel;
            CHECK(kernel.world_composition_generation() == 1);
            // Default shutdown happens in the destructor — explicitly call it
            // as well to retain the idempotence check in every iteration.
            kernel.shutdown();
        }
    }

    TEST_CASE("default_composition_exposes_identity_and_world_rebuild") {
        SimulationKernel kernel;
        CHECK(kernel.requested_composition_sha256() ==
              runtime::composition_contracts::generated::kDefaultCompatibilityRequestedSha256);
        CHECK(kernel.resolved_composition_sha256() ==
              runtime::composition_contracts::generated::kDefaultCompatibilityResolvedSha256);
        CHECK(kernel.world_composition_generation() == 1);

        const auto requested_before = kernel.requested_composition_sha256();
        const auto resolved_before = kernel.resolved_composition_sha256();
        std::string error;
        CHECK(SimulationKernelCompositionTestAccess::rebuild_world_composition_for_testing(
                  kernel, "mid_step", &error) == false);
        CHECK(error.find("runtime.composition.rebuild_barrier_rejected") != std::string::npos);
        CHECK(kernel.world_composition_generation() == 1);
        CHECK(kernel.requested_composition_sha256() == requested_before);
        CHECK(kernel.resolved_composition_sha256() == resolved_before);

        error.clear();
        CHECK(SimulationKernelCompositionTestAccess::rebuild_world_composition_for_testing(
            kernel, "world_rebuild", &error));
        CHECK(error.empty());
        CHECK(kernel.requested_composition_sha256() == requested_before);
        CHECK(kernel.resolved_composition_sha256() == resolved_before);
        CHECK(kernel.world_composition_generation() == 2);

        auto entity = kernel.spawn_unit(Side::Blue, "Aircraft", 0.0, 0.0, 1000.0, 0.0, 0.0, 0.0,
                                        100.0, 0.0, 0.0);
        CHECK(entity.is_valid());

        error.clear();
        CHECK_FALSE(SimulationKernelCompositionTestAccess::rebuild_world_composition_for_testing(
            kernel, "world_rebuild", &error));
        CHECK(error.find("non-quiescent world contains SimObject entities") != std::string::npos);
        CHECK(kernel.world_composition_generation() == 2);

        kernel.reset(42);
        error.clear();
        CHECK_FALSE(SimulationKernelCompositionTestAccess::rebuild_world_composition_for_testing(
            kernel, "world_rebuild", &error));
        CHECK(error.find("world state has been mutated") != std::string::npos);
        CHECK(kernel.world_composition_generation() == 2);
        CHECK(kernel.requested_composition_sha256() == requested_before);
        CHECK(kernel.resolved_composition_sha256() == resolved_before);
    }

    TEST_CASE("default_provider_publication_failure_rolls_back_without_dangling_refs") {
        SimulationKernel kernel;
        const auto requested_before = kernel.requested_composition_sha256();
        const auto resolved_before = kernel.resolved_composition_sha256();
        const auto generation_before = kernel.world_composition_generation();

        const auto probe = SimulationKernelCompositionTestAccess::
            probe_default_provider_publication_failure_for_testing(kernel);

        CHECK(probe.error_code == runtime::composition::kErrorLifecycleEffectCommitFailed);
        CHECK(probe.singleton_references_restored);
        CHECK(kernel.requested_composition_sha256() == requested_before);
        CHECK(kernel.resolved_composition_sha256() == resolved_before);
        CHECK(kernel.world_composition_generation() == generation_before);

        // The pre-existing production composition remains usable after the
        // failed staged composition has rolled back and torn down.
        kernel.step();
        CHECK(kernel.world_composition_generation() == generation_before);
    }

    TEST_CASE("raw_world_access_permanently_closes_the_rebuild_barrier") {
        SimulationKernel kernel;
        CHECK(kernel.world_composition_generation() == 1);
        {
            auto world_lease = kernel.acquire_world_lease();
            (void)world_lease.world();
        }

        std::string error;
        CHECK_FALSE(SimulationKernelCompositionTestAccess::rebuild_world_composition_for_testing(
            kernel, "world_rebuild", &error));
        CHECK(error.find("raw Flecs world access has been exposed") != std::string::npos);
        CHECK(kernel.world_composition_generation() == 1);
    }

    TEST_CASE("moved_from_world_leases_fail_closed") {
        SimulationKernel kernel;
        {
            auto lease = kernel.acquire_world_lease();
            auto moved = std::move(lease);
            CHECK_THROWS_AS(static_cast<void>(lease.world()), std::logic_error);
            CHECK(moved.world().count<SimObject>() == 0);
        }
        {
            const auto &const_kernel = kernel;
            auto lease = const_kernel.acquire_world_lease();
            auto moved = std::move(lease);
            CHECK_THROWS_AS(static_cast<void>(lease.world()), std::logic_error);
            CHECK(moved.world().count<SimObject>() == 0);
        }
    }

    TEST_CASE("world_lease_serializes_kernel_shutdown") {
        using namespace std::chrono_literals;

        SimulationKernel kernel;
        std::promise<void> shutdown_started;
        auto shutdown_started_future = shutdown_started.get_future();
        std::future<void> shutdown;

        {
            auto world_lease = kernel.acquire_world_lease();
            shutdown = std::async(std::launch::async, [&] {
                shutdown_started.set_value();
                kernel.shutdown();
            });
            shutdown_started_future.wait();
            CHECK(shutdown.wait_for(50ms) == std::future_status::timeout);
            CHECK(world_lease.world().count<SimObject>() == 0);
        }

        CHECK(shutdown.wait_for(2s) == std::future_status::ready);
        shutdown.get();
        CHECK_THROWS_AS(kernel.get_time_step(), std::logic_error);
    }

    TEST_CASE("provider_state_mutation_closes_the_rebuild_barrier_without_entities") {
        SimulationKernel kernel;
        kernel.set_wind(12.0, 225.0, 0.5);

        std::string error;
        CHECK_FALSE(SimulationKernelCompositionTestAccess::rebuild_world_composition_for_testing(
            kernel, "world_rebuild", &error));
        CHECK(error.find("world state has been mutated") != std::string::npos);
        CHECK(kernel.world_composition_generation() == 1);
    }

    TEST_CASE("truth_configuration_and_clock_mutations_close_the_rebuild_barrier") {
        auto expect_rejected = [](auto mutate) {
            SimulationKernel kernel;
            mutate(kernel);
            std::string error;
            CHECK_FALSE(
                SimulationKernelCompositionTestAccess::rebuild_world_composition_for_testing(
                    kernel, "world_rebuild", &error));
            CHECK(error.find("world state has been mutated") != std::string::npos);
            CHECK(kernel.world_composition_generation() == 1);
        };

        SUBCASE("missile tuning") {
            expect_rejected([](SimulationKernel &kernel) {
                kernel.set_missile_tuning(kernel.get_missile_tuning());
            });
        }
        SUBCASE("time step") {
            expect_rejected([](SimulationKernel &kernel) {
                kernel.set_time_step(kernel.get_time_step() * 2.0);
            });
        }
        SUBCASE("explicit reset") {
            expect_rejected([](SimulationKernel &kernel) { kernel.reset(7); });
        }
        SUBCASE("exact replay clock restore") {
            expect_rejected(
                [](SimulationKernel &kernel) { kernel.restore_exact_replay_world_time(0.0); });
        }
        SUBCASE("direct exact-stage execution") {
            expect_rejected([](SimulationKernel &kernel) {
                const auto inventory = kernel.exact_gpu_migration_stage_inventory();
                REQUIRE_FALSE(inventory.empty());
                REQUIRE(kernel.run_exact_stage_direct(inventory.front().name));
            });
        }
    }

    TEST_CASE("concurrent_world_rebuild_requests_are_serialized") {
        SimulationKernel kernel;
        constexpr int rebuild_count = 4;
        std::vector<int> results(rebuild_count, 0);
        std::vector<std::thread> workers;
        workers.reserve(rebuild_count);

        for (int index = 0; index < rebuild_count; ++index) {
            workers.emplace_back([&kernel, &results, index] {
                std::string error;
                results[index] =
                    SimulationKernelCompositionTestAccess::rebuild_world_composition_for_testing(
                        kernel, "world_rebuild", &error) &&
                            error.empty()
                        ? 1
                        : -1;
            });
        }
        for (auto &worker : workers) {
            worker.join();
        }

        CHECK(std::all_of(results.begin(), results.end(), [](int result) { return result == 1; }));
        CHECK(kernel.world_composition_generation() == 1 + rebuild_count);
    }

    TEST_CASE("native_lifecycle_generations_remain_unique_under_concurrent_allocation") {
        // The allocator is shared by independent native hosts, not protected by
        // any one SimulationKernel's world lock. Exercise the real allocator
        // directly under contention rather than relying on incidental races
        // while constructing expensive runtime objects elsewhere in the suite.
        constexpr int worker_count = 4;
        constexpr int batch_count = 64;
        constexpr int allocations_per_batch = 256;
        constexpr int allocations_per_worker = batch_count * allocations_per_batch;
        const auto before = next_native_runtime_lifecycle_generation();
        std::vector<std::vector<std::uint64_t>> generations(
            worker_count, std::vector<std::uint64_t>(allocations_per_worker));
        std::atomic<int> ready{0};
        std::atomic<bool> start{false};
        std::barrier batch_start(worker_count);
        std::vector<std::jthread> workers;
        workers.reserve(worker_count);

        for (int index = 0; index < worker_count; ++index) {
            workers.emplace_back([&, index](std::stop_token stop) {
                ready.fetch_add(1);
                while (!start.load()) {
                    // A partially constructed worker group must still unwind
                    // if launching a later thread fails.
                    if (stop.stop_requested()) return;
                    std::this_thread::yield();
                }
                for (int batch = 0; batch < batch_count; ++batch) {
                    batch_start.arrive_and_wait();
                    const int first = batch * allocations_per_batch;
                    for (int offset = 0; offset < allocations_per_batch; ++offset) {
                        generations[index][first + offset] =
                            next_native_runtime_lifecycle_generation();
                    }
                }
            });
        }
        while (ready.load() != worker_count) {
            std::this_thread::yield();
        }
        start.store(true);
        for (auto &worker : workers) {
            worker.join();
        }
        const auto after = next_native_runtime_lifecycle_generation();

        std::vector<std::uint64_t> all;
        all.reserve(worker_count * allocations_per_worker);
        for (const auto &local : generations) {
            CHECK(std::is_sorted(local.begin(), local.end()));
            all.insert(all.end(), local.begin(), local.end());
        }
        std::sort(all.begin(), all.end());
        REQUIRE_FALSE(all.empty());
        CHECK(std::adjacent_find(all.begin(), all.end()) == all.end());
        CHECK(before < all.front());
        CHECK(all.back() < after);
    }

    TEST_CASE("native_lifecycle_generation_retries_stale_observations_and_rejects_overflow") {
        using native_runtime_lifecycle::GenerationCounter;
        using native_runtime_lifecycle::GenerationCounterTestAccess;

        GenerationCounter counter;
        const auto observed = GenerationCounterTestAccess::observe(counter);
        REQUIRE(counter.next() == observed);
        // The original observation is now necessarily stale. This executes
        // the same production CAS retry path even on a single-core runner.
        CHECK(GenerationCounterTestAccess::claim(counter, observed) == observed + 1);
        CHECK(counter.next() == observed + 2);

        constexpr auto exhausted = std::numeric_limits<std::uint64_t>::max();
        GenerationCounter near_limit;
        GenerationCounterTestAccess::seed(near_limit, exhausted - 1);
        CHECK(near_limit.next() == exhausted - 1);
        CHECK_THROWS_AS(near_limit.next(), std::overflow_error);
        CHECK(GenerationCounterTestAccess::observe(near_limit) == exhausted);
    }

    TEST_CASE("reset_is_deterministic") {
        // Two kernels reset with the same seed should produce identical
        // initial state.
        SimulationKernel a;
        SimulationKernel b;
        a.reset(12345);
        b.reset(12345);

        auto ea = a.spawn_unit(Side::Blue, "Aircraft", 100.0, 200.0, 3000.0, 45.0, 0.0, 0.0, 150.0,
                               0.0, 0.0);
        auto eb = b.spawn_unit(Side::Blue, "Aircraft", 100.0, 200.0, 3000.0, 45.0, 0.0, 0.0, 150.0,
                               0.0, 0.0);

        REQUIRE(ea.is_valid());
        REQUIRE(eb.is_valid());

        // Step both kernels the same number of ticks.
        for (int i = 0; i < 10; ++i) {
            a.step();
            b.step();
        }

        auto pos_a = a.get_unit_position(ea.id());
        auto pos_b = b.get_unit_position(eb.id());

        REQUIRE(pos_a.size() == 3);
        REQUIRE(pos_b.size() == 3);

        // With identical seed & spawn params the two worlds must agree.
        CHECK(pos_a[0] == doctest::Approx(pos_b[0]));
        CHECK(pos_a[1] == doctest::Approx(pos_b[1]));
        CHECK(pos_a[2] == doctest::Approx(pos_b[2]));
    }

    TEST_CASE("default_profile_matches_air_relative_damping_short_trace_baseline") {
        // Bounded P2-B behavior gate. The trace is intentionally small and
        // fixed: reset(12345), spawn one Aircraft at the established smoke
        // coordinates, advance ten default steps, and compare position. The
        // Original pre-migration baseline: a618b423. Updated after #268 at
        // ea0e64da8 with MSVC 19.44: the default wind (10 m/s plus 4 m/s/km
        // shear) now consistently affects angular-rate damping. Restoring
        // only ground-speed normalization reproduced the original baseline
        // exactly. Keep the original tolerance; this is not a general replay
        // framework.
        SimulationKernel kernel;
        kernel.reset(12345);
        const auto entity = kernel.spawn_unit(Side::Blue, "Aircraft", 100.0, 200.0, 3000.0, 45.0,
                                              0.0, 0.0, 150.0, 0.0, 0.0);
        REQUIRE(entity.is_valid());

        for (int i = 0; i < 10; ++i) {
            kernel.step();
        }

        const auto position = kernel.get_unit_position(entity.id());
        REQUIRE(position.size() == 3);
        CHECK(position[0] == doctest::Approx(124.98344624888934).epsilon(1e-12));
        CHECK(position[1] == doctest::Approx(200.00005407179353).epsilon(1e-12));
        CHECK(position[2] == doctest::Approx(2999.8619647395867).epsilon(1e-12));
    }

    TEST_CASE("reset_with_different_seeds_both_work") {
        // Two kernels with different seeds should both be functional.
        // (Simple forward flight without commands is deterministic — RNG
        // divergence requires explicit stochastic behaviour.)
        SimulationKernel a;
        SimulationKernel b;
        a.reset(111);
        b.reset(999);

        auto ea =
            a.spawn_unit(Side::Blue, "Aircraft", 0.0, 0.0, 5000.0, 0.0, 0.0, 0.0, 200.0, 0.0, 0.0);
        auto eb =
            b.spawn_unit(Side::Blue, "Aircraft", 0.0, 0.0, 5000.0, 0.0, 0.0, 0.0, 200.0, 0.0, 0.0);
        REQUIRE(ea.is_valid());
        REQUIRE(eb.is_valid());

        for (int i = 0; i < 30; ++i) {
            a.step();
            b.step();
        }

        // Both units must still be active after 30 steps.
        CHECK(a.is_unit_active(ea.id()));
        CHECK(b.is_unit_active(eb.id()));

        // Positions should be finite (forward flight moved the aircraft).
        auto pa = a.get_unit_position(ea.id());
        auto pb = b.get_unit_position(eb.id());
        REQUIRE(pa.size() == 3);
        REQUIRE(pb.size() == 3);
        CHECK(std::isfinite(pa[0]));
        CHECK(std::isfinite(pb[0]));
    }

    TEST_CASE("spawn_unit_returns_valid_entity") {
        SimulationKernel kernel;
        kernel.reset(42);

        auto e = kernel.spawn_unit(Side::Blue, "Aircraft", 0.0, 0.0, 1000.0, 0.0, 0.0, 0.0, 100.0,
                                   0.0, 0.0);
        REQUIRE(e.is_valid());
        CHECK(kernel.is_unit_active(e.id()));
    }

    TEST_CASE("spawn_unit_position_is_correct") {
        SimulationKernel kernel;
        kernel.reset(42);

        auto e = kernel.spawn_unit(Side::Red, "Aircraft", 1234.0, 5678.0, 9000.0, 90.0, 10.0, -5.0,
                                   200.0, 50.0, 10.0);
        REQUIRE(e.is_valid());

        auto pos = kernel.get_unit_position(e.id());
        REQUIRE(pos.size() == 3);
        CHECK(pos[0] == doctest::Approx(1234.0));
        CHECK(pos[1] == doctest::Approx(5678.0));
        CHECK(pos[2] == doctest::Approx(9000.0));
    }

    TEST_CASE("spawn_unit_velocity_is_correct") {
        SimulationKernel kernel;
        kernel.reset(42);

        auto e = kernel.spawn_unit(Side::Blue, "Aircraft", 0.0, 0.0, 5000.0, 0.0, 0.0, 0.0, 150.0,
                                   30.0, 5.0);
        REQUIRE(e.is_valid());

        auto vel = kernel.get_unit_velocity(e.id());
        REQUIRE(vel.size() == 3);
        CHECK(vel[0] == doctest::Approx(150.0));
        CHECK(vel[1] == doctest::Approx(30.0));
        CHECK(vel[2] == doctest::Approx(5.0));
    }

    TEST_CASE("step_does_not_crash_over_many_ticks") {
        SimulationKernel kernel;
        kernel.reset(42);

        auto e = kernel.spawn_unit(Side::Blue, "Aircraft", 0.0, 0.0, 5000.0, 0.0, 0.0, 0.0, 250.0,
                                   0.0, 0.0);
        REQUIRE(e.is_valid());

        // 600 steps = 10 seconds at 60 Hz.
        for (int i = 0; i < 600; ++i) {
            kernel.step();
            REQUIRE(kernel.is_unit_active(e.id()));
        }

        // After stepping, position should have moved from origin.
        auto pos = kernel.get_unit_position(e.id());
        REQUIRE(all_finite(pos));
        // Any component should be non-zero after 600 steps at 250 m/s.
        bool moved = (std::abs(pos[0]) > 1.0 || std::abs(pos[1]) > 1.0);
        CHECK(moved);
    }

    TEST_CASE("spawn_multiple_units") {
        SimulationKernel kernel;
        kernel.reset(42);

        auto b1 = kernel.spawn_unit(Side::Blue, "Aircraft", 0.0, 0.0, 5000.0, 0.0, 0.0, 0.0, 200.0,
                                    0.0, 0.0);
        auto b2 = kernel.spawn_unit(Side::Blue, "Aircraft", 1000.0, 0.0, 5000.0, 0.0, 0.0, 0.0,
                                    200.0, 0.0, 0.0);
        auto r1 = kernel.spawn_unit(Side::Red, "Aircraft", 5000.0, 5000.0, 5000.0, 180.0, 0.0, 0.0,
                                    200.0, 0.0, 0.0);
        REQUIRE(b1.is_valid());
        REQUIRE(b2.is_valid());
        REQUIRE(r1.is_valid());

        auto all = kernel.get_all_units();
        CHECK(all.size() >= 3);
    }

    TEST_CASE("shutdown_is_idempotent") {
        SimulationKernel kernel;
        kernel.reset(42);
        kernel.spawn_unit(Side::Blue, "Aircraft", 0.0, 0.0, 1000.0, 0.0, 0.0, 0.0, 100.0, 0.0, 0.0);

        kernel.shutdown();
        // Second shutdown must not crash or throw.
        kernel.shutdown();

        CHECK_THROWS_AS(kernel.reset(7), std::logic_error);
        CHECK_THROWS_AS(kernel.step(), std::logic_error);
        CHECK_THROWS_AS(kernel.set_time_step(0.1), std::logic_error);
        CHECK_THROWS_AS(kernel.load_database("examples/config/database"), std::logic_error);
        CHECK_THROWS_AS(kernel.spawn_unit(Side::Blue, "Aircraft", 0.0, 0.0, 1000.0, 0.0, 0.0, 0.0,
                                          0.0, 0.0, 0.0),
                        std::logic_error);
        CHECK_THROWS_AS(kernel.set_wind(10.0, 270.0, 0.0), std::logic_error);
        CHECK_THROWS_AS(kernel.clear_zones(), std::logic_error);
        CHECK_THROWS_AS(kernel.set_missile_tuning(MissileTuning{}), std::logic_error);
        CHECK_THROWS_AS(kernel.fire_missile(1, 2), std::logic_error);
        CHECK_THROWS_AS(kernel.fire_naval_weapon(1, 2, 0), std::logic_error);
    }

    TEST_CASE("spawn_unit_side_assignment") {
        SimulationKernel kernel;
        kernel.reset(42);

        auto blue = kernel.spawn_unit(Side::Blue, "Aircraft", 0.0, 0.0, 1000.0, 0.0, 0.0, 0.0,
                                      100.0, 0.0, 0.0);
        auto red = kernel.spawn_unit(Side::Red, "Aircraft", 0.0, 0.0, 1000.0, 0.0, 0.0, 0.0, 100.0,
                                     0.0, 0.0);
        auto neutral = kernel.spawn_unit(Side::Neutral, "Aircraft", 0.0, 0.0, 1000.0, 0.0, 0.0, 0.0,
                                         100.0, 0.0, 0.0);

        REQUIRE(blue.is_valid());
        REQUIRE(red.is_valid());
        REQUIRE(neutral.is_valid());

        // Three distinct entities must have different ids.
        CHECK(blue.id() != red.id());
        CHECK(blue.id() != neutral.id());
        CHECK(red.id() != neutral.id());

        // All must be reported active.
        CHECK(kernel.is_unit_active(blue.id()));
        CHECK(kernel.is_unit_active(red.id()));
        CHECK(kernel.is_unit_active(neutral.id()));
    }

    TEST_CASE("spawn_ship_unit") {
        SimulationKernel kernel;
        kernel.reset(42);

        // Ships do not have a flight model; they use naval motion systems.
        auto ship =
            kernel.spawn_unit(Side::Blue, "Ship", 0.0, 0.0, 0.0, 45.0, 0.0, 0.0, 10.0, 0.0, 0.0);
        REQUIRE(ship.is_valid());
        CHECK(kernel.is_unit_active(ship.id()));

        // Stepping should not crash even though Ship uses different physics.
        for (int i = 0; i < 10; ++i) {
            kernel.step();
            REQUIRE(kernel.is_unit_active(ship.id()));
        }

        auto pos = kernel.get_unit_position(ship.id());
        REQUIRE(all_finite(pos));
        CHECK(std::hypot(pos[0], pos[1]) > 0.0);
    }

    TEST_CASE("spawn_missile_unit") {
        SimulationKernel kernel;
        kernel.reset(42);

        auto missile = kernel.spawn_unit(Side::Red, "Missile", 0.0, 0.0, 3000.0, 0.0, 0.0, 0.0,
                                         600.0, 0.0, 0.0);
        REQUIRE(missile.is_valid());
        CHECK(kernel.is_unit_active(missile.id()));

        // Missiles may have limited lifetime; step a few ticks and accept
        // either active or destroyed — the contract is "no crash".
        for (int i = 0; i < 5; ++i) {
            kernel.step();
        }
        // Simply reaching here without a crash is the success condition.
        CHECK(true);
    }

    TEST_CASE("fire_missile_requires_inventory_and_records_actual_ammo_delta") {
        SimulationKernel kernel;
        kernel.reset(42);

        auto attacker = kernel.spawn_unit(Side::Blue, "Aircraft", 0.0, 0.0, 3000.0, 0.0, 0.0, 0.0,
                                          250.0, 0.0, 0.0);
        auto target = kernel.spawn_unit(Side::Red, "Aircraft", 12000.0, 0.0, 3000.0, 180.0, 0.0,
                                        0.0, -200.0, 0.0, 0.0);
        REQUIRE(attacker.is_valid());
        REQUIRE(target.is_valid());

        auto world_lease = kernel.acquire_world_lease();
        auto attacker_entity = world_lease.world().entity(attacker.id());
        attacker_entity.remove<Ammo>();
        attacker_entity.remove<NavalWeaponSystem>();
        kernel.set_weapon_cooldown(attacker.id(), 0.0, -1.0);

        Detection track{};
        track.target_id = target.id();
        track.range = 12000.0;
        track.bearing = 0.0;
        track.elevation = 0.0;
        track.closing_speed = 450.0;
        track.signal_strength = 1.0;
        track.local_sensor_hit = true;
        kernel.set_contact_list(attacker.id(), {track});

        const auto blocked = kernel.fire_missile(attacker.id(), target.id());
        CHECK_FALSE(blocked.is_valid());
        CHECK(kernel.export_recent_engagement_events().launch_events.empty());

        attacker_entity.set<Ammo>({1, 1});
        const auto launched = kernel.fire_missile(attacker.id(), target.id());
        REQUIRE(launched.is_valid());

        const Ammo *remaining = attacker_entity.get<Ammo>();
        REQUIRE(remaining != nullptr);
        CHECK(remaining->missiles_remaining == 0);

        const auto events = kernel.export_recent_engagement_events();
        REQUIRE(events.launch_events.size() == 1);
        CHECK(events.launch_events.front().accepted);
        CHECK(events.launch_events.front().ammo_delta == -1);
        CHECK(events.launch_events.front().spawned_munition.entity_id == launched.id());
    }

    TEST_CASE("naval threat assignment chooses nearest tactical hostile and gates hold") {
        SimulationKernel kernel;
        kernel.reset(911);
        auto shooter =
            kernel.spawn_unit(Side::Blue, "Ship", 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0);
        auto near_target =
            kernel.spawn_unit(Side::Red, "Missile", 900.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0);
        auto far_target =
            kernel.spawn_unit(Side::Red, "Missile", 1800.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0);
        REQUIRE(shooter.is_valid());
        REQUIRE(near_target.is_valid());
        REQUIRE(far_target.is_valid());

        auto lease = kernel.acquire_world_lease();
        auto shooter_entity = lease.world().entity(shooter.id());
        const auto make_track = [](std::uint64_t id, double range) {
            SystemTrack track{};
            track.track_id = id;
            track.entity_id = id;
            track.range = range;
            track.main_source = TrackSource::Radar;
            track.local_source = TrackSource::Radar;
            track.classification = TrackClass::Hostile;
            track.status = TrackStatus::Confirmed;
            track.confidence = 0.95;
            track.quality = 0.95;
            return track;
        };
        TrackDatabase database{};
        database.tracks.push_back(make_track(far_target.id(), 1800.0));
        database.tracks.push_back(make_track(near_target.id(), 900.0));
        shooter_entity.set<TrackDatabase>(database);
        shooter_entity.set<ContactList>({{
            Detection{near_target.id(), 900.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0, true, 0.0},
            Detection{far_target.id(), 1800.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0, true, 0.0},
        }});
        NavalWeaponMountDefinition mount{};
        mount.mount_id = "test_ciws";
        mount.weapon_type = NavalWeaponType::Ciws;
        mount.ready_count = 4;
        mount.max_ready_count = 4;
        mount.cooldown_s = 0.5;
        mount.engagement_range_m = 2500.0;
        mount.hit_probability = 0.5;
        mount.damage_per_hit = 1.0;
        shooter_entity.set<NavalWeaponSystem>({{mount}});
        MissionCommand mission{};
        mission.active = true;
        mission.authorization_to_fire = true;
        mission.roe_state = kNavalRoeEngage;
        mission.engagement_authority_holder_id = shooter.id();
        mission.command_code = kMissionCommandCodeNavalAutoCloseInDefense;
        shooter_entity.set<MissionCommand>(mission);
        // Sensor/track-manager systems own lifecycle state; this fixture already supplies a
        // confirmed tactical track, so evaluate the maintained Naval seam directly.
        const bool scheduled = naval_fire_control::evaluate(
            mission, lease.world(), database, *shooter_entity.get<ContactList>(),
            *shooter_entity.get<NavalWeaponSystem>(), 0.0, shooter.id());
        CHECK(scheduled);
        CHECK(mission.assigned_target_id == near_target.id());
        CHECK(mission.assigned_target_track_id == near_target.id());
        CHECK(mission.threat_state == naval_fire_control::kThreatCritical);
        auto hold = mission;
        hold.roe_state = kNavalRoeHold;
        CHECK_FALSE(naval_fire_control::evaluate(
            hold, lease.world(), database, *shooter_entity.get<ContactList>(),
            *shooter_entity.get<NavalWeaponSystem>(), 0.0, shooter.id()));
        CHECK(hold.threat_state == naval_fire_control::kThreatUnknown);
        auto unspecified_roe = mission;
        unspecified_roe.roe_state = 0;
        CHECK_FALSE(naval_fire_control::evaluate(
            unspecified_roe, lease.world(), database, *shooter_entity.get<ContactList>(),
            *shooter_entity.get<NavalWeaponSystem>(), 0.0, shooter.id()));
        CHECK(unspecified_roe.threat_state == naval_fire_control::kThreatUnknown);
        auto missing_authority = mission;
        missing_authority.engagement_authority_holder_id = 0;
        missing_authority.engagement_authority_grantor_id = 0;
        missing_authority.officer_in_tactical_command = 0;
        CHECK_FALSE(naval_fire_control::evaluate(
            missing_authority, lease.world(), database, *shooter_entity.get<ContactList>(),
            *shooter_entity.get<NavalWeaponSystem>(), 0.0, shooter.id()));
        CHECK(missing_authority.threat_state == naval_fire_control::kThreatUnknown);
    }

    TEST_CASE("naval mission weapon release engages aircraft, enforces otc delegation, and "
              "prevents explicit retargeting") {
        SimulationKernel kernel;
        kernel.reset(912);
        kernel.set_time_step(0.5);
        REQUIRE(kernel.load_database("examples/config/database"));

        auto otc = kernel.spawn_unit(Side::Blue, "CSG_US_CVN-78_Gerald_R_Ford", 0.0, 0.0, 0.0, 0.0,
                                     0.0, 0.0, 0.0, 0.0, 0.0);
        auto shooter = kernel.spawn_unit(Side::Blue, "DDG-51_Flight_I_USS_Arleigh_Burke", 2000.0,
                                         0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0);
        auto hostile_aircraft = kernel.spawn_unit(Side::Red, "F-16C_Block50", 2000.0, 20000.0,
                                                  5000.0, 180.0, 0.0, 0.0, 0.0, -200.0, 0.0);
        auto hostile_ship = kernel.spawn_unit(Side::Red, "DDG-51_Flight_I_USS_Arleigh_Burke",
                                              2000.0, 15000.0, 0.0, 180.0, 0.0, 0.0, 0.0, 0.0, 0.0);
        REQUIRE(otc.is_valid());
        REQUIRE(shooter.is_valid());
        REQUIRE(hostile_aircraft.is_valid());
        REQUIRE(hostile_ship.is_valid());

        const auto seed_track = [&](std::uint64_t target_id, double range_m) {
            Detection det{};
            det.target_id = target_id;
            det.range = range_m;
            det.bearing = 0.0;
            det.elevation = 5.0;
            det.closing_speed = 200.0;
            det.signal_strength = 1.0;
            det.sensor_type = static_cast<int>(SensorType::Radar);
            det.local_sensor_hit = true;
            return det;
        };
        for (int step = 0; step < 3; ++step) {
            auto d_air = seed_track(hostile_aircraft.id(), 20000.0 - step * 100.0);
            auto d_ship = seed_track(hostile_ship.id(), 15000.0);
            d_air.timestamp = step * 0.5;
            d_ship.timestamp = step * 0.5;
            kernel.set_contact_list(shooter.id(), {d_air, d_ship});
            kernel.step();
        }

        const auto vls_count = [&]() {
            return kernel.debug_get_naval_weapon_counts(shooter.id())[1];
        };
        const double vls_before = vls_count();

        // 1. Explicit type-incompatible ship target on AreaAirDefense must NOT fall through
        //    to hostile_aircraft on either tick 1 or tick 2, and preserves assigned_target_id.
        MissionCommand bad_explicit{};
        bad_explicit.active = true;
        bad_explicit.command_code = kMissionCommandCodeNavalAreaAirDefense;
        bad_explicit.roe_state = kNavalRoeEngage;
        bad_explicit.authorization_to_fire = true;
        bad_explicit.officer_in_tactical_command = otc.id();
        bad_explicit.engagement_authority_grantor_id = otc.id();
        bad_explicit.engagement_authority_holder_id = shooter.id();
        bad_explicit.assigned_target_id = hostile_ship.id();
        kernel.set_mission_command(shooter.id(), bad_explicit);
        kernel.step();
        kernel.step();
        CHECK(vls_count() == doctest::Approx(vls_before));
        CHECK(kernel.get_mission_command(shooter.id()).assigned_target_id == hostile_ship.id());

        // 2. Subordinate self-grant (grantor == shooter != OTC) must be rejected.
        MissionCommand self_grant = bad_explicit;
        self_grant.assigned_target_id = hostile_aircraft.id();
        self_grant.engagement_authority_grantor_id = shooter.id();
        kernel.set_mission_command(shooter.id(), self_grant);
        kernel.step();
        CHECK(vls_count() == doctest::Approx(vls_before));

        // 3. All-zero/missing authority chain must fail closed even with Engage ROE and auth=true.
        MissionCommand missing_authority = self_grant;
        missing_authority.officer_in_tactical_command = 0;
        missing_authority.engagement_authority_grantor_id = 0;
        missing_authority.engagement_authority_holder_id = 0;
        kernel.set_mission_command(shooter.id(), missing_authority);
        kernel.step();
        CHECK(vls_count() == doctest::Approx(vls_before));
        CHECK_FALSE(kernel.get_mission_command(shooter.id()).weapon_release_consumed);

        // 4. Unspecified ROE (0) must fail closed even with a populated OTC delegation chain.
        MissionCommand unspecified_roe = self_grant;
        unspecified_roe.engagement_authority_grantor_id = otc.id();
        unspecified_roe.roe_state = 0;
        kernel.set_mission_command(shooter.id(), unspecified_roe);
        kernel.step();
        CHECK(vls_count() == doctest::Approx(vls_before));
        CHECK_FALSE(kernel.get_mission_command(shooter.id()).weapon_release_consumed);

        // 5. Valid OTC delegation (OTC == grantor == otc, holder == shooter, ROE Engage) fires VLS.
        MissionCommand valid_delegation = self_grant;
        valid_delegation.engagement_authority_grantor_id = otc.id();
        kernel.set_mission_command(shooter.id(), valid_delegation);
        kernel.step();
        CHECK(vls_count() == doctest::Approx(vls_before - 1.0));
        CHECK(kernel.get_mission_command(shooter.id()).weapon_release_consumed);
    }

    TEST_CASE("release_admission rejects stale and unstamped tracks without side effects") {
        for (const auto kind : kReleaseKinds) {
            CAPTURE(static_cast<int>(kind));
            for (bool dead : {false, true}) {
                CAPTURE(dead);
                ReleaseAdmissionFixture fixture(kind);
                if (dead) {
                    fixture.target.destruct();
                } else {
                    fixture.target.remove<StableEntitySerial>();
                }
                fixture.check_rejected_without_side_effects();
            }
        }
    }

    TEST_CASE("release_admission rejects self and known friendly targets") {
        for (const auto kind : kReleaseKinds) {
            CAPTURE(static_cast<int>(kind));
            for (bool self : {false, true}) {
                CAPTURE(self);
                ReleaseAdmissionFixture fixture(kind);
                if (self) {
                    fixture.target_id = fixture.shooter.id();
                    Detection track{};
                    track.target_id = fixture.target_id;
                    fixture.shooter.set<ContactList>({{track}});
                } else {
                    fixture.target.set<Alliance>({Side::Blue});
                }
                fixture.check_rejected_without_side_effects();
            }
        }
    }

    TEST_CASE("release_admission preserves neutral and unknown naval and air semantics") {
        for (const auto kind :
             {ReleaseKind::AirMissile, ReleaseKind::Vls, ReleaseKind::DeckGun, ReleaseKind::Ciws}) {
            CAPTURE(static_cast<int>(kind));
            for (const auto side : {Side::Neutral, Side::Unknown}) {
                CAPTURE(static_cast<int>(side));
                ReleaseAdmissionFixture fixture(kind);
                fixture.shooter.set<Alliance>({side});
                fixture.target.set<Alliance>({side});
                CHECK(fixture.fire());
            }
        }
    }

    TEST_CASE("release_admission rejects destroyed shooters without events or random draws") {
        for (const auto kind : kReleaseKinds) {
            CAPTURE(static_cast<int>(kind));
            ReleaseAdmissionFixture fixture(kind);
            const auto rng =
                SimulationKernelCompositionTestAccess::rng_state_for_testing(fixture.kernel);
            fixture.shooter.destruct();
            CHECK_FALSE(fixture.fire());
            CHECK(SimulationKernelCompositionTestAccess::rng_state_for_testing(fixture.kernel) ==
                  rng);
            CHECK(fixture.kernel.export_recent_engagement_events().launch_events.empty());
        }
    }

    TEST_CASE("release_admission consumes shared platform damage authority") {
        for (const auto kind : kReleaseKinds) {
            CAPTURE(static_cast<int>(kind));
            for (int disable = 0; disable < 5; ++disable) {
                CAPTURE(disable);
                ReleaseAdmissionFixture fixture(kind);
                PlatformDamageState damage{};
                switch (disable) {
                case 0:
                    damage.mission_kill = true;
                    break;
                case 1:
                    damage.loss_state = PlatformLossState::Lost;
                    break;
                case 2:
                    damage.mission_capability = 0.25;
                    break;
                case 3:
                    damage.mission_capability = std::numeric_limits<double>::quiet_NaN();
                    break;
                case 4:
                    fixture.shooter.get_mut<Health>()->current_hp = 0.0;
                    break;
                }
                fixture.shooter.set<PlatformDamageState>(damage);
                fixture.check_rejected_without_side_effects();
                // A sensor/mobility loss alone is not a firepower kill. Recover the shared
                // release authority without changing inventory, then prove the fixture fires.
                damage.mission_capability = 0.26;
                damage.mission_kill = false;
                damage.loss_state = PlatformLossState::MobilityKill;
                damage.mobility_kill = true;
                damage.sensor_kill = true;
                fixture.shooter.set<PlatformDamageState>(damage);
                fixture.shooter.get_mut<Health>()->current_hp = 100.0;
                CHECK(fixture.fire());
            }
        }
    }

    TEST_CASE("release_admission VLS validates track and actual range before consumption") {
        for (int invalid = 0; invalid < 8; ++invalid) {
            CAPTURE(invalid);
            ReleaseAdmissionFixture fixture(ReleaseKind::Vls);
            auto *track = &fixture.shooter.get_mut<ContactList>()->contacts.front();
            auto *mount = &fixture.shooter.get_mut<NavalWeaponSystem>()->mounts.front();
            switch (invalid) {
            case 0:
                track->range = 10001.0;
                break;
            case 1:
                fixture.target.get_mut<Transform>()->y = 10001.0;
                break;
            case 2:
                track->range = std::numeric_limits<double>::quiet_NaN();
                break;
            case 3:
                track->range = -1.0;
                break;
            case 4:
                mount->engagement_range_m = 0.0;
                break;
            case 5:
                mount->engagement_range_m = std::numeric_limits<double>::infinity();
                break;
            case 6:
                fixture.target.remove<Transform>();
                break;
            case 7:
                fixture.target.get_mut<Transform>()->z = std::numeric_limits<double>::quiet_NaN();
                break;
            }
            fixture.check_rejected_without_side_effects();
        }
        ReleaseAdmissionFixture boundary(ReleaseKind::Vls);
        boundary.target.get_mut<Transform>()->y = 10000.0;
        boundary.shooter.get_mut<ContactList>()->contacts.front().range = 10000.0;
        CHECK(boundary.fire());
    }

    TEST_CASE("release_admission VLS skips partial mounts and supports non-consuming mounts") {
        for (bool consumes : {true, false}) {
            CAPTURE(consumes);
            ReleaseAdmissionFixture fixture(ReleaseKind::Vls);
            auto *system = fixture.shooter.get_mut<NavalWeaponSystem>();
            auto partial = system->mounts.front();
            partial.mount_id = "partial";
            partial.ready_count = 1;
            partial.ammo_per_shot = 2;
            auto backup = partial;
            backup.mount_id = "backup";
            backup.consumes_ready_count = consumes;
            backup.ready_count = consumes ? 4 : 0;
            system->mounts = {partial, backup};
            REQUIRE(fixture.fire());
            const auto &mounts = fixture.shooter.get<NavalWeaponSystem>()->mounts;
            CHECK(mounts[0].ready_count == 1);
            CHECK(mounts[0].last_fire_time == -1.0);
            CHECK(mounts[1].ready_count == (consumes ? 2 : 0));
            CHECK(mounts[1].last_fire_time == 0.0);
            const auto events = fixture.kernel.export_recent_engagement_events();
            REQUIRE(events.launch_events.size() == 1);
            CHECK(events.launch_events.front().selected_launcher == "backup");
            // The chosen mount still enforces cooldown even without counted ammunition.
            CHECK_FALSE(fixture.fire());
            CHECK(fixture.kernel.export_recent_engagement_events().launch_events.size() == 1);
        }
    }

    TEST_CASE("release_admission naval auto-selection skips friendly self and stale contacts") {
        for (bool ciws : {false, true}) {
            CAPTURE(ciws);
            ReleaseAdmissionFixture fixture(ciws ? ReleaseKind::Ciws : ReleaseKind::DeckGun);
            auto &kernel = fixture.kernel;
            const char *unit = ciws ? "Missile" : "Ship";
            auto friendly =
                kernel.spawn_unit(Side::Blue, unit, 0.0, 10.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0);
            auto hostile =
                kernel.spawn_unit(Side::Red, unit, 0.0, 1000.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0);
            auto stale =
                kernel.spawn_unit(Side::Red, unit, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0);
            auto unstamped =
                kernel.spawn_unit(Side::Red, unit, 0.0, 2.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0);
            REQUIRE(friendly.is_alive());
            REQUIRE(hostile.is_alive());
            unstamped.remove<StableEntitySerial>();
            std::vector<Detection> tracks;
            TrackDatabase database{};
            for (const auto entity : {fixture.shooter, stale, unstamped, friendly, hostile}) {
                const double range = entity == hostile ? 1000.0 : 1.0;
                Detection track{};
                track.target_id = entity.id();
                track.range = range;
                tracks.push_back(track);
                SystemTrack sys_track{};
                sys_track.track_id = entity.id();
                sys_track.entity_id = entity.id();
                sys_track.range = range;
                sys_track.main_source = TrackSource::Radar;
                sys_track.local_source = TrackSource::Radar;
                sys_track.classification = TrackClass::Hostile;
                sys_track.status = TrackStatus::Confirmed;
                sys_track.confidence = 0.95;
                sys_track.quality = 0.95;
                database.tracks.push_back(sys_track);
            }
            stale.destruct();
            fixture.shooter.set<ContactList>({tracks});
            fixture.shooter.set<TrackDatabase>(database);
            MissionCommand mission{};
            mission.active = true;
            mission.authorization_to_fire = true;
            mission.roe_state = kNavalRoeEngage;
            mission.engagement_authority_holder_id = fixture.shooter.id();
            mission.command_code = ciws ? kMissionCommandCodeNavalAutoCloseInDefense
                                        : kMissionCommandCodeNavalSurfaceEngage;
            fixture.shooter.set<MissionCommand>(mission);
            const auto friendly_hp = friendly.get<Health>()->current_hp;
            auto lease = kernel.acquire_world_lease();
            auto *service = lease.world().get<WeaponReleaseServiceRef>()->service;
            REQUIRE(service != nullptr);
            CHECK(service->fire_naval_weapon_from_mission_command(fixture.shooter.id()));
            CHECK(friendly.is_alive());
            CHECK(friendly.get<Health>()->current_hp == friendly_hp);
            CHECK(fixture.shooter.get<NavalWeaponSystem>()->mounts.front().ready_count == 3);
            if (ciws) CHECK_FALSE(hostile.is_alive());
        }
    }

    TEST_CASE("release_admission invalid explicit naval assignment does not retarget") {
        ReleaseAdmissionFixture fixture(ReleaseKind::DeckGun);
        fixture.target.set<Alliance>({Side::Blue});
        auto hostile = fixture.kernel.spawn_unit(Side::Red, "Ship", 0.0, 2000.0, 0.0, 0.0, 0.0, 0.0,
                                                 0.0, 0.0, 0.0);
        REQUIRE(hostile.is_alive());
        Detection track{};
        track.target_id = hostile.id();
        track.range = 2000.0;
        fixture.shooter.get_mut<ContactList>()->contacts.push_back(track);
        const auto make_track = [](std::uint64_t id, double range) {
            SystemTrack sys_track{};
            sys_track.track_id = id;
            sys_track.entity_id = id;
            sys_track.range = range;
            sys_track.main_source = TrackSource::Radar;
            sys_track.local_source = TrackSource::Radar;
            sys_track.classification = TrackClass::Hostile;
            sys_track.status = TrackStatus::Confirmed;
            sys_track.confidence = 0.95;
            sys_track.quality = 0.95;
            return sys_track;
        };
        TrackDatabase database{};
        database.tracks.push_back(make_track(fixture.target_id, 1000.0));
        database.tracks.push_back(make_track(hostile.id(), 2000.0));
        fixture.shooter.set<TrackDatabase>(database);
        MissionCommand mission{};
        mission.active = true;
        mission.authorization_to_fire = true;
        mission.roe_state = kNavalRoeEngage;
        mission.engagement_authority_holder_id = fixture.shooter.id();
        mission.command_code = kMissionCommandCodeNavalSurfaceEngage;
        mission.assigned_target_id = fixture.target_id;
        fixture.shooter.set<MissionCommand>(mission);
        auto lease = fixture.kernel.acquire_world_lease();
        auto *service = lease.world().get<WeaponReleaseServiceRef>()->service;
        REQUIRE(service != nullptr);
        CHECK_FALSE(service->fire_naval_weapon_from_mission_command(fixture.shooter.id()));
        CHECK(fixture.kernel.export_recent_engagement_events().launch_events.empty());
        CHECK(fixture.shooter.get<NavalWeaponSystem>()->mounts.front().ready_count == 4);
    }

    TEST_CASE("spawn_submarine_unit") {
        SimulationKernel kernel;
        kernel.reset(42);

        auto sub = kernel.spawn_unit(Side::Blue, "Submarine", 0.0, 0.0, -50.0, 0.0, 0.0, 0.0, 5.0,
                                     0.0, 0.0);
        REQUIRE(sub.is_valid());
        CHECK(kernel.is_unit_active(sub.id()));

        for (int i = 0; i < 10; ++i) {
            kernel.step();
            REQUIRE(kernel.is_unit_active(sub.id()));
        }
        const auto position = kernel.get_unit_position(sub.id());
        CHECK(std::hypot(position[0], position[1]) > 0.0);
    }

    TEST_CASE("builtin and database naval platforms integrate declared velocity") {
        for (const auto &name : {"Ship", "Submarine", "DDG-51_Flight_I_USS_Arleigh_Burke",
                                 "CSG_US_SSN_Virginia_Block_III_IV"}) {
            CAPTURE(name);
            const bool submarine =
                std::string(name) == "Submarine" || std::string(name).starts_with("CSG_US_SSN");
            SimulationKernel kernel;
            kernel.reset(13);
            kernel.set_time_step(0.05);
            REQUIRE(kernel.load_database("examples/config/database"));
            auto unit = kernel.spawn_unit(Side::Blue, name, 1000000, 1000000, submarine ? -50 : 0,
                                          0, 0, 0, 0, 8, 0);
            REQUIRE(unit.is_valid());
            const auto before = kernel.get_unit_position(unit.id());
            for (int step = 0; step < 100; ++step)
                kernel.step();
            REQUIRE(kernel.is_unit_active(unit.id()));
            const auto after = kernel.get_unit_position(unit.id());
            const auto velocity = kernel.get_unit_velocity(unit.id());
            CHECK(after[1] - before[1] == doctest::Approx(40.0).epsilon(0.01));
            CHECK(velocity[1] == doctest::Approx(8.0).epsilon(0.01));
            CHECK(after[2] == doctest::Approx(before[2]));
            const auto inst = kernel.get_instrument_state(unit.id());
            CHECK(inst.ground_speed_mps == doctest::Approx(8.0).epsilon(0.01));
        }
    }

    TEST_CASE("get_unit_health_for_newly_spawned_unit") {
        SimulationKernel kernel;
        kernel.reset(42);

        auto e = kernel.spawn_unit(Side::Blue, "Aircraft", 0.0, 0.0, 5000.0, 0.0, 0.0, 0.0, 150.0,
                                   0.0, 0.0);
        REQUIRE(e.is_valid());

        auto health = kernel.get_unit_health(e.id());
        REQUIRE(health.size() == 2);
        CHECK(health[0] == doctest::Approx(100.0)); // current
        CHECK(health[1] == doctest::Approx(100.0)); // max
    }

    TEST_CASE("get_unit_fuel_is_finite") {
        SimulationKernel kernel;
        kernel.reset(42);

        auto e = kernel.spawn_unit(Side::Blue, "Aircraft", 0.0, 0.0, 5000.0, 0.0, 0.0, 0.0, 150.0,
                                   0.0, 0.0);
        REQUIRE(e.is_valid());

        auto fuel = kernel.get_unit_fuel(e.id());
        REQUIRE(fuel.size() == 4);
        CHECK(all_finite(fuel));
    }

    TEST_CASE("missing_unit_definition_file_fails_closed") {
        SimulationKernel kernel;
        kernel.reset(42);

        std::string error;
        CHECK_FALSE(
            kernel.load_unit_definitions("__ef_test_missing_unit_definitions__.json", &error));
        CHECK_FALSE(error.empty());
    }

    TEST_CASE("set_command_link_clamps_values_and_adds_pending_transports") {
        SimulationKernel kernel;
        kernel.reset(42);

        auto e = kernel.spawn_unit(Side::Blue, "Aircraft", 0.0, 0.0, 5000.0, 0.0, 0.0, 0.0, 150.0,
                                   0.0, 0.0);
        REQUIRE(e.is_valid());

        kernel.set_command_link(e.id(), -5.0, 2.0);

        auto world_lease = kernel.acquire_world_lease();
        auto entity = world_lease.world().entity(e.id());
        const CommandLink *link = entity.get<CommandLink>();
        REQUIRE(link != nullptr);
        CHECK(link->latency_s == doctest::Approx(0.0));
        CHECK(link->drop_prob == doctest::Approx(1.0));
        CHECK(entity.get<PendingMovementCommand>() != nullptr);
        CHECK(entity.get<PendingActionCommand>() != nullptr);
        CHECK(entity.get<PendingMissionCommand>() != nullptr);
        CHECK(entity.get<MissionCommandPendingQueue>() != nullptr);
    }

    TEST_CASE("database_command_link_qos_survives_agent_spawn") {
        SimulationKernel kernel;
        REQUIRE(kernel.load_database("examples/config/database"));
        kernel.reset(42);

        auto entity = kernel.spawn_unit(Side::Blue, "DDG-51_Flight_I_ASW_Helo_MVP", 0.0, 0.0, 0.0,
                                        90.0, 0.0, 0.0, 5.0, 0.0, 0.0);
        REQUIRE(entity.is_valid());

        const CommandLink *link = entity.get<CommandLink>();
        REQUIRE(link != nullptr);
        CHECK(link->latency_s == doctest::Approx(0.2));
        CHECK(link->drop_prob == doctest::Approx(0.0));
    }

    TEST_CASE("mission_command_pending_queue_enforces_priority_fifo_replacement_and_delivery") {
        PendingMissionCommand pending = make_pending_mission_command();
        MissionCommandPendingQueue queue = make_mission_command_pending_queue();

        const auto make_cmd = [](int command_code, double tag_heading,
                                 bool auth = false) -> MissionCommand {
            MissionCommand cmd{};
            cmd.command_code = command_code;
            cmd.cmd_heading_deg = tag_heading;
            cmd.authorization_to_fire = auth;
            return cmd;
        };

        // 1. First command occupies PendingMissionCommand directly.
        CHECK(enqueue_pending_mission_command(pending, queue, make_cmd(1, 10.0), 1.0, 0.5) ==
              MissionCommandEnqueueResult::Accepted);
        CHECK(pending.active);
        CHECK(pending.deliver_time == doctest::Approx(1.5));
        CHECK(pending.command.cmd_heading_deg == doctest::Approx(10.0));
        CHECK(queue.size == 0);

        // 2. Priority insertion + stable FIFO among equal priorities + recomputed delivery times.
        CHECK(enqueue_pending_mission_command(pending, queue, make_cmd(1, 20.0), 1.0, 0.5) ==
              MissionCommandEnqueueResult::Accepted); // prio 0 #1
        CHECK(enqueue_pending_mission_command(pending, queue, make_cmd(1, 21.0), 1.0, 0.5) ==
              MissionCommandEnqueueResult::Accepted); // prio 0 #2
        CHECK(enqueue_pending_mission_command(pending, queue, make_cmd(1, 30.0, true), 1.0, 0.5) ==
              MissionCommandEnqueueResult::Accepted); // prio 1 #1
        CHECK(enqueue_pending_mission_command(
                  pending, queue, make_cmd(kMissionCommandCodeNavalAreaAirDefense, 40.0), 1.0,
                  0.5) == MissionCommandEnqueueResult::Accepted); // prio 2 #1
        REQUIRE(queue.size == kMissionCommandPendingQueueCapacity);
        CHECK(queue.entries[0].command.cmd_heading_deg == doctest::Approx(40.0));
        CHECK(queue.entries[1].command.cmd_heading_deg == doctest::Approx(30.0));
        CHECK(queue.entries[2].command.cmd_heading_deg == doctest::Approx(20.0));
        CHECK(queue.entries[3].command.cmd_heading_deg == doctest::Approx(21.0));
        CHECK(queue.entries[0].deliver_time == doctest::Approx(2.0));
        CHECK(queue.entries[1].deliver_time == doctest::Approx(2.5));
        CHECK(queue.entries[2].deliver_time == doctest::Approx(3.0));
        CHECK(queue.entries[3].deliver_time == doctest::Approx(3.5));

        // 3. Full queue drops an incoming lowest-priority command without mutating existing items.
        CHECK(enqueue_pending_mission_command(pending, queue, make_cmd(1, 22.0), 1.0, 0.5) ==
              MissionCommandEnqueueResult::Dropped);
        CHECK(queue.size == kMissionCommandPendingQueueCapacity);
        CHECK(queue.entries[3].command.cmd_heading_deg == doctest::Approx(21.0));

        // 4. Higher-priority command replaces the lowest-priority tail while keeping FIFO among
        //    equal priority-2 entries and recomputing delivery times.
        CHECK(enqueue_pending_mission_command(
                  pending, queue, make_cmd(kMissionCommandCodeNavalAutoCloseInDefense, 41.0), 1.0,
                  0.5) == MissionCommandEnqueueResult::ReplacedQueuedCommand);
        REQUIRE(queue.size == kMissionCommandPendingQueueCapacity);
        CHECK(queue.entries[0].command.cmd_heading_deg == doctest::Approx(40.0));
        CHECK(queue.entries[1].command.cmd_heading_deg == doctest::Approx(41.0));
        CHECK(queue.entries[2].command.cmd_heading_deg == doctest::Approx(30.0));
        CHECK(queue.entries[3].command.cmd_heading_deg == doctest::Approx(20.0));
        CHECK(queue.entries[0].deliver_time == doctest::Approx(2.0));
        CHECK(queue.entries[1].deliver_time == doctest::Approx(2.5));
        CHECK(queue.entries[2].deliver_time == doctest::Approx(3.0));
        CHECK(queue.entries[3].deliver_time == doctest::Approx(3.5));

        // 5. Promotion drains in exact priority/FIFO order and clears pending.active at empty.
        for (double expected_heading : {40.0, 41.0, 30.0, 20.0}) {
            CHECK(promote_next_pending_mission_command(pending, queue));
            CHECK(pending.active);
            CHECK(pending.command.cmd_heading_deg == doctest::Approx(expected_heading));
        }
        CHECK_FALSE(promote_next_pending_mission_command(pending, queue));
        CHECK_FALSE(pending.active);

        // 6. Live CommandLinkMission delivery preempts lower-priority queued commands and resets
        //    weapon_release_consumed on each delivered command.
        SimulationKernel kernel;
        kernel.reset(42);
        kernel.set_time_step(0.5);
        auto ship =
            kernel.spawn_unit(Side::Blue, "Ship", 0.0, 0.0, 0.0, 90.0, 0.0, 0.0, 0.0, 5.0, 0.0);
        REQUIRE(ship.is_valid());
        kernel.set_command_link(ship.id(), 0.5, 0.0);
        {
            auto lease = kernel.acquire_world_lease();
            MissionCommand consumed{};
            consumed.active = true;
            consumed.weapon_release_consumed = true;
            lease.world().entity(ship.id()).set<MissionCommand>(consumed);
        }

        kernel.set_mission_command(ship.id(), make_cmd(1, 100.0)); // pending slot, delivers at 0.5
        kernel.set_mission_command(ship.id(), make_cmd(1, 110.0)); // prio 0 queued
        kernel.set_mission_command(ship.id(), make_cmd(kMissionCommandCodeNavalSurfaceEngage,
                                                       200.0)); // prio 2 preempts prio 0

        kernel.step(); // t = 0.5: heading 100 delivered, weapon_release_consumed reset
        MissionCommand delivered = kernel.get_mission_command(ship.id());
        CHECK(delivered.active);
        CHECK(delivered.cmd_heading_deg == doctest::Approx(100.0));
        CHECK_FALSE(delivered.weapon_release_consumed);

        {
            auto lease = kernel.acquire_world_lease();
            lease.world().entity(ship.id()).get_mut<MissionCommand>()->weapon_release_consumed =
                true;
        }
        kernel.step(); // t = 1.0: prio-2 command (200) delivered ahead of prio-0 (110)
        delivered = kernel.get_mission_command(ship.id());
        CHECK(delivered.cmd_heading_deg == doctest::Approx(200.0));
        CHECK_FALSE(delivered.weapon_release_consumed);

        kernel.step(); // t = 1.5: queued prio-0 command (110) delivered last
        delivered = kernel.get_mission_command(ship.id());
        CHECK(delivered.cmd_heading_deg == doctest::Approx(110.0));
        CHECK_FALSE(delivered.weapon_release_consumed);
    }

    TEST_CASE("command_surface_sets_and_reads_maintained_tasking_components") {
        SimulationKernel kernel;
        kernel.reset(42);

        auto e = kernel.spawn_unit(Side::Blue, "Aircraft", 0.0, 0.0, 5000.0, 0.0, 0.0, 0.0, 150.0,
                                   0.0, 0.0);
        REQUIRE(e.is_valid());

        SimulationKernelCommandSurface commands(kernel);
        commands.set_command_link(e.id(), 0.0, 0.0);

        MissionCommand mission{};
        mission.command_code = 4;
        mission.cmd_heading_deg = 90.0;
        mission.cmd_altitude_m = 1500.0;
        mission.cmd_speed_mps = 180.0;
        commands.set_mission_command(e.id(), mission);

        TaskOrder order{};
        order.task_id = 77;
        order.element_id = 12;
        commands.set_task_order(e.id(), order);

        LeaderIntent intent{};
        intent.command_code = 9;
        intent.formation_id = 3;
        commands.set_leader_intent(e.id(), intent);

        PilotReport report{};
        report.sender_id = e.id();
        report.status_value = 2.0;
        commands.set_pilot_report(e.id(), report);

        const SimulationKernelCommandReadSurface reader(kernel);
        const MissionCommand got_mission = reader.get_mission_command(e.id());
        CHECK(got_mission.active);
        CHECK(got_mission.command_code == 4);
        CHECK(got_mission.cmd_heading_deg == doctest::Approx(90.0));
        CHECK(got_mission.cmd_altitude_m == doctest::Approx(1500.0));
        CHECK(got_mission.cmd_speed_mps == doctest::Approx(180.0));

        const TaskOrder got_order = reader.get_task_order(e.id());
        CHECK(got_order.active);
        CHECK(got_order.task_id == 77);
        CHECK(got_order.element_id == 12);

        const LeaderIntent got_intent = reader.get_leader_intent(e.id());
        CHECK(got_intent.active);
        CHECK(got_intent.command_code == 9);
        CHECK(got_intent.formation_id == 3);

        const PilotReport got_report = reader.get_pilot_report(e.id());
        CHECK(got_report.active);
        CHECK(got_report.sender_id == e.id());
        CHECK(got_report.status_value == doctest::Approx(2.0));
    }

    TEST_CASE("naval_mission_command_projection_is_executed_for_ships_only") {
        SimulationKernel kernel;
        kernel.reset(42);

        const auto ship =
            kernel.spawn_unit(Side::Blue, "Ship", 0.0, 0.0, 0.0, 90.0, 0.0, 0.0, 0.0, 10.0, 0.0);
        const auto aircraft = kernel.spawn_unit(Side::Blue, "Aircraft", 0.0, 0.0, 5000.0, 0.0, 0.0,
                                                0.0, 100.0, 0.0, 0.0);
        REQUIRE(ship.is_valid());
        REQUIRE(aircraft.is_valid());

        MissionCommand mission{};
        mission.command_code = kMissionCommandCodeNavalSurfaceEngage;
        mission.cmd_heading_deg = 135.0;
        mission.cmd_speed_mps = 12.0;
        mission.active = false;
        kernel.set_mission_command(ship.id(), mission);
        kernel.set_mission_command(aircraft.id(), mission);

        auto world_lease = kernel.acquire_world_lease();
        const auto ship_entity = world_lease.world().entity(ship.id());
        const auto aircraft_entity = world_lease.world().entity(aircraft.id());
        const auto *naval_intent = ship_entity.get<NavalCommandIntent>();
        REQUIRE(naval_intent != nullptr);
        CHECK(naval_intent->active);
        CHECK(naval_intent->command_code == kMissionCommandCodeNavalSurfaceEngage);
        CHECK(naval_intent->cmd_heading_deg == doctest::Approx(135.0));
        CHECK(naval_intent->cmd_speed_mps == doctest::Approx(12.0));
        CHECK(aircraft_entity.get<NavalCommandIntent>() == nullptr);
    }

    TEST_CASE("is_unit_active_returns_false_for_unknown_id") {
        SimulationKernel kernel;
        kernel.reset(42);

        // An entity id that was never spawned.
        CHECK_FALSE(kernel.is_unit_active(99999999));
    }

    TEST_CASE("get_unit_position_for_unknown_id_returns_finite") {
        SimulationKernel kernel;
        kernel.reset(42);

        auto pos = kernel.get_unit_position(99999999);
        // Implementation returns a zero-filled vector for unknown entities.
        REQUIRE(pos.size() == 3);
        CHECK(pos[0] == doctest::Approx(0.0));
        CHECK(pos[1] == doctest::Approx(0.0));
        CHECK(pos[2] == doctest::Approx(0.0));
    }

    TEST_CASE("empty_kernel_step_does_not_crash") {
        // Stepping an empty world (no units) must not crash.
        SimulationKernel kernel;
        kernel.reset(42);

        for (int i = 0; i < 100; ++i) {
            kernel.step();
        }
    }

    TEST_CASE("environment_config_does_not_crash") {
        SimulationKernel kernel;
        kernel.reset(42);

        kernel.set_wind(10.0, 270.0, 2.0);
        kernel.set_terrain_type("flat");
        kernel.set_maritime_state(3.0, 180.0, 8.0);

        auto ms = kernel.get_maritime_state();
        // Just check the call returned without exception — values depend on model.
        (void)ms;

        kernel.clear_maritime_state();
        kernel.add_zone("test_zone", 0.0, 0.0, 1000.0, 1000.0, 0.0, 0);
        kernel.clear_zones();
    }

    TEST_CASE("step_time_default_is_60hz") {
        SimulationKernel kernel;
        CHECK(kernel.get_time_step() == doctest::Approx(1.0 / 60.0));
    }

    TEST_CASE("step_time_is_settable") {
        SimulationKernel kernel;
        kernel.set_time_step(0.1);
        CHECK(kernel.get_time_step() == doctest::Approx(0.1));
        kernel.set_time_step(1.0 / 120.0);
        CHECK(kernel.get_time_step() == doctest::Approx(1.0 / 120.0));
    }

    TEST_CASE("configuration_getters_and_setters_share_the_operation_lock") {
        SimulationKernel kernel;
        MissileTuning first{};
        first.max_speed = 900.0;
        MissileTuning second{};
        second.max_speed = 1200.0;

        std::atomic<bool> start{false};
        std::atomic<bool> observations_valid{true};
        std::thread writer([&] {
            while (!start.load(std::memory_order_acquire)) {
                std::this_thread::yield();
            }
            for (int iteration = 0; iteration < 1000; ++iteration) {
                kernel.set_time_step((iteration % 2) == 0 ? 0.01 : 0.02);
                kernel.set_missile_tuning((iteration % 2) == 0 ? first : second);
            }
        });
        std::thread reader([&] {
            start.store(true, std::memory_order_release);
            for (int iteration = 0; iteration < 1000; ++iteration) {
                const double time_step = kernel.get_time_step();
                if (time_step != 0.01 && time_step != 0.02 &&
                    time_step != doctest::Approx(1.0 / 60.0)) {
                    observations_valid.store(false, std::memory_order_relaxed);
                }
                const auto tuning = kernel.get_missile_tuning();
                if (!std::isnan(tuning.max_speed) && tuning.max_speed != 900.0 &&
                    tuning.max_speed != 1200.0) {
                    observations_valid.store(false, std::memory_order_relaxed);
                }
            }
        });

        writer.join();
        reader.join();
        CHECK(observations_valid.load(std::memory_order_relaxed));
    }

    TEST_CASE("step_time_rejects_non_positive_and_non_finite_values") {
        SimulationKernel kernel;
        const double original = kernel.get_time_step();

        CHECK_THROWS_AS(kernel.set_time_step(0.0), std::invalid_argument);
        CHECK_THROWS_AS(kernel.set_time_step(-0.1), std::invalid_argument);
        CHECK_THROWS_AS(kernel.set_time_step(std::numeric_limits<double>::infinity()),
                        std::invalid_argument);
        CHECK_THROWS_AS(kernel.set_time_step(-std::numeric_limits<double>::infinity()),
                        std::invalid_argument);
        CHECK_THROWS_AS(kernel.set_time_step(std::numeric_limits<double>::quiet_NaN()),
                        std::invalid_argument);
        CHECK(kernel.get_time_step() == doctest::Approx(original));
    }

    TEST_CASE("exact_stage_inventory_is_non_empty") {
        SimulationKernel kernel;
        kernel.reset(42);

        auto stages = kernel.exact_gpu_migration_stage_inventory();
        CHECK_FALSE(stages.empty());

        auto contracts = kernel.exact_gpu_migration_stage_contract_inventory();
        CHECK_FALSE(contracts.empty());

        const auto stage_index = [&](const std::string &name) {
            const auto it = std::find_if(stages.begin(), stages.end(),
                                         [&](const auto &stage) { return stage.name == name; });
            REQUIRE(it != stages.end());
            CHECK(it->gpu_migration_scope);
            CHECK(it->manual_trace_supported);
            return static_cast<std::size_t>(std::distance(stages.begin(), it));
        };
        CHECK(stage_index("ClearForces") < stage_index("FlightControl"));
        CHECK(stage_index("ComputeAeroState") < stage_index("ComputePropulsion"));
        CHECK(stage_index("ComputePropulsion") < stage_index("ComputeForces"));
        CHECK(stage_index("ComputeForces") < stage_index("AdvanceControlSurfaces"));
        CHECK(stage_index("AdvanceControlSurfaces") < stage_index("ComputeAerodynamics"));

        const auto has_contract = [&](const std::string &name) {
            return std::any_of(contracts.begin(), contracts.end(),
                               [&](const auto &contract) { return contract.name == name; });
        };
        CHECK(has_contract("ComputePropulsion"));
        CHECK(has_contract("AdvanceControlSurfaces"));

        const auto instruments =
            std::find_if(contracts.begin(), contracts.end(), [&](const auto &contract) {
                return contract.name == "UpdateInstruments";
            });
        REQUIRE(instruments != contracts.end());
        CHECK(std::find(instruments->reads.begin(), instruments->reads.end(), "ShipPlatform") !=
              instruments->reads.end());
        CHECK(std::find(instruments->reads.begin(), instruments->reads.end(),
                        "SubmarinePlatform") != instruments->reads.end());
        CHECK(std::find(instruments->reads.begin(), instruments->reads.end(),
                        "NavalCommandIntent") != instruments->reads.end());
    }

    TEST_CASE("exact_stage_trace_does_not_crash") {
        SimulationKernel kernel;
        kernel.reset(42);

        kernel.spawn_unit(Side::Blue, "Aircraft", 0.0, 0.0, 5000.0, 0.0, 0.0, 0.0, 200.0, 0.0, 0.0);

        kernel.begin_exact_stage_trace_frame();

        auto stages = kernel.exact_gpu_migration_stage_inventory();
        REQUIRE_FALSE(stages.empty());

        // Run each stage by name — this exercises the traceable pipeline.
        for (const auto &stage : stages) {
            if (stage.manual_trace_supported) {
                bool ok = kernel.run_exact_stage_trace_stage(stage.name);
                CHECK(ok);
            }
        }

        kernel.end_exact_stage_trace_frame();
    }

    TEST_CASE("exact_stage_trace_executes_propulsion_actuator_and_force_effects") {
        SimulationKernel kernel;
        REQUIRE(kernel.load_database("examples/config/database"));
        kernel.reset(42);

        auto entity = kernel.spawn_unit(Side::Blue, "F-16C_Block50", 0.0, 0.0, 5000.0, 90.0, 0.0,
                                        0.0, 0.0, 200.0, 0.0);
        REQUIRE(entity.is_valid());

        PilotAction action{};
        action.active = true;
        action.stick_pitch = 0.35;
        action.stick_roll = 0.55;
        action.throttle = 1.0;
        action.gear_handle = 1.0;
        kernel.set_pilot_action(entity.id(), action);

        const Propulsion *propulsion_before = entity.get<Propulsion>();
        const ControlSurfaceState *surfaces_before = entity.get<ControlSurfaceState>();
        REQUIRE(propulsion_before != nullptr);
        const double throttle_state_before = propulsion_before->throttle_state;
        const double aileron_pos_before =
            surfaces_before != nullptr ? surfaces_before->aileron_pos : 0.0;
        const double elevator_pos_before =
            surfaces_before != nullptr ? surfaces_before->elevator_pos : 0.0;

        kernel.step_exact_stage_traceable_pipeline();

        const Propulsion *propulsion_after = entity.get<Propulsion>();
        const ControlSurfaceState *surfaces_after = entity.get<ControlSurfaceState>();
        const ForceAccumulator *forces_after = entity.get<ForceAccumulator>();
        REQUIRE(propulsion_after != nullptr);
        REQUIRE(surfaces_after != nullptr);
        REQUIRE(forces_after != nullptr);
        CHECK(propulsion_after->throttle_state > throttle_state_before);
        CHECK(propulsion_after->current_thrust_n > 0.0);
        CHECK(std::abs(surfaces_after->aileron_pos) > std::abs(aileron_pos_before));
        CHECK(std::abs(surfaces_after->elevator_pos) > std::abs(elevator_pos_before));
        CHECK(std::abs(forces_after->fx) + std::abs(forces_after->fy) + std::abs(forces_after->fz) >
              0.0);
    }

    TEST_CASE("get_agent_observation_for_active_unit") {
        SimulationKernel kernel;
        kernel.reset(42);

        auto e = kernel.spawn_unit(Side::Blue, "Aircraft", 0.0, 0.0, 5000.0, 0.0, 0.0, 0.0, 200.0,
                                   0.0, 0.0);
        REQUIRE(e.is_valid());

        // Step once so instruments are populated.
        kernel.step();

        auto obs = kernel.get_agent_observation(e.id());
        // total_reward starts at 0 — structural smoke check.
        CHECK(std::isfinite(obs.total_reward));
    }

    TEST_CASE("get_instrument_state_for_active_unit") {
        SimulationKernel kernel;
        kernel.reset(42);

        auto e = kernel.spawn_unit(Side::Blue, "Aircraft", 0.0, 0.0, 5000.0, 0.0, 0.0, 0.0, 200.0,
                                   0.0, 0.0);
        REQUIRE(e.is_valid());

        kernel.step();

        auto inst = kernel.get_instrument_state(e.id());
        // After one step, altitude should match spawn z (5000 m).
        CHECK(inst.alt_baro_m == doctest::Approx(5000.0));
    }

    TEST_CASE(
        "release damage ownership delegates ground hits without bypassing a rejecting bridge") {
        ReleaseAdmissionFixture fixture(ReleaseKind::Ground);
        auto *weapons = fixture.shooter.get_mut<GroundWeaponState>();
        REQUIRE(weapons != nullptr);
        REQUIRE_FALSE(weapons->weapons.empty());
        auto &weapon = weapons->weapons.front();
        weapon.hit_probability = 1.0;
        weapon.damage_per_hit = 17.0;
        const int ammo_before = weapon.ammunition;
        const auto health_before = *fixture.target.get<Health>();

        auto lease = fixture.kernel.acquire_world_lease();
        DefaultUnitFactory unit_factory;
        MissileTuning tuning{};
        SimulationKernelRngStream rng;
        rng.seed(418420);
        SimulationKernelEngagementEventStore events(lease.world());
        RejectingReleaseDamageBridge bridge;
        auto service = make_simulation_kernel_weapon_release_service(
            lease.world(), unit_factory, tuning, rng, events, events, bridge);

        CHECK_FALSE(service->fire_ground_weapon(fixture.shooter.id(), fixture.target_id,
                                                static_cast<int>(GroundWeaponType::Rifle)));
        REQUIRE(bridge.direct_hits.size() == 1);
        CHECK(bridge.direct_hits.front().attacker_id == fixture.shooter.id());
        CHECK(bridge.direct_hits.front().target_id == fixture.target_id);
        CHECK(bridge.direct_hits.front().damage == doctest::Approx(17.0));
        CHECK(bridge.proximity_hits.empty());
        CHECK(fixture.target.get<Health>()->current_hp == health_before.current_hp);
        CHECK(fixture.shooter.get<GroundWeaponState>()->weapons.front().ammunition ==
              ammo_before - 1);
        const auto recorded = events.export_recent_events_sorted();
        CHECK(recorded.launch_events.size() == 1);
        CHECK(recorded.effects_events.empty());
    }

    TEST_CASE(
        "release damage ownership delegates torpedo proximity hits but exempts CIWS interception") {
        for (bool intercept : {false, true}) {
            CAPTURE(intercept);
            ReleaseAdmissionFixture fixture(ReleaseKind::Ciws);
            auto *mount = &fixture.shooter.get_mut<NavalWeaponSystem>()->mounts.front();
            mount->weapon_type = intercept ? NavalWeaponType::Ciws : NavalWeaponType::Torpedo;
            mount->damage_per_hit = 23.0;
            // Both terminal torpedo and close-in missile interception force a hit,
            // independent of the naval mount's [0.05, 0.99] probability clamp.
            if (intercept) fixture.target.add<Missile>();
            const int ammo_before = mount->ready_count;
            const auto health_before = *fixture.target.get<Health>();

            auto lease = fixture.kernel.acquire_world_lease();
            DefaultUnitFactory unit_factory;
            MissileTuning tuning{};
            SimulationKernelRngStream rng;
            rng.seed(418420);
            SimulationKernelEngagementEventStore events(lease.world());
            RejectingReleaseDamageBridge bridge;
            auto service = make_simulation_kernel_weapon_release_service(
                lease.world(), unit_factory, tuning, rng, events, events, bridge);

            CHECK(service->fire_naval_weapon(fixture.shooter.id(), fixture.target_id,
                                             static_cast<int>(mount->weapon_type)));
            CHECK(bridge.direct_hits.empty());
            CHECK(fixture.shooter.get<NavalWeaponSystem>()->mounts.front().ready_count ==
                  ammo_before - 1);
            const auto recorded = events.export_recent_events_sorted();
            CHECK(recorded.launch_events.size() == 1);
            if (intercept) {
                CHECK(bridge.proximity_hits.empty());
                CHECK_FALSE(fixture.target.is_alive());
                REQUIRE(recorded.effects_events.size() == 1);
                CHECK(recorded.effects_events.front().trigger_type == "naval_ciws_intercept");
            } else {
                REQUIRE(bridge.proximity_hits.size() == 1);
                const auto &hit = bridge.proximity_hits.front();
                CHECK(hit.attacker_id == fixture.shooter.id());
                CHECK(hit.target_id == fixture.target_id);
                CHECK(hit.damage == doctest::Approx(23.0));
                CHECK(hit.fuse_distance == doctest::Approx(40.0));
                CHECK(fixture.target.is_alive());
                CHECK(fixture.target.get<Health>()->current_hp == health_before.current_hp);
                CHECK(recorded.effects_events.empty());
            }
        }
    }

} // TEST_SUITE simulation_kernel_smoke
