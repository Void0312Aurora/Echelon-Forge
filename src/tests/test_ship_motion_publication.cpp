#include <doctest/doctest.h>

#include "components/basic/stable_identity.h"
#include "core/engine/native_world_state_codec.h"
#include "core/engine/testing/world_batch_runtime_test_access.h"
#include "runtime/facade/internal/testing/runtime_facade_test_access.h"
#include "runtime/facade/runtime_facade.h"
#include "systems/domains/naval/ship_motion_system.h"
#include "systems/system_contribution_registry.h"

#include <array>
#include <functional>
#include <limits>
#include <optional>
#include <new>
#include <stdexcept>
#include <thread>
#include <utility>
#include <vector>

namespace {

ShipPlatform platform() {
    ShipPlatform result{};
    result.max_speed_mps = 15.43;
    result.max_accel_mps2 = 0.3646;
    result.max_decel_mps2 = 0.1436;
    result.length_m = 153.8;
    result.steady_turning_diameter_m = 491.0;
    result.steady_turn_speed_ratio = 0.67;
    return result;
}

flecs::entity ship(flecs::world &world, double x, std::uint64_t serial = 1) {
    return world.entity()
        .set<Transform>({x, 0.0, 0.0, 0.0, 0.0, 0.0})
        .set<Velocity>({0.0, 8.0, 0.0})
        .set<AngularVelocity>({0.0, 0.0, 0.01})
        .set<ShipPlatform>(platform())
        .set<StableEntitySerial>({serial});
}

auto physical_state(flecs::entity entity) {
    const auto &t = *entity.get<Transform>();
    const auto &v = *entity.get<Velocity>();
    const auto &a = *entity.get<AngularVelocity>();
    return std::array{t.x, t.y, t.z, t.heading, t.pitch, t.roll, v.vx, v.vy, v.vz, a.p, a.q, a.r};
}

struct Environment final : IEnvironmentModel {
    mutable int calls = 0;
    mutable std::function<void(int)> on_sample;
    MaritimeState maritime{};

    MaritimeState get_maritime_state() const override {
        ++calls;
        if (on_sample) on_sample(calls);
        return maritime;
    }
    AtmosphericData get_atmosphere_at(double, double, double) override {
        return {1.225, 340.0, 101325.0, 293.15, {}};
    }
    double get_terrain_elevation(double, double) override { return 0.0; }
    bool check_line_of_sight(double, double, double, double, double, double) override {
        return true;
    }
    double get_weather_attenuation(double, double, double, double, double, double, int) override {
        return 0.0;
    }
    Vec3 get_sun_direction() override { return {0.0, 0.0, 1.0}; }
    TerrainCell get_terrain_at(double, double) override {
        return {0.0, SurfaceType::Water, 1.0, 0.0, 0.0, 0.0};
    }
    void clear_zones() override {}
    void add_zone(const std::string &, double, double, double, double, double,
                  SurfaceType) override {}
};

using Access = runtime::facade::testing::RuntimeFacadeTestAccess;

void register_motion(flecs::world &world) {
    runtime::systems::register_default_component_contributions(world);
    register_ship_motion_system(world);
}

} // namespace

