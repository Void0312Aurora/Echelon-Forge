#include <doctest/doctest.h>

#include "components/basic/common.h"
#include "components/basic/stable_identity.h"
#include "components/physics/forces.h"
#include "components/physics/dynamics.h"
#include "core/engine/native_world_state_codec.h"
#include "core/interfaces/environment_model.h"
#include "models/physics/aerodynamics_common.h"
#include "runtime/facade/internal/testing/runtime_facade_test_access.h"
#include "runtime/facade/runtime_facade.h"
#include "systems/domains/air/aero_state_system.h"
#include "systems/system_contribution_registry.h"

#include <array>
#include <bit>
#include <cmath>
#include <cstdint>
#include <functional>
#include <limits>
#include <memory>
#include <new>
#include <stdexcept>

namespace {
struct AtmosphereProvider final : IEnvironmentModel {
    std::function<void(int)> on_sample;
    int calls = 0;
    AtmosphericData atmosphere{1.1, 330.0, 90000.0, 280.0, {3, 4, 0}};
    std::shared_ptr<const int> wind_epoch;
    std::uint64_t wind_revision = 0;
    std::optional<runtime::state::StateSourceReference>
    wind_field_source_reference() const override {
        if (!wind_epoch) return std::nullopt;
        return runtime::state::StateSourceReference(runtime::state::StateKind::Field,
                                                    "environment.atmosphere.wind", wind_revision,
                                                    "fixture.constant_wind", 0, wind_epoch);
    }
    AtmosphericData get_atmosphere_at(double, double, double) override {
        ++calls;
        if (on_sample) on_sample(calls);
        return atmosphere;
    }
    double get_terrain_elevation(double, double) override { return 0; }
    bool check_line_of_sight(double, double, double, double, double, double) override {
        return true;
    }
    double get_weather_attenuation(double, double, double, double, double, double, int) override {
        return 0;
    }
    Vec3 get_sun_direction() override { return {0, 0, 1}; }
    TerrainCell get_terrain_at(double, double) override {
        return {0, SurfaceType::HardPacked, 1, 0, 0, 0};
    }
    void clear_zones() override {}
    void add_zone(const std::string &, double, double, double, double, double,
                  SurfaceType) override {}
};

auto bits(flecs::entity entity) {
    const auto &a = *entity.get<AeroState>();
    const std::array values{
        a.dynamic_pressure,         a.angle_of_attack,  a.angle_of_attack_rate_dps,
        a.previous_angle_of_attack, a.sideslip_angle,   a.mach_number,
        a.lift_coefficient,         a.drag_coefficient, a.stall_progress};
    std::array<std::uint64_t, 9> result{};
    for (std::size_t i = 0; i < values.size(); ++i)
        result[i] = std::bit_cast<std::uint64_t>(values[i]);
    return result;
}

flecs::entity add_body(flecs::world &world, double x, std::uint64_t serial = 1) {
    AeroState aero{};
    aero.dynamic_pressure = 17;
    aero.angle_of_attack = 2;
    aero.sideslip_angle = -3;
    aero.lift_coefficient = 0.4;
    aero.drag_coefficient = 0.1;
    aero.stall_progress = 0.2;
    return world.entity()
        .set<AeroState>(aero)
        .set<Transform>({x, 0, 1000, 0, 5, 0})
        .set<Velocity>({10, 200, -2})
        .set<StableEntitySerial>({serial});
}

struct Rig {
    flecs::world world;
    AtmosphereProvider provider;
    flecs::entity first;
    Rig() {
        runtime::systems::register_default_component_contributions(world);
        register_aero_state_system(world);
        world.set<EnvironmentModelRef>({&provider});
        first = add_body(world, 0);
    }
    void step() { world.progress(0.05f); }
};
} // namespace

