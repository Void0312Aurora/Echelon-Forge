#include <doctest/doctest.h>

#include "components/basic/common.h"
#include "components/basic/tags.h"
#include "components/basic/stable_identity.h"
#include "components/command/command_link.h"
#include "components/physics/control_law.h"
#include "components/physics/dynamics.h"
#include "components/physics/forces.h"
#include "components/physics/reference_physics.h"
#include "components/systems/logistics.h"
#include "components/combat/common/weapon_common.h"
#include "components/systems/sensor.h"
#include "components/systems/track_management.h"
#include "components/domains/ground/physiology/endurance_ground.h"
#include "core/engine/legacy_snapshot_migrator.h"
#include "core/engine/native_world_state_codec.h"
#include "core/interfaces/engagement_event_store.h"
#include "core/engine/simulation_kernel.h"
#include "core/interfaces/unit_factory.h"
#include "runtime/contracts/composition/mechanism_reference_execution_plan.v1.generated.h"
#include "runtime/facade/runtime_facade.h"
#include "runtime/facade/internal/testing/runtime_facade_test_access.h"

#include <nlohmann/json.hpp>

#include <algorithm>
#include <array>
#include <bit>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <functional>
#include <limits>
#include <stdexcept>
#include <string>
#include <string_view>
#include <unordered_set>
#include <vector>

namespace {

std::vector<std::uint8_t> to_bytes(const std::string &text) {
    return {text.begin(), text.end()};
}

// Independent inventory of v5 additions, not shared with the codec field tables.
constexpr std::array missile_v5_fields{"pn_los_rate_source",
                                       "target_kinematics_estimator",
                                       "capture_guidance_mode",
                                       "target_tracker_alpha",
                                       "target_tracker_beta",
                                       "target_tracker_gamma",
                                       "guidance_previous_world_los_valid",
                                       "guidance_previous_world_los_x",
                                       "guidance_previous_world_los_y",
                                       "guidance_previous_world_los_z",
                                       "guidance_previous_world_los_time_s",
                                       "target_measurement_fresh",
                                       "target_measurement_rejected_nonmonotonic",
                                       "target_duplicate_measurement_count",
                                       "target_measurement_age_s",
                                       "target_estimator_update_dt_s",
                                       "target_measurement_x_m",
                                       "target_measurement_y_m",
                                       "target_measurement_z_m",
                                       "target_prediction_x_m",
                                       "target_prediction_y_m",
                                       "target_prediction_z_m",
                                       "target_residual_x_m",
                                       "target_residual_y_m",
                                       "target_residual_z_m",
                                       "target_residual_norm_m",
                                       "world_cv_target_tracker",
                                       "world_cva_target_tracker",
                                       "guidance_acceleration_diagnostics"};

nlohmann::json &missile_payload(nlohmann::json &world) {
    for (auto &result : world.at("results")) {
        auto &components = result.at("components");
        if (components.contains("Missile")) return components.at("Missile");
    }
    throw std::runtime_error("fixture has no missile");
}

std::string bits(double value) {
    constexpr char hex[] = "0123456789abcdef";
    auto raw = std::bit_cast<std::uint64_t>(value);
    std::string result(16, '0');
    for (std::size_t i = result.size(); i-- > 0;) {
        result[i] = hex[raw & 15];
        raw >>= 4;
    }
    return result;
}

Missile nondefault_missile() {
    Missile missile{};
    missile.max_speed = 900.0;
    missile.turn_rate = 30.0;
    missile.fuse_distance = 1.0;
    missile.damage = 5.0;
    missile.seeker_fov_deg = 170.0;
    missile.seeker_lock_range = 30000.0;
    missile.guidance_update_period_s = 0.05;
    missile.last_guidance_time = -1.0;
    missile.max_flight_time_s = 100.0;
    missile.nav_gain = 3.5;
    missile.active = true;
    missile.pn_los_rate_source = 1;
    missile.target_kinematics_estimator = 2;
    missile.capture_guidance_mode = 0;
    missile.target_tracker_alpha = 0.73;
    missile.target_tracker_beta = 0.21;
    missile.target_tracker_gamma = 0.08;
    missile.guidance_previous_world_los_valid = true;
    missile.guidance_previous_world_los_x = 0.125;
    missile.guidance_previous_world_los_y = -0.25;
    missile.guidance_previous_world_los_z = 0.5;
    missile.guidance_previous_world_los_time_s = 0.0625;
    missile.target_measurement_fresh = true;
    missile.target_measurement_rejected_nonmonotonic = true;
    missile.target_duplicate_measurement_count = 17;
    missile.target_measurement_age_s = 0.125;
    missile.target_estimator_update_dt_s = 0.0625;
    missile.target_measurement_x_m = 120.5;
    missile.target_measurement_y_m = -42.25;
    missile.target_measurement_z_m = 3010.0;
    missile.target_prediction_x_m = 121.5;
    missile.target_prediction_y_m = -43.25;
    missile.target_prediction_z_m = 3009.5;
    missile.target_residual_x_m = -1.0;
    missile.target_residual_y_m = 1.0;
    missile.target_residual_z_m = 0.5;
    missile.target_residual_norm_m = 1.5;
    auto populate_tracker = [](auto &tracker) {
        tracker.position_valid = true;
        tracker.velocity_valid = true;
        tracker.accepted_measurement_count = 111;
        tracker.corrected_position_world_m = {1000.25, 20.5, 3000.0};
        tracker.corrected_velocity_world_mps = {150.0, -20.0, 5.0};
        tracker.last_measurement_position_world_m = {1001.0, 20.0, 3001.0};
        tracker.first_measurement_position_world_m = {800.0, 40.0, 2990.0};
        tracker.last_prediction_position_world_m = {1002.0, 21.0, 3002.0};
        tracker.last_residual_world_m = {-1.0, -1.0, -1.0};
        tracker.correction_time_s = 0.125;
        tracker.first_measurement_time_s = -2.0;
        tracker.last_measurement_time_s = 0.125;
        tracker.last_update_dt_s = 0.05;
    };
    populate_tracker(missile.world_cv_target_tracker);
    populate_tracker(missile.world_cva_target_tracker);
    auto &cva = missile.world_cva_target_tracker;
    cva.acceleration_valid = true;
    cva.corrected_acceleration_world_mps2 = {1.0, -2.0, 3.0};
    cva.measurement_history_count = cva.kMeasurementHistoryCapacity;
    cva.measurement_history_next = 11;
    for (std::size_t i = 0; i < cva.kMeasurementHistoryCapacity; ++i) {
        cva.measurement_history_positions[i] = {double(i) + 0.25, -double(i), double(i) + 2000};
        cva.measurement_history_times[i] = double(i) * 0.05;
    }
    auto &diagnostics = missile.guidance_acceleration_diagnostics;
    diagnostics.capture = {1.0, 2.0, 3.0, 4.0};
    diagnostics.pn = {5.0, 6.0, 7.0, 8.0};
    diagnostics.apn = {9.0, 10.0, 11.0, 12.0};
    diagnostics.preclamp = {13.0, 14.0, 15.0, 16.0};
    diagnostics.postclamp = {17.0, 18.0, 19.0, 20.0};
    missile.seeker_decoy_rejection = 0.625;
    missile.seeker_resolution_cell_m = 240.0;
    missile.evaluated_decoy_serials = {2, 8, 13};
    return missile;
}

void install_missile(SimulationKernel &kernel, Missile missile) {
    const auto target =
        kernel.spawn_unit(Side::Red, "Aircraft", 5000, 1000, 3000, 0, 0, 0, 120, -30, 0);
    const auto shooter = kernel.spawn_unit(Side::Blue, "Aircraft", 0, 0, 3000, 0, 0, 0, 200, 0, 0);
    const auto projectile =
        kernel.spawn_unit(Side::Blue, "Aircraft", 100, 100, 3000, 0, 0, 0, 300, 0, 0);
    REQUIRE(target.is_valid());
    REQUIRE(shooter.is_valid());
    REQUIRE(projectile.is_valid());
    missile.attacker_id = shooter.id();
    missile.target_id = target.id();
    auto lease = kernel.acquire_world_lease();
    lease.world().entity(projectile.id()).set_name("CodecMissile").set<Missile>(missile);
}

} // namespace

