#include <doctest/doctest.h>

#include "components/physics/dynamics.h"
#include "components/physics/forces.h"
#include "components/physics/performance.h"
#include "components/domains/air/platform/flight_dynamics_tuning.h"
#include "components/physics/control_law.h"
#include "components/physics/control_surface.h"
#include "components/physics/instruments.h"
#include "components/physics/physics_input_policy.h"
#include "components/systems/logistics.h"
#include "components/systems/sensor.h"
#include "core/engine/simulation_kernel.h"
#include "models/physics/aerodynamics_common.h"
#include "models/weapons/missile_guidance_math.h"
#include "components/combat/common/missile_guidance_mechanism_profile.h"
#include "components/combat/common/missile_guidance_types.h"
#include "systems/domains/air/aerodynamics_system.h"

#include <limits>

namespace {
AeroState additive_aero_probe(const AeroTuning *tuning, double flaps, double speedbrake,
                              double gear_extension, double drag_index, bool pilot_active = true) {
    SimulationKernel kernel;
    auto lease = kernel.acquire_world_lease();
    auto &world = lease.world();
    AeroState input{};
    input.dynamic_pressure = 10000.0;
    MassProperties props{};
    props.reference_area_m2 = 28.0;
    props.current_drag_index = drag_index;
    PilotAction pilot{};
    pilot.active = pilot_active;
    pilot.flaps = static_cast<float>(flaps);
    pilot.speedbrake = static_cast<float>(speedbrake);
    LandingGear gear{};
    gear.extension_state = gear_extension;
    auto body = world.entity()
                    .set<ForceAccumulator>({})
                    .set<AeroState>(input)
                    .set<MassProperties>(props)
                    .set<Velocity>({0.0, 200.0, 0.0})
                    .set<Transform>({0.0, 0.0, 5000.0, 0.0, 0.0, 0.0})
                    .set<PilotAction>(pilot)
                    .set<LandingGear>(gear);
    if (tuning) body.set<AeroTuning>(*tuning);
    REQUIRE(kernel.run_exact_stage_direct("ComputeAerodynamics"));
    return *body.get<AeroState>();
}
} // namespace

namespace {

ForceAccumulator run_rate_damping_probe(double velocity_x_mps, double wind_speed_mps,
                                        double wind_from_deg) {
    SimulationKernel kernel;
    kernel.set_wind(wind_speed_mps, wind_from_deg);
    auto lease = kernel.acquire_world_lease();
    auto &world = lease.world();

    AeroState aero{};
    aero.dynamic_pressure = 20000.0;
    aero.angle_of_attack = 0.0;
    aero.sideslip_angle = 0.0;
    aero.mach_number = 0.3;

    MassProperties props{};
    props.reference_area_m2 = 30.0;
    props.wing_span_m = 10.0;
    props.chord_m = 3.0;

    auto body = world.entity()
                    .set<ForceAccumulator>({})
                    .set<AeroState>(aero)
                    .set<MassProperties>(props)
                    .set<Velocity>({velocity_x_mps, 0.0, 0.0})
                    .set<Transform>({0.0, 0.0, 5000.0, 0.0, 0.0, 0.0})
                    .set<AngularVelocity>({0.05, 0.04, 0.03});

    REQUIRE(kernel.run_exact_stage_direct("ComputeAerodynamics"));
    const ForceAccumulator *forces = body.get<ForceAccumulator>();
    REQUIRE(forces != nullptr);
    return *forces;
}

} // namespace

