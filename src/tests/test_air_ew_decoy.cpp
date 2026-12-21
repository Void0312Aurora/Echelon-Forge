// Native Air EW decoy tests: typed chaff/flare expendables, the IR signature
// they present, and seeker seduction inside the missile guidance contact loop.
// Missiles are launched through the maintained weapon-release service with a
// global tuning overlay, so the decoy-discrimination fields travel the same
// tuning -> resolved tuning -> Missile path weapon data uses.

#include "core/engine/simulation_kernel.h"
#include "core/engine/simulation_kernel_missile_tuning.h"

#include "components/basic/common.h"
#include "components/basic/stable_identity.h"
#include "components/combat/common/weapon_common.h"
#include "components/combat/health.h"
#include "components/combat/scoring.h"
#include "components/command/legacy_command_bridge.h"
#include "components/command/pilot_action.h"
#include "components/systems/ew.h"
#include "components/systems/rcs_aspect.h"
#include "components/systems/sensor.h"
#include "components/domains/naval/combat/weapon_naval.h"
#include "core/interfaces/sensor_model.h"
#include "core/interfaces/stable_entity_identity.h"

#include <doctest/doctest.h>
#include <flecs.h>

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <limits>
#include <string>
#include <vector>

namespace {

constexpr double kNaN = std::numeric_limits<double>::quiet_NaN();
constexpr double kAltitudeM = 3000.0;
constexpr double kTargetNorthM = 5000.0;

struct Engagement {
    std::uint64_t shooter = 0;
    std::uint64_t target = 0;
    std::uint64_t missile = 0;
};

Detection seen(std::uint64_t id, double range_m, double bearing_deg, double signal) {
    Detection det{};
    det.target_id = id;
    det.range = range_m;
    det.bearing = bearing_deg;
    det.signal_strength = signal;
    det.local_sensor_hit = true;
    return det;
}

// Blue shooter at the origin facing north, Red target 5 km north facing south.
// The missile is launched with the given seeker type and decoy discrimination
// (NaN = not authored).
Engagement launch(SimulationKernel &kernel, unsigned seed, SensorType seeker, double rejection,
                  double resolution_cell_m) {
    kernel.reset(seed);
    MissileTuning tuning{};
    tuning.seeker_type = static_cast<int>(seeker);
    tuning.seeker_fov_deg = 90.0;
    tuning.seeker_decoy_rejection = rejection;
    tuning.seeker_resolution_cell_m = resolution_cell_m;
    kernel.set_missile_tuning(tuning);

    auto shooter = kernel.spawn_unit(Side::Blue, "Aircraft", 0.0, 0.0, kAltitudeM, 0.0, 0.0, 0.0,
                                     0.0, 200.0, 0.0);
    auto target = kernel.spawn_unit(Side::Red, "Aircraft", 0.0, kTargetNorthM, kAltitudeM, 180.0,
                                    0.0, 0.0, 0.0, -200.0, 0.0);
    REQUIRE(shooter.is_valid());
    REQUIRE(target.is_valid());
    {
        auto lease = kernel.acquire_world_lease();
        auto shooter_e = lease.world().entity(shooter.id());
        shooter_e.set<ContactList>({{seen(target.id(), kTargetNorthM, 0.0, 1.0)}});
        shooter_e.set<Ammo>({4, 4});
    }
    auto missile = kernel.fire_missile(shooter.id(), target.id());
    REQUIRE(missile.is_valid());
    return {shooter.id(), target.id(), missile.id()};
}

// A released expendable parked `north_offset_m` north of the target.
std::uint64_t place_decoy(SimulationKernel &kernel, DecoyKind kind, std::uint64_t owner_id,
                          double north_offset_m, double signature = 500.0) {
    auto lease = kernel.acquire_world_lease();
    flecs::world &world = lease.world();
    auto decoy =
        world.entity()
            .set<Transform>({0.0, kTargetNorthM + north_offset_m, kAltitudeM, 0.0, 0.0, 0.0})
            .set<Decoy>({kind, owner_id, 0.0, signature});
    stamp_stable_serial(decoy);
    return decoy.id();
}

void set_missile_contacts(SimulationKernel &kernel, std::uint64_t missile_id,
                          std::vector<Detection> contacts) {
    auto lease = kernel.acquire_world_lease();
    lease.world().entity(missile_id).set<ContactList>({std::move(contacts)});
}

Missile missile_state(SimulationKernel &kernel, std::uint64_t missile_id) {
    auto lease = kernel.acquire_world_lease();
    const Missile *missile = lease.world().entity(missile_id).get<Missile>();
    REQUIRE(missile != nullptr);
    return *missile;
}

bool guide(SimulationKernel &kernel) {
    return kernel.run_exact_stage_direct("MissileGuidance");
}

// One draw with an even signal split (p = 0.5): reports whether the flare
// captured an IR seeker with zero rejection.
bool even_split_capture(SimulationKernel &kernel, unsigned seed) {
    const Engagement e = launch(kernel, seed, SensorType::Infrared, 0.0, 150.0);
    const std::uint64_t flare = place_decoy(kernel, DecoyKind::Flare, e.target, 50.0);
    set_missile_contacts(kernel, e.missile,
                         {seen(e.target, 4800.0, 0.0, 1.0), seen(flare, 4850.0, 0.0, 1.0)});
    REQUIRE(guide(kernel));
    const Missile missile = missile_state(kernel, e.missile);
    REQUIRE(missile.evaluated_decoy_serials.size() == 1);
    return missile.target_id == flare;
}

bool lowest_serial_capture_wins(SimulationKernel &kernel, bool reverse_contacts) {
    const Engagement e = launch(kernel, 92, SensorType::Infrared, 0.0, 150.0);
    const std::uint64_t first = place_decoy(kernel, DecoyKind::Flare, e.target, 50.0);
    const std::uint64_t second = place_decoy(kernel, DecoyKind::Flare, e.target, -40.0);
    const Detection first_contact = seen(first, 4850.0, 0.0, 1.0);
    const Detection second_contact = seen(second, 4960.0, 0.0, 1.0);
    if (reverse_contacts) {
        set_missile_contacts(kernel, e.missile, {second_contact, first_contact});
    } else {
        set_missile_contacts(kernel, e.missile, {first_contact, second_contact});
    }
    REQUIRE(guide(kernel));
    const Missile missile = missile_state(kernel, e.missile);
    REQUIRE(missile.evaluated_decoy_serials.size() == 1);
    return missile.target_id == first;
}

bool radar_sees_jammer_target(const Jammer &jammer, double target_heading_deg) {
    SimulationKernel kernel;
    kernel.reset(180);
    auto owner = kernel.spawn_unit(Side::Blue, "Aircraft", 0.0, 0.0, kAltitudeM, 0.0, 0.0, 0.0, 0.0,
                                   0.0, 0.0);
    REQUIRE(owner.is_valid());

    auto lease = kernel.acquire_world_lease();
    flecs::world &world = lease.world();
    auto target = world.entity()
                      .set<Transform>({0.0, 30000.0, kAltitudeM, target_heading_deg, 0.0, 0.0})
                      .set<Velocity>({0.0, 0.0, 0.0})
                      .set<KeyEntity>({UnitType::Aircraft})
                      .set<Alliance>({Side::Red})
                      .set<RCSProfile>({5.0, 5.0, 5.0})
                      .set<Jammer>(jammer);
    REQUIRE(target.is_valid());
    stamp_stable_serial(target);

    Sensor radar{};
    radar.type = static_cast<int>(SensorType::Radar);
    radar.max_range = 100000.0;
    radar.fov_deg = 360.0;
    radar.detection_prob = 1.0;
    radar.range_power = 50.0;
    radar.reference_snr_db = 100.0;
    radar.reference_range_m = 100000.0;
    radar.reference_rcs_m2 = 5.0;
    radar.pfa = 1.0e-6;

    ContactList contacts;
    auto model = make_default_sensor_model();
    const Transform owner_transform = *world.entity(owner.id()).get<Transform>();
    model->scan(world, world.entity(owner.id()), owner_transform, radar, contacts, 0.0);
    return std::find_if(contacts.contacts.begin(), contacts.contacts.end(),
                        [&](const Detection &det) { return det.target_id == target.id(); }) !=
           contacts.contacts.end();
}

EmitterDetection esm_detection_for_classifier(bool classify_emitters) {
    SimulationKernel kernel;
    kernel.reset(181);
    auto owner = kernel.spawn_unit(Side::Blue, "Aircraft", 0.0, 0.0, kAltitudeM, 0.0, 0.0, 0.0, 0.0,
                                   0.0, 0.0);
    REQUIRE(owner.is_valid());

    auto lease = kernel.acquire_world_lease();
    flecs::world &world = lease.world();
    world.entity(owner.id()).set<ESMReceiver>({-85.0, 100000.0, classify_emitters, {}});

    Sensor emitter_radar{};
    emitter_radar.type = static_cast<int>(SensorType::Radar);
    emitter_radar.max_range = 100000.0;
    emitter_radar.reference_range_m = 100000.0;
    emitter_radar.reference_rcs_m2 = 5.0;
    emitter_radar.antenna_height_m = 25.0;
    auto emitter = world.entity()
                       .set<Transform>({0.0, 30000.0, kAltitudeM, 180.0, 0.0, 0.0})
                       .set<Velocity>({0.0, 0.0, 0.0})
                       .set<KeyEntity>({UnitType::Aircraft})
                       .set<Alliance>({Side::Red})
                       .set<Sensor>(emitter_radar)
                       .set<Missile>(Missile{});
    REQUIRE(emitter.is_valid());
    stamp_stable_serial(emitter);

    Sensor esm_sensor{};
    esm_sensor.type = static_cast<int>(SensorType::ESM);
    esm_sensor.max_range = 100000.0;
    esm_sensor.fov_deg = 360.0;
    esm_sensor.detection_prob = 1.0;
    esm_sensor.range_power = 50.0;
    esm_sensor.reference_snr_db = 100.0;
    esm_sensor.reference_range_m = 100000.0;
    esm_sensor.reference_rcs_m2 = 5.0;
    esm_sensor.pfa = 1.0e-6;

    ContactList contacts;
    auto model = make_default_sensor_model();
    const Transform owner_transform = *world.entity(owner.id()).get<Transform>();
    model->scan(world, world.entity(owner.id()), owner_transform, esm_sensor, contacts, 0.0);
    REQUIRE(contacts.contacts.size() == 1);
    const ESMReceiver *receiver = world.entity(owner.id()).get<ESMReceiver>();
    REQUIRE(receiver != nullptr);
    REQUIRE(receiver->detections.size() == 1);
    return receiver->detections.front();
}

} // namespace

