// Track manager behaviour when a contact outlives its target.
//
// A contact list (or a data-link report) can name an entity that was destroyed
// earlier in the same step, for example by a CIWS intercept. Debug flecs asserts
// `ecs_is_alive` on `get`, so every target lookup in the track manager must check
// liveness first; a dead target classifies the track as Unknown.

#include "components/basic/common.h"
#include "components/systems/comm.h"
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

        auto make_det = [](std::uint64_t truth_id, double range, double bearing, double ts,
                           bool iff_friendly = false, bool nctr_present = false,
                           TrackClass nctr_class = TrackClass::Unknown) {
            Detection d{};
            d.target_id = truth_id;
            d.range = range;
            d.bearing = bearing;
            d.elevation = 0.0;
            d.signal_strength = 1.0;
            d.sensor_type = static_cast<int>(SensorType::Radar);
            d.local_sensor_hit = true;
            d.timestamp = ts;
            d.iff_response_received = iff_friendly;
            d.iff_friendly_confirmed = iff_friendly;
            d.nctr_evidence_present = nctr_present;
            d.nctr_suggested_class = static_cast<int>(nctr_class);
            return d;
        };

        // Frame 1 (t=0.5): two well-separated ordinary radar contacts open local tracks with
        // independent IDs, staying Unknown / PendingIFF when no identification evidence is present.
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
        CHECK(db->tentative_tracks[0].id_state == TrackIdentificationState::PendingIFF);
        CHECK_FALSE(db->tentative_tracks[0].iff_known);

        // Frames 2..4: repeated ordinary radar observations confirm kinematics purely via GNN
        // gating (even with swapped/opaque truth IDs), yet NEVER promote unknown identity merely
        // because detections repeat.
        for (int frame = 2; frame <= 4; ++frame) {
            const double ts = 0.5 * static_cast<double>(frame);
            ContactList list{};
            list.contacts.push_back(make_det(999991, 9950.0, -9.8, ts));
            list.contacts.push_back(make_det(999992, 9950.0, 9.8, ts));
            owner.set<ContactList>(list);
            world.progress(0.5);
        }
        REQUIRE(db->tracks.size() == 2);
        CHECK(db->tracks[0].status == TrackStatus::Confirmed);
        CHECK(db->tracks[0].entity_id == 0);
        CHECK(db->tracks[0].classification == TrackClass::Unknown);
        CHECK(db->tracks[0].id_state == TrackIdentificationState::PendingIFF);
        CHECK_FALSE(db->tracks[0].iff_known);
        CHECK(db->tracks[0].nctr_observations == 0);

        auto find_track_by_side = [&](bool east) -> const SystemTrack * {
            for (const auto &tr : db->tracks) {
                if (east ? (tr.x > 0.0) : (tr.x < 0.0)) {
                    return &tr;
                }
            }
            return nullptr;
        };

        // Explicit identification evidence: West track (bearing -9.8 deg, x < 0) receives 2
        // explicit Hostile NCTR observations; East track (bearing +9.8 deg, x > 0) receives an
        // explicit Friendly IFF response.
        {
            ContactList list{};
            list.contacts.push_back(
                make_det(999991, 9950.0, -9.8, 2.5, false, true, TrackClass::Hostile));
            list.contacts.push_back(make_det(999992, 9950.0, 9.8, 2.5, true, false));
            owner.set<ContactList>(list);
            world.progress(0.5);
        }
        const SystemTrack *west_track = find_track_by_side(false);
        const SystemTrack *east_track = find_track_by_side(true);
        REQUIRE(west_track != nullptr);
        REQUIRE(east_track != nullptr);
        CHECK(west_track->id_state == TrackIdentificationState::NCTRSuspectHostile);
        CHECK(west_track->classification == TrackClass::Unknown);
        CHECK_FALSE(west_track->iff_known);
        CHECK(east_track->id_state == TrackIdentificationState::IFFConfirmedFriendly);
        CHECK(east_track->classification == TrackClass::Friendly);
        CHECK(east_track->iff_known);

        {
            ContactList list{};
            list.contacts.push_back(
                make_det(999991, 9950.0, -9.8, 3.0, false, true, TrackClass::Hostile));
            list.contacts.push_back(make_det(999992, 9950.0, 9.8, 3.0, false, false));
            owner.set<ContactList>(list);
            world.progress(0.5);
        }
        west_track = find_track_by_side(false);
        REQUIRE(west_track != nullptr);
        CHECK(west_track->id_state == TrackIdentificationState::NCTRConfirmedHostile);
        CHECK(west_track->classification == TrackClass::Hostile);
        CHECK(west_track->iff_known);

        // Close-formation crossing where two targets converge inside gate triggers Ambiguous
        // identification state instead of silently trusting truth Alliance.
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
            list.contacts.push_back(make_det(t1.id(), 10000.0, 0.2, 3.5));
            list.contacts.push_back(make_det(t2.id(), 10000.0, 0.5, 3.5));
            owner.set<ContactList>(list);
            world.progress(0.5);
        }
        REQUIRE(db->tracks.size() == 2);
        CHECK(db->tracks[0].id_state == TrackIdentificationState::Ambiguous);
        CHECK(db->tracks[0].classification == TrackClass::Unknown);
        CHECK_FALSE(db->tracks[0].iff_known);
    }

    TEST_CASE("report-created and report-promoted tracks obey independent identity and never "
              "derive missing classification from live truth Alliance") {
        flecs::world world;
        runtime::systems::register_default_component_contributions(world);
        register_track_manager_system(world);

        auto red_target_a = world.entity().set<Alliance>({Side::Red});
        auto red_target_b = world.entity().set<Alliance>({Side::Red});

        TrackDatabase cfg{};
        cfg.kinematic_association_enabled = true;
        cfg.independent_iff_nctr_enabled = true;
        cfg.fusion_radius_m = 500.0;
        cfg.nctr_max_range_m = 45000.0;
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
                         .set<CommQueue>(CommQueue{})
                         .set<Sensor>(sensor)
                         .set<TrackDatabase>(cfg);

        // 1) Report-created track with Unknown status_code pointing to live Side::Red entity:
        //    must allocate local track_id, keep entity_id==0, record provenance only, and stay
        //    Unknown / PendingIFF instead of consulting live Alliance.
        {
            CommQueue q{};
            CommPacket pkt{};
            pkt.type = CommMsgType::ReportTrack;
            pkt.entity_ref = red_target_a.id();
            pkt.track_ref = 77701;
            pkt.location_x = 12000.0;
            pkt.location_y = 0.0;
            pkt.location_z = 3000.0;
            pkt.quality = 0.85;
            pkt.status_code = static_cast<int>(TrackClass::Unknown);
            pkt.timestamp = 0.5;
            q.inbox.push_back(pkt);
            owner.set<CommQueue>(q);
            world.progress(0.5);
        }
        const auto *db = owner.get<TrackDatabase>();
        REQUIRE(db != nullptr);
        REQUIRE(db->tracks.size() == 1);
        CHECK(db->tracks[0].entity_id == 0);
        CHECK(db->tracks[0].track_id != red_target_a.id());
        CHECK(db->tracks[0].track_id != 77701);
        CHECK(db->tracks[0].provenance_entity_id == red_target_a.id());
        CHECK(db->tracks[0].classification == TrackClass::Unknown);
        CHECK(db->tracks[0].id_state == TrackIdentificationState::PendingIFF);
        CHECK_FALSE(db->tracks[0].iff_known);

        // 2) Create a tentative local track for red_target_b, then promote it via an unlabelled
        //    DataLink report matched kinematically: must preserve entity_id==0 and Unknown class.
        {
            Detection d{};
            d.target_id = red_target_b.id();
            d.range = 10000.0;
            d.bearing = 0.0; // (x=0, y=10000)
            d.elevation = 0.0;
            d.sensor_type = static_cast<int>(SensorType::Radar);
            d.local_sensor_hit = true;
            d.timestamp = 1.0;
            ContactList list{};
            list.contacts.push_back(d);
            owner.set<ContactList>(list);
            owner.set<CommQueue>(CommQueue{});
            world.progress(0.5);
        }
        REQUIRE(db->tentative_tracks.size() == 1);
        const std::uint64_t tentative_local_id = db->tentative_tracks[0].track_id;
        {
            CommQueue q{};
            CommPacket pkt{};
            pkt.type = CommMsgType::ReportTrack;
            pkt.entity_ref = red_target_b.id();
            pkt.track_ref = 88802;
            pkt.location_x = 10.0;
            pkt.location_y = 10020.0;
            pkt.location_z = 0.0;
            pkt.quality = 0.9;
            pkt.status_code = static_cast<int>(TrackClass::Unknown);
            pkt.timestamp = 1.5;
            q.inbox.push_back(pkt);
            owner.set<ContactList>(ContactList{});
            owner.set<CommQueue>(q);
            world.progress(0.5);
        }
        CHECK(db->tentative_tracks.empty());
        REQUIRE(db->tracks.size() == 2);
        CHECK(db->tracks[1].track_id == tentative_local_id);
        CHECK(db->tracks[1].entity_id == 0);
        CHECK(db->tracks[1].provenance_entity_id == red_target_b.id());
        CHECK(db->tracks[1].classification == TrackClass::Unknown);
        CHECK(db->tracks[1].id_state == TrackIdentificationState::PendingIFF);
        CHECK_FALSE(db->tracks[1].iff_known);

        // 3) Explicit reported classification (Friendly, intentionally differing from live
        // Side::Red
        //    truth) updates the track purely from reported evidence without reading truth Alliance.
        {
            CommQueue q{};
            CommPacket pkt{};
            pkt.type = CommMsgType::ReportTrack;
            pkt.entity_ref = red_target_b.id();
            pkt.track_ref = tentative_local_id;
            pkt.location_x = 15.0;
            pkt.location_y = 10030.0;
            pkt.location_z = 0.0;
            pkt.quality = 0.95;
            pkt.status_code = static_cast<int>(TrackClass::Friendly);
            pkt.timestamp = 2.0;
            q.inbox.push_back(pkt);
            owner.set<CommQueue>(q);
            world.progress(0.5);
        }
        CHECK(db->tracks[1].classification == TrackClass::Friendly);
        CHECK(db->tracks[1].id_state == TrackIdentificationState::IFFConfirmedFriendly);
        CHECK(db->tracks[1].iff_known);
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
