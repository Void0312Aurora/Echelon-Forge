#include <doctest/doctest.h>

#include "components/basic/common.h"
#include "components/basic/stable_identity.h"
#include "components/command/pilot_action.h"
#include "components/physics/dynamics.h"
#include "components/physics/forces.h"
#include "components/physics/performance.h"
#include "core/engine/native_world_state_codec.h"
#include "core/engine/simulation_kernel.h"
#include "core/interfaces/environment_model.h"
#include "runtime/facade/internal/testing/runtime_facade_test_access.h"
#include "runtime/facade/runtime_facade.h"
#include "systems/domains/air/propulsion_system.h"
#include "systems/system_contribution_registry.h"

#include <array>
#include <bit>
#include <cstdint>
#include <functional>
#include <limits>
#include <new>
#include <stdexcept>

namespace {
namespace propulsion = flight_dynamics::propulsion;
struct AtmosphereProvider final : IEnvironmentModel {
    std::function<void(int)> on_sample;
    int calls = 0;
    AtmosphericData atmosphere{1.1, 330, 90000, 280, {}};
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
    TerrainCell get_terrain_at(double, double) override { return {}; }
    void clear_zones() override {}
    void add_zone(const std::string &, double, double, double, double, double,
                  SurfaceType) override {}
};
auto bits(const Propulsion &v) {
    const std::array values{v.mil_thrust_n,       v.ab_thrust_n,    v.current_thrust_n,
                            v.throttle_command,   v.throttle_state, v.dry_thrust_command_n,
                            v.dry_thrust_state_n, v.ab_command,     v.ab_state,
                            v.current_tsfc};
    std::array<std::uint64_t, 11> result{};
    for (std::size_t i = 0; i < values.size(); ++i)
        result[i] = std::bit_cast<std::uint64_t>(values[i]);
    result.back() = v.afterburner_active;
    return result;
}
auto bits(flecs::entity entity) {
    return bits(*entity.get<Propulsion>());
}
flecs::entity add_engine(flecs::world &world, std::uint64_t serial = 1) {
    PilotAction pilot{};
    pilot.active = true;
    pilot.throttle = 1;
    return world.entity()
        .set<Transform>({0, 0, 1000, 0, 0, 0})
        .set<Velocity>({0, 200, 0})
        .set<FlightModel>({})
        .set<AeroState>({.mach_number = 0.6})
        .set<Propulsion>({100000, 150000})
        .set<PilotAction>(pilot)
        .set<StableEntitySerial>({serial});
}
struct Rig {
    flecs::world world;
    AtmosphereProvider provider;
    flecs::entity first;
    Rig() {
        runtime::systems::register_default_component_contributions(world);
        flight_dynamics::register_propulsion_system(world);
        world.set<EnvironmentModelRef>({&provider});
        first = add_engine(world);
    }
    void step() { world.progress(0.05f); }
};
} // namespace