TEST_SUITE("aero_physics_common") {

    TEST_CASE("additive aero defaults preserve the legacy coefficient increments") {
        const auto clean = additive_aero_probe(nullptr, 0.0, 0.0, 0.0, 0.0);
        CHECK(clean.lift_coefficient == doctest::Approx(0.0));
        CHECK(clean.drag_coefficient == doctest::Approx(0.02));
        const auto configured = additive_aero_probe(nullptr, 0.5, 0.25, 0.5, 10.0);
        CHECK(configured.lift_coefficient == doctest::Approx(0.175));
        // Profile increments plus the unchanged induced drag polar.
        CHECK(configured.drag_coefficient == doctest::Approx(0.0830625));
    }

    TEST_CASE("additive aero tuning can alter and zero each effect") {
        AeroTuning tuning = flight_dynamics::default_aero_tuning();
        tuning.induced_drag_k = 0.0; // isolate additive drag from flap-induced drag
        tuning.flap_lift_coefficient_per_full_deflection = 0.6;
        tuning.stores_drag_coefficient_per_drag_index = 0.003;
        tuning.landing_gear_drag_coefficient_per_extension = 0.1;
        tuning.speedbrake_drag_coefficient_per_full_extension = 0.2;
        tuning.flaps_drag_coefficient_per_full_deflection = 0.04;
        const auto configured = additive_aero_probe(&tuning, 0.5, 0.25, 0.5, 10.0);
        CHECK(configured.lift_coefficient == doctest::Approx(0.3));
        CHECK(configured.drag_coefficient == doctest::Approx(0.17));
        const auto inactive = additive_aero_probe(&tuning, 0.5, 0.25, 0.0, 0.0, false);
        CHECK(inactive.lift_coefficient == doctest::Approx(0.0));
        CHECK(inactive.drag_coefficient == doctest::Approx(0.02));
        tuning.flap_lift_coefficient_per_full_deflection = 0.0;
        tuning.stores_drag_coefficient_per_drag_index = 0.0;
        tuning.landing_gear_drag_coefficient_per_extension = 0.0;
        tuning.speedbrake_drag_coefficient_per_full_extension = 0.0;
        tuning.flaps_drag_coefficient_per_full_deflection = 0.0;
        const auto disabled = additive_aero_probe(&tuning, 1.0, 1.0, 1.0, 10.0);
        CHECK(disabled.lift_coefficient == doctest::Approx(0.0));
        CHECK(disabled.drag_coefficient == doctest::Approx(0.02));

        // Activate each term independently so swapped or duplicated terms fail.
        for (int term = 0; term < 5; ++term) {
            AeroTuning single = tuning;
            if (term == 0) single.flap_lift_coefficient_per_full_deflection = 0.6;
            if (term == 1) single.stores_drag_coefficient_per_drag_index = 0.003;
            if (term == 2) single.landing_gear_drag_coefficient_per_extension = 0.1;
            if (term == 3) single.speedbrake_drag_coefficient_per_full_extension = 0.2;
            if (term == 4) single.flaps_drag_coefficient_per_full_deflection = 0.04;
            const auto result = additive_aero_probe(&single, 0.5, 0.25, 0.5, 10.0);
            const double expected_drag[] = {0.02, 0.05, 0.07, 0.07, 0.04};
            CAPTURE(term);
            CHECK(result.lift_coefficient == doctest::Approx(term == 0 ? 0.3 : 0.0));
            CHECK(result.drag_coefficient == doctest::Approx(expected_drag[term]));
        }
    }

    TEST_CASE("physics input policy preserves valid small values and rejects invalid ones") {
        CHECK(physics_runtime::valid_mass(0.25));
        CHECK(physics_runtime::valid_reference_area(0.25));
        CHECK_FALSE(physics_runtime::valid_mass(0.0));
        CHECK_FALSE(physics_runtime::valid_mass(-1.0));
        CHECK_FALSE(physics_runtime::valid_mass(std::numeric_limits<double>::quiet_NaN()));
        CHECK_FALSE(physics_runtime::valid_reference_area(0.0));
        CHECK(physics_runtime::resolve_integrator_dt(0.001) == doctest::Approx(0.001));
        CHECK(physics_runtime::resolve_integrator_dt(0.0) == doctest::Approx(0.05));
        CHECK(physics_runtime::resolve_integrator_dt(std::numeric_limits<double>::infinity()) ==
              doctest::Approx(0.05));
    }

    TEST_CASE("lookup_1d_or keeps aircraft-style fallback semantics") {
        CHECK(aero_physics::lookup_1d_or({}, {}, 0.5, 42.0) == doctest::Approx(42.0));

        const std::vector<double> breakpoints{0.0, 1.0, 2.0};
        const std::vector<double> values{10.0, 20.0, 30.0};
        CHECK(aero_physics::lookup_1d_or(breakpoints, values, -1.0, 42.0) == doctest::Approx(10.0));
        CHECK(aero_physics::lookup_1d_or(breakpoints, values, 1.5, 42.0) == doctest::Approx(25.0));
        CHECK(aero_physics::lookup_1d_or(breakpoints, values, 3.0, 42.0) == doctest::Approx(30.0));
    }

    TEST_CASE("positive strict lookup validates missile Mach tables") {
        const aero_physics::LookupTableValidation strict =
            aero_physics::positive_strict_lookup_validation();

        const std::vector<double> breakpoints{0.0, 1.0, 2.0};
        const std::vector<double> values{0.2, 0.6, 0.4};
        REQUIRE(aero_physics::lookup_1d_optional(breakpoints, values, 0.5, strict).has_value());
        CHECK(*aero_physics::lookup_1d_optional(breakpoints, values, 0.5, strict) ==
              doctest::Approx(0.4));

        CHECK_FALSE(
            aero_physics::lookup_1d_optional({0.0, 0.8, 0.8}, values, 0.5, strict).has_value());
        CHECK_FALSE(aero_physics::lookup_1d_optional(breakpoints, {0.2, -0.1, 0.4}, 0.5, strict)
                        .has_value());
    }

    TEST_CASE("air-relative flow shares atmosphere, Mach, and qbar calculation") {
        Transform transform{0.0, 0.0, 0.0, 0.0, 0.0, 0.0};
        Velocity velocity{340.29, 0.0, 0.0};

        const aero_physics::AirRelativeFlow flow =
            aero_physics::compute_air_relative_flow(transform, velocity, nullptr);

        CHECK(flow.atmosphere.air_density ==
              doctest::Approx(aero_physics::kSeaLevelDensityKgM3).epsilon(0.001));
        CHECK(flow.dynamic_pressure_pa ==
              doctest::Approx(0.5 * flow.atmosphere.air_density * 340.29 * 340.29));
        CHECK(flow.mach == doctest::Approx(1.0).epsilon(0.001));
    }

} // TEST_SUITE("aero_physics_common")

