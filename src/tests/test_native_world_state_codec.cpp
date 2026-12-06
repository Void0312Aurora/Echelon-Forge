#include <doctest/doctest.h>

#include "components/basic/common.h"
#include "components/physics/control_law.h"
#include "components/physics/dynamics.h"
#include "components/physics/forces.h"
#include "components/systems/logistics.h"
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

    TEST_CASE("flight recovery ownership and airborne contact history survive native restore") {
        SimulationKernel source;
        SimulationKernel target;
        const auto unit = source.spawn_unit(Side::Blue, "Aircraft", 0.0, 0.0, 5000.0, 0.0, 0.0, 0.0,
                                            0.0, 200.0, 0.0);
        REQUIRE(unit.is_valid());
        {
            auto lease = source.acquire_world_lease();
            auto body = lease.world().entity(unit.id());
            body.set_name("FlightRecoveryFixture");
            PilotAction pilot{};
            pilot.active = true;
            pilot.stick_roll = 0.6;
            body.set<PilotAction>(pilot);
        }
        REQUIRE(source.run_exact_stage_direct("FlightControl"));
        REQUIRE(source.run_exact_stage_direct("GroundContact"));
        const auto snapshot = runtime::contracts::serialize_native_world_state(source);
        REQUIRE(runtime::contracts::restore_native_world_state(target, to_bytes(snapshot)));
        auto lease = target.acquire_world_lease();
        auto body = lease.world().lookup("FlightRecoveryFixture");
        REQUIRE(body.is_alive());
        REQUIRE(body.get<ControlLawState>() != nullptr);
        REQUIRE(body.get<GroundState>() != nullptr);
        CHECK(body.get<ControlLawState>()->manual_control_active);
        CHECK(body.get<GroundState>()->has_been_airborne);
        PilotAction neutral{};
        neutral.active = true;
        body.set<PilotAction>(neutral);
        REQUIRE(target.run_exact_stage_direct("FlightControl"));
        CHECK(body.get<ControlLawState>()->manual_control_active);
        // Zero sink at first contact still counts as airborne touchdown after restore.
        body.get_mut<LandingGear>()->extension_state = 0.0;
        body.set<Transform>({0.0, 0.0, 0.0, 0.0, 0.0, 0.0});
        body.set<Velocity>({0.0, 20.0, 0.0});
        body.set<ForceAccumulator>({0.0, 0.0, -100000.0, 0.0, 0.0, 0.0});
        REQUIRE(target.run_exact_stage_direct("GroundContact"));
        CHECK(body.get<GroundState>()->lifecycle == GroundImpactLifecycle::CrashedWreck);
        CHECK(body.get<GearState>()->collapsed);
    }

    TEST_CASE("older reflected flight states default new ownership and airborne history to false") {
        SimulationKernel source;
        SimulationKernel target;
        const auto unit = source.spawn_unit(Side::Blue, "Aircraft", 0, 0, 5000, 0, 0, 0, 0, 200, 0);
        REQUIRE(unit.is_valid());
        {
            auto lease = source.acquire_world_lease();
            auto body = lease.world().entity(unit.id());
            body.set_name("OldFlightState");
            body.set<ControlLawState>({});
            GroundState ground{};
            body.set<GroundState>(ground);
        }
        auto snapshot =
            nlohmann::json::parse(runtime::contracts::serialize_native_world_state(source));
        int removed = 0;
        const auto strip = [&](auto &&self, nlohmann::json &node) -> void {
            if (node.is_object()) {
                removed += node.erase("manual_control_active");
                removed += node.erase("has_been_airborne");
                for (auto &entry : node.items())
                    self(self, entry.value());
            } else if (node.is_array()) {
                for (auto &entry : node)
                    self(self, entry);
            }
        };
        strip(strip, snapshot);
        CHECK(removed >= 2);
        REQUIRE(runtime::contracts::restore_native_world_state(target, to_bytes(snapshot.dump())));
        auto lease = target.acquire_world_lease();
        auto body = lease.world().lookup("OldFlightState");
        REQUIRE(body.is_alive());
        REQUIRE(body.get<ControlLawState>() != nullptr);
        REQUIRE(body.get<GroundState>() != nullptr);
        CHECK_FALSE(body.get<ControlLawState>()->manual_control_active);
        CHECK_FALSE(body.get<GroundState>()->has_been_airborne);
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

} // TEST_SUITE