TEST_SUITE("propulsion_publication") {
    TEST_CASE("Air control and propulsion share raw throttle selection and clipping") {
        using Source = AirThrottleSource;
        struct Case {
            bool pilot_active;
            double pilot;
            bool typed_active;
            double typed;
            Source source;
            double raw, clipped;
        };
        const auto nan = std::numeric_limits<double>::quiet_NaN();
        for (const auto &row : {
                 Case{true, 0.25, true, 0.75, Source::Pilot, 0.25, 0.25},
                 Case{true, 1.5, true, nan, Source::Pilot, 1.5, 1},
                 Case{false, nan, true, 0.75, Source::Typed, 0.75, 0.75},
                 Case{false, 1, true, -0.5, Source::Typed, -0.5, 0},
                 Case{false, nan, false, nan, Source::Fallback, 0, 0},
             }) {
            CAPTURE(row.raw);
            Rig rig;
            auto *pilot = rig.first.get_mut<PilotAction>();
            pilot->active = row.pilot_active;
            pilot->throttle = row.pilot;
            MissionCommandControlState command{};
            command.typed_air_control.throttle_active = row.typed_active;
            command.typed_air_control.throttle_command = row.typed;
            const auto inputs = resolve_air_command_input_sources(pilot, &command, nullptr);
            const auto selection = select_air_command_throttle(inputs);
            CHECK(selection.source == row.source);
            CHECK(selection.raw == row.raw);
            CHECK(resolve_air_control_input(inputs).throttle_command == row.clipped);
            rig.first.set<MissionCommandControlState>(command);
            rig.step();
            CHECK_NOTHROW(propulsion::require_quiescent(rig.world));
            CHECK(rig.first.get<Propulsion>()->throttle_command == row.clipped);
        }
        Rig absent;
        absent.first.remove<PilotAction>();
        absent.step();
        CHECK_NOTHROW(propulsion::require_quiescent(absent.world));
        CHECK(absent.first.get<Propulsion>()->throttle_command == 0);
    }

    TEST_CASE("legacy throttle precedence and action mapping remain opt-in at the bridge") {
        auto movement = make_legacy_stick_movement_command(0, 0, 1.5, false);
        ActionCommand action{};
        action.active = true;
        action.accel_cmd = -0.5;
        MissionCommandControlState command{};
        command.typed_air_control.throttle_active = true;
        command.typed_air_control.throttle_command = 0.75;
        const auto check = [&](AirThrottleSource expected, double raw, double clipped) {
            const auto inputs =
                resolve_air_command_input_sources(nullptr, &command, &movement, &action);
            const auto selected = select_air_command_throttle(inputs, -2);
            CHECK(selected.source == expected);
            CHECK(selected.raw == raw);
            CHECK(resolve_air_control_input(inputs, -2).throttle_command == clipped);
        };
        check(AirThrottleSource::Typed, 0.75, 0.75);
        command.typed_air_control.throttle_active = false;
        check(AirThrottleSource::LegacyMovement, 1.5, 1);
        movement.active = false;
        check(AirThrottleSource::LegacyAction, 0.25, 0.25);
        action.active = false;
        check(AirThrottleSource::Fallback, -2, 0);
    }

    TEST_CASE("nonfinite selected pilot and typed commands fail before clipping or sampling") {
        for (bool manual : {true, false}) {
            for (double value : {std::numeric_limits<double>::infinity(),
                                 std::numeric_limits<double>::quiet_NaN()}) {
                Rig rig;
                auto second = add_engine(rig.world, 2).add<Alliance>();
                auto *pilot = second.get_mut<PilotAction>();
                pilot->active = manual;
                pilot->throttle = value;
                MissionCommandControlState command{};
                command.typed_air_control.throttle_active = true;
                command.typed_air_control.throttle_command = manual ? 0.5 : value;
                second.set<MissionCommandControlState>(command);
                const auto a = bits(rig.first), b = bits(second);
                rig.step();
                CHECK_THROWS_AS(propulsion::require_quiescent(rig.world), std::runtime_error);
                CHECK(rig.provider.calls == 0);
                CHECK(bits(rig.first) == a);
                CHECK(bits(second) == b);
            }
        }
    }

    TEST_CASE("equal clipped throttle cannot conceal a source or raw change during sampling") {
        for (bool switch_source : {true, false}) {
            Rig rig;
            const auto second = add_engine(rig.world, 2).add<Alliance>();
            MissionCommandControlState command{};
            command.typed_air_control.throttle_active = true;
            command.typed_air_control.throttle_command = 1;
            rig.first.set<MissionCommandControlState>(command);
            const auto a = bits(rig.first), b = bits(second);
            rig.provider.on_sample = [&](int n) {
                if (n != 2) return;
                auto *pilot = rig.first.get_mut<PilotAction>();
                if (switch_source)
                    pilot->active = false;
                else
                    pilot->throttle = 2;
            };
            rig.step();
            CHECK_THROWS_AS(propulsion::require_quiescent(rig.world), std::runtime_error);
            CHECK(bits(rig.first) == a);
            CHECK(bits(second) == b);
        }
    }

    TEST_CASE("all atmosphere callbacks see the entire prior spool and thrust population") {
        Rig rig;
        const auto second = add_engine(rig.world, 2).add<Alliance>();
        const auto a = bits(rig.first), b = bits(second);
        rig.provider.on_sample = [&](int) {
            CHECK(bits(rig.first) == a);
            CHECK(bits(second) == b);
            CHECK_THROWS_AS(propulsion::require_quiescent(rig.world), std::logic_error);
        };
        CHECK_NOTHROW(rig.step());
        CHECK(rig.provider.calls == 2);
        CHECK_NOTHROW(propulsion::require_quiescent(rig.world));
        CHECK(bits(rig.first) != a);
        CHECK(bits(second) != b);
    }

    TEST_CASE("late standard allocation and unknown faults publish no engine and suppress retry") {
        for (int mode = 0; mode < 3; ++mode) {
            CAPTURE(mode);
            Rig rig;
            const auto second = add_engine(rig.world, 2).add<Alliance>();
            const auto a = bits(rig.first), b = bits(second);
            rig.provider.on_sample = [&](int n) {
                if (n != 2) return;
                if (mode == 0) throw std::runtime_error("late atmosphere failure");
                if (mode == 1) throw std::bad_alloc();
                throw 7;
            };
            CHECK_NOTHROW(rig.step());
            CHECK(bits(rig.first) == a);
            CHECK(bits(second) == b);
            CHECK_THROWS_AS(propulsion::require_quiescent(rig.world), std::runtime_error);
            CHECK_FALSE(rig.world.is_readonly());
            CHECK_FALSE(rig.world.is_deferred());
            rig.provider.on_sample = {};
            CHECK_NOTHROW(rig.step());
            CHECK(rig.provider.calls == 2);
            CHECK(bits(rig.first) == a);
            CHECK(bits(second) == b);
        }
    }

    TEST_CASE("consumed raw inputs reject before clipping while explicit Mach fallback survives") {
        const auto nan = std::numeric_limits<double>::quiet_NaN();
        const auto inf = std::numeric_limits<double>::infinity();
        for (int mode = 0; mode < 12; ++mode) {
            CAPTURE(mode);
            Rig rig;
            const auto second = add_engine(rig.world, 2).add<Alliance>();
            if (mode == 0) second.get_mut<PilotAction>()->throttle = inf;
            if (mode == 1) second.get_mut<Propulsion>()->throttle_state = nan;
            if (mode == 2) second.set<EngineTuning>({.tau_spool_up_s = nan});
            if (mode == 3) second.set<AircraftDamageState>({.propulsion_integrity = nan});
            if (mode == 4) second.set<FuelSystem>({.internal_fuel_kg = nan});
            if (mode == 5) rig.provider.atmosphere.air_density = -1;
            if (mode == 6) rig.provider.atmosphere.temperature = 0;
            if (mode == 7) rig.provider.atmosphere.temperature = nan;
            if (mode == 8) {
                second.get_mut<AeroState>()->mach_number = nan;
                rig.provider.atmosphere.speed_of_sound = 0;
            }
            if (mode == 9) second.get_mut<Velocity>()->vx = inf;
            if (mode == 11) second.get_mut<PilotAction>()->throttle = 0; // Idle must also latch.
            if (mode >= 10) second.set<EngineTuning>({.thrust_sigma_exponent = 1e308});
            const auto a = bits(rig.first), b = bits(second);
            // Exponent overflow needs density above the sea-level reference.
            if (mode >= 10) rig.provider.atmosphere.air_density = 10;
            CHECK_NOTHROW(rig.step());
            CHECK_THROWS_AS(propulsion::require_quiescent(rig.world), std::runtime_error);
            CHECK(bits(rig.first) == a);
            CHECK(bits(second) == b);
        }
        Rig fallback;
        fallback.first.get_mut<AeroState>()->mach_number = nan;
        CHECK_NOTHROW(fallback.step());
        CHECK_NOTHROW(propulsion::require_quiescent(fallback.world));
        CHECK(fallback.first.get<Propulsion>()->current_thrust_n > 0);
        Rig unused;
        unused.provider.atmosphere.pressure = nan;
        unused.provider.atmosphere.speed_of_sound = nan;   // Finite AeroState Mach selected.
        unused.provider.atmosphere.wind_velocity.x = nan;  // This law does not consume wind.
        unused.first.get_mut<PilotAction>()->throttle = 2; // Finite out-of-range still clips.
        CHECK_NOTHROW(unused.step());
        CHECK_NOTHROW(propulsion::require_quiescent(unused.world));
        CHECK(unused.first.get<Propulsion>()->throttle_command == 1);
    }

    TEST_CASE("sampling changes to consumed command config fuel or target reject all candidates") {
        for (int mode = 0; mode < 7; ++mode) {
            CAPTURE(mode);
            Rig rig;
            const auto second = add_engine(rig.world, 2).add<Alliance>();
            FuelSystem fuel{};
            fuel.internal_fuel_kg = 10;
            fuel.max_internal_fuel_kg = 20;
            rig.first.set<FuelSystem>(fuel).set<EngineTuning>({}).set<AircraftDamageState>({});
            const auto a = bits(rig.first), b = bits(second);
            rig.provider.on_sample = [&](int n) {
                if (n != 2) return;
                if (mode == 0) rig.first.get_mut<PilotAction>()->throttle = 0;
                if (mode == 1) rig.first.get_mut<FuelSystem>()->internal_fuel_kg = 0;
                if (mode == 2) rig.first.get_mut<EngineTuning>()->tau_spool_up_s = 9;
                if (mode == 3) rig.first.get_mut<AircraftDamageState>()->propulsion_integrity = 0.2;
                if (mode == 4) rig.first.get_mut<AeroState>()->mach_number = 0.9;
                if (mode == 5) rig.first.get_mut<Transform>()->x = 42;
                if (mode == 6) rig.first.get_mut<Propulsion>()->current_thrust_n = 42;
            };
            CHECK_NOTHROW(rig.step());
            CHECK_THROWS_AS(propulsion::require_quiescent(rig.world), std::runtime_error);
            if (mode != 6)
                CHECK(bits(rig.first) == a);
            else
                CHECK(rig.first.get<Propulsion>()->current_thrust_n == 42); // No callback rollback.
            CHECK(bits(second) == b);
        }
    }

    TEST_CASE("progress direct and trace failures fence native transfer retry and callback reset") {
        for (int mode = 0; mode < 3; ++mode) {
            CAPTURE(mode);
            SimulationKernel kernel;
            AtmosphereProvider provider;
            auto lease = kernel.acquire_world_lease();
            auto &world = lease.world();
            world.set<EnvironmentModelRef>({&provider});
            const auto first = add_engine(world).add<SimObject>();
            add_engine(world, 2).add<SimObject>().add<Alliance>();
            world.get_mut<StableIdentityState>()->next_serial = 3;
            const auto a = bits(first);
            const auto prior = runtime::contracts::serialize_native_world_state(kernel);
            provider.on_sample = [&](int n) {
                // The ordinary pipeline first samples both engines for AeroState.
                if (n != (mode == 0 ? 4 : 2)) return;
                CHECK_THROWS_AS(kernel.reset(42), std::exception);
                CHECK_THROWS_AS((void)runtime::contracts::serialize_native_world_state(kernel),
                                std::logic_error);
                throw std::runtime_error("native propulsion atmosphere fault");
            };
            if (mode == 0) CHECK_THROWS_AS(kernel.step(), std::runtime_error);
            if (mode == 1)
                CHECK_THROWS_AS((void)kernel.run_exact_stage_direct("ComputePropulsion"),
                                std::runtime_error);
            if (mode == 2) {
                kernel.begin_exact_stage_trace_frame();
                CHECK_THROWS_AS((void)kernel.run_exact_stage_trace_stage("ComputePropulsion"),
                                std::runtime_error);
                kernel.end_exact_stage_trace_frame();
            }
            CHECK(bits(first) == a);
            CHECK_FALSE(kernel.has_unfinished_native_pipeline());
            const auto failed_clock = ecs_get_world_info(world.c_ptr())->world_time_total;
            provider.on_sample = {};
            CHECK_THROWS_AS(kernel.step(), std::runtime_error);
            CHECK(ecs_get_world_info(world.c_ptr())->world_time_total == failed_clock);
            CHECK_THROWS_AS((void)runtime::contracts::serialize_native_world_state(kernel),
                            std::runtime_error);
            CHECK_THROWS_AS((void)runtime::contracts::restore_native_world_state(
                                kernel, {prior.begin(), prior.end()}),
                            std::runtime_error);
            CHECK_THROWS_AS((void)kernel.run_exact_stage_direct("ComputePropulsion"),
                            std::runtime_error);
            CHECK_THROWS_AS(kernel.begin_exact_stage_trace_frame(), std::runtime_error);
            CHECK_NOTHROW(kernel.reset(42));
            CHECK_FALSE(first.is_alive());
            const auto next = add_engine(world).add<SimObject>();
            CHECK_NOTHROW(kernel.step());
            CHECK(next.get<Propulsion>()->current_thrust_n > 0);
        }
    }

    TEST_CASE("healthy independent native receivers preserve spool AB and fuel cutoff futures") {
        SimulationKernel parent, child;
        {
            auto lease = parent.acquire_world_lease();
            auto engine = add_engine(lease.world()).set_name("RetainedEngine").add<SimObject>();
            FuelSystem fuel{};
            fuel.internal_fuel_kg = 10;
            fuel.max_internal_fuel_kg = 20;
            engine.set<FuelSystem>(fuel);
            lease.world().get_mut<StableIdentityState>()->next_serial = 2;
        }
        for (int n = 0; n < 5; ++n)
            parent.step();
        const auto state = runtime::contracts::serialize_native_world_state(parent);
        REQUIRE(
            runtime::contracts::restore_native_world_state(child, {state.begin(), state.end()}));
        const auto clock = runtime::contracts::serialize_native_clock_state(parent, 1, 1);
        REQUIRE(
            runtime::contracts::restore_native_clock_state(child, {clock.begin(), clock.end()}));
        for (int n = 0; n < 8; ++n) {
            if (n == 3 || n == 5) {
                for (auto *kernel : {&parent, &child}) {
                    auto lease = kernel->acquire_world_lease();
                    lease.world().lookup("RetainedEngine").get_mut<FuelSystem>()->internal_fuel_kg =
                        n == 3 ? 0 : 10;
                }
            }
            const auto before = runtime::contracts::serialize_native_world_state(parent);
            child.step();
            CHECK(runtime::contracts::serialize_native_world_state(parent) == before);
            parent.step();
            CHECK(runtime::contracts::serialize_native_world_state(parent) ==
                  runtime::contracts::serialize_native_world_state(child));
            auto p = parent.acquire_world_lease();
            auto c = child.acquire_world_lease();
            CHECK(bits(p.world().lookup("RetainedEngine")) ==
                  bits(c.world().lookup("RetainedEngine")));
        }
    }

    TEST_CASE("facade quarantines propulsion failure and episode reset restores healthy batch") {
        RuntimeFacade facade(2);
        AtmosphereProvider provider;
        auto &runtime =
            runtime::facade::testing::RuntimeFacadeTestAccess::world_batch_runtime(facade);
        {
            auto lease = runtime.world_raw_quarantine(0).acquire_world_lease();
            lease.world().set<EnvironmentModelRef>({&provider});
            add_engine(lease.world()).add<SimObject>();
            lease.world().get_mut<StableIdentityState>()->next_serial = 2;
        }
        provider.on_sample = [](int n) {
            if (n == 2) throw std::runtime_error("propulsion batch fault");
        };
        CHECK_THROWS_AS(facade.step_batch(), std::runtime_error);
        CHECK_FALSE(runtime.batch_healthy());
        CHECK_FALSE(runtime.batch_requires_host_recreate());
        CHECK(runtime.world_healthy(1));
        provider.on_sample = {};
        facade.reset_batch(BatchResetRequest{{42, 43}});
        CHECK(runtime.batch_healthy());
        CHECK_NOTHROW(facade.step_batch());
    }
}
