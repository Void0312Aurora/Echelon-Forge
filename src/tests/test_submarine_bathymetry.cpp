#include "components/basic/common.h"
#include "components/basic/stable_identity.h"
#include "components/combat/common/damage_common.h"
#include "components/domains/naval/command/mission_command_naval.h"
#include "components/domains/naval/platform/submarine_platform.h"
#include "core/interfaces/environment_model.h"
#include "core/engine/native_world_state_codec.h"
#include "runtime/facade/internal/testing/runtime_facade_test_access.h"
#include "runtime/facade/runtime_facade.h"
#include "systems/domains/naval/submarine_motion_system.h"
#include "systems/system_contribution_registry.h"

#include <doctest/doctest.h>
#include <flecs.h>

#include <cmath>
#include <algorithm>
#include <array>
#include <bit>
#include <functional>
#include <limits>
#include <new>
#include <stdexcept>
#include <string>
#include <tuple>

namespace {

struct BathymetryTestEnvironment final : IEnvironmentModel {
    BathymetrySegmentObservation observation{};
    double last_from_x = 0.0;
    double last_from_y = 0.0;
    double last_to_x = 0.0;
    double last_to_y = 0.0;
    bool interior_shoal = false;
    int calls = 0;
    std::function<void(int)> on_sample;

    AtmosphericData get_atmosphere_at(double, double, double) override {
        return {1.225, 340.0, 101325.0, 288.15, {0.0, 0.0, 0.0}};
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
    BathymetrySegmentObservation get_bathymetry_along_segment(double from_x, double from_y,
                                                              double to_x, double to_y) override {
        ++calls;
        if (on_sample) on_sample(calls);
        last_from_x = from_x;
        last_from_y = from_y;
        last_to_x = to_x;
        last_to_y = to_y;
        auto result = observation;
        // Analytic fixture: water is 200 m deep at both step endpoints,
        // but has a 40 m shoal throughout 2 <= y <= 3. This is an exact
        // segment minimum, not endpoint-only sampling.
        if (interior_shoal && std::min(from_y, to_y) <= 3.0 && std::max(from_y, to_y) >= 2.0) {
            result.minimum_water_depth_m = 40.0;
        }
        return result;
    }
};

// A second provider computes an exact minimum for a linear seabed instead of
// replaying a pre-authored observation or the first provider's shoal rule.
struct SlopedBathymetryEnvironment final : IEnvironmentModel {
    AtmosphericData get_atmosphere_at(double, double, double) override { return {}; }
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
    BathymetrySegmentObservation get_bathymetry_along_segment(double, double from_y, double,
                                                              double to_y) override {
        BathymetrySegmentObservation result{};
        result.availability = BathymetryAvailability::Valid;
        result.minimum_water_depth_m = 120.0 - 16.0 * std::max(from_y, to_y);
        result.horizontal_frame = "local_xy";
        result.vertical_datum = "MSL";
        result.source = "synthetic_linear_slope.v1";
        result.water_surface_elevation_m = 0.0;
        result.time_invariant_for_step = true;
        return result;
    }
};

struct SubmarineRig {
    flecs::world world;
    BathymetryTestEnvironment environment;
    flecs::entity unit;

    explicit SubmarineRig(double initial_depth_m) {
        runtime::systems::register_default_component_contributions(world);
        register_submarine_motion_system(world);
        world.set<EnvironmentModelRef>({&environment});
        SubmarinePlatform platform{};
        platform.draft_m = 8.0;
        platform.max_speed_submerged_mps = 5.0;
        platform.max_depth_rate_mps = 10.0;
        platform.max_operating_depth_m = 300.0;
        unit = world.entity()
                   .set<Transform>({0.0, 0.0, -initial_depth_m, 0.0, 0.0, 0.0})
                   .set<Velocity>({0.0, 5.0, 0.0})
                   .set<SubmarinePlatform>(platform)
                   .set<SubmarineBathymetryPolicy>(SubmarineBathymetryPolicy{});
        auto *policy = unit.get_mut<SubmarineBathymetryPolicy>();
        REQUIRE(policy != nullptr);
        policy->enabled = true;
        policy->min_keel_clearance_m = 5.0;
        policy->hull_reference_to_keel_m = 8.0;
        policy->horizontal_frame = "local_xy";
        policy->vertical_datum = "MSL";
        NavalCommandIntent command{};
        command.active = true;
        command.cmd_speed_mps = 5.0;
        command.cmd_depth_m = 100.0;
        unit.set<NavalCommandIntent>(command);
    }

