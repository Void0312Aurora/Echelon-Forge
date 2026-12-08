#pragma once

#include "components/domains/naval/combat/weapon_naval.h"

#include <algorithm>
#include <cmath>

namespace naval_weapon_mounts {

inline NavalWeaponMountDefinition *select_ready_mount(NavalWeaponSystem *system,
                                                      NavalWeaponType weapon_type,
                                                      double current_time,
                                                      double target_range_m = 0.0) {
    if (!system || !std::isfinite(current_time) || !std::isfinite(target_range_m) ||
        target_range_m < 0.0) {
        return nullptr;
    }
    for (auto &mount : system->mounts) {
        if (mount.weapon_type != weapon_type) continue;
        const int ammo_per_shot = std::max(1, mount.ammo_per_shot);
        if (mount.consumes_ready_count && mount.ready_count < ammo_per_shot) continue;
        if (!std::isfinite(mount.cooldown_s) || mount.cooldown_s < 0.0 ||
            !std::isfinite(mount.last_fire_time)) {
            continue;
        }
        if (mount.cooldown_s > 0.0 && mount.last_fire_time >= 0.0 &&
            current_time - mount.last_fire_time < mount.cooldown_s) {
            continue;
        }
        if (target_range_m > 0.0) {
            if (!std::isfinite(mount.engagement_range_m) || mount.engagement_range_m <= 0.0 ||
                target_range_m > mount.engagement_range_m) {
                continue;
            }
        }
        return &mount;
    }
    return nullptr;
}

// Layered AAW selection considers authored VLS layers in deterministic order
// and skips ready mounts whose engagement envelope cannot reach the track.
inline NavalWeaponMountDefinition *select_ready_vls_mount(NavalWeaponSystem *system,
                                                          double current_time,
                                                          double target_range_m = 0.0) {
    return select_ready_mount(system, NavalWeaponType::VlsSam, current_time, target_range_m);
}

inline bool consume_mount_shot(NavalWeaponMountDefinition *mount, double current_time) {
    if (!mount || !std::isfinite(current_time)) return false;
    const int ammo_per_shot = std::max(1, mount->ammo_per_shot);
    if (mount->consumes_ready_count) {
        if (mount->ready_count < ammo_per_shot) {
            return false;
        }
        mount->ready_count = std::max(0, mount->ready_count - ammo_per_shot);
    }
    mount->last_fire_time = current_time;
    return true;
}

} // namespace naval_weapon_mounts
