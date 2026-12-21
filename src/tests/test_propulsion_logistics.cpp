#include "components/basic/common.h"
#include "components/command/pilot_action.h"
#include "components/combat/health.h"
#include "components/physics/dynamics.h"
#include "components/physics/forces.h"
#include "components/physics/performance.h"
#include "components/systems/logistics.h"
#include "core/engine/simulation_kernel.h"
#include "systems/domains/air/propulsion_system.h"

#include <doctest/doctest.h>

#include <cmath>
#include <iostream>

namespace {
constexpr double kStep = 0.1;
constexpr double kMilThrust = 100000.0;
constexpr double kAbThrust = 150000.0;
// Existing damage law retains a 15% floor: 0.15 + 0.85 * 0.5 = 0.575.
constexpr double kHalfIntegrityScale = 0.575;
// Kernel's ideal-gas sea-level density differs slightly from the rounded
// 1.225 kg/m3 reference. Separate installed-atmosphere scaling from rating.
constexpr double kSeaLevelInstalledFactor = (101325.0 / (287.0 * 288.15)) / 1.225;

flecs::entity make_engine(flecs::world &world, double throttle) {
    PilotAction pilot{};
    pilot.active = true;
    pilot.throttle = throttle;
    return world.entity()
        .set<Transform>({})
        .set<Velocity>({})
        .set<FlightModel>({})
        .set<AeroState>({})
        .set<Propulsion>({kMilThrust, kAbThrust})
        .set<PilotAction>(pilot);
}

FuelSystem fuel_load(double internal = 20.0, double external = 10.0) {
    FuelSystem fuel{};
    fuel.internal_fuel_kg = internal;
    fuel.max_internal_fuel_kg = 100.0;
    fuel.external_fuel_kg = external;
    fuel.max_external_fuel_kg = 50.0;
    fuel.mil_power_flow_rate = 1.0;
    fuel.ab_flow_rate_multiplier = 3.0;
    return fuel;
}

flecs::entity make_base(flecs::world &world, Side side = Side::Blue, double radius = 500.0) {
    return world.entity()
        .set<Transform>({})
        .set<LogisticsNode>({radius, true})
        .set<Alliance>({side});
}

flecs::entity make_receiver(flecs::world &world, Side side = Side::Blue) {
    return world.entity()
        .set<Transform>({})
        .set<Velocity>({})
        .set<FuelSystem>(fuel_load())
        .set<Alliance>({side});
}

void run_stage(SimulationKernel &kernel, const char *name, int count = 1) {
    for (int i = 0; i < count; ++i) {
        REQUIRE(kernel.run_exact_stage_direct(name));
    }
}

void connect_base(SimulationKernel &kernel, flecs::entity receiver, flecs::entity base) {
    run_stage(kernel, "ResupplyLogic");
    const auto *state = receiver.get<ResupplyState>();
    REQUIRE(state != nullptr);
    CHECK(state->kind == ResupplyKind::BaseRefuel);
    CHECK(state->is_refueling);
    CHECK(state->partner_entity_id == base.id());
}
} // namespace

