#include "components/basic/common.h"
#include "components/command/command_link.h"
#include "components/command/command_link_qos.h"
#include "components/command/mission_command.h"
#include "components/systems/comm.h"
#include "components/systems/data_link.h"
#include "components/systems/ew.h"
#include "components/systems/sensor.h"
#include "components/systems/track_management.h"
#include "content/unit_definition_loader.h"
#include "core/engine/simulation_kernel.h"
#include "core/interfaces/environment_model.h"
#include "systems/system_contribution_registry.h"
#include "systems/systems/command_link_system.h"
#include "systems/systems/data_link_system.h"

#include <doctest/doctest.h>
#include <flecs.h>
#include <nlohmann/json.hpp>

#include <cmath>
#include <filesystem>
#include <fstream>
#include <string>
#include <vector>

namespace {

struct ToggleLosEnvironment final : IEnvironmentModel {
    bool los_clear = true;
    AtmosphericData get_atmosphere_at(double, double, double) override {
        return {1.225, 340.0, 101325.0, 288.15, {0.0, 0.0, 0.0}};
    }
    double get_terrain_elevation(double, double) override { return 0.0; }
    bool check_line_of_sight(double, double, double, double, double, double) override {
        return los_clear;
    }
    double get_weather_attenuation(double, double, double, double, double, double, int) override {
        return 0.0;
    }
    Vec3 get_sun_direction() override { return {0.0, 0.0, 1.0}; }
    TerrainCell get_terrain_at(double, double) override {
        return {0.0, SurfaceType::HardPacked, 1.0, 0.0, 0.0, 0.0};
    }
    void clear_zones() override {}
    void add_zone(const std::string &, double, double, double, double, double,
                  SurfaceType) override {}
};

SystemTrack make_confirmed_local_track(std::uint64_t id, double current_time) {
    SystemTrack tr{};
    tr.track_id = id;
    tr.entity_id = id;
    tr.x = 50000.0;
    tr.y = 50000.0;
    tr.z = 5000.0;
    tr.main_source = TrackSource::Radar;
    tr.local_source = TrackSource::Radar;
    tr.classification = TrackClass::Hostile;
    tr.status = TrackStatus::Confirmed;
    tr.quality = 0.9;
    tr.confidence = 0.9;
    tr.last_local_update_time = current_time;
    tr.last_datalink_update_time = -1.0;
    return tr;
}

} // namespace