TEST_CASE("aerodynamic rate damping is invariant under uniform wind translation") {
    // Wind from west at 50 m/s produces a +X world-frame wind.  Both cases have
    // the same 100 m/s air-relative flow but different ground speeds.
    const ForceAccumulator still_air = run_rate_damping_probe(100.0, 0.0, 0.0);
    const ForceAccumulator translated = run_rate_damping_probe(150.0, 50.0, 270.0);

    CHECK(translated.torque_roll == doctest::Approx(still_air.torque_roll).epsilon(1.0e-12));
    CHECK(translated.torque_pitch == doctest::Approx(still_air.torque_pitch).epsilon(1.0e-12));
    CHECK(translated.torque_yaw == doctest::Approx(still_air.torque_yaw).epsilon(1.0e-12));
}

TEST_SUITE("flight_control_recovery") {
    TEST_CASE("AoA protection is signed and preserves recovery demands") {
        for (bool g_command : {false, true}) {
            for (double alpha : {-22.0, -14.0, 14.0, 22.0}) {
                for (double demand : {-0.5, 0.5}) {
                    CAPTURE(g_command);
                    CAPTURE(alpha);
                    CAPTURE(demand);
                    SimulationKernel kernel;
                    auto lease = kernel.acquire_world_lease();
                    auto &world = lease.world();
                    PilotAction pilot{};
                    pilot.active = true;
                    pilot.stick_pitch = demand;
                    AeroState aero{};
                    aero.angle_of_attack = alpha;
                    AeroTuning tuning = flight_dynamics::default_aero_tuning();
                    tuning.fbw_g_command_enabled = g_command;
                    ControlLawState law{};
                    law.stick_pitch_filt = demand;
                    InstrumentState instrument{};
                    instrument.g_load_normal = tuning.fbw_g_command_neutral;
                    auto body = world.entity()
                                    .set<Velocity>({0.0, 200.0, 0.0})
                                    .set<Transform>({0.0, 0.0, 5000.0, 0.0, 0.0, 0.0})
                                    .set<FlightModel>({})
                                    .set<MissionCommandControlState>({})
                                    .set<ForceAccumulator>({})
                                    .set<AngularVelocity>({})
                                    .set<AeroState>(aero)
                                    .set<AeroTuning>(tuning)
                                    .set<InstrumentState>(instrument)
                                    .set<ControlLawState>(law)
                                    .set<PilotAction>(pilot);
                    REQUIRE(kernel.run_exact_stage_direct("FlightControl"));
                    const auto &result = *body.get<ControlLawState>();
                    const double raw_q = g_command ? result.dbg_q_cmd : demand * 0.8;
                    double expected = raw_q;
                    if (alpha * raw_q > 0.0) {
                        expected *= 1.0 - std::clamp((std::abs(alpha) - 10.0) / 8.0, 0.0, 1.0);
                    }
                    if (alpha > 18.0) expected = std::min(expected, -0.15);
                    if (alpha < -18.0) expected = std::max(expected, 0.15);
                    CHECK(result.dbg_q_cmd_final == doctest::Approx(expected));
                    CHECK(body.get<ControlSurfaceState>()->elevator_cmd ==
                          doctest::Approx(std::clamp(
                              tuning.fbw_elevator_cmd_per_rate_err * expected, -1.0, 1.0)));
                }
            }
        }
    }

    TEST_CASE("manual takeover persists through neutral and releases to command owners") {
        SimulationKernel kernel;
        auto lease = kernel.acquire_world_lease();
        auto &world = lease.world();
        MissionCommand mission{};
        mission.active = true;
        mission.cmd_heading_deg = 90.0;
        mission.cmd_altitude_m = 6000.0;
        PilotAction pilot{};
        pilot.active = true;
        pilot.jammer_transmit = true;
        pilot.jammer_mode = 0;
        AeroState aero{};
        aero.sideslip_angle = 5.0;
        auto body = world.entity()
                        .set<Velocity>({0.0, 200.0, 0.0})
                        .set<Transform>({0.0, 0.0, 5000.0, 0.0, 0.0, 0.0})
                        .set<FlightModel>({})
                        .set<MissionCommandControlState>({})
                        .set<MissionCommand>(mission)
                        .set<ForceAccumulator>({})
                        .set<AngularVelocity>({})
                        .set<AeroState>(aero)
                        .set<PilotAction>(pilot);
        // An initial EW-only / near-neutral action must not steal mission control.
        for (double roll : {0.0, 0.01}) {
            pilot.stick_roll = roll;
            body.set<PilotAction>(pilot).set<ControlLawState>({});
            REQUIRE(kernel.run_exact_stage_direct("FlightControl"));
            CHECK(body.get<ControlLawState>()->stick_roll_filt < 0.0);
        }
        pilot.stick_roll = 0.6;
        body.set<PilotAction>(pilot).set<ControlLawState>({});
        REQUIRE(kernel.run_exact_stage_direct("FlightControl"));
        CHECK(body.get<ControlLawState>()->stick_roll_filt > 0.0);
        for (double roll : {0.01, 0.0}) {
            pilot.stick_roll = roll;
            body.set<PilotAction>(pilot);
            const double before = body.get<ControlLawState>()->stick_roll_filt;
            REQUIRE(kernel.run_exact_stage_direct("FlightControl"));
            CHECK(body.get<ControlLawState>()->stick_roll_filt >= 0.0);
            CHECK(body.get<ControlLawState>()->stick_roll_filt < before);
        }
        // Wait for filtering to settle: neutral remains a manual beta-correcting
        // surface command, not the opposite-sign mission yaw/ARI path.
        for (int step = 0; step < 160; ++step) {
            REQUIRE(kernel.run_exact_stage_direct("FlightControl"));
        }
        CHECK(std::abs(body.get<ControlLawState>()->stick_roll_filt) < 1e-8);
        CHECK(body.get<ControlSurfaceState>()->rudder_cmd > 0.0);
        pilot.active = false;
        body.set<PilotAction>(pilot);
        REQUIRE(kernel.run_exact_stage_direct("FlightControl"));
        CHECK(body.get<ControlLawState>()->stick_roll_filt < 0.0);
        // Reactivating an EW-only action starts under mission ownership again.
        pilot.active = true;
        body.set<PilotAction>(pilot).set<ControlLawState>({});
        REQUIRE(kernel.run_exact_stage_direct("FlightControl"));
        CHECK(body.get<ControlLawState>()->stick_roll_filt < 0.0);
        // Removal also relinquishes manual ownership to lagged command state.
        pilot.stick_roll = 0.6;
        body.set<PilotAction>(pilot);
        REQUIRE(kernel.run_exact_stage_direct("FlightControl"));
        body.remove<PilotAction>().remove<MissionCommand>();
        body.set<MissionCommandControlState>(
            make_mission_command_control_state(90.0, 200.0, 5000.0));
        REQUIRE(kernel.run_exact_stage_direct("FlightControl"));
        CHECK(body.get<ControlLawState>()->stick_roll_filt < 0.0);
        // With no mission/lagged owner, an active neutral pilot is manual.
        pilot.stick_roll = 0.0;
        body.set<MissionCommandControlState>({}).set<ControlLawState>({}).set<PilotAction>(pilot);
        REQUIRE(kernel.run_exact_stage_direct("FlightControl"));
        CHECK(body.get<ControlLawState>()->manual_control_active);
        CHECK(body.get<ControlSurfaceState>()->rudder_cmd > 0.0);
    }
}