TEST_SUITE("air_ew_decoy") {
    TEST_CASE("naval VLS radar seeker admits target-owned chaff without damaging the decoy") {
        struct Result {
            std::uint64_t launcher = 0;
            std::uint64_t target = 0;
            std::uint64_t missile = 0;
            std::uint64_t decoy = 0;
            std::uint64_t selected_target = 0;
            std::size_t evaluated_decoys = 0;
            bool decoy_alive_after_fuze = false;
            double decoy_hp_after_fuze = 0.0;
            bool missile_active_after_fuze = false;
        };

        auto run = [](unsigned seed) {
            SimulationKernel kernel;
            kernel.reset(seed);
            REQUIRE(kernel.load_database("examples/config/database"));

            MissileTuning tuning{};
            tuning.seeker_type = static_cast<int>(SensorType::Radar);
            tuning.seeker_fov_deg = 120.0;
            tuning.seeker_decoy_rejection = 0.0;
            tuning.seeker_resolution_cell_m = 150.0;
            // The naval VLS path carries a one-second boost/guidance delay; set
            // it to zero so this focused evidence slice can run the seeker stage
            // immediately after launch without a full flight integration.
            tuning.guidance_delay_s = 0.0;
            kernel.set_missile_tuning(tuning);

            auto launcher = kernel.spawn_unit(Side::Blue, "DDG-51_Flight_I_USS_Arleigh_Burke", 0.0,
                                              0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0);
            auto target = kernel.spawn_unit(Side::Red, "F-16C_Block50", 0.0, kTargetNorthM,
                                            kAltitudeM, 180.0, 0.0, 0.0, 0.0, -200.0, 0.0);
            REQUIRE(launcher.is_valid());
            REQUIRE(target.is_valid());
            {
                auto lease = kernel.acquire_world_lease();
                auto &world = lease.world();
                NavalWeaponMountDefinition mount{};
                mount.mount_id = "test_vls_sam";
                mount.weapon_type = NavalWeaponType::VlsSam;
                mount.ready_count = 1;
                mount.max_ready_count = 1;
                mount.ammo_per_shot = 1;
                mount.cooldown_s = 0.0;
                mount.engagement_range_m = 60000.0;
                mount.projectile_speed_mps = 900.0;
                mount.hit_probability = 1.0;
                mount.damage_per_hit = 180.0;
                mount.consumes_ready_count = true;
                mount.target_domain = "air";
                world.entity(launcher.id()).set<NavalWeaponSystem>({{mount}});
            }

            Detection target_contact = seen(target.id(), kTargetNorthM, 0.0, 1.0);
            target_contact.sensor_type = static_cast<int>(SensorType::Radar);
            target_contact.elevation = 45.0;
            target_contact.closing_speed = 200.0;
            {
                auto lease = kernel.acquire_world_lease();
                lease.world().entity(launcher.id()).set<ContactList>({{target_contact}});
            }

            auto missile = kernel.fire_missile(launcher.id(), target.id());
            REQUIRE(missile.is_valid());
            const auto events = kernel.export_recent_engagement_events();
            REQUIRE_FALSE(events.launch_events.empty());
            const auto &launch_event = events.launch_events.back();
            REQUIRE(launch_event.accepted);
            CHECK(std::string(launch_event.selected_launcher) == "test_vls_sam");
            CHECK(std::string(launch_event.selected_munition) == "naval:vls_sam");
            REQUIRE(launch_event.has_spawned_munition);
            CHECK(launch_event.spawned_munition.entity_id == missile.id());

            std::uint64_t decoy_id = 0;
            {
                auto lease = kernel.acquire_world_lease();
                auto decoy =
                    lease.world()
                        .entity()
                        .set<Transform>({0.0, kTargetNorthM + 50.0, kAltitudeM, 0.0, 0.0, 0.0})
                        .set<Decoy>({DecoyKind::Chaff, target.id(), 0.0, 50.0})
                        .set<Health>({100.0, 100.0});
                stamp_stable_serial(decoy);
                REQUIRE(decoy.is_valid());
                decoy_id = decoy.id();
                REQUIRE(lease.world().entity(decoy_id).has<Decoy>());
                REQUIRE(lease.world().entity(decoy_id).has<StableEntitySerial>());
                REQUIRE(lease.world().entity(decoy_id).get<Decoy>()->owner_id == target.id());

                Detection decoy_contact = seen(decoy_id, kTargetNorthM + 50.0, 0.0, 1.0);
                decoy_contact.sensor_type = static_cast<int>(SensorType::Radar);
                decoy_contact.elevation = 45.0;
                decoy_contact.closing_speed = 200.0;
                decoy_contact.local_sensor_hit = true;
                lease.world().entity(missile.id()).set<ContactList>({{decoy_contact}});
                INFO("VLS decoy id="
                     << decoy_id << " kind="
                     << static_cast<int>(lease.world().entity(decoy_id).get<Decoy>()->kind)
                     << " serial="
                     << lease.world().entity(decoy_id).get<StableEntitySerial>()->value);
            }
            REQUIRE(kernel.run_exact_stage_direct("MissileGuidance"));
            REQUIRE(kernel.run_exact_stage_direct("MissileGuidance"));

            const Missile missile_after_guidance = missile_state(kernel, missile.id());
            INFO("VLS decoy fields rejection="
                 << missile_after_guidance.seeker_decoy_rejection
                 << " cell=" << missile_after_guidance.seeker_resolution_cell_m
                 << " target=" << missile_after_guidance.target_id << " decoy=" << decoy_id);
            CHECK(missile_after_guidance.target_id == decoy_id);
            CHECK(missile_after_guidance.evaluated_decoy_serials.size() == 1);

            {
                auto lease = kernel.acquire_world_lease();
                Transform *missile_transform =
                    lease.world().entity(missile.id()).get_mut<Transform>();
                const Transform *decoy_transform = lease.world().entity(decoy_id).get<Transform>();
                REQUIRE(missile_transform != nullptr);
                REQUIRE(decoy_transform != nullptr);
                missile_transform->x = decoy_transform->x;
                missile_transform->y = decoy_transform->y;
                missile_transform->z = decoy_transform->z;
            }
            REQUIRE(kernel.run_exact_stage_direct("ProximityFuze"));
            REQUIRE(kernel.run_exact_stage_direct("ProximityFuze"));
            REQUIRE(kernel.run_exact_stage_direct("ProximityFuze"));

            Result result{};
            result.launcher = launcher.id();
            result.target = target.id();
            result.missile = missile.id();
            result.decoy = decoy_id;
            const Missile final_missile = missile_state(kernel, missile.id());
            result.selected_target = final_missile.target_id;
            result.evaluated_decoys = final_missile.evaluated_decoy_serials.size();
            result.missile_active_after_fuze = final_missile.active;
            {
                auto lease = kernel.acquire_world_lease();
                const auto decoy_entity = lease.world().entity(decoy_id);
                result.decoy_alive_after_fuze = decoy_entity.is_alive();
                REQUIRE(result.decoy_alive_after_fuze);
                const Health *decoy_health = decoy_entity.get<Health>();
                REQUIRE(decoy_health != nullptr);
                result.decoy_hp_after_fuze = decoy_health->current_hp;
            }
            return result;
        };

        const Result first = run(20261238);
        const Result second = run(20261238);
        CHECK(first.selected_target == first.decoy);
        CHECK(first.evaluated_decoys == 1);
        CHECK(first.decoy_alive_after_fuze);
        CHECK(first.decoy_hp_after_fuze == doctest::Approx(100.0));
        CHECK(first.missile_active_after_fuze);
        CHECK(first.selected_target == second.selected_target);
        CHECK(first.evaluated_decoys == second.evaluated_decoys);
        CHECK(first.decoy_alive_after_fuze == second.decoy_alive_after_fuze);
        CHECK(first.decoy_hp_after_fuze == second.decoy_hp_after_fuze);
        CHECK(first.missile_active_after_fuze == second.missile_active_after_fuze);
    }

    TEST_CASE("decoy discrimination reaches the missile through the tuning path") {
        SimulationKernel kernel;
        const Engagement authored = launch(kernel, 21, SensorType::Infrared, 0.4, 150.0);
        Missile missile = missile_state(kernel, authored.missile);
        CHECK(missile.seeker_decoy_rejection == doctest::Approx(0.4));
        CHECK(missile.seeker_resolution_cell_m == doctest::Approx(150.0));

        const Engagement unauthored = launch(kernel, 22, SensorType::Infrared, kNaN, kNaN);
        missile = missile_state(kernel, unauthored.missile);
        CHECK(missile.seeker_decoy_rejection == doctest::Approx(1.0));
        CHECK(missile.seeker_resolution_cell_m == doctest::Approx(0.0));
    }

    TEST_CASE("decoy capture is stable when the contact list order changes") {
        SimulationKernel kernel;
        CHECK(lowest_serial_capture_wins(kernel, false));
        CHECK(lowest_serial_capture_wins(kernel, true));
    }

    TEST_CASE("a flare in the target's cell captures an IR seeker with zero rejection") {
        SimulationKernel kernel;
        const Engagement e = launch(kernel, 31, SensorType::Infrared, 0.0, 150.0);
        const std::uint64_t flare = place_decoy(kernel, DecoyKind::Flare, e.target, 50.0);
        // The target itself is not seen this frame, so s_t = 0 and p = 1.
        set_missile_contacts(kernel, e.missile, {seen(flare, 4850.0, 0.0, 1.0)});
        REQUIRE(guide(kernel));
        const Missile missile = missile_state(kernel, e.missile);
        CHECK(missile.target_id == flare);
        CHECK(missile.evaluated_decoy_serials.size() == 1);
    }

    TEST_CASE("perfect rejection, the default, never captures") {
        SimulationKernel kernel;
        const Engagement e = launch(kernel, 32, SensorType::Infrared, kNaN, 150.0);
        const std::uint64_t flare = place_decoy(kernel, DecoyKind::Flare, e.target, 50.0);
        set_missile_contacts(kernel, e.missile, {seen(flare, 4850.0, 0.0, 1.0)});
        REQUIRE(guide(kernel));
        const Missile missile = missile_state(kernel, e.missile);
        CHECK(missile.seeker_decoy_rejection == doctest::Approx(1.0));
        CHECK(missile.target_id == e.target);
        CHECK(missile.evaluated_decoy_serials.empty());
    }

    TEST_CASE("decoy physics must match the seeker") {
        SimulationKernel kernel;
        {
            const Engagement e = launch(kernel, 33, SensorType::Infrared, 0.0, 150.0);
            const std::uint64_t chaff = place_decoy(kernel, DecoyKind::Chaff, e.target, 50.0);
            set_missile_contacts(kernel, e.missile, {seen(chaff, 4850.0, 0.0, 1.0)});
            REQUIRE(guide(kernel));
            CHECK(missile_state(kernel, e.missile).target_id == e.target);
        }
        {
            const Engagement e = launch(kernel, 34, SensorType::Radar, 0.0, 300.0);
            const std::uint64_t flare = place_decoy(kernel, DecoyKind::Flare, e.target, 50.0);
            set_missile_contacts(kernel, e.missile, {seen(flare, 4850.0, 0.0, 1.0)});
            REQUIRE(guide(kernel));
            CHECK(missile_state(kernel, e.missile).target_id == e.target);
        }
        {
            // The matching pairing does capture, so the two checks above are
            // not vacuous.
            const Engagement e = launch(kernel, 35, SensorType::Radar, 0.0, 300.0);
            const std::uint64_t chaff = place_decoy(kernel, DecoyKind::Chaff, e.target, 50.0);
            set_missile_contacts(kernel, e.missile, {seen(chaff, 4850.0, 0.0, 1.0)});
            REQUIRE(guide(kernel));
            CHECK(missile_state(kernel, e.missile).target_id == chaff);
        }
    }

    TEST_CASE("a decoy outside the cell, outside the FOV or released by a non-target is ignored") {
        SimulationKernel kernel;
        {
            const Engagement e = launch(kernel, 41, SensorType::Infrared, 0.0, 150.0);
            const std::uint64_t far = place_decoy(kernel, DecoyKind::Flare, e.target, 400.0);
            set_missile_contacts(kernel, e.missile, {seen(far, 5200.0, 0.0, 1.0)});
            REQUIRE(guide(kernel));
            CHECK(missile_state(kernel, e.missile).target_id == e.target);
        }
        {
            const Engagement e = launch(kernel, 42, SensorType::Infrared, 0.0, 150.0);
            const std::uint64_t flare = place_decoy(kernel, DecoyKind::Flare, e.target, 50.0);
            // Seeker FOV is 90 deg total: a 60 deg bearing is outside it.
            set_missile_contacts(kernel, e.missile, {seen(flare, 4850.0, 60.0, 1.0)});
            REQUIRE(guide(kernel));
            const Missile missile = missile_state(kernel, e.missile);
            CHECK(missile.target_id == e.target);
            CHECK(missile.evaluated_decoy_serials.empty());
        }
        {
            const Engagement e = launch(kernel, 43, SensorType::Infrared, 0.0, 150.0);
            const std::uint64_t foreign = place_decoy(kernel, DecoyKind::Flare, e.shooter, 50.0);
            set_missile_contacts(kernel, e.missile, {seen(foreign, 4850.0, 0.0, 1.0)});
            REQUIRE(guide(kernel));
            const Missile missile = missile_state(kernel, e.missile);
            CHECK(missile.target_id == e.target);
            CHECK(missile.evaluated_decoy_serials.empty());
        }
        {
            // A decoy reported only through a data link is not the seeker's own.
            const Engagement e = launch(kernel, 44, SensorType::Infrared, 0.0, 150.0);
            const std::uint64_t flare = place_decoy(kernel, DecoyKind::Flare, e.target, 50.0);
            Detection linked = seen(flare, 4850.0, 0.0, 1.0);
            linked.local_sensor_hit = false;
            set_missile_contacts(kernel, e.missile, {linked});
            REQUIRE(guide(kernel));
            CHECK(missile_state(kernel, e.missile).target_id == e.target);
        }
        {
            // Zero resolution cell: decoys are never eligible.
            const Engagement e = launch(kernel, 45, SensorType::Infrared, 0.0, 0.0);
            const std::uint64_t flare = place_decoy(kernel, DecoyKind::Flare, e.target, 0.0);
            set_missile_contacts(kernel, e.missile, {seen(flare, 4800.0, 0.0, 1.0)});
            REQUIRE(guide(kernel));
            CHECK(missile_state(kernel, e.missile).target_id == e.target);
        }
    }

    TEST_CASE("the same episode seed gives the same seduction outcome across kernels") {
        std::vector<bool> first;
        std::vector<bool> second;
        for (unsigned seed = 100; seed < 124; ++seed) {
            SimulationKernel a;
            SimulationKernel b;
            first.push_back(even_split_capture(a, seed));
            second.push_back(even_split_capture(b, seed));
        }
        CHECK(first == second);
        // p = 0.5 per seed: the sweep must contain both outcomes.
        CHECK(std::count(first.begin(), first.end(), true) > 0);
        CHECK(std::count(first.begin(), first.end(), false) > 0);
    }

    TEST_CASE("each decoy is drawn at most once per missile") {
        SimulationKernel kernel;
        const Engagement e = launch(kernel, 51, SensorType::Infrared, 0.0, 150.0);
        const std::uint64_t flare = place_decoy(kernel, DecoyKind::Flare, e.target, 50.0);
        // First eligible frame: the target dominates, p = 1e-9.
        set_missile_contacts(kernel, e.missile,
                             {seen(e.target, 4800.0, 0.0, 1.0e9), seen(flare, 4850.0, 0.0, 1.0)});
        REQUIRE(guide(kernel));
        Missile missile = missile_state(kernel, e.missile);
        REQUIRE(missile.target_id == e.target);
        REQUIRE(missile.evaluated_decoy_serials.size() == 1);

        // Later frames would give p = 1 (target unseen), but the flare has
        // already had its draw against this missile.
        set_missile_contacts(kernel, e.missile, {seen(flare, 4850.0, 0.0, 1.0)});
        for (int frame = 0; frame < 5; ++frame) {
            REQUIRE(guide(kernel));
        }
        missile = missile_state(kernel, e.missile);
        CHECK(missile.target_id == e.target);
        CHECK(missile.evaluated_decoy_serials.size() == 1);

        // A second flare is a new decoy and gets its own draw.
        const std::uint64_t second = place_decoy(kernel, DecoyKind::Flare, e.target, -40.0);
        set_missile_contacts(kernel, e.missile, {seen(second, 4760.0, 0.0, 1.0)});
        REQUIRE(guide(kernel));
        missile = missile_state(kernel, e.missile);
        CHECK(missile.target_id == second);
        CHECK(missile.evaluated_decoy_serials.size() == 2);
    }

    TEST_CASE("a seduced missile never damages its decoy or credits a kill") {
        SimulationKernel kernel;
        const Engagement e = launch(kernel, 61, SensorType::Infrared, 0.0, 150.0);
        const std::uint64_t flare = place_decoy(kernel, DecoyKind::Flare, e.target, 50.0);
        set_missile_contacts(kernel, e.missile, {seen(flare, 4850.0, 0.0, 1.0)});
        REQUIRE(guide(kernel));
        REQUIRE(missile_state(kernel, e.missile).target_id == flare);

        Score score_before{};
        {
            auto lease = kernel.acquire_world_lease();
            flecs::world &world = lease.world();
            // Give the decoy hit points so any damage would be visible, and
            // put the missile on top of it.
            world.entity(flare).set<Health>({100.0, 100.0});
            const Transform *decoy_t = world.entity(flare).get<Transform>();
            REQUIRE(decoy_t != nullptr);
            Transform *missile_t = world.entity(e.missile).get_mut<Transform>();
            REQUIRE(missile_t != nullptr);
            missile_t->x = decoy_t->x;
            missile_t->y = decoy_t->y;
            missile_t->z = decoy_t->z;
            const Score *score = world.entity(e.shooter).get<Score>();
            REQUIRE(score != nullptr);
            score_before = *score;
        }
        for (int frame = 0; frame < 3; ++frame) {
            REQUIRE(kernel.run_exact_stage_direct("ProximityFuze"));
        }

        auto lease = kernel.acquire_world_lease();
        flecs::world &world = lease.world();
        REQUIRE(world.entity(flare).is_alive());
        CHECK(world.entity(flare).get<Health>()->current_hp == doctest::Approx(100.0));
        REQUIRE(world.entity(e.missile).is_alive());
        CHECK(world.entity(e.missile).get<Missile>()->active);
        const Score *score = world.entity(e.shooter).get<Score>();
        REQUIRE(score != nullptr);
        CHECK(score->hits_landed == score_before.hits_landed);
        CHECK(score->kills_confirmed == score_before.kills_confirmed);
        CHECK(score->total_reward == doctest::Approx(score_before.total_reward));
    }

    TEST_CASE("dispensers spawn typed decoys with data or historical-default signatures") {
        SimulationKernel kernel;
        kernel.reset(71);
        auto owner = kernel.spawn_unit(Side::Blue, "Aircraft", 0.0, 0.0, kAltitudeM, 0.0, 0.0, 0.0,
                                       0.0, 200.0, 0.0);
        REQUIRE(owner.is_valid());
        {
            auto lease = kernel.acquire_world_lease();
            Countermeasures cms{};
            cms.chaff_count = 2;
            cms.flare_count = 2;
            cms.release_interval = 0.5;
            cms.flare_ir_intensity = 750.0; // authored
            cms.chaff_lifetime_s = 12.0;    // authored; the others take the defaults
            lease.world().entity(owner.id()).set<Countermeasures>(cms);
        }
        PilotAction action{};
        action.active = true;
        action.program_chaff = true;
        action.program_flare = true;
        kernel.set_pilot_action(owner.id(), action);
        REQUIRE(kernel.run_exact_stage_direct("EW_Release_Chaff"));
        REQUIRE(kernel.run_exact_stage_direct("EW_Release_Flare"));

        auto lease = kernel.acquire_world_lease();
        int chaff = 0;
        int flares = 0;
        lease.world().each([&](flecs::entity e, const Decoy &decoy) {
            CHECK(decoy.owner_id == owner.id());
            CHECK(decoy.release_time_s >= 0.0);
            CHECK(e.has<StableEntitySerial>());
            const Lifetime *lifetime = e.get<Lifetime>();
            REQUIRE(lifetime != nullptr);
            if (decoy.kind == DecoyKind::Chaff) {
                ++chaff;
                CHECK(decoy.signature == doctest::Approx(kDefaultChaffRcsM2));
                const RCSProfile *rcs = e.get<RCSProfile>();
                REQUIRE(rcs != nullptr);
                CHECK(rcs->frontal_rcs == doctest::Approx(kDefaultChaffRcsM2));
                CHECK(lifetime->max_age == doctest::Approx(12.0));
            } else {
                ++flares;
                CHECK(decoy.signature == doctest::Approx(750.0));
                CHECK(lifetime->max_age == doctest::Approx(kDefaultFlareLifetimeS));
            }
        });
        CHECK(chaff == 1);
        CHECK(flares == 1);
    }

    TEST_CASE("an IR sensor sees a flare at its intensity and does not see chaff") {
        SimulationKernel kernel;
        kernel.reset(81);
        auto owner = kernel.spawn_unit(Side::Blue, "Aircraft", 0.0, 0.0, kAltitudeM, 0.0, 0.0, 0.0,
                                       0.0, 200.0, 0.0);
        REQUIRE(owner.is_valid());
        auto lease = kernel.acquire_world_lease();
        flecs::world &world = lease.world();
        auto make_decoy = [&](DecoyKind kind, double x, double signature) {
            auto decoy = world.entity()
                             .set<Transform>({x, 2000.0, kAltitudeM, 0.0, 0.0, 0.0})
                             .set<Velocity>({0.0, 0.0, 0.0})
                             .set<Decoy>({kind, 0, 0.0, signature})
                             .set<KeyEntity>({UnitType::Unknown});
            stamp_stable_serial(decoy);
            return decoy;
        };
        const auto flare = make_decoy(DecoyKind::Flare, 0.0, 640.0);
        const auto chaff = make_decoy(DecoyKind::Chaff, 300.0, 50.0);

        Sensor ir{};
        ir.type = static_cast<int>(SensorType::Infrared);
        ir.max_range = 20000.0;
        ir.fov_deg = 120.0;
        ir.detection_prob = 1.0;
        // A steep range power keeps Pd at 1 inside a short range.
        ir.range_power = 50.0;
        ir.reference_snr_db = 40.0;
        ir.reference_range_m = 20000.0;
        ir.reference_rcs_m2 = 5.0;
        ir.pfa = 1.0e-6;

        const Transform owner_t = *world.entity(owner.id()).get<Transform>();
        ContactList contacts;
        auto model = make_default_sensor_model();
        model->scan(world, world.entity(owner.id()), owner_t, ir, contacts, 0.0);

        const auto find = [&](std::uint64_t id) {
            return std::find_if(contacts.contacts.begin(), contacts.contacts.end(),
                                [&](const Detection &det) { return det.target_id == id; });
        };
        const auto flare_det = find(flare.id());
        REQUIRE(flare_det != contacts.contacts.end());
        const double dist_sq = 2000.0 * 2000.0;
        CHECK(flare_det->signal_strength == doctest::Approx(640.0 / dist_sq));
        CHECK(find(chaff.id()) == contacts.contacts.end());
    }

    TEST_CASE("noise jamming is bounded by beam, bandwidth, and technique") {
        const Jammer full_band_beam{true, 1000.0, 2000.0, JammingType::NoiseBarrage, 60.0};
        CHECK_FALSE(radar_sees_jammer_target(full_band_beam, 180.0));
        CHECK(radar_sees_jammer_target(full_band_beam, 0.0));

        const Jammer narrow_band_beam{true, 1000.0, 100.0, JammingType::NoiseBarrage, 60.0};
        CHECK(radar_sees_jammer_target(narrow_band_beam, 180.0));

        const Jammer drfm_beam{true, 1000.0, 2000.0, JammingType::DeceptionDRFM, 60.0};
        CHECK(radar_sees_jammer_target(drfm_beam, 180.0));
    }

    TEST_CASE("ordinary pilot frames preserve an active jammer while v2 can turn it off") {
        Jammer jammer{true, 1000.0, 2000.0, JammingType::NoiseBarrage, 60.0};

        PilotAction ordinary{};
        ordinary.active = true;
        const ResolvedJammerCommand absent = resolve_jammer_command(&ordinary);
        CHECK_FALSE(absent.commanded);
        CHECK(jammer.is_active);

        PilotAction explicit_off{};
        explicit_off.active = true;
        explicit_off.jammer_transmit = false;
        explicit_off.jammer_mode = 0;
        const ResolvedJammerCommand off = resolve_jammer_command(&explicit_off);
        REQUIRE(off.commanded);
        REQUIRE_FALSE(off.transmit);
        CHECK(apply_jammer_command(jammer, off.transmit, off.mode_code, 1.0));
        CHECK_FALSE(jammer.is_active);
    }

    TEST_CASE("ESM classifier gates lock and guidance labels without hiding presence") {
        const EmitterDetection classified = esm_detection_for_classifier(true);
        CHECK(classified.source_id != 0);
        CHECK(classified.signal_strength > 0.0);
        CHECK(classified.is_radar_lock);
        CHECK(classified.is_missile_guidance);

        const EmitterDetection unclassified = esm_detection_for_classifier(false);
        CHECK(unclassified.source_id != 0);
        CHECK(unclassified.signal_strength > 0.0);
        CHECK_FALSE(unclassified.is_radar_lock);
        CHECK_FALSE(unclassified.is_missile_guidance);
    }
}