TEST_SUITE("data_link_c2_ew") {

    TEST_CASE("DataLink couples with terrain LOS and comms jamming SINR") {
        flecs::world world;
        runtime::systems::register_default_component_contributions(world);
        ToggleLosEnvironment env{};
        world.set<EnvironmentModelRef>({&env});
        register_data_link_system(world);

        DataLink link{};
        link.active = true;
        link.network_id = 1;
        link.type = LinkType::Link16;
        link.max_range_km = 100.0;
        link.max_reports_per_update = 8;
        link.max_messages_per_update = 4;
        link.enable_terrain_los = true;
        link.enable_jamming_sinr = true;
        link.tx_power_watts = 100.0;
        link.sinr_threshold_db = 3.0;

        Sensor sensor{};
        sensor.scan_period = 1.0;
        sensor.track_memory_s = 10.0;

        TrackDatabase sender_db{};
        sender_db.tracks.push_back(make_confirmed_local_track(777, 1.0));

        auto sender = world.entity()
                          .set<Alliance>({Side::Blue})
                          .set<Transform>({0.0, 0.0, 5000.0, 0.0, 0.0, 0.0})
                          .set<DataLink>(link)
                          .set<ContactList>({})
                          .set<TrackDatabase>(sender_db)
                          .set<Sensor>(sensor)
                          .set<CommQueue>({});
        auto receiver = world.entity()
                            .set<Alliance>({Side::Blue})
                            .set<Transform>({20000.0, 0.0, 5000.0, 0.0, 0.0, 0.0})
                            .set<DataLink>(link)
                            .set<ContactList>({})
                            .set<TrackDatabase>({})
                            .set<Sensor>(sensor)
                            .set<CommQueue>({});

        // 1. Blocked terrain LOS drops the report.
        env.los_clear = false;
        world.progress(1.0);
        CHECK(receiver.get<CommQueue>()->inbox.empty());
        CHECK(sender.get<DataLink>()->reports_dropped_last_update == 1);

        // 2. Clear LOS with strong nearby hostile jammer drops report via SINR.
        env.los_clear = true;
        Jammer jammer{true, 50000.0, 2000.0, JammingType::NoiseBarrage, 0.0};
        auto enemy_ew = world.entity()
                            .set<Alliance>({Side::Red})
                            .set<Transform>({21000.0, 0.0, 5000.0, 0.0, 0.0, 0.0})
                            .set<Jammer>(jammer);
        sender.get_mut<TrackDatabase>()->tracks[0].last_local_update_time = 2.0;
        world.progress(1.0);
        CHECK(receiver.get<CommQueue>()->inbox.empty());
        CHECK(sender.get<DataLink>()->reports_dropped_last_update == 1);

        // 3. Turning off jammer restores delivery.
        enemy_ew.get_mut<Jammer>()->is_active = false;
        sender.get_mut<TrackDatabase>()->tracks[0].last_local_update_time = 3.0;
        world.progress(1.0);
        CHECK(receiver.get<CommQueue>()->inbox.size() == 1);
        CHECK(sender.get<DataLink>()->reports_sent_last_update == 1);
    }

    TEST_CASE("CommandLink delivery respects terrain LOS and jamming SINR") {
        flecs::world world;
        runtime::systems::register_default_component_contributions(world);
        ToggleLosEnvironment env{};
        world.set<EnvironmentModelRef>({&env});
        register_command_link_system(world);

        auto hq = world.entity()
                      .set<Alliance>({Side::Blue})
                      .set<Transform>({0.0, 0.0, 1000.0, 0.0, 0.0, 0.0});

        CommandLink clink{0.1, 0.0};
        clink.enable_terrain_los = true;
        clink.enable_jamming_sinr = true;
        clink.tx_power_watts = 100.0;
        clink.sinr_threshold_db = 3.0;
        clink.sender_entity_id = hq.id();

        MissionCommand queued_cmd{};
        queued_cmd.active = true;
        queued_cmd.cmd_heading_deg = 123.0;
        PendingMissionCommand pending{};
        pending.command = queued_cmd;
        pending.deliver_time = 0.5;
        pending.active = true;

        auto unit = world.entity()
                        .set<Alliance>({Side::Blue})
                        .set<Transform>({15000.0, 0.0, 1000.0, 0.0, 0.0, 0.0})
                        .set<CommandLink>(clink)
                        .set<MissionCommand>({})
                        .set<PendingMissionCommand>(pending)
                        .set<MissionCommandPendingQueue>({});

        // Blocked by terrain LOS -> command is dropped rather than delivered.
        env.los_clear = false;
        world.progress(1.0);
        CHECK_FALSE(unit.get<MissionCommand>()->active);
        CHECK_FALSE(unit.get<PendingMissionCommand>()->active);

        // Clear LOS and no jammer -> command delivers normally.
        env.los_clear = true;
        pending.deliver_time = 1.5;
        pending.active = true;
        unit.set<PendingMissionCommand>(pending);
        world.progress(1.0);
        CHECK(unit.get<MissionCommand>()->active);
        CHECK(unit.get<MissionCommand>()->cmd_heading_deg == doctest::Approx(123.0));
    }

    TEST_CASE(
        "DataLink network bucketing and spatial broadphase deliver deterministically at scale") {
        flecs::world world;
        runtime::systems::register_default_component_contributions(world);
        register_data_link_system(world);

        Sensor sensor{};
        sensor.scan_period = 1.0;
        sensor.track_memory_s = 10.0;

        // 40 nodes across 2 networks and 2 spatial clusters separated by 300 km.
        DataLink link{};
        link.active = true;
        link.type = LinkType::Link16;
        link.max_range_km = 50.0;
        link.max_reports_per_update = 64;
        link.max_messages_per_update = 16;

        std::vector<flecs::entity> cluster_a_net1;
        std::vector<flecs::entity> cluster_b_net1;
        std::vector<flecs::entity> cluster_a_net2;

        for (int i = 0; i < 16; ++i) {
            link.network_id = 1;
            auto e = world.entity()
                         .set<Alliance>({Side::Blue})
                         .set<Transform>({static_cast<double>(i) * 1000.0, 0.0, 5000.0, 0, 0, 0})
                         .set<DataLink>(link)
                         .set<ContactList>({})
                         .set<TrackDatabase>({})
                         .set<Sensor>(sensor)
                         .set<CommQueue>({});
            cluster_a_net1.push_back(e);
        }
        for (int i = 0; i < 16; ++i) {
            link.network_id = 1;
            auto e = world.entity()
                         .set<Alliance>({Side::Blue})
                         .set<Transform>(
                             {300000.0 + static_cast<double>(i) * 1000.0, 0.0, 5000.0, 0, 0, 0})
                         .set<DataLink>(link)
                         .set<ContactList>({})
                         .set<TrackDatabase>({})
                         .set<Sensor>(sensor)
                         .set<CommQueue>({});
            cluster_b_net1.push_back(e);
        }
        for (int i = 0; i < 8; ++i) {
            link.network_id = 2;
            auto e = world.entity()
                         .set<Alliance>({Side::Blue})
                         .set<Transform>({static_cast<double>(i) * 1000.0, 0.0, 5000.0, 0, 0, 0})
                         .set<DataLink>(link)
                         .set<ContactList>({})
                         .set<TrackDatabase>({})
                         .set<Sensor>(sensor)
                         .set<CommQueue>({});
            cluster_a_net2.push_back(e);
        }

        TrackDatabase sender_db{};
        sender_db.tracks.push_back(make_confirmed_local_track(9001, 1.0));
        cluster_a_net1[0].set<TrackDatabase>(sender_db);

        world.progress(1.0);

        // Exactly the 15 same-cluster, same-network peers receive the report.
        CHECK(cluster_a_net1[0].get<DataLink>()->reports_sent_last_update == 15);
        for (std::size_t i = 1; i < cluster_a_net1.size(); ++i) {
            CHECK(cluster_a_net1[i].get<CommQueue>()->inbox.size() == 1);
        }
        for (const auto &e : cluster_b_net1) {
            CHECK(e.get<CommQueue>()->inbox.empty());
        }
        for (const auto &e : cluster_a_net2) {
            CHECK(e.get<CommQueue>()->inbox.empty());
        }
    }

    TEST_CASE("unit_definition_loader parses, validates, and spawns CommandLink and DataLink "
              "LOS/SINR options") {
        using json = nlohmann::json;
        const auto dir = std::filesystem::temp_directory_path() / "ef_comm_link_r1_loader_test";
        std::filesystem::create_directories(dir);
        const auto db_file = dir / "comm_link_options.json";

        const json unit_doc = {{"type", "Aircraft"},
                               {"name", "Test_Comm_EW_Air"},
                               {"command_link",
                                {{"latency_s", 0.25},
                                 {"drop_prob", 0.05},
                                 {"enable_terrain_los", true},
                                 {"enable_jamming_sinr", true},
                                 {"tx_power_watts", 250.0},
                                 {"sinr_threshold_db", 6.5},
                                 {"receiver_noise_floor_watts", 2.0e-12}}},
                               {"data_link",
                                {{"max_range_km", 180.0},
                                 {"enable_terrain_los", true},
                                 {"enable_jamming_sinr", true},
                                 {"tx_power_watts", 320.0},
                                 {"sinr_threshold_db", 5.0},
                                 {"receiver_noise_floor_watts", 3.0e-12}}}};
        {
            std::ofstream out(db_file);
            out << unit_doc;
        }

        SimulationKernel kernel;
        kernel.reset(54);
        REQUIRE(kernel.load_database(dir.string()));
        const auto e = kernel.spawn_unit(Side::Blue, "Test_Comm_EW_Air", 0.0, 0.0, 5000.0, 0.0, 0.0,
                                         0.0, 0.0, 200.0, 0.0);
        REQUIRE(e.is_valid());
        {
            auto lease = kernel.acquire_world_lease();
            const CommandLink *cl = lease.world().entity(e.id()).get<CommandLink>();
            const DataLink *dl = lease.world().entity(e.id()).get<DataLink>();
            REQUIRE(cl != nullptr);
            REQUIRE(dl != nullptr);
            CHECK(cl->enable_terrain_los);
            CHECK(cl->enable_jamming_sinr);
            CHECK(cl->tx_power_watts == doctest::Approx(250.0));
            CHECK(cl->sinr_threshold_db == doctest::Approx(6.5));
            CHECK(cl->receiver_noise_floor_watts == doctest::Approx(2.0e-12));
            CHECK(dl->max_range_km == doctest::Approx(180.0));
            CHECK(dl->enable_terrain_los);
            CHECK(dl->enable_jamming_sinr);
            CHECK(dl->tx_power_watts == doctest::Approx(320.0));
            CHECK(dl->sinr_threshold_db == doctest::Approx(5.0));
            CHECK(dl->receiver_noise_floor_watts == doctest::Approx(3.0e-12));
        }

        const auto bad_file = dir / "comm_link_bad.json";
        for (int defect = 0; defect < 6; ++defect) {
            CAPTURE(defect);
            json bad = unit_doc;
            if (defect == 0) bad["command_link"]["enable_terrain_los"] = "yes";
            if (defect == 1) bad["command_link"]["tx_power_watts"] = 0.0;
            if (defect == 2) bad["command_link"]["receiver_noise_floor_watts"] = -1.0;
            if (defect == 3) bad["data_link"]["enable_jamming_sinr"] = 1;
            if (defect == 4) bad["data_link"]["max_range_km"] = 0.0;
            if (defect == 5) bad["data_link"]["tx_power_watts"] = -5.0;
            {
                std::ofstream out(bad_file);
                out << bad;
            }
            std::vector<UnitDefinition> defs;
            std::string error;
            CHECK_FALSE(load_unit_definitions_json(bad_file.string(), defs, &error));
            CHECK_FALSE(error.empty());
        }
        std::filesystem::remove_all(dir);
    }

} // TEST_SUITE("data_link_c2_ew")
