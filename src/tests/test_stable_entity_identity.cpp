// SI-P2-B native seam tests for stable entity identity
// (docs/architecture/work/active/stable_entity_identity/README.md).
//
// Covers the stamping primitive, reset wiring, KeyEntity coverage after spawn/fire/step/reset,
// the E1/E2 factory identity fixes, and the pure draw-seed helper including stream-step
// bit-identity against the pre-existing private copies.

#include "core/engine/simulation_kernel.h"
#include "core/engine/testing/simulation_kernel_composition_test_access.h"
#include "core/engine/process_environment.h"
#include "components/combat/scoring.h"

#include "components/basic/common.h"
#include "components/basic/stable_identity.h"
#include "components/basic/tags.h"
#include "components/combat/common/weapon_common.h"
#include "components/combat/health.h"
#include "components/command/command_link.h"
#include "components/command/pilot_action.h"
#include "components/domains/ground/combat/weapon_ground.h"
#include "components/domains/naval/combat/weapon_naval.h"
#include "components/systems/ew.h"
#include "components/systems/sensor.h"
#include "core/interfaces/stable_entity_identity.h"
#include "core/interfaces/stochastic_draw.h"
#include "systems/system_contribution_registry.h"

#include <doctest/doctest.h>
#include <flecs.h>

#include <algorithm>
#include <array>
#include <cstddef>
#include <csignal>
#include <cstdint>
#include <cstdlib>
#include <limits>
#include <string>
#include <tuple>
#include <utility>
#include <vector>

// Bit-identity references: verbatim copies of the two pre-existing stream steps, so this test
// pins the helper to the exact pre-change sequences. The originals live in private fragments
// (an anonymous-namespace include of default_effects_model.cpp, and damage_system_common.h's
// anonymous namespace) that cannot be linked from a test TU. P3 deletes the originals and
// routes both call sites through the helper; this test then remains the sequence pin.
namespace reference_streams {

// models/weapons/detail/default_effects_geometry_detail.h `splitmix64` (Weyl form).
std::uint64_t geometry_splitmix64(std::uint64_t &state) {
    std::uint64_t z = (state += 0x9e3779b97f4a7c15ULL);
    z = (z ^ (z >> 30)) * 0xbf58476d1ce4e5b9ULL;
    z = (z ^ (z >> 27)) * 0x94d049bb133111ebULL;
    return z ^ (z >> 31);
}

// systems/combat/damage_system_common.h `damage_splitmix64` (feedback form via
// `damage_rand_uniform01`: state = damage_splitmix64(state)).
std::uint64_t damage_splitmix64(std::uint64_t seed) {
    std::uint64_t z = seed + 0x9e3779b97f4a7c15ULL;
    z = (z ^ (z >> 30)) * 0xbf58476d1ce4e5b9ULL;
    z = (z ^ (z >> 27)) * 0x94d049bb133111ebULL;
    return z ^ (z >> 31);
}

} // namespace reference_streams

namespace {

// Raw-world fixture (P1 E5): a world built without a kernel must install the identity state
// explicitly before any stamped path; nothing defaults it.
//
// Components are registered through the admitted registry, in registry order, not one type at
// a time. Flecs caches a component id per C++ type for the whole process (first registration
// wins, and the consistency assert is compiled out in Release). A raw world that registers
// `StableEntitySerial` first would claim the id that a kernel world later expects for
// `Transform`. The kernel then aborts with INCONSISTENT_NAME, but only when this suite runs
// first, which is exactly what `ef_test -ts=...` does. This is the same defect class as the
// DM-G1 94/105 component split.
void install_stable_identity_state(flecs::world &world, std::uint64_t episode_seed) {
    runtime::systems::register_default_component_contributions(world);
    world.set<StableIdentityState>({1, episode_seed});
}

std::vector<flecs::entity> key_entities(flecs::world &world) {
    std::vector<flecs::entity> out;
    world.each([&](flecs::entity e, const KeyEntity &) { out.push_back(e); });
    return out;
}

void require_every_key_entity_stamped(flecs::world &world) {
    std::vector<std::uint64_t> serials;
    for (const auto &e : key_entities(world)) {
        const StableEntitySerial *serial = e.get<StableEntitySerial>();
        INFO("KeyEntity without serial: ", e.id());
        REQUIRE(serial != nullptr);
        serials.push_back(serial->value);
    }
    std::sort(serials.begin(), serials.end());
    CHECK(std::adjacent_find(serials.begin(), serials.end()) == serials.end());
}

std::vector<flecs::entity> station_children(flecs::world & /*world*/, flecs::entity parent) {
    std::vector<flecs::entity> out;
    parent.children([&](flecs::entity child) {
        if (child.has<Munition>()) out.push_back(child);
    });
    return out;
}

std::uint64_t next_serial(flecs::world &world) {
    const StableIdentityState *state = world.get<StableIdentityState>();
    REQUIRE(state != nullptr);
    return state->next_serial;
}

} // namespace