TEST_SUITE("aero_state_publication") {
    TEST_CASE("atmosphere callbacks observe the entire prior AeroState population") {
        Rig rig;
        const auto second = add_body(rig.world, 100, 2).add<Alliance>();
        const auto a = bits(rig.first), b = bits(second);
        rig.provider.on_sample = [&](int) {
            CHECK(bits(rig.first) == a);
            CHECK(bits(second) == b);
            CHECK_THROWS_AS(aero_state::require_quiescent(rig.world), std::logic_error);
        };
        CHECK_NOTHROW(rig.step());
        CHECK(rig.provider.calls == 2);
        CHECK(bits(rig.first) != a);
        CHECK(bits(second) != b);
        CHECK_NOTHROW(aero_state::require_quiescent(rig.world));
        const auto &out = *rig.first.get<AeroState>();
        CHECK(out.dynamic_pressure == doctest::Approx(0.5 * 1.1 * (7 * 7 + 196 * 196 + 2 * 2)));
        CHECK(out.mach_number == doctest::Approx(std::sqrt(7 * 7 + 196 * 196 + 2 * 2) / 330.0));
        CHECK(out.previous_angle_of_attack == 2);
        CHECK(out.lift_coefficient == 0.4);
        CHECK(out.drag_coefficient == 0.1);
        CHECK(out.stall_progress == 0.2);
    }

    TEST_CASE("late provider faults publish no candidate and drain Flecs iterators") {
        for (int fault = 0; fault < 3; ++fault) {
            Rig rig;
            const auto second = add_body(rig.world, 100, 2).add<Alliance>();
            const auto a = bits(rig.first), b = bits(second);
            rig.provider.on_sample = [fault](int count) {
                if (count != 2) return;
                if (fault == 0) throw std::runtime_error("synthetic atmosphere failure");
                if (fault == 1) throw std::bad_alloc();
                throw 834;
            };
            CHECK_NOTHROW(rig.step());
            for (int retry = 0; retry < 3; ++retry) {
                CHECK(bits(rig.first) == a);
                CHECK(bits(second) == b);
                CHECK_THROWS_AS(aero_state::require_quiescent(rig.world), std::runtime_error);
                CHECK_FALSE(rig.world.is_readonly());
                CHECK_FALSE(rig.world.is_deferred());
                CHECK_NOTHROW(rig.step());
                CHECK(rig.provider.calls == 2);
            }
        }
    }

    TEST_CASE("invalid consumed state and atmosphere are rejected before clipping") {
        for (int fault = 0; fault < 9; ++fault) {
            CAPTURE(fault);
            Rig rig;
            const auto second = add_body(rig.world, 100, 2).add<Alliance>();
            const double nan = std::numeric_limits<double>::quiet_NaN();
            if (fault == 0) second.get_mut<Transform>()->heading = nan;
            if (fault == 1) second.get_mut<Velocity>()->vx = nan;
            if (fault == 2) second.get_mut<AeroState>()->angle_of_attack = nan;
            if (fault == 3) rig.provider.atmosphere.air_density = nan;
            if (fault == 4) rig.provider.atmosphere.air_density = -1;
            if (fault == 5) rig.provider.atmosphere.speed_of_sound = 0;
            if (fault == 6) rig.provider.atmosphere.wind_velocity.y = nan;
            if (fault == 7) second.get_mut<Velocity>()->vy = std::numeric_limits<double>::max();
            if (fault == 8) second.get_mut<AeroState>()->sideslip_angle = nan;
            const auto a = bits(rig.first), b = bits(second);
            CHECK_NOTHROW(rig.step());
            CHECK(bits(rig.first) == a);
            CHECK(bits(second) == b);
            CHECK_THROWS_AS(aero_state::require_quiescent(rig.world), std::runtime_error);
        }
    }

    TEST_CASE("sampling side effects cannot publish candidates against changed inputs") {
        Rig rig;
        const auto second = add_body(rig.world, 100, 2).add<Alliance>();
        const auto a = bits(rig.first), b = bits(second);
        rig.provider.on_sample = [&](int count) {
            if (count == 2) rig.first.get_mut<Transform>()->x = 42;
        };
        CHECK_NOTHROW(rig.step());
        CHECK(bits(rig.first) == a);
        CHECK(bits(second) == b);
        CHECK(rig.first.get<Transform>()->x == 42); // Callback effects are not rolled back.
        CHECK_THROWS_AS(aero_state::require_quiescent(rig.world), std::runtime_error);
    }

    TEST_CASE("native failure fences retry transfer and trace until episode reset") {
        SimulationKernel kernel;
        AtmosphereProvider provider;
        auto lease = kernel.acquire_world_lease();
        auto &world = lease.world();
        world.set<EnvironmentModelRef>({&provider});
        const auto first = add_body(world, 0).add<SimObject>();
        add_body(world, 100, 2).add<SimObject>().add<Alliance>();
        world.get_mut<StableIdentityState>()->next_serial = 3;
        const auto a = bits(first);
        const auto prior = runtime::contracts::serialize_native_world_state(kernel);
        provider.on_sample = [&](int count) {
            CHECK_THROWS_AS((void)runtime::contracts::serialize_native_world_state(kernel),
                            std::logic_error);
            if (count == 2) throw std::runtime_error("synthetic atmosphere failure");
        };
        CHECK_THROWS_WITH_AS(kernel.step(),
                             "aero_state execution failed: synthetic atmosphere failure",
                             std::runtime_error);
        CHECK(bits(first) == a);
        CHECK_FALSE(kernel.has_unfinished_native_pipeline());
        const auto failed_clock = ecs_get_world_info(world.c_ptr())->world_time_total;
        CHECK(failed_clock > 0);
        provider.on_sample = {};
        CHECK_THROWS_AS(kernel.step(), std::runtime_error);
        CHECK(ecs_get_world_info(world.c_ptr())->world_time_total == failed_clock);
        CHECK_THROWS_AS((void)runtime::contracts::serialize_native_world_state(kernel),
                        std::runtime_error);
        CHECK_THROWS_AS((void)runtime::contracts::restore_native_world_state(
                            kernel, {prior.begin(), prior.end()}),
                        std::runtime_error);
        CHECK_THROWS_AS((void)kernel.run_exact_stage_direct("ComputeAeroState"),
                        std::runtime_error);
        CHECK_THROWS_AS(kernel.begin_exact_stage_trace_frame(), std::runtime_error);
        kernel.reset(42);
        CHECK_FALSE(first.is_alive());
        const auto next = add_body(world, 0).add<SimObject>();
        CHECK_NOTHROW(kernel.step());
        CHECK(bits(next) != a);
    }

    TEST_CASE("facade quarantines failure without host recreation and resets independently") {
        RuntimeFacade facade(2);
        AtmosphereProvider provider;
        auto &runtime =
            runtime::facade::testing::RuntimeFacadeTestAccess::world_batch_runtime(facade);
        {
            auto lease = runtime.world_raw_quarantine(0).acquire_world_lease();
            lease.world().set<EnvironmentModelRef>({&provider});
            add_body(lease.world(), 0).add<SimObject>();
            lease.world().get_mut<StableIdentityState>()->next_serial = 2;
        }
        provider.on_sample = [](int) { throw std::runtime_error("facade atmosphere fault"); };
        CHECK_THROWS_AS(facade.step_batch(), std::runtime_error);
        CHECK_FALSE(runtime.batch_healthy());
        CHECK_FALSE(runtime.batch_requires_host_recreate());
        CHECK(runtime.world_healthy(1));
        provider.on_sample = {};
        facade.reset_batch(BatchResetRequest{{42, 43}});
        CHECK(runtime.batch_healthy());
        CHECK_NOTHROW(facade.step_batch());
    }

    TEST_CASE("healthy low speed angle history continues through independent native receivers") {
        for (double speed : {0.0, 5.0, 20.0}) {
            CAPTURE(speed);
            SimulationKernel parent, child;
            // Ground speed is not airspeed: the default Environment includes
            // altitude-dependent wind. Select calm air in both actual owners
            // before asserting low-speed angle retention.
            parent.set_wind(0, 0, 0);
            child.set_wind(0, 0, 0);
            {
                auto lease = parent.acquire_world_lease();
                add_body(lease.world(), 0)
                    .set_name("LowSpeedBody")
                    .add<SimObject>()
                    .set<Velocity>({0, speed, 0});
                lease.world().get_mut<StableIdentityState>()->next_serial = 2;
            }
            parent.step();
            const auto state = runtime::contracts::serialize_native_world_state(parent);
            REQUIRE(runtime::contracts::restore_native_world_state(child,
                                                                   {state.begin(), state.end()}));
            const auto clock = runtime::contracts::serialize_native_clock_state(parent, 1, 1);
            REQUIRE(runtime::contracts::restore_native_clock_state(child,
                                                                   {clock.begin(), clock.end()}));
            for (int i = 0; i < 4; ++i) {
                const auto before = runtime::contracts::serialize_native_world_state(parent);
                child.step();
                CHECK(runtime::contracts::serialize_native_world_state(parent) == before);
                parent.step();
                CHECK(runtime::contracts::serialize_native_world_state(parent) ==
                      runtime::contracts::serialize_native_world_state(child));
                auto p = parent.acquire_world_lease();
                auto c = child.acquire_world_lease();
                const auto source = p.world().lookup("LowSpeedBody");
                const auto receiver = c.world().lookup("LowSpeedBody");
                REQUIRE(source.is_alive());
                REQUIRE(receiver.is_alive());
                CHECK(bits(source) == bits(receiver));
                if (speed == 0) {
                    CHECK(source.get<AeroState>()->angle_of_attack == doctest::Approx(2));
                    CHECK(source.get<AeroState>()->sideslip_angle == doctest::Approx(-3));
                    CHECK(source.get<AeroState>()->angle_of_attack_rate_dps == 0);
                }
            }
        }
    }

    TEST_CASE("direct and traced stages surface the same failure without a C exception escape") {
        for (bool trace : {false, true}) {
            CAPTURE(trace);
            SimulationKernel kernel;
            AtmosphereProvider provider;
            auto lease = kernel.acquire_world_lease();
            auto &world = lease.world();
            world.set<EnvironmentModelRef>({&provider});
            const auto body = add_body(world, 0).add<SimObject>();
            const auto before = bits(body);
            provider.on_sample = [&](int) {
                // Even direct ecs_run has no readonly world. Callback reset must
                // still reject before touching entities or lifecycle epochs.
                CHECK_THROWS_AS(kernel.reset(42), std::exception);
                throw std::runtime_error("direct atmosphere failure");
            };
            if (trace) kernel.begin_exact_stage_trace_frame();
            CHECK_THROWS_AS((void)(trace ? kernel.run_exact_stage_trace_stage("ComputeAeroState")
                                         : kernel.run_exact_stage_direct("ComputeAeroState")),
                            std::runtime_error);
            CHECK(body.is_alive());
            CHECK(bits(body) == before);
            CHECK_FALSE(world.is_readonly());
            CHECK_FALSE(world.is_deferred());
            if (trace) kernel.end_exact_stage_trace_frame();
            CHECK_THROWS_AS(kernel.step(), std::runtime_error);
            provider.on_sample = {};
            CHECK_NOTHROW(kernel.reset(42));
            CHECK_FALSE(body.is_alive());
        }
    }

    TEST_CASE("actual optional wind State source is current through the publication boundary") {
        for (int change = 0; change < 4; ++change) {
            CAPTURE(change);
            Rig rig;
            rig.provider.wind_epoch = std::make_shared<const int>(1);
            const auto second = add_body(rig.world, 100, 2).add<Alliance>();
            const auto a = bits(rig.first), b = bits(second);
            rig.provider.on_sample = [&](int count) {
                if (count != 2) return;
                if (change == 1) ++rig.provider.wind_revision;
                if (change == 2) rig.provider.wind_epoch = std::make_shared<const int>(2);
                if (change == 3) rig.provider.wind_epoch.reset();
            };
            CHECK_NOTHROW(rig.step());
            if (change == 0) {
                CHECK_NOTHROW(aero_state::require_quiescent(rig.world));
                CHECK(bits(rig.first) != a);
                CHECK(bits(second) != b);
            } else {
                CHECK_THROWS_AS(aero_state::require_quiescent(rig.world), std::runtime_error);
                CHECK(bits(rig.first) == a);
                CHECK(bits(second) == b);
            }
        }
    }
}
