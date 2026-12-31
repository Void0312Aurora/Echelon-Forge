#include <doctest/doctest.h>

#include "components/basic/common.h"
#include "components/basic/stable_identity.h"
#include "components/basic/tags.h"
#include "components/systems/ew.h"
#include "components/systems/sensor.h"
#include "content/unit_definition_loader.h"
#include "core/engine/native_world_state_codec.h"
#include "core/engine/simulation_kernel.h"
#include "core/engine/testing/simulation_kernel_composition_test_access.h"
#include "core/interfaces/sensor_model.h"
#include "runtime/facade/internal/testing/runtime_facade_test_access.h"
#include "runtime/facade/runtime_facade.h"
#include "systems/systems/sensor_system.h"
#include "systems/system_contribution_registry.h"

#include "tests/sensor_visibility_fixture.h"

#include <algorithm>
#include <cmath>
#include <functional>
#include <limits>
#include <new>
#include <stdexcept>

namespace {
Detection hit(std::uint64_t id, double time, int type = int(SensorType::Radar),
              double range = 100) {
    Detection v{};
    v.target_id = id;
    v.timestamp = time;
    v.range = range;
    v.signal_strength = 1;
    v.sensor_type = type;
    return v;
}
struct Model final : ISensorModel {
    std::function<void(flecs::world, flecs::entity, const Sensor &, ContactList &, double)> on_scan;
    int calls = 0;
    void scan(flecs::world world, flecs::entity owner, const Transform &, const Sensor &sensor,
              ContactList &out, double time) override {
        ++calls;
        if (on_scan)
            on_scan(world, owner, sensor, out, time);
        else
            out.contacts.push_back(hit(owner.id(), time, sensor.type));
    }
};
Sensor instrument(double period = 1, int type = int(SensorType::Radar)) {
    auto s = make_unit_definition_default_sensor();
    s.last_scan_time = -1;
    s.scan_period = period;
    s.track_memory_s = 2;
    s.type = type;
    return s;
}
flecs::entity add_sensor(flecs::world &world, std::uint64_t serial = 1) {
    return world.entity()
        .set<Transform>({})
        .set<ContactList>({{hit(42, 0)}})
        .set<Sensor>(instrument())
        .set<StableEntitySerial>({serial});
}
struct Rig {
    flecs::world world;
    Model model;
    flecs::entity first;
    Rig() {
        runtime::systems::register_default_component_contributions(world);
        register_sensor_system(world);
        world.set<SensorModelRef>({&model});
        first = add_sensor(world);
    }
    void step() { world.progress(0.05f); }
};
void prior(flecs::entity entity, std::uint64_t expected = 42) {
    CHECK(entity.get<Sensor>()->last_scan_time == -1);
    REQUIRE(entity.get<ContactList>()->contacts.size() == 1);
    CHECK(entity.get<ContactList>()->contacts.front().target_id == expected);
}
} // namespace