    void step() { world.progress(1.0); }
};

void set_valid_observation(BathymetryTestEnvironment &environment, double depth_m) {
    environment.observation.availability = IEnvironmentModel::BathymetryAvailability::Valid;
    environment.observation.minimum_water_depth_m = depth_m;
    environment.observation.horizontal_frame = "local_xy";
    environment.observation.vertical_datum = "MSL";
    environment.observation.source = "synthetic_fixture";
    environment.observation.water_surface_elevation_m = 0.0;
    environment.observation.time_invariant_for_step = true;
}

} // namespace

TEST_CASE("bathymetry limits a commanded depth using explicit keel clearance") {
    SubmarineRig rig(20.0);
    set_valid_observation(rig.environment, 80.0);

    rig.step();

    // Depth rate limits the move toward the allowed 67 m center depth; the
    // command is observable as a deterministic seabed limitation.
    CHECK(rig.unit.get<Transform>()->z == doctest::Approx(-30.0));
    CHECK(rig.unit.get<SubmarineBathymetryPolicy>()->last_status ==
          SubmarineDepthConstraintStatus::LimitedBySeabed);
    CHECK(rig.unit.get<SubmarineBathymetryPolicy>()->last_allowed_depth_m == doctest::Approx(67.0));
}

TEST_CASE("deep water preserves the requested depth trajectory") {
    SubmarineRig rig(20.0);
    set_valid_observation(rig.environment, 200.0);

    rig.step();

    CHECK(rig.unit.get<Transform>()->z == doctest::Approx(-30.0));
    CHECK(rig.unit.get<SubmarineBathymetryPolicy>()->last_status ==
          SubmarineDepthConstraintStatus::Allowed);
}

TEST_CASE("rising seabed is represented by the segment minimum") {
    SubmarineRig rig(20.0);
    set_valid_observation(rig.environment, 40.0);

    rig.step();

    // The segment's 40 m minimum allows only 27 m center depth, so the
    // one-second step is limited to 27 m rather than entering the shallow cell.
    CHECK(rig.environment.last_from_x == doctest::Approx(0.0));
    CHECK(rig.environment.last_from_y == doctest::Approx(0.0));
    CHECK(rig.environment.last_to_x == doctest::Approx(0.0));
    CHECK(rig.environment.last_to_y == doctest::Approx(5.0));
    CHECK(rig.unit.get<Transform>()->z == doctest::Approx(-27.0));
    CHECK(rig.unit.get<SubmarineBathymetryPolicy>()->last_status ==
          SubmarineDepthConstraintStatus::LimitedBySeabed);
}

TEST_CASE("a second bathymetry provider constrains the whole linear slope segment") {
    SlopedBathymetryEnvironment environment;
    SUBCASE("currently safe hull can transit at the limited depth") {
        SubmarineRig rig(20.0);
        rig.world.set<EnvironmentModelRef>({&environment});
        rig.step();
        CHECK(rig.unit.get<Transform>()->y == doctest::Approx(5.0));
        CHECK(rig.unit.get<Transform>()->z == doctest::Approx(-27.0));
        const auto *policy = rig.unit.get<SubmarineBathymetryPolicy>();
        CHECK(policy->last_allowed_depth_m == doctest::Approx(27.0));
        CHECK(policy->last_status == SubmarineDepthConstraintStatus::LimitedBySeabed);
        CHECK(policy->last_source == "synthetic_linear_slope.v1");
    }
    SUBCASE("a deep hull cannot sweep into the shallower endpoint") {
        SubmarineRig rig(50.0);
        rig.world.set<EnvironmentModelRef>({&environment});
        rig.step();
        CHECK(rig.unit.get<Transform>()->y == doctest::Approx(0.0));
        CHECK(rig.unit.get<Transform>()->z == doctest::Approx(-40.0));
        CHECK(rig.unit.get<Velocity>()->vy == doctest::Approx(0.0));
        const auto *policy = rig.unit.get<SubmarineBathymetryPolicy>();
        CHECK(policy->last_allowed_depth_m == doctest::Approx(27.0));
        CHECK(policy->last_status == SubmarineDepthConstraintStatus::RejectedTrajectory);
        CHECK(policy->last_source == "synthetic_linear_slope.v1");
    }
}

TEST_CASE("unknown bathymetry holds depth and reports conservative status") {
    SubmarineRig rig(20.0);
    rig.environment.observation.availability =
        IEnvironmentModel::BathymetryAvailability::OutOfCoverage;
    rig.environment.observation.vertical_datum = "MSL";

    rig.step();

    CHECK(rig.unit.get<Transform>()->x == doctest::Approx(0.0));
    CHECK(rig.unit.get<Transform>()->y == doctest::Approx(0.0));
    CHECK(rig.unit.get<Transform>()->z == doctest::Approx(-20.0));
    CHECK(rig.unit.get<Velocity>()->vz == doctest::Approx(0.0));
    CHECK(rig.unit.get<SubmarineBathymetryPolicy>()->last_status ==
          SubmarineDepthConstraintStatus::UnknownBathymetry);
}

TEST_CASE("bathymetry metadata and hull reference are required") {
    SubmarineRig rig(20.0);
    rig.environment.observation.availability = IEnvironmentModel::BathymetryAvailability::Valid;
    rig.environment.observation.minimum_water_depth_m = 200.0;
    rig.environment.observation.vertical_datum = "MSL";
    // Missing horizontal frame, source, and temporal declaration must not be
    // interpreted as a deep-water observation.
    rig.step();

    CHECK(rig.unit.get<Transform>()->x == doctest::Approx(0.0));
    CHECK(rig.unit.get<Transform>()->y == doctest::Approx(0.0));
    CHECK(rig.unit.get<SubmarineBathymetryPolicy>()->last_status ==
          SubmarineDepthConstraintStatus::UnknownBathymetry);

    SubmarineRig missing_keel(20.0);
    set_valid_observation(missing_keel.environment, 80.0);
    missing_keel.unit.get_mut<SubmarineBathymetryPolicy>()->hull_reference_to_keel_m =
        std::numeric_limits<double>::quiet_NaN();
    missing_keel.step();

    CHECK(missing_keel.unit.get<Transform>()->x == doctest::Approx(0.0));
    CHECK(missing_keel.unit.get<Transform>()->y == doctest::Approx(0.0));
    CHECK(missing_keel.unit.get<SubmarineBathymetryPolicy>()->last_status ==
          SubmarineDepthConstraintStatus::InvalidPolicy);

    SubmarineRig invalid_clearance(20.0);
    set_valid_observation(invalid_clearance.environment, 80.0);
    invalid_clearance.unit.get_mut<SubmarineBathymetryPolicy>()->min_keel_clearance_m =
        std::numeric_limits<double>::quiet_NaN();
    invalid_clearance.step();
    CHECK(invalid_clearance.unit.get<Transform>()->x == doctest::Approx(0.0));
    CHECK(invalid_clearance.unit.get<Transform>()->y == doctest::Approx(0.0));
    CHECK(invalid_clearance.unit.get<SubmarineBathymetryPolicy>()->last_status ==
          SubmarineDepthConstraintStatus::InvalidPolicy);
}

TEST_CASE("valid metadata still rejects a hull that cannot fit in the water column") {
    SubmarineRig rig(0.0);
    set_valid_observation(rig.environment, 4.0);
    rig.step();
    CHECK(rig.unit.get<Transform>()->x == doctest::Approx(0.0));
    CHECK(rig.unit.get<Transform>()->y == doctest::Approx(0.0));
    CHECK(rig.unit.get<Transform>()->z == doctest::Approx(0.0));
    CHECK(rig.unit.get<SubmarineBathymetryPolicy>()->last_status ==
          SubmarineDepthConstraintStatus::RejectedTrajectory);
}

TEST_CASE("dry and time-inconsistent observations are not treated as deep water") {
    SubmarineRig dry(20.0);
    dry.environment.observation.availability = IEnvironmentModel::BathymetryAvailability::Dry;
    dry.environment.observation.horizontal_frame = "local_xy";
    dry.environment.observation.vertical_datum = "MSL";
    dry.environment.observation.source = "synthetic_fixture";
    dry.environment.observation.time_invariant_for_step = true;
    dry.step();
    CHECK(dry.unit.get<Transform>()->y == doctest::Approx(0.0));
    CHECK(dry.unit.get<SubmarineBathymetryPolicy>()->last_status ==
          SubmarineDepthConstraintStatus::UnknownBathymetry);

    SubmarineRig time_varying(20.0);
    set_valid_observation(time_varying.environment, 200.0);
    time_varying.environment.observation.time_invariant_for_step = false;
    time_varying.step();
    CHECK(time_varying.unit.get<Transform>()->y == doctest::Approx(0.0));
    CHECK(time_varying.unit.get<SubmarineBathymetryPolicy>()->last_status ==
          SubmarineDepthConstraintStatus::UnknownBathymetry);
}

TEST_CASE("interior shoal rejects a sweep whose deep endpoints would appear safe") {
    SubmarineRig rig(50.0);
    set_valid_observation(rig.environment, 200.0);
    rig.environment.interior_shoal = true;
    rig.environment.observation.source = "analytic_shoal.v1";
    rig.step();
    CHECK(rig.environment.last_from_y == doctest::Approx(0.0));
    CHECK(rig.environment.last_to_y == doctest::Approx(5.0));
    CHECK(rig.unit.get<Transform>()->y == doctest::Approx(0.0));
    CHECK(rig.unit.get<Transform>()->z == doctest::Approx(-40.0));
    CHECK(rig.unit.get<Velocity>()->vy == doctest::Approx(0.0));
    const auto *policy = rig.unit.get<SubmarineBathymetryPolicy>();
    REQUIRE(policy != nullptr);
    CHECK(policy->last_allowed_depth_m == doctest::Approx(27.0));
    CHECK(policy->last_status == SubmarineDepthConstraintStatus::RejectedTrajectory);
    CHECK(policy->last_source == "analytic_shoal.v1");
}

TEST_CASE("bathymetry rejects unavailable or inconsistent numeric and reference metadata") {
    for (int failure = 0; failure < 9; ++failure) {
        INFO("negative fixture ", failure);
        SubmarineRig rig(20.0);
        set_valid_observation(rig.environment, 200.0);
        auto &observation = rig.environment.observation;
        switch (failure) {
        case 0:
            observation.availability = IEnvironmentModel::BathymetryAvailability::Unavailable;
            break;
        case 1:
            observation.availability = IEnvironmentModel::BathymetryAvailability::InvalidDatum;
            break;
        case 2:
            observation.vertical_datum = "other_datum";
            break;
        case 3:
            observation.horizontal_frame = "other_frame";
            break;
        case 4:
            observation.water_surface_elevation_m = 1.0;
            break;
        case 5:
            observation.water_surface_elevation_m = std::numeric_limits<double>::quiet_NaN();
            break;
        case 6:
            observation.minimum_water_depth_m = std::numeric_limits<double>::quiet_NaN();
            break;
        case 7:
            observation.minimum_water_depth_m = -1.0;
            break;
        case 8:
            observation.source.clear();
            break;
        }
        rig.step();
        CHECK(rig.unit.get<Transform>()->y == doctest::Approx(0.0));
        CHECK(rig.unit.get<Transform>()->z == doctest::Approx(-20.0));
        CHECK(rig.unit.get<Velocity>()->vz == doctest::Approx(0.0));
        CHECK(rig.unit.get<SubmarineBathymetryPolicy>()->last_status ==
              SubmarineDepthConstraintStatus::UnknownBathymetry);
    }
}

TEST_CASE("deep water constant-depth transit preserves speed and bounded heading evolution") {
    SubmarineRig rig(30.0);
    set_valid_observation(rig.environment, 200.0);
    auto *command = rig.unit.get_mut<NavalCommandIntent>();
    command->cmd_depth_m = 30.0;
    command->cmd_heading_deg = 90.0;
    for (int step = 1; step <= 5; ++step) {
        rig.step();
        const auto *position = rig.unit.get<Transform>();
        const auto *velocity = rig.unit.get<Velocity>();
        CHECK(position->z == doctest::Approx(-30.0));
        CHECK(position->heading == doctest::Approx(1.5 * step));
        CHECK(std::hypot(velocity->vx, velocity->vy) == doctest::Approx(5.0));
        CHECK(velocity->vz == doctest::Approx(0.0));
        CHECK(rig.unit.get<SubmarineBathymetryPolicy>()->last_status ==
              SubmarineDepthConstraintStatus::Allowed);
    }
}

TEST_CASE("mobility kills disable commanded turn and depth without freezing horizontal coasting") {
    for (const double capability : {0.24, 0.25, 0.8}) {
        for (const double initial_speed : {0.0, 5.0}) {
            for (const double requested_depth : {10.0, 100.0}) {
                for (const bool bathymetry_enabled : {false, true}) {
                    INFO("capability=" << capability << ", initial_speed=" << initial_speed
                                       << ", requested_depth=" << requested_depth
                                       << ", bathymetry_enabled=" << bathymetry_enabled);
                    SubmarineRig rig(30.0);
                    set_valid_observation(rig.environment, 200.0);
                    rig.unit.get_mut<SubmarineBathymetryPolicy>()->enabled = bathymetry_enabled;
                    rig.unit.set<Velocity>({0.0, initial_speed, 0.0});
                    auto *command = rig.unit.get_mut<NavalCommandIntent>();
                    command->cmd_heading_deg = 90.0;
                    command->cmd_depth_m = requested_depth;
                    PlatformDamageState damage{};
                    damage.mobility_capability = capability;
                    // Exercise the threshold and an explicit kill above it.
                    damage.mobility_kill = capability > 0.25;
                    rig.unit.set<PlatformDamageState>(damage);

                    double expected_speed = initial_speed;
                    double expected_y = 0.0;
                    for (int step = 0; step < 3; ++step) {
                        expected_speed = std::max(0.0, expected_speed - 0.08);
                        expected_y += expected_speed;
                        rig.step();
                        const auto *position = rig.unit.get<Transform>();
                        const auto *velocity = rig.unit.get<Velocity>();
                        CHECK(position->heading == doctest::Approx(0.0));
                        CHECK(position->z == doctest::Approx(-30.0));
                        CHECK(position->x == doctest::Approx(0.0));
                        CHECK(position->y == doctest::Approx(expected_y));
                        CHECK(velocity->vy == doctest::Approx(expected_speed));
                        CHECK(velocity->vz == doctest::Approx(0.0));
                    }
                }
            }
        }
    }
}

TEST_CASE("killed submarine still rejects a bathymetry-constrained horizontal sweep") {
    SubmarineRig rig(50.0);
    set_valid_observation(rig.environment, 40.0);
    PlatformDamageState damage{};
    damage.mobility_capability = 0.8;
    damage.mobility_kill = true;
    rig.unit.set<PlatformDamageState>(damage);
    rig.unit.get_mut<NavalCommandIntent>()->cmd_depth_m = 10.0;

    rig.step();

    CHECK(rig.unit.get<Transform>()->y == doctest::Approx(0.0));
    CHECK(rig.unit.get<Transform>()->z == doctest::Approx(-50.0));
    CHECK(rig.unit.get<SubmarineBathymetryPolicy>()->last_status ==
          SubmarineDepthConstraintStatus::RejectedTrajectory);
}

TEST_CASE("restoring submarine mobility restores the existing powered maneuver response") {
    SubmarineRig rig(30.0);
    set_valid_observation(rig.environment, 200.0);
    rig.unit.get_mut<NavalCommandIntent>()->cmd_heading_deg = 90.0;
    PlatformDamageState damage{};
    damage.mobility_kill = true;
    rig.unit.set<PlatformDamageState>(damage);
    rig.step();
    CHECK(rig.unit.get<Transform>()->heading == doctest::Approx(0.0));
    CHECK(rig.unit.get<Transform>()->z == doctest::Approx(-30.0));

    damage.mobility_kill = false;
    damage.mobility_capability = 0.5;
    rig.unit.set<PlatformDamageState>(damage);
    rig.step();
    CHECK(rig.unit.get<Transform>()->heading == doctest::Approx(0.75));
    CHECK(rig.unit.get<Transform>()->z == doctest::Approx(-35.0));
}

TEST_CASE("absent and disabled bathymetry policies preserve the legacy open-water trace") {
    SubmarineRig absent(20.0);
    SubmarineRig disabled(20.0);
    absent.unit.remove<SubmarineBathymetryPolicy>();
    disabled.unit.get_mut<SubmarineBathymetryPolicy>()->enabled = false;
    for (int step = 1; step <= 3; ++step) {
        absent.step();
        disabled.step();
        const auto *legacy = absent.unit.get<Transform>();
        const auto *opt_out = disabled.unit.get<Transform>();
        CHECK(legacy->y == doctest::Approx(5.0 * step));
        CHECK(legacy->z == doctest::Approx(-20.0 - 10.0 * step));
        CHECK(opt_out->x == legacy->x);
        CHECK(opt_out->y == legacy->y);
        CHECK(opt_out->z == legacy->z);
        CHECK(opt_out->heading == legacy->heading);
        CHECK(disabled.unit.get<SubmarineBathymetryPolicy>()->last_status ==
              SubmarineDepthConstraintStatus::Disabled);
    }
}

namespace {
auto physical_bits(flecs::entity unit) {
    const auto &t = *unit.get<Transform>();
    const auto &v = *unit.get<Velocity>();
    std::array<std::uint64_t, 9> result{};
    const std::array values{t.x, t.y, t.z, t.heading, t.pitch, t.roll, v.vx, v.vy, v.vz};
    for (std::size_t i = 0; i < values.size(); ++i)
        result[i] = std::bit_cast<std::uint64_t>(values[i]);
    return result;
}

auto diagnostics(flecs::entity unit) {
    const auto &p = *unit.get<SubmarineBathymetryPolicy>();
    return std::tuple{p.last_status, p.last_requested_depth_m, p.last_allowed_depth_m,
                      p.last_availability, p.last_source};
}

flecs::entity add_submarine(flecs::world &world, double x, std::uint64_t serial = 1) {
    SubmarinePlatform platform{};
    platform.max_speed_submerged_mps = 5.0;
    platform.max_depth_rate_mps = 10.0;
    SubmarineBathymetryPolicy policy{};
    policy.enabled = true;
    policy.hull_reference_to_keel_m = 8.0;
    policy.horizontal_frame = "local_xy";
    policy.vertical_datum = "MSL";
    policy.last_source = "prior publication";
    NavalCommandIntent intent{};
    intent.active = true;
    intent.cmd_speed_mps = 5.0;
    intent.cmd_depth_m = 100.0;
    return world.entity()
        .set<Transform>({x, 0, -20, 0, 0, 0})
        .set<Velocity>({0, 5, 0})
        .set<SubmarinePlatform>(platform)
        .set<SubmarineBathymetryPolicy>(policy)
        .set<NavalCommandIntent>(intent)
        .set<StableEntitySerial>({serial});
}
} // namespace

TEST_SUITE("submarine_publication") {
    TEST_CASE("bathymetry callbacks observe prior complete physical and diagnostic publications") {
        SubmarineRig rig(20.0);
        set_valid_observation(rig.environment, 200.0);
        const auto second = add_submarine(rig.world, 100).add<Alliance>();
        const auto first_before = physical_bits(rig.unit);
        const auto second_before = physical_bits(second);
        const auto first_policy = diagnostics(rig.unit);
        const auto second_policy = diagnostics(second);
        rig.environment.on_sample = [&](int) {
            CHECK(physical_bits(rig.unit) == first_before);
            CHECK(physical_bits(second) == second_before);
            CHECK(diagnostics(rig.unit) == first_policy);
            CHECK(diagnostics(second) == second_policy);
            CHECK_THROWS_AS(submarine_motion::require_quiescent(rig.world), std::logic_error);
        };
        CHECK_NOTHROW(rig.step());
        CHECK(rig.environment.calls == 2);
        CHECK(physical_bits(rig.unit) != first_before);
        CHECK(physical_bits(second) != second_before);
        CHECK(rig.unit.get<SubmarineBathymetryPolicy>()->last_source == "synthetic_fixture");
        CHECK(second.get<SubmarineBathymetryPolicy>()->last_source == "synthetic_fixture");
        CHECK_NOTHROW(submarine_motion::require_quiescent(rig.world));
    }

    TEST_CASE(
        "late provider faults publish no physical or diagnostic candidate and remain latched") {
        for (int fault = 0; fault < 3; ++fault) {
            SubmarineRig rig(20.0);
            set_valid_observation(rig.environment, 200.0);
            const auto second = add_submarine(rig.world, 100).add<Alliance>();
            const auto first_before = physical_bits(rig.unit),
                       second_before = physical_bits(second);
            const auto first_policy = diagnostics(rig.unit), second_policy = diagnostics(second);
            rig.environment.on_sample = [fault](int count) {
                if (count != 2) return;
                if (fault == 0) throw std::runtime_error("synthetic bathymetry child failure");
                if (fault == 1) throw std::bad_alloc();
                throw 458;
            };
            CHECK_NOTHROW(rig.step());
            rig.environment.on_sample = {};
            for (int retry = 0; retry < 3; ++retry) {
                CHECK(physical_bits(rig.unit) == first_before);
                CHECK(physical_bits(second) == second_before);
                CHECK(diagnostics(rig.unit) == first_policy);
                CHECK(diagnostics(second) == second_policy);
                CHECK_THROWS_AS(submarine_motion::require_quiescent(rig.world), std::runtime_error);
                CHECK_FALSE(rig.world.is_readonly());
                CHECK_FALSE(rig.world.is_deferred());
                CHECK_NOTHROW(rig.step());
                CHECK(rig.environment.calls == 2);
            }
            // Repeated latched callbacks also retire their Flecs iterator before
            // destruction; no reset is needed to destroy this isolated fixture.
        }
    }

    TEST_CASE("invalid consumed motion inputs latch instead of being normalized or clipped") {
        for (int fault = 0; fault < 8; ++fault) {
            SubmarineRig rig(20.0);
            set_valid_observation(rig.environment, 200.0);
            auto second = add_submarine(rig.world, 100).add<Alliance>();
            const double nan = std::numeric_limits<double>::quiet_NaN();
            if (fault == 0) second.get_mut<Transform>()->heading = nan;
            if (fault == 1) second.get_mut<Velocity>()->vx = nan;
            if (fault == 2) second.get_mut<SubmarinePlatform>()->max_depth_rate_mps = nan;
            if (fault == 3) second.get_mut<NavalCommandIntent>()->cmd_depth_m = nan;
            if (fault == 4) second.get_mut<NavalCommandIntent>()->cmd_heading_deg = nan;
            if (fault == 5) {
                PlatformDamageState damage{};
                damage.mobility_capability = nan;
                second.set<PlatformDamageState>(damage);
            }
            if (fault == 6) second.remove<Velocity>();
            if (fault == 7) {
                second.get_mut<Transform>()->y = std::numeric_limits<double>::max();
                second.get_mut<Velocity>()->vy = std::numeric_limits<double>::max();
                second.get_mut<SubmarinePlatform>()->max_speed_submerged_mps =
                    std::numeric_limits<double>::max();
            }
            const auto first_before = physical_bits(rig.unit);
            const auto policy = diagnostics(rig.unit);
            CHECK_NOTHROW(rig.step());
            CHECK(physical_bits(rig.unit) == first_before);
            CHECK(diagnostics(rig.unit) == policy);
            CHECK_THROWS_AS(submarine_motion::require_quiescent(rig.world), std::runtime_error);
            CHECK_FALSE(rig.world.is_deferred());
        }
    }

    TEST_CASE(
        "invalid optional policy stays an observable conservative result not an owner fault") {
        SubmarineRig rig(20.0);
        set_valid_observation(rig.environment, 200.0);
        rig.unit.get_mut<SubmarineBathymetryPolicy>()->min_keel_clearance_m =
            std::numeric_limits<double>::quiet_NaN();
        CHECK_NOTHROW(rig.step());
        CHECK_NOTHROW(submarine_motion::require_quiescent(rig.world));
        CHECK(rig.unit.get<Transform>()->y == 0.0);
        CHECK(rig.unit.get<Transform>()->z == -20.0);
        CHECK(rig.unit.get<SubmarineBathymetryPolicy>()->last_status ==
              SubmarineDepthConstraintStatus::InvalidPolicy);
    }

    TEST_CASE("native retry transfer and direct execution fence the failed owner until reset") {
        SimulationKernel kernel;
        BathymetryTestEnvironment environment;
        set_valid_observation(environment, 200.0);
        auto lease = kernel.acquire_world_lease();
        auto &world = lease.world();
        world.set<EnvironmentModelRef>({&environment});
        const auto first = add_submarine(world, 0).add<SimObject>();
        const auto second = add_submarine(world, 100, 2).add<SimObject>();
        world.get_mut<StableIdentityState>()->next_serial = 3;
        const auto before = physical_bits(first);
        const auto prior = runtime::contracts::serialize_native_world_state(kernel);
        environment.on_sample = [&](int count) {
            CHECK_THROWS_AS((void)runtime::contracts::serialize_native_world_state(kernel),
                            std::logic_error);
            if (count == 2) throw std::runtime_error("synthetic bathymetry child failure");
        };
        CHECK_THROWS_WITH_AS(
            kernel.step(), "submarine_motion execution failed: synthetic bathymetry child failure",
            std::runtime_error);
        CHECK(physical_bits(first) == before);
        CHECK_FALSE(kernel.has_unfinished_native_pipeline());
        const auto failed_clock = ecs_get_world_info(world.c_ptr())->world_time_total;
        CHECK(failed_clock > 0.0);
        environment.on_sample = {};
        CHECK_THROWS_AS(kernel.step(), std::runtime_error);
        CHECK(ecs_get_world_info(world.c_ptr())->world_time_total == failed_clock);
        CHECK(environment.calls == 2);
        CHECK_THROWS_AS((void)runtime::contracts::serialize_native_world_state(kernel),
                        std::runtime_error);
        CHECK_THROWS_AS((void)runtime::contracts::restore_native_world_state(
                            kernel, {prior.begin(), prior.end()}),
                        std::runtime_error);
        CHECK_THROWS_AS((void)kernel.run_exact_stage_direct("SubmarineMotion"), std::runtime_error);
        CHECK_THROWS_AS(kernel.begin_exact_stage_trace_frame(), std::runtime_error);
        kernel.reset(42);
        CHECK_FALSE(first.is_alive());
        CHECK_FALSE(second.is_alive());
        CHECK_NOTHROW(submarine_motion::require_quiescent(world));
        const auto next = add_submarine(world, 0).add<SimObject>();
        CHECK_NOTHROW(kernel.step());
        CHECK(next.get<Transform>()->y > 0.0);
    }

    TEST_CASE("ordinary facade quarantines provider faults and batch reset recovers without host "
              "recreation") {
        RuntimeFacade facade(2);
        BathymetryTestEnvironment environment;
        set_valid_observation(environment, 200.0);
        auto &runtime =
            runtime::facade::testing::RuntimeFacadeTestAccess::world_batch_runtime(facade);
        {
            auto lease = runtime.world_raw_quarantine(0).acquire_world_lease();
            lease.world().set<EnvironmentModelRef>({&environment});
            add_submarine(lease.world(), 0).add<SimObject>();
            lease.world().get_mut<StableIdentityState>()->next_serial = 2;
        }
        environment.on_sample = [](int) { throw std::runtime_error("facade bathymetry fault"); };
        CHECK_THROWS_AS(facade.step_batch(), std::runtime_error);
        CHECK_FALSE(runtime.batch_healthy());
        CHECK_FALSE(runtime.batch_requires_host_recreate());
        CHECK_FALSE(runtime.world_healthy(0));
        CHECK(runtime.world_healthy(1));
        environment.on_sample = {};
        facade.reset_batch(BatchResetRequest{{42, 43}});
        CHECK(runtime.batch_healthy());
        CHECK_NOTHROW(facade.step_batch());
    }

    TEST_CASE("healthy scalar submarine continuation has no hidden motion history") {
        RuntimeFacade facade(1);
        {
            auto &kernel =
                runtime::facade::testing::RuntimeFacadeTestAccess::world_batch_runtime(facade)
                    .world_raw_quarantine(0);
            auto lease = kernel.acquire_world_lease();
            add_submarine(lease.world(), 0)
                .set_name("ScalarSubmarine")
                .add<SimObject>()
                .remove<SubmarineBathymetryPolicy>();
            lease.world().get_mut<StableIdentityState>()->next_serial = 2;
        }
        facade.step_batch();
        auto branch = facade.fork_native_branch(0, std::string(64, 'a'), 4);
        REQUIRE(branch != nullptr);
        for (int i = 0; i < 3; ++i) {
            const auto before = facade.native_snapshot_facts(0);
            REQUIRE(branch->step_pilot_actions({}));
            CHECK(facade.native_snapshot_facts(0) == before);
            facade.step_batch();
            CHECK(branch->snapshot_facts().state_digest ==
                  facade.native_snapshot_facts(0).state_digest);
        }
    }
}