TEST_SUITE("ship_motion_publication") {
    TEST_CASE("maintained command conflicts reject the complete batch before worker dispatch") {
        RuntimeFacade facade(2);
        facade.set_worker_threads(2);
        REQUIRE(facade.load_database("examples/config/database"));
        WorldSpawnRequest a{};
        a.type_name = "DDG-51_Flight_I_USS_Arleigh_Burke";
        a.entity_name = "Reserved";
        a.vy = 8;
        auto b = a, sibling = a;
        b.entity_name = "Unreserved";
        b.x = 200;
        sibling.world_index = 1;
        const auto ids = facade.apply_world_setup_batch({42, 43}, {}, {}, {}, {a, b, sibling});
        REQUIRE(ids.size() == 3);
        const std::vector<WorldEntityRef> refs{{0, ids[0]}, {0, ids[1]}, {1, ids[2]}};
        facade.set_command_links_batch({{0, ids[0], 0, 0}, {0, ids[1], 0, 0}, {1, ids[2], 0, 0}});
        const auto order = [&](std::size_t i, double speed) {
            MissionCommand cmd{};
            cmd.active = true;
            cmd.command_code = 2;
            cmd.cmd_speed_mps = speed;
            return WorldMissionCommandMaintainedAssignment{
                refs[i].world_index, refs[i].entity_id,
                mission_command_maintained_batch_contract(cmd)};
        };
        facade.set_mission_commands_maintained_batch({order(0, 8), order(1, 8), order(2, 8)});
        const auto reserved = facade.read_station_relations(0, {ids[0]});
        const auto other = facade.read_station_relations(0, {ids[1]});
        const auto peer = facade.read_station_relations(1, {ids[2]});
        const auto writer = facade.bind_station_relation_writer("formation", reserved);
        const auto before = facade.native_snapshot_facts(0);
        const auto peer_before = facade.native_snapshot_facts(1);
        const auto generation = facade.batch_failure_status().generation;
        const auto reject = [&](const std::vector<WorldMissionCommandMaintainedAssignment> &rows) {
            CHECK_THROWS_WITH_AS(facade.set_mission_commands_maintained_batch(rows),
                                 "naval station source has an exclusive relation writer",
                                 std::logic_error);
            REQUIRE(facade.batch_failure_status().healthy);
            CHECK(facade.batch_failure_status().generation == generation);
            CHECK(facade.native_snapshot_facts(0) == before);
            CHECK(facade.native_snapshot_facts(1) == peer_before);
            const auto commands = facade.get_mission_commands_maintained_batch(refs);
            REQUIRE(commands.size() == refs.size());
            for (const auto &cmd : commands)
                CHECK(cmd.shared_core.cmd_speed_mps == 8);
            CHECK(facade.station_relations_are_current(reserved));
            CHECK(facade.station_relations_are_current(other));
            CHECK(facade.station_relations_are_current(peer));
        };
        reject({order(0, 12)});
        reject({order(1, 13), order(0, 12)});
        reject({order(2, 14), order(0, 12)});
        facade.set_mission_commands_maintained_batch({order(1, 13), order(2, 14)});
        facade.commit_station_relations(writer, {{ids[0], {ids[1], 150, 90}}});
        const auto commands = facade.get_mission_commands_maintained_batch(refs);
        REQUIRE(commands.size() == refs.size());
        CHECK(commands[0].naval_stationing.reference_entity_id == ids[1]);
        CHECK(commands[0].naval_stationing.station_radius_m == 150);
        CHECK(commands[1].shared_core.cmd_speed_mps == 13);
        CHECK(commands[2].shared_core.cmd_speed_mps == 14);
        facade.step_batch();
        CHECK(facade.batch_failure_status().healthy);
    }

    TEST_CASE("a station conflict rejects a whole window before any pilot publication") {
        RuntimeFacade facade(2);
        facade.set_worker_threads(2);
        REQUIRE(facade.load_database("examples/config/database"));
        WorldSpawnRequest vessel{}, aircraft{};
        vessel.type_name = "DDG-51_Flight_I_USS_Arleigh_Burke";
        vessel.entity_name = "Ship";
        vessel.vy = 8;
        aircraft.type_name = "F-16C_Block50";
        aircraft.entity_name = "Pilot";
        aircraft.z = 5000;
        aircraft.vy = 200;
        const auto ids = facade.apply_world_setup_batch({42}, {}, {}, {}, {vessel, aircraft});
        REQUIRE(ids.size() == 2);
        facade.set_command_links_batch({{0, ids[0], 0, 0}});
        MissionCommand cmd{};
        cmd.active = true;
        cmd.command_code = 2;
        cmd.cmd_speed_mps = 8;
        facade.set_mission_commands_maintained_batch(
            {{0, ids[0], mission_command_maintained_batch_contract(cmd)}});
        PilotAction baseline{};
        baseline.throttle = 0.15;
        facade.set_pilot_actions_batch({{0, ids[1], baseline}});
        const auto station = facade.read_station_relations(0, {ids[0]});
        const auto writer = facade.bind_station_relation_writer("formation", station);
        const auto before = facade.native_snapshot_facts(0);
        const auto generation = facade.batch_failure_status().generation;
        auto &batch = Access::world_batch_runtime(facade);
        const auto pilot_state = [&] {
            const auto lease = batch.world_raw_quarantine(0).acquire_world_lease();
            const auto *action = lease.world().entity(ids[1]).get<PilotAction>();
            REQUIRE(action);
            return *action;
        };
        const auto initial = pilot_state();
        RuntimeWindowActionRequest mission{};
        mission.source_layer = "policy";
        mission.input_snapshot_version = "obs:0";
        mission.action_intent.source_id = "ship";
        mission.action_intent.action_family = "direct_control";
        mission.action_intent.merge_policy = "last_write_wins";
        mission.action_intent.target = {0, ids[0]};
        mission.action_intent.has_mission_command = true;
        cmd.cmd_speed_mps = 12;
        mission.action_intent.mission_command = cmd;
        auto pilot = mission;
        pilot.action_intent.source_id = "pilot";
        pilot.action_intent.target.entity_id = ids[1];
        pilot.action_intent.has_mission_command = false;
        pilot.action_intent.has_pilot_action = true;
        pilot.action_intent.pilot_action.throttle = 0.37;
        pilot.action_intent.pilot_action.stick_roll = 0.2;
        auto dual = mission;
        dual.action_intent.has_pilot_action = true;
        dual.action_intent.pilot_action = pilot.action_intent.pilot_action;
        RuntimeWindowRequest request{};
        request.window_id = "window:reserved";
        request.export_observation = request.export_engagement = request.export_diagnostics = false;
        const auto reject = [&](std::vector<RuntimeWindowActionRequest> inputs) {
            request.action_requests = std::move(inputs);
            CHECK_THROWS_WITH_AS((void)facade.run_window(request),
                                 "naval station source has an exclusive relation writer",
                                 std::logic_error);
            REQUIRE(facade.batch_failure_status().healthy);
            CHECK(facade.batch_failure_status().generation == generation);
            CHECK(facade.native_snapshot_facts(0) == before);
            CHECK(facade.station_relations_are_current(station));
            const auto actual = pilot_state();
            CHECK(actual.active == initial.active);
            CHECK(actual.throttle == initial.throttle);
            CHECK(actual.stick_roll == initial.stick_roll);
            const auto commands = facade.get_mission_commands_maintained_batch({{0, ids[0]}});
            REQUIRE(commands.size() == 1);
            CHECK(commands[0].shared_core.cmd_speed_mps == 8);
        };
        reject({mission});
        reject({pilot, mission});
        reject({dual});
        facade.commit_station_relations(writer, {{ids[0], {}}});
        request.action_requests = {pilot, mission};
        SUBCASE("admitted controls publish and advance one window") {
            const auto result = facade.run_window(request);
            CHECK(result.context.accepted_inputs.size() == 2);
            CHECK(result.injected_inputs.size() == 2);
            CHECK(facade.native_snapshot_facts(0).step == before.step + 1);
            CHECK(facade.get_mission_commands_maintained_batch({{0, ids[0]}})
                      .at(0)
                      .shared_core.cmd_speed_mps == 12);
            CHECK(facade.batch_failure_status().healthy);
        }
        SUBCASE("a real dispatch failure after pilot publication still fences the batch") {
            int launches = 0;
            WorldBatchRuntimeTestAccess::set_worker_thread_factory(
                batch, [&](std::function<void()> task) -> std::jthread {
                    if (++launches == 2) throw std::runtime_error("mission worker launch failed");
                    return std::jthread(std::move(task));
                });
            CHECK_THROWS_WITH_AS((void)facade.run_window(request), "mission worker launch failed",
                                 std::runtime_error);
            WorldBatchRuntimeTestAccess::set_worker_thread_factory(batch, {});
            CHECK_FALSE(facade.batch_failure_status().healthy);
            CHECK(pilot_state().throttle == 0.37);
            CHECK_THROWS_AS((void)facade.native_snapshot_facts(0), std::logic_error);
            CHECK_THROWS_AS(facade.step_batch(), std::logic_error);
        }
    }

    TEST_CASE("station identity rejects ambiguous serials without consuming valid reservations") {
        RuntimeFacade facade(1);
        auto &kernel = Access::world_batch_runtime(facade).world_raw_quarantine(0);
        std::vector<std::uint64_t> ids;
        {
            auto lease = kernel.acquire_world_lease();
            // Logical order and the receiver's local lookup order differ.
            for (const auto serial : {12U, 2U, 7U, 11U}) {
                const auto e = ship(lease.world(), serial * 100.0, serial).add<SimObject>();
                MissionCommand command{};
                command.active = true;
                e.set<MissionCommand>(command);
                set_mission_command_naval_projection(e, command);
                ids.push_back(e.id());
            }
            lease.world().get_mut<StableIdentityState>()->next_serial = 13;
        }
        const auto change_serial = [&](std::size_t row, std::uint64_t value) {
            auto lease = kernel.acquire_world_lease();
            lease.world().entity(ids[row]).get_mut<StableEntitySerial>()->value = value;
        };
        const auto read = [&] { return facade.read_station_relations(0, {ids[1], ids[0]}); };
        const auto view = read();
        CHECK(view.source().state_id() == "naval.station_relation.2.12");
        const auto writer = facade.bind_station_relation_writer("selected", view);
        std::vector<runtime::naval::StationRelationUpdate> updates{{ids[0], {ids[2], 150, 0}},
                                                                   {ids[1], {ids[3], 150, 180}}};
        SUBCASE("new target aliases a selected source") {
            change_serial(3, 12);
        }
        SUBCASE("distinct new targets alias one another") {
            change_serial(3, 7);
        }
        SUBCASE("new target has an unallocated serial") {
            change_serial(3, 13);
        }
        SUBCASE("source aliases another source") {
            change_serial(0, 2);
            CHECK_THROWS_AS((void)read(), std::invalid_argument);
            CHECK_FALSE(facade.station_relations_are_current(view));
            change_serial(0, 12);
            CHECK_FALSE(facade.station_relations_are_current(view));
            CHECK_THROWS_AS(facade.commit_station_relations(writer, updates),
                            std::invalid_argument);
            return;
        }
        CHECK_THROWS_AS(facade.commit_station_relations(writer, updates), std::invalid_argument);
        REQUIRE(facade.station_relations_are_current(view));
        change_serial(3, 11);
        facade.commit_station_relations(writer, updates);
        const auto next = read();
        CHECK(next.source().same_state_instance(view.source()));
        CHECK_FALSE(next.source().same_logical_revision(view.source()));
        change_serial(3, 7);
        CHECK_THROWS_AS((void)read(), std::invalid_argument);
        CHECK_FALSE(facade.station_relations_are_current(next));
        change_serial(3, 11);
        CHECK_FALSE(facade.station_relations_are_current(next));
        CHECK(read().source().same_state_instance(next.source()));
    }

    TEST_CASE("station relation commits exact disjoint scopes and actual physical cycles") {
        RuntimeFacade facade(2);
        auto &runtime = Access::world_batch_runtime(facade);
        std::array<std::array<std::uint64_t, 3>, 2> ids{};
        for (std::size_t w = 0; w < 2; ++w) {
            auto lease = runtime.world_raw_quarantine(w).acquire_world_lease();
            for (std::size_t i = 0; i < 3; ++i) {
                const auto e = ship(lease.world(), 100.0 * i, i + 1).add<SimObject>();
                MissionCommand command{};
                command.active = true;
                command.cmd_speed_mps = 8.0;
                e.set<MissionCommand>(command);
                set_mission_command_naval_projection(e, command);
                ids[w][i] = e.id();
            }
            lease.world().get_mut<StableIdentityState>()->next_serial = 4;
        }
        const auto a = facade.read_station_relations(0, {ids[0][0]});
        const auto b = facade.read_station_relations(0, {ids[0][1]});
        const auto sibling = facade.read_station_relations(1, {ids[1][0]});
        const auto both = facade.read_station_relations(0, {ids[0][1], ids[0][0]});
        auto wa = facade.bind_station_relation_writer("first.source", a);
        auto wb = facade.bind_station_relation_writer("second.source", b);
        CHECK_THROWS_AS((void)facade.bind_station_relation_writer("overlap", both),
                        std::logic_error);
        CHECK_THROWS_AS(runtime.world_raw_quarantine(0).set_mission_command(ids[0][0], {}),
                        std::logic_error);
        CHECK_THROWS_AS(runtime.world_raw_quarantine(0).set_unit_command(ids[0][0], 0, 8, 0),
                        std::logic_error);
        facade.commit_station_relations(wa, {{ids[0][0], {ids[0][1], 150, 90}}});
        CHECK_FALSE(facade.station_relations_are_current(a));
        CHECK_FALSE(facade.station_relations_are_current(both));
        CHECK(facade.station_relations_are_current(b));
        CHECK(facade.station_relations_are_current(sibling));
        // Mutual station references are feedback over the prior native physical
        // publication, not recursive expansion or a compiler dependency DAG.
        facade.commit_station_relations(wb, {{ids[0][1], {ids[0][0], 150, 270}}});
        const auto cycle = facade.read_station_relations(0, {ids[0][0], ids[0][1]});
        CHECK(cycle.edges()[0].station.reference_entity_id == ids[0][1]);
        CHECK(cycle.edges()[1].station.reference_entity_id == ids[0][0]);
        const auto before = runtime.world_raw_quarantine(0).get_unit_position(ids[0][0]);
        facade.step_batch();
        CHECK(facade.batch_failure_status().healthy);
        CHECK(runtime.world_raw_quarantine(0).get_unit_position(ids[0][0]) != before);
        CHECK(facade.station_relations_are_current(cycle));
        CHECK_THROWS_AS(facade.commit_station_relations(wa, {{ids[0][0], {}}}),
                        std::invalid_argument);
        CHECK_THROWS_AS((void)facade.bind_station_relation_writer("stale", a),
                        std::invalid_argument);
        RuntimeFacade foreign(2);
        CHECK_FALSE(foreign.station_relations_are_current(cycle));
        CHECK_THROWS_AS((void)foreign.bind_station_relation_writer("foreign", cycle),
                        std::invalid_argument);
    }

    TEST_CASE("station relation validation is atomic and old facts stay historical") {
        RuntimeFacade facade(1);
        auto &runtime = Access::world_batch_runtime(facade);
        std::vector<std::uint64_t> ids;
        {
            auto lease = runtime.world_raw_quarantine(0).acquire_world_lease();
            for (std::uint64_t i = 1; i <= 3; ++i) {
                const auto e = ship(lease.world(), i * 100.0, i).add<SimObject>();
                MissionCommand command{};
                command.active = true;
                command.cmd_speed_mps = 8;
                e.set<MissionCommand>(command);
                set_mission_command_naval_projection(e, command);
                ids.push_back(e.id());
            }
            lease.world().get_mut<StableIdentityState>()->next_serial = 4;
        }
        const auto old = facade.read_station_relations(0, {ids[0], ids[1]});
        const auto before = facade.native_snapshot_facts(0);
        {
            const auto abandoned = facade.bind_station_relation_writer("abandoned", old);
            CHECK(abandoned.writer_id() == "abandoned");
        }
        const auto writer = facade.bind_station_relation_writer("exact.group", old);
        for (int fault = 0; fault < 6; ++fault) {
            std::vector<runtime::naval::StationRelationUpdate> updates{
                {ids[0], {ids[2], 150, 0}}, {ids[1], {ids[2], 150, 180}}};
            if (fault == 0) updates.pop_back();
            if (fault == 1) updates[1].entity_id = ids[0];
            if (fault == 2) updates[1].entity_id = ids[2];
            if (fault == 3) updates[1].station.reference_entity_id = ids[1];
            if (fault == 4) updates[1].station.station_radius_m = -1;
            if (fault == 5)
                updates[1].station.station_bearing_deg = std::numeric_limits<double>::quiet_NaN();
            CHECK_THROWS_AS(facade.commit_station_relations(writer, updates),
                            std::invalid_argument);
            CHECK(facade.native_snapshot_facts(0) == before);
            CHECK(facade.station_relations_are_current(old));
        }
        facade.commit_station_relations(writer,
                                        {{ids[0], {ids[2], 150, 0}}, {ids[1], {ids[2], 150, 180}}});
        CHECK(old.edges()[0].station.reference_entity_id == 0);
        CHECK_FALSE(facade.station_relations_are_current(old));
        const auto shared = facade.read_station_relations(0, {ids[0], ids[1]});
        CHECK(shared.edges()[0].reference_serial == shared.edges()[1].reference_serial);
        const auto next = facade.bind_station_relation_writer("next.group", shared);
        facade.reset_batch(BatchResetRequest{{42}});
        CHECK_FALSE(facade.station_relations_are_current(shared));
        CHECK_THROWS_AS(facade.commit_station_relations(next, {}), std::invalid_argument);
    }

    TEST_CASE("station relation pending source changes fence commit without partial publication") {
        RuntimeFacade facade(1);
        auto &kernel = Access::world_batch_runtime(facade).world_raw_quarantine(0);
        std::uint64_t id = 0;
        {
            auto lease = kernel.acquire_world_lease();
            const auto e = ship(lease.world(), 0, 1).add<SimObject>();
            id = e.id();
            MissionCommand command{};
            command.active = true;
            e.set<MissionCommand>(command);
            set_mission_command_naval_projection(e, command);
            e.set<PendingMissionCommand>(make_pending_mission_command(command, 10, true));
            lease.world().get_mut<StableIdentityState>()->next_serial = 2;
        }
        const auto old = facade.read_station_relations(0, {id});
        CHECK_THROWS_AS((void)facade.bind_station_relation_writer("pending", old),
                        std::logic_error);
        {
            auto lease = kernel.acquire_world_lease();
            lease.world().entity(id).get_mut<PendingMissionCommand>()->active = false;
        }
        const auto writer = facade.bind_station_relation_writer("ready", old);
        {
            auto lease = kernel.acquire_world_lease();
            lease.world().entity(id).get_mut<NavalCommandIntent>()->station_radius_m = 17;
        }
        CHECK_FALSE(facade.station_relations_are_current(old));
        CHECK_THROWS_AS(facade.commit_station_relations(writer, {{id, {}}}), std::invalid_argument);
        CHECK(kernel.get_mission_command(id).station_radius_m == 0);
    }

    TEST_CASE("environment callbacks observe only the prior complete ship population") {
        flecs::world world;
        Environment environment;
        register_motion(world);
        world.set<EnvironmentModelRef>({&environment});
        const auto first = ship(world, 0.0);
        const auto second = ship(world, 100.0, 2).set<Alliance>({Side::Blue});
        const auto first_before = physical_state(first);
        const auto second_before = physical_state(second);
        environment.on_sample = [&](int) {
            CHECK(physical_state(first) == first_before);
            CHECK(physical_state(second) == second_before);
            CHECK_THROWS_AS(ship_motion::require_quiescent(world), std::logic_error);
        };
        CHECK_NOTHROW(world.progress(0.5f));
        CHECK(environment.calls == 2);
        CHECK_NOTHROW(ship_motion::require_quiescent(world));
        CHECK(physical_state(first) != first_before);
        CHECK(physical_state(second) != second_before);
        CHECK_FALSE(world.is_readonly());
        CHECK_FALSE(world.is_deferred());
    }

    TEST_CASE("a later child fault publishes no ship and latches until episode reset") {
        for (int fault = 0; fault < 3; ++fault) {
            flecs::world world;
            Environment environment;
            register_motion(world);
            world.set<EnvironmentModelRef>({&environment});
            const auto first = ship(world, 0.0);
            const auto second = ship(world, 100.0, 2).set<Alliance>({Side::Blue});
            const auto first_before = physical_state(first);
            const auto second_before = physical_state(second);
            environment.on_sample = [fault](int count) {
                if (count != 2) return;
                if (fault == 0) throw std::runtime_error("synthetic maritime child failure");
                if (fault == 1) throw std::bad_alloc();
                throw 458;
            };
            CHECK_NOTHROW(world.progress(0.5f));
            CHECK(environment.calls == 2);
            CHECK(physical_state(first) == first_before);
            CHECK(physical_state(second) == second_before);
            CHECK_THROWS_AS(ship_motion::require_quiescent(world), std::runtime_error);
            CHECK_FALSE(world.is_readonly());
            CHECK_FALSE(world.is_deferred());
            environment.on_sample = {};
            for (int retry = 0; retry < 3; ++retry) {
                CHECK_NOTHROW(world.progress(0.5f));
                CHECK(environment.calls == 2);
                CHECK(physical_state(first) == first_before);
                CHECK(physical_state(second) == second_before);
                CHECK_THROWS_AS(ship_motion::require_quiescent(world), std::runtime_error);
                CHECK_FALSE(world.is_readonly());
                CHECK_FALSE(world.is_deferred());
            }
            // Isolated fixture models the engine's explicit episode retirement.
            first.destruct();
            second.destruct();
            auto *latch = ship_motion::prepare_reset(world);
            REQUIRE(latch);
            latch->commit_reset();
            const auto next = ship(world, 0.0);
            world.progress(0.5f);
            CHECK(next.get<Transform>()->y > 0.0);
        }
    }

    TEST_CASE("latched ship callbacks release iterators before World retirement without reset") {
        // Debug Flecs checks stack-iterator lifetime at World destruction. Each
        // suppressed callback must finish its own iterator, not defer cleanup to
        // an episode reset or publish a candidate while the owner is failed.
        for (int generation = 0; generation < 3; ++generation) {
            Environment environment;
            flecs::world world;
            register_motion(world);
            world.set<EnvironmentModelRef>({&environment});
            const auto entity = ship(world, 0.0);
            const auto before = physical_state(entity);
            environment.on_sample = [](int) { throw std::runtime_error("retired ship fault"); };
            for (int retry = 0; retry < 4; ++retry) {
                CHECK_NOTHROW(world.progress(0.5f));
                CHECK(environment.calls == 1);
                CHECK(physical_state(entity) == before);
                CHECK_THROWS_AS(ship_motion::require_quiescent(world), std::runtime_error);
                CHECK_FALSE(world.is_readonly());
                CHECK_FALSE(world.is_deferred());
            }
        }
    }

    TEST_CASE("nonfinite parameters state input and environment reject before sanitization") {
        for (int fault = 0; fault < 7; ++fault) {
            flecs::world world;
            Environment environment;
            register_motion(world);
            world.set<EnvironmentModelRef>({&environment});
            const auto first = ship(world, 0.0);
            auto second = ship(world, 100.0, 2).set<Alliance>({Side::Blue});
            const double nan = std::numeric_limits<double>::quiet_NaN();
            if (fault == 0) second.get_mut<ShipPlatform>()->max_speed_mps = nan;
            if (fault == 1) second.get_mut<Transform>()->heading = nan;
            if (fault == 2) second.get_mut<Velocity>()->vx = nan;
            if (fault == 3) {
                NavalCommandIntent command{};
                command.active = true;
                command.cmd_heading_deg = nan;
                second.set<NavalCommandIntent>(command);
            }
            if (fault == 4) {
                PilotAction action{};
                action.active = true;
                action.throttle = nan;
                second.set<PilotAction>(action);
            }
            if (fault == 5) {
                environment.maritime.configured = true;
                environment.maritime.sea_state = nan;
            }
            if (fault == 6) {
                environment.maritime.configured = true;
                environment.maritime.sea_state = 3.0;
                second.remove<StableEntitySerial>();
            }
            const auto before = physical_state(first);
            world.progress(0.5f);
            CHECK(physical_state(first) == before);
            CHECK_THROWS_AS(ship_motion::require_quiescent(world), std::runtime_error);
            CHECK_FALSE(world.is_readonly());
            CHECK_FALSE(world.is_deferred());
        }
    }

    TEST_CASE("late numerical overflow does not publish an earlier finite candidate") {
        flecs::world world;
        register_motion(world);
        const auto first = ship(world, 0.0);
        const auto before = physical_state(first);
        auto second = ship(world, 100.0, 2).set<Alliance>({Side::Blue});
        second.get_mut<AngularVelocity>()->r = std::numeric_limits<double>::max();
        world.progress(60.0f);
        CHECK(physical_state(first) == before);
        CHECK_THROWS_AS(ship_motion::require_quiescent(world), std::runtime_error);
    }

    TEST_CASE("moving station reference is the same published source in either table order") {
        const auto run = [](bool reference_first) {
            flecs::world world;
            register_motion(world);
            flecs::entity reference, follower;
            if (reference_first) reference = ship(world, 0.0);
            follower = ship(world, 100.0, 2);
            if (!reference_first) reference = ship(world, 0.0);
            NavalCommandIntent command{};
            command.active = true;
            command.reference_entity_id = reference.id();
            command.station_radius_m = 150.0;
            command.station_bearing_deg = 90.0;
            command.cmd_speed_mps = 10.0;
            follower.set<NavalCommandIntent>(command);
            // Move the reference into an archetype created after the follower
            // for the reverse case; this changes actual query table order.
            if (!reference_first) reference.add<Alliance>();
            for (int i = 0; i < 20; ++i)
                world.progress(0.5f);
            ship_motion::require_quiescent(world);
            return physical_state(follower);
        };
        CHECK(run(true) == run(false));
    }

    TEST_CASE("an incomplete bound platform stops the complete publication") {
        flecs::world world;
        register_motion(world);
        const auto first = ship(world, 0.0);
        const auto before = physical_state(first);
        world.entity().set<ShipPlatform>(platform());
        world.progress(0.5f);
        CHECK(physical_state(first) == before);
        CHECK_THROWS_AS(ship_motion::require_quiescent(world), std::runtime_error);
        CHECK_FALSE(world.is_deferred());
    }

    TEST_CASE("native kernel retry stops before clock advancement and reset retires failure") {
        SimulationKernel kernel;
        Environment environment;
        auto lease = kernel.acquire_world_lease();
        auto &world = lease.world();
        world.set<EnvironmentModelRef>({&environment});
        const auto first = ship(world, 0.0).add<SimObject>();
        const auto second = ship(world, 100.0, 2).add<SimObject>();
        world.get_mut<StableIdentityState>()->next_serial = 3;
        const auto before = physical_state(first);
        const auto prior_state = runtime::contracts::serialize_native_world_state(kernel);
        environment.on_sample = [&](int count) {
            CHECK_THROWS_AS((void)runtime::contracts::serialize_native_world_state(kernel),
                            std::logic_error);
            if (count == 2) throw std::runtime_error("synthetic second ship fault");
        };
        CHECK_THROWS_WITH_AS(kernel.step(),
                             "ship_motion execution failed: synthetic second ship fault",
                             std::runtime_error);
        CHECK(physical_state(first) == before);
        CHECK_FALSE(kernel.has_unfinished_native_pipeline());
        const double failed_clock = ecs_get_world_info(world.c_ptr())->world_time_total;
        CHECK(failed_clock > 0.0); // Owner barrier is not whole-world rollback.
        environment.on_sample = {};
        CHECK_THROWS_AS(kernel.step(), std::runtime_error);
        CHECK(ecs_get_world_info(world.c_ptr())->world_time_total == failed_clock);
        CHECK(environment.calls == 2);
        CHECK_THROWS_AS((void)runtime::contracts::serialize_native_world_state(kernel),
                        std::runtime_error);
        CHECK_THROWS_AS((void)runtime::contracts::restore_native_world_state(
                            kernel, {prior_state.begin(), prior_state.end()}),
                        std::runtime_error);
        CHECK_THROWS_AS((void)kernel.run_exact_stage_direct("ShipMotion"), std::runtime_error);
        CHECK_THROWS_AS(kernel.begin_exact_stage_trace_frame(), std::runtime_error);
        kernel.reset(42);
        CHECK_FALSE(first.is_alive());
        CHECK_FALSE(second.is_alive());
        CHECK_NOTHROW(ship_motion::require_quiescent(world));
        const auto next = ship(world, 0.0).add<SimObject>();
        CHECK_NOTHROW(kernel.step());
        CHECK(next.get<Transform>()->y > 0.0);
    }

    TEST_CASE("ordinary facade owns failure quarantine and batch reset recovery") {
        RuntimeFacade facade(2);
        Environment environment;
        auto &runtime = Access::world_batch_runtime(facade);
        auto &kernel = runtime.world_raw_quarantine(0);
        {
            auto lease = kernel.acquire_world_lease();
            lease.world().set<EnvironmentModelRef>({&environment});
            ship(lease.world(), 0.0).add<SimObject>();
        }
        environment.on_sample = [](int) { throw std::runtime_error("facade ship fault"); };
        CHECK_THROWS_AS(facade.step_batch(), std::runtime_error);
        CHECK_FALSE(runtime.batch_healthy());
        CHECK_FALSE(runtime.batch_requires_host_recreate());
        CHECK_FALSE(runtime.world_healthy(0));
        CHECK(runtime.world_healthy(1));
        CHECK_THROWS_AS(facade.step_batch(), std::logic_error);
        environment.on_sample = {};
        facade.reset_batch(BatchResetRequest{{42, 43}});
        CHECK(runtime.batch_healthy());
        CHECK_NOTHROW(facade.step_batch());
    }

    TEST_CASE("ordinary facade selects real ship configuration and interval without inventing "
              "catalog transfer") {
        RuntimeFacade facade(2);
        REQUIRE(facade.load_database("examples/config/database"));
        WorldSpawnRequest request{};
        request.type_name = "DDG-51_Flight_I_USS_Arleigh_Burke";
        request.entity_name = "SurfaceShip";
        request.vy = 8.0;
        auto sibling = request;
        sibling.world_index = 1;
        const auto ids = facade.apply_world_setup_batch(
            {42, 43}, {}, {}, {}, {request, sibling}, {0.25, 0.5}, {}, {},
            {{0, true, 3.0, 45.0, 8.0}, {1, true, 3.0, 45.0, 8.0}});
        REQUIRE(ids.size() == 2);
        const auto initial = facade.native_snapshot_facts(0);
        facade.step_batch();
        CHECK(facade.batch_failure_status().healthy);
        CHECK(facade.native_snapshot_facts(0).state_digest != initial.state_digest);
        CHECK(facade.world_time_step(0) == 0.25);
        CHECK(facade.world_time_step(1) == 0.5);
        auto &runtime = Access::world_batch_runtime(facade);
        {
            auto first = runtime.world_raw_quarantine(0).acquire_world_lease();
            auto second = runtime.world_raw_quarantine(1).acquire_world_lease();
            CHECK(first.world().entity(ids[0]).get<Transform>()->y > 0.0);
            CHECK(second.world().entity(ids[1]).get<Transform>()->y >
                  first.world().entity(ids[0]).get<Transform>()->y);
            CHECK(ecs_get_world_info(first.world().c_ptr())->world_time_total == 0.25);
            CHECK(ecs_get_world_info(second.world().c_ptr())->world_time_total == 0.5);
        }
        const auto before = facade.native_snapshot_facts(0);
        // The facade's child does not select this external database. Existing
        // catalog-backed closure rejection remains; physics adds no load rights.
        CHECK(facade.fork_native_branch(0, std::string(64, 'a'), 4) == nullptr);
        CHECK(facade.native_snapshot_facts(0) == before);
        CHECK_NOTHROW(facade.step_batch());
    }

    TEST_CASE("facade branch reproduces admitted scalar-only ship closure independently") {
        RuntimeFacade facade(1);
        {
            auto &kernel = Access::world_batch_runtime(facade).world_raw_quarantine(0);
            auto lease = kernel.acquire_world_lease();
            ship(lease.world(), 0.0).set_name("ScalarShip").add<SimObject>();
            lease.world().get_mut<StableIdentityState>()->next_serial = 2;
        }
        facade.step_batch();
        auto branch = facade.fork_native_branch(0, std::string(64, 'a'), 4);
        REQUIRE(branch != nullptr);
        const auto before = facade.native_snapshot_facts(0);
        REQUIRE(branch->step_pilot_actions({}));
        CHECK(facade.native_snapshot_facts(0) == before);
        facade.step_batch();
        CHECK(branch->snapshot_facts().state_digest ==
              facade.native_snapshot_facts(0).state_digest);
    }

    TEST_CASE("healthy ship state branches with existing codec and no hidden solver history") {
        SimulationKernel parent, child;
        REQUIRE(parent.load_database("examples/config/database"));
        REQUIRE(child.load_database("examples/config/database"));
        const auto original = parent.spawn_unit(Side::Blue, "DDG-51_Flight_I_USS_Arleigh_Burke",
                                                0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 8.0, 0.0);
        REQUIRE(original.is_alive());
        for (int i = 0; i < 5; ++i)
            parent.step();
        const auto state = runtime::contracts::serialize_native_world_state(parent);
        REQUIRE(
            runtime::contracts::restore_native_world_state(child, {state.begin(), state.end()}));
        const auto clock = runtime::contracts::serialize_native_clock_state(parent, 5, 5);
        REQUIRE(
            runtime::contracts::restore_native_clock_state(child, {clock.begin(), clock.end()}));
        for (int i = 0; i < 20; ++i) {
            parent.step();
            child.step();
            CHECK(runtime::contracts::serialize_native_world_state(parent) ==
                  runtime::contracts::serialize_native_world_state(child));
        }
    }
}
