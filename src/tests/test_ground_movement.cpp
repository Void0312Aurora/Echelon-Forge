#include "components/basic/common.h"
#include "components/command/mission_command.h"
#include "components/domains/ground/combat/damage_ground.h"
#include "components/domains/ground/ground_capabilities.h"
#include "components/domains/ground/physiology/endurance_ground.h"
#include "core/interfaces/environment_model.h"
#include "systems/domains/ground/endurance_system.h"
#include "systems/domains/ground/movement_system.h"
#include "systems/system_contribution_registry.h"
#include "components/combat/common/damage_common.h"

#include <doctest/doctest.h>
#include <flecs.h>

#include <cmath>
#include <limits>
#include <string>

namespace {

struct GroundMovementEnvironment final : IEnvironmentModel {
    bool passable = true;
    SurfaceType surface = SurfaceType::Concrete;
    double vegetation_density = 0.0;
    double slope_deg = 0.0;

    AtmosphericData get_atmosphere_at(double, double, double) override {
        return {1.225, 340.0, 101325.0, 288.15, {0.0, 0.0, 0.0}};
    }

    double get_terrain_elevation(double x, double y) override { return 0.1 * x + 0.2 * y; }

    double get_ground_slope_deg(double, double) override { return slope_deg; }

    bool check_line_of_sight(double, double, double, double, double, double) override {
        return true;
    }

    double get_weather_attenuation(double, double, double, double, double, double, int) override {
        return 0.0;
    }

    Vec3 get_sun_direction() override { return {0.0, 0.0, 1.0}; }

    TerrainCell get_terrain_at(double x, double y) override {
        return {get_terrain_elevation(x, y), surface, 1.0, 0.0, vegetation_density, 0.0};
    }

    void clear_zones() override {}

    void add_zone(const std::string &, double, double, double, double, double,
                  SurfaceType) override {}

    GroundTransitionObservation get_ground_transition_observation(double from_x, double from_y,
                                                                  double to_x,
                                                                  double to_y) override {
        GroundTransitionObservation observation{};
        observation.configured = true;
        observation.passable = passable;
        observation.destination_surface = get_terrain_at(to_x, to_y).type;
        observation.distance_m = std::hypot(to_x - from_x, to_y - from_y);
        return observation;
    }
};

struct GroundMovementRig {
    flecs::world world;
    GroundMovementEnvironment environment;
    flecs::entity unit;

    GroundMovementRig() {
        runtime::systems::register_default_component_contributions(world);
        world.set<EnvironmentModelRef>({&environment});
        register_ground_infantry_endurance_prepare_system(world);
        register_ground_infantry_movement_system(world);
        register_ground_infantry_endurance_commit_system(world);
        unit = world.entity()
                   .set<KeyEntity>({UnitType::Ground})
                   .add<GroundInfantryCapability>()
                   .set<Transform>({0.0, 0.0, 99.0, 123.0, 0.0, 0.0})
                   .set<Velocity>({0.0, 0.0, 0.0})
                   .set<MissionCommand>(MissionCommand{});
    }
};

} // namespace