TEST_SUITE("missile_guidance_cadence") {

    TEST_CASE("guidance delay does not pause propulsion drag fuel or velocity dynamics") {
        SimulationKernel kernel;
        kernel.reset(42);
        kernel.set_time_step(0.05);
        auto world_lease = kernel.acquire_world_lease();
        auto &world = world_lease.world();

        auto target = world.entity()
                          .set<Transform>({12000.0, 0.0, 3000.0, 180.0, 0.0, 0.0})
                          .set<Velocity>({-200.0, 0.0, 0.0})
                          .set<Alliance>({Side::Red});

        Missile missile{};
        missile.target_id = target.id();
        missile.max_speed = 900.0;
        missile.turn_rate = 35.0;
        missile.seeker_fov_deg = 180.0;
        missile.seeker_lock_range = 100000.0;
        missile.guidance_delay_s = 1.0;
        missile.guidance_update_period_s = 0.2;
        missile.last_guidance_time = -1.0;
        missile.launch_time = 0.0;
        missile.max_flight_time_s = 20.0;
        missile.nav_gain = 3.0;
        missile.active = true;

        auto entity = world.entity()
                          .set<Transform>({0.0, 0.0, 3000.0, 0.0, 0.0, 0.0})
                          .set<Velocity>({250.0, 0.0, 0.0})
                          .set<Alliance>({Side::Blue})
                          .set<Missile>(missile)
                          .set<Mass>({60.0, 20.0, 0.0})
                          .set<MassProperties>({60.0, 80.0, 0.0, 0.0, 0.02});

        kernel.step();

        const Velocity *velocity = entity.get<Velocity>();
        const Missile *runtime = entity.get<Missile>();
        const Mass *mass = entity.get<Mass>();
        REQUIRE(velocity != nullptr);
        REQUIRE(runtime != nullptr);
        REQUIRE(mass != nullptr);
        CHECK(runtime->last_guidance_time == doctest::Approx(-1.0));
        CHECK(mass->fuel_mass_kg < 20.0);
        CHECK(velocity->vx > 250.0);
    }

    TEST_CASE("held guidance command drives autopilot and propulsion between updates") {
        SimulationKernel kernel;
        kernel.reset(42);
        kernel.set_time_step(0.05);
        auto world_lease = kernel.acquire_world_lease();
        auto &world = world_lease.world();

        auto target = world.entity()
                          .set<Transform>({12000.0, 0.0, 3000.0, 180.0, 0.0, 0.0})
                          .set<Velocity>({-200.0, 0.0, 0.0})
                          .set<Alliance>({Side::Red});

        Missile missile{};
        missile.target_id = target.id();
        missile.max_speed = 900.0;
        missile.turn_rate = 35.0;
        missile.seeker_fov_deg = 180.0;
        missile.seeker_lock_range = 100000.0;
        missile.guidance_delay_s = 0.0;
        missile.guidance_update_period_s = 0.5;
        missile.last_guidance_time = -1.0;
        missile.launch_time = 0.001;
        missile.max_flight_time_s = 20.0;
        missile.nav_gain = 3.0;
        missile.active = true;

        Detection track{};
        track.target_id = target.id();
        track.range = 12000.0;
        track.bearing = 20.0;
        track.elevation = 0.0;
        track.closing_speed = 400.0;
        track.signal_strength = 1.0;
        track.local_sensor_hit = true;

        auto entity = world.entity()
                          .set<Transform>({0.0, 0.0, 3000.0, 0.0, 0.0, 0.0})
                          .set<Velocity>({250.0, 0.0, 0.0})
                          .set<Alliance>({Side::Blue})
                          .set<Missile>(missile)
                          .set<ContactList>({{track}})
                          .set<Mass>({60.0, 20.0, 0.0})
                          .set<MassProperties>({60.0, 80.0, 0.0, 0.0, 0.02});

        kernel.step();

        const Missile *runtime = entity.get<Missile>();
        REQUIRE(runtime != nullptr);
        const double first_guidance_time = runtime->last_guidance_time;
        const double first_achieved_accel = runtime->achieved_lateral_accel_mps2;
        const double first_fuel = entity.get<Mass>()->fuel_mass_kg;
        REQUIRE(first_guidance_time >= 0.0);
        REQUIRE(runtime->commanded_lateral_accel_mps2 > 0.0);
        REQUIRE(first_achieved_accel > 0.0);

        kernel.step();
        runtime = entity.get<Missile>();
        REQUIRE(runtime != nullptr);

        CHECK(runtime->last_guidance_time == doctest::Approx(first_guidance_time));
        CHECK(runtime->achieved_lateral_accel_mps2 > first_achieved_accel);
        CHECK(entity.get<Mass>()->fuel_mass_kg < first_fuel);
    }

} // TEST_SUITE("missile_guidance_cadence")

