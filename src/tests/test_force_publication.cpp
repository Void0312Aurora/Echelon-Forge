#include <doctest/doctest.h>

#include "components/basic/common.h"
#include "components/basic/stable_identity.h"
#include "components/command/pilot_action.h"
#include "components/physics/dynamics.h"
#include "components/physics/forces.h"
#include "components/physics/performance.h"
#include "core/engine/native_world_state_codec.h"
#include "core/engine/simulation_kernel.h"
#include "runtime/facade/internal/testing/runtime_facade_test_access.h"
#include "runtime/facade/runtime_facade.h"
#include "systems/physics/force_system.h"
#include "systems/system_contribution_registry.h"

#include <array>
#include <bit>
#include <cstdint>
#include <limits>
#include <stdexcept>

namespace {
auto bits(flecs::entity entity) {
    const auto &v = *entity.get<ForceAccumulator>();
    const std::array values{v.fx, v.fy, v.fz, v.torque_roll, v.torque_pitch, v.torque_yaw};
    std::array<std::uint64_t, 6> result{};
    for (std::size_t i = 0; i < values.size(); ++i)
        result[i] = std::bit_cast<std::uint64_t>(values[i]);
    return result;
}
flecs::entity add_body(flecs::world &world, std::uint64_t serial = 1) {
    PilotAction pilot{};
    pilot.active = true;
    return world.entity()
        .set<ForceAccumulator>({2, 3, 4, 5, 6, 7})
        .set<Transform>({0, 0, 1000, 0, 0, 0})
        .set<Velocity>({})
        .set<Mass>({1000, 0, 0})
        .set<Propulsion>({100000, 150000, 20000})
        .set<FlightModel>({})
        .set<PilotAction>(pilot)
        .set<StableEntitySerial>({serial});
}
struct Rig {
    flecs::world world;
    flecs::entity first;
    Rig() {
        runtime::systems::register_default_component_contributions(world);
        register_force_system(world);
        first = add_body(world);
    }
    void step() { world.progress(0.05f); }
};
} // namespace

