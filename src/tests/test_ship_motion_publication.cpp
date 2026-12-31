#include <doctest/doctest.h>

#include "components/basic/stable_identity.h"
#include "core/engine/native_world_state_codec.h"
#include "runtime/facade/internal/testing/runtime_facade_test_access.h"
#include "runtime/facade/runtime_facade.h"
#include "systems/domains/naval/ship_motion_system.h"
#include "systems/system_contribution_registry.h"

#include <array>
#include <functional>
#include <limits>
#include <new>
#include <stdexcept>
#include <vector>

namespace {

ShipPlatform platform() {
    ShipPlatform result{};
    result.max_speed_mps = 15.43;
    result.max_accel_mps2 = 0.3646;
    result.max_decel_mps2 = 0.1436;
    result.length_m = 153.8;
    result.steady_turning_diameter_m = 491.0;
    result.steady_turn_speed_ratio = 0.67;
    return result;
}

flecs::entity ship(flecs::world &world, double x, std::uint64_t serial = 1) {
    return world.entity()
        .set<Transform>({x, 0.0, 0.0, 0.0, 0.0, 0.0})
        .set<Velocity>({0.0, 8.0, 0.0})
        .set<AngularVelocity>({0.0, 0.0, 0.01})
        .set<ShipPlatform>(platform())
        .set<StableEntitySerial>({serial});
}

auto physical_state(flecs::entity entity) {
    const auto &t = *entity.get<Transform>();
    const auto &v = *entity.get<Velocity>();
    const auto &a = *entity.get<AngularVelocity>();
    return std::array{t.x, t.y, t.z, t.heading, t.pitch, t.roll, v.vx, v.vy, v.vz, a.p, a.q, a.r};
}

struct Environment final : IEnvironmentModel {
    mutable int calls = 0;
    mutable std::function<void(int)> on_sample;
    MaritimeState maritime{};

    MaritimeState get_maritime_state() const override {
        ++calls;
        if (on_sample) on_sample(calls);
        return maritime;
    }
    AtmosphericData get_atmosphere_at(double, double, double) override {
        return {1.225, 340.0, 101325.0, 293.15, {}};
    }
    double get_terrain_elevation(double, double) override { return 0.0; }
    bool check_line_of_sight(double, double, double, double, double, double) override {
        return true;
    }
    double get_weather_attenuation(double, double, double, double, double, double, int) override {
        return 0.0;
    }
    Vec3 get_sun_direction() override { return {0.0, 0.0, 1.0}; }
    TerrainCell get_terrain_at(double, double) override {
        return {0.0, SurfaceType::Water, 1.0, 0.0, 0.0, 0.0};
    }
    void clear_zones() override {}
    void add_zone(const std::string &, double, double, double, double, double,
                  SurfaceType) override {}
};

using Access = runtime::facade::testing::RuntimeFacadeTestAccess;

void register_motion(flecs::world &world) {
    runtime::systems::register_default_component_contributions(world);
    register_ship_motion_system(world);
}

} // namespace

