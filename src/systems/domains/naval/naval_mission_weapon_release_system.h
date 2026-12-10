#pragma once

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <vector>

#include <flecs.h>

#include "components/basic/common.h"
#include "components/basic/stable_identity.h"
#include "components/combat/common/weapon_common.h"
#include "components/command/mission_command.h"
#include "components/domains/naval/combat/weapon_naval.h"
#include "components/systems/sensor.h"
#include "components/systems/track_management.h"
#include "core/interfaces/weapon_release_service.h"

// Naval phase-2 threat assessment and phase-3 release scheduling are kept in
// this domain-owned seam so they consume the same tactical tracks as the
// kernel release service and do not create a second tracking model.

namespace naval_fire_control {

inline constexpr int kThreatUnknown = 0;
inline constexpr int kThreatAdvisory = 1;
inline constexpr int kThreatWeaponQuality = 2;
inline constexpr int kThreatCritical = 3;

inline bool is_naval_weapon_command(int command_code) {
    return command_code == kMissionCommandCodeNavalAutoCloseInDefense ||
           command_code == kMissionCommandCodeNavalAreaAirDefense ||
           command_code == kMissionCommandCodeNavalSurfaceEngage ||
           command_code == kMissionCommandCodeNavalAswTorpedo;
}

inline bool naval_roe_allows_release(int roe_state) {
    // Maintained naval mission-command release fails closed unless ROE is explicitly Engage (2).
    // Unspecified (0), Hold (1), and any unknown/out-of-range ROE value are rejected.
    return roe_state == kNavalRoeEngage;
}

inline bool target_is_missile(flecs::world world, std::uint64_t target_id) {
    const auto target = world.entity(target_id);
    if (!target.is_alive()) {
        return false;
    }
    const KeyEntity *key = target.get<KeyEntity>();
    return target.has<Missile>() || (key && key->type == UnitType::Missile);
}

inline bool target_is_air_target(flecs::world world, std::uint64_t target_id) {
    const auto target = world.entity(target_id);
    if (!target.is_alive()) {
        return false;
    }
    const KeyEntity *key = target.get<KeyEntity>();
    return target_is_missile(world, target_id) || (key && key->type == UnitType::Aircraft);
}

inline bool target_is_submarine(flecs::world world, std::uint64_t target_id) {
    const auto target = world.entity(target_id);
    if (!target.is_alive()) {
        return false;
    }
    const KeyEntity *key = target.get<KeyEntity>();
    return key && key->type == UnitType::Submarine;
}

inline bool target_is_surface_ship(flecs::world world, std::uint64_t target_id) {
    const auto target = world.entity(target_id);
    if (!target.is_alive()) {
        return false;
    }
    const KeyEntity *key = target.get<KeyEntity>();
    return key && (key->type == UnitType::Ship || key->type == UnitType::Submarine);
}

inline bool same_known_combat_side(flecs::entity shooter, flecs::entity target) {
    const Alliance *shooter_side = shooter.is_alive() ? shooter.get<Alliance>() : nullptr;
    const Alliance *target_side = target.is_alive() ? target.get<Alliance>() : nullptr;
    return shooter_side && target_side && shooter_side->side != Side::Neutral &&
           shooter_side->side == target_side->side;
}

inline bool target_eligible_for_shooter(flecs::world world, std::uint64_t source_id,
                                        std::uint64_t target_id) {
    if (target_id == 0 || target_id == source_id) {
        return false;
    }
    const auto shooter = world.entity(source_id);
    const auto target = world.entity(target_id);
    return shooter.is_alive() && target.is_alive() && target.has<StableEntitySerial>() &&
           !same_known_combat_side(shooter, target);
}

inline bool has_current_contact(const ContactList *contacts, std::uint64_t target_id) {
    if (!contacts) {
        return false;
    }
    return std::any_of(
        contacts->contacts.begin(), contacts->contacts.end(),
        [target_id](const Detection &detection) { return detection.target_id == target_id; });
}

inline bool track_has_shared_tactical_support(const SystemTrack &track) {
    return track_is_tactically_usable(track) &&
           (track.main_source == TrackSource::DataLink || track.main_source == TrackSource::Fused);
}

inline bool track_supported_for_command(const SystemTrack &track, const ContactList *contacts,
                                        int command_code) {
    if (!track_is_tactically_usable(track) || !std::isfinite(track.range) || track.range < 0.0) {
        return false;
    }
    if (has_current_contact(contacts, track.entity_id)) {
        return true;
    }
    if (command_code == kMissionCommandCodeNavalAreaAirDefense) {
        return track_has_shared_tactical_support(track);
    }
    if (command_code == kMissionCommandCodeNavalAswTorpedo) {
        return track_has_shared_tactical_support(track) || track.main_source == TrackSource::Sonar;
    }
    return false;
}

inline bool command_target_type_matches(flecs::world world, std::uint64_t target_id,
                                        int command_code) {
    if (command_code == kMissionCommandCodeNavalAutoCloseInDefense) {
        return target_is_missile(world, target_id);
    }
    if (command_code == kMissionCommandCodeNavalAreaAirDefense) {
        return target_is_air_target(world, target_id);
    }
    if (command_code == kMissionCommandCodeNavalSurfaceEngage) {
        return target_is_surface_ship(world, target_id);
    }
    if (command_code == kMissionCommandCodeNavalAswTorpedo) {
        return target_is_submarine(world, target_id);
    }
    return false;
}

inline NavalWeaponType weapon_type_for_command(int command_code) {
    if (command_code == kMissionCommandCodeNavalAutoCloseInDefense) {
        return NavalWeaponType::Ciws;
    }
    if (command_code == kMissionCommandCodeNavalAreaAirDefense) {
        return NavalWeaponType::VlsSam;
    }
    if (command_code == kMissionCommandCodeNavalSurfaceEngage) {
        return NavalWeaponType::DeckGun;
    }
    if (command_code == kMissionCommandCodeNavalAswTorpedo) {
        return NavalWeaponType::Torpedo;
    }
    return NavalWeaponType::Unknown;
}

inline bool mount_in_envelope_for(const NavalWeaponSystem &weapons, NavalWeaponType type,
                                  double target_range_m = 0.0) {
    if (!std::isfinite(target_range_m) || target_range_m < 0.0) {
        return false;
    }
    for (const auto &mount : weapons.mounts) {
        if (mount.weapon_type != type) {
            continue;
        }
        if (target_range_m > 0.0) {
            if (!std::isfinite(mount.engagement_range_m) || mount.engagement_range_m <= 0.0 ||
                target_range_m > mount.engagement_range_m) {
                continue;
            }
        }
        return true;
    }
    return false;
}

inline bool mount_ready_for(const NavalWeaponSystem &weapons, NavalWeaponType type,
                            double current_time, double target_range_m = 0.0) {
    if (!std::isfinite(current_time) || !std::isfinite(target_range_m) || target_range_m < 0.0) {
        return false;
    }
    for (const auto &mount : weapons.mounts) {
        if (mount.weapon_type != type) {
            continue;
        }
        if (mount.consumes_ready_count && mount.ready_count < std::max(1, mount.ammo_per_shot)) {
            continue;
        }
        if (!std::isfinite(mount.cooldown_s) || mount.cooldown_s < 0.0 ||
            !std::isfinite(mount.last_fire_time)) {
            continue;
        }
        if (mount.last_fire_time >= 0.0 && current_time - mount.last_fire_time < mount.cooldown_s) {
            continue;
        }
        if (target_range_m > 0.0) {
            if (!std::isfinite(mount.engagement_range_m) || mount.engagement_range_m <= 0.0 ||
                target_range_m > mount.engagement_range_m) {
                continue;
            }
        }
        return true;
    }
    return false;
}

inline int threat_state_for(const SystemTrack &track, int command_code) {
    if ((command_code == kMissionCommandCodeNavalAutoCloseInDefense ||
         command_code == kMissionCommandCodeNavalAreaAirDefense) &&
        track.range <= 2500.0) {
        return kThreatCritical;
    }
    return track.range <= 12000.0 ? kThreatWeaponQuality : kThreatAdvisory;
}

inline bool higher_priority_target(const SystemTrack &candidate, const SystemTrack *current,
                                   int command_code) {
    if (current == nullptr) {
        return true;
    }
    const int candidate_threat = threat_state_for(candidate, command_code);
    const int current_threat = threat_state_for(*current, command_code);
    if (candidate_threat != current_threat) {
        return candidate_threat > current_threat;
    }
    // Within one threat band, prefer a better-supported track before using
    // range. This keeps assignment deterministic while avoiding a stale,
    // low-confidence contact displacing a well-supported tactical cue.
    if (candidate.confidence != current->confidence) {
        return candidate.confidence > current->confidence;
    }
    if (candidate.range != current->range) {
        return candidate.range < current->range;
    }
    if (candidate.quality != current->quality) {
        return candidate.quality > current->quality;
    }
    return candidate.track_id < current->track_id;
}

inline const SystemTrack *select_target(flecs::world world, const TrackDatabase &database,
                                        const ContactList *contacts, const MissionCommand &mission,
                                        std::uint64_t source_id,
                                        const NavalWeaponSystem *weapons = nullptr,
                                        double /*current_time*/ = 0.0) {
    const NavalWeaponType weapon_type = weapon_type_for_command(mission.command_code);
    if (mission.assigned_target_id != 0) {
        // An explicit assignment is an authority decision, never a hint for
        // automatic retasking. If the assigned target is ineligible, dead,
        // friendly, type-incompatible, or lacks tactical support, reject the
        // pulse outright without falling through to other targets.
        if (!target_eligible_for_shooter(world, source_id, mission.assigned_target_id) ||
            !command_target_type_matches(world, mission.assigned_target_id, mission.command_code)) {
            return nullptr;
        }
        for (const auto &track : database.tracks) {
            if (track.entity_id == mission.assigned_target_id &&
                track.classification == TrackClass::Hostile &&
                track_supported_for_command(track, contacts, mission.command_code)) {
                return &track;
            }
        }
        return nullptr;
    }

    const SystemTrack *best = nullptr;
    for (const auto &track : database.tracks) {
        if (track.entity_id == 0 || track.classification != TrackClass::Hostile ||
            !target_eligible_for_shooter(world, source_id, track.entity_id) ||
            !command_target_type_matches(world, track.entity_id, mission.command_code) ||
            !track_supported_for_command(track, contacts, mission.command_code)) {
            continue;
        }
        if (weapons != nullptr && weapon_type != NavalWeaponType::Unknown &&
            !mount_in_envelope_for(*weapons, weapon_type, track.range)) {
            continue;
        }
        if (higher_priority_target(track, best, mission.command_code)) {
            best = &track;
        }
    }
    return best;
}

inline bool mission_authority_allows_source(const MissionCommand &mission,
                                            std::uint64_t source_id) {
    if (source_id == 0) {
        return false;
    }
    const std::uint64_t authority_holder = mission.engagement_authority_holder_id;
    if (authority_holder != 0 && authority_holder != source_id) {
        return false;
    }
    const std::uint64_t warfare_commander = mission.officer_in_tactical_command;
    const std::uint64_t grantor = mission.engagement_authority_grantor_id;
    if (warfare_commander != 0 && warfare_commander != source_id) {
        // Delegation under an external OTC requires explicit shooter authority-holder
        // binding and, when a grantor entity is specified, grantor == OTC.
        if (grantor != 0) {
            return grantor == warfare_commander && authority_holder == source_id;
        }
        return authority_holder == source_id;
    }
    // Maintained naval mission-command release requires an explicit authority identity
    // bound to the shooter (either as holder or as the declared OTC); all-zero fails closed.
    return authority_holder == source_id || warfare_commander == source_id;
}

inline bool evaluate(MissionCommand &mission, flecs::world world, const TrackDatabase &database,
                     const ContactList *contacts, const NavalWeaponSystem &weapons,
                     double current_time, std::uint64_t source_id) {
    if (!mission.active || !is_naval_weapon_command(mission.command_code)) {
        return false;
    }
    if (mission.weapon_release_consumed) {
        return false;
    }
    if (!mission.authorization_to_fire || !naval_roe_allows_release(mission.roe_state) ||
        !mission_authority_allows_source(mission, source_id)) {
        mission.threat_state = kThreatUnknown;
        return false;
    }
    const NavalWeaponType type = weapon_type_for_command(mission.command_code);
    if (type == NavalWeaponType::Unknown) {
        mission.threat_state = kThreatUnknown;
        return false;
    }

    const SystemTrack *selected =
        select_target(world, database, contacts, mission, source_id, &weapons, current_time);
    if (selected == nullptr) {
        // Preserve any explicit mission.assigned_target_id so a rejected pulse
        // does not silently turn into automatic retargeting on the next tick.
        mission.threat_state = kThreatUnknown;
        return false;
    }

    mission.assigned_target_id = selected->entity_id;
    mission.assigned_target_track_id = selected->track_id;
    mission.assigned_target_source_id = source_id;
    mission.assigned_target_snapshot_time_s = current_time;
    mission.threat_state = threat_state_for(*selected, mission.command_code);
    // Surface the selected tactical target through the existing MissionCommand
    // contract; the release service remains the sole owner of mount consumption.
    return mount_ready_for(weapons, type, current_time, selected->range);
}

inline bool evaluate(MissionCommand &mission, flecs::world world, const TrackDatabase &database,
                     const ContactList &contacts, const NavalWeaponSystem &weapons,
                     double current_time, std::uint64_t source_id) {
    return evaluate(mission, world, database, &contacts, weapons, current_time, source_id);
}

} // namespace naval_fire_control