TEST_SUITE("missile_guidance_coordinates") {

    TEST_CASE("world LOS reconstruction is invariant to equivalent heading and bearing pairs") {
        const missile_guidance::Vec3 expected = missile_guidance::normalize({0.6, 0.8, 0.1});
        const double nav_bearing_deg = std::atan2(expected.x, expected.y) * 180.0 / M_PI;
        const double elevation_deg =
            std::atan2(expected.z, std::hypot(expected.x, expected.y)) * 180.0 / M_PI;

        for (const double heading_deg : {0.0, 73.0, -132.0}) {
            const Transform transform{0.0, 0.0, 0.0, heading_deg, 0.0, 0.0};
            const auto reconstructed = missile_guidance::world_los_from_relative_angles(
                nav_bearing_deg - heading_deg, elevation_deg, transform);
            CHECK(reconstructed.x == doctest::Approx(expected.x).epsilon(1.0e-12));
            CHECK(reconstructed.y == doctest::Approx(expected.y).epsilon(1.0e-12));
            CHECK(reconstructed.z == doctest::Approx(expected.z).epsilon(1.0e-12));
        }
    }

    TEST_CASE("world LOS angular rate gives zero for radial motion") {
        const missile_guidance::Vec3 los{0.0, 1.0, 0.0};
        const auto rate = missile_guidance::world_los_angular_rate(los, los, 0.1);
        CHECK(missile_guidance::norm(rate) == doctest::Approx(0.0));
    }

    TEST_CASE("world LOS history PN preserves ENU right left and elevation signs") {
        constexpr double dt_s = 0.1;
        constexpr double angle_rad = 0.01;
        const missile_guidance::Vec3 forward{0.0, 1.0, 0.0};

        const missile_guidance::Vec3 right_los{std::sin(angle_rad), std::cos(angle_rad), 0.0};
        const auto right_rate = missile_guidance::world_los_angular_rate(forward, right_los, dt_s);
        const auto right_accel =
            missile_guidance::transverse_pn_acceleration(right_rate, forward, 500.0, 4.0, 1.2);
        CHECK(right_accel.x > 0.0);
        CHECK(right_accel.y == doctest::Approx(0.0).epsilon(1.0e-12));

        const missile_guidance::Vec3 left_los{-std::sin(angle_rad), std::cos(angle_rad), 0.0};
        const auto left_rate = missile_guidance::world_los_angular_rate(forward, left_los, dt_s);
        const auto left_accel =
            missile_guidance::transverse_pn_acceleration(left_rate, forward, 500.0, 4.0, 1.2);
        CHECK(left_accel.x < 0.0);
        CHECK(std::abs(left_accel.x) == doctest::Approx(std::abs(right_accel.x)));

        const missile_guidance::Vec3 up_los{0.0, std::cos(angle_rad), std::sin(angle_rad)};
        const auto up_rate = missile_guidance::world_los_angular_rate(forward, up_los, dt_s);
        const auto up_accel =
            missile_guidance::transverse_pn_acceleration(up_rate, forward, 500.0, 4.0, 1.2);
        CHECK(up_accel.z > 0.0);
    }

    TEST_CASE("world LOS history PN is transverse to missile velocity") {
        const missile_guidance::Vec3 previous = missile_guidance::normalize({0.1, 0.98, 0.15});
        const missile_guidance::Vec3 current = missile_guidance::normalize({0.12, 0.96, 0.19});
        const missile_guidance::Vec3 velocity_dir = missile_guidance::normalize({0.2, 0.95, -0.1});
        const auto rate = missile_guidance::world_los_angular_rate(previous, current, 0.05);
        const auto acceleration =
            missile_guidance::transverse_pn_acceleration(rate, velocity_dir, 600.0, 4.0, 1.2);
        CHECK(missile_guidance::dot(acceleration, velocity_dir) ==
              doctest::Approx(0.0).epsilon(1.0e-12));
    }

    TEST_CASE("APN rejects target acceleration radial to the line of sight") {
        const missile_guidance::Vec3 los = missile_guidance::normalize({0.6, 0.8, 0.0});
        const missile_guidance::Vec3 velocity_dir = missile_guidance::normalize({0.9, 0.3, 0.1});
        const missile_guidance::Vec3 radial_acceleration{los.x * 12.0, los.y * 12.0, los.z * 12.0};
        const auto acceleration = missile_guidance::transverse_apn_target_acceleration(
            radial_acceleration, los, velocity_dir);
        CHECK(missile_guidance::norm(acceleration) == doctest::Approx(0.0).epsilon(1.0e-12));
    }

    TEST_CASE("APN retains only LOS-normal target acceleration in the command plane") {
        const missile_guidance::Vec3 los = missile_guidance::normalize({0.6, 0.8, 0.0});
        const missile_guidance::Vec3 velocity_dir = missile_guidance::normalize({0.9, 0.3, 0.1});
        const missile_guidance::Vec3 target_acceleration{8.0, -3.0, 1.5};
        const auto baseline = missile_guidance::transverse_apn_target_acceleration(
            target_acceleration, los, velocity_dir);
        const missile_guidance::Vec3 target_acceleration_with_radial{
            target_acceleration.x + los.x * 25.0,
            target_acceleration.y + los.y * 25.0,
            target_acceleration.z + los.z * 25.0,
        };
        const auto with_radial_component = missile_guidance::transverse_apn_target_acceleration(
            target_acceleration_with_radial, los, velocity_dir);

        CHECK(missile_guidance::dot(baseline, velocity_dir) ==
              doctest::Approx(0.0).epsilon(1.0e-12));
        CHECK(with_radial_component.x == doctest::Approx(baseline.x).epsilon(1.0e-12));
        CHECK(with_radial_component.y == doctest::Approx(baseline.y).epsilon(1.0e-12));
        CHECK(with_radial_component.z == doctest::Approx(baseline.z).epsilon(1.0e-12));
    }

    TEST_CASE("capture range factors expose the current double inverse-range schedule") {
        constexpr double speed_mps = 900.0;
        constexpr double reference_range_m = 6000.0;
        for (const double range_m : {4000.0, 6000.0, 16000.0}) {
            const double base = missile_guidance::capture_base_range_factor(speed_mps, range_m,
                                                                            reference_range_m, 0);
            const double terminal =
                missile_guidance::capture_terminal_weight(range_m, reference_range_m, 0.25, 2.5, 0);
            CHECK(base * terminal ==
                  doctest::Approx(speed_mps * speed_mps * reference_range_m / (range_m * range_m)));
            CHECK(terminal == doctest::Approx(missile_guidance::capture_terminal_weight(
                                  range_m, reference_range_m, 0.25, 2.5, 2)));
        }
    }

    TEST_CASE("capture clamp breakpoints are continuous and explicit") {
        constexpr double reference_range_m = 6000.0;
        CHECK(missile_guidance::capture_terminal_weight(2400.0, reference_range_m, 0.25, 2.5, 0) ==
              doctest::Approx(2.5));
        CHECK(missile_guidance::capture_terminal_weight(24000.0, reference_range_m, 0.25, 2.5, 0) ==
              doctest::Approx(0.25));
        CHECK(missile_guidance::capture_terminal_weight(2399.999, reference_range_m, 0.25, 2.5,
                                                        0) == doctest::Approx(2.5));
        CHECK(missile_guidance::capture_terminal_weight(24000.001, reference_range_m, 0.25, 2.5,
                                                        0) == doctest::Approx(0.25));
        CHECK(missile_guidance::capture_terminal_weight(10000.0, reference_range_m, 0.25, 2.5, 1) ==
              doctest::Approx(1.0));
    }

    TEST_CASE("reference-range and lead schedule modes remove only their named shaping") {
        constexpr double speed_mps = 900.0;
        constexpr double reference_range_m = 6000.0;
        const double near_base =
            missile_guidance::capture_base_range_factor(speed_mps, 4000.0, reference_range_m, 1);
        const double far_base =
            missile_guidance::capture_base_range_factor(speed_mps, 16000.0, reference_range_m, 1);
        CHECK(near_base == doctest::Approx(far_base));
        CHECK(missile_guidance::lead_blend_range_fraction(16000.0, 8000.0, 0.2, 1) ==
              doctest::Approx(1.0));
        CHECK(missile_guidance::lead_blend_range_fraction(4000.0, 8000.0, 0.2, 2) ==
              doctest::Approx(0.0));
        CHECK(missile_guidance::lead_blend_range_fraction(16000.0, 8000.0, 0.2, 0) ==
              doctest::Approx(0.5));
    }

} // TEST_SUITE("missile_guidance_coordinates")