TEST_SUITE("force_publication") {
    TEST_CASE("gravity thrust and existing torque compose only at the final population barrier") {
        Rig rig;
        const auto second = add_body(rig.world, 2).add<Alliance>();
        CHECK_NOTHROW(rig.step());
        CHECK_NOTHROW(force_projection::require_quiescent(rig.world));
        for (auto entity : {rig.first, second}) {
            const auto &v = *entity.get<ForceAccumulator>();
            CHECK(v.fx == doctest::Approx(2));
            CHECK(v.fy == doctest::Approx(20003));
            CHECK(v.fz == doctest::Approx(4 - 1000 * 9.80665));
            CHECK(v.torque_roll == 5);
            CHECK(v.torque_pitch == 6);
            CHECK(v.torque_yaw == 7);
        }
    }

    TEST_CASE("late invalid consumed input or overflow leaves every prior force unchanged") {
        for (int mode = 0; mode < 5; ++mode) {
            CAPTURE(mode);
            Rig rig;
            const auto second = add_body(rig.world, 2).add<Alliance>();
            if (mode == 0)
                second.get_mut<Transform>()->heading = std::numeric_limits<double>::quiet_NaN();
            if (mode == 1)
                second.get_mut<Propulsion>()->current_thrust_n =
                    std::numeric_limits<double>::infinity();
            if (mode == 2)
                second.get_mut<ForceAccumulator>()->fx = std::numeric_limits<double>::quiet_NaN();
            if (mode == 3) second.get_mut<Mass>()->empty_mass_kg = 1e308;
            if (mode == 4) {
                second.get_mut<ForceAccumulator>()->fy = 1e308;
                second.get_mut<Propulsion>()->current_thrust_n = 1e308;
            }
            const auto a = bits(rig.first), b = bits(second);
            CHECK_NOTHROW(rig.step());
            CHECK_THROWS_AS(force_projection::require_quiescent(rig.world), std::runtime_error);
            CHECK(bits(rig.first) == a);
            CHECK(bits(second) == b);
            CHECK_FALSE(rig.world.is_readonly());
            CHECK_FALSE(rig.world.is_deferred());
            CHECK_NOTHROW(rig.step());
            CHECK(bits(rig.first) == a);
        }
    }

    TEST_CASE(
        "invalid mass skips while uncommanded bodies retain gravity without consuming thrust") {
        Rig rig;
        rig.first.get_mut<Mass>()->empty_mass_kg = 0;
        rig.first.get_mut<Transform>()->heading = std::numeric_limits<double>::quiet_NaN();
        const auto before = bits(rig.first);
        const auto second = add_body(rig.world, 2).add<Alliance>();
        second.get_mut<PilotAction>()->active = false;
        second.get_mut<Propulsion>()->current_thrust_n = std::numeric_limits<double>::quiet_NaN();
        second.get_mut<Transform>()->pitch = std::numeric_limits<double>::infinity();
        CHECK_NOTHROW(rig.step());
        CHECK_NOTHROW(force_projection::require_quiescent(rig.world));
        CHECK(bits(rig.first) == before);
        CHECK(second.get<ForceAccumulator>()->fy == 3);
        CHECK(second.get<ForceAccumulator>()->fz == doctest::Approx(4 - 1000 * 9.80665));
    }

    TEST_CASE("native direct trace and retry transfer fence until episode reset") {
        for (bool trace : {false, true}) {
            CAPTURE(trace);
            SimulationKernel kernel;
            auto lease = kernel.acquire_world_lease();
            auto &world = lease.world();
            const auto first = add_body(world).add<SimObject>();
            const auto second = add_body(world, 2).add<SimObject>().add<Alliance>();
            world.get_mut<StableIdentityState>()->next_serial = 3;
            const auto prior = runtime::contracts::serialize_native_world_state(kernel);
            second.get_mut<Transform>()->heading = std::numeric_limits<double>::quiet_NaN();
            const auto a = bits(first), b = bits(second);
            if (trace) kernel.begin_exact_stage_trace_frame();
            CHECK_THROWS_AS((void)(trace ? kernel.run_exact_stage_trace_stage("ComputeForces")
                                         : kernel.run_exact_stage_direct("ComputeForces")),
                            std::runtime_error);
            if (trace) kernel.end_exact_stage_trace_frame();
            CHECK(bits(first) == a);
            CHECK(bits(second) == b);
            CHECK_FALSE(kernel.has_unfinished_native_pipeline());
            const auto clock = ecs_get_world_info(world.c_ptr())->world_time_total;
            CHECK_THROWS_AS(kernel.step(), std::runtime_error);
            CHECK(ecs_get_world_info(world.c_ptr())->world_time_total == clock);
            CHECK_THROWS_AS((void)runtime::contracts::serialize_native_world_state(kernel),
                            std::runtime_error);
            CHECK_THROWS_AS((void)runtime::contracts::restore_native_world_state(
                                kernel, {prior.begin(), prior.end()}),
                            std::runtime_error);
            CHECK_THROWS_AS((void)kernel.run_exact_stage_direct("ClearForces"), std::runtime_error);
            CHECK_NOTHROW(kernel.reset(42));
            CHECK_FALSE(first.is_alive());
            const auto next = add_body(world).add<SimObject>();
            CHECK_NOTHROW(kernel.step());
            CHECK(next.get<ForceAccumulator>()->fz == doctest::Approx(-1000 * 9.80665));
        }
    }

    TEST_CASE("facade quarantines projection overflow with no owner candidate publication") {
        RuntimeFacade facade(2);
        auto &runtime =
            runtime::facade::testing::RuntimeFacadeTestAccess::world_batch_runtime(facade);
        flecs::entity body;
        {
            auto lease = runtime.world_raw_quarantine(0).acquire_world_lease();
            body = add_body(lease.world()).add<SimObject>();
            body.get_mut<Mass>()->empty_mass_kg = 1e308;
            lease.world().get_mut<StableIdentityState>()->next_serial = 2;
        }
        CHECK_THROWS_AS(facade.step_batch(), std::runtime_error);
        CHECK_FALSE(runtime.batch_healthy());
        CHECK_FALSE(runtime.batch_requires_host_recreate());
        CHECK(runtime.world_healthy(1));
        CHECK(body.get<ForceAccumulator>()->fz == 0); // Earlier ClearForces is not rolled back.
        facade.reset_batch(BatchResetRequest{{42, 43}});
        CHECK(runtime.batch_healthy());
        CHECK_NOTHROW(facade.step_batch());
    }
}