TEST_CASE("released decoy positions advance exactly once with velocity and lifetime") {
    for (double direction : {-1.0, 1.0}) {
        SimulationKernel kernel;
        kernel.reset(331);
        kernel.set_time_step(0.05);
        auto owner = kernel.spawn_unit(Side::Blue, "Aircraft", 0, 0, 3000, 0, 0, 0, direction * 120,
                                       direction * 200, direction * 8);
        {
            auto lease = kernel.acquire_world_lease();
            Countermeasures cm{};
            cm.chaff_count = cm.flare_count = 1;
            cm.release_interval = 10;
            cm.chaff_lifetime_s = cm.flare_lifetime_s = 0.25;
            lease.world().entity(owner.id()).set<Countermeasures>(cm);
        }
        PilotAction action{};
        action.active = action.program_chaff = action.program_flare = true;
        kernel.set_pilot_action(owner.id(), action);
        kernel.step();
        struct Released {
            ecs_entity_t id;
            Transform position;
            Velocity velocity;
            double age;
            std::uint64_t serial;
        };
        std::vector<Released> released;
        {
            auto lease = kernel.acquire_world_lease();
            lease.world().each([&](flecs::entity e, Decoy &, Transform &p, Velocity &v, Lifetime &l,
                                   StableEntitySerial &s) {
                released.push_back({e.id(), p, v, l.current_age, s.value});
            });
        }
        REQUIRE(released.size() == 2);
        CHECK(released[0].serial != released[1].serial);
        action.program_chaff = action.program_flare = false;
        kernel.set_pilot_action(owner.id(), action);
        for (int step = 1; step <= 3; ++step) {
            kernel.step();
            auto lease = kernel.acquire_world_lease();
            for (const auto &initial : released) {
                auto e = lease.world().entity(initial.id);
                REQUIRE(e.is_alive());
                const auto *p = e.get<Transform>();
                const double elapsed = step * 0.05;
                CAPTURE(direction);
                CAPTURE(step);
                CAPTURE(initial.velocity.vx);
                CAPTURE(p->x);
                CAPTURE(initial.position.x);
                CHECK(p->x == doctest::Approx(initial.position.x + initial.velocity.vx * elapsed));
                CHECK(p->y == doctest::Approx(initial.position.y + initial.velocity.vy * elapsed));
                CHECK(p->z == doctest::Approx(initial.position.z + initial.velocity.vz * elapsed));
                CHECK(e.get<Lifetime>()->current_age == doctest::Approx(initial.age + elapsed));
                CHECK(e.get<StableEntitySerial>()->value == initial.serial);
            }
        }
        for (int step = 0; step < 4; ++step)
            kernel.step();
        auto lease = kernel.acquire_world_lease();
        for (const auto &initial : released)
            CHECK_FALSE(lease.world().entity(initial.id).is_alive());
    }
}

