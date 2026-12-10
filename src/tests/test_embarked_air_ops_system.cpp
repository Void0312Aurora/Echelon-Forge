#include "components/combat/common/damage_common.h"
#include "components/combat/health.h"
#include "components/systems/ew.h"
#include "components/systems/logistics.h"
#include "components/systems/sensor.h"
#include "systems/domains/naval/embarked_air_ops_system.h"
#include "systems/system_contribution_registry.h"
#include "systems/systems/logistics_system.h"
#include "systems/systems/track_manager_system.h"

#include <doctest/doctest.h>
#include <flecs.h>

#include <limits>

namespace {

struct EmbarkedRig {
    flecs::world world;
    flecs::entity host;
    flecs::entity helo;

    EmbarkedRig() {
        runtime::systems::register_default_component_contributions(world);
        register_embarked_air_ops_system(world);
        Sensor sensor{};
        sensor.scan_period = 1.0;
        sensor.track_memory_s = 2.0;
        helo = world.entity()
                   .set<Transform>({100.0, 200.0, 10.0, 90.0, 0.0, 0.0})
                   .set<Velocity>({})
                   .set<NavalCommandIntent>({})
                   .set<GroundState>({true, 10.0})
                   .set<MissionCommandControlState>({})
                   .set<MovementCommand>({})
                   .set<LaggedCommand>({})
                   .set<Sensor>(sensor)
                   .set<ContactList>({})
                   .set<TrackDatabase>({});
        EmbarkedAirOps ops{};
        ops.enabled = true;
        ops.active_helo_entity_id = helo.id();
        ops.relay_refresh_s = 0.5;
        host = world.entity()
                   .set<Transform>({100.0, 200.0, 10.0, 90.0, 0.0, 0.0})
                   .set<EmbarkedAirOps>(ops)
                   .set<NavalCommandIntent>({})
                   .set<TrackDatabase>({});
    }

    void order(int code, std::uint64_t target = 0) {
        NavalCommandIntent command{};
        command.active = true;
        command.command_code = code;
        command.assigned_target_id = target;
        command.embarked_helo_entity_id = helo.id();
        command.cmd_speed_mps = 45.0;
        host.set<NavalCommandIntent>(command);
    }

    void airborne() {
        host.get_mut<EmbarkedAirOps>()->helo_airborne = true;
        helo.get_mut<Transform>()->z = 190.0;
        helo.get_mut<GroundState>()->on_ground = false;
    }

    // Fixture steps are bounded to 0.1, 0.5 and 3.0 seconds before the Flecs conversion.
    void step(double dt = 0.5) { world.progress(static_cast<ecs_ftime_t>(dt)); }

    double time() const { return ecs_get_world_info(world.c_ptr())->world_time_total; }
};

SystemTrack hostile_track(std::uint64_t target, double stamp = 0.0) {
    SystemTrack track{};
    track.entity_id = target;
    track.track_id = target;
    track.x = 5000.0;
    track.y = 3000.0;
    track.main_source = TrackSource::Radar;
    track.local_source = TrackSource::Radar;
    track.classification = TrackClass::Hostile;
    track.status = TrackStatus::Confirmed;
    track.last_local_update_time = stamp;
    track.quality = 0.8;
    track.confidence = 0.8;
    return track;
}

} // namespace

