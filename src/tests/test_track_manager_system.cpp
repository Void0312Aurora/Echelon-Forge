// Track manager behaviour when a contact outlives its target.
//
// A contact list (or a data-link report) can name an entity that was destroyed
// earlier in the same step, for example by a CIWS intercept. Debug flecs asserts
// `ecs_is_alive` on `get`, so every target lookup in the track manager must check
// liveness first; a dead target classifies the track as Unknown.

#include "components/basic/common.h"
#include "components/systems/sensor.h"
#include "components/systems/track_management.h"
#include "systems/system_contribution_registry.h"
#include "systems/systems/track_manager_system.h"

#include <doctest/doctest.h>
#include <flecs.h>

#include <cstdint>

namespace {

Detection contact_for(std::uint64_t target_id, double timestamp = 1.0) {
    Detection detection{};
    detection.target_id = target_id;
    detection.range = 1500.0;
    detection.bearing = 0.0;
    detection.elevation = 0.0;
    detection.signal_strength = 1.0;
    detection.local_sensor_hit = true;
    // Fresh relative to the current tick, so the manager opens/updates a track.
    detection.timestamp = timestamp;
    return detection;
}

void set_contact(flecs::entity owner, std::uint64_t target_id, double timestamp = 1.0) {
    ContactList contacts{};
    contacts.contacts.push_back(contact_for(target_id, timestamp));
    owner.set<ContactList>(contacts);
}

} // namespace

