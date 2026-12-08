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

} // TEST_SUITE("track_manager_system")