TEST_SUITE("ground_movement") {
    TEST_CASE("move projects absolute terrain elevation and commanded heading") {
        GroundMovementRig rig;
        MissionCommand command{};
        command.active = true;
        command.cmd_heading_deg = 90.0;
        command.cmd_speed_mps = 10.0;
        command.ground_task_mode = GroundTaskMode::MoveStatic;
        rig.unit.set<MissionCommand>(command);

        rig.world.progress(1.0);

        const auto &transform = *rig.unit.get<Transform>();
        const auto &velocity = *rig.unit.get<Velocity>();
        CHECK(transform.x == doctest::Approx(10.0));
        CHECK(transform.y == doctest::Approx(0.0));
        CHECK(transform.z == doctest::Approx(1.0));
        CHECK(transform.heading == doctest::Approx(90.0));
        CHECK(velocity.vx == doctest::Approx(10.0));
        CHECK(velocity.vy == doctest::Approx(0.0));
    }

    TEST_CASE("explicit endurance constrains speed and consumes reserve") {
        GroundMovementRig rig;
        GroundInfantryEnduranceProfile profile{};
        profile.max_stamina_units = 1.0;
        profile.initial_stamina_fraction = 1.0;
        profile.movement_cost_units_per_m = 0.5;
        profile.recovery_rate_units_per_s = 0.0;
        profile.recovery_delay_s = 100.0;
        rig.unit.set<GroundInfantryEnduranceProfile>(profile);
        rig.unit.set<GroundInfantryEnduranceState>(make_ground_infantry_endurance_state(profile));
        rig.unit.set<GroundInfantryWorkSample>({});
        MissionCommand command{};
        command.active = true;
        command.cmd_heading_deg = 90.0;
        command.cmd_speed_mps = 2.0;
        command.ground_task_mode = GroundTaskMode::MoveStatic;
        rig.unit.set<MissionCommand>(command);

        rig.world.progress(1.0);

        const auto &state = *rig.unit.get<GroundInfantryEnduranceState>();
        CHECK(rig.unit.get<Velocity>()->vx == doctest::Approx(2.0));
        CHECK(state.stamina_units == doctest::Approx(0.0));
        CHECK(state.exhausted);

        rig.world.progress(1.0);
        CHECK(rig.unit.get<Velocity>()->vx == doctest::Approx(0.5));
    }

    TEST_CASE("damage mobility availability constrains applied speed") {
        GroundMovementRig rig;
        GroundInfantryEnduranceProfile profile{};
        profile.recovery_rate_units_per_s = 0.0;
        rig.unit.set<GroundInfantryEnduranceProfile>(profile);
        rig.unit.set<GroundInfantryEnduranceState>(make_ground_infantry_endurance_state(profile));
        rig.unit.set<GroundInfantryWorkSample>({});
        GroundPlatformDamageState damage{};
        damage.mobility_integrity = 0.8;
        damage.track_integrity = 0.5;
        rig.unit.set<GroundPlatformDamageState>(damage);
        MissionCommand command{};
        command.active = true;
        command.cmd_heading_deg = 90.0;
        command.cmd_speed_mps = 10.0;
        command.ground_task_mode = GroundTaskMode::MoveStatic;
        rig.unit.set<MissionCommand>(command);

        rig.world.progress(1.0);

        const auto &sample = *rig.unit.get<GroundInfantryWorkSample>();
        CHECK(sample.damage_mobility_scale == doctest::Approx(0.4));
        CHECK(sample.applied_speed_mps == doctest::Approx(4.0));
        CHECK(sample.moved_distance_m == doctest::Approx(4.0));
    }

    TEST_CASE("mobility kills stop translation with and without endurance") {
        for (const bool with_endurance : {false, true}) {
            for (int damage_case = 0; damage_case < 6; ++damage_case) {
                CAPTURE(with_endurance);
                CAPTURE(damage_case);
                GroundMovementRig rig;
                if (with_endurance) {
                    GroundInfantryEnduranceProfile profile{};
                    profile.recovery_rate_units_per_s = 0.0;
                    rig.unit.set<GroundInfantryEnduranceProfile>(profile);
                    rig.unit.set<GroundInfantryEnduranceState>(
                        make_ground_infantry_endurance_state(profile));
                    rig.unit.set<GroundInfantryWorkSample>({});
                }
                GroundPlatformDamageState ground_damage{};
                PlatformDamageState platform_damage{};
                if (damage_case == 0) {
                    ground_damage.mobility_kill = true;
                    rig.unit.set<GroundPlatformDamageState>(ground_damage);
                } else if (damage_case == 1) {
                    ground_damage.element_destroyed = true;
                    rig.unit.set<GroundPlatformDamageState>(ground_damage);
                } else if (damage_case == 2) {
                    platform_damage.mobility_kill = true;
                    rig.unit.set<PlatformDamageState>(platform_damage);
                } else if (damage_case == 3) {
                    platform_damage.mobility_capability = 0.25;
                    rig.unit.set<PlatformDamageState>(platform_damage);
                } else if (damage_case == 4) {
                    platform_damage.loss_state = PlatformLossState::Lost;
                    rig.unit.set<PlatformDamageState>(platform_damage);
                } else {
                    // An intact domain ledger must not mask the shared kill.
                    platform_damage.mobility_kill = true;
                    rig.unit.set<GroundPlatformDamageState>(ground_damage);
                    rig.unit.set<PlatformDamageState>(platform_damage);
                }
                MissionCommand command{};
                command.active = true;
                command.cmd_heading_deg = 90.0;
                command.cmd_speed_mps = 500.0;
                command.ground_task_mode = GroundTaskMode::MoveStatic;
                rig.unit.set<MissionCommand>(command);
                rig.unit.set<Velocity>({10.0, 20.0, 30.0});

                rig.world.progress(1.0);

                CHECK(rig.unit.get<Transform>()->x == doctest::Approx(0.0));
                CHECK(rig.unit.get<Transform>()->y == doctest::Approx(0.0));
                CHECK(rig.unit.get<Velocity>()->vx == doctest::Approx(0.0));
                CHECK(rig.unit.get<Velocity>()->vy == doctest::Approx(0.0));
                CHECK(rig.unit.get<Velocity>()->vz == doctest::Approx(0.0));
                if (with_endurance) {
                    const auto &sample = *rig.unit.get<GroundInfantryWorkSample>();
                    CHECK(sample.damage_mobility_scale == doctest::Approx(0.0));
                    CHECK(sample.applied_speed_mps == doctest::Approx(0.0));
                    CHECK(sample.moved_distance_m == doctest::Approx(0.0));
                }
            }
        }
    }

    TEST_CASE("shared mobility capability constrains speed without compounding domain damage") {
        GroundMovementRig rig;
        GroundPlatformDamageState ground_damage{};
        ground_damage.mobility_integrity = 0.8;
        ground_damage.track_integrity = 0.5;
        PlatformDamageState platform_damage{};
        platform_damage.mobility_capability = 0.6;
        rig.unit.set<GroundPlatformDamageState>(ground_damage);
        rig.unit.set<PlatformDamageState>(platform_damage);
        MissionCommand command{};
        command.active = true;
        command.cmd_heading_deg = 90.0;
        command.cmd_speed_mps = 10.0;
        command.ground_task_mode = GroundTaskMode::MoveStatic;
        rig.unit.set<MissionCommand>(command);

        rig.world.progress(1.0);
        CHECK(rig.unit.get<Velocity>()->vx == doctest::Approx(4.0));
        rig.unit.remove<GroundPlatformDamageState>();
        rig.world.progress(1.0);
        CHECK(rig.unit.get<Velocity>()->vx == doctest::Approx(6.0));
    }

    TEST_CASE("recovery starts only after the configured delay") {
        GroundMovementRig rig;
        GroundInfantryEnduranceProfile profile{};
        profile.max_stamina_units = 10.0;
        profile.movement_cost_units_per_m = 1.0;
        profile.recovery_rate_units_per_s = 2.0;
        profile.recovery_delay_s = 1.0;
        rig.unit.set<GroundInfantryEnduranceProfile>(profile);
        auto state = make_ground_infantry_endurance_state(profile);
        state.stamina_units = 4.0;
        rig.unit.set<GroundInfantryEnduranceState>(state);
        rig.unit.set<GroundInfantryWorkSample>({});

        rig.world.progress(0.5);
        CHECK(rig.unit.get<GroundInfantryEnduranceState>()->stamina_units == doctest::Approx(4.0));
        rig.world.progress(0.5);
        CHECK(rig.unit.get<GroundInfantryEnduranceState>()->stamina_units == doctest::Approx(4.0));
        rig.world.progress(0.5);
        CHECK(rig.unit.get<GroundInfantryEnduranceState>()->stamina_units == doctest::Approx(5.0));
    }

    TEST_CASE("terrain effort is recorded separately from terrain speed") {
        GroundMovementRig rig;
        rig.environment.surface = IEnvironmentModel::SurfaceType::SoftDirt;
        rig.environment.vegetation_density = 1.0;
        rig.environment.slope_deg = 30.0;
        GroundInfantryEnduranceProfile profile{};
        profile.max_stamina_units = 100.0;
        profile.movement_cost_units_per_m = 1.0;
        profile.recovery_rate_units_per_s = 0.0;
        rig.unit.set<GroundInfantryEnduranceProfile>(profile);
        rig.unit.set<GroundInfantryEnduranceState>(make_ground_infantry_endurance_state(profile));
        rig.unit.set<GroundInfantryWorkSample>({});
        MissionCommand command{};
        command.active = true;
        command.cmd_heading_deg = 90.0;
        command.cmd_speed_mps = 10.0;
        command.ground_task_mode = GroundTaskMode::MoveStatic;
        rig.unit.set<MissionCommand>(command);

        rig.world.progress(1.0);

        const auto &sample = *rig.unit.get<GroundInfantryWorkSample>();
        CHECK(sample.applied_speed_mps == doctest::Approx(10.0 * 0.75 * 0.50 * 0.75));
        CHECK(sample.terrain_effort_multiplier == doctest::Approx(1.35 * 1.50 * 1.25));
        CHECK(sample.moved_distance_m == doctest::Approx(sample.applied_speed_mps));
        CHECK(rig.unit.get<GroundInfantryEnduranceState>()->stamina_units ==
              doctest::Approx(100.0 - sample.moved_distance_m * sample.terrain_effort_multiplier));
    }

    TEST_CASE("blocked movement produces no distance work") {
        GroundMovementRig rig;
        rig.environment.passable = false;
        GroundInfantryEnduranceProfile profile{};
        profile.max_stamina_units = 10.0;
        profile.movement_cost_units_per_m = 1.0;
        profile.recovery_rate_units_per_s = 0.0;
        profile.recovery_delay_s = 100.0;
        rig.unit.set<GroundInfantryEnduranceProfile>(profile);
        rig.unit.set<GroundInfantryEnduranceState>(make_ground_infantry_endurance_state(profile));
        rig.unit.set<GroundInfantryWorkSample>({});
        MissionCommand command{};
        command.active = true;
        command.cmd_heading_deg = 90.0;
        command.cmd_speed_mps = 10.0;
        command.ground_task_mode = GroundTaskMode::MoveStatic;
        rig.unit.set<MissionCommand>(command);

        rig.world.progress(1.0);

        const auto &sample = *rig.unit.get<GroundInfantryWorkSample>();
        CHECK(sample.blocked);
        CHECK(sample.moved_distance_m == doctest::Approx(0.0));
        CHECK(rig.unit.get<GroundInfantryEnduranceState>()->stamina_units == doctest::Approx(10.0));
    }

    TEST_CASE("static hold preserves commanded crouch posture for endurance work") {
        GroundMovementRig rig;
        GroundInfantryEnduranceProfile profile{};
        profile.max_stamina_units = 10.0;
        profile.crouch_cost_units_per_s = 2.0;
        profile.recovery_rate_units_per_s = 0.0;
        rig.unit.set<GroundInfantryEnduranceProfile>(profile);
        rig.unit.set<GroundInfantryEnduranceState>(make_ground_infantry_endurance_state(profile));
        rig.unit.set<GroundInfantryWorkSample>({});
        MissionCommand command{};
        command.active = true;
        command.ground_task_mode = GroundTaskMode::OccupyStatic;
        command.stance = GroundStance::Crouch;
        rig.unit.set<MissionCommand>(command);
        rig.world.progress(1.0);
        const auto &sample = *rig.unit.get<GroundInfantryWorkSample>();
        CHECK(sample.stance_code == static_cast<int>(GroundStance::Crouch));
    }

    TEST_CASE("support hold preserves commanded prone posture for endurance work") {
        GroundMovementRig rig;
        GroundInfantryEnduranceProfile profile{};
        profile.max_stamina_units = 10.0;
        profile.prone_cost_units_per_s = 3.0;
        profile.recovery_rate_units_per_s = 0.0;
        rig.unit.set<GroundInfantryEnduranceProfile>(profile);
        rig.unit.set<GroundInfantryEnduranceState>(make_ground_infantry_endurance_state(profile));
        rig.unit.set<GroundInfantryWorkSample>({});
        MissionCommand command{};
        command.active = true;
        command.ground_task_mode = GroundTaskMode::SupportStatic;
        command.stance = GroundStance::Prone;
        rig.unit.set<MissionCommand>(command);
        rig.world.progress(1.0);
        const auto &sample = *rig.unit.get<GroundInfantryWorkSample>();
        CHECK(sample.stance_code == static_cast<int>(GroundStance::Prone));
    }

    TEST_CASE("static hold projects terrain without changing facing") {
        GroundMovementRig rig;
        rig.unit.set<Transform>({5.0, 2.0, 99.0, 37.0, 0.0, 0.0});
        MissionCommand command{};
        command.active = true;
        command.cmd_heading_deg = 180.0;
        command.cmd_speed_mps = 20.0;
        command.ground_task_mode = GroundTaskMode::OccupyStatic;
        rig.unit.set<MissionCommand>(command);

        rig.world.progress(1.0);

        const auto &transform = *rig.unit.get<Transform>();
        CHECK(transform.x == doctest::Approx(5.0));
        CHECK(transform.y == doctest::Approx(2.0));
        CHECK(transform.z == doctest::Approx(0.9));
        CHECK(transform.heading == doctest::Approx(37.0));
        CHECK(rig.unit.get<Velocity>()->vx == 0.0);
        CHECK(rig.unit.get<Velocity>()->vy == 0.0);
    }

    TEST_CASE("blocked move keeps position, updates requested facing, and grounds anchor") {
        GroundMovementRig rig;
        rig.environment.passable = false;
        rig.unit.set<Transform>({2.0, 3.0, 99.0, 37.0, 0.0, 0.0});
        MissionCommand command{};
        command.active = true;
        command.cmd_heading_deg = 225.0;
        command.cmd_speed_mps = 10.0;
        command.ground_task_mode = GroundTaskMode::MoveStatic;
        rig.unit.set<MissionCommand>(command);

        rig.world.progress(1.0);

        const auto &transform = *rig.unit.get<Transform>();
        CHECK(transform.x == doctest::Approx(2.0));
        CHECK(transform.y == doctest::Approx(3.0));
        CHECK(transform.z == doctest::Approx(0.8));
        CHECK(transform.heading == doctest::Approx(225.0));
        CHECK(rig.unit.get<Velocity>()->vx == 0.0);
        CHECK(rig.unit.get<Velocity>()->vy == 0.0);
    }

    TEST_CASE("authored ground max speed clamps below at and above limit and composes with "
              "stance terrain damage and mobility kill") {
        // Unauthored (0.0) preserves existing unconstrained command behavior.
        {
            GroundMovementRig rig;
            MissionCommand command{};
            command.active = true;
            command.cmd_heading_deg = 90.0;
            command.cmd_speed_mps = 12.0;
            command.ground_task_mode = GroundTaskMode::MoveStatic;
            rig.unit.set<MissionCommand>(command);
            rig.world.progress(1.0);
            CHECK(rig.unit.get<Velocity>()->vx == doctest::Approx(12.0));
        }

        // Below, at, and above authored max_speed_mps.
        for (const double cmd_speed : {2.5, 6.0, 18.0}) {
            CAPTURE(cmd_speed);
            GroundMovementRig rig;
            GroundInfantryCapability cap{};
            cap.max_speed_mps = 6.0;
            rig.unit.set<GroundInfantryCapability>(cap);
            MissionCommand command{};
            command.active = true;
            command.cmd_heading_deg = 90.0;
            command.cmd_speed_mps = cmd_speed;
            command.ground_task_mode = GroundTaskMode::MoveStatic;
            rig.unit.set<MissionCommand>(command);

            rig.world.progress(1.0);
            const double expected = std::min(cmd_speed, 6.0);
            CHECK(rig.unit.get<Velocity>()->vx == doctest::Approx(expected));
            CHECK(rig.unit.get<Transform>()->x == doctest::Approx(expected));
        }

        // Composes with stance, terrain, partial mobility damage, and mobility kill.
        {
            GroundMovementRig rig;
            GroundInfantryCapability cap{};
            cap.max_speed_mps = 6.0;
            rig.unit.set<GroundInfantryCapability>(cap);
            rig.environment.surface = IEnvironmentModel::SurfaceType::SoftDirt;
            GroundPlatformDamageState damage{};
            damage.mobility_integrity = 0.5;
            damage.track_integrity = 1.0;
            rig.unit.set<GroundPlatformDamageState>(damage);

            MissionCommand command{};
            command.active = true;
            command.cmd_heading_deg = 90.0;
            command.cmd_speed_mps = 20.0; // Clamped to 6.0 before multipliers
            command.ground_task_mode = GroundTaskMode::MoveStatic;
            command.stance = GroundStance::Crouch;
            rig.unit.set<MissionCommand>(command);

            rig.world.progress(1.0);
            const double surface_mult = ground_infantry_movement_detail::surface_speed_multiplier(
                IEnvironmentModel::SurfaceType::SoftDirt);
            const double stance_mult =
                ground_infantry_movement_detail::stance_speed_multiplier(GroundStance::Crouch);
            const double expected = 6.0 * surface_mult * stance_mult * 0.5;
            CHECK(rig.unit.get<Velocity>()->vx == doctest::Approx(expected));

            // Mobility kill stops motion even with authored max speed.
            damage.mobility_kill = true;
            rig.unit.set<GroundPlatformDamageState>(damage);
            rig.world.progress(1.0);
            CHECK(rig.unit.get<Velocity>()->vx == doctest::Approx(0.0));
        }

        // Invalid negative or non-finite max_speed_mps fails closed to 0.
        for (const double invalid_limit : {-3.0, std::numeric_limits<double>::quiet_NaN(),
                                           std::numeric_limits<double>::infinity()}) {
            CAPTURE(invalid_limit);
            GroundMovementRig rig;
            GroundInfantryCapability cap{};
            cap.max_speed_mps = invalid_limit;
            rig.unit.set<GroundInfantryCapability>(cap);
            MissionCommand command{};
            command.active = true;
            command.cmd_heading_deg = 90.0;
            command.cmd_speed_mps = 5.0;
            command.ground_task_mode = GroundTaskMode::MoveStatic;
            rig.unit.set<MissionCommand>(command);
            rig.world.progress(1.0);
            CHECK(rig.unit.get<Velocity>()->vx == doctest::Approx(0.0));
        }
    }
}