TEST_SUITE("track_manager_system") {

    TEST_CASE("a contact naming a destroyed target opens an Unknown track") {
        flecs::world world;
        runtime::systems::register_default_component_contributions(world);
        register_track_manager_system(world);

        auto target = world.entity().set<Alliance>({Side::Red});
        const std::uint64_t target_id = target.id();
        target.destruct();
        REQUIRE_FALSE(world.entity(target_id).is_alive());

        auto owner = world.entity()
                         .set<Alliance>({Side::Blue})
                         .set<Transform>({0.0, 0.0, 0.0, 0.0, 0.0, 0.0})
                         .set<ContactList>(ContactList{})
                         .set<Sensor>(Sensor{})
                         .set<TrackDatabase>(TrackDatabase{});
        set_contact(owner, target_id);

        world.progress(1.0);

        const TrackDatabase *db = owner.get<TrackDatabase>();
        REQUIRE(db != nullptr);
        REQUIRE(db->tentative_tracks.size() == 1);
        CHECK(db->tentative_tracks[0].entity_id == target_id);
        CHECK(db->tentative_tracks[0].classification == TrackClass::Unknown);
    }

    TEST_CASE("confirmed track coasts and drops after local sensor loss") {
        flecs::world world;
        runtime::systems::register_default_component_contributions(world);
        register_track_manager_system(world);

        auto target = world.entity().set<Alliance>({Side::Red});
        auto owner = world.entity()
                         .set<Alliance>({Side::Blue})
                         .set<Transform>({0.0, 0.0, 0.0, 0.0, 0.0, 0.0})
                         .set<ContactList>(ContactList{})
                         .set<Sensor>(Sensor{})
                         .set<TrackDatabase>(TrackDatabase{});
        auto *sensor = owner.get_mut<Sensor>();
        REQUIRE(sensor != nullptr);
        sensor->confirm_hits_m = 2;
        sensor->confirm_window_n = 3;
        sensor->scan_period = 0.5;
        sensor->track_memory_s = 1.0;
        set_contact(owner, target.id(), 0.5);

        world.progress(0.5);
        auto *db = owner.get_mut<TrackDatabase>();
        REQUIRE(db != nullptr);
        REQUIRE(db->tentative_tracks.size() == 1);
        CHECK(track_usability_for(db->tentative_tracks.front()) == TrackUsability::None);

        set_contact(owner, target.id(), 1.0);
        world.progress(0.5);
        REQUIRE(db->tracks.size() == 1);
        CHECK(db->tracks.front().status == TrackStatus::Confirmed);
        CHECK(track_is_tactically_usable(db->tracks.front()));

        owner.set<ContactList>(ContactList{});
        world.progress(2.0);
        REQUIRE(db->tracks.size() == 1);
        CHECK(db->tracks.front().status == TrackStatus::Coasted);
        CHECK(track_usability_for(db->tracks.front()) == TrackUsability::Advisory);

        world.progress(10.0);
        CHECK(db->tracks.empty());
    }

    TEST_CASE("referenced entity alliance is the live alliance or none") {
        flecs::world world;
        runtime::systems::register_default_component_contributions(world);

        auto live = world.entity().set<Alliance>({Side::Red});
        const Alliance *live_alliance = referenced_entity_alliance(world, live.id());
        REQUIRE(live_alliance != nullptr);
        CHECK(live_alliance->side == Side::Red);

        const std::uint64_t dead_id = live.id();
        live.destruct();
        CHECK(referenced_entity_alliance(world, dead_id) == nullptr);
    }

    TEST_CASE("kinematic association decouples track IDs from truth IDs and handles close "
              "formation crossing") {
        flecs::world world;
        runtime::systems::register_default_component_contributions(world);
        register_track_manager_system(world);

        auto t1 = world.entity().set<Alliance>({Side::Red});
        auto t2 = world.entity().set<Alliance>({Side::Red});
        TrackDatabase cfg{};
        cfg.kinematic_association_enabled = true;
        cfg.independent_iff_nctr_enabled = true;
        cfg.association_pos_sigma_m = 300.0;
        cfg.association_gate_mahalanobis_sq = 9.0;
        cfg.nctr_max_range_m = 30000.0;
        cfg.nctr_confirm_observations = 2;

        Sensor sensor{};
        sensor.confirm_hits_m = 2;
        sensor.confirm_window_n = 3;
        sensor.scan_period = 0.5;
        sensor.track_memory_s = 10.0;

        auto owner = world.entity()
                         .set<Alliance>({Side::Blue})
                         .set<Transform>({0.0, 0.0, 0.0, 0.0, 0.0, 0.0})
                         .set<ContactList>(ContactList{})
                         .set<Sensor>(sensor)
                         .set<TrackDatabase>(cfg);

        auto make_det = [](std::uint64_t truth_id, double range, double bearing, double ts) {
            Detection d{};
            d.target_id = truth_id;
            d.range = range;
            d.bearing = bearing;
            d.elevation = 0.0;
            d.signal_strength = 1.0;
            d.sensor_type = static_cast<int>(SensorType::Radar);
            d.local_sensor_hit = true;
            d.timestamp = ts;
            return d;
        };

        // Frame 1 (t=0.5): two well-separated targets open local tracks with independent IDs.
        {
            ContactList list{};
            list.contacts.push_back(make_det(t1.id(), 10000.0, -10.0, 0.5));
            list.contacts.push_back(make_det(t2.id(), 10000.0, 10.0, 0.5));
            owner.set<ContactList>(list);
            world.progress(0.5);
        }
        const auto *db = owner.get<TrackDatabase>();
        REQUIRE(db != nullptr);
        REQUIRE(db->tentative_tracks.size() == 2);
        CHECK(db->tentative_tracks[0].entity_id == 0);
        CHECK(db->tentative_tracks[1].entity_id == 0);
        CHECK(db->tentative_tracks[0].track_id != t1.id());
        CHECK(db->tentative_tracks[1].track_id != t2.id());
        CHECK(db->tentative_tracks[0].provenance_entity_id == t1.id());
        CHECK(db->tentative_tracks[0].classification == TrackClass::Unknown);
        CHECK(db->tentative_tracks[0].id_state == TrackIdentificationState::NCTRSuspectHostile);

        // Frame 2 (t=1.0): second radar observation within NCTR range confirms both tracks
        // purely via kinematic gating (even with swapped/opaque truth IDs).
        {
            ContactList list{};
            list.contacts.push_back(make_det(999991, 9950.0, -9.8, 1.0));
            list.contacts.push_back(make_det(999992, 9950.0, 9.8, 1.0));
            owner.set<ContactList>(list);
            world.progress(0.5);
        }
        REQUIRE(db->tracks.size() == 2);
        CHECK(db->tracks[0].status == TrackStatus::Confirmed);
        CHECK(db->tracks[0].entity_id == 0);
        CHECK(db->tracks[0].id_state == TrackIdentificationState::NCTRConfirmedHostile);
        CHECK(db->tracks[0].classification == TrackClass::Hostile);
        CHECK(db->tracks[0].iff_known);

        // Frame 3 (t=1.5): close-formation crossing where two targets converge inside gate
        // triggers Ambiguous identification state instead of silently trusting truth Alliance.
        auto *db_mut = owner.get_mut<TrackDatabase>();
        db_mut->tracks[0].x = 0.0;
        db_mut->tracks[0].y = 10000.0;
        db_mut->tracks[0].vx = 0.0;
        db_mut->tracks[0].vy = 0.0;
        db_mut->tracks[1].x = 120.0;
        db_mut->tracks[1].y = 10000.0;
        db_mut->tracks[1].vx = 0.0;
        db_mut->tracks[1].vy = 0.0;
        {
            ContactList list{};
            list.contacts.push_back(make_det(t1.id(), 10000.0, 0.2, 1.5));
            list.contacts.push_back(make_det(t2.id(), 10000.0, 0.5, 1.5));
            owner.set<ContactList>(list);
            world.progress(0.5);
        }
        REQUIRE(db->tracks.size() == 2);
        CHECK(db->tracks[0].id_state == TrackIdentificationState::Ambiguous);
        CHECK(db->tracks[0].classification == TrackClass::Unknown);
        CHECK_FALSE(db->tracks[0].iff_known);
    }

    TEST_CASE("independent IFF/NCTR keeps out-of-range targets Unknown until DataLink or NCTR") {
        flecs::world world;
        runtime::systems::register_default_component_contributions(world);
        register_track_manager_system(world);

        auto far_enemy = world.entity().set<Alliance>({Side::Red});
        TrackDatabase cfg{};
        cfg.kinematic_association_enabled = true;
        cfg.independent_iff_nctr_enabled = true;
        cfg.nctr_max_range_m = 20000.0;
        cfg.nctr_confirm_observations = 2;

        Sensor sensor{};
        sensor.confirm_hits_m = 1;
        sensor.confirm_window_n = 1;
        sensor.scan_period = 0.5;
        sensor.track_memory_s = 10.0;

        auto owner = world.entity()
                         .set<Alliance>({Side::Blue})
                         .set<Transform>({0.0, 0.0, 0.0, 0.0, 0.0, 0.0})
                         .set<ContactList>(ContactList{})
                         .set<Sensor>(sensor)
                         .set<TrackDatabase>(cfg);

        Detection far_det{};
        far_det.target_id = far_enemy.id();
        far_det.range = 60000.0; // Beyond nctr_max_range_m
        far_det.bearing = 0.0;
        far_det.sensor_type = static_cast<int>(SensorType::Radar);
        far_det.local_sensor_hit = true;
        far_det.timestamp = 0.5;
        ContactList list{};
        list.contacts.push_back(far_det);
        owner.set<ContactList>(list);
        world.progress(0.5);

        const auto *db = owner.get<TrackDatabase>();
        REQUIRE(db != nullptr);
        REQUIRE(db->tentative_tracks.size() == 1);
        CHECK(db->tentative_tracks[0].classification == TrackClass::Unknown);
        CHECK(db->tentative_tracks[0].id_state == TrackIdentificationState::PendingIFF);
        CHECK_FALSE(db->tentative_tracks[0].iff_known);
    }

} // TEST_SUITE("track_manager_system")