TEST_CASE("smooth aspect and elevation RCS helper anchors cardinal aspects without step jumps") {
    RCSProfile rcs{};
    rcs.frontal_rcs = 1.0;
    rcs.side_rcs = 10.0;
    rcs.rear_rcs = 4.0;
    rcs.dorsal_rcs = 16.0;
    rcs.ventral_rcs = 12.0;

    const Transform target{0.0, 0.0, 5000.0, 0.0, 0.0, 0.0}; // Heading north (+Y)
    const Transform front_obs{0.0, 1000.0, 5000.0, 0.0, 0.0, 0.0};
    const Transform side_obs{1000.0, 0.0, 5000.0, 0.0, 0.0, 0.0};
    const Transform rear_obs{0.0, -1000.0, 5000.0, 0.0, 0.0, 0.0};
    const Transform above_obs{0.0, 0.0, 6000.0, 0.0, 0.0, 0.0};
    const Transform below_obs{0.0, 0.0, 4000.0, 0.0, 0.0, 0.0};

    CHECK(rcs_aspect::compute_aspect_rcs_m2(&rcs, target, front_obs) == doctest::Approx(1.0));
    CHECK(rcs_aspect::compute_aspect_rcs_m2(&rcs, target, side_obs) == doctest::Approx(10.0));
    CHECK(rcs_aspect::compute_aspect_rcs_m2(&rcs, target, rear_obs) == doctest::Approx(4.0));
    CHECK(rcs_aspect::compute_aspect_rcs_m2(&rcs, target, above_obs) == doctest::Approx(16.0));
    CHECK(rcs_aspect::compute_aspect_rcs_m2(&rcs, target, below_obs) == doctest::Approx(12.0));

    // Smooth continuity across legacy 45 deg boundary (no step jump).
    const double r44 = rcs_aspect::compute_aspect_rcs_m2(
        &rcs, target,
        {1000.0 * std::sin(44.0 * 3.141592653589793 / 180.0),
         1000.0 * std::cos(44.0 * 3.141592653589793 / 180.0), 5000.0, 0.0, 0.0, 0.0});
    const double r46 = rcs_aspect::compute_aspect_rcs_m2(
        &rcs, target,
        {1000.0 * std::sin(46.0 * 3.141592653589793 / 180.0),
         1000.0 * std::cos(46.0 * 3.141592653589793 / 180.0), 5000.0, 0.0, 0.0, 0.0});
    CHECK(std::abs(r46 - r44) < 0.5);
    CHECK(r44 > 1.0);
    CHECK(r46 < 10.0);
}