TEST_SUITE("missile_guidance_boundaries") {
    TEST_CASE("zero-time launch survives ticks and negative sentinel stamps once") {
        for (double stamp : {0.0, -1.0}) {
            SimulationKernel kernel;
            kernel.set_time_step(0.05);
            auto lease = kernel.acquire_world_lease();
            Missile missile{};
            missile.active = true;
            missile.max_speed = 900;
            missile.launch_time = stamp;
            missile.guidance_delay_s = 100;
            missile.last_guidance_time = -1;
            auto entity = lease.world()
                              .entity()
                              .set<Transform>({0, 0, 3000})
                              .set<Velocity>({300, 0, 0})
                              .set<Missile>(missile);
            lease.world().frame_begin(0.05f);
            REQUIRE(kernel.run_exact_stage_direct("MissileGuidance"));
            lease.world().frame_end();
            REQUIRE(entity.is_alive());
            const double first_stamp = entity.get<Missile>()->launch_time;
            if (stamp == 0)
                CHECK(first_stamp == 0);
            else
                CHECK(first_stamp > 0);
            lease.world().frame_begin(0.05f);
            REQUIRE(kernel.run_exact_stage_direct("MissileGuidance"));
            lease.world().frame_end();
            CHECK(entity.get<Missile>()->launch_time == first_stamp);
        }
    }

    TEST_CASE("zero-time launch delay and hard timeout use the original clock") {
        SimulationKernel kernel;
        auto lease = kernel.acquire_world_lease();
        auto &world = lease.world();
        Missile missile{};
        missile.active = true;
        missile.max_speed = 900;
        missile.launch_time = 0;
        missile.guidance_delay_s = 0.075;
        missile.last_guidance_time = -1;
        bool timeout = false;
        SUBCASE("guidance delay") {}
        SUBCASE("hard timeout") {
            timeout = true;
            missile.max_flight_time_s = 0.075;
        }
        auto entity = world.entity()
                          .set<Transform>({0, 0, 3000})
                          .set<Velocity>({300, 0, 0})
                          .set<Missile>(missile);
        world.frame_begin(0.05f);
        REQUIRE(kernel.run_exact_stage_direct("MissileGuidance"));
        world.frame_end();
        REQUIRE(entity.is_alive());
        CHECK(entity.get<Missile>()->last_guidance_time == -1);
        world.frame_begin(0.05f);
        REQUIRE(kernel.run_exact_stage_direct("MissileGuidance"));
        world.frame_end();
        if (timeout)
            CHECK_FALSE(entity.is_alive());
        else {
            REQUIRE(entity.is_alive());
            CHECK(entity.get<Missile>()->launch_time == 0);
            CHECK(entity.get<Missile>()->last_guidance_time == doctest::Approx(0.1));
        }
    }

    TEST_CASE("compatibility PN steers opening tracks without changing explicit profile PN") {
        for (int source : {0, 1}) {
            for (double closing : {-100.0, 600.0}) {
                std::array<double, 2> pn{};
                for (bool profiled : {false, true}) {
                    CAPTURE(source);
                    CAPTURE(profiled);
                    SimulationKernel kernel;
                    kernel.set_time_step(0.05);
                    auto lease = kernel.acquire_world_lease();
                    auto &world = lease.world();
                    auto target = world.entity()
                                      .set<Transform>({1000, 10000, 3000})
                                      .set<Alliance>({Side::Red});
                    Missile missile{};
                    missile.active = true;
                    missile.target_id = target.id();
                    missile.max_speed = 900;
                    missile.seeker_fov_deg = 180;
                    missile.seeker_lock_range = 100000;
                    missile.last_guidance_time = -1;
                    missile.launch_time = 0;
                    missile.nav_gain = 3;
                    missile.pn_los_rate_source = source;
                    missile.capture_guidance_mode =
                        static_cast<int>(MissileCaptureGuidanceMode::Disabled);
                    missile.apn_target_accel_gain = 0;
                    missile.guidance_boost_thrust_n = 0;
                    missile.guidance_sustain_thrust_n = 0;
                    missile.guidance_cd0_subsonic = 0;
                    missile.guidance_cd0_supersonic = 0;
                    missile.guidance_induced_drag_k = 0;
                    auto entity = world.entity()
                                      .set<Transform>({0, 0, 3000})
                                      .set<Velocity>({0, 300, 0})
                                      .set<Missile>(missile)
                                      .set<Alliance>({Side::Blue});
                    if (profiled) {
                        MissileGuidanceMechanismProfile profile{};
                        profile.active = true;
                        profile.capture_mode = MissileGuidanceMechanismProfile::kCaptureOff;
                        profile.lead_mode = MissileGuidanceMechanismProfile::kLeadOff;
                        profile.apn_mode = MissileGuidanceMechanismProfile::kApnOff;
                        profile.pn_mode = source == 0
                                              ? MissileGuidanceMechanismProfile::kPnLegacyBodyRates
                                              : MissileGuidanceMechanismProfile::kPnWorldLosHistory;
                        entity.set<MissileGuidanceMechanismProfile>(profile);
                    }
                    for (int tick = 0; tick < 3; ++tick) {
                        Detection track{};
                        track.target_id = target.id();
                        track.range = 10000;
                        track.bearing = 10 + tick * 0.1;
                        track.closing_speed = closing;
                        track.signal_strength = 1;
                        track.local_sensor_hit = true;
                        entity.set<ContactList>({{track}});
                        // Advance time without other systems moving or scanning this fixture.
                        world.frame_begin(0.05f);
                        REQUIRE(kernel.run_exact_stage_direct("MissileGuidance"));
                        world.frame_end();
                    }
                    const auto *result = entity.get<Missile>();
                    REQUIRE(result != nullptr);
                    CHECK(result->seeker_has_valid_track);
                    CHECK(result->filtered_closing_speed_mps == doctest::Approx(closing));
                    pn[profiled] = result->guidance_acceleration_diagnostics.pn.magnitude_mps2;
                    if (profiled && closing < 0)
                        CHECK(pn[profiled] == 0);
                    else
                        CHECK(pn[profiled] > 0);
                }
                if (closing > 0) CHECK(pn[0] == doctest::Approx(pn[1]).epsilon(1e-8));
            }
        }
    }
}
