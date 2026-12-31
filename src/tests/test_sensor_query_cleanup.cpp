#include <doctest/doctest.h>

#include "components/basic/stable_identity.h"
#include "components/combat/common/weapon_common.h"
#include "components/domains/naval/platform/ship_platform.h"
#include "components/systems/ew.h"
#include "components/systems/rcs_aspect.h"
#include "core/interfaces/sensor_model.h"
#include "systems/systems/sensor_system.h"
#include "tests/sensor_visibility_fixture.h"

#include <new>
#include <stdexcept>

namespace {
Sensor instrument(bool jammer) {
    Sensor s{};
    s.type = static_cast<int>(jammer ? SensorType::Radar : SensorType::Visual);
    s.max_range = 100000;
    s.fov_deg = 360;
    s.last_scan_time = -1;
    s.detection_prob = 1;
    s.range_power = 4;
    s.reference_snr_db = 100;
    s.reference_range_m = 1000;
    return s;
}

void add_emitter(flecs::world &world, bool jammer, int i) {
    auto entity = world.entity()
                      .set<Transform>({0, 100.0 + i, 5000})
                      .set<StableEntitySerial>({static_cast<std::uint64_t>(i + 10)});
    if (jammer) {
        Jammer pod{};
        pod.is_active = true;
        pod.power_watts = 1000;
        pod.type = JammingType::NoiseBarrage;
        pod.escort_cone_half_angle_deg = 30;
        entity.set<Jammer>(pod);
    } else {
        entity.set<KeyEntity>({});
    }
}

void register_inputs(flecs::world &world) {
    world.set<StableIdentityState>({20, 42});
    world.component<Transform>();
    world.component<ContactList>();
    world.component<Sensor>();
    world.component<Alliance>();
    world.component<Velocity>();
    world.component<KeyEntity>();
    world.component<Jammer>();
    world.component<Decoy>();
    world.component<ShipPlatform>();
    world.component<RCSProfile>();
    world.component<MountedSensors>();
}
} // namespace

TEST_SUITE("sensor_publication") {
    TEST_CASE(
        "default sensor drains cached and deferred target and jammer queries before rethrow") {
        for (bool jammer : {false, true}) {
            for (bool deferred : {false, true}) {
                CAPTURE(jammer);
                CAPTURE(deferred);
                auto model = make_default_sensor_model();
                sensor_fixture::VisibilityEnvironment env;
                flecs::world world;
                register_inputs(world);
                world.set<EnvironmentModelRef>({&env});
                auto owner =
                    world.entity().set<Transform>({0, 0, 5000}).set<StableEntitySerial>({1});
                for (int i = 0; i < 3; ++i)
                    add_emitter(world, jammer, i);
                const auto scan = [&] {
                    ContactList contacts;
                    model->scan(world, owner, *owner.get<Transform>(), instrument(jammer), contacts,
                                1);
                };
                if (deferred) world.defer_begin();
                CHECK(world.is_deferred() == deferred);
                env.on_los = [](int call) {
                    if (call == 2) throw std::bad_alloc();
                };
                CHECK_THROWS_AS(scan(), std::bad_alloc);
                CHECK(env.calls == 2); // The drained third row invokes no service.
                env.on_los = {};
                CHECK_NOTHROW(scan());
                CHECK(env.calls == 5);
                if (deferred) world.defer_end();
                CHECK_FALSE(world.is_deferred());
                // A Debug Flecs build verifies cursor balance at world destruction.
            }
        }
    }

    TEST_CASE("late default-model child fault keeps both scan owners intact through retirement") {
        for (bool jammer : {false, true}) {
            CAPTURE(jammer);
            auto model = make_default_sensor_model();
            sensor_fixture::VisibilityEnvironment env;
            flecs::world world;
            register_inputs(world);
            register_sensor_system(world);
            world.set<EnvironmentModelRef>({&env});
            world.set<SensorModelRef>({model.get()});
            add_emitter(world, jammer, 0);
            const auto make_owner = [&](std::uint64_t serial) {
                Detection prior{};
                prior.target_id = 42;
                return world.entity()
                    .set<Transform>({0, 0, 5000})
                    .set<StableEntitySerial>({serial})
                    .set<Sensor>(instrument(jammer))
                    .set<ContactList>({{prior}});
            };
            auto first = make_owner(1), second = make_owner(2);
            env.on_los = [](int call) {
                if (call == 2) throw std::runtime_error("second LOS failed");
            };
            CHECK_NOTHROW(world.progress(0.05f));
            CHECK(env.calls == 2);
            CHECK_THROWS_WITH_AS(sensor_scan::require_quiescent(world),
                                 "sensor_scan execution failed: second LOS failed",
                                 std::runtime_error);
            for (auto owner : {first, second}) {
                CHECK(owner.get<Sensor>()->last_scan_time == -1);
                const auto &prior = owner.get<ContactList>()->contacts;
                REQUIRE(prior.size() == 1);
                CHECK(prior.front().target_id == 42);
            }
            CHECK_FALSE(world.is_readonly());
            CHECK_FALSE(world.is_deferred());
            // Retire the owners and destroy this world with the fault still latched.
            first.destruct();
            second.destruct();
        }
    }
}
