// Track manager behaviour when a contact outlives its target.
//
// A contact list (or a data-link report) can name an entity that was destroyed
// earlier in the same step, for example by a CIWS intercept. Debug flecs asserts
// `ecs_is_alive` on `get`, so every target lookup in the track manager must check
// liveness first; a dead target classifies the track as Unknown.

#include "components/basic/common.h"
#include "components/systems/comm.h"
#include "components/systems/data_link.h"
#include "components/systems/sensor.h"
#include "components/systems/track_management.h"
#include "systems/system_contribution_registry.h"
#include "systems/systems/data_link_system.h"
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
        auto unclassified = world.entity();
        CHECK(referenced_entity_alliance(world, unclassified.id()) == nullptr);
        CHECK(referenced_entity_alliance(world, 0) == nullptr);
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
            pkt.track_ref = 99999; // Distinct remote sender ID; fuses kinematically.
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

    TEST_CASE("independent databases assigning identical local track IDs to distinct targets never "
              "collide across DataLink or TrackManager") {
        flecs::world world;
        runtime::systems::register_default_component_contributions(world);
        register_track_manager_system(world);
        register_data_link_system(world);

        auto target_east = world.entity().set<Alliance>({Side::Red});
        auto target_west = world.entity().set<Alliance>({Side::Red});

        TrackDatabase kin_cfg{};
        kin_cfg.kinematic_association_enabled = true;
        kin_cfg.independent_iff_nctr_enabled = true;
        kin_cfg.fusion_radius_m = 1000.0;
        kin_cfg.next_local_track_id = 1;

        Sensor sensor{};
        sensor.confirm_hits_m = 1;
        sensor.confirm_window_n = 1;
        sensor.scan_period = 0.5;
        sensor.track_memory_s = 10.0;

        DataLink link{};
        link.active = true;
        link.network_id = 1;
        link.max_range_km = 100.0;
        link.max_reports_per_update = 8;
        link.max_messages_per_update = 8;

        auto sensor_a = world.entity()
                            .set<Alliance>({Side::Blue})
                            .set<Transform>({0.0, 0.0, 3000.0, 0.0, 0.0, 0.0})
                            .set<ContactList>(ContactList{})
                            .set<CommQueue>(CommQueue{})
                            .set<DataLink>(link)
                            .set<Sensor>(sensor)
                            .set<TrackDatabase>(kin_cfg);
        auto sensor_b = world.entity()
                            .set<Alliance>({Side::Blue})
                            .set<Transform>({1000.0, 0.0, 3000.0, 0.0, 0.0, 0.0})
                            .set<ContactList>(ContactList{})
                            .set<CommQueue>(CommQueue{})
                            .set<DataLink>(link)
                            .set<Sensor>(sensor)
                            .set<TrackDatabase>(kin_cfg);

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

        // Ticks 1..2 (t=0.5, 1.0): sensor_a opens then confirms East target (+15km) as local
        // track_id=1; sensor_b independently opens then confirms West target (-15km) ALSO as local
        // track_id=1. On Tick 2, DataLink must transmit both reports despite equal local IDs.
        for (int step = 1; step <= 2; ++step) {
            const double ts = 0.5 * static_cast<double>(step);
            ContactList a_contacts{};
            a_contacts.contacts.push_back(make_det(target_east.id(), 15000.0, 90.0, ts));
            sensor_a.set<ContactList>(a_contacts);

            ContactList b_contacts{};
            b_contacts.contacts.push_back(make_det(target_west.id(), 15000.0, 270.0, ts));
            sensor_b.set<ContactList>(b_contacts);

            world.progress(0.5);
        }

        const auto *db_a = sensor_a.get<TrackDatabase>();
        const auto *db_b = sensor_b.get<TrackDatabase>();
        REQUIRE(db_a != nullptr);
        REQUIRE(db_b != nullptr);
        REQUIRE(db_a->tracks.size() == 1);
        REQUIRE(db_b->tracks.size() == 1);
        CHECK(db_a->tracks[0].track_id == 1);
        CHECK(db_a->tracks[0].entity_id == 0);
        CHECK(db_b->tracks[0].track_id == 1);
        CHECK(db_b->tracks[0].entity_id == 0);
        REQUIRE(sensor_a.get<DataLink>()->reports_sent_total == 1);
        REQUIRE(sensor_b.get<DataLink>()->reports_sent_total == 1);

        // Tick 3 (dt=0.2 < 0.5s TTL): TrackManager ingests each peer's ReportTrack(track_ref=1).
        // Neither database may collide/overwrite its own local track_id=1; each must preserve its
        // own local track AND open a distinct local track_id=2 for the peer's distant target.
        sensor_a.set<ContactList>(ContactList{});
        sensor_b.set<ContactList>(ContactList{});
        world.progress(0.2);

        REQUIRE(db_a->tracks.size() == 2);
        REQUIRE(db_b->tracks.size() == 2);
        CHECK(db_a->tracks[0].track_id == 1);
        CHECK(db_a->tracks[1].track_id == 2);
        CHECK(db_a->tracks[0].x > 10000.0);
        CHECK(db_a->tracks[1].x < -10000.0);
        CHECK(db_b->tracks[0].track_id == 1);
        CHECK(db_b->tracks[1].track_id == 2);
        CHECK(db_b->tracks[0].x < -10000.0);
        CHECK(db_b->tracks[1].x > 10000.0);

        // Co-located report with a completely different foreign track_ref fuses kinematically onto
        // the matching local track rather than creating a duplicate.
        {
            CommQueue q{};
            CommPacket colocated{};
            colocated.type = CommMsgType::ReportTrack;
            colocated.entity_ref = 0;
            colocated.track_ref = 424242;
            colocated.location_x = db_b->tracks[0].x + 25.0;
            colocated.location_y = db_b->tracks[0].y;
            colocated.location_z = db_b->tracks[0].z;
            colocated.quality = 0.9;
            colocated.status_code = static_cast<int>(TrackClass::Hostile);
            colocated.timestamp = 1.2;
            q.inbox.push_back(colocated);
            sensor_b.set<CommQueue>(q);
            world.progress(0.2);
        }
        CHECK(db_b->tracks.size() == 2);
        CHECK(db_b->tracks[0].track_id == 1);
        CHECK(db_b->tracks[0].classification == TrackClass::Hostile);

        // Mixed-namespace guard: a legacy entity-keyed receiver holding track_id=1/entity_id=1
        // at (0, 10000, 3000) receiving a local-namespace report (entity_ref=0, track_ref=1) for
        // a distant target at (0, -20000, 3000) must NOT collide on numeric ID 1.
        {
            TrackDatabase legacy_db{};
            legacy_db.kinematic_association_enabled = false;
            legacy_db.fusion_radius_m = 1000.0;
            SystemTrack existing_legacy{};
            existing_legacy.entity_id = 1;
            existing_legacy.track_id = 1;
            existing_legacy.x = 0.0;
            existing_legacy.y = 10000.0;
            existing_legacy.z = 3000.0;
            existing_legacy.status = TrackStatus::Confirmed;
            existing_legacy.last_local_update_time = 1.4;
            legacy_db.tracks.push_back(existing_legacy);

            auto legacy_node = world.entity()
                                   .set<Alliance>({Side::Blue})
                                   .set<Transform>({0.0, 0.0, 3000.0, 0.0, 0.0, 0.0})
                                   .set<ContactList>(ContactList{})
                                   .set<CommQueue>(CommQueue{})
                                   .set<Sensor>(sensor)
                                   .set<TrackDatabase>(legacy_db);

            CommQueue q{};
            CommPacket foreign_local{};
            foreign_local.type = CommMsgType::ReportTrack;
            foreign_local.entity_ref = 0; // Local-namespace sender (no global entity_ref)
            foreign_local.track_ref = 1;  // Collides numerically with existing_legacy.track_id
            foreign_local.location_x = 0.0;
            foreign_local.location_y = -20000.0;
            foreign_local.location_z = 3000.0;
            foreign_local.quality = 0.85;
            foreign_local.status_code = static_cast<int>(TrackClass::Unknown);
            foreign_local.timestamp = 1.4;
            q.inbox.push_back(foreign_local);
            legacy_node.set<CommQueue>(q);
            world.progress(0.2);

            const auto *after_legacy = legacy_node.get<TrackDatabase>();
            REQUIRE(after_legacy != nullptr);
            REQUIRE(after_legacy->tracks.size() == 2);
            CHECK(after_legacy->tracks[0].entity_id == 1);
            CHECK(after_legacy->tracks[0].track_id == 1);
            CHECK(after_legacy->tracks[0].y == doctest::Approx(10000.0));
            CHECK(after_legacy->tracks[1].entity_id == 0);
            CHECK(after_legacy->tracks[1].track_id != after_legacy->tracks[0].track_id);
            CHECK(after_legacy->tracks[1].y == doctest::Approx(-20000.0));
            CHECK(after_legacy->tracks[1].classification == TrackClass::Unknown);

            // Missing truth identity does not invalidate an explicit sender classification.
            foreign_local.status_code = static_cast<int>(TrackClass::Hostile);
            foreign_local.timestamp = 1.7;
            CommQueue classified{};
            classified.inbox.push_back(foreign_local);
            legacy_node.set<CommQueue>(classified);
            world.progress(0.2);

            REQUIRE(after_legacy->tracks.size() == 2);
            CHECK(after_legacy->tracks[0].entity_id == 1);
            CHECK(after_legacy->tracks[0].y == doctest::Approx(10000.0));
            CHECK(after_legacy->tracks[1].entity_id == 0);
            CHECK(after_legacy->tracks[1].classification == TrackClass::Hostile);
        }
    }

} // TEST_SUITE("track_manager_system")