inline void register_naval_mission_weapon_release_system(flecs::world &ecs) {
    // Immediate execution keeps weapon release, proximity-hit entity staging,
    // and target destruction out of Flecs deferred mode so geometric damage
    // and engagement snapshots see committed ECS state on the same tick.
    ecs.system<MissionCommand, const TrackDatabase, NavalWeaponSystem, const ContactList *>(
           "NavalMissionWeaponRelease")
        .kind(flecs::OnUpdate)
        .immediate()
        .run([](flecs::iter &it) {
            struct PendingRelease {
                flecs::entity entity;
                int command_code = 0;
            };
            std::vector<PendingRelease> pending_releases;
            const ecs_world_info_t *info = ecs_get_world_info(it.world().c_ptr());
            const double current_time = info ? static_cast<double>(info->world_time_total) : 0.0;

            while (it.next()) {
                auto missions = it.field<MissionCommand>(0);
                auto track_dbs = it.field<const TrackDatabase>(1);
                auto weapon_systems = it.field<NavalWeaponSystem>(2);
                const ContactList *contact_lists =
                    it.is_set(3) ? &it.field_at<const ContactList>(3, 0) : nullptr;
                for (auto i : it) {
                    flecs::entity e = it.entity(i);
                    MissionCommand &mission = missions[i];
                    const ContactList *contacts_ptr = contact_lists ? &contact_lists[i] : nullptr;
                    const bool ready = naval_fire_control::evaluate(
                        mission, it.world(), track_dbs[i], contacts_ptr, weapon_systems[i],
                        current_time, static_cast<std::uint64_t>(e.id()));
                    if (naval_fire_control::is_naval_weapon_command(mission.command_code) &&
                        mission.active) {
                        set_mission_command_naval_projection(e, mission);
                    }
                    if (ready) {
                        pending_releases.push_back({e, mission.command_code});
                    }
                }
            }

            if (pending_releases.empty()) {
                return;
            }
            const WeaponReleaseServiceRef *service_ref = it.world().get<WeaponReleaseServiceRef>();
            if (service_ref == nullptr || service_ref->service == nullptr) {
                return;
            }
            for (const auto &entry : pending_releases) {
                if (!entry.entity.is_alive()) {
                    continue;
                }
                bool released = false;
                if (entry.command_code == kMissionCommandCodeNavalAreaAirDefense) {
                    released = service_ref->service->fire_naval_missile_from_mission_command(
                        static_cast<std::uint64_t>(entry.entity.id()));
                } else {
                    released = service_ref->service->fire_naval_weapon_from_mission_command(
                        static_cast<std::uint64_t>(entry.entity.id()));
                }
                if (released && entry.entity.is_alive()) {
                    if (MissionCommand *mission = entry.entity.get_mut<MissionCommand>()) {
                        mission->weapon_release_consumed = true;
                        set_mission_command_naval_projection(entry.entity, *mission);
                    }
                }
            }
        });
}