TEST_SUITE("stable_entity_identity") {

    TEST_CASE("public clock boundaries refuse invalid requests before callbacks") {
        SimulationKernel kernel;
        const double original_dt = kernel.get_time_step();
        for (double dt : {0.0, -1.0, std::numeric_limits<double>::quiet_NaN(),
                          std::numeric_limits<double>::infinity(), 1.0e100, 1.0e-100}) {
            CHECK_THROWS_AS(kernel.set_time_step(dt), std::invalid_argument);
        }
        CHECK(kernel.get_time_step() == doctest::Approx(original_dt));
        kernel.step(); // the same worker remains usable after every refusal
        {
            auto lease = kernel.acquire_world_lease();
            lease.world().remove<StableIdentityState>();
        }
        CHECK_THROWS_AS(kernel.step(), std::logic_error);
        kernel.reset(17);
        CHECK_NOTHROW(kernel.step());
    }

    TEST_CASE("draw clock predicate rejects conversion overflow without aborting") {
        CHECK(stochastic_draw::valid_time(0.0));
        CHECK(stochastic_draw::valid_time(1.25));
        CHECK_FALSE(stochastic_draw::valid_time(-1.0));
        CHECK_FALSE(stochastic_draw::valid_time(std::numeric_limits<double>::quiet_NaN()));
        CHECK_FALSE(stochastic_draw::valid_time(std::numeric_limits<double>::infinity()));
        CHECK_FALSE(stochastic_draw::valid_time(std::ldexp(1.0, 64) / 1000.0));
        CHECK(stochastic_draw::quantize_time_ms(stochastic_draw::DrawSite::radar_detection, 1.25) ==
              1250);
    }

    TEST_CASE("process invariant fault probe" * doctest::skip()) {
        const auto fault = process_environment::read("EF_TEST_INVARIANT_FAULT");
        REQUIRE(fault.has_value());
        // The subprocess must observe a real abort, not doctest's signal-to-failure conversion.
        std::signal(SIGABRT, SIG_DFL);
#ifdef _MSC_VER
        _set_abort_behavior(0, _WRITE_ABORT_MSG | _CALL_REPORTFAULT);
#endif
        flecs::world world;
        install_stable_identity_state(world, 17);
        auto entity = world.entity();
        if (*fault == "stamp") {
            stamp_stable_serial(entity);
            stamp_stable_serial(entity); // deliberately restamp an internal entity
        } else if (*fault == "draw") {
            (void)stochastic_draw::draw_seed(world, stochastic_draw::DrawSite::radar_detection, 0.0,
                                             {entity}); // deliberately unstamped
        } else {
            FAIL("unknown invariant probe fault");
        }
        FAIL("internal invariant must terminate the child process");
    }

    TEST_CASE("raw world: serials are 1..N in creation order and re-stamp is refused") {
        flecs::world world;
        install_stable_identity_state(world, 7);
        std::vector<flecs::entity> created;
        for (int index = 0; index < 5; ++index) {
            auto e = world.entity();
            CHECK(stamp_stable_serial(e) == static_cast<std::uint64_t>(index + 1));
            created.push_back(e);
        }
        for (std::size_t index = 0; index < created.size(); ++index) {
            CHECK(created[index].get<StableEntitySerial>()->value == index + 1);
        }
        CHECK(next_serial(world) == 6);

        CHECK(stable_identity::stamp_refusal(created.front()) ==
              stable_identity::StampRefusal::already_stamped);
        CHECK(stable_identity::stamp_refusal(world.entity()) ==
              stable_identity::StampRefusal::none);
        CHECK(stable_identity::stamp_refusal(flecs::entity::null(world.c_ptr())) ==
              stable_identity::StampRefusal::invalid_entity);

        flecs::world bare;
        runtime::systems::register_default_component_contributions(bare);
        CHECK(stable_identity::stamp_refusal(bare.entity()) ==
              stable_identity::StampRefusal::missing_state);
    }

    TEST_CASE("raw world: deferred creation advances the live counter in order (E3)") {
        flecs::world world;
        install_stable_identity_state(world, 1);
        std::vector<std::uint64_t> stamped;
        world.defer_begin();
        for (int index = 0; index < 3; ++index) {
            auto e = world.entity();
            stamped.push_back(stamp_stable_serial(e));
        }
        CHECK(next_serial(world) == 4);
        world.defer_end();
        CHECK(stamped == std::vector<std::uint64_t>{1, 2, 3});
    }

    TEST_CASE("kernel: construction installs identity; reset restarts at 1 with the seed") {
        SimulationKernel kernel;
        {
            auto lease = kernel.acquire_world_lease();
            const StableIdentityState *state = lease.world().get<StableIdentityState>();
            REQUIRE(state != nullptr);
            CHECK(state->next_serial == 1);
            CHECK(state->episode_seed == 42);
        }
        REQUIRE(kernel.load_database("examples/config/database"));
        auto first = kernel.spawn_unit(Side::Blue, "F-16C_Block50", 0.0, 0.0, 5000.0, 0.0, 0.0, 0.0,
                                       200.0, 0.0, 0.0);
        REQUIRE(first.is_valid());
        CHECK(first.get<StableEntitySerial>()->value == 1);

        kernel.reset(20260529);
        auto lease = kernel.acquire_world_lease();
        flecs::world &world = lease.world();
        const StableIdentityState *state = world.get<StableIdentityState>();
        REQUIRE(state != nullptr);
        CHECK(state->next_serial == 1);
        CHECK(state->episode_seed == 20260529);
        // E7: reset cascades to ChildOf children, so no stale serial survives.
        std::size_t stale = 0;
        world.each([&](flecs::entity, const StableEntitySerial &) { ++stale; });
        CHECK(stale == 0);
    }

    TEST_CASE("kernel: spawn serials follow creation order; stations fresh and ascending") {
        SimulationKernel kernel;
        REQUIRE(kernel.load_database("examples/config/database"));
        kernel.reset(11);
        auto a = kernel.spawn_unit(Side::Blue, "F-16C_Block50", 0.0, 0.0, 5000.0, 0.0, 0.0, 0.0,
                                   200.0, 0.0, 0.0);
        auto b = kernel.spawn_unit(Side::Blue, "F-16C_Block50", 1000.0, 0.0, 5000.0, 0.0, 0.0, 0.0,
                                   200.0, 0.0, 0.0);
        REQUIRE(a.is_valid());
        REQUIRE(b.is_valid());

        auto lease = kernel.acquire_world_lease();
        flecs::world &world = lease.world();
        const auto a_stations = station_children(world, a);
        const auto b_stations = station_children(world, b);
        // F-16C default loadout has stations 1, 2, 8, 9.
        REQUIRE(a_stations.size() == 4);
        REQUIRE(b_stations.size() == 4);

        // Root first, then its stations in ascending station order, then the next unit (E1).
        CHECK(a.get<StableEntitySerial>()->value == 1);
        std::vector<std::pair<int, std::uint64_t>> a_rows;
        for (const auto &child : a_stations) {
            a_rows.emplace_back(child.get<Munition>()->station_id,
                                child.get<StableEntitySerial>()->value);
            CHECK(std::string(child.name().c_str()) ==
                  "F-16C_Block50_Stn_" + std::to_string(child.get<Munition>()->station_id));
        }
        std::sort(a_rows.begin(), a_rows.end());
        CHECK(a_rows == std::vector<std::pair<int, std::uint64_t>>{{1, 2}, {2, 3}, {8, 4}, {9, 5}});
        CHECK(b.get<StableEntitySerial>()->value == 6);

        // E2: the second spawn owns fresh children; the first spawn keeps its own.
        for (const auto &child : a_stations) {
            CHECK(child.parent().id() == a.id());
            for (const auto &other : b_stations) {
                CHECK(child.id() != other.id());
            }
        }
        for (const auto &child : b_stations) {
            CHECK(child.parent().id() == b.id());
        }
        require_every_key_entity_stamped(world);
    }

    TEST_CASE("kernel: every KeyEntity carries a serial after spawn, fire, step and reset") {
        SimulationKernel kernel;
        REQUIRE(kernel.load_database("examples/config/database"));
        kernel.reset(5);
        auto shooter = kernel.spawn_unit(Side::Blue, "F-16C_Block50", 0.0, 0.0, 5000.0, 0.0, 0.0,
                                         0.0, 200.0, 0.0, 0.0);
        auto target = kernel.spawn_unit(Side::Red, "F-16C_Block50", 0.0, 20000.0, 5000.0, 180.0,
                                        0.0, 0.0, 200.0, 0.0, 0.0);
        auto ship = kernel.spawn_unit(Side::Blue, "DDG-51_Flight_I_ASW_Helo_MVP", 50000.0, 0.0, 0.0,
                                      0.0, 0.0, 0.0, 0.0, 0.0, 0.0);
        REQUIRE(shooter.is_valid());
        REQUIRE(target.is_valid());
        REQUIRE(ship.is_valid());

        std::uint64_t fired_id = 0;
        {
            auto lease = kernel.acquire_world_lease();
            flecs::world &world = lease.world();
            // The embarked helo arrives through the recursive spawn and is stamped there.
            std::size_t helos = 0;
            ship.children([&](flecs::entity child) {
                if (child.has<KeyEntity>() && !child.has<Munition>()) {
                    ++helos;
                    CHECK(child.has<StableEntitySerial>());
                }
            });
            CHECK(helos == 1);

            // Give the shooter a track, ammunition and countermeasure programs so the fire
            // path and both deferred EW creation paths run.
            Detection det{};
            det.target_id = target.id();
            det.range = 20000.0;
            det.local_sensor_hit = true;
            shooter.set<ContactList>({{det}});
            shooter.set<Ammo>({4, 4});
            shooter.set<Countermeasures>({3, 3, 0.0, -1.0, false});
            require_every_key_entity_stamped(world);
        }
        PilotAction action{};
        action.active = true;
        action.program_chaff = true;
        action.program_flare = true;
        kernel.set_pilot_action(shooter.id(), action);

        auto missile = kernel.fire_missile(shooter.id(), target.id());
        REQUIRE(missile.is_valid());
        fired_id = missile.id();
        CHECK(missile.has<StableEntitySerial>());

        const std::uint64_t before_step = [&] {
            auto lease = kernel.acquire_world_lease();
            return next_serial(lease.world());
        }();
        kernel.step();
        {
            auto lease = kernel.acquire_world_lease();
            flecs::world &world = lease.world();
            std::size_t countermeasures = 0;
            world.each([&](flecs::entity, const Lifetime &) { ++countermeasures; });
            CHECK(countermeasures >= 1);
            CHECK(next_serial(world) == before_step + countermeasures);
            require_every_key_entity_stamped(world);
            CHECK(world.entity(fired_id).has<StableEntitySerial>());
        }

        kernel.reset(6);
        auto lease = kernel.acquire_world_lease();
        flecs::world &world = lease.world();
        CHECK(key_entities(world).empty());
        std::size_t stale = 0;
        world.each([&](flecs::entity, const StableEntitySerial &) { ++stale; });
        CHECK(stale == 0);
        CHECK(next_serial(world) == 1);
    }

    TEST_CASE("kernel: naval gun rejects a live target without a serial (E9)") {
        SimulationKernel kernel;
        REQUIRE(kernel.load_database("examples/config/database"));
        kernel.reset(9);
        auto ship = kernel.spawn_unit(Side::Blue, "DDG-51_Flight_I_ASW_Helo_MVP", 0.0, 0.0, 0.0,
                                      0.0, 0.0, 0.0, 0.0, 0.0, 0.0);
        REQUIRE(ship.is_valid());
        std::uint64_t unstamped_id = 0;
        {
            auto lease = kernel.acquire_world_lease();
            flecs::world &world = lease.world();
            auto unstamped =
                world.entity().set<Transform>({0.0, 1000.0, 10.0, 0.0, 0.0, 0.0}).add<SimObject>();
            unstamped_id = unstamped.id();
            Detection det{};
            det.target_id = unstamped_id;
            det.range = 1000.0;
            ship.set<ContactList>({{det}});
        }
        CHECK_FALSE(kernel.fire_naval_weapon(ship.id(), unstamped_id, 2));
        CHECK_FALSE(kernel.fire_naval_weapon(ship.id(), unstamped_id, 3));
    }

    TEST_CASE("helper: every input changes the seed and participant order matters") {
        flecs::world world;
        install_stable_identity_state(world, 1234);
        auto a = world.entity();
        auto b = world.entity();
        stamp_stable_serial(a);
        stamp_stable_serial(b);
        using stochastic_draw::draw_seed;
        using stochastic_draw::DrawSite;

        const std::uint64_t base = draw_seed(world, DrawSite::naval_gun_ciws, 1.25, {a, b}, {3});
        CHECK(base == draw_seed(world, DrawSite::naval_gun_ciws, 1.25, {a, b}, {3}));
        CHECK(base != draw_seed(world, DrawSite::ground_direct_fire, 1.25, {a, b}, {3}));
        CHECK(base != draw_seed(world, DrawSite::naval_gun_ciws, 1.251, {a, b}, {3}));
        CHECK(base != draw_seed(world, DrawSite::naval_gun_ciws, 1.25, {b, a}, {3}));
        CHECK(base != draw_seed(world, DrawSite::naval_gun_ciws, 1.25, {a}, {3}));
        CHECK(base != draw_seed(world, DrawSite::naval_gun_ciws, 1.25, {a, b}, {4}));
        CHECK(base != draw_seed(world, DrawSite::naval_gun_ciws, 1.25, {a, b}));
        // Participant and word sequences are length-separated.
        CHECK(draw_seed(world, DrawSite::naval_gun_ciws, 1.25, {a}, {7}) !=
              draw_seed(world, DrawSite::naval_gun_ciws, 1.25, {a, b}));

        world.set<StableIdentityState>({world.get<StableIdentityState>()->next_serial, 1235});
        CHECK(base != draw_seed(world, DrawSite::naval_gun_ciws, 1.25, {a, b}, {3}));

        // The seed depends on serials, not on raw ids: a second world that allocates extra
        // entities first (moving every raw id) draws the same seed for the same serials.
        flecs::world shifted;
        install_stable_identity_state(shifted, 1235);
        for (int index = 0; index < 17; ++index)
            shifted.entity();
        auto sa = shifted.entity();
        auto sb = shifted.entity();
        stamp_stable_serial(sa);
        stamp_stable_serial(sb);
        CHECK(sa.id() != a.id());
        CHECK(draw_seed(shifted, DrawSite::naval_gun_ciws, 1.25, {sa, sb}, {3}) ==
              draw_seed(world, DrawSite::naval_gun_ciws, 1.25, {a, b}, {3}));

        CHECK(stochastic_draw::lane(base, 1) != stochastic_draw::lane(base, 2));
        CHECK(stochastic_draw::lane(base, 1) != base);
        const double u = stochastic_draw::uniform01(base);
        CHECK(u >= 0.0);
        CHECK(u < 1.0);
        CHECK(static_cast<std::uint64_t>(DrawSite::ground_direct_fire) == 4);
    }

    // Spawns a shooter/target pair, gives the shooter a track on the target, and returns both
    // entities. Shared by the sites 1/2 seed-sensitivity cases below.
    flecs::entity spawn_tracked_pair(SimulationKernel & kernel, flecs::entity & out_target) {
        REQUIRE(kernel.load_database("examples/config/database"));
        auto shooter = kernel.spawn_unit(Side::Blue, "F-16C_Block50", 0.0, 0.0, 5000.0, 0.0, 0.0,
                                         0.0, 200.0, 0.0, 0.0);
        auto target = kernel.spawn_unit(Side::Red, "F-16C_Block50", 0.0, 20000.0, 5000.0, 180.0,
                                        0.0, 0.0, 200.0, 0.0, 0.0);
        REQUIRE(shooter.is_valid());
        REQUIRE(target.is_valid());
        Detection det{};
        det.target_id = target.id();
        det.range = 20000.0;
        det.local_sensor_hit = true;
        shooter.set<ContactList>({{det}});
        shooter.set<Ammo>({4, 4});
        out_target = target;
        return shooter;
    }

    TEST_CASE("site 2 (missile release): reset seed drives the fired missile's rng_state") {
        SimulationKernel kernel_a;
        flecs::entity target_a;
        kernel_a.reset(101);
        auto shooter_a = spawn_tracked_pair(kernel_a, target_a);
        auto missile_a1 = kernel_a.fire_missile(shooter_a.id(), target_a.id());
        REQUIRE(missile_a1.is_valid());
        const std::uint64_t rng_a1 = missile_a1.get<Missile>()->rng_state;

        SimulationKernel kernel_a2;
        flecs::entity target_a2;
        kernel_a2.reset(101);
        auto shooter_a2 = spawn_tracked_pair(kernel_a2, target_a2);
        auto missile_a2 = kernel_a2.fire_missile(shooter_a2.id(), target_a2.id());
        REQUIRE(missile_a2.is_valid());
        const std::uint64_t rng_a2 = missile_a2.get<Missile>()->rng_state;
        // Same reset seed, same setup and call sequence on an otherwise-identical kernel: the
        // draw must reproduce exactly.
        CHECK(rng_a1 == rng_a2);

        SimulationKernel kernel_b;
        flecs::entity target_b;
        kernel_b.reset(202);
        auto shooter_b = spawn_tracked_pair(kernel_b, target_b);
        auto missile_b = kernel_b.fire_missile(shooter_b.id(), target_b.id());
        REQUIRE(missile_b.is_valid());
        const std::uint64_t rng_b = missile_b.get<Missile>()->rng_state;
        // A different reset seed must draw a different rng_state for the fired missile.
        CHECK(rng_a1 != rng_b);
    }

    TEST_CASE("site 1 (debug synthetic missile): reset seed drives the proximity-hit outcome") {
        // Match the public reset seed domain; the stochastic draw seeds remain 64-bit.
        auto run_once = [](unsigned int reset_seed) {
            SimulationKernel kernel;
            flecs::entity target;
            kernel.reset(reset_seed);
            auto shooter = spawn_tracked_pair(kernel, target);
            const double before_hp = target.get<Health>()->current_hp;
            const bool applied = kernel.debug_apply_local_proximity_hit(shooter.id(), target.id(),
                                                                        0.0, 0.0, 0.0, 25.0, 5.0);
            REQUIRE(applied);
            const double after_hp = target.get<Health>()->current_hp;
            return std::make_pair(before_hp, after_hp);
        };
        const auto [before_a1, after_a1] = run_once(303);
        const auto [before_a2, after_a2] = run_once(303);
        // Same reset seed on an otherwise-identical kernel reproduces the same damage outcome.
        CHECK(before_a1 == before_a2);
        CHECK(after_a1 == after_a2);

        // A different reset seed must draw a different seed at this site. The HP outcome is a
        // thresholded function of the draw and may coincide for two seeds, so the check is on
        // the drawn seed itself, with the production participants (P5 review S3).
        auto site1_seed_at = [](unsigned int reset_seed) {
            SimulationKernel kernel;
            flecs::entity target;
            kernel.reset(reset_seed);
            auto shooter = spawn_tracked_pair(kernel, target);
            auto lease = kernel.acquire_world_lease();
            return stochastic_draw::draw_seed(lease.world(),
                                              stochastic_draw::DrawSite::debug_synthetic_missile,
                                              0.0, {shooter, target}, {0, 0});
        };
        CHECK(site1_seed_at(303) == site1_seed_at(303));
        CHECK(site1_seed_at(303) != site1_seed_at(304));
    }

    TEST_CASE("site 7 (command-link drop): reset seed drives the drop roll") {
        // `set_unit_command` on a non-ship only creates PendingMovementCommand when the
        // command-link drop roll delivers (roll >= drop_prob); a dropped roll leaves it unset.
        // Both are valid, seed-determined outcomes, so the observable is "delivered or not".
        auto run_once = [](unsigned int reset_seed) {
            SimulationKernel kernel;
            REQUIRE(kernel.load_database("examples/config/database"));
            kernel.reset(reset_seed);
            auto unit = kernel.spawn_unit(Side::Blue, "F-16C_Block50", 0.0, 0.0, 5000.0, 0.0, 0.0,
                                          0.0, 200.0, 0.0, 0.0);
            REQUIRE(unit.is_valid());
            unit.set<CommandLink>({0.2, 0.5});
            kernel.set_unit_command(unit.id(), 90.0, 220.0, 5000.0);
            const PendingMovementCommand *pending = unit.get<PendingMovementCommand>();
            return pending != nullptr && pending->active;
        };
        const bool delivered_a1 = run_once(404);
        const bool delivered_a2 = run_once(404);
        // Same reset seed reproduces the same drop/deliver decision.
        CHECK(delivered_a1 == delivered_a2);

        // A different reset seed must draw a different drop roll (P5 review S3). The boolean
        // outcome can coincide, so compare the roll itself, with the production call shape.
        auto site7_roll_at = [](unsigned int reset_seed) {
            SimulationKernel kernel;
            REQUIRE(kernel.load_database("examples/config/database"));
            kernel.reset(reset_seed);
            auto unit = kernel.spawn_unit(Side::Blue, "F-16C_Block50", 0.0, 0.0, 5000.0, 0.0, 0.0,
                                          0.0, 200.0, 0.0, 0.0);
            REQUIRE(unit.is_valid());
            auto lease = kernel.acquire_world_lease();
            return stochastic_draw::uniform01(stochastic_draw::draw_seed(
                lease.world(), stochastic_draw::DrawSite::command_link_drop, 0.0, {unit}));
        };
        CHECK(site7_roll_at(404) == site7_roll_at(404));
        CHECK(site7_roll_at(404) != site7_roll_at(405));
    }

    TEST_CASE("site 3 (naval gun/CIWS): reset seed drives the hit roll") {
        auto naval_hit_at = [](unsigned int reset_seed) {
            SimulationKernel kernel;
            REQUIRE(kernel.load_database("examples/config/database"));
            kernel.reset(reset_seed);
            auto shooter = kernel.spawn_unit(Side::Blue, "DDG-51_Flight_I_ASW_Helo_MVP", 0.0, 0.0,
                                             0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0);
            auto target = kernel.spawn_unit(Side::Red, "DDG-51_Flight_I_ASW_Helo_MVP", 5000.0, 0.0,
                                            0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0);
            REQUIRE(shooter.is_valid());
            REQUIRE(target.is_valid());
            NavalWeaponMountDefinition mount{};
            mount.mount_id = "test_gun";
            mount.weapon_type = NavalWeaponType::DeckGun;
            mount.ready_count = 10;
            mount.max_ready_count = 10;
            mount.ammo_per_shot = 1;
            mount.cooldown_s = 0.0;
            mount.engagement_range_m = 10000.0;
            mount.hit_probability = 0.5;
            mount.damage_per_hit = 10.0;
            shooter.set<NavalWeaponSystem>({{mount}});
            Detection det{};
            det.target_id = target.id();
            det.range = 5000.0;
            shooter.set<ContactList>({{det}});
            const bool fired = kernel.fire_naval_weapon(shooter.id(), target.id(),
                                                        static_cast<int>(NavalWeaponType::DeckGun));
            REQUIRE(fired);
            return target.get<Health>()->current_hp;
        };
        const double hp_a1 = naval_hit_at(505);
        const double hp_a2 = naval_hit_at(505);
        CHECK(hp_a1 == hp_a2);

        // A different reset seed must draw a different hit roll (P5 review S3). Two misses
        // leave HP equal, so compare the roll itself, with the production call shape.
        auto site3_roll_at = [](unsigned int reset_seed) {
            SimulationKernel kernel;
            REQUIRE(kernel.load_database("examples/config/database"));
            kernel.reset(reset_seed);
            auto shooter = kernel.spawn_unit(Side::Blue, "DDG-51_Flight_I_ASW_Helo_MVP", 0.0, 0.0,
                                             0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0);
            auto target = kernel.spawn_unit(Side::Red, "DDG-51_Flight_I_ASW_Helo_MVP", 5000.0, 0.0,
                                            0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0);
            REQUIRE(shooter.is_valid());
            REQUIRE(target.is_valid());
            auto lease = kernel.acquire_world_lease();
            return stochastic_draw::uniform01(stochastic_draw::draw_seed(
                lease.world(), stochastic_draw::DrawSite::naval_gun_ciws, 0.0, {shooter, target},
                {static_cast<std::uint64_t>(NavalWeaponType::DeckGun)}));
        };
        CHECK(site3_roll_at(505) == site3_roll_at(505));
        CHECK(site3_roll_at(505) != site3_roll_at(506));
    }

    TEST_CASE("site 4 (ground direct fire): reset seed drives the hit roll") {
        auto ground_hit_at = [](unsigned int reset_seed) {
            SimulationKernel kernel;
            REQUIRE(kernel.load_database("examples/config/database"));
            // The rifle gate fails closed without measured terrain, so the draw is
            // exercised over the frozen Arnis fixture, where this pair is visible.
            REQUIRE(kernel.load_arnis_terrain_bundle(
                "tests/scenario/fixtures/environment_substrate/arnis_bundle_v1/"
                "eastern_plain_infantry_phase1/expected"));
            kernel.reset(reset_seed);
            auto shooter = kernel.spawn_unit(Side::Blue, "Ground_Infantry_Soldier_MVP", 0.0, 0.0,
                                             0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0);
            auto target = kernel.spawn_unit(Side::Red, "Ground_Infantry_Soldier_MVP", 50.0, 0.0,
                                            0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0);
            REQUIRE(shooter.is_valid());
            REQUIRE(target.is_valid());
            auto *weapons = shooter.get_mut<GroundWeaponState>();
            REQUIRE(weapons != nullptr);
            REQUIRE_FALSE(weapons->weapons.empty());
            weapons->weapons[0].hit_probability = 0.5;
            weapons->weapons[0].engagement_range_m = 300.0;
            Detection det{};
            det.target_id = target.id();
            det.range = 50.0;
            shooter.set<ContactList>({{det}});
            const bool fired = kernel.fire_ground_weapon(
                shooter.id(), target.id(), static_cast<int>(weapons->weapons[0].weapon_type));
            REQUIRE(fired);
            return target.get<Health>()->current_hp;
        };
        CHECK(ground_hit_at(606) == ground_hit_at(606));

        auto ground_roll_at = [](unsigned int reset_seed) {
            SimulationKernel kernel;
            REQUIRE(kernel.load_database("examples/config/database"));
            kernel.reset(reset_seed);
            auto shooter = kernel.spawn_unit(Side::Blue, "Ground_Infantry_Soldier_MVP", 0.0, 0.0,
                                             0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0);
            auto target = kernel.spawn_unit(Side::Red, "Ground_Infantry_Soldier_MVP", 50.0, 0.0,
                                            0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0);
            REQUIRE(shooter.is_valid());
            REQUIRE(target.is_valid());
            const auto *weapons = shooter.get<GroundWeaponState>();
            REQUIRE(weapons != nullptr);
            REQUIRE_FALSE(weapons->weapons.empty());
            auto lease = kernel.acquire_world_lease();
            return stochastic_draw::uniform01(stochastic_draw::draw_seed(
                lease.world(), stochastic_draw::DrawSite::ground_direct_fire, 0.0,
                {shooter, target}, {static_cast<std::uint64_t>(weapons->weapons[0].weapon_type)}));
        };
        CHECK(ground_roll_at(606) == ground_roll_at(606));
        CHECK(ground_roll_at(606) != ground_roll_at(607));
    }

    TEST_CASE("census-change invariance: extra registrations before spawning leave serials and "
              "draw seeds unchanged") {
        // Acceptance Gate item 2: registering extra components and allocating extra entities
        // moves every raw Flecs id but must not move serials, so the same draw seed results
        // (P5 review S3).
        // Extra census is modelled as extra *entities* allocated before spawning, which is what
        // a component or system registration costs in id space (each registers an entity).
        // Registering new C++ component types here would break the process-wide flecs type-id
        // cache that later kernel worlds rely on (the defect class fixed in 3dc2b718), so the
        // test does not do that.
        auto seeds_for = [](bool extra_census) {
            SimulationKernel kernel;
            REQUIRE(kernel.load_database("examples/config/database"));
            kernel.reset(20260529);
            std::uint64_t shooter_raw = 0;
            // The kernel reserves the first Flecs entity for transfer-reflection schema
            // admission and consumes that reservation on the first spawn. Consume it before
            // adding the extra census so this test compares later allocations, not the stable
            // reservation itself.
            auto reservation_consumer = kernel.spawn_unit(Side::Blue, "F-16C_Block50", 0.0, 0.0,
                                                          5000.0, 0.0, 0.0, 0.0, 200.0, 0.0, 0.0);
            REQUIRE(reservation_consumer.is_valid());
            if (extra_census) {
                auto lease = kernel.acquire_world_lease();
                flecs::world &world = lease.world();
                for (int index = 0; index < 23; ++index) {
                    world.entity();
                }
            }
            auto shooter = kernel.spawn_unit(Side::Blue, "F-16C_Block50", 0.0, 0.0, 5000.0, 0.0,
                                             0.0, 0.0, 200.0, 0.0, 0.0);
            auto target = kernel.spawn_unit(Side::Red, "F-16C_Block50", 0.0, 20000.0, 5000.0, 180.0,
                                            0.0, 0.0, 200.0, 0.0, 0.0);
            REQUIRE(shooter.is_valid());
            REQUIRE(target.is_valid());
            shooter_raw = shooter.id();
            auto lease = kernel.acquire_world_lease();
            const std::uint64_t seed =
                stochastic_draw::draw_seed(lease.world(), stochastic_draw::DrawSite::naval_gun_ciws,
                                           1.5, {shooter, target}, {2});
            return std::make_tuple(shooter.get<StableEntitySerial>()->value,
                                   target.get<StableEntitySerial>()->value, seed, shooter_raw);
        };
        const auto [serial_a, target_serial_a, seed_a, raw_a] = seeds_for(false);
        const auto [serial_b, target_serial_b, seed_b, raw_b] = seeds_for(true);
        CHECK(raw_a != raw_b);
        CHECK(serial_a == serial_b);
        CHECK(target_serial_a == target_serial_b);
        CHECK(seed_a == seed_b);
    }

    TEST_CASE("kernel: fire_missile at a dead target id is rejected, not aborted (P5 B1)") {
        // ContactList keeps dead ids for track memory, so firing at a target whose track outlived
        // it is a normal-play path. It must be rejected at the boundary, before either mt19937
        // draw, and never reach draw_seed.
        SimulationKernel kernel;
        flecs::entity target;
        kernel.reset(707);
        auto shooter = spawn_tracked_pair(kernel, target);
        const std::uint64_t dead_id = target.id();
        target.destruct();
        {
            auto lease = kernel.acquire_world_lease();
            REQUIRE_FALSE(lease.world().entity(dead_id).is_alive());
        }
        CHECK_FALSE(kernel.fire_missile(shooter.id(), dead_id).is_valid());

        // Control: a live target still fires.
        flecs::entity live_target;
        SimulationKernel control;
        control.reset(707);
        auto control_shooter = spawn_tracked_pair(control, live_target);
        CHECK(control.fire_missile(control_shooter.id(), live_target.id()).is_valid());
    }

    TEST_CASE("kernel: fire_naval_weapon rejects a dead target without side effects") {
        // Track memory may retain dead ids. Admission now rejects before consuming a shot,
        // starting cooldown, recording an event, or touching the random stream.
        auto fire_at = [](bool kill_target, int &ready_after) {
            SimulationKernel kernel;
            REQUIRE(kernel.load_database("examples/config/database"));
            kernel.reset(808);
            auto shooter = kernel.spawn_unit(Side::Blue, "DDG-51_Flight_I_ASW_Helo_MVP", 0.0, 0.0,
                                             0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0);
            auto target = kernel.spawn_unit(Side::Red, "DDG-51_Flight_I_ASW_Helo_MVP", 5000.0, 0.0,
                                            0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0);
            REQUIRE(shooter.is_valid());
            REQUIRE(target.is_valid());
            NavalWeaponMountDefinition mount{};
            mount.mount_id = "test_gun";
            mount.weapon_type = NavalWeaponType::DeckGun;
            mount.ready_count = 10;
            mount.max_ready_count = 10;
            mount.ammo_per_shot = 1;
            mount.cooldown_s = 0.0;
            mount.engagement_range_m = 10000.0;
            mount.hit_probability = 0.5;
            mount.damage_per_hit = 10.0;
            shooter.set<NavalWeaponSystem>({{mount}});
            Detection det{};
            det.target_id = target.id();
            det.range = 5000.0;
            shooter.set<ContactList>({{det}});
            const std::uint64_t target_id = target.id();
            if (kill_target) {
                target.destruct();
            }
            const auto rng_before =
                SimulationKernelCompositionTestAccess::rng_state_for_testing(kernel);
            const auto score_before = *shooter.get<Score>();
            const bool fired = kernel.fire_naval_weapon(shooter.id(), target_id,
                                                        static_cast<int>(NavalWeaponType::DeckGun));
            ready_after = shooter.get<NavalWeaponSystem>()->mounts.front().ready_count;
            if (kill_target) {
                CHECK(shooter.get<NavalWeaponSystem>()->mounts.front().last_fire_time == -1.0);
                CHECK(shooter.get<Score>()->missiles_fired == score_before.missiles_fired);
                CHECK(shooter.get<Score>()->hits_landed == score_before.hits_landed);
                CHECK(shooter.get<Score>()->kills_confirmed == score_before.kills_confirmed);
                CHECK(SimulationKernelCompositionTestAccess::rng_state_for_testing(kernel) ==
                      rng_before);
                const auto events = kernel.export_recent_engagement_events();
                CHECK(events.launch_events.empty());
                CHECK(events.effects_events.empty());
                CHECK(events.component_damage_events.empty());
            }
            return fired;
        };
        int ready_live = -1;
        int ready_dead = -1;
        CHECK(fire_at(false, ready_live));
        CHECK_FALSE(fire_at(true, ready_dead));
        CHECK(ready_live == 9);
        CHECK(ready_dead == 10);
    }

    TEST_CASE("site 5 (radar detection) and site 6 (acoustic detection): seed composition "
              "matches each site's production call shape") {
        // Sensor and acoustic detection don't expose their roll on a component the way sites
        // 1-4/7 do, so this exercises `draw_seed` directly with each site's exact production
        // signature (default_sensor_model.cpp / default_acoustic_model.cpp): two participants,
        // no extra words for the detection roll itself, and lanes 1-4 for the bearing/range (or
        // acoustic bearing/range) noise pairs layered on top of it.
        flecs::world world;
        install_stable_identity_state(world, 707);
        auto owner = world.entity();
        auto target = world.entity();
        stamp_stable_serial(owner);
        stamp_stable_serial(target);
        using stochastic_draw::draw_seed;
        using stochastic_draw::DrawSite;

        const std::uint64_t radar_seed =
            draw_seed(world, DrawSite::radar_detection, 12.5, {owner, target});
        const std::uint64_t acoustic_seed =
            draw_seed(world, DrawSite::acoustic_detection, 12.5, {owner, target});
        // Same participants and time, different sites: different seeds (site is absorbed).
        CHECK(radar_seed != acoustic_seed);

        // Reproducible: an identical call against the same world state redraws the same seed.
        CHECK(radar_seed == draw_seed(world, DrawSite::radar_detection, 12.5, {owner, target}));
        CHECK(acoustic_seed ==
              draw_seed(world, DrawSite::acoustic_detection, 12.5, {owner, target}));

        // A different episode seed changes both detection rolls.
        world.set<StableIdentityState>({world.get<StableIdentityState>()->next_serial, 708});
        CHECK(radar_seed != draw_seed(world, DrawSite::radar_detection, 12.5, {owner, target}));
        CHECK(acoustic_seed !=
              draw_seed(world, DrawSite::acoustic_detection, 12.5, {owner, target}));
        world.set<StableIdentityState>({world.get<StableIdentityState>()->next_serial, 707});

        // The four noise lanes each site layers on its detection seed (bearing u1/u2 = tags
        // 1/2, range u1/u2 = tags 3/4) are pairwise independent draws, not the same value
        // repeated, for both sites.
        const std::array<std::uint64_t, 4> radar_lanes = {
            stochastic_draw::lane(radar_seed, 1), stochastic_draw::lane(radar_seed, 2),
            stochastic_draw::lane(radar_seed, 3), stochastic_draw::lane(radar_seed, 4)};
        const std::array<std::uint64_t, 4> acoustic_lanes = {
            stochastic_draw::lane(acoustic_seed, 1), stochastic_draw::lane(acoustic_seed, 2),
            stochastic_draw::lane(acoustic_seed, 3), stochastic_draw::lane(acoustic_seed, 4)};
        for (std::size_t i = 0; i < radar_lanes.size(); ++i) {
            for (std::size_t j = 0; j < radar_lanes.size(); ++j) {
                if (i == j) continue;
                CHECK(radar_lanes[i] != radar_lanes[j]);
                CHECK(acoustic_lanes[i] != acoustic_lanes[j]);
            }
        }
        // The two sites' lanes are independent of each other too (different site seed feeds in).
        CHECK(radar_lanes[0] != acoustic_lanes[0]);

        const double u = stochastic_draw::uniform01(stochastic_draw::lane(radar_seed, 1));
        CHECK(u >= 0.0);
        CHECK(u < 1.0);
    }

    TEST_CASE("helper: stream steps are bit-identical to the pre-existing copies") {
        const std::array<std::uint64_t, 4> seeds = {0ULL, 1ULL, 0x0123456789abcdefULL,
                                                    0xffffffffffffffffULL};
        for (const std::uint64_t seed : seeds) {
            std::uint64_t helper_weyl = seed;
            std::uint64_t reference_weyl = seed;
            std::uint64_t helper_feedback = seed;
            std::uint64_t reference_feedback = seed;
            for (int step = 0; step < 64; ++step) {
                CHECK(stochastic_draw::splitmix64_weyl_next(helper_weyl) ==
                      reference_streams::geometry_splitmix64(reference_weyl));
                CHECK(helper_weyl == reference_weyl);
                reference_feedback = reference_streams::damage_splitmix64(reference_feedback);
                CHECK(stochastic_draw::splitmix64_feedback_next(helper_feedback) ==
                      reference_feedback);
                CHECK(helper_feedback == reference_feedback);
            }
        }
        // Golden values (independent Python computation) guard against the references and the
        // helper drifting together.
        std::uint64_t weyl = 0x0123456789abcdefULL;
        CHECK(stochastic_draw::splitmix64_weyl_next(weyl) == 0x157a3807a48faa9dULL);
        CHECK(stochastic_draw::splitmix64_weyl_next(weyl) == 0xd573529b34a1d093ULL);
        std::uint64_t feedback = 0x0123456789abcdefULL;
        CHECK(stochastic_draw::splitmix64_feedback_next(feedback) == 0x157a3807a48faa9dULL);
        CHECK(stochastic_draw::splitmix64_feedback_next(feedback) == 0x021c88d0a3fd73b6ULL);
        CHECK(stochastic_draw::splitmix64_feedback_next(feedback) == 0x47cc2e80f0aef1a3ULL);
    }
}