TEST_SUITE("propulsion_logistics") {
    TEST_CASE("factory compatibility aircraft with zero authored fuel capacity retain propulsion") {
        for (const char *type : {"Aircraft", "AWACS"}) {
            CAPTURE(type);
            SimulationKernel kernel;
            kernel.set_time_step(kStep);
            auto unit = kernel.spawn_unit(Side::Blue, type, 0, 0, 3000, 0, 0, 0, 0, 200, 0);
            REQUIRE(unit.is_valid());
            auto lease = kernel.acquire_world_lease();
            auto entity = lease.world().entity(unit.id());
            const auto *fuel = entity.get<FuelSystem>();
            REQUIRE(fuel != nullptr);
            CHECK(fuel->max_internal_fuel_kg == 0);
            CHECK(fuel->max_external_fuel_kg == 0);
            PilotAction pilot{};
            pilot.active = true;
            pilot.throttle = 0.8;
            entity.set<PilotAction>(pilot);
            run_stage(kernel, "ComputePropulsion", 50);
            REQUIRE(entity.get<Propulsion>() != nullptr);
            CHECK(entity.get<Propulsion>()->current_thrust_n > 0);
            // Declaring a real empty reserve must still cut off the same engine.
            entity.get_mut<FuelSystem>()->max_internal_fuel_kg = 100;
            run_stage(kernel, "ComputePropulsion");
            CHECK(entity.get<Propulsion>()->current_thrust_n == 0);
        }
    }

    TEST_CASE("ComputePropulsion scales resolved default fallback and attached engine ratings") {
        for (int mode = 0; mode < 4; ++mode) {
            CAPTURE(mode);
            SimulationKernel kernel;
            kernel.set_time_step(kStep);
            auto lease = kernel.acquire_world_lease();
            auto &world = lease.world();
            auto entity = make_engine(world, 1.0);
            EngineTuning tuning{};
            if (mode == 1) {
                // Explicit component whose ratings still fall back to Propulsion.
                entity.set<EngineTuning>(tuning);
            } else if (mode == 2) {
                tuning.mil_thrust_n = 80000.0;
                tuning.ab_thrust_n = 120000.0;
                entity.set<EngineTuning>(tuning);
            } else if (mode == 3) {
                // A partial/default baseline must not erase fallback engine ratings.
                entity.set<AircraftDamageBaseline>({});
            }
            AircraftDamageState damage{};
            damage.propulsion_integrity = 0.5;
            entity.set<AircraftDamageState>(damage);
            run_stage(kernel, "ComputePropulsion", 1200);
            const double rated_ab = mode == 2 ? tuning.ab_thrust_n : kAbThrust;
            CHECK(entity.get<Propulsion>()->current_thrust_n ==
                  doctest::Approx(rated_ab * kHalfIntegrityScale * kSeaLevelInstalledFactor)
                      .epsilon(1.0e-6));
            // Resolved damage never mutates the authored engine or fallback rating.
            CHECK(entity.get<Propulsion>()->mil_thrust_n == kMilThrust);
            if (mode == 1 || mode == 2) {
                CHECK(entity.get<EngineTuning>()->mil_thrust_n == tuning.mil_thrust_n);
            }
        }
    }

    TEST_CASE("damage owner projection is not scaled twice by fallback propulsion tuning") {
        for (int mode = 0; mode < 3; ++mode) {
            CAPTURE(mode);
            SimulationKernel kernel;
            kernel.set_time_step(kStep);
            auto lease = kernel.acquire_world_lease();
            auto &world = lease.world();
            auto entity = make_engine(world, 1.0);
            AircraftDamageBaseline baseline{};
            baseline.mil_thrust_n = kMilThrust;
            baseline.ab_thrust_n = kAbThrust;
            AircraftDamageState damage{};
            damage.propulsion_integrity = 0.5;
            entity.set<KeyEntity>({UnitType::Aircraft})
                .set<Health>({100.0, 100.0})
                .set<PlatformDamageState>({})
                .set<AircraftDamageBaseline>(baseline)
                .set<AircraftDamageState>(damage);
            EngineTuning tuning{};
            if (mode == 1) {
                entity.set<EngineTuning>(tuning);
            } else if (mode == 2) {
                tuning.mil_thrust_n = 80000.0;
                tuning.ab_thrust_n = 120000.0;
                entity.set<EngineTuning>(tuning);
            }
            // Exercise the registered damage owner, not just a manually pre-scaled DTO.
            // kStep is the fixed 0.1 s fixture step; keep the kernel's double-valued step above.
            ecs_run(world.c_ptr(), world.lookup("AircraftDamageStateUpdate").id(),
                    static_cast<ecs_ftime_t>(kStep), nullptr);
            CHECK(entity.get<Propulsion>()->mil_thrust_n ==
                  doctest::Approx(kMilThrust * kHalfIntegrityScale));
            CHECK(entity.get<Propulsion>()->ab_thrust_n ==
                  doctest::Approx(kAbThrust * kHalfIntegrityScale));
            run_stage(kernel, "ComputePropulsion", 1200);
            const double rated_ab = mode == 2 ? tuning.ab_thrust_n : kAbThrust;
            CHECK(entity.get<Propulsion>()->current_thrust_n ==
                  doctest::Approx(rated_ab * kHalfIntegrityScale * kSeaLevelInstalledFactor)
                      .epsilon(1.0e-6));
        }
    }

    TEST_CASE("ComputePropulsion settles at military and afterburner ratings without optional "
              "components") {
        for (double throttle : {0.9, 1.0}) {
            CAPTURE(throttle);
            SimulationKernel kernel;
            kernel.set_time_step(kStep);
            auto lease = kernel.acquire_world_lease();
            auto entity = make_engine(lease.world(), throttle);
            CHECK_FALSE(entity.has<EngineTuning>());
            CHECK_FALSE(entity.has<AircraftDamageState>());
            CHECK_FALSE(entity.has<FuelSystem>());
            run_stage(kernel, "ComputePropulsion", 1200);
            const auto *engine = entity.get<Propulsion>();
            REQUIRE(engine != nullptr);
            CHECK(engine->dry_thrust_state_n == doctest::Approx(kMilThrust).epsilon(1.0e-6));
            CHECK(engine->current_thrust_n ==
                  doctest::Approx((throttle == 0.9 ? kMilThrust : kAbThrust) *
                                  kSeaLevelInstalledFactor)
                      .epsilon(1.0e-6));
            CHECK(engine->afterburner_active == (throttle == 1.0));
        }
    }

    TEST_CASE("propulsion retains measured cascaded spool and thrust transient") {
        // Remove idle deadband only for this closed-form probe. Two equal discrete
        // first-order lags have y[n] = 1 - (1-g)^n * (1+n*g), not a single lag.
        EngineTuning tuning{};
        tuning.mil_thrust_n = kMilThrust;
        tuning.ab_thrust_n = kAbThrust;
        tuning.throttle_idle_bias = 0.0;
        constexpr double dt = 0.5;
        const double gain = dt / (tuning.tau_spool_up_s + dt);
        Propulsion engine{kMilThrust, kAbThrust};
        for (int n = 1; n <= 25; ++n) {
            flight_dynamics::advance_propulsion_state(engine, tuning, tuning.throttle_ab_threshold,
                                                      dt, {});
            const double expected = 1.0 - std::pow(1.0 - gain, n) * (1.0 + n * gain);
            CHECK(engine.dry_thrust_state_n / kMilThrust == doctest::Approx(expected));
            if (n == 5 || n == 25) {
                std::cout << "Cascaded propulsion at " << n * dt
                          << " s: dry/rated=" << engine.dry_thrust_state_n / kMilThrust << '\n';
            }
        }
        const double prior_thrust = engine.current_thrust_n;
        flight_dynamics::advance_propulsion_state(engine, tuning, 0.0, dt, {});
        CHECK(engine.current_thrust_n > 0.0);
        CHECK(engine.current_thrust_n < prior_thrust);
    }

    TEST_CASE("ComputePropulsion owns empty fuel cutoff and normal relight") {
        SimulationKernel kernel;
        kernel.set_time_step(kStep);
        auto lease = kernel.acquire_world_lease();
        auto entity = make_engine(lease.world(), 1.0);
        entity.set<FuelSystem>(fuel_load(0.0, 10.0));
        run_stage(kernel, "ComputePropulsion", 1200);
        CHECK(entity.get<Propulsion>()->current_thrust_n > 100000.0);
        CHECK(entity.get<Propulsion>()->afterburner_active);

        entity.set<FuelSystem>(fuel_load(0.0, 0.0));
        run_stage(kernel, "ComputePropulsion");
        const auto *engine = entity.get<Propulsion>();
        CHECK(engine->current_thrust_n == 0.0);
        CHECK(engine->dry_thrust_state_n == 0.0);
        CHECK(engine->ab_state == 0.0);
        CHECK_FALSE(engine->afterburner_active);
        CHECK(engine->current_tsfc == 0.0);
        CHECK(engine->throttle_state > 0.0); // spool rundown remains distinct from combustion
        CHECK(entity.get<PilotAction>()->throttle == 1.0);
        entity.set<Mass>({1000.0, 0.0, 0.0}).set<ForceAccumulator>({});
        run_stage(kernel, "ClearForces");
        run_stage(kernel, "ComputeForces");
        CHECK(entity.get<ForceAccumulator>()->fx == 0.0);
        CHECK(entity.get<ForceAccumulator>()->fy == 0.0);
        CHECK(entity.get<ForceAccumulator>()->fz == doctest::Approx(-1000.0 * 9.80665));
        run_stage(kernel, "FuelConsumption", 2);
        CHECK(entity.get<FuelSystem>()->current_flow_rate == 0.0);
        CHECK_FALSE(entity.get<FuelSystem>()->afterburner_active);
        CHECK(entity.get<FuelSystem>()->internal_fuel_kg == 0.0);
        CHECK(entity.get<FuelSystem>()->external_fuel_kg == 0.0);

        entity.set<FuelSystem>(fuel_load(10.0, 0.0));
        run_stage(kernel, "ComputePropulsion");
        CHECK(entity.get<Propulsion>()->current_thrust_n > 0.0);
        CHECK(entity.get<Propulsion>()->current_thrust_n < kMilThrust);
    }

    TEST_CASE(
        "fuel consumption drains external first then cuts combustion on next propulsion tick") {
        SimulationKernel kernel;
        kernel.set_time_step(kStep);
        auto lease = kernel.acquire_world_lease();
        auto entity = make_engine(lease.world(), 1.0);
        run_stage(kernel, "ComputePropulsion", 1200);
        entity.set<FuelSystem>(fuel_load(1.0, 10.0));
        run_stage(kernel, "FuelConsumption");
        CHECK(entity.get<FuelSystem>()->external_fuel_kg < 10.0);
        CHECK(entity.get<FuelSystem>()->internal_fuel_kg == 1.0);
        entity.set<FuelSystem>(fuel_load(0.01, 0.01));
        run_stage(kernel, "FuelConsumption");
        CHECK(entity.get<FuelSystem>()->external_fuel_kg == 0.0);
        CHECK(entity.get<FuelSystem>()->internal_fuel_kg == 0.0);
        run_stage(kernel, "ComputePropulsion");
        CHECK(entity.get<Propulsion>()->current_thrust_n == 0.0);
        CHECK_FALSE(entity.get<Propulsion>()->afterburner_active);
    }

    TEST_CASE("BaseRefuel completes once and remains inactive while parked until departure") {
        SimulationKernel kernel;
        kernel.set_time_step(kStep);
        auto lease = kernel.acquire_world_lease();
        auto base = make_base(lease.world());
        auto receiver = make_receiver(lease.world());
        connect_base(kernel, receiver, base);
        run_stage(kernel, "ResupplyLogic");
        CHECK(receiver.get<FuelSystem>()->internal_fuel_kg == 100.0);
        CHECK(receiver.get<FuelSystem>()->external_fuel_kg == 50.0);
        CHECK(receiver.get<ResupplyState>()->time_remaining_s == doctest::Approx(29.9));
        receiver.get_mut<ResupplyState>()->time_remaining_s = kStep / 2.0;
        run_stage(kernel, "ResupplyLogic");
        CHECK_FALSE(receiver.get<ResupplyState>()->is_refueling);
        CHECK_FALSE(receiver.get<ResupplyState>()->is_rearming);
        CHECK(receiver.get<ResupplyState>()->time_remaining_s == 0.0);
        receiver.set<FuelSystem>(fuel_load());
        run_stage(kernel, "ResupplyLogic", 4);
        CHECK(receiver.get<FuelSystem>()->internal_fuel_kg == 20.0);
        CHECK(receiver.get<FuelSystem>()->external_fuel_kg == 10.0);
        CHECK_FALSE(receiver.get<ResupplyState>()->is_refueling);
        receiver.set<Velocity>({20.0, 0.0, 0.0});
        run_stage(kernel, "ResupplyLogic", 3);
        CHECK_FALSE(receiver.has<ResupplyState>());
        CHECK(receiver.get<FuelSystem>()->internal_fuel_kg == 20.0);
        receiver.set<Velocity>({});
        connect_base(kernel, receiver, base);
    }

    TEST_CASE("BaseRefuel never transfers through inactive expired or underway states") {
        for (int mode = 0; mode < 3; ++mode) {
            CAPTURE(mode);
            SimulationKernel kernel;
            kernel.set_time_step(kStep);
            auto lease = kernel.acquire_world_lease();
            auto base = make_base(lease.world());
            auto receiver = make_receiver(lease.world());
            ResupplyState state{mode == 1 ? 0.0 : 12.0,
                                mode != 0,
                                true,
                                mode == 2 ? ResupplyKind::NavalUnderway : ResupplyKind::BaseRefuel,
                                base.id(),
                                NavalResupplyStage::Transferring};
            receiver.set<ResupplyState>(state);
            run_stage(kernel, "ResupplyLogic", 3);
            CHECK(receiver.get<FuelSystem>()->internal_fuel_kg == 20.0);
            CHECK(receiver.get<FuelSystem>()->external_fuel_kg == 10.0);
            REQUIRE(receiver.has<ResupplyState>());
            if (mode == 2) {
                const auto *after = receiver.get<ResupplyState>();
                CHECK(after->kind == state.kind);
                CHECK(after->time_remaining_s == state.time_remaining_s);
                CHECK(after->is_refueling == state.is_refueling);
                CHECK(after->is_rearming == state.is_rearming);
                CHECK(after->partner_entity_id == state.partner_entity_id);
                CHECK(after->naval_stage == state.naval_stage);
            } else {
                CHECK_FALSE(receiver.get<ResupplyState>()->is_refueling);
            }
        }
    }

    TEST_CASE("BaseRefuel admission requires explicit matching side and local 3D connection") {
        for (int mode = 0; mode < 9; ++mode) {
            CAPTURE(mode);
            SimulationKernel kernel;
            kernel.set_time_step(kStep);
            auto lease = kernel.acquire_world_lease();
            auto base = make_base(lease.world());
            auto receiver = make_receiver(lease.world());
            switch (mode) {
            case 0:
                base.set<Alliance>({Side::Red});
                break;
            case 1:
                base.set<Alliance>({Side::Neutral});
                break;
            case 2:
                base.remove<Alliance>();
                break;
            case 3:
                receiver.remove<Alliance>();
                break;
            case 4:
                base.set<Alliance>({Side::Unknown});
                receiver.set<Alliance>({Side::Unknown});
                break;
            case 5:
                receiver.set<Transform>({0.0, 0.0, 20.0});
                break;
            case 6:
                base.set<LogisticsNode>({10.0, true});
                receiver.set<Transform>({8.0, 0.0, 8.0}); // inside 2D, outside 3D radius
                break;
            case 7:
                receiver.set<Velocity>({5.0, 0.0, 0.0});
                break;
            case 8:
                receiver.set<Transform>({501.0, 0.0, 0.0});
                break;
            }
            run_stage(kernel, "ResupplyLogic", 3);
            CHECK_FALSE(receiver.has<ResupplyState>());
            CHECK(receiver.get<FuelSystem>()->internal_fuel_kg == 20.0);
        }
        // Matching Neutral is explicit affiliation, not service granted to Blue/Red.
        SimulationKernel kernel;
        auto lease = kernel.acquire_world_lease();
        auto base = make_base(lease.world(), Side::Neutral);
        auto receiver = make_receiver(lease.world(), Side::Neutral);
        receiver.set<Transform>({0.0, 0.0, 9.0});
        connect_base(kernel, receiver, base);
    }

    TEST_CASE(
        "active BaseRefuel validates provider liveness affiliation and geometry before top-up") {
        for (int mode = 0; mode < 9; ++mode) {
            CAPTURE(mode);
            SimulationKernel kernel;
            kernel.set_time_step(kStep);
            auto lease = kernel.acquire_world_lease();
            auto &world = lease.world();
            auto base = make_base(world);
            auto receiver = make_receiver(world);
            connect_base(kernel, receiver, base);
            switch (mode) {
            case 0:
                base.destruct();
                break;
            case 1:
                base.set<Alliance>({Side::Red});
                break;
            case 2:
                base.remove<LogisticsNode>();
                break;
            case 3:
                base.remove<Transform>();
                break;
            case 4:
                base.set<Transform>({1000.0, 0.0, 0.0});
                break;
            case 5:
                receiver.set<Transform>({0.0, 0.0, 20.0});
                break;
            case 6:
                receiver.set<Alliance>({Side::Red});
                break;
            case 7:
                receiver.set<Velocity>({11.0, 0.0, 0.0});
                break;
            case 8:
                base.set<LogisticsNode>({0.0, true});
                break;
            }
            run_stage(kernel, "ResupplyLogic", 3);
            CHECK_FALSE(receiver.has<ResupplyState>());
            CHECK(receiver.get<FuelSystem>()->internal_fuel_kg == 20.0);
            CHECK(receiver.get<FuelSystem>()->external_fuel_kg == 10.0);
        }
    }
    TEST_CASE("base owner preserves naval idle admission before and after underway completion") {
        SimulationKernel kernel;
        auto lease = kernel.acquire_world_lease();
        auto &world = lease.world();
        NavalStores receiver_stores{};
        receiver_stores.fuel_units_max = 100;
        receiver_stores.can_receive_underway = true;
        auto receiver =
            make_receiver(world).set<NavalStores>(receiver_stores).set<ResupplyState>({});
        NavalStores provider_stores{};
        provider_stores.fuel_units_current = provider_stores.fuel_units_max = 1000;
        provider_stores.can_provide_underway = true;
        LogisticsNode node{};
        node.underway_replenishment_enabled = true;
        node.underway_min_separation_m = 10;
        node.underway_max_separation_m = 100;
        node.underway_max_relative_speed_mps = 5;
        node.transfer_rate_fuel_units_per_s = 10;
        auto provider = world.entity()
                            .set<Transform>({50, 0, 0})
                            .set<Velocity>({})
                            .set<LogisticsNode>(node)
                            .set<NavalStores>(provider_stores)
                            .set<Alliance>({Side::Blue});
        run_stage(kernel, "ResupplyLogic");
        REQUIRE(receiver.has<ResupplyState>());
        CHECK(receiver.get<FuelSystem>()->internal_fuel_kg == 20);
        run_stage(kernel, "NavalUnderwayResupply");
        REQUIRE(receiver.get<ResupplyState>() != nullptr);
        CHECK(receiver.get<ResupplyState>()->partner_entity_id == provider.id());
        CHECK(receiver.get<ResupplyState>()->kind == ResupplyKind::NavalUnderway);
        receiver_stores.fuel_units_current = 100;
        receiver.set<NavalStores>(receiver_stores);
        run_stage(kernel, "NavalUnderwayResupply");
        REQUIRE(receiver.get<ResupplyState>() != nullptr);
        CHECK(receiver.get<ResupplyState>()->partner_entity_id == 0);
        CHECK(receiver.get<ResupplyState>()->kind == ResupplyKind::BaseRefuel);
        run_stage(kernel, "ResupplyLogic");
        REQUIRE(receiver.has<ResupplyState>());
        receiver_stores.fuel_units_current = 0;
        receiver.set<NavalStores>(receiver_stores);
        run_stage(kernel, "NavalUnderwayResupply");
        CHECK(receiver.get<ResupplyState>()->partner_entity_id == provider.id());
        CHECK(receiver.get<ResupplyState>()->kind == ResupplyKind::NavalUnderway);
    }

    TEST_CASE("propulsion transient matches closed-form targets across supported timesteps and "
              "optional thrust lag calibration") {
        EngineTuning default_tuning = flight_dynamics::default_engine_tuning();
        default_tuning.mil_thrust_n = kMilThrust;
        default_tuning.ab_thrust_n = kAbThrust;
        const flight_dynamics::PropulsionTransientResponseTargets targets{};

        // Compare deterministic traces across supported timesteps (0.05..0.5 s)
        // for both idle-to-MIL and MIL-to-AB throttle steps.
        double min_mil_t90 = 1.0e9;
        double max_mil_t90 = 0.0;
        for (const double dt : {0.05, 0.1, 0.2, 0.5}) {
            CAPTURE(dt);
            const auto mil = flight_dynamics::measure_propulsion_step_transient(
                default_tuning, 0.0, default_tuning.throttle_ab_threshold, dt, 40.0, false);
            CHECK(mil.time_to_10_pct_s > 0.0);
            CHECK(mil.time_to_90_pct_s > mil.time_to_10_pct_s);
            CHECK(mil.rise_time_10_90_s <= targets.mil_rise_time_10_90_max_s);
            CHECK(mil.time_to_90_pct_s <= targets.mil_time_to_90_pct_max_s);
            CHECK(mil.settling_time_95_s > 0.0);
            CHECK(mil.settling_time_95_s <= targets.mil_settling_95_max_s);
            CHECK(mil.max_overshoot_fraction <= targets.max_overshoot_fraction);
            CHECK(mil.steady_state_error_fraction <= targets.max_steady_state_error_fraction);
            min_mil_t90 = std::min(min_mil_t90, mil.time_to_90_pct_s);
            max_mil_t90 = std::max(max_mil_t90, mil.time_to_90_pct_s);

            const auto ab = flight_dynamics::measure_propulsion_step_transient(
                default_tuning, default_tuning.throttle_ab_threshold, 1.0, dt, 25.0, true);
            CHECK(ab.time_to_90_pct_s > 0.0);
            CHECK(ab.time_to_90_pct_s <= targets.ab_time_to_90_pct_max_s);
            CHECK(ab.settling_time_95_s > 0.0);
            CHECK(ab.settling_time_95_s <= targets.ab_settling_95_max_s);
            CHECK(ab.max_overshoot_fraction <= targets.max_overshoot_fraction);
            CHECK(ab.steady_state_error_fraction <= targets.max_steady_state_error_fraction);
        }
        // Timestep sensitivity across 10x dt sweep remains bounded.
        const double mil_dt_rel_spread = (max_mil_t90 - min_mil_t90) / max_mil_t90;
        CHECK(mil_dt_rel_spread <= targets.max_dt_sensitivity_fraction);

        // Verify continuous vs discrete closed-form convergence at fine dt.
        EngineTuning no_deadband = default_tuning;
        no_deadband.throttle_idle_bias = 0.0;
        const double fine_dt = 0.01;
        const double probe_t = 5.0;
        const int probe_n = static_cast<int>(std::llround(probe_t / fine_dt));
        const double continuous_val = flight_dynamics::closed_form_two_stage_step_response(
            probe_t, no_deadband.tau_spool_up_s, no_deadband.tau_spool_up_s);
        const double discrete_val = flight_dynamics::closed_form_discrete_cascaded_step_response(
            probe_n, fine_dt, no_deadband.tau_spool_up_s);
        CHECK(discrete_val == doctest::Approx(continuous_val).epsilon(0.01));

        // Explicit single-stage (tau_thrust_lag_s = 0.0) and fast combustion lag
        // (tau_thrust_lag_s = 0.3) accelerate MIL response while preserving steady-state rating.
        EngineTuning single_stage = default_tuning;
        single_stage.tau_thrust_lag_s = 0.0;
        EngineTuning fast_combustor = default_tuning;
        fast_combustor.tau_thrust_lag_s = 0.3;
        const auto m_cascaded = flight_dynamics::measure_propulsion_step_transient(
            default_tuning, 0.0, default_tuning.throttle_ab_threshold, 0.05, 40.0, false);
        const auto m_single = flight_dynamics::measure_propulsion_step_transient(
            single_stage, 0.0, single_stage.throttle_ab_threshold, 0.05, 40.0, false);
        const auto m_fast = flight_dynamics::measure_propulsion_step_transient(
            fast_combustor, 0.0, fast_combustor.throttle_ab_threshold, 0.05, 40.0, false);
        CHECK(m_single.time_to_90_pct_s < m_fast.time_to_90_pct_s);
        CHECK(m_fast.time_to_90_pct_s < m_cascaded.time_to_90_pct_s);
        CHECK(m_single.steady_state_error_fraction <= targets.max_steady_state_error_fraction);
        CHECK(m_fast.steady_state_error_fraction <= targets.max_steady_state_error_fraction);
    }
} // TEST_SUITE
