#include <doctest/doctest.h>

#include "components/basic/common.h"
#include "components/combat/common/weapon_common.h"
#include "components/systems/sensor.h"
#include "components/domains/ground/physiology/endurance_ground.h"
#include "core/engine/native_world_state_codec.h"
#include "core/engine/simulation_kernel.h"
#include "core/interfaces/unit_factory.h"

#include <nlohmann/json.hpp>

#include <cstdint>
#include <stdexcept>
#include <string>
#include <vector>

namespace {

std::vector<std::uint8_t> to_bytes(const std::string &text) {
    return {text.begin(), text.end()};
}

} // namespace

TEST_SUITE("native_world_state_codec") {

    TEST_CASE("world, RNG, clock, and scenario settings round-trip cleanly") {
        SimulationKernel source;
        SimulationKernel target;
        source.reset(71);
        target.reset(999);
        source.set_time_step(0.05);
        auto blue = source.spawn_unit(Side::Blue, "Aircraft", 100.0, 200.0, 5000.0, 0.0, 0.0, 0.0,
                                      0.0, 180.0, 0.0);
        REQUIRE(blue.is_valid());
        source.step();
        source.step();

        const std::string world = runtime::contracts::serialize_native_world_state(source);
        const std::string rng = runtime::contracts::serialize_native_rng_state(source);
        const std::string clock = runtime::contracts::serialize_native_clock_state(source, 2, 3);
        const std::string settings = runtime::contracts::serialize_native_scenario_settings(source);

        REQUIRE(runtime::contracts::restore_native_world_state(target, to_bytes(world)));
        REQUIRE(runtime::contracts::restore_native_rng_state(target, to_bytes(rng)));
        REQUIRE(runtime::contracts::restore_native_clock_state(target, to_bytes(clock)));
        REQUIRE(runtime::contracts::restore_native_scenario_settings(target, to_bytes(settings)));

        CHECK(nlohmann::json::parse(runtime::contracts::serialize_native_world_state(target)) ==
              nlohmann::json::parse(world));
        CHECK(runtime::contracts::serialize_native_rng_state(target) == rng);
        CHECK(runtime::contracts::serialize_native_clock_state(target, 2, 3) == clock);
        CHECK(runtime::contracts::serialize_native_scenario_settings(target) == settings);
    }

    TEST_CASE("RWR approach warnings rebind all entity references in the destination world") {
        using json = nlohmann::json;
        SimulationKernel source;
        SimulationKernel target;
        source.reset(71);
        target.reset(72);
        auto owner = source.spawn_unit(Side::Blue, "Aircraft", 0, 0, 5000, 0, 0, 0, 0, 0, 0);
        auto launcher = source.spawn_unit(Side::Red, "Aircraft", 1000, 0, 5000, 0, 0, 0, 0, 0, 0);
        auto inbound = source.spawn_unit(Side::Red, "Aircraft", 500, 0, 5000, 0, 0, 0, 0, 0, 0);
        REQUIRE(owner.is_valid());
        REQUIRE(launcher.is_valid());
        REQUIRE(inbound.is_valid());
        {
            auto lease = source.acquire_world_lease();
            lease.world().entity(launcher.id()).set_name("EWLauncher");
            lease.world().entity(inbound.id()).set_name("EWInbound");
            RWR rwr{};
            rwr.sensitivity_dbm = -82.0;
            rwr.detected_radar_ids = {launcher.id()};
            rwr.locking_radar_ids = {launcher.id()};
            rwr.missile_launch_source_ids = {launcher.id()};
            rwr.is_missile_launch = true;
            rwr.missile_approach_warnings = {{launcher.id(), inbound.id(), 37.5}};
            lease.world().entity(owner.id()).set_name("EWOwner").set<RWR>(rwr);
        }
        {
            auto lease = target.acquire_world_lease();
            for (int index = 0; index < 3; ++index) {
                REQUIRE(lease.world().entity().is_valid());
            }
        }
        const auto current = runtime::contracts::serialize_native_world_state(source);
        REQUIRE(runtime::contracts::restore_native_world_state(target, to_bytes(current)));
        REQUIRE(runtime::contracts::restore_native_world_state(target, to_bytes(current)));
        {
            auto lease = target.acquire_world_lease();
            const auto target_owner = lease.world().lookup("EWOwner");
            const auto target_launcher = lease.world().lookup("EWLauncher");
            const auto target_inbound = lease.world().lookup("EWInbound");
            REQUIRE(target_owner.is_valid());
            REQUIRE(target_launcher.is_valid());
            REQUIRE(target_inbound.is_valid());
            CHECK(target_launcher.id() != launcher.id());
            CHECK(target_inbound.id() != inbound.id());
            const auto *rwr = target_owner.get<RWR>();
            REQUIRE(rwr != nullptr);
            CHECK(rwr->sensitivity_dbm == -82.0);
            CHECK(rwr->is_missile_launch);
            REQUIRE(rwr->detected_radar_ids.size() == 1);
            CHECK(rwr->detected_radar_ids.front() == target_launcher.id());
            REQUIRE(rwr->locking_radar_ids.size() == 1);
            CHECK(rwr->locking_radar_ids.front() == target_launcher.id());
            REQUIRE(rwr->missile_launch_source_ids.size() == 1);
            CHECK(rwr->missile_launch_source_ids.front() == target_launcher.id());
            REQUIRE(rwr->missile_approach_warnings.size() == 1);
            const auto &warning = rwr->missile_approach_warnings.front();
            CHECK(warning.source_id == target_launcher.id());
            CHECK(warning.missile_id == target_inbound.id());
            CHECK(warning.bearing_deg == 37.5);
        }
        CHECK(json::parse(runtime::contracts::serialize_native_world_state(target)) ==
              json::parse(current));
    }

    TEST_CASE("Ground Endurance profile and state survive native world round-trip") {
        SimulationKernel source;
        SimulationKernel target;
        REQUIRE(source.load_database("examples/config/database"));
        const auto unit = source.spawn_unit(Side::Blue, "Ground_Infantry_Soldier_MVP", 10.0, 20.0,
                                            0.0, 90.0, 0.0, 0.0, 0.0, 0.0, 0.0);
        REQUIRE(unit.is_valid());
        GroundInfantryEnduranceProfile profile{};
        profile.max_stamina_units = 80.0;
        profile.initial_stamina_fraction = 0.5;
        profile.movement_cost_units_per_m = 0.75;
        profile.recovery_delay_s = 3.0;
        auto state = make_ground_infantry_endurance_state(profile);
        state.stamina_units = 17.25;
        state.recovery_timer_s = 1.5;
        state.work_rate_units_per_s = 2.25;
        state.effective_speed_scale = 0.6;
        state.exhausted = false;
        {
            auto lease = source.acquire_world_lease();
            lease.world()
                .entity(unit.id())
                .set_name("EnduranceFixture")
                .set<GroundInfantryEnduranceProfile>(profile)
                .set<GroundInfantryEnduranceState>(state)
                .set<GroundInfantryWorkSample>(
                    GroundInfantryWorkSample{.requested_speed_mps = 8.0,
                                             .applied_speed_mps = 4.8,
                                             .moved_distance_m = 4.8,
                                             .terrain_effort_multiplier = 1.35,
                                             .damage_mobility_scale = 0.4,
                                             .stance_code = 1,
                                             .command_active = true,
                                             .blocked = false});
        }
        const auto serialized = runtime::contracts::serialize_native_world_state(source);
        REQUIRE(target.load_database("examples/config/database"));
        REQUIRE(runtime::contracts::restore_native_world_state(target, to_bytes(serialized)));
        auto lease = target.acquire_world_lease();
        const auto restored = lease.world().lookup("EnduranceFixture");
        REQUIRE(restored.is_alive());
        const auto *restored_profile = restored.get<GroundInfantryEnduranceProfile>();
        const auto *restored_state = restored.get<GroundInfantryEnduranceState>();
        const auto *restored_sample = restored.get<GroundInfantryWorkSample>();
        REQUIRE(restored_profile != nullptr);
        REQUIRE(restored_state != nullptr);
        REQUIRE(restored_sample != nullptr);
        CHECK(restored_profile->max_stamina_units == doctest::Approx(80.0));
        CHECK(restored_profile->movement_cost_units_per_m == doctest::Approx(0.75));
        CHECK(restored_state->stamina_units == doctest::Approx(17.25));
        CHECK(restored_state->recovery_timer_s == doctest::Approx(1.5));
        CHECK(restored_state->effective_speed_scale == doctest::Approx(0.6));
        CHECK(restored_sample->applied_speed_mps == doctest::Approx(4.8));
        CHECK(restored_sample->damage_mobility_scale == doctest::Approx(0.4));
        CHECK(restored_sample->stance_code == 1);
        CHECK(restored_sample->command_active);
    }

    TEST_CASE("world serialization preserves identically named ChildOf station children across "
              "multiple aircraft without Flecs name collisions") {
        using json = nlohmann::json;
        const std::string db_path = "examples/config/database";
        SimulationKernel source;
        REQUIRE(source.load_database(db_path));
        source.reset(239);
        const auto blue = source.spawn_unit(Side::Blue, "F-16C_Block50", 0.0, 0.0, 1200.0, 0.0, 0.0,
                                            0.0, 0.0, 180.0, 0.0);
        const auto red = source.spawn_unit(Side::Red, "F-16C_Block50", 0.0, 8000.0, 1200.0, 180.0,
                                           0.0, 0.0, 0.0, -180.0, 0.0);
        REQUIRE(blue.is_valid());
        REQUIRE(red.is_valid());

        const std::string serialized = runtime::contracts::serialize_native_world_state(source);
        const auto parsed = json::parse(serialized);
        REQUIRE(parsed.contains("child_of"));
        CHECK(parsed.at("child_of").size() >= 4);

        std::size_t blue_station_children = 0;
        std::size_t red_station_children = 0;
        {
            auto lease = source.acquire_world_lease();
            lease.world().entity(blue.id()).children([&](flecs::entity child) {
                const char *cname = ecs_get_name(lease.world().c_ptr(), child.id());
                if (cname != nullptr && std::string(cname).find("F-16C_Block50_Stn_") == 0) {
                    ++blue_station_children;
                }
            });
            lease.world().entity(red.id()).children([&](flecs::entity child) {
                const char *cname = ecs_get_name(lease.world().c_ptr(), child.id());
                if (cname != nullptr && std::string(cname).find("F-16C_Block50_Stn_") == 0) {
                    ++red_station_children;
                }
            });
        }
        CHECK(blue_station_children >= 2);
        CHECK(red_station_children == blue_station_children);
        {
            auto lease = source.acquire_world_lease();
            const auto *blue_vref =
                lease.world().entity(blue.id()).get<AircraftVulnerabilityProfileRef>();
            const auto *red_vref =
                lease.world().entity(red.id()).get<AircraftVulnerabilityProfileRef>();
            if (blue_vref != nullptr && red_vref != nullptr) {
                CHECK(blue_vref->profile.get() == red_vref->profile.get());
            }
        }

        SimulationKernel target;
        REQUIRE(target.load_database(db_path));
        target.reset(999);
        REQUIRE(runtime::contracts::restore_native_world_state(target, to_bytes(serialized)));
        CHECK(json::parse(runtime::contracts::serialize_native_world_state(target)) == parsed);

        std::size_t restored_station_children = 0;
        {
            auto lease = target.acquire_world_lease();
            lease.world().query<SimObject, Munition>().each(
                [&](flecs::entity child, const SimObject &, const Munition &) {
                    const char *cname = ecs_get_name(lease.world().c_ptr(), child.id());
                    if (cname != nullptr && std::string(cname).find("F-16C_Block50_Stn_") == 0 &&
                        ecs_get_target(lease.world().c_ptr(), child.id(), EcsChildOf, 0) != 0) {
                        ++restored_station_children;
                    }
                });
        }
        CHECK(restored_station_children == blue_station_children + red_station_children);
    }

    TEST_CASE("world serialization clears destroyed entity track references while rejecting live "
              "non-SimObject escapes and fabricated ids") {
        using json = nlohmann::json;
        SimulationKernel source;
        source.reset(239);
        const auto blue = source.spawn_unit(Side::Blue, "Aircraft", 0.0, 0.0, 1200.0, 0.0, 0.0, 0.0,
                                            0.0, 180.0, 0.0);
        const auto ephemeral = source.spawn_unit(Side::Red, "Aircraft", 0.0, 5000.0, 1200.0, 180.0,
                                                 0.0, 0.0, 0.0, -180.0, 0.0);
        REQUIRE(blue.is_valid());
        REQUIRE(ephemeral.is_valid());
        Detection track{};
        track.target_id = ephemeral.id();
        track.range = 5000.0;
        track.signal_strength = 1.0;
        source.set_contact_list(blue.id(), {track});
        {
            auto lease = source.acquire_world_lease();
            lease.world().entity(ephemeral.id()).destruct();
        }

        const std::string serialized = runtime::contracts::serialize_native_world_state(source);
        SimulationKernel target;
        target.reset(999);
        REQUIRE(runtime::contracts::restore_native_world_state(target, to_bytes(serialized)));
        CHECK(json::parse(runtime::contracts::serialize_native_world_state(target)) ==
              json::parse(serialized));

        std::uint64_t non_sim_id = 0;
        {
            auto lease = source.acquire_world_lease();
            non_sim_id = lease.world().entity().id();
        }
        track.target_id = non_sim_id;
        source.set_contact_list(blue.id(), {track});
        CHECK_THROWS_AS((void)runtime::contracts::serialize_native_world_state(source),
                        std::runtime_error);

        track.target_id = 999999999ULL;
        source.set_contact_list(blue.id(), {track});
        CHECK_THROWS_AS((void)runtime::contracts::serialize_native_world_state(source),
                        std::runtime_error);
    }

    TEST_CASE("missile guidance and tracker state round-trips losslessly and rejects invalid "
              "payloads without mutation") {
        using json = nlohmann::json;
        SimulationKernel source;
        SimulationKernel target;
        source.reset(71);
        target.reset(999);

        const auto shooter = source.spawn_unit(Side::Blue, "Aircraft", 0.0, 0.0, 5000.0, 0.0, 0.0,
                                               0.0, 0.0, 180.0, 0.0);
        const auto foe = source.spawn_unit(Side::Red, "Aircraft", 0.0, 6000.0, 5000.0, 180.0, 0.0,
                                           0.0, 0.0, -180.0, 0.0);
        REQUIRE(shooter.is_valid());
        REQUIRE(foe.is_valid());

        {
            auto lease = source.acquire_world_lease();
            Missile m{};
            m.attacker_id = shooter.id();
            m.target_id = foe.id();
            m.active = true;
            m.pn_los_rate_source = 1;
            m.target_kinematics_estimator = 2;
            m.capture_guidance_mode = 0;
            m.target_tracker_alpha = 0.42;
            m.target_tracker_beta = 0.17;
            m.target_tracker_gamma = 0.05;
            m.guidance_previous_world_los_valid = true;
            m.guidance_previous_world_los_x = 0.1;
            m.guidance_previous_world_los_y = 0.9;
            m.guidance_previous_world_los_z = -0.2;
            m.guidance_previous_world_los_time_s = 12.5;
            m.target_measurement_fresh = true;
            m.target_measurement_rejected_nonmonotonic = true;
            m.target_duplicate_measurement_count = 3u;
            m.target_estimator_update_dt_s = 0.05;
            m.target_residual_x_m = 1.25;
            m.target_residual_y_m = -2.5;
            m.target_residual_z_m = 0.75;
            m.target_residual_norm_m = 2.8939592256975565;

            lease.world()
                .entity("TestMissileV5")
                .add<SimObject>()
                .set<Transform>({0.0, 500.0, 5000.0, 0.0, 0.0, 0.0})
                .set<Velocity>({0.0, 600.0, 0.0})
                .set<Alliance>({Side::Blue})
                .set<KeyEntity>({UnitType::Missile})
                .set<Missile>(m);
        }

        const std::string serialized = runtime::contracts::serialize_native_world_state(source);
        REQUIRE(runtime::contracts::restore_native_world_state(target, to_bytes(serialized)));
        {
            auto lease = target.acquire_world_lease();
            const auto restored_entity = lease.world().lookup("TestMissileV5");
            REQUIRE(restored_entity.is_valid());
            const auto *rm = restored_entity.get<Missile>();
            REQUIRE(rm != nullptr);
            CHECK(rm->pn_los_rate_source == 1);
            CHECK(rm->target_kinematics_estimator == 2);
            CHECK(rm->capture_guidance_mode == 0);
            CHECK(rm->target_tracker_alpha == doctest::Approx(0.42));
            CHECK(rm->target_tracker_beta == doctest::Approx(0.17));
            CHECK(rm->target_tracker_gamma == doctest::Approx(0.05));
            CHECK(rm->guidance_previous_world_los_valid);
            CHECK(rm->guidance_previous_world_los_x == doctest::Approx(0.1));
            CHECK(rm->guidance_previous_world_los_y == doctest::Approx(0.9));
            CHECK(rm->guidance_previous_world_los_z == doctest::Approx(-0.2));
            CHECK(rm->guidance_previous_world_los_time_s == doctest::Approx(12.5));
            CHECK(rm->target_measurement_fresh);
            CHECK(rm->target_measurement_rejected_nonmonotonic);
            CHECK(rm->target_duplicate_measurement_count == 3u);
            CHECK(rm->target_estimator_update_dt_s == doctest::Approx(0.05));
            CHECK(rm->target_residual_x_m == doctest::Approx(1.25));
            CHECK(rm->target_residual_y_m == doctest::Approx(-2.5));
            CHECK(rm->target_residual_z_m == doctest::Approx(0.75));
            CHECK(rm->target_residual_norm_m == doctest::Approx(2.8939592256975565));
        }

        // Invalid payload is rejected before mutating the target world.
        const std::string before_invalid = runtime::contracts::serialize_native_world_state(target);
        CHECK_FALSE(runtime::contracts::restore_native_world_state(target, to_bytes("{not-json")));
        CHECK(json::parse(runtime::contracts::serialize_native_world_state(target)) ==
              json::parse(before_invalid));
    }

} // TEST_SUITE