TEST_SUITE("embarked_air_ops_system") {
    TEST_CASE("held launch is a single transition and releases ground and refuel controls") {
        EmbarkedRig rig;
        rig.order(31);
        SUBCASE("typed launch directive") {
            auto *command = rig.host.get_mut<NavalCommandIntent>();
            command->command_code = 0;
            command->launch_helo = true;
        }
        SUBCASE("legacy command code") {}

        auto *control = rig.helo.get_mut<MissionCommandControlState>();
        control->typed_air_control.ground_active = true;
        control->typed_air_control.throttle_active = true;
        control->typed_air_control.throttle_idle = true;
        control->typed_air_control.brake_amount = 1.0;
        rig.helo.set<ResupplyState>({20.0, true, true});
        rig.step();

        CHECK(rig.host.get<EmbarkedAirOps>()->helo_airborne);
        CHECK(rig.helo.get<NavalCommandIntent>()->active);
        CHECK_FALSE(rig.helo.get<GroundState>()->on_ground);
        CHECK_FALSE(rig.helo.has<ResupplyState>());
        control = rig.helo.get_mut<MissionCommandControlState>();
        CHECK(control->active);
        CHECK(control->lagged_active);
        CHECK_FALSE(control->typed_air_control.ground_active);
        CHECK_FALSE(control->typed_air_control.throttle_idle);
        CHECK(control->typed_air_control.brake_amount == 0.0);
        CHECK(rig.helo.get<Transform>()->x == doctest::Approx(220.0));
        CHECK(rig.helo.get<Transform>()->z == doctest::Approx(190.0));
        CHECK(rig.helo.get<Velocity>()->vx == doctest::Approx(45.0));

        rig.helo.set<Transform>({1200.0, 2300.0, 400.0, 35.0, 2.0, 3.0});
        rig.helo.set<Velocity>({12.0, 34.0, 5.0});
        rig.host.set<Transform>({500.0, 600.0, 10.0, 180.0, 0.0, 0.0});
        rig.step();
        CHECK(rig.helo.get<Transform>()->x == 1200.0);
        CHECK(rig.helo.get<Transform>()->y == 2300.0);
        CHECK(rig.helo.get<Transform>()->z == 400.0);
        CHECK(rig.helo.get<Transform>()->heading == 35.0);
        CHECK(rig.helo.get<Velocity>()->vx == 12.0);
        CHECK(rig.helo.get<Velocity>()->vy == 34.0);
        CHECK(rig.helo.get<Velocity>()->vz == 5.0);
        CHECK(rig.helo.get<MissionCommandControlState>()->target_heading_deg == 90.0);
    }

    TEST_CASE("launch removes the old base-refuel connection before logistics runs") {
        EmbarkedRig rig;
        register_logistics_system(rig.world);
        FuelSystem fuel{};
        fuel.internal_fuel_kg = 25.0;
        fuel.max_internal_fuel_kg = 100.0;
        rig.helo.set<FuelSystem>(fuel).set<ResupplyState>({20.0, true, true});
        rig.order(31);
        rig.step();
        CHECK_FALSE(rig.helo.has<ResupplyState>());
        CHECK(rig.helo.get<FuelSystem>()->internal_fuel_kg == 25.0);
        rig.step();
        CHECK(rig.helo.get<FuelSystem>()->internal_fuel_kg == 25.0);
    }

    TEST_CASE("recovery waits for the configured three-dimensional envelope") {
        EmbarkedRig rig;
        rig.airborne();
        rig.order(32);
        SUBCASE("typed recovery directive") {
            auto *command = rig.host.get_mut<NavalCommandIntent>();
            command->command_code = 0;
            command->recover_helo = true;
        }
        SUBCASE("legacy command code") {}
        rig.helo.set<Transform>({1100.0, 200.0, 190.0, 35.0, 0.0, 0.0});
        rig.helo.set<Velocity>({10.0, 20.0, 0.0});
        rig.step();
        CHECK(rig.host.get<EmbarkedAirOps>()->helo_airborne);
        CHECK(rig.helo.get<Transform>()->x == 1100.0);
        CHECK(rig.helo.get<Velocity>()->vx == 10.0);

        // Horizontal proximity alone is insufficient.
        rig.helo.set<Transform>({100.0, 200.0, 261.0, 35.0, 0.0, 0.0});
        rig.step();
        CHECK(rig.host.get<EmbarkedAirOps>()->helo_airborne);
        CHECK(rig.helo.get<Transform>()->z == 261.0);
        // Exactly the configured radius is admitted.
        rig.helo.get_mut<Transform>()->z = 260.0;
        rig.step();
        CHECK_FALSE(rig.host.get<EmbarkedAirOps>()->helo_airborne);
        CHECK(rig.helo.get<Transform>()->x == 100.0);
        CHECK(rig.helo.get<Transform>()->z == 10.0);
        CHECK(rig.helo.get<Velocity>()->vx == 0.0);
        CHECK(rig.helo.get<Velocity>()->vy == 0.0);
        CHECK(rig.helo.get<GroundState>()->on_ground);
        CHECK_FALSE(rig.helo.get<NavalCommandIntent>()->active);
    }

    TEST_CASE(
        "small recovery envelope observes incoming deck approach before altitude maintenance") {
        EmbarkedRig rig;
        rig.airborne();
        rig.order(32);
        SUBCASE("legacy recovery") {}
        SUBCASE("typed recovery") {
            auto *command = rig.host.get_mut<NavalCommandIntent>();
            command->command_code = 0;
            command->recover_helo = true;
        }
        rig.host.get_mut<Transform>()->z = 0;
        rig.host.get_mut<EmbarkedAirOps>()->recover_range_m = 50;
        rig.helo.set<Transform>({100, 200, 51});
        rig.step();
        CHECK(rig.host.get<EmbarkedAirOps>()->helo_airborne);
        rig.helo.set<Transform>({100, 200, 50});
        rig.step();
        CHECK_FALSE(rig.host.get<EmbarkedAirOps>()->helo_airborne);
        CHECK(rig.helo.get<Transform>()->z == 0);
        CHECK(rig.helo.get<GroundState>()->on_ground);
    }

    TEST_CASE("invalid recovery envelopes do not snap the helicopter") {
        for (double range : {-1.0, std::numeric_limits<double>::quiet_NaN(),
                             std::numeric_limits<double>::infinity()}) {
            EmbarkedRig rig;
            rig.airborne();
            rig.order(32);
            rig.host.get_mut<EmbarkedAirOps>()->recover_range_m = range;
            rig.step();
            CHECK(rig.host.get<EmbarkedAirOps>()->helo_airborne);
            CHECK(rig.helo.get<Transform>()->z == 190.0);
        }
    }

    TEST_CASE("recovery clears sortie contacts and warning state without repair or replenishment") {
        EmbarkedRig rig;
        rig.airborne();
        rig.order(32);
        rig.helo.get_mut<TrackDatabase>()->tracks.push_back(hostile_track(123));
        rig.helo.get_mut<TrackDatabase>()->tentative_tracks.push_back(hostile_track(456));
        rig.helo.get_mut<ContactList>()->contacts.push_back(Detection{});
        RWR warning{};
        warning.detected_radar_ids = {11};
        warning.locking_radar_ids = {12};
        warning.missile_launch_source_ids = {13};
        warning.is_missile_launch = true;
        warning.missile_approach_warnings.push_back({13, 14, 15.0});
        rig.helo.set<RWR>(warning);
        rig.helo.set<Health>({42.0, 100.0});
        PlatformDamageState damage{};
        damage.mobility_capability = 0.4;
        damage.mobility_kill = true;
        rig.helo.set<PlatformDamageState>(damage);
        FuelSystem fuel{};
        fuel.internal_fuel_kg = 25.0;
        fuel.max_internal_fuel_kg = 100.0;
        rig.helo.set<FuelSystem>(fuel);
        set_compatibility_autopilot_movement_command(rig.helo, 35.0, 45.0, 190.0);
        rig.step();

        CHECK(rig.helo.get<TrackDatabase>()->tracks.empty());
        CHECK(rig.helo.get<TrackDatabase>()->tentative_tracks.empty());
        CHECK(rig.helo.get<ContactList>()->contacts.empty());
        const auto *rwr = rig.helo.get<RWR>();
        CHECK(rwr->detected_radar_ids.empty());
        CHECK(rwr->locking_radar_ids.empty());
        CHECK(rwr->missile_launch_source_ids.empty());
        CHECK(rwr->missile_approach_warnings.empty());
        CHECK_FALSE(rwr->is_missile_launch);
        CHECK_FALSE(rig.helo.get<MissionCommandControlState>()->active);
        CHECK_FALSE(rig.helo.get<MissionCommandControlState>()->lagged_active);
        CHECK_FALSE(rig.helo.get<MovementCommand>()->active);
        CHECK_FALSE(rig.helo.get<LaggedCommand>()->active);
        CHECK(rig.helo.get<Health>()->current_hp == 42.0);
        CHECK(rig.helo.get<PlatformDamageState>()->mobility_capability == 0.4);
        CHECK(rig.helo.get<PlatformDamageState>()->mobility_kill);
        CHECK(rig.helo.get<FuelSystem>()->internal_fuel_kg == 25.0);
        CHECK_FALSE(rig.helo.has<ResupplyState>());

        // Held recovery is idempotent; the stowed token follows a moving host.
        rig.host.get_mut<Transform>()->x += 50.0;
        rig.step();
        CHECK(rig.helo.get<Transform>()->x == rig.host.get<Transform>()->x);
        CHECK(rig.helo.get<Health>()->current_hp == 42.0);
        rig.order(31);
        rig.step();
        CHECK(rig.host.get<EmbarkedAirOps>()->helo_airborne);
        CHECK_FALSE(rig.helo.get<GroundState>()->on_ground);
    }

    TEST_CASE("OTH relay requires airborne confirmed hostile recent local evidence") {
        EmbarkedRig rig;
        rig.airborne();
        rig.order(33, 123);
        rig.helo.get_mut<TrackDatabase>()->tracks.push_back(hostile_track(123));
        SUBCASE("stowed") {
            rig.host.get_mut<EmbarkedAirOps>()->helo_airborne = false;
        }
        SUBCASE("friendly") {
            rig.helo.get_mut<TrackDatabase>()->tracks[0].classification = TrackClass::Friendly;
        }
        SUBCASE("neutral") {
            rig.helo.get_mut<TrackDatabase>()->tracks[0].classification = TrackClass::Neutral;
        }
        SUBCASE("unknown") {
            rig.helo.get_mut<TrackDatabase>()->tracks[0].classification = TrackClass::Unknown;
        }
        SUBCASE("tentative") {
            rig.helo.get_mut<TrackDatabase>()->tracks[0].status = TrackStatus::Tentative;
        }
        SUBCASE("coasted") {
            rig.helo.get_mut<TrackDatabase>()->tracks[0].status = TrackStatus::Coasted;
        }
        SUBCASE("stale") {
            rig.helo.get_mut<TrackDatabase>()->tracks[0].last_local_update_time = -10.0;
        }
        SUBCASE("future timestamp") {
            rig.helo.get_mut<TrackDatabase>()->tracks[0].last_local_update_time = 10.0;
        }
        SUBCASE("datalink-only evidence") {
            auto &track = rig.helo.get_mut<TrackDatabase>()->tracks[0];
            track.local_source = TrackSource::None;
            track.last_local_update_time = -1.0;
            track.last_datalink_update_time = 0.0;
        }
        rig.step();
        CHECK(rig.host.get<TrackDatabase>()->tracks.empty());
    }

    TEST_CASE("OTH relay selects the eligible duplicate and timestamps receiver evidence only") {
        EmbarkedRig rig;
        rig.airborne();
        rig.order(33, 123);
        auto bad = hostile_track(123);
        bad.classification = TrackClass::Friendly;
        bad.x = -999.0;
        auto good = hostile_track(123);
        good.time_since_update = 0.25;
        rig.helo.get_mut<TrackDatabase>()->tracks = {bad, good};
        rig.step();
        const auto *db = rig.host.get<TrackDatabase>();
        REQUIRE(db->tracks.size() == 1);
        CHECK(db->tracks[0].x == good.x);
        CHECK(db->tracks[0].classification == TrackClass::Hostile);
        CHECK(db->tracks[0].main_source == TrackSource::DataLink);
        CHECK(db->tracks[0].local_source == TrackSource::None);
        CHECK(db->tracks[0].last_local_update_time == -1.0);
        CHECK(db->tracks[0].last_datalink_update_time == rig.time());
        CHECK(db->tracks[0].time_since_update == 0.0);
        CHECK(rig.helo.get<NavalCommandIntent>()->last_relay_refresh_time_s == rig.time());
        const double received_at = db->tracks[0].last_datalink_update_time;
        rig.step(0.1);
        CHECK(rig.host.get<TrackDatabase>()->tracks[0].last_datalink_update_time == received_at);
        // No new local scan: the old confirmed row must not renew support forever.
        rig.step(3.0);
        CHECK(rig.host.get<TrackDatabase>()->tracks.size() == 1);
        CHECK(rig.host.get<TrackDatabase>()->tracks[0].last_datalink_update_time == received_at);
    }

    TEST_CASE("OTH relay preserves receiver local provenance and does not alias zero track ids") {
        EmbarkedRig rig;
        rig.airborne();
        rig.order(33, 123);
        auto incoming = hostile_track(123);
        incoming.track_id = 0;
        rig.helo.get_mut<TrackDatabase>()->tracks = {incoming};
        auto unrelated = hostile_track(456);
        unrelated.track_id = 0;
        rig.host.get_mut<TrackDatabase>()->tracks = {unrelated};
        rig.step();
        REQUIRE(rig.host.get<TrackDatabase>()->tracks.size() == 2);
        CHECK(rig.host.get<TrackDatabase>()->tracks[0].entity_id == 456);
        auto *db = rig.host.get_mut<TrackDatabase>();
        db->tracks[1].local_source = TrackSource::Sonar;
        db->tracks[1].last_local_update_time = rig.time();
        rig.step();
        REQUIRE(rig.host.get<TrackDatabase>()->tracks.size() == 2);
        CHECK(rig.host.get<TrackDatabase>()->tracks[1].local_source == TrackSource::Sonar);
        CHECK(rig.host.get<TrackDatabase>()->tracks[1].last_local_update_time == 0.5);
    }

    TEST_CASE("stale relay support ages out through the actual track manager") {
        EmbarkedRig rig;
        rig.airborne();
        rig.order(33, 123);
        rig.helo.get_mut<TrackDatabase>()->tracks = {hostile_track(123)};
        rig.step();
        REQUIRE(rig.host.get<TrackDatabase>()->tracks.size() == 1);
        // Add only the real track manager, not a second sensor/datalink relay fixture.
        rig.host.set<ContactList>({}).set<Sensor>(*rig.helo.get<Sensor>());
        register_track_manager_system(rig.world);
        for (int i = 0; i < 24; ++i) {
            rig.step();
        }
        CHECK(rig.host.get<TrackDatabase>()->tracks.empty());
    }
}