TEST_SUITE("sensor_publication") {
    TEST_CASE("default sensor recovers in a new episode after a nested LOS fault") {
        sensor_fixture::VisibilityEnvironment env;
        SimulationKernel kernel;
        auto lease = kernel.acquire_world_lease();
        auto &world = lease.world();
        world.set<EnvironmentModelRef>({&env});
        const auto populate = [&] {
            for (int i = 1; i <= 2; ++i) {
                auto owner = add_sensor(world, i).add<SimObject>();
                owner.set<Transform>({0, 0, 5000});
                owner.set<Sensor>(instrument(0, static_cast<int>(SensorType::Visual)));
            }
            world.entity()
                .add<SimObject>()
                .set<StableEntitySerial>({3})
                .set<KeyEntity>({})
                .set<Transform>({0, 100, 5000});
            world.get_mut<StableIdentityState>()->next_serial = 4;
        };
        populate();
        env.on_los = [](int n) {
            if (n == 2) throw std::runtime_error("nested LOS fault");
        };
        CHECK_THROWS_WITH_AS(kernel.step(), "sensor_scan execution failed: nested LOS fault",
                             std::runtime_error);
        CHECK_FALSE(kernel.has_unfinished_native_pipeline());
        CHECK_THROWS_AS((void)kernel.run_exact_stage_direct("SensorSystem"), std::runtime_error);
        env.on_los = {};
        REQUIRE_NOTHROW(kernel.reset(43));
        populate();
        CHECK_NOTHROW(kernel.step());
        CHECK(env.calls == 4);
        CHECK_NOTHROW(sensor_scan::require_quiescent(world));
    }

    TEST_CASE("default Visual, IR and flare returns stay finite at coincident and near ranges") {
        for (bool direct : {false, true}) {
            for (int kind = 0; kind < 3; ++kind) {
                for (double distance : {0.0, 0.25, 100.0}) {
                    CAPTURE(direct);
                    CAPTURE(kind);
                    CAPTURE(distance);
                    SimulationKernel kernel;
                    auto owner =
                        kernel.spawn_unit(Side::Blue, "Aircraft", 0, 0, 5000, 0, 0, 0, 0, 200, 0);
                    auto target = kernel.spawn_unit(Side::Red, "Aircraft", 0, distance, 5000, 0, 0,
                                                    0, 0, 200, 0);
                    REQUIRE(owner.is_alive());
                    REQUIRE(target.is_alive());
                    const auto type = kind == 0 ? SensorType::Visual : SensorType::Infrared;
                    auto sensor = instrument(0, static_cast<int>(type));
                    sensor.fov_deg = 360;
                    sensor.max_range = 100000;
                    sensor.detection_prob = 1;
                    sensor.range_power = 4;
                    sensor.reference_snr_db = 100;
                    sensor.reference_range_m = 1000;
                    sensor.bearing_noise_std = sensor.velocity_noise_std = sensor.range_noise_std =
                        0;
                    sensor.bearing_only = false;
                    owner.remove<MountedSensors>().set<Sensor>(sensor).set<ContactList>({});
                    target.remove<MountedSensors>().remove<Sensor>();
                    if (kind == 2) {
                        // Isolate the flare geometry from the additional EW decoy movement.
                        owner.remove<Velocity>();
                        target.remove<Velocity>().set<Decoy>(
                            {.kind = DecoyKind::Flare, .signature = 75});
                    }
                    if (direct)
                        REQUIRE(kernel.run_exact_stage_direct("SensorSystem"));
                    else
                        CHECK_NOTHROW(kernel.step());
                    const auto &contacts = owner.get<ContactList>()->contacts;
                    REQUIRE(contacts.size() == 1);
                    const auto &d = contacts.front();
                    CHECK(d.target_id == target.id());
                    CHECK(d.range == doctest::Approx(distance));
                    CHECK(std::isfinite(d.signal_strength));
                    const double signature = kind == 0 ? 1 : (kind == 1 ? 50 : 75);
                    CHECK(d.signal_strength ==
                          doctest::Approx(signature / std::max(1.0, distance * distance)));
                    CHECK(owner.get<Sensor>()->last_scan_time >= 0);
                }
            }
        }
    }

    TEST_CASE(
        "all scan callbacks see prior clocks and contacts while arguments carry candidate time") {
        Rig rig;
        const auto second = add_sensor(rig.world, 2).add<Alliance>();
        rig.first.set<MountedSensors>({{{instrument(), "mounted"}}});
        rig.model.on_scan = [&](flecs::world, flecs::entity, const Sensor &sensor, ContactList &out,
                                double time) {
            prior(rig.first);
            prior(second);
            CHECK(rig.first.get<MountedSensors>()->mounts.front().sensor.last_scan_time == -1);
            CHECK(sensor.last_scan_time == time);
            CHECK_THROWS_AS(sensor_scan::require_quiescent(rig.world), std::logic_error);
            out.contacts.push_back(hit(123, time));
        };
        CHECK_NOTHROW(rig.step());
        CHECK_NOTHROW(sensor_scan::require_quiescent(rig.world));
        CHECK(rig.model.calls == 3);
        CHECK(rig.first.get<Sensor>()->last_scan_time > 0);
        CHECK(second.get<Sensor>()->last_scan_time == rig.first.get<Sensor>()->last_scan_time);
        CHECK(rig.first.get<ContactList>()->contacts.size() == 2);
        CHECK(rig.first.get<MountedSensors>()->mounts.front().sensor.last_scan_time > 0);
    }

    TEST_CASE(
        "late scan faults retain all clocks contacts and explicit nontransactional model effects") {
        for (int mode = 0; mode < 3; ++mode) {
            CAPTURE(mode);
            Rig rig;
            const auto second = add_sensor(rig.world, 2).add<Alliance>();
            rig.first.set<RWR>({});
            rig.model.on_scan = [&](flecs::world, flecs::entity, const Sensor &, ContactList &out,
                                    double time) {
                rig.first.get_mut<RWR>()->detected_radar_ids.push_back(999);
                out.contacts.push_back(hit(123, time));
                if (rig.model.calls != 2) return;
                if (mode == 0) throw std::runtime_error("late scan fault");
                if (mode == 1) throw std::bad_alloc();
                throw 7;
            };
            CHECK_NOTHROW(rig.step());
            CHECK_THROWS_AS(sensor_scan::require_quiescent(rig.world), std::runtime_error);
            prior(rig.first);
            prior(second);
            CHECK(rig.first.get<RWR>()->detected_radar_ids.size() == 2);
            CHECK_FALSE(rig.world.is_readonly());
            CHECK_FALSE(rig.world.is_deferred());
            rig.model.on_scan = {};
            CHECK_NOTHROW(rig.step());
            CHECK(rig.model.calls == 2);
            prior(rig.first);
        }
    }

    TEST_CASE("cadence memory merge precedence and missing model keep established semantics") {
        Rig rig;
        rig.first.set<Sensor>(instrument(0.15, int(SensorType::ESM)));
        rig.first.set<MountedSensors>({{{instrument(0.15), "radar"}}});
        rig.model.on_scan = [&](flecs::world, flecs::entity, const Sensor &sensor, ContactList &out,
                                double time) {
            out.contacts.push_back(
                hit(123, time, sensor.type, sensor.type == int(SensorType::Radar) ? 100 : 0));
        };
        rig.step();
        REQUIRE(rig.first.get<ContactList>()->contacts.size() == 2);
        CHECK(rig.first.get<ContactList>()->contacts.front().sensor_type == int(SensorType::Radar));
        CHECK(rig.first.get<ContactList>()->contacts.front().range == 100);
        rig.step();
        CHECK(rig.model.calls == 2);
        CHECK(rig.first.get<Sensor>()->last_scan_time == doctest::Approx(0.05));
        rig.step();
        CHECK(rig.model.calls == 2);
        rig.step();
        CHECK(rig.model.calls == 4);
        Rig expiry;
        expiry.first.get_mut<Sensor>()->last_scan_time = 0;
        expiry.first.get_mut<Sensor>()->scan_period = 10;
        expiry.first.get_mut<Sensor>()->track_memory_s = 0.01;
        expiry.step();
        CHECK(expiry.model.calls == 0);
        CHECK(expiry.first.get<ContactList>()->contacts.empty());
        Rig missing;
        missing.world.set<SensorModelRef>({nullptr});
        CHECK_NOTHROW(missing.step());
        CHECK_NOTHROW(sensor_scan::require_quiescent(missing.world));
        prior(missing.first);
    }

    TEST_CASE("nonfinite cadence config history or model output never partially publishes") {
        const auto nan = std::numeric_limits<double>::quiet_NaN();
        for (int mode = 0; mode < 5; ++mode) {
            CAPTURE(mode);
            Rig rig;
            const auto second = add_sensor(rig.world, 2).add<Alliance>();
            if (mode == 0) second.get_mut<Sensor>()->scan_period = nan;
            if (mode == 1) second.get_mut<Sensor>()->max_range = nan;
            if (mode == 2) second.get_mut<Sensor>()->track_memory_s = nan;
            if (mode == 3) second.get_mut<ContactList>()->contacts.front().timestamp = nan;
            if (mode == 4)
                rig.model.on_scan = [&](flecs::world, flecs::entity, const Sensor &,
                                        ContactList &out, double time) {
                    out.contacts.push_back(hit(123, time));
                    if (rig.model.calls == 2) out.contacts.front().bearing = nan;
                };
            CHECK_NOTHROW(rig.step());
            CHECK_THROWS_AS(sensor_scan::require_quiescent(rig.world), std::runtime_error);
            prior(rig.first);
            CHECK(second.get<Sensor>()->last_scan_time == -1);
            REQUIRE(second.get<ContactList>()->contacts.size() == 1);
            CHECK(second.get<ContactList>()->contacts.front().target_id == 42);
        }
    }

    TEST_CASE(
        "callback changes to local inputs clocks contacts or provider reject stale publication") {
        for (int mode = 0; mode < 6; ++mode) {
            CAPTURE(mode);
            Rig rig;
            Model replacement;
            const auto second = add_sensor(rig.world, 2).add<Alliance>();
            rig.first.set<MountedSensors>({{{instrument(), "retained"}}});
            rig.model.on_scan = [&](flecs::world, flecs::entity, const Sensor &, ContactList &out,
                                    double time) {
                out.contacts.push_back(hit(123, time));
                if (rig.model.calls != 3) return;
                if (mode == 0) rig.first.get_mut<Transform>()->x = 42;
                if (mode == 1) rig.first.get_mut<Sensor>()->max_range = 1;
                if (mode == 2) rig.first.get_mut<Sensor>()->last_scan_time = 42;
                if (mode == 3) rig.first.get_mut<ContactList>()->contacts.front().target_id = 999;
                if (mode == 4)
                    rig.first.get_mut<MountedSensors>()->mounts.front().label = "changed";
                if (mode == 5) rig.world.set<SensorModelRef>({&replacement});
            };
            CHECK_NOTHROW(rig.step());
            CHECK_THROWS_AS(sensor_scan::require_quiescent(rig.world), std::runtime_error);
            prior(second);
            if (mode != 2)
                CHECK(rig.first.get<Sensor>()->last_scan_time == -1);
            else
                CHECK(rig.first.get<Sensor>()->last_scan_time == 42);
            if (mode != 3)
                CHECK(rig.first.get<ContactList>()->contacts.front().target_id == 42);
            else
                CHECK(rig.first.get<ContactList>()->contacts.front().target_id == 999);
        }
    }

    TEST_CASE(
        "native progress direct and diagnostic trace retain transfer retry and reset fences") {
        for (int mode = 0; mode < 3; ++mode) {
            CAPTURE(mode);
            SimulationKernel kernel;
            Model model;
            auto lease = kernel.acquire_world_lease();
            auto &world = lease.world();
            world.set<SensorModelRef>({&model});
            const auto first = add_sensor(world).add<SimObject>();
            first.set<ContactList>({{hit(first.id(), 0)}});
            add_sensor(world, 2).add<SimObject>().add<Alliance>().set<ContactList>({});
            world.get_mut<StableIdentityState>()->next_serial = 3;
            const auto before = runtime::contracts::serialize_native_world_state(kernel);
            model.on_scan = [&](flecs::world, flecs::entity, const Sensor &, ContactList &,
                                double) {
                CHECK_THROWS_AS(kernel.reset(42), std::exception);
                CHECK_THROWS_AS((void)runtime::contracts::serialize_native_world_state(kernel),
                                std::logic_error);
                if (model.calls == 2) throw std::runtime_error("native scan failure");
            };
            if (mode == 0) CHECK_THROWS_AS(kernel.step(), std::runtime_error);
            if (mode == 1)
                CHECK_THROWS_AS((void)kernel.run_exact_stage_direct("SensorSystem"),
                                std::runtime_error);
            if (mode == 2) {
                kernel.begin_exact_stage_trace_frame();
                // SensorSystem remains outside manual exact-trace admission.
                CHECK_FALSE(kernel.run_exact_stage_trace_stage("SensorSystem"));
                ecs_run(world.c_ptr(), world.lookup("SensorSystem").id(), 0.05f, nullptr);
                CHECK_THROWS_AS((void)kernel.run_exact_stage_trace_stage("ComputeForces"),
                                std::runtime_error);
                kernel.end_exact_stage_trace_frame();
            }
            prior(first, first.id());
            CHECK_FALSE(kernel.has_unfinished_native_pipeline());
            const auto clock = ecs_get_world_info(world.c_ptr())->world_time_total;
            model.on_scan = {};
            // Fail after owner preflight but before old entities are retired.
            SimulationKernelCompositionTestAccess::fail_next_reset_allocation(kernel);
            CHECK_THROWS_AS(kernel.reset(43), std::bad_alloc);
            REQUIRE(first.is_alive());
            CHECK_THROWS_AS(sensor_scan::require_quiescent(world), std::runtime_error);
            CHECK_THROWS_AS(kernel.step(), std::runtime_error);
            CHECK(ecs_get_world_info(world.c_ptr())->world_time_total == clock);
            CHECK_THROWS_AS((void)runtime::contracts::serialize_native_world_state(kernel),
                            std::runtime_error);
            CHECK_THROWS_AS((void)runtime::contracts::restore_native_world_state(
                                kernel, {before.begin(), before.end()}),
                            std::runtime_error);
            CHECK_THROWS_AS((void)kernel.run_exact_stage_direct("SensorSystem"),
                            std::runtime_error);
            CHECK_NOTHROW(kernel.reset(42));
            CHECK_FALSE(first.is_alive());
            CHECK_NOTHROW(kernel.step());
        }
    }

    TEST_CASE("independent native receiver retains scan cadence memory and future contact values") {
        SimulationKernel parent, child;
        parent.set_time_step(0.05);
        child.set_time_step(0.05);
        Model pmodel, cmodel;
        {
            auto lease = parent.acquire_world_lease();
            lease.world().set<SensorModelRef>({&pmodel});
            auto body = add_sensor(lease.world()).set_name("RetainedSensor").add<SimObject>();
            body.set<ContactList>({{hit(body.id(), 0)}});
            body.get_mut<Sensor>()->scan_period = 0.15;
            lease.world().get_mut<StableIdentityState>()->next_serial = 2;
        }
        parent.step();
        const auto state = runtime::contracts::serialize_native_world_state(parent);
        REQUIRE(
            runtime::contracts::restore_native_world_state(child, {state.begin(), state.end()}));
        const auto clock = runtime::contracts::serialize_native_clock_state(parent, 1, 1);
        REQUIRE(
            runtime::contracts::restore_native_clock_state(child, {clock.begin(), clock.end()}));
        {
            auto lease = child.acquire_world_lease();
            lease.world().set<SensorModelRef>({&cmodel});
        }
        for (int n = 0; n < 8; ++n) {
            const auto before = runtime::contracts::serialize_native_world_state(parent);
            child.step();
            CHECK(runtime::contracts::serialize_native_world_state(parent) == before);
            parent.step();
            CHECK(runtime::contracts::serialize_native_world_state(parent) ==
                  runtime::contracts::serialize_native_world_state(child));
        }
        CHECK(pmodel.calls ==
              cmodel.calls +
                  1); // Source had one pre-capture scan; no model/history pointer transferred.
    }

    TEST_CASE("facade scan fault quarantines without host recreation and resets independently") {
        RuntimeFacade facade(2);
        Model model;
        auto &runtime =
            runtime::facade::testing::RuntimeFacadeTestAccess::world_batch_runtime(facade);
        {
            auto lease = runtime.world_raw_quarantine(0).acquire_world_lease();
            lease.world().set<SensorModelRef>({&model});
            add_sensor(lease.world()).add<SimObject>();
            lease.world().get_mut<StableIdentityState>()->next_serial = 2;
        }
        model.on_scan = [](flecs::world, flecs::entity, const Sensor &, ContactList &, double) {
            throw std::runtime_error("batch scan fault");
        };
        CHECK_THROWS_AS(facade.step_batch(), std::runtime_error);
        CHECK_FALSE(runtime.batch_healthy());
        CHECK_FALSE(runtime.batch_requires_host_recreate());
        CHECK(runtime.world_healthy(1));
        model.on_scan = {};
        facade.reset_batch(BatchResetRequest{{42, 43}});
        CHECK(runtime.batch_healthy());
        CHECK_NOTHROW(facade.step_batch());
    }
}