TEST_SUITE("ship_motion_publication") {
    TEST_CASE("environment callbacks observe only the prior complete ship population") {
        flecs::world world;
        Environment environment;
        register_motion(world);
        world.set<EnvironmentModelRef>({&environment});
        const auto first = ship(world, 0.0);
        const auto second = ship(world, 100.0, 2).set<Alliance>({Side::Blue});
        const auto first_before = physical_state(first);
        const auto second_before = physical_state(second);
        environment.on_sample = [&](int) {
            CHECK(physical_state(first) == first_before);
            CHECK(physical_state(second) == second_before);
            CHECK_THROWS_AS(ship_motion::require_quiescent(world), std::logic_error);
        };
        CHECK_NOTHROW(world.progress(0.5f));
        CHECK(environment.calls == 2);
        CHECK_NOTHROW(ship_motion::require_quiescent(world));
        CHECK(physical_state(first) != first_before);
        CHECK(physical_state(second) != second_before);
        CHECK_FALSE(world.is_readonly());
        CHECK_FALSE(world.is_deferred());
    }

    TEST_CASE("a later child fault publishes no ship and latches until episode reset") {
        for (int fault = 0; fault < 3; ++fault) {
            flecs::world world;
            Environment environment;
            register_motion(world);
            world.set<EnvironmentModelRef>({&environment});
            const auto first = ship(world, 0.0);
            const auto second = ship(world, 100.0, 2).set<Alliance>({Side::Blue});
            const auto first_before = physical_state(first);
            const auto second_before = physical_state(second);
            environment.on_sample = [fault](int count) {
                if (count != 2) return;
                if (fault == 0) throw std::runtime_error("synthetic maritime child failure");
                if (fault == 1) throw std::bad_alloc();
                throw 458;
            };
            CHECK_NOTHROW(world.progress(0.5f));
            CHECK(environment.calls == 2);
            CHECK(physical_state(first) == first_before);
            CHECK(physical_state(second) == second_before);
            CHECK_THROWS_AS(ship_motion::require_quiescent(world), std::runtime_error);
            CHECK_FALSE(world.is_readonly());
            CHECK_FALSE(world.is_deferred());
            environment.on_sample = {};
            for (int retry = 0; retry < 3; ++retry) {
                CHECK_NOTHROW(world.progress(0.5f));
                CHECK(environment.calls == 2);
                CHECK(physical_state(first) == first_before);
                CHECK(physical_state(second) == second_before);
                CHECK_THROWS_AS(ship_motion::require_quiescent(world), std::runtime_error);
                CHECK_FALSE(world.is_readonly());
                CHECK_FALSE(world.is_deferred());
            }
            // Isolated fixture models the engine's explicit episode retirement.
            first.destruct();
            second.destruct();
            auto *latch = ship_motion::prepare_reset(world);
            REQUIRE(latch);
            latch->commit_reset();
            const auto next = ship(world, 0.0);
            world.progress(0.5f);
            CHECK(next.get<Transform>()->y > 0.0);
        }
    }

    TEST_CASE("latched ship callbacks release iterators before World retirement without reset") {
        // Debug Flecs checks stack-iterator lifetime at World destruction. Each
        // suppressed callback must finish its own iterator, not defer cleanup to
        // an episode reset or publish a candidate while the owner is failed.
        for (int generation = 0; generation < 3; ++generation) {
            Environment environment;
            flecs::world world;
            register_motion(world);
            world.set<EnvironmentModelRef>({&environment});
            const auto entity = ship(world, 0.0);
            const auto before = physical_state(entity);
            environment.on_sample = [](int) { throw std::runtime_error("retired ship fault"); };
            for (int retry = 0; retry < 4; ++retry) {
                CHECK_NOTHROW(world.progress(0.5f));
                CHECK(environment.calls == 1);
                CHECK(physical_state(entity) == before);
                CHECK_THROWS_AS(ship_motion::require_quiescent(world), std::runtime_error);
                CHECK_FALSE(world.is_readonly());
                CHECK_FALSE(world.is_deferred());
            }
        }
    }

    TEST_CASE("nonfinite parameters state input and environment reject before sanitization") {
        for (int fault = 0; fault < 7; ++fault) {
            flecs::world world;
            Environment environment;
            register_motion(world);
            world.set<EnvironmentModelRef>({&environment});
            const auto first = ship(world, 0.0);
            auto second = ship(world, 100.0, 2).set<Alliance>({Side::Blue});
            const double nan = std::numeric_limits<double>::quiet_NaN();
            if (fault == 0) second.get_mut<ShipPlatform>()->max_speed_mps = nan;
            if (fault == 1) second.get_mut<Transform>()->heading = nan;
            if (fault == 2) second.get_mut<Velocity>()->vx = nan;
            if (fault == 3) {
                NavalCommandIntent command{};
                command.active = true;
                command.cmd_heading_deg = nan;
                second.set<NavalCommandIntent>(command);
            }
            if (fault == 4) {
                PilotAction action{};
                action.active = true;
                action.throttle = nan;
                second.set<PilotAction>(action);
            }
            if (fault == 5) {
                environment.maritime.configured = true;
                environment.maritime.sea_state = nan;
            }
            if (fault == 6) {
                environment.maritime.configured = true;
                environment.maritime.sea_state = 3.0;
                second.remove<StableEntitySerial>();
            }
            const auto before = physical_state(first);
            world.progress(0.5f);
            CHECK(physical_state(first) == before);
            CHECK_THROWS_AS(ship_motion::require_quiescent(world), std::runtime_error);
            CHECK_FALSE(world.is_readonly());
            CHECK_FALSE(world.is_deferred());
        }
    }

    TEST_CASE("late numerical overflow does not publish an earlier finite candidate") {
        flecs::world world;
        register_motion(world);
        const auto first = ship(world, 0.0);
        const auto before = physical_state(first);
        auto second = ship(world, 100.0, 2).set<Alliance>({Side::Blue});
        second.get_mut<AngularVelocity>()->r = std::numeric_limits<double>::max();
        world.progress(60.0f);
        CHECK(physical_state(first) == before);
        CHECK_THROWS_AS(ship_motion::require_quiescent(world), std::runtime_error);
    }

    TEST_CASE("moving station reference is the same published source in either table order") {
        const auto run = [](bool reference_first) {
            flecs::world world;
            register_motion(world);
            flecs::entity reference, follower;
            if (reference_first) reference = ship(world, 0.0);
            follower = ship(world, 100.0, 2);
            if (!reference_first) reference = ship(world, 0.0);
            NavalCommandIntent command{};
            command.active = true;
            command.reference_entity_id = reference.id();
            command.station_radius_m = 150.0;
            command.station_bearing_deg = 90.0;
            command.cmd_speed_mps = 10.0;
            follower.set<NavalCommandIntent>(command);
            // Move the reference into an archetype created after the follower
            // for the reverse case; this changes actual query table order.
            if (!reference_first) reference.add<Alliance>();
            for (int i = 0; i < 20; ++i)
                world.progress(0.5f);
            ship_motion::require_quiescent(world);
            return physical_state(follower);
        };
        CHECK(run(true) == run(false));
    }

    TEST_CASE("an incomplete bound platform stops the complete publication") {
        flecs::world world;
        register_motion(world);
        const auto first = ship(world, 0.0);
        const auto before = physical_state(first);
        world.entity().set<ShipPlatform>(platform());
        world.progress(0.5f);
        CHECK(physical_state(first) == before);
        CHECK_THROWS_AS(ship_motion::require_quiescent(world), std::runtime_error);
        CHECK_FALSE(world.is_deferred());
    }

    TEST_CASE("native kernel retry stops before clock advancement and reset retires failure") {
        SimulationKernel kernel;
        Environment environment;
        auto lease = kernel.acquire_world_lease();
        auto &world = lease.world();
        world.set<EnvironmentModelRef>({&environment});
        const auto first = ship(world, 0.0).add<SimObject>();
        const auto second = ship(world, 100.0, 2).add<SimObject>();
        world.get_mut<StableIdentityState>()->next_serial = 3;
        const auto before = physical_state(first);
        const auto prior_state = runtime::contracts::serialize_native_world_state(kernel);
        environment.on_sample = [&](int count) {
            CHECK_THROWS_AS((void)runtime::contracts::serialize_native_world_state(kernel),
                            std::logic_error);
            if (count == 2) throw std::runtime_error("synthetic second ship fault");
        };
        CHECK_THROWS_WITH_AS(kernel.step(),
                             "ship_motion execution failed: synthetic second ship fault",
                             std::runtime_error);
        CHECK(physical_state(first) == before);
        CHECK_FALSE(kernel.has_unfinished_native_pipeline());
        const double failed_clock = ecs_get_world_info(world.c_ptr())->world_time_total;
        CHECK(failed_clock > 0.0); // Owner barrier is not whole-world rollback.
        environment.on_sample = {};
        CHECK_THROWS_AS(kernel.step(), std::runtime_error);
        CHECK(ecs_get_world_info(world.c_ptr())->world_time_total == failed_clock);
        CHECK(environment.calls == 2);
        CHECK_THROWS_AS((void)runtime::contracts::serialize_native_world_state(kernel),
                        std::runtime_error);
        CHECK_THROWS_AS((void)runtime::contracts::restore_native_world_state(
                            kernel, {prior_state.begin(), prior_state.end()}),
                        std::runtime_error);
        CHECK_THROWS_AS((void)kernel.run_exact_stage_direct("ShipMotion"), std::runtime_error);
        CHECK_THROWS_AS(kernel.begin_exact_stage_trace_frame(), std::runtime_error);
        kernel.reset(42);
        CHECK_FALSE(first.is_alive());
        CHECK_FALSE(second.is_alive());
        CHECK_NOTHROW(ship_motion::require_quiescent(world));
        const auto next = ship(world, 0.0).add<SimObject>();
        CHECK_NOTHROW(kernel.step());
        CHECK(next.get<Transform>()->y > 0.0);
    }

    TEST_CASE("ordinary facade owns failure quarantine and batch reset recovery") {
        RuntimeFacade facade(2);
        Environment environment;
        auto &runtime = Access::world_batch_runtime(facade);
        auto &kernel = runtime.world_raw_quarantine(0);
        {
            auto lease = kernel.acquire_world_lease();
            lease.world().set<EnvironmentModelRef>({&environment});
            ship(lease.world(), 0.0).add<SimObject>();
        }
        environment.on_sample = [](int) { throw std::runtime_error("facade ship fault"); };
        CHECK_THROWS_AS(facade.step_batch(), std::runtime_error);
        CHECK_FALSE(runtime.batch_healthy());
        CHECK_FALSE(runtime.batch_requires_host_recreate());
        CHECK_FALSE(runtime.world_healthy(0));
        CHECK(runtime.world_healthy(1));
        CHECK_THROWS_AS(facade.step_batch(), std::logic_error);
        environment.on_sample = {};
        facade.reset_batch(BatchResetRequest{{42, 43}});
        CHECK(runtime.batch_healthy());
        CHECK_NOTHROW(facade.step_batch());
    }

    TEST_CASE("ordinary facade selects real ship configuration and interval without inventing "
              "catalog transfer") {
        RuntimeFacade facade(2);
        REQUIRE(facade.load_database("examples/config/database"));
        WorldSpawnRequest request{};
        request.type_name = "DDG-51_Flight_I_USS_Arleigh_Burke";
        request.entity_name = "SurfaceShip";
        request.vy = 8.0;
        auto sibling = request;
        sibling.world_index = 1;
        const auto ids = facade.apply_world_setup_batch(
            {42, 43}, {}, {}, {}, {request, sibling}, {0.25, 0.5}, {}, {},
            {{0, true, 3.0, 45.0, 8.0}, {1, true, 3.0, 45.0, 8.0}});
        REQUIRE(ids.size() == 2);
        const auto initial = facade.native_snapshot_facts(0);
        facade.step_batch();
        CHECK(facade.batch_failure_status().healthy);
        CHECK(facade.native_snapshot_facts(0).state_digest != initial.state_digest);
        CHECK(facade.world_time_step(0) == 0.25);
        CHECK(facade.world_time_step(1) == 0.5);
        auto &runtime = Access::world_batch_runtime(facade);
        {
            auto first = runtime.world_raw_quarantine(0).acquire_world_lease();
            auto second = runtime.world_raw_quarantine(1).acquire_world_lease();
            CHECK(first.world().entity(ids[0]).get<Transform>()->y > 0.0);
            CHECK(second.world().entity(ids[1]).get<Transform>()->y >
                  first.world().entity(ids[0]).get<Transform>()->y);
            CHECK(ecs_get_world_info(first.world().c_ptr())->world_time_total == 0.25);
            CHECK(ecs_get_world_info(second.world().c_ptr())->world_time_total == 0.5);
        }
        const auto before = facade.native_snapshot_facts(0);
        // The facade's child does not select this external database. Existing
        // catalog-backed closure rejection remains; physics adds no load rights.
        CHECK(facade.fork_native_branch(0, std::string(64, 'a'), 4) == nullptr);
        CHECK(facade.native_snapshot_facts(0) == before);
        CHECK_NOTHROW(facade.step_batch());
    }

    TEST_CASE("facade branch reproduces admitted scalar-only ship closure independently") {
        RuntimeFacade facade(1);
        {
            auto &kernel = Access::world_batch_runtime(facade).world_raw_quarantine(0);
            auto lease = kernel.acquire_world_lease();
            ship(lease.world(), 0.0).set_name("ScalarShip").add<SimObject>();
            lease.world().get_mut<StableIdentityState>()->next_serial = 2;
        }
        facade.step_batch();
        auto branch = facade.fork_native_branch(0, std::string(64, 'a'), 4);
        REQUIRE(branch != nullptr);
        const auto before = facade.native_snapshot_facts(0);
        REQUIRE(branch->step_pilot_actions({}));
        CHECK(facade.native_snapshot_facts(0) == before);
        facade.step_batch();
        CHECK(branch->snapshot_facts().state_digest ==
              facade.native_snapshot_facts(0).state_digest);
    }

    TEST_CASE("healthy ship state branches with existing codec and no hidden solver history") {
        SimulationKernel parent, child;
        REQUIRE(parent.load_database("examples/config/database"));
        REQUIRE(child.load_database("examples/config/database"));
        const auto original = parent.spawn_unit(Side::Blue, "DDG-51_Flight_I_USS_Arleigh_Burke",
                                                0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 8.0, 0.0);
        REQUIRE(original.is_alive());
        for (int i = 0; i < 5; ++i)
            parent.step();
        const auto state = runtime::contracts::serialize_native_world_state(parent);
        REQUIRE(
            runtime::contracts::restore_native_world_state(child, {state.begin(), state.end()}));
        const auto clock = runtime::contracts::serialize_native_clock_state(parent, 5, 5);
        REQUIRE(
            runtime::contracts::restore_native_clock_state(child, {clock.begin(), clock.end()}));
        for (int i = 0; i < 20; ++i) {
            parent.step();
            child.step();
            CHECK(runtime::contracts::serialize_native_world_state(parent) ==
                  runtime::contracts::serialize_native_world_state(child));
        }
    }
}
