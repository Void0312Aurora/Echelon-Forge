#include "components/command/command_link_qos.h"
#include "core/engine/simulation_kernel.h"

#include <doctest/doctest.h>
#include <flecs.h>
#include <nlohmann/json.hpp>

#include <cstddef>
#include <cstdint>

namespace {

MissionCommand reflected_command(int index) {
    MissionCommand command{};
    const auto id = static_cast<std::uint64_t>(1000 + 100 * index);
    command.cmd_heading_deg = 45.0 + index;
    command.cmd_altitude_m = 2000.0 + index;
    command.cmd_speed_mps = 150.0 + index;
    command.command_code = 10 + index;
    command.route_ref_id = id + 1;
    command.roe_state = 2;
    command.engagement_authority_holder_id = id + 2;
    command.engagement_authority_grantor_id = id + 3;
    command.assigned_target_id = id + 4;
    command.threat_state = 3;
    command.assigned_target_track_id = id + 5;
    command.assigned_target_source_id = id + 6;
    command.assigned_target_snapshot_time_s = 10.25 + index;
    command.authorization_to_fire = index % 2 == 0;
    command.active = true;
    command.weapon_release_consumed = index % 2 != 0;
    command.recovery_base_id = id + 7;
    command.recovery_runway_id = id + 8;
    command.recovery_approach_type = RecoveryApproachType::ILS;
    command.takeoff_interval_s = 2.5 + index;
    command.formation_id = 20 + index;
    command.form_offset_x = 1.25 + index;
    command.form_offset_y = -2.5 - index;
    command.form_offset_z = 3.75 + index;
    command.warfare_role_code = 30 + index;
    command.officer_in_tactical_command = id + 9;
    command.reference_entity_id = id + 10;
    command.station_radius_m = 400.0 + index;
    command.station_bearing_deg = 60.0 + index;
    command.embarked_helo_entity_id = id + 11;
    command.launch_helo = index % 2 == 0;
    command.recover_helo = index % 2 != 0;
    command.relay_oth_targeting = true;
    command.ground_task_mode = GroundTaskMode::OccupyStatic;
    command.objective_area_id = id + 12;
    command.objective_node_id = id + 13;
    command.ground_commander_id = id + 14;
    command.tactical_cadence_hz = 0.5 + index;
    command.stance = GroundStance::Prone;
    return command;
}

void check_command(const MissionCommand &actual, const MissionCommand &expected) {
    CHECK(static_cast<const MissionCommandCore &>(actual) ==
          static_cast<const MissionCommandCore &>(expected));
    CHECK(mission_command_air_recovery_directive(actual) ==
          mission_command_air_recovery_directive(expected));
    CHECK(mission_command_air_takeoff_directive(actual) ==
          mission_command_air_takeoff_directive(expected));
    CHECK(mission_command_air_formation_directive(actual) ==
          mission_command_air_formation_directive(expected));
    CHECK(actual.warfare_role_code == expected.warfare_role_code);
    CHECK(actual.officer_in_tactical_command == expected.officer_in_tactical_command);
    CHECK(actual.reference_entity_id == expected.reference_entity_id);
    CHECK(actual.station_radius_m == expected.station_radius_m);
    CHECK(actual.station_bearing_deg == expected.station_bearing_deg);
    CHECK(actual.embarked_helo_entity_id == expected.embarked_helo_entity_id);
    CHECK(actual.launch_helo == expected.launch_helo);
    CHECK(actual.recover_helo == expected.recover_helo);
    CHECK(actual.relay_oth_targeting == expected.relay_oth_targeting);
    CHECK(mission_command_ground_static_task_directive(actual) ==
          mission_command_ground_static_task_directive(expected));
}

} // namespace

