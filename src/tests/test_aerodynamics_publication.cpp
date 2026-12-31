#include <doctest/doctest.h>

#include "components/basic/common.h"
#include "components/basic/stable_identity.h"
#include "components/command/pilot_action.h"
#include "components/domains/air/combat/damage_air.h"
#include "components/domains/air/platform/flight_dynamics_tuning.h"
#include "components/physics/control_surface.h"
#include "components/physics/forces.h"
#include "components/physics/performance.h"
#include "components/systems/logistics.h"
#include "core/engine/native_world_state_codec.h"
#include "core/engine/simulation_kernel.h"
#include "core/engine/testing/simulation_kernel_composition_test_access.h"
#include "core/interfaces/environment_model.h"
#include "runtime/facade/internal/testing/runtime_facade_test_access.h"
#include "runtime/facade/runtime_facade.h"
#include "systems/domains/air/aerodynamics_system.h"
#include "systems/system_contribution_registry.h"

#include <array>
#include <bit>
#include <cstdint>
#include <functional>
#include <limits>
#include <memory>
#include <new>
#include <stdexcept>

namespace {
struct Environment final : IEnvironmentModel {
    std::function<void(int)> on_query;
    int calls = 0;
    double elevation = 0;
    AtmosphericData atmosphere{1.1, 330, 90000, 280, {3, 4, 0}};
    std::shared_ptr<const int> epoch = std::make_shared<const int>(1);
    std::uint64_t wind_revision = 0, terrain_revision = 0;
    void query() {
        ++calls;
        if (on_query) on_query(calls);
    }
    AtmosphericData get_atmosphere_at(double, double, double) override {
        query();
        return atmosphere;
    }
    double get_terrain_elevation(double, double) override {
        query();
        return elevation;
    }
    std::optional<runtime::state::StateSourceReference>
    wind_field_source_reference() const override {
        return runtime::state::StateSourceReference(runtime::state::StateKind::Field,
                                                    "environment.atmosphere.wind", wind_revision,
                                                    "fixture.wind", 0, epoch);
    }
    std::optional<runtime::state::StateSourceReference>
    terrain_elevation_source_reference() const override {
        return runtime::state::StateSourceReference(runtime::state::StateKind::Field,
                                                    "environment.terrain.elevation",
                                                    terrain_revision, "fixture.terrain", 0, epoch);
    }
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
auto bits(flecs::entity entity) {
    const auto &f = *entity.get<ForceAccumulator>();
    const auto &a = *entity.get<AeroState>();
    const auto &s = *entity.get<StallState>();
    const std::array values{f.fx,
                            f.fy,
                            f.fz,
                            f.torque_roll,
                            f.torque_pitch,
                            f.torque_yaw,
                            a.dynamic_pressure,
                            a.angle_of_attack,
                            a.angle_of_attack_rate_dps,
                            a.previous_angle_of_attack,
                            a.sideslip_angle,
                            a.mach_number,
                            a.lift_coefficient,
                            a.drag_coefficient,
                            a.stall_progress,
                            s.stall_progress,
                            s.time_in_stall_s};
    std::array<std::uint64_t, 19> result{};
    for (std::size_t i = 0; i < values.size(); ++i)
        result[i] = std::bit_cast<std::uint64_t>(values[i]);
    result[17] = s.is_stalled;
    result[18] = s.pitch_break_active;
    return result;
}
flecs::entity add_body(flecs::world &world, std::uint64_t serial = 1) {
    MassProperties props{};
    props.reference_area_m2 = 30;
    AeroState aero{};
    aero.dynamic_pressure = 20000;
    aero.angle_of_attack = 30;
    aero.mach_number = 0.6;
    return world.entity()
        .set<ForceAccumulator>({2, 3, 4, 5, 6, 7})
        .set<AeroState>(aero)
        .set<MassProperties>(props)
        .set<Velocity>({0, 200, -10})
        .set<Transform>({0, 0, 1000, 0, 0, 0})
        .set<StallState>({0.3, 1, true, true})
        .set<StableEntitySerial>({serial});
}
struct Rig {
    flecs::world world;
    Environment provider;
    flecs::entity first;
    Rig() {
        runtime::systems::register_default_component_contributions(world);
        register_aerodynamics_system(world);
        world.set<EnvironmentModelRef>({&provider});
        first = add_body(world);
    }
    void step() { world.progress(0.05f); }
};
} // namespace

TEST_SUITE("aerodynamics_publication") {
    TEST_CASE("terrain and wind queries observe prior force coefficient and stall population") {
        Rig rig;
        const auto second = add_body(rig.world, 2).add<Alliance>();
        const auto a = bits(rig.first), b = bits(second);
        rig.provider.on_query = [&](int) {
            CHECK(bits(rig.first) == a);
            CHECK(bits(second) == b);
            CHECK_THROWS_AS(aerodynamics::require_quiescent(rig.world), std::logic_error);
        };
        CHECK_NOTHROW(rig.step());
        CHECK(rig.provider.calls == 4);
        CHECK_NOTHROW(aerodynamics::require_quiescent(rig.world));
        CHECK(bits(rig.first) != a);
        CHECK(bits(second) != b);
        CHECK(rig.first.get<StallState>()->time_in_stall_s > 1);
    }

    TEST_CASE("late standard allocation and unknown provider faults publish no partial outputs") {
        for (int mode = 0; mode < 3; ++mode) {
            CAPTURE(mode);
            Rig rig;
            const auto second = add_body(rig.world, 2).add<Alliance>();
            const auto a = bits(rig.first), b = bits(second);
            rig.provider.on_query = [&](int count) {
                if (count != 4) return;
                if (mode == 0) throw std::runtime_error("late aerodynamic wind failure");
                if (mode == 1) throw std::bad_alloc();
                throw 7;
            };
            CHECK_NOTHROW(rig.step());
            CHECK_THROWS_AS(aerodynamics::require_quiescent(rig.world), std::runtime_error);
            CHECK(bits(rig.first) == a);
            CHECK(bits(second) == b);
            CHECK_FALSE(rig.world.is_readonly());
            CHECK_FALSE(rig.world.is_deferred());
            rig.provider.on_query = {};
            CHECK_NOTHROW(rig.step());
            CHECK(rig.provider.calls == 4);
            CHECK(bits(rig.first) == a);
        }
    }

    TEST_CASE("invalid consumed values and candidate overflow reject before any publication") {
        const auto nan = std::numeric_limits<double>::quiet_NaN();
        for (int mode = 0; mode < 12; ++mode) {
            CAPTURE(mode);
            Rig rig;
            const auto second = add_body(rig.world, 2).add<Alliance>();
            if (mode == 0) second.get_mut<AeroState>()->dynamic_pressure = nan;
            if (mode == 1) second.get_mut<AeroState>()->mach_number = nan;
            if (mode == 2)
                second.set<PilotAction>(
                    {.flaps = std::numeric_limits<float>::infinity(), .active = true});
            if (mode == 3) second.set<AeroTuning>({.enabled = true, .post_stall_damp_floor = 2});
            if (mode == 4) second.set<AircraftDamageState>({.hydraulic_integrity = nan});
            if (mode == 5) second.get_mut<StallState>()->time_in_stall_s = nan;
            if (mode == 6) second.set<ControlSurfaceState>({.elevator_pos = nan});
            if (mode == 7) rig.provider.elevation = nan;
            if (mode == 8) rig.provider.atmosphere.wind_velocity.x = nan;
            if (mode == 9) second.get_mut<AeroState>()->dynamic_pressure = 1e308;
            if (mode == 10)
                second.set<AeroTuning>({.enabled = true,
                                        .mach_breakpoints = {0, 1},
                                        .cl_alpha_scale_vs_mach = {nan, 1}});
            if (mode == 11) second.get_mut<ForceAccumulator>()->torque_roll = nan;
            const auto a = bits(rig.first), b = bits(second);
            CHECK_NOTHROW(rig.step());
            CHECK_THROWS_AS(aerodynamics::require_quiescent(rig.world), std::runtime_error);
            CHECK(bits(rig.first) == a);
            CHECK(bits(second) == b);
        }
    }

    TEST_CASE(
        "changed consumed component target or Field source prevents stale candidate publish") {
        for (int mode = 0; mode < 8; ++mode) {
            CAPTURE(mode);
            Rig rig;
            const auto second = add_body(rig.world, 2).add<Alliance>();
            rig.first.set<AeroTuning>(flight_dynamics::default_aero_tuning())
                .set<ControlSurfaceState>({});
            const auto a = bits(rig.first), b = bits(second);
            rig.provider.on_query = [&](int count) {
                if (count != 4) return;
                if (mode == 0) rig.first.get_mut<Transform>()->x = 42;
                if (mode == 1) rig.first.get_mut<AeroTuning>()->cl0 = 0.9;
                if (mode == 2) rig.first.get_mut<ControlSurfaceState>()->elevator_pos = 0.5;
                if (mode == 3) ++rig.provider.wind_revision;
                if (mode == 4) ++rig.provider.terrain_revision;
                if (mode == 5) rig.provider.epoch = std::make_shared<const int>(2);
                if (mode == 6) rig.first.get_mut<ForceAccumulator>()->fy = 42;
                if (mode == 7) rig.first.get_mut<StallState>()->time_in_stall_s = 42;
            };
            CHECK_NOTHROW(rig.step());
            CHECK_THROWS_AS(aerodynamics::require_quiescent(rig.world), std::runtime_error);
            if (mode < 6)
                CHECK(bits(rig.first) == a);
            else if (mode == 6)
                CHECK(rig.first.get<ForceAccumulator>()->fy == 42);
            else
                CHECK(rig.first.get<StallState>()->time_in_stall_s == 42);
            CHECK(bits(second) == b);
        }
    }

    TEST_CASE("small pressure invalid area and absent optional history keep existing skips") {
        Rig rig;
        rig.first.get_mut<AeroState>()->dynamic_pressure = 0;
        const auto second = add_body(rig.world, 2).add<Alliance>();
        second.get_mut<MassProperties>()->reference_area_m2 = 0;
        const auto a = bits(rig.first), b = bits(second);
        CHECK_NOTHROW(rig.step());
        CHECK_NOTHROW(aerodynamics::require_quiescent(rig.world));
        CHECK(rig.provider.calls == 0);
        CHECK(bits(rig.first) == a);
        CHECK(bits(second) == b);
        Rig absent;
        absent.first.remove<StallState>();
        absent.provider.atmosphere.air_density = std::numeric_limits<double>::quiet_NaN();
        absent.provider.atmosphere.pressure = std::numeric_limits<double>::quiet_NaN();
        CHECK_NOTHROW(absent.step());
        CHECK_NOTHROW(aerodynamics::require_quiescent(absent.world));
        CHECK_FALSE(absent.first.has<StallState>());
        CHECK(absent.first.get<AeroState>()->lift_coefficient != 0);
    }

    TEST_CASE("native direct trace and callback reset remain fenced until episode reset") {
        for (bool trace : {false, true}) {
            CAPTURE(trace);
            SimulationKernel kernel;
            Environment provider;
            auto lease = kernel.acquire_world_lease();
            auto &world = lease.world();
            world.set<EnvironmentModelRef>({&provider});
            const auto first = add_body(world).add<SimObject>();
            add_body(world, 2).add<SimObject>().add<Alliance>();
            world.get_mut<StableIdentityState>()->next_serial = 3;
            const auto prior = runtime::contracts::serialize_native_world_state(kernel);
            const auto a = bits(first);
            provider.on_query = [&](int n) {
                if (n != 4) return;
                CHECK_THROWS_AS(kernel.reset(42), std::exception);
                CHECK_THROWS_AS((void)runtime::contracts::serialize_native_world_state(kernel),
                                std::logic_error);
                throw std::runtime_error("native aerodynamic fault");
            };
            if (trace) kernel.begin_exact_stage_trace_frame();
            CHECK_THROWS_AS((void)(trace ? kernel.run_exact_stage_trace_stage("ComputeAerodynamics")
                                         : kernel.run_exact_stage_direct("ComputeAerodynamics")),
                            std::runtime_error);
            if (trace) kernel.end_exact_stage_trace_frame();
            CHECK(bits(first) == a);
            CHECK_FALSE(kernel.has_unfinished_native_pipeline());
            provider.on_query = {};
            const auto clock = ecs_get_world_info(world.c_ptr())->world_time_total;
            // Fail after owner preflight but before old entities are retired.
            SimulationKernelCompositionTestAccess::fail_next_reset_allocation(kernel);
            CHECK_THROWS_AS(kernel.reset(43), std::bad_alloc);
            REQUIRE(first.is_alive());
            CHECK_THROWS_AS(aerodynamics::require_quiescent(world), std::runtime_error);
            CHECK_THROWS_AS(kernel.step(), std::runtime_error);
            CHECK(ecs_get_world_info(world.c_ptr())->world_time_total == clock);
            CHECK_THROWS_AS((void)runtime::contracts::serialize_native_world_state(kernel),
                            std::runtime_error);
            CHECK_THROWS_AS((void)runtime::contracts::restore_native_world_state(
                                kernel, {prior.begin(), prior.end()}),
                            std::runtime_error);
            CHECK_THROWS_AS((void)kernel.run_exact_stage_direct("ComputeAerodynamics"),
                            std::runtime_error);
            CHECK_NOTHROW(kernel.reset(42));
            CHECK_FALSE(first.is_alive());
            CHECK_NOTHROW(kernel.step());
        }
    }

    TEST_CASE("stall history continues through independent native receivers and future stages") {
        SimulationKernel parent, child;
        {
            auto lease = parent.acquire_world_lease();
            add_body(lease.world()).set_name("RetainedStall").add<SimObject>();
            lease.world().get_mut<StableIdentityState>()->next_serial = 2;
        }
        REQUIRE(parent.run_exact_stage_direct("ComputeAerodynamics"));
        const auto state = runtime::contracts::serialize_native_world_state(parent);
        REQUIRE(
            runtime::contracts::restore_native_world_state(child, {state.begin(), state.end()}));
        const auto clock = runtime::contracts::serialize_native_clock_state(parent, 1, 1);
        REQUIRE(
            runtime::contracts::restore_native_clock_state(child, {clock.begin(), clock.end()}));
        for (int n = 0; n < 6; ++n) {
            if (n == 2) {
                for (auto *kernel : {&parent, &child}) {
                    auto lease = kernel->acquire_world_lease();
                    lease.world().lookup("RetainedStall").get_mut<AeroState>()->angle_of_attack = 0;
                }
            }
            const auto before = runtime::contracts::serialize_native_world_state(parent);
            REQUIRE(child.run_exact_stage_direct("ComputeAerodynamics"));
            CHECK(runtime::contracts::serialize_native_world_state(parent) == before);
            REQUIRE(parent.run_exact_stage_direct("ComputeAerodynamics"));
            CHECK(runtime::contracts::serialize_native_world_state(parent) ==
                  runtime::contracts::serialize_native_world_state(child));
            auto p = parent.acquire_world_lease();
            auto c = child.acquire_world_lease();
            CHECK(bits(p.world().lookup("RetainedStall")) ==
                  bits(c.world().lookup("RetainedStall")));
        }
    }

    TEST_CASE("facade detects aerodynamic provider failure and resets independently") {
        RuntimeFacade facade(2);
        Environment provider;
        auto &runtime =
            runtime::facade::testing::RuntimeFacadeTestAccess::world_batch_runtime(facade);
        {
            auto lease = runtime.world_raw_quarantine(0).acquire_world_lease();
            lease.world().set<EnvironmentModelRef>({&provider});
            add_body(lease.world()).add<SimObject>();
            lease.world().get_mut<StableIdentityState>()->next_serial = 2;
        }
        // Atmosphere for AeroState precedes terrain then atmosphere for this owner.
        provider.on_query = [](int n) {
            if (n == 3) throw std::runtime_error("aerodynamics batch fault");
        };
        CHECK_THROWS_AS(facade.step_batch(), std::runtime_error);
        CHECK_FALSE(runtime.batch_healthy());
        CHECK_FALSE(runtime.batch_requires_host_recreate());
        CHECK(runtime.world_healthy(1));
        provider.on_query = {};
        facade.reset_batch(BatchResetRequest{{42, 43}});
        CHECK(runtime.batch_healthy());
        CHECK_NOTHROW(facade.step_batch());
    }
}