TEST_CASE("configured EW decoy kinematics apply drag wind drift for chaff and drag gravity for "
          "flares") {
    SimulationKernel kernel;
    kernel.reset(332);
    kernel.set_time_step(0.1);
    kernel.set_wind(20.0, 270.0, 0.0); // Wind blowing from west (270 deg) -> +X eastward
    auto owner = kernel.spawn_unit(Side::Blue, "Aircraft", 0, 0, 3000, 0, 0, 0, 0, 200, 0);
    REQUIRE(owner.is_valid());
    {
        auto lease = kernel.acquire_world_lease();
        Countermeasures cm{};
        cm.chaff_count = 1;
        cm.flare_count = 1;
        cm.release_interval = 10.0;
        cm.chaff_lifetime_s = 10.0;
        cm.flare_lifetime_s = 10.0;
        cm.chaff_drag_coeff_per_s = 2.0;
        cm.chaff_wind_coupling = 1.0;
        cm.flare_drag_coeff_per_s = 0.5;
        cm.flare_gravity_mps2 = 9.80665;
        lease.world().entity(owner.id()).set<Countermeasures>(cm);
    }
    PilotAction action{};
    action.active = action.program_chaff = action.program_flare = true;
    kernel.set_pilot_action(owner.id(), action);
    kernel.step();
    action.program_chaff = action.program_flare = false;
    kernel.set_pilot_action(owner.id(), action);

    ecs_entity_t chaff_id = 0;
    ecs_entity_t flare_id = 0;
    double flare_z0 = 0.0;
    double chaff_vy0 = 0.0;
    {
        auto lease = kernel.acquire_world_lease();
        lease.world().each(
            [&](flecs::entity e, const Decoy &d, const Transform &t, const Velocity &v) {
                if (d.kind == DecoyKind::Chaff) {
                    chaff_id = e.id();
                    chaff_vy0 = v.vy;
                } else {
                    flare_id = e.id();
                    flare_z0 = t.z;
                }
            });
    }
    REQUIRE(chaff_id != 0);
    REQUIRE(flare_id != 0);

    for (int i = 0; i < 15; ++i) {
        kernel.step();
    }

    auto lease = kernel.acquire_world_lease();
    const auto *chaff_v = lease.world().entity(chaff_id).get<Velocity>();
    const auto *flare_t = lease.world().entity(flare_id).get<Transform>();
    const auto *flare_v = lease.world().entity(flare_id).get<Velocity>();
    REQUIRE(chaff_v != nullptr);
    REQUIRE(flare_t != nullptr);
    REQUIRE(flare_v != nullptr);
    // Chaff decelerates rapidly along parent heading (+Y) and drifts with wind along +X.
    CHECK(chaff_v->vy < chaff_vy0 * 0.25);
    CHECK(chaff_v->vx > 10.0);
    // Flare drops under gravity and slows horizontally under drag.
    CHECK(flare_t->z < flare_z0 - 5.0);
    CHECK(flare_v->vz < -5.0);
    CHECK(flare_v->vy < 180.0);
}