TEST_SUITE("queue_reflection_offsets") {

    TEST_CASE("registered queue members address the actual live object fields") {
        // Use the production bootstrap: partial reflection in a fresh world
        // otherwise claims process-global Flecs C++ ids before kernel types.
        SimulationKernel kernel;
        auto lease = kernel.acquire_world_lease();
        auto &world = lease.world();
        const auto component = world.component<MissionCommandPendingQueue>();
        const auto entries_entity = component.lookup("entries");
        const auto size_entity = component.lookup("size");
        REQUIRE(entries_entity.is_valid());
        REQUIRE(size_entity.is_valid());
        const auto *entries_member = ecs_get(world.c_ptr(), entries_entity.id(), EcsMember);
        const auto *size_member = ecs_get(world.c_ptr(), size_entity.id(), EcsMember);
        REQUIRE(entries_member != nullptr);
        REQUIRE(size_member != nullptr);

        MissionCommandPendingQueue live{};
        const auto *base = reinterpret_cast<const std::byte *>(&live);
        const auto *entries = reinterpret_cast<const std::byte *>(&live.entries);
        const auto *size = reinterpret_cast<const std::byte *>(&live.size);
        CHECK(entries_member->offset == entries - base);
        CHECK(size_member->offset == size - base);
        CHECK(base + entries_member->offset == entries);
        CHECK(base + size_member->offset == size);
        CHECK(entries_member->count ==
              static_cast<std::int32_t>(kMissionCommandPendingQueueCapacity));
        CHECK(entries_member->type == world.id<MissionCommandQueueEntry>());
        CHECK(size_member->count == 1);
        CHECK(size_member->type == world.id<std::uint64_t>());
    }

    TEST_CASE("queue JSON identity preserves every slot and the active size") {
        SimulationKernel kernel;
        auto lease = kernel.acquire_world_lease();
        auto &world = lease.world();
        MissionCommandPendingQueue original{};
        for (std::size_t i = 0; i < original.entries.size(); ++i) {
            original.entries[i].command = reflected_command(static_cast<int>(i));
            original.entries[i].deliver_time = 20.25 + static_cast<double>(i);
        }

        // Reflection transfers the entire fixed-size array, including inactive
        // slots. Empty, partial and full queues must not alias the size field.
        for (std::size_t size : {std::size_t{0}, std::size_t{2}, original.entries.size()}) {
            CAPTURE(size);
            original.size = size;
            const auto encoded = world.to_json(&original);
            const auto payload = nlohmann::json::parse(encoded.c_str());
            REQUIRE(payload.at("entries").size() == kMissionCommandPendingQueueCapacity);
            CHECK(payload.at("size") == size);
            CHECK(payload.at("entries").at(0).at("command").at("core").at("route_ref_id") ==
                  original.entries[0].command.route_ref_id);
            CHECK(payload.at("entries").at(3).at("deliver_time") ==
                  original.entries[3].deliver_time);

            MissionCommandPendingQueue restored{};
            restored.size = 99;
            REQUIRE(world.from_json(&restored, encoded.c_str()) != nullptr);
            REQUIRE(restored.size == size);
            for (std::size_t i = 0; i < original.entries.size(); ++i) {
                CAPTURE(i);
                CHECK(restored.entries[i].deliver_time == original.entries[i].deliver_time);
                check_command(restored.entries[i].command, original.entries[i].command);
            }
            const auto reencoded = world.to_json(&restored);
            CHECK(nlohmann::json::parse(reencoded.c_str()) == payload);
        }
    }

    TEST_CASE("pending command roundtrip retains inherited slices and queue promotion order") {
        SimulationKernel kernel;
        auto lease = kernel.acquire_world_lease();
        auto &world = lease.world();
        auto pending = make_pending_mission_command(reflected_command(0), 12.5, true);
        MissionCommandPendingQueue queue{};
        for (std::size_t i = 0; i < queue.entries.size(); ++i) {
            queue.entries[i] = {reflected_command(static_cast<int>(i) + 1),
                                13.0 + static_cast<double>(i)};
        }
        queue.size = queue.entries.size();

        const auto pending_json = world.to_json(&pending);
        const auto queue_json = world.to_json(&queue);
        auto restored_pending = make_pending_mission_command();
        MissionCommandPendingQueue restored_queue{};
        REQUIRE(world.from_json(&restored_pending, pending_json.c_str()) != nullptr);
        REQUIRE(world.from_json(&restored_queue, queue_json.c_str()) != nullptr);
        CHECK(restored_pending.active == pending.active);
        CHECK(restored_pending.deliver_time == pending.deliver_time);
        check_command(restored_pending.command, pending.command);
        const auto reencoded_pending = world.to_json(&restored_pending);
        CHECK(nlohmann::json::parse(reencoded_pending.c_str()) ==
              nlohmann::json::parse(pending_json.c_str()));

        for (std::size_t i = 0; i < queue.entries.size(); ++i) {
            CAPTURE(i);
            REQUIRE(promote_next_pending_mission_command(restored_pending, restored_queue));
            CHECK(restored_pending.active);
            CHECK(restored_pending.deliver_time == queue.entries[i].deliver_time);
            check_command(restored_pending.command, queue.entries[i].command);
            CHECK(restored_queue.size == queue.entries.size() - i - 1);
        }
        CHECK_FALSE(promote_next_pending_mission_command(restored_pending, restored_queue));
        CHECK_FALSE(restored_pending.active);
        CHECK(mission_command_pending_queue_empty(restored_queue));
    }

} // TEST_SUITE("queue_reflection_offsets")