TEST_SUITE("native_world_state_codec") {

    TEST_CASE("station identity requires unambiguous episode serials on capture and restore") {
        using Codec = runtime::contracts::NativeWorldStateCodec;
        SimulationKernel source, receiver;
        const auto a = source.spawn_unit(Side::Blue, "Ship", 0, 0, 0, 0, 0, 0, 0, 8, 0);
        const auto b = source.spawn_unit(Side::Blue, "Ship", 20, 0, 0, 0, 0, 0, 0, 8, 0);
        const auto first = a.get<StableEntitySerial>()->value;
        const auto second = b.get<StableEntitySerial>()->value;
        REQUIRE(first != second);
        const auto good = Codec::serialize_world(source);
        auto bad = nlohmann::json::parse(good);
        auto &components = bad.at("results").at(0).at("components");
        REQUIRE(components.contains("KeyEntity"));
        auto &serial = components.at("StableEntitySerial").at("value");
        auto subject = serial == first ? a : b;
        SUBCASE("duplicate serial") {
            const auto other = serial == first ? second : first;
            serial = other;
            subject.get_mut<StableEntitySerial>()->value = other;
        }
        SUBCASE("zero serial") {
            serial = 0U;
            subject.get_mut<StableEntitySerial>()->value = 0;
        }
        SUBCASE("missing keyed identity") {
            components.erase("StableEntitySerial");
            subject.remove<StableEntitySerial>();
        }
        SUBCASE("allocator behind a live serial") {
            bad.at("identity").at("next_serial") = second;
            auto lease = source.acquire_world_lease();
            lease.world().get_mut<StableIdentityState>()->next_serial = second;
        }
        CHECK_THROWS_WITH_AS((void)Codec::serialize_world(source),
                             "native_state_transfer.invalid_stable_identity", std::runtime_error);
        const auto before = Codec::serialize_world(receiver);
        const auto epoch = Codec::snapshot_incarnation(receiver);
        CHECK_FALSE(Codec::restore_world(receiver, to_bytes(bad.dump())));
        CHECK_FALSE(epoch.expired());
        CHECK(Codec::serialize_world(receiver) == before);
        REQUIRE(Codec::restore_world(receiver, to_bytes(good)));
        CHECK(Codec::serialize_world(receiver) == good);
    }

    TEST_CASE("episode identity preserves retired gaps and does not stamp inert rows on restore") {
        using Codec = runtime::contracts::NativeWorldStateCodec;
        SimulationKernel source, receiver;
        auto spawn = [](SimulationKernel &kernel) {
            return kernel.spawn_unit(Side::Blue, "Ship", 0, 0, 0, 0, 0, 0, 0, 8, 0);
        };
        const auto retired = spawn(source);
        const auto live = spawn(source);
        const auto last = live.get<StableEntitySerial>()->value;
        REQUIRE(last > retired.get<StableEntitySerial>()->value);
        retired.destruct();
        {
            auto lease = source.acquire_world_lease();
            lease.world().entity("Inert").add<SimObject>();
        }
        const auto capture = Codec::capture_world(source);
        const auto &saved = capture.payload;
        CHECK(capture.local_ids_by_key.size() == 2);
        CHECK(capture.local_ids_by_key.contains("Inert"));
        REQUIRE(Codec::restore_world(receiver, to_bytes(saved)));
        CHECK(Codec::serialize_world(receiver) == saved);
        {
            auto lease = receiver.acquire_world_lease();
            const auto inert = lease.world().lookup("Inert");
            REQUIRE(inert.has<SimObject>());
            CHECK_FALSE(inert.has<StableEntitySerial>());
        }
        const auto next = spawn(receiver);
        CHECK(next.get<StableEntitySerial>()->value == last + 1);
    }

    TEST_CASE("event history binds the selected World and clock before receiver mutation") {
        using Codec = runtime::contracts::NativeWorldStateCodec;
        SimulationKernel source, receiver;
        source.reset(731);
        runtime::contracts::NativeLocalEntityIndex ids;
        const auto prior = Codec::capture_transfer(source, 0, ids);
        source.step();
        const auto later = Codec::capture_transfer(source, 1, ids);
        const auto before = Codec::serialize_world(receiver);
        const auto epoch = Codec::snapshot_incarnation(receiver);
        auto check = [&](const auto &bad) {
            CHECK_THROWS_WITH_AS((void)Codec::restore_transfer(receiver, bad),
                                 "native_state_transfer.event_history_mismatch",
                                 std::invalid_argument);
            CHECK_FALSE(epoch.expired());
            CHECK(Codec::serialize_world(receiver) == before);
        };
        auto mixed = later;
        REQUIRE(prior.events.identity == later.events.identity);
        mixed.events = prior.events;
        check(mixed);
        mixed = later;
        mixed.events.history.reset();
        check(mixed);
        mixed = later;
        mixed.step++;
        check(mixed);
        {
            auto lease = source.acquire_world_lease();
            REQUIRE(lease.world()
                        .get<EngagementEventRecorderRef>()
                        ->recorder->record_nearest_approach_event({}) == 1);
        }
        const auto appended = Codec::capture_transfer(source, 1, ids);
        REQUIRE(appended.world == later.world);
        REQUIRE(appended.clock == later.clock);
        REQUIRE(appended.events.identity != later.events.identity);
        mixed = later;
        mixed.events.history = appended.events.history;
        check(mixed);
        mixed.events = appended.events;
        check(mixed);
        mixed = later;
        mixed.clock = prior.clock;
        check(mixed);
        mixed = later;
        mixed.episode_seed++;
        check(mixed);
        mixed = later;
        mixed.world = before;
        check(mixed);
        CHECK_NOTHROW((void)Codec::restore_transfer(receiver, later));
        CHECK(epoch.expired());
    }

    TEST_CASE(
        "a valid RNG, scenario or matching scheduler from another capture cannot be spliced") {
        using Codec = runtime::contracts::NativeWorldStateCodec;
        const SimulationKernelCompositionOptions legacy{
            .phase_policy = runtime::systems::PipelinePhasePolicy::LegacyRegistrationOrder};
        SimulationKernel source, other, alternate(legacy);
        runtime::contracts::NativeLocalEntityIndex ids;
        source.reset(111);
        source.set_wind(3, 0);
        const auto saved = Codec::capture_transfer(source, 0, ids);
        other.reset(222);
        other.set_wind(22, 0);
        const auto different = Codec::capture_transfer(other, 0, ids);
        auto refuse = [&](SimulationKernel &receiver, const auto &mixed) {
            const auto before = Codec::capture_transfer(receiver, 0, ids);
            REQUIRE(before.execution == mixed.execution);
            const auto epoch = Codec::snapshot_incarnation(receiver);
            CHECK_THROWS_WITH_AS((void)Codec::restore_transfer(receiver, mixed),
                                 "native_state_transfer.event_history_mismatch",
                                 std::invalid_argument);
            CHECK_FALSE(epoch.expired());
            const auto after = Codec::capture_transfer(receiver, 0, ids);
            CHECK(after.world == before.world);
            CHECK(after.rng == before.rng);
            CHECK(after.clock == before.clock);
            CHECK(after.scenario == before.scenario);
            CHECK(after.events.identity == before.events.identity);
        };
        SimulationKernel receiver;
        auto mixed = saved;
        REQUIRE(saved.rng != different.rng);
        mixed.rng = different.rng;
        refuse(receiver, mixed);
        mixed = saved;
        mixed.scenario = different.scenario;
        refuse(receiver, mixed);
        source.set_wind(9, 0);
        const auto later = Codec::capture_transfer(source, 0, ids);
        REQUIRE(later.world == saved.world);
        REQUIRE(later.clock == saved.clock);
        REQUIRE(later.scenario != saved.scenario);
        mixed.scenario = later.scenario;
        refuse(receiver, mixed);
        alternate.reset(111);
        alternate.set_wind(3, 0);
        const auto other_plan = Codec::capture_transfer(alternate, 0, ids);
        REQUIRE(other_plan.world == saved.world);
        REQUIRE(other_plan.clock == saved.clock);
        REQUIRE(other_plan.execution != saved.execution);
        SimulationKernel matching(legacy);
        mixed = saved;
        mixed.execution = other_plan.execution;
        refuse(matching, mixed);
        CHECK_NOTHROW((void)Codec::restore_transfer(matching, other_plan));
        CHECK_NOTHROW((void)Codec::restore_transfer(receiver, saved));
        CHECK(Codec::capture_transfer(receiver, 0, ids).scenario == saved.scenario);
    }

    TEST_CASE("an inspection lease is allowed but an existing SimObject prevents installation") {
        using Codec = runtime::contracts::NativeWorldStateCodec;
        SimulationKernel source, occupied, inspected;
        {
            auto lease = source.acquire_world_lease();
            lease.world().entity("source_row").add<SimObject>();
        }
        {
            auto lease = occupied.acquire_world_lease();
            lease.world().entity("receiver_row").add<SimObject>();
        }
        runtime::contracts::NativeLocalEntityIndex ids;
        const auto saved = Codec::capture_transfer(source, 0, ids);
        const auto before = Codec::capture_world(occupied);
        REQUIRE(before.local_ids_by_key.contains("receiver_row"));
        const auto epoch = Codec::snapshot_incarnation(occupied);
        CHECK_THROWS_WITH_AS((void)Codec::restore_transfer(occupied, saved),
                             "native transfer requires a matching pristine receiver",
                             std::invalid_argument);
        CHECK_FALSE(epoch.expired());
        const auto after = Codec::capture_world(occupied);
        CHECK(after.payload == before.payload);
        CHECK(after.local_ids_by_key == before.local_ids_by_key);
        {
            auto lease = inspected.acquire_world_lease();
            REQUIRE(lease.world().count<SimObject>() == 0);
        }
        CHECK(Codec::restore_transfer(inspected, saved).contains("source_row"));
    }

    TEST_CASE("event history keeps frame rewind and pending association private to each receiver") {
        using Codec = runtime::contracts::NativeWorldStateCodec;
        SimulationKernel source, left, right;
        const auto initial_clock = Codec::serialize_clock(source, 0, 1);
        source.step();
        source.step();
        auto record = [](SimulationKernel &kernel) {
            auto lease = kernel.acquire_world_lease();
            return lease.world()
                .get<EngagementEventRecorderRef>()
                ->recorder->record_nearest_approach_event({});
        };
        REQUIRE(record(source) == 1);
        runtime::contracts::NativeLocalEntityIndex ids;
        const auto saved = Codec::capture_transfer(source, 2, ids);
        (void)Codec::restore_transfer(left, saved);
        (void)Codec::restore_transfer(right, saved);
        CHECK(record(left) == 2);
        CHECK(left.export_recent_engagement_events().nearest_approach_events.size() == 2);
        REQUIRE(Codec::restore_clock(right, to_bytes(initial_clock)));
        CHECK(record(right) == 1);
        CHECK(right.export_recent_engagement_events().nearest_approach_events.size() == 1);
        CHECK(record(source) == 2);
        CHECK(record(left) == 3);
        CHECK(record(right) == 2);
    }

    TEST_CASE("event history refuses a pending-only receiver without clearing it") {
        using Codec = runtime::contracts::NativeWorldStateCodec;
        SimulationKernel source, receiver;
        runtime::contracts::NativeLocalEntityIndex ids;
        const auto selected = Codec::capture_transfer(source, 0, ids);
        auto lease = receiver.acquire_world_lease();
        auto *store = dynamic_cast<IEngagementEventStore *>(
            lease.world().get<EngagementEventRecorderRef>()->recorder);
        REQUIRE(store);
        store->set_pending_effects_launch_event_id(79);
        const auto epoch = Codec::snapshot_incarnation(receiver);
        CHECK_THROWS_WITH_AS((void)Codec::restore_transfer(receiver, selected),
                             "native_state_transfer.event_receiver_not_pristine",
                             std::invalid_argument);
        CHECK_FALSE(epoch.expired());
        CHECK(store->record_effects_damage_event({}) == 1);
        const auto recorded = store->export_recent_events_sorted();
        REQUIRE(recorded.diagnostics_traces.size() == 1);
        CHECK(recorded.diagnostics_traces.front().launch_event_id == 79);
    }

    TEST_CASE("event history clears retired handles and preserves the replacement generation") {
        using Codec = runtime::contracts::NativeWorldStateCodec;
        SimulationKernel source;
        std::uint64_t removed = 0, replacement = 0;
        {
            auto lease = source.acquire_world_lease();
            auto &world = lease.world();
            auto old = world.entity("retired").add<SimObject>();
            removed = old.id();
            auto *recorder = world.get<EngagementEventRecorderRef>()->recorder;
            EngagementNearestApproachEventRecord record{};
            record.munition_entity_id = removed;
            recorder->record_nearest_approach_event(record);
            old.destruct();
            replacement = world.entity("replacement").add<SimObject>().id();
            REQUIRE(static_cast<std::uint32_t>(replacement) == static_cast<std::uint32_t>(removed));
            REQUIRE(replacement != removed);
            record.munition_entity_id = replacement;
            recorder->record_nearest_approach_event(record);
        }
        runtime::contracts::NativeLocalEntityIndex ids;
        const auto saved = Codec::capture_transfer(source, 0, ids);
        SimulationKernel receiver;
        const auto restored = Codec::restore_transfer(receiver, saved);
        const auto events = receiver.export_recent_engagement_events();
        REQUIRE(events.nearest_approach_events.size() == 2);
        const auto &rows = events.nearest_approach_events;
        CHECK(rows[0].header.munition.entity_id == 0);
        CHECK(rows[1].header.munition.entity_id == restored.at("replacement"));
        CHECK(rows[0].header.event_id != rows[1].header.event_id);
        CHECK(source.export_recent_engagement_events()
                  .nearest_approach_events.front()
                  .header.munition.entity_id == removed);
    }

    TEST_CASE(
        "event history does not overwrite an already used recorder in a nominally fresh World") {
        using Codec = runtime::contracts::NativeWorldStateCodec;
        SimulationKernel source, receiver;
        source.reset(81);
        runtime::contracts::NativeLocalEntityIndex ids;
        const auto transfer = Codec::capture_transfer(source, 0, ids);
        {
            auto lease = receiver.acquire_world_lease();
            lease.world()
                .get<EngagementEventRecorderRef>()
                ->recorder->record_nearest_approach_event({});
        }
        const auto before = Codec::serialize_world(receiver);
        const auto epoch = Codec::snapshot_incarnation(receiver);
        CHECK_THROWS_AS((void)Codec::restore_transfer(receiver, transfer), std::invalid_argument);
        CHECK_FALSE(epoch.expired());
        CHECK(Codec::serialize_world(receiver) == before);
        CHECK(receiver.export_recent_engagement_events().nearest_approach_events.size() == 1);
    }

    TEST_CASE("fixed-step execution rejects changes in the actual Flecs cadence") {
        using Codec = runtime::contracts::NativeWorldStateCodec;
        SimulationKernel source;
        const auto baseline = Codec::capture_execution(source);
        {
            auto lease = source.acquire_world_lease();
            lease.world().entity("Active").add<SimObject>().set<ForceAccumulator>({.fx = 123.0});
        }
        CHECK(Codec::capture_execution(source) == baseline);
        runtime::contracts::NativeLocalEntityIndex ids;
        const auto saved = Codec::capture_transfer(source, 0, ids);
        auto refuse = [&](auto change) {
            SimulationKernel changed;
            {
                auto lease = changed.acquire_world_lease();
                const auto node = lease.world().lookup("ClearForces");
                REQUIRE(node.is_valid());
                change(lease.world().c_ptr(), node.id());
            }
            constexpr auto reason = "native_state_transfer.unsupported_scheduler_cadence";
            CHECK_THROWS_WITH_AS((void)Codec::capture_execution(changed), reason,
                                 std::runtime_error);
            const auto before = Codec::serialize_world(changed);
            const auto epoch = Codec::snapshot_incarnation(changed);
            CHECK_THROWS_WITH_AS((void)Codec::capture_transfer(changed, 0, ids), reason,
                                 std::runtime_error);
            CHECK_THROWS_WITH_AS((void)Codec::restore_transfer(changed, saved), reason,
                                 std::runtime_error);
            CHECK_FALSE(epoch.expired());
            CHECK(Codec::serialize_world(changed) == before);
        };
        refuse([](auto *world, auto node) { ecs_set_interval(world, node, 1.0); });
        refuse([](auto *world, auto node) { ecs_set_rate(world, node, 2, 0); });
        refuse([](auto *world, auto node) {
            ecs_set_tick_source(world, node, ecs_set_interval(world, 0, 1.0));
        });
        refuse([](auto *world, auto) { ecs_set_time_scale(world, 0.5); });
        SimulationKernel child;
        (void)Codec::restore_transfer(child, saved);
        for (std::uint64_t step = 1; step <= 3; ++step) {
            source.step();
            child.step();
            CHECK(Codec::capture_execution(source) == baseline);
            CHECK(Codec::serialize_world(child) == Codec::serialize_world(source));
            CHECK(Codec::serialize_clock(child, step, step + 1) ==
                  Codec::serialize_clock(source, step, step + 1));
        }
        auto lease = child.acquire_world_lease();
        const auto *forces = lease.world().lookup("Active").get<ForceAccumulator>();
        REQUIRE(forces);
        CHECK(forces->fx == 0.0);
    }

    TEST_CASE(
        "transfer execution covers every registered component population and special column") {
        using Codec = runtime::contracts::NativeWorldStateCodec;
        using Profile = runtime::systems::BuiltinExecutionProfile;
        namespace physics = runtime::mechanisms::reference_physics;
        SimulationKernel source{std::string(
            runtime::contracts::generated::kMechanismReferenceResolvedExecutionPlanJson)};
        const auto baseline = Codec::capture_execution(source);
        const auto common =
            runtime::systems::selected_contribution_view(Profile::DefaultCompatibility);
        const auto reference =
            runtime::systems::selected_contribution_view(Profile::MechanismReferenceV1);
        std::unordered_set<std::string_view> owned;
        for (const auto &domain : runtime::systems::all_domain_contribution_manifests()) {
            for (const auto &row : domain.components) {
                REQUIRE(owned.insert(row.component_id).second);
            }
        }
        // Independent receiver-side inventory. No pointer binding or persistent
        // singleton belongs in a SimObject table. New unreflected columns must
        // acquire an explicit codec, not an exemption from this check.
        const std::unordered_set<std::string_view> singleton{
            "StableIdentityState", "EffectsModelRef",     "EngagementEventRecorderRef",
            "SensorModelRef",      "AcousticModelRef",    "ControlModelRef",
            "GuidanceModelRef",    "EnvironmentModelRef", "WeaponReleaseServiceRef"};
        const std::unordered_set<std::string_view> custom{"SystemHealth", "ComponentDamageState",
                                                          "Missile", "HitboxConfig"};
        std::unordered_set<ecs_entity_t> columns;
        const auto exercise = [&](std::string_view name, ecs_entity_t id, bool global) {
            CAPTURE(name);
            REQUIRE(id != 0);
            REQUIRE(columns.insert(id).second);
            {
                auto lease = source.acquire_world_lease();
                auto &world = lease.world();
                REQUIRE(ecs_is_alive(world.c_ptr(), id));
                REQUIRE(ecs_owns_id(world.c_ptr(), id, id) == global);
                // The component is valid; its table is deliberately outside
                // the owner's admitted population. No simulation runs here.
                world.entity("misplaced").add(id);
            }
            const auto reason = std::string(global ? "native_state_transfer.invalid_singleton:"
                                                   : "native_state_transfer.orphan_component:") +
                                std::string(name);
            CHECK_THROWS_WITH_AS((void)Codec::capture_execution(source), reason.c_str(),
                                 std::runtime_error);
            {
                auto lease = source.acquire_world_lease();
                lease.world().lookup("misplaced").destruct();
            }
        };
        const auto lookup = [&](std::string_view name, bool require_reflection) {
            auto lease = source.acquire_world_lease();
            auto *world = lease.world().c_ptr();
            const auto id = ecs_lookup(world, std::string(name).c_str());
            REQUIRE(id != 0);
            if (require_reflection) CHECK(ecs_has_id(world, id, ecs_id(EcsTypeSerializer)));
            return id;
        };
        std::size_t reflected = 0;
        for (const auto &row : common.components) {
            const auto name = row.component_id;
            CAPTURE(name);
            CHECK(owned.erase(name) == 1);
            const bool reflected_value = !singleton.contains(name) && !custom.contains(name);
            if (reflected_value) ++reflected;
            exercise(name, lookup(name, reflected_value), singleton.contains(name));
        }
        CHECK(owned.empty());
        CHECK(reflected + singleton.size() + custom.size() == common.components.size());
        const auto extra = reference.components.subspan(common.components.size());
        const std::array extensions{
            std::pair{"ReferenceThermalModel", flecs::type_id<physics::ThermalModel>()},
            std::pair{"ReferenceThermalState", flecs::type_id<physics::ThermalState>()},
            std::pair{"ReferenceThermalWorkspace", flecs::type_id<physics::ThermalWorkspace>()},
            std::pair{"ReferenceMotionModel", flecs::type_id<physics::MotionModel>()},
            std::pair{"ReferenceMotionState", flecs::type_id<physics::MotionState>()},
            std::pair{"ReferenceMotionWorkspace", flecs::type_id<physics::MotionWorkspace>()},
            std::pair{"ReferenceFailureState", flecs::type_id<physics::FailureState>()}};
        REQUIRE(extra.size() == extensions.size());
        for (const auto &[name, id] : extensions) {
            REQUIRE(std::count_if(extra.begin(), extra.end(),
                                  [&](const auto &row) { return row.component_id == name; }) == 1);
            exercise(name, id, std::string_view(name) == "ReferenceFailureState");
        }
        for (const auto *name : {"AircraftVulnerabilityProfile", "HitboxConfigRef",
                                 "AircraftVulnerabilityProfileRef"}) {
            exercise(name, lookup(name, false), false);
        }
        CHECK(Codec::capture_execution(source) == baseline);
    }

    TEST_CASE("transfer execution cannot replace a pristine receiver with a divergent scheduler") {
        using Codec = runtime::contracts::NativeWorldStateCodec;
        SimulationKernel source;
        source.reset(119);
        runtime::contracts::NativeLocalEntityIndex ids;
        const auto transfer = Codec::capture_transfer(source, 0, ids);
        SimulationKernel receiver;
        const auto before = Codec::serialize_world(receiver);
        const auto epoch = Codec::snapshot_incarnation(receiver);
        {
            auto lease = receiver.acquire_world_lease();
            lease.world().lookup("ClearForces").disable();
        }
        CHECK_THROWS_WITH_AS((void)Codec::restore_transfer(receiver, transfer),
                             "native_state_transfer.scheduler_topology_mismatch",
                             std::runtime_error);
        CHECK_FALSE(epoch.expired());
        CHECK(Codec::serialize_world(receiver) == before);
        {
            auto lease = receiver.acquire_world_lease();
            lease.world().lookup("ClearForces").enable();
        }
        CHECK_NOTHROW((void)Codec::restore_transfer(receiver, transfer));
        CHECK(epoch.expired());
        CHECK(Codec::serialize_world(receiver) == Codec::serialize_world(source));
    }

    TEST_CASE("transfer execution selection is independently required for historical receivers") {
        using Codec = runtime::contracts::NativeWorldStateCodec;
        SimulationKernel source;
        source.reset(918);
        runtime::contracts::NativeLocalEntityIndex ids;
        const auto selected = Codec::capture_transfer(source, 0, ids);
        SimulationKernel receiver;
        const auto before = Codec::serialize_world(receiver);
        const auto epoch = Codec::snapshot_incarnation(receiver);
        const auto refuse = [&](auto change) {
            auto wrong = selected;
            change(wrong.execution);
            CHECK_THROWS_AS((void)Codec::restore_transfer(receiver, wrong), std::invalid_argument);
            CHECK_FALSE(epoch.expired());
            CHECK(Codec::serialize_world(receiver) == before);
        };
        refuse([](auto &e) { e.domains = runtime::systems::ContributionDomain::Core; });
        refuse([](auto &e) {
            e.phases = runtime::systems::PipelinePhasePolicy::LegacyRegistrationOrder;
        });
        refuse([](auto &e) { e.executable_graph = std::string(64, '1'); });
        refuse([](auto &e) { e.resolved_composition = std::string(64, '2'); });
        refuse([](auto &e) { e.scheduler_topology = std::string(64, '3'); });
        CHECK_NOTHROW((void)Codec::restore_transfer(receiver, selected));
        CHECK(epoch.expired());
        CHECK(Codec::serialize_world(receiver) == Codec::serialize_world(source));
    }

    TEST_CASE("transfer execution checks receiver phase policy before any installation") {
        using Codec = runtime::contracts::NativeWorldStateCodec;
        SimulationKernel source;
        source.reset(239);
        source.step();
        runtime::contracts::NativeLocalEntityIndex ids;
        const auto transfer = Codec::capture_transfer(source, 1, ids);
        SimulationKernel wrong(SimulationKernelCompositionOptions{
            .phase_policy = runtime::systems::PipelinePhasePolicy::LegacyRegistrationOrder});
        REQUIRE(source.executable_composition_graph_sha256() ==
                wrong.executable_composition_graph_sha256());
        const auto before = Codec::serialize_world(wrong);
        const auto prior_rng = Codec::serialize_rng(wrong);
        const auto epoch = Codec::snapshot_incarnation(wrong);
        CHECK_THROWS((void)Codec::restore_transfer(wrong, transfer));
        CHECK_FALSE(epoch.expired());
        CHECK(Codec::serialize_world(wrong) == before);
        CHECK(Codec::serialize_rng(wrong) == prior_rng);
        SimulationKernel receiver;
        CHECK_NOTHROW((void)Codec::restore_transfer(receiver, transfer));
        source.step();
        receiver.step();
        CHECK(Codec::serialize_world(receiver) == Codec::serialize_world(source));
        CHECK(Codec::serialize_clock(receiver, 2, 3) == Codec::serialize_clock(source, 2, 3));
    }

    TEST_CASE("hidden SimObject tags cannot enter restore or replace an existing World") {
        SimulationKernel source;
        source.reset(71);
        const auto blue = source.spawn_unit(Side::Blue, "Aircraft", 100.0, 200.0, 5000.0, 0.0, 0.0,
                                            0.0, 0.0, 180.0, 0.0);
        REQUIRE(blue.is_valid());
        const auto bytes = runtime::contracts::serialize_native_world_state(source);
        for (const auto tag : {EcsDisabled, EcsPrefab}) {
            CAPTURE(tag);
            SimulationKernel receiver;
            receiver.reset(999);
            const auto before = runtime::contracts::serialize_native_world_state(receiver);
            auto document = nlohmann::json::parse(bytes);
            REQUIRE_FALSE(document.at("results").empty());
            {
                auto lease = receiver.acquire_world_lease();
                const auto name = lease.world().entity(tag).path(".", "");
                REQUIRE(ecs_lookup(lease.world().c_ptr(), name.c_str()) == tag);
                document.at("results").back().at("tags").push_back(name.c_str());
            }
            CHECK_FALSE(runtime::contracts::restore_native_world_state(receiver,
                                                                       to_bytes(document.dump())));
            CHECK(runtime::contracts::serialize_native_world_state(receiver) == before);
            CHECK(runtime::contracts::restore_native_world_state(receiver, to_bytes(bytes)));
            CHECK(runtime::contracts::serialize_native_world_state(receiver) == bytes);
        }
    }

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

    TEST_CASE("Missile v6 preserves nondefault guidance estimator tracker and diagnostic state") {
        SimulationKernel source;
        SimulationKernel target;
        source.reset(71);
        target.reset(72);
        install_missile(source, nondefault_missile());
        auto before =
            nlohmann::json::parse(runtime::contracts::serialize_native_world_state(source));
        const auto &payload = missile_payload(before);
        CHECK(payload.at("schema") == "missile-runtime.v6");
        for (const char *field : missile_v5_fields)
            CHECK(payload.contains(field));
        CHECK(payload.at("pn_los_rate_source") == 1);
        CHECK(payload.at("target_kinematics_estimator") == 2);
        CHECK(payload.at("capture_guidance_mode") == 0);
        CHECK(payload.at("target_tracker_alpha") == bits(0.73));
        CHECK(payload.at("target_tracker_beta") == bits(0.21));
        CHECK(payload.at("target_tracker_gamma") == bits(0.08));
        CHECK(payload.at("guidance_previous_world_los_valid") == true);
        CHECK(payload.at("guidance_previous_world_los_x") == bits(0.125));
        CHECK(payload.at("guidance_previous_world_los_y") == bits(-0.25));
        CHECK(payload.at("guidance_previous_world_los_z") == bits(0.5));
        CHECK(payload.at("guidance_previous_world_los_time_s") == bits(0.0625));
        CHECK(payload.at("target_measurement_fresh") == true);
        CHECK(payload.at("target_measurement_rejected_nonmonotonic") == true);
        CHECK(payload.at("target_duplicate_measurement_count") == 17);
        CHECK(payload.at("target_estimator_update_dt_s") == bits(0.0625));
        CHECK(payload.at("target_measurement_age_s") == bits(0.125));
        CHECK(payload.at("target_measurement_x_m") == bits(120.5));
        CHECK(payload.at("target_measurement_y_m") == bits(-42.25));
        CHECK(payload.at("target_measurement_z_m") == bits(3010.0));
        CHECK(payload.at("target_prediction_x_m") == bits(121.5));
        CHECK(payload.at("target_prediction_y_m") == bits(-43.25));
        CHECK(payload.at("target_prediction_z_m") == bits(3009.5));
        CHECK(payload.at("target_residual_x_m") == bits(-1.0));
        CHECK(payload.at("target_residual_y_m") == bits(1.0));
        CHECK(payload.at("target_residual_z_m") == bits(0.5));
        CHECK(payload.at("target_residual_norm_m") == bits(1.5));
        CHECK(payload.at("world_cv_target_tracker").at("accepted_measurement_count") == 111);
        const auto &cva = payload.at("world_cva_target_tracker");
        CHECK(cva.at("measurement_history_count") == 100);
        CHECK(cva.at("measurement_history_next") == 11);
        CHECK(cva.at("measurement_history_positions").at(99).at(0) == bits(99.25));
        CHECK(cva.at("measurement_history_times").at(99) == bits(99 * 0.05));
        CHECK(payload.at("guidance_acceleration_diagnostics").at("postclamp").at(3) == bits(20.0));
        REQUIRE(runtime::contracts::restore_native_world_state(target, to_bytes(before.dump())));
        CHECK(nlohmann::json::parse(runtime::contracts::serialize_native_world_state(target)) ==
              before);
        // IEEE state is a bit contract, including NaN payloads, infinities and signed zero.
        auto exact = nondefault_missile();
        exact.target_tracker_alpha = std::bit_cast<double>(std::uint64_t{0x7ff8000000000421});
        exact.target_residual_z_m = -0.0;
        exact.world_cva_target_tracker.measurement_history_times[99] =
            -std::numeric_limits<double>::infinity();
        {
            auto lease = source.acquire_world_lease();
            const auto entity = lease.world().lookup("CodecMissile");
            const auto *old = entity.get<Missile>();
            REQUIRE(old != nullptr);
            exact.attacker_id = old->attacker_id;
            exact.target_id = old->target_id;
            entity.set<Missile>(exact);
        }
        const auto encoded = runtime::contracts::serialize_native_world_state(source);
        REQUIRE(runtime::contracts::restore_native_world_state(target, to_bytes(encoded)));
        CHECK(runtime::contracts::serialize_native_world_state(target) == encoded);
    }

    TEST_CASE("historical Missile v3, v4, and v5 import with explicit guidance and ref defaults") {
        SimulationKernel source;
        source.reset(71);
        install_missile(source, nondefault_missile());
        auto current =
            nlohmann::json::parse(runtime::contracts::serialize_native_world_state(source));
        auto flatten_v6_profiles_to_legacy = [](nlohmann::json &payload) {
            auto wh_flat = payload.at("warhead_profile").at("payload");
            for (const char *extra :
                 {"fragment_angular_distribution", "fragment_polar_concentration",
                  "fragment_isotropic_fraction", "fragment_azimuthal_modulation",
                  "fragment_azimuthal_lobes", "fragment_azimuthal_phase_deg",
                  "continuous_rod_spatial_model", "continuous_rod_band_half_angle_deg",
                  "continuous_rod_azimuthal_samples", "continuous_rod_polar_samples",
                  "continuous_rod_azimuthal_phase_deg", "projection_curve_floor_effect_scale",
                  "projection_near_field_floor_enabled"}) {
                wh_flat.erase(extra);
            }
            payload["warhead_profile"] = std::move(wh_flat);
            payload["fuze_profile"] = payload.at("fuze_profile").at("payload");
        };
        for (const int version : {3, 4, 5}) {
            CAPTURE(version);
            auto legacy = current;
            auto &payload = missile_payload(legacy);
            payload["schema"] = "missile-runtime.v" + std::to_string(version);
            flatten_v6_profiles_to_legacy(payload);
            if (version < 5) {
                for (const char *field : missile_v5_fields)
                    REQUIRE(payload.erase(field) == 1);
            }
            if (version == 3) {
                payload.erase("seeker_decoy_rejection");
                payload.erase("seeker_resolution_cell_m");
                payload.erase("evaluated_decoy_serials");
            }
            // Historical counts are frozen independently of the new encoder.
            const std::size_t expected_legacy_size =
                version == 3 ? 136 : (version == 4 ? 139 : missile_payload(current).size());
            CHECK(payload.size() == expected_legacy_size);
            SimulationKernel target;
            target.reset(72);
            REQUIRE(
                runtime::contracts::restore_native_world_state(target, to_bytes(legacy.dump())));
            auto migrated =
                nlohmann::json::parse(runtime::contracts::serialize_native_world_state(target));
            auto expected = current;
            auto &expected_missile = missile_payload(expected);
            // Use a separately serialized default component to check all migration defaults.
            SimulationKernel defaults;
            defaults.reset(73);
            install_missile(defaults, Missile{});
            auto default_world =
                nlohmann::json::parse(runtime::contracts::serialize_native_world_state(defaults));
            const auto &default_payload = missile_payload(default_world);
            if (version < 5) {
                for (const char *field : missile_v5_fields) {
                    expected_missile[field] = default_payload.at(field);
                }
            }
            if (version == 3) {
                for (const char *field : {"seeker_decoy_rejection", "seeker_resolution_cell_m",
                                          "evaluated_decoy_serials"}) {
                    expected_missile[field] = default_payload.at(field);
                }
            }
            CHECK(migrated == expected);
            {
                auto lease = target.acquire_world_lease();
                const auto *restored = lease.world().lookup("CodecMissile").get<Missile>();
                REQUIRE(restored != nullptr);
                if (version < 5) {
                    CHECK(restored->pn_los_rate_source == 0);
                    CHECK(restored->target_kinematics_estimator == 0);
                    CHECK(restored->capture_guidance_mode == 1);
                    CHECK(std::isnan(restored->target_tracker_alpha));
                    CHECK_FALSE(restored->world_cva_target_tracker.position_valid);
                    CHECK(restored->world_cva_target_tracker.measurement_history_count == 0);
                } else {
                    CHECK(restored->pn_los_rate_source == 1);
                    CHECK(restored->target_kinematics_estimator == 2);
                    CHECK(restored->capture_guidance_mode == 0);
                }
                CHECK(restored->seeker_decoy_rejection == (version == 3 ? 1.0 : 0.625));
            }
        }
    }

    TEST_CASE("malformed Missile v6 and mixed legacy shapes reject without world mutation") {
        SimulationKernel source;
        SimulationKernel target;
        source.reset(71);
        target.reset(72);
        install_missile(source, nondefault_missile());
        const auto current =
            nlohmann::json::parse(runtime::contracts::serialize_native_world_state(source));
        const auto target_before = runtime::contracts::serialize_native_world_state(target);
        auto reject = [&](const std::function<void(nlohmann::json &)> &mutate) {
            auto invalid = current;
            mutate(missile_payload(invalid));
            CHECK_FALSE(
                runtime::contracts::restore_native_world_state(target, to_bytes(invalid.dump())));
            CHECK(runtime::contracts::serialize_native_world_state(target) == target_before);
        };
        for (const char *field : missile_v5_fields) {
            CAPTURE(field);
            reject([&](auto &payload) { payload.erase(field); });
        }
        reject([](auto &p) { p["unexpected"] = false; });
        reject([](auto &p) {
            p.erase("target_tracker_alpha");
            p["typo"] = bits(0.73);
        });
        reject([](auto &p) { p["schema"] = 6; });
        reject([](auto &p) { p["schema"] = "missile-runtime.v7"; });
        reject([](auto &p) { p["warhead_profile"] = p.at("warhead_profile").at("payload"); });
        reject([](auto &p) { p["fuze_profile"] = p.at("fuze_profile").at("payload"); });
        reject([](auto &p) {
            p["warhead_profile"] = {{"schema", "catalog-ref.v1"},
                                    {"unit_name", "Missing_Missile_Unit"},
                                    {"content_sha256", std::string(64, 'a')}};
        });
        reject([](auto &p) {
            p["fuze_profile"] = {{"schema", "catalog-ref.v1"},
                                 {"unit_name", "Missing_Missile_Unit"},
                                 {"content_sha256", "not-a-sha256"}};
        });
        reject([](auto &p) { p["target_tracker_alpha"] = 0.73; });
        reject([](auto &p) { p["target_tracker_alpha"] = "not-f64-bits"; });
        reject([](auto &p) { p["target_measurement_fresh"] = 1; });
        reject([](auto &p) { p["pn_los_rate_source"] = 1.5; });
        reject(
            [](auto &p) { p["pn_los_rate_source"] = std::numeric_limits<std::uint64_t>::max(); });
        reject([](auto &p) { p["target_duplicate_measurement_count"] = -1; });
        reject([](auto &p) { p["target_duplicate_measurement_count"] = std::uint64_t{1} << 32; });
        reject([](auto &p) { p["world_cv_target_tracker"].erase("velocity_valid"); });
        reject([](auto &p) { p["world_cv_target_tracker"]["extra"] = false; });
        reject(
            [](auto &p) { p["world_cv_target_tracker"]["last_residual_world_m"] = {bits(1.0)}; });
        reject([](auto &p) { p["world_cva_target_tracker"]["measurement_history_count"] = 101; });
        reject([](auto &p) { p["world_cva_target_tracker"]["measurement_history_next"] = 100; });
        reject([](auto &p) { p["world_cva_target_tracker"]["measurement_history_next"] = -1; });
        reject([](auto &p) {
            p["world_cva_target_tracker"]["measurement_history_positions"].erase(99);
        });
        reject([](auto &p) {
            p["world_cva_target_tracker"]["measurement_history_times"][99] = "bad";
        });
        reject([](auto &p) { p["guidance_acceleration_diagnostics"]["pn"].push_back(bits(0.0)); });
        reject([](auto &p) { p["guidance_acceleration_diagnostics"].erase("postclamp"); });
        reject([](auto &p) { p["schema"] = "missile-runtime.v5"; });
        for (const char *schema : {"missile-runtime.v3", "missile-runtime.v4"}) {
            reject([&](auto &p) { p["schema"] = schema; });
            reject([&](auto &p) {
                p["schema"] = schema;
                for (const char *field : missile_v5_fields)
                    p.erase(field);
                if (std::string(schema) == "missile-runtime.v3") {
                    p.erase("seeker_decoy_rejection");
                    p.erase("seeker_resolution_cell_m");
                    p.erase("evaluated_decoy_serials");
                }
                p["target_tracker_alpha"] = bits(0.73);
            });
        }
    }

    TEST_CASE("native Missile fork continues world CV and CVA guidance deterministically") {
        using Access = runtime::facade::testing::RuntimeFacadeTestAccess;
        for (const int estimator : {1, 2}) {
            CAPTURE(estimator);
            RuntimeFacade facade(1);
            auto &parent = Access::world_batch_runtime(facade).world_raw_quarantine(0);
            auto missile = nondefault_missile();
            missile.target_kinematics_estimator = estimator;
            install_missile(parent, missile);
            {
                auto lease = parent.acquire_world_lease();
                auto *sensor = lease.world().lookup("CodecMissile").get_mut<Sensor>();
                REQUIRE(sensor != nullptr);
                // Supply fresh native seeker detections each tick, not a stale
                // default aircraft scan held for the entire short fork horizon.
                // Narrow the seeker angular noise from the 1.0 deg wide-beam
                // aircraft default (which produces ~2.5 km/s apparent cross-range
                // steps over a single 0.05 s interval at 5 km and can trip the
                // 2000 m/s tracker kinematic gate) while keeping nonzero noise so
                // stochastic RNG transfer across the fork remains covered.
                sensor->scan_period = 0.0;
                sensor->bearing_noise_std = 0.1;
            }
            for (int i = 0; i < 4; ++i)
                facade.step_batch();
            auto branch = facade.fork_native_branch(0, std::string(64, 'a'), 5);
            REQUIRE(branch != nullptr);
            auto &child = Access::native_branch_kernel(*branch);
            CHECK(runtime::contracts::serialize_native_world_state(child) ==
                  runtime::contracts::serialize_native_world_state(parent));
            double initial_x = 0;
            std::uint32_t initial_count = 0;
            {
                auto lease = parent.acquire_world_lease();
                const auto entity = lease.world().lookup("CodecMissile");
                const auto *state = entity.get<Missile>();
                REQUIRE(state != nullptr);
                REQUIRE(state->active);
                REQUIRE(state->guidance_previous_world_los_valid);
                initial_x = entity.get<Transform>()->x;
                initial_count = estimator == 1
                                    ? state->world_cv_target_tracker.accepted_measurement_count
                                    : state->world_cva_target_tracker.accepted_measurement_count;
            }
            for (int i = 0; i < 5; ++i) {
                facade.step_batch();
                REQUIRE(branch->step_pilot_actions({}));
                CHECK(runtime::contracts::serialize_native_world_state(child) ==
                      runtime::contracts::serialize_native_world_state(parent));
                CHECK(branch->snapshot_facts() == facade.native_snapshot_facts());
            }
            {
                auto lease = child.acquire_world_lease();
                const auto entity = lease.world().lookup("CodecMissile");
                const auto *state = entity.get<Missile>();
                REQUIRE(state != nullptr);
                CHECK(entity.get<Transform>()->x != initial_x);
                const auto final_count =
                    estimator == 1 ? state->world_cv_target_tracker.accepted_measurement_count
                                   : state->world_cva_target_tracker.accepted_measurement_count;
                CHECK(final_count > initial_count);
            }
        }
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
        std::size_t removed = 0;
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

    TEST_CASE("world serialization remaps provenance_entity_id and sender_entity_id across "
              "non-identical entity ids and enforces invalid-reference rules") {
        using json = nlohmann::json;
        SimulationKernel source;
        source.reset(311);
        // Shift source entity ids so live entity ids differ from a fresh target kernel.
        for (int i = 0; i < 7; ++i) {
            const auto dummy = source.spawn_unit(Side::Neutral, "Aircraft", 0.0, 0.0, 1000.0, 0.0,
                                                 0.0, 0.0, 0.0, 100.0, 0.0);
            REQUIRE(dummy.is_valid());
            auto lease = source.acquire_world_lease();
            lease.world().entity(dummy.id()).destruct();
        }

        const auto hq = source.spawn_unit(Side::Blue, "Aircraft", -1000.0, 0.0, 5000.0, 0.0, 0.0,
                                          0.0, 0.0, 180.0, 0.0);
        const auto blue = source.spawn_unit(Side::Blue, "Aircraft", 0.0, 0.0, 3000.0, 0.0, 0.0, 0.0,
                                            0.0, 200.0, 0.0);
        const auto target_a = source.spawn_unit(Side::Red, "Aircraft", 0.0, 12000.0, 3000.0, 180.0,
                                                0.0, 0.0, 0.0, -200.0, 0.0);
        const auto target_b = source.spawn_unit(Side::Red, "Aircraft", 4000.0, 14000.0, 3000.0,
                                                180.0, 0.0, 0.0, 0.0, -200.0, 0.0);
        const auto ephemeral = source.spawn_unit(Side::Red, "Aircraft", -4000.0, 14000.0, 3000.0,
                                                 180.0, 0.0, 0.0, 0.0, -200.0, 0.0);
        REQUIRE(hq.is_valid());
        REQUIRE(blue.is_valid());
        REQUIRE(target_a.is_valid());
        REQUIRE(target_b.is_valid());
        REQUIRE(ephemeral.is_valid());

        {
            auto lease = source.acquire_world_lease();
            auto world = lease.world();
            world.entity(hq.id()).set_name("R501_HQ");
            world.entity(blue.id()).set_name("R501_Blue");
            world.entity(target_a.id()).set_name("R501_TargetA");
            world.entity(target_b.id()).set_name("R501_TargetB");

            CommandLink link{};
            link.enable_terrain_los = true;
            link.enable_jamming_sinr = true;
            link.sender_entity_id = hq.id();
            world.entity(blue.id()).set<CommandLink>(link);

            TrackDatabase db{};
            db.kinematic_association_enabled = true;
            db.independent_iff_nctr_enabled = true;
            SystemTrack confirmed{};
            confirmed.track_id = 1;
            confirmed.entity_id = 0;
            confirmed.provenance_entity_id = target_a.id();
            SystemTrack expired_track{};
            expired_track.track_id = 2;
            expired_track.entity_id = 0;
            expired_track.provenance_entity_id = ephemeral.id();
            db.tracks = {confirmed, expired_track};

            SystemTrack tentative{};
            tentative.track_id = 3;
            tentative.entity_id = 0;
            tentative.provenance_entity_id = target_b.id();
            db.tentative_tracks = {tentative};
            world.entity(blue.id()).set<TrackDatabase>(db);

            world.entity(ephemeral.id()).destruct();
        }

        const std::string serialized = runtime::contracts::serialize_native_world_state(source);
        const auto parsed = json::parse(serialized);
        bool saw_remapped_sender = false;
        bool saw_remapped_provenance_a = false;
        bool saw_remapped_provenance_b = false;
        bool saw_cleared_expired_provenance = false;
        for (const auto &entity : parsed.at("results")) {
            if (entity.value("name", "") != "R501_Blue") {
                continue;
            }
            const auto &components = entity.at("components");
            const auto &link_json = components.at("CommandLink");
            REQUIRE(link_json.at("sender_entity_id").is_object());
            CHECK(link_json.at("sender_entity_id").at("$entity") == "R501_HQ");
            saw_remapped_sender = true;

            const auto &db_json = components.at("TrackDatabase");
            REQUIRE(db_json.at("tracks").size() == 2);
            REQUIRE(db_json.at("tracks")[0].at("provenance_entity_id").is_object());
            CHECK(db_json.at("tracks")[0].at("provenance_entity_id").at("$entity") ==
                  "R501_TargetA");
            saw_remapped_provenance_a = true;
            CHECK(db_json.at("tracks")[1].at("provenance_entity_id") == 0);
            saw_cleared_expired_provenance = true;

            REQUIRE(db_json.at("tentative_tracks").size() == 1);
            REQUIRE(db_json.at("tentative_tracks")[0].at("provenance_entity_id").is_object());
            CHECK(db_json.at("tentative_tracks")[0].at("provenance_entity_id").at("$entity") ==
                  "R501_TargetB");
            saw_remapped_provenance_b = true;
        }
        CHECK(saw_remapped_sender);
        CHECK(saw_remapped_provenance_a);
        CHECK(saw_remapped_provenance_b);
        CHECK(saw_cleared_expired_provenance);

        SimulationKernel target;
        target.reset(911);
        REQUIRE(runtime::contracts::restore_native_world_state(target, to_bytes(serialized)));
        {
            auto lease = target.acquire_world_lease();
            auto world = lease.world();
            const auto r_hq = world.lookup("R501_HQ");
            const auto r_blue = world.lookup("R501_Blue");
            const auto r_ta = world.lookup("R501_TargetA");
            const auto r_tb = world.lookup("R501_TargetB");
            REQUIRE(r_hq.is_alive());
            REQUIRE(r_blue.is_alive());
            REQUIRE(r_ta.is_alive());
            REQUIRE(r_tb.is_alive());

            // Verify source and destination entity ids actually differ so rebinding is proven.
            CHECK(r_hq.id() != hq.id());
            CHECK(r_ta.id() != target_a.id());
            CHECK(r_tb.id() != target_b.id());

            const auto *restored_link = r_blue.get<CommandLink>();
            const auto *restored_db = r_blue.get<TrackDatabase>();
            REQUIRE(restored_link != nullptr);
            REQUIRE(restored_db != nullptr);
            CHECK(restored_link->sender_entity_id == r_hq.id());
            REQUIRE(restored_db->tracks.size() == 2);
            CHECK(restored_db->tracks[0].provenance_entity_id == r_ta.id());
            CHECK(restored_db->tracks[1].provenance_entity_id == 0);
            REQUIRE(restored_db->tentative_tracks.size() == 1);
            CHECK(restored_db->tentative_tracks[0].provenance_entity_id == r_tb.id());
        }

        // Reject live non-SimObject escapes and out-of-range fabricated ids for both fields.
        std::uint64_t non_sim_id = 0;
        {
            auto lease = source.acquire_world_lease();
            non_sim_id = lease.world().entity().id();
            auto blue_ent = lease.world().entity(blue.id());
            auto db = *blue_ent.get<TrackDatabase>();
            db.tracks[0].provenance_entity_id = non_sim_id;
            blue_ent.set<TrackDatabase>(db);
        }
        CHECK_THROWS_WITH_AS((void)runtime::contracts::serialize_native_world_state(source),
                             doctest::Contains("provenance_entity_id"), std::runtime_error);

        {
            auto lease = source.acquire_world_lease();
            auto blue_ent = lease.world().entity(blue.id());
            auto db = *blue_ent.get<TrackDatabase>();
            db.tracks[0].provenance_entity_id = 999999999ULL;
            blue_ent.set<TrackDatabase>(db);
        }
        CHECK_THROWS_WITH_AS((void)runtime::contracts::serialize_native_world_state(source),
                             doctest::Contains("provenance_entity_id"), std::runtime_error);

        {
            auto lease = source.acquire_world_lease();
            auto blue_ent = lease.world().entity(blue.id());
            auto db = *blue_ent.get<TrackDatabase>();
            db.tracks[0].provenance_entity_id = target_a.id();
            blue_ent.set<TrackDatabase>(db);

            auto link = *blue_ent.get<CommandLink>();
            link.sender_entity_id = non_sim_id;
            blue_ent.set<CommandLink>(link);
        }
        CHECK_THROWS_WITH_AS((void)runtime::contracts::serialize_native_world_state(source),
                             doctest::Contains("sender_entity_id"), std::runtime_error);

        {
            auto lease = source.acquire_world_lease();
            auto blue_ent = lease.world().entity(blue.id());
            auto link = *blue_ent.get<CommandLink>();
            link.sender_entity_id = 999999999ULL;
            blue_ent.set<CommandLink>(link);
        }
        CHECK_THROWS_WITH_AS((void)runtime::contracts::serialize_native_world_state(source),
                             doctest::Contains("sender_entity_id"), std::runtime_error);
    }

    TEST_CASE("legacy_snapshot_migrator normalizes N-1 sensor reflection and opt-in rollback "
              "pre-image preserves live world on rejected payloads") {
        using json = nlohmann::json;
        json legacy_doc = {{"results", json::array({{{"components",
                                                      {{"Sensor",
                                                        {{"enforce_radar_horizon", true},
                                                         {"enable_ducting", false},
                                                         {"sea_clutter_enabled", true},
                                                         {"bearing_only", false}}}}}}})}};
        REQUIRE(
            runtime::contracts::legacy_snapshot_migrator::normalize_legacy_ecs_sensors(legacy_doc));
        const auto &migrated_sensor = legacy_doc.at("results").at(0).at("components").at("Sensor");
        CHECK_FALSE(migrated_sensor.contains("enforce_radar_horizon"));
        CHECK(migrated_sensor.at("enable_ducting").get<bool>() == true);
        CHECK(migrated_sensor.at("sea_clutter_enabled").get<bool>() == false);
        CHECK(migrated_sensor.at("bearing_only").get<bool>() == true);

        json mixed_rf_doc = {{"results", json::array({{{"components",
                                                        {{"Sensor",
                                                          {{"enforce_radar_horizon", true},
                                                           {"enable_ducting", false},
                                                           {"sea_clutter_enabled", true},
                                                           {"bearing_only", false},
                                                           {"rf_eirp_watts", 1000.0}}}}}}})}};
        CHECK_FALSE(runtime::contracts::legacy_snapshot_migrator::normalize_legacy_ecs_sensors(
            mixed_rf_doc));

        // Default restore (no pre-image overhead) leaves the live world intact when validation
        // fails.
        SimulationKernel kernel;
        kernel.reset(314);
        const auto unit = kernel.spawn_unit(Side::Blue, "Aircraft", 100.0, 200.0, 1500.0, 45.0, 0.0,
                                            0.0, 100.0, 100.0, 0.0);
        REQUIRE(unit.is_valid());
        const std::string baseline = runtime::contracts::serialize_native_world_state(kernel);
        CHECK_FALSE(runtime::contracts::restore_native_world_state(kernel, to_bytes("{invalid")));
        CHECK(json::parse(runtime::contracts::serialize_native_world_state(kernel)) ==
              json::parse(baseline));

        // Opt-in rollback pre-image path restores valid payloads and rejects malformed ones
        // cleanly.
        runtime::contracts::WorldRestoreOptions rollback_opts{};
        rollback_opts.capture_rollback_preimage = true;
        CHECK_FALSE(runtime::contracts::restore_native_world_state(kernel, to_bytes("{invalid"),
                                                                   rollback_opts));
        CHECK(runtime::contracts::restore_native_world_state(kernel, to_bytes(baseline),
                                                             rollback_opts));
        CHECK(json::parse(runtime::contracts::serialize_native_world_state(kernel)) ==
              json::parse(baseline));
    }

} // TEST_SUITE
