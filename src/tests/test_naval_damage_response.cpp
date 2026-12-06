#include "core/engine/simulation_kernel.h"
#include "systems/combat/damage_system_naval.h"

#include <doctest/doctest.h>

namespace {
PlatformDamageState response(double ready_fraction, double weight, double floor = 0) {
    SimulationKernel kernel;
    auto lease = kernel.acquire_world_lease();
    auto &world = lease.world();
    NavalWeaponMountDefinition mount{};
    mount.max_ready_count = 100;
    mount.ready_count = static_cast<int>(ready_fraction * 100);
    NavalWeaponSystem weapons{};
    weapons.mounts.push_back(mount);
    auto entity = world.entity().set<NavalWeaponSystem>(weapons);
    Health health{100, 100};
    PlatformDamageState damage{};
    damage.fire_severity = 0.5;
    damage.flooding_severity = 0.5;
    damage.ongoing_hull_breach = 0.5;
    auto profile = naval_damage_response_profile_default();
    profile.mount_response_weight = weight;
    profile.mount_ready_fraction_floor = floor;
    naval_damage_detail::apply_naval_damage_response(entity, health, damage, profile, 10.0);
    REQUIRE(entity.is_alive());
    return damage;
}
} // namespace

TEST_SUITE("naval_damage_response") {
    TEST_CASE("opted in posture worsens loss without accelerating damage control") {
        const auto full = response(1, 1);
        const auto half = response(0.5, 1);
        const auto empty = response(0, 1);
        CHECK(full.fire_severity < half.fire_severity);
        CHECK(half.fire_severity < empty.fire_severity);
        CHECK(full.ongoing_hull_breach < half.ongoing_hull_breach);
        CHECK(half.ongoing_hull_breach < empty.ongoing_hull_breach);
        CHECK(full.flooding_severity < half.flooding_severity);
        CHECK(half.flooding_severity < empty.flooding_severity);
        CHECK(full.mission_capability > half.mission_capability);
        CHECK(half.mission_capability > empty.mission_capability);
        CHECK(full.mobility_capability > half.mobility_capability);
        CHECK(half.mobility_capability > empty.mobility_capability);
        CHECK(full.sensor_capability > half.sensor_capability);
        CHECK(half.sensor_capability > empty.sensor_capability);
        CHECK(full.survivability_margin > half.survivability_margin);
        CHECK(half.survivability_margin > empty.survivability_margin);
    }

    TEST_CASE("admitted default ignores magazine expenditure and opted in floor is bounded") {
        const auto full = response(1, 0);
        const auto empty = response(0, 0);
        CHECK(empty.fire_severity == full.fire_severity);
        CHECK(empty.flooding_severity == full.flooding_severity);
        CHECK(empty.ongoing_hull_breach == full.ongoing_hull_breach);
        CHECK(empty.mission_capability == full.mission_capability);
        CHECK(empty.mobility_capability == full.mobility_capability);
        CHECK(empty.sensor_capability == full.sensor_capability);
        CHECK(empty.survivability_margin == full.survivability_margin);
        const auto limited = response(0, 1, 0.5);
        const auto half = response(0.5, 1);
        CHECK(limited.fire_severity == half.fire_severity);
        CHECK(limited.flooding_severity == half.flooding_severity);
        CHECK(limited.mission_capability == half.mission_capability);
        CHECK(limited.mobility_capability == half.mobility_capability);
    }
}
