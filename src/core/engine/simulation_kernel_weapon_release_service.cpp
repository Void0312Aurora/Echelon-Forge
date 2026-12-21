#include "simulation_kernel_weapon_release_service.h"
#include "simulation_kernel_missile_tuning.h"

#include "core/interfaces/engagement_event_recorder.h"
#include "core/interfaces/engagement_launch_recorder.h"

#include "components/basic/tags.h"
#include "components/combat/scoring.h"
#include "components/combat/common/damage_common.h"
#include "components/combat/health.h"
#include "components/combat/common/weapon_common.h"
#include "components/domains/naval/combat/weapon_naval.h"
#include "components/domains/ground/combat/weapon_ground.h"
#include "components/domains/ground/ground_capabilities.h"
#include "components/command/mission_command.h"
#include "components/command/pilot_action.h"
#include "components/physics/dynamics.h"
#include "components/physics/forces.h"
#include "components/systems/logistics.h"
#include "components/systems/sensor.h"
#include "components/systems/track_management.h"
#include "content/unit_definition.h"
#include "core/interfaces/stable_entity_identity.h"
#include "core/interfaces/stochastic_draw.h"
#include "core/interfaces/environment_model.h"
#include "core/interfaces/unit_factory.h"
#include "models/weapons/missile_guidance_types.h"
#include "models/weapons/naval_weapon_mounts.h"
#include "systems/domains/ground/direct_fire_line_of_sight.h"

#include <spdlog/spdlog.h>

#include <algorithm>
#include <charconv>
#include <cmath>
#include <cstdint>
#include <limits>
#include <optional>
#include <string>
#include <string_view>
#include <utility>

namespace {
// Weapon-release admission consumes the shared capability projection, not a
// naval response profile or an ammunition-derived damage-control heuristic.
bool platform_can_release_weapons(flecs::entity platform) {
    if (const auto *health = platform.get<Health>(); health && health->current_hp <= 0.0) {
        return false;
    }
    const auto *damage = platform.get<PlatformDamageState>();
    return !damage ||
           (!damage->mission_kill && damage->loss_state != PlatformLossState::Lost &&
            std::isfinite(damage->mission_capability) && damage->mission_capability > 0.25);
}

bool same_known_combat_side(flecs::entity attacker, flecs::entity target) {
    const auto *a = attacker.get<Alliance>();
    const auto *b = target.get<Alliance>();
    // Preserve the existing neutral/unknown admission behavior; neither is a
    // positive friendly identification. Explicit self-targeting is separate.
    return a && b && a->side != Side::Unknown && a->side != Side::Neutral && a->side == b->side;
}

bool contact_matches_target_id(const ContactList *contacts, uint64_t target_id) {
    if (!contacts || target_id == 0) {
        return false;
    }
    for (const auto &c : contacts->contacts) {
        if (c.target_id == target_id) {
            return true;
        }
    }
    return false;
}

const Detection *find_contact_by_target_id(const ContactList *contacts, uint64_t target_id) {
    if (!contacts || target_id == 0) {
        return nullptr;
    }
    for (const auto &c : contacts->contacts) {
        if (c.target_id == target_id) {
            return &c;
        }
    }
    return nullptr;
}

const SystemTrack *find_tactical_track_by_target_id(const TrackDatabase *tracks,
                                                    std::uint64_t target_id) {
    if (!tracks || target_id == 0) {
        return nullptr;
    }
    for (const auto &track : tracks->tracks) {
        if (track.entity_id == target_id && track_is_tactically_usable(track)) {
            return &track;
        }
    }
    return nullptr;
}

bool entity_is_missile(flecs::world &world, uint64_t entity_id) {
    const auto entity = world.entity(entity_id);
    if (!entity.is_alive()) {
        return false;
    }
    const KeyEntity *key = entity.get<KeyEntity>();
    return entity.has<Missile>() || (key && key->type == UnitType::Missile);
}

bool entity_is_aircraft(flecs::world &world, uint64_t entity_id) {
    const auto entity = world.entity(entity_id);
    if (!entity.is_alive()) {
        return false;
    }
    const KeyEntity *key = entity.get<KeyEntity>();
    return key && key->type == UnitType::Aircraft;
}

bool entity_is_submarine(flecs::world &world, uint64_t entity_id) {
    const auto entity = world.entity(entity_id);
    if (!entity.is_alive()) {
        return false;
    }
    const KeyEntity *key = entity.get<KeyEntity>();
    return key && key->type == UnitType::Submarine;
}

bool entity_is_surface_ship(flecs::world &world, uint64_t entity_id) {
    const auto entity = world.entity(entity_id);
    if (!entity.is_alive()) {
        return false;
    }
    const KeyEntity *key = entity.get<KeyEntity>();
    return key && key->type == UnitType::Ship;
}

bool entity_is_surface_target(flecs::world &world, uint64_t entity_id) {
    const auto entity = world.entity(entity_id);
    if (!entity.is_alive()) {
        return false;
    }
    const KeyEntity *key = entity.get<KeyEntity>();
    return key && (key->type == UnitType::Ship || key->type == UnitType::Submarine);
}

bool naval_target_matches_mount_domain(flecs::world &world, uint64_t target_id,
                                       const std::string &target_domain) {
    if (target_domain.empty()) {
        return true;
    }
    if (target_domain == "air") {
        return entity_is_missile(world, target_id) || entity_is_aircraft(world, target_id);
    }
    if (target_domain == "missile") {
        // CIWS mounts primarily intercept incoming missiles, while direct-fire
        // engagement also admits close-in air and surface craft (never submerged subs).
        return entity_is_missile(world, target_id) || entity_is_aircraft(world, target_id) ||
               entity_is_surface_ship(world, target_id);
    }
    if (target_domain == "surface") {
        return entity_is_surface_target(world, target_id);
    }
    if (target_domain == "subsurface") {
        return entity_is_submarine(world, target_id);
    }
    return false;
}

bool naval_roe_allows_release(int roe_state) {
    // Maintained naval mission-command release fails closed unless ROE is explicitly Engage.
    return roe_state == kNavalRoeEngage;
}

int sensor_type_for_track_source(TrackSource source) {
    switch (source) {
    case TrackSource::Radar:
        return static_cast<int>(SensorType::Radar);
    case TrackSource::RWR:
        return static_cast<int>(SensorType::RWR);
    case TrackSource::DataLink:
    case TrackSource::Fused:
        return static_cast<int>(SensorType::MIDS);
    case TrackSource::Sonar:
        return static_cast<int>(SensorType::Sonar);
    case TrackSource::None:
    default:
        return static_cast<int>(SensorType::Radar);
    }
}

bool entity_is_ground(flecs::world &world, uint64_t entity_id) {
    const auto entity = world.entity(entity_id);
    if (!entity.is_alive()) {
        return false;
    }
    const KeyEntity *key = entity.get<KeyEntity>();
    return key && key->type == UnitType::Ground;
}

// Non-naval compatibility seam for ground direct-fire and air pilot-action mission commands,
// which do not populate naval OTC/holder identity fields yet.
bool mission_authority_matches_shooter_legacy_compatible(const MissionCommand *mission,
                                                         uint64_t shooter_id) {
    if (!mission || !mission->active || shooter_id == 0) {
        return false;
    }
    const uint64_t authority_holder = mission->engagement_authority_holder_id;
    return authority_holder == 0 || authority_holder == shooter_id;
}

// Maintained naval mission-command authority contract: fails closed when authority identity is
// omitted (all-zero) or when delegation under an external OTC lacks valid holder/grantor binding.
bool naval_mission_authority_matches_shooter(const MissionCommand *mission, uint64_t shooter_id) {
    if (!mission || !mission->active || shooter_id == 0) {
        return false;
    }
    const uint64_t authority_holder = mission->engagement_authority_holder_id;
    if (authority_holder != 0 && authority_holder != shooter_id) {
        return false;
    }
    const uint64_t warfare_commander = mission->officer_in_tactical_command;
    const uint64_t grantor = mission->engagement_authority_grantor_id;
    if (warfare_commander != 0 && warfare_commander != shooter_id) {
        if (grantor != 0) {
            return grantor == warfare_commander && authority_holder == shooter_id;
        }
        return authority_holder == shooter_id;
    }
    return authority_holder == shooter_id || warfare_commander == shooter_id;
}

bool mission_explicit_release_target_available(const MissionCommand *mission,
                                               const ContactList *contacts, uint64_t shooter_id) {
    if (!mission || !mission->active || !mission->authorization_to_fire ||
        mission->assigned_target_id == 0) {
        return false;
    }
    if (!mission_authority_matches_shooter_legacy_compatible(mission, shooter_id)) {
        return false;
    }
    return contact_matches_target_id(contacts, mission->assigned_target_id);
}

bool release_target_available(flecs::entity shooter, flecs::entity target) {
    return target.is_alive() && target.has<StableEntitySerial>() && shooter.id() != target.id() &&
           !same_known_combat_side(shooter, target);
}

uint64_t select_naval_mission_target_id(flecs::world &world, flecs::entity shooter,
                                        const TrackDatabase *tracks, const ContactList *contacts,
                                        const MissionCommand *mission,
                                        bool (*predicate)(flecs::world &, uint64_t),
                                        bool allow_track_without_contact = false) {
    if (!tracks || !predicate || (!contacts && !allow_track_without_contact)) {
        return 0;
    }
    const auto track_has_support = [&](const SystemTrack &track) {
        if (!track_is_tactically_usable(track) || track.classification != TrackClass::Hostile) {
            return false;
        }
        if (contacts && find_contact_by_target_id(contacts, track.entity_id) != nullptr) {
            return true;
        }
        if (!allow_track_without_contact) {
            return false;
        }
        return track.main_source == TrackSource::DataLink ||
               track.main_source == TrackSource::Fused || track.main_source == TrackSource::Sonar;
    };
    if (mission && mission->assigned_target_id != 0) {
        // An explicit assignment is an authority decision and must never fall
        // through to substitute a different target if it is unavailable or invalid.
        const SystemTrack *assigned_track =
            find_tactical_track_by_target_id(tracks, mission->assigned_target_id);
        if (!assigned_track || !track_has_support(*assigned_track)) {
            return 0;
        }
        const auto assigned_target = world.entity(mission->assigned_target_id);
        return release_target_available(shooter, assigned_target) &&
                       predicate(world, mission->assigned_target_id)
                   ? mission->assigned_target_id
                   : 0;
    }

    const SystemTrack *best = nullptr;
    for (const auto &track : tracks->tracks) {
        if (track.entity_id == 0 || !track_has_support(track) ||
            !release_target_available(shooter, world.entity(track.entity_id)) ||
            !predicate(world, track.entity_id)) {
            continue;
        }
        if (best == nullptr || track.range < best->range ||
            (track.range == best->range && track.track_id < best->track_id)) {
            best = &track;
        }
    }
    return best ? best->entity_id : 0;
}

double default_propellant_mass_kg(double total_mass_kg) {
    const double scaled = total_mass_kg * MissileGuidanceDefaults::kPropellantMassFraction;
    return std::clamp(
        scaled, MissileGuidanceDefaults::kMinPropellantMassKg,
        std::max(MissileGuidanceDefaults::kMinPropellantMassKg, total_mass_kg * 0.55));
}

double default_reference_area_m2() {
    return MissileGuidanceDefaults::kReferenceAreaM2;
}

double fallback_max_lateral_g(double turn_rate_deg_s) {
    return std::clamp(12.0 + 0.4 * std::max(0.0, turn_rate_deg_s), 12.0, 35.0);
}

double default_boost_thrust_n(double total_mass_kg, double max_speed_mps,
                              double current_speed_mps) {
    const double delta_v = std::max(200.0, max_speed_mps - current_speed_mps);
    const double nominal_accel = delta_v / std::max(0.5, MissileGuidanceDefaults::kBoostTimeS);
    return std::max(15000.0, total_mass_kg * nominal_accel * 1.10);
}

double default_sustain_thrust_n(double boost_thrust_n) {
    return boost_thrust_n * 0.35;
}

double finite_or_default(double value, double fallback) {
    return std::isfinite(value) ? value : fallback;
}

double positive_or_default(double value, double fallback) {
    return (std::isfinite(value) && value > 0.0) ? value : fallback;
}

double nonnegative_or_default(double value, double fallback) {
    return (std::isfinite(value) && value >= 0.0) ? value : fallback;
}

bool has_explicit_global_missile_tuning(const MissileTuning &tuning) {
    return std::isfinite(tuning.max_speed) || std::isfinite(tuning.turn_rate) ||
           std::isfinite(tuning.fuse_distance) || std::isfinite(tuning.damage) ||
           std::isfinite(tuning.seeker_fov_deg) || std::isfinite(tuning.seeker_lock_range) ||
           std::isfinite(tuning.guidance_delay_s) ||
           std::isfinite(tuning.guidance_update_period_s) ||
           std::isfinite(tuning.max_flight_time_s) || std::isfinite(tuning.nav_gain) ||
           tuning.pn_los_rate_source >= 0 || tuning.target_kinematics_estimator >= 0 ||
           tuning.capture_guidance_mode >= 0 || std::isfinite(tuning.target_tracker_alpha) ||
           std::isfinite(tuning.target_tracker_beta) ||
           std::isfinite(tuning.target_tracker_gamma) || std::isfinite(tuning.sensor_max_range) ||
           std::isfinite(tuning.sensor_fov_deg) || std::isfinite(tuning.sensor_scan_period) ||
           std::isfinite(tuning.sensor_detection_prob) ||
           std::isfinite(tuning.sensor_bearing_noise_std) ||
           std::isfinite(tuning.sensor_range_noise_std) ||
           std::isfinite(tuning.sensor_track_memory_s) || tuning.seeker_type >= 0 ||
           std::isfinite(tuning.seeker_activation_range_m) ||
           std::isfinite(tuning.seeker_gimbal_limit_deg) || std::isfinite(tuning.seeker_ifov_deg) ||
           std::isfinite(tuning.bearing_filter_tau_s) ||
           std::isfinite(tuning.elevation_filter_tau_s) ||
           std::isfinite(tuning.range_filter_tau_s) || std::isfinite(tuning.track_break_time_s) ||
           std::isfinite(tuning.boost_time_s) || std::isfinite(tuning.sustain_time_s) ||
           std::isfinite(tuning.boost_thrust_n) || std::isfinite(tuning.sustain_thrust_n) ||
           std::isfinite(tuning.reference_area_m2) || std::isfinite(tuning.cd0_subsonic) ||
           std::isfinite(tuning.cd0_supersonic) || std::isfinite(tuning.induced_drag_k) ||
           !tuning.cd0_mach_breakpoints.empty() || !tuning.cd0_mach_values.empty() ||
           !tuning.induced_drag_k_mach_breakpoints.empty() ||
           !tuning.induced_drag_k_mach_values.empty() || std::isfinite(tuning.propellant_mass_kg) ||
           std::isfinite(tuning.max_lateral_g) || std::isfinite(tuning.autopilot_tau_s) ||
           std::isfinite(tuning.autopilot_damping) ||
           (tuning.autopilot_order >= 1 &&
            (tuning.has_autopilot_order_override() || tuning.autopilot_order != 1)) ||
           std::isfinite(tuning.max_accel_response_g_per_s) ||
           std::isfinite(tuning.mach_transonic_start) || std::isfinite(tuning.mach_transonic_end) ||
           std::isfinite(tuning.cd0_power_on_ratio) || std::isfinite(tuning.min_launch_range_m) ||
           std::isfinite(tuning.max_launch_off_boresight_deg) || tuning.lobl_required ||
           tuning.midcourse_datalink_supported || tuning.use_kalman_seeker ||
           tuning.explicit_overrides != 0 || std::isfinite(tuning.apn_target_accel_gain) ||
           std::isfinite(tuning.seeker_decoy_rejection) ||
           std::isfinite(tuning.seeker_resolution_cell_m) || tuning.has_warhead_profile ||
           tuning.has_fuze_profile;
}

std::string naval_weapon_type_name(NavalWeaponType weapon_type) {
    switch (weapon_type) {
    case NavalWeaponType::VlsSam:
        return "naval:vls_sam";
    case NavalWeaponType::DeckGun:
        return "naval:deck_gun";
    case NavalWeaponType::Ciws:
        return "naval:ciws";
    case NavalWeaponType::Torpedo:
        return "naval:torpedo";
    case NavalWeaponType::Unknown:
        break;
    }
    return "naval:unknown";
}

MissileTuning to_runtime_missile_tuning(const MissileTuningDefinition &src) {
    MissileTuning out{};
    out.max_speed = src.max_speed;
    out.turn_rate = src.turn_rate;
    out.fuse_distance = src.fuse_distance;
    out.damage = src.damage;
    out.seeker_fov_deg = src.seeker_fov_deg;
    out.seeker_lock_range = src.seeker_lock_range;
    out.guidance_delay_s = src.guidance_delay_s;
    out.guidance_update_period_s = src.guidance_update_period_s;
    out.max_flight_time_s = src.max_flight_time_s;
    out.nav_gain = src.nav_gain;
    out.pn_los_rate_source = src.pn_los_rate_source;
    out.target_kinematics_estimator = src.target_kinematics_estimator;
    out.capture_guidance_mode = src.capture_guidance_mode;
    out.target_tracker_alpha = src.target_tracker_alpha;
    out.target_tracker_beta = src.target_tracker_beta;
    out.target_tracker_gamma = src.target_tracker_gamma;
    out.apn_target_accel_gain = src.apn_target_accel_gain;
    out.sensor_max_range = src.sensor_max_range;
    out.sensor_fov_deg = src.sensor_fov_deg;
    out.sensor_scan_period = src.sensor_scan_period;
    out.sensor_detection_prob = src.sensor_detection_prob;
    out.sensor_bearing_noise_std = src.sensor_bearing_noise_std;
    out.sensor_range_noise_std = src.sensor_range_noise_std;
    out.sensor_track_memory_s = src.sensor_track_memory_s;
    out.seeker_type = src.seeker_type;
    out.seeker_activation_range_m = src.seeker_activation_range_m;
    out.seeker_gimbal_limit_deg = src.seeker_gimbal_limit_deg;
    out.seeker_ifov_deg = src.seeker_ifov_deg;
    out.bearing_filter_tau_s = src.bearing_filter_tau_s;
    out.elevation_filter_tau_s = src.elevation_filter_tau_s;
    out.range_filter_tau_s = src.range_filter_tau_s;
    out.track_break_time_s = src.track_break_time_s;
    out.boost_time_s = src.boost_time_s;
    out.sustain_time_s = src.sustain_time_s;
    out.boost_thrust_n = src.boost_thrust_n;
    out.sustain_thrust_n = src.sustain_thrust_n;
    out.reference_area_m2 = src.reference_area_m2;
    out.cd0_subsonic = src.cd0_subsonic;
    out.cd0_supersonic = src.cd0_supersonic;
    out.induced_drag_k = src.induced_drag_k;
    out.cd0_mach_breakpoints = src.cd0_mach_breakpoints;
    out.cd0_mach_values = src.cd0_mach_values;
    out.induced_drag_k_mach_breakpoints = src.induced_drag_k_mach_breakpoints;
    out.induced_drag_k_mach_values = src.induced_drag_k_mach_values;
    out.propellant_mass_kg = src.propellant_mass_kg;
    out.max_lateral_g = src.max_lateral_g;
    out.autopilot_tau_s = src.autopilot_tau_s;
    out.autopilot_damping = src.autopilot_damping;
    out.autopilot_order = src.autopilot_order;
    out.max_accel_response_g_per_s = src.max_accel_response_g_per_s;
    out.mach_transonic_start = src.mach_transonic_start;
    out.mach_transonic_end = src.mach_transonic_end;
    out.cd0_power_on_ratio = src.cd0_power_on_ratio;
    out.min_launch_range_m = src.min_launch_range_m;
    out.max_launch_off_boresight_deg = src.max_launch_off_boresight_deg;
    out.lobl_required = src.lobl_required;
    out.midcourse_datalink_supported = src.midcourse_datalink_supported;
    out.use_kalman_seeker = src.use_kalman_seeker;
    out.seeker_decoy_rejection = src.seeker_decoy_rejection;
    out.seeker_resolution_cell_m = src.seeker_resolution_cell_m;
    out.warhead_profile = src.warhead_profile;
    out.has_warhead_profile = src.has_warhead_profile;
    out.fuze_profile = src.fuze_profile;
    out.has_fuze_profile = src.has_fuze_profile;
    return out;
}

void overlay_missile_tuning(MissileTuning *base, const MissileTuning &overlay) {
    if (!base) {
        return;
    }
    if (std::isfinite(overlay.max_speed)) base->max_speed = overlay.max_speed;
    if (std::isfinite(overlay.turn_rate)) base->turn_rate = overlay.turn_rate;
    if (std::isfinite(overlay.fuse_distance)) base->fuse_distance = overlay.fuse_distance;
    if (std::isfinite(overlay.damage)) base->damage = overlay.damage;
    if (std::isfinite(overlay.seeker_fov_deg)) base->seeker_fov_deg = overlay.seeker_fov_deg;
    if (std::isfinite(overlay.seeker_lock_range))
        base->seeker_lock_range = overlay.seeker_lock_range;
    if (std::isfinite(overlay.guidance_delay_s)) base->guidance_delay_s = overlay.guidance_delay_s;
    if (std::isfinite(overlay.guidance_update_period_s))
        base->guidance_update_period_s = overlay.guidance_update_period_s;
    if (std::isfinite(overlay.max_flight_time_s))
        base->max_flight_time_s = overlay.max_flight_time_s;
    if (std::isfinite(overlay.nav_gain)) base->nav_gain = overlay.nav_gain;
    if (overlay.pn_los_rate_source >= 0) base->pn_los_rate_source = overlay.pn_los_rate_source;
    if (overlay.target_kinematics_estimator >= 0)
        base->target_kinematics_estimator = overlay.target_kinematics_estimator;
    if (overlay.capture_guidance_mode >= 0)
        base->capture_guidance_mode = overlay.capture_guidance_mode;
    if (std::isfinite(overlay.target_tracker_alpha))
        base->target_tracker_alpha = overlay.target_tracker_alpha;
    if (std::isfinite(overlay.target_tracker_beta))
        base->target_tracker_beta = overlay.target_tracker_beta;
    if (std::isfinite(overlay.target_tracker_gamma))
        base->target_tracker_gamma = overlay.target_tracker_gamma;
    if (std::isfinite(overlay.apn_target_accel_gain))
        base->apn_target_accel_gain = overlay.apn_target_accel_gain;
    if (std::isfinite(overlay.seeker_decoy_rejection))
        base->seeker_decoy_rejection = overlay.seeker_decoy_rejection;
    if (std::isfinite(overlay.seeker_resolution_cell_m))
        base->seeker_resolution_cell_m = overlay.seeker_resolution_cell_m;
    if (std::isfinite(overlay.sensor_max_range)) base->sensor_max_range = overlay.sensor_max_range;
    if (std::isfinite(overlay.sensor_fov_deg)) base->sensor_fov_deg = overlay.sensor_fov_deg;
    if (std::isfinite(overlay.sensor_scan_period))
        base->sensor_scan_period = overlay.sensor_scan_period;
    if (std::isfinite(overlay.sensor_detection_prob))
        base->sensor_detection_prob = overlay.sensor_detection_prob;
    if (std::isfinite(overlay.sensor_bearing_noise_std))
        base->sensor_bearing_noise_std = overlay.sensor_bearing_noise_std;
    if (std::isfinite(overlay.sensor_range_noise_std))
        base->sensor_range_noise_std = overlay.sensor_range_noise_std;
    if (std::isfinite(overlay.sensor_track_memory_s))
        base->sensor_track_memory_s = overlay.sensor_track_memory_s;
    if (overlay.seeker_type >= 0) base->seeker_type = overlay.seeker_type;
    if (std::isfinite(overlay.seeker_activation_range_m))
        base->seeker_activation_range_m = overlay.seeker_activation_range_m;
    if (std::isfinite(overlay.seeker_gimbal_limit_deg))
        base->seeker_gimbal_limit_deg = overlay.seeker_gimbal_limit_deg;
    if (std::isfinite(overlay.seeker_ifov_deg)) base->seeker_ifov_deg = overlay.seeker_ifov_deg;
    if (std::isfinite(overlay.bearing_filter_tau_s))
        base->bearing_filter_tau_s = overlay.bearing_filter_tau_s;
    if (std::isfinite(overlay.elevation_filter_tau_s))
        base->elevation_filter_tau_s = overlay.elevation_filter_tau_s;
    if (std::isfinite(overlay.range_filter_tau_s))
        base->range_filter_tau_s = overlay.range_filter_tau_s;
    if (std::isfinite(overlay.track_break_time_s))
        base->track_break_time_s = overlay.track_break_time_s;
    if (std::isfinite(overlay.boost_time_s)) base->boost_time_s = overlay.boost_time_s;
    if (std::isfinite(overlay.sustain_time_s)) base->sustain_time_s = overlay.sustain_time_s;
    if (std::isfinite(overlay.boost_thrust_n)) base->boost_thrust_n = overlay.boost_thrust_n;
    if (std::isfinite(overlay.sustain_thrust_n)) base->sustain_thrust_n = overlay.sustain_thrust_n;
    if (std::isfinite(overlay.reference_area_m2))
        base->reference_area_m2 = overlay.reference_area_m2;
    if (std::isfinite(overlay.cd0_subsonic)) base->cd0_subsonic = overlay.cd0_subsonic;
    if (std::isfinite(overlay.cd0_supersonic)) base->cd0_supersonic = overlay.cd0_supersonic;
    if (std::isfinite(overlay.induced_drag_k)) base->induced_drag_k = overlay.induced_drag_k;
    if (!overlay.cd0_mach_breakpoints.empty()) {
        base->cd0_mach_breakpoints = overlay.cd0_mach_breakpoints;
    }
    if (!overlay.cd0_mach_values.empty()) {
        base->cd0_mach_values = overlay.cd0_mach_values;
    }
    if (!overlay.induced_drag_k_mach_breakpoints.empty()) {
        base->induced_drag_k_mach_breakpoints = overlay.induced_drag_k_mach_breakpoints;
    }
    if (!overlay.induced_drag_k_mach_values.empty()) {
        base->induced_drag_k_mach_values = overlay.induced_drag_k_mach_values;
    }
    if (std::isfinite(overlay.propellant_mass_kg))
        base->propellant_mass_kg = overlay.propellant_mass_kg;
    if (std::isfinite(overlay.max_lateral_g)) base->max_lateral_g = overlay.max_lateral_g;
    if (std::isfinite(overlay.autopilot_tau_s)) base->autopilot_tau_s = overlay.autopilot_tau_s;
    if (std::isfinite(overlay.autopilot_damping))
        base->autopilot_damping = overlay.autopilot_damping;
    if (overlay.autopilot_order >= 1 &&
        (overlay.has_autopilot_order_override() || overlay.autopilot_order != 1)) {
        base->autopilot_order = overlay.autopilot_order;
    }
    if (std::isfinite(overlay.max_accel_response_g_per_s))
        base->max_accel_response_g_per_s = overlay.max_accel_response_g_per_s;
    if (std::isfinite(overlay.mach_transonic_start))
        base->mach_transonic_start = overlay.mach_transonic_start;
    if (std::isfinite(overlay.mach_transonic_end))
        base->mach_transonic_end = overlay.mach_transonic_end;
    if (std::isfinite(overlay.cd0_power_on_ratio))
        base->cd0_power_on_ratio = overlay.cd0_power_on_ratio;
    if (std::isfinite(overlay.min_launch_range_m))
        base->min_launch_range_m = overlay.min_launch_range_m;
    if (std::isfinite(overlay.max_launch_off_boresight_deg))
        base->max_launch_off_boresight_deg = overlay.max_launch_off_boresight_deg;
    if (overlay.has_lobl_required_override() || overlay.lobl_required) {
        base->lobl_required = overlay.lobl_required;
    }
    if (overlay.has_midcourse_datalink_override() || overlay.midcourse_datalink_supported) {
        base->midcourse_datalink_supported = overlay.midcourse_datalink_supported;
    }
    if (overlay.has_kalman_seeker_override() || overlay.use_kalman_seeker) {
        base->use_kalman_seeker = overlay.use_kalman_seeker;
    }
    if (overlay.has_fuze_profile) {
        base->fuze_profile = overlay.fuze_profile;
        base->has_fuze_profile = true;
        if (std::isfinite(overlay.fuze_profile.trigger_radius_m)) {
            base->fuse_distance = overlay.fuze_profile.trigger_radius_m;
        }
    }
    if (overlay.has_warhead_profile) {
        base->warhead_profile = overlay.warhead_profile;
        base->has_warhead_profile = true;
        if (std::isfinite(overlay.warhead_profile.lethal_radius_m)) {
            base->fuse_distance = overlay.warhead_profile.lethal_radius_m;
        }
        if (std::isfinite(overlay.warhead_profile.damage_scalar)) {
            base->damage = overlay.warhead_profile.damage_scalar;
        }
    }
}

struct MunitionStoreIdentity {
    std::string platform_definition_name;
    std::size_t store_index = 0;
};

std::optional<MunitionStoreIdentity>
platform_definition_name_from_munition_name(const char *munition_name, int station_id) {
    if (!munition_name || station_id <= 0) {
        return std::nullopt;
    }
    const std::string suffix = "_Stn_" + std::to_string(station_id);
    const std::string full_name = munition_name;
    if (full_name.size() <= suffix.size()) {
        return std::nullopt;
    }
    const std::size_t suffix_pos = full_name.rfind(suffix);
    if (suffix_pos == std::string::npos || suffix_pos == 0) {
        return std::nullopt;
    }
    const std::string_view tail(full_name.data() + suffix_pos + suffix.size(),
                                full_name.size() - suffix_pos - suffix.size());
    std::size_t store_index = 0;
    if (!tail.empty()) {
        constexpr std::string_view store_prefix = "_Store_";
        if (!tail.starts_with(store_prefix)) {
            return std::nullopt;
        }
        std::size_t ordinal = 0;
        const char *begin = tail.data() + store_prefix.size();
        const char *end = tail.data() + tail.size();
        const auto [parsed_end, error] = std::from_chars(begin, end, ordinal);
        if (error != std::errc{} || parsed_end != end || ordinal == 0) {
            return std::nullopt;
        }
        store_index = ordinal - 1;
    }
    return MunitionStoreIdentity{full_name.substr(0, suffix_pos), store_index};
}

bool missile_launch_envelope_allows(const MissileTuning &tuning, const Detection &det) {
    if (std::isfinite(tuning.min_launch_range_m) && tuning.min_launch_range_m > 0.0 &&
        det.range < tuning.min_launch_range_m) {
        return false;
    }
    if (std::isfinite(tuning.max_launch_off_boresight_deg) &&
        tuning.max_launch_off_boresight_deg >= 0.0 &&
        std::abs(det.bearing) > tuning.max_launch_off_boresight_deg) {
        return false;
    }
    if (tuning.lobl_required && (!det.local_sensor_hit || det.range <= 0.0)) {
        return false;
    }
    return true;
}

} // namespace

SimulationKernelWeaponReleaseService::SimulationKernelWeaponReleaseService(
    flecs::world &ecs, IUnitFactory &unit_factory, MissileTuning &missile_tuning,
    SimulationKernelRngStream &rng, IEngagementLaunchRecorder &launch_recorder,
    IEngagementEventRecorder &damage_recorder, IWeaponReleaseDamageBridge &damage_bridge)
    : ecs_(ecs), unit_factory_(unit_factory), missile_tuning_(missile_tuning), rng_(rng),
      launch_recorder_(launch_recorder), damage_recorder_(damage_recorder),
      damage_bridge_(damage_bridge) {}

std::optional<SimulationKernelWeaponReleaseService::ResolvedMissileLaunchDefinition>
SimulationKernelWeaponReleaseService::resolve_missile_launch_definition(
    flecs::entity attacker, const PilotAction *pilot) const {
    if (!attacker.is_alive()) {
        return std::nullopt;
    }

    const int selected_station_id =
        (pilot && pilot->weapon_select_id > 0) ? pilot->weapon_select_id : 0;
    if (selected_station_id <= 0) {
        return std::nullopt;
    }

    ecs_iter_t it = ecs_children(ecs_.c_ptr(), attacker.id());
    while (ecs_children_next(&it)) {
        for (int i = 0; i < it.count; ++i) {
            const ecs_entity_t child_id = it.entities[i];
            auto child = ecs_.entity(child_id);
            const Munition *munition = child.get<Munition>();
            if (!munition || munition->is_fired) {
                continue;
            }

            const KeyEntity *child_key = child.get<KeyEntity>();
            if (!child_key || child_key->type != UnitType::Missile) {
                continue;
            }

            const auto munition_identity = platform_definition_name_from_munition_name(
                ecs_get_name(ecs_.c_ptr(), child_id), munition->station_id);
            if (!munition_identity.has_value()) {
                continue;
            }

            const UnitDefinition *platform_definition =
                unit_factory_.get_definition(munition_identity->platform_definition_name);
            if (!platform_definition) {
                continue;
            }

            const auto weapon_it = platform_definition->default_loadout.find(munition->station_id);
            if (weapon_it == platform_definition->default_loadout.end() ||
                munition_identity->store_index >= weapon_it->second.size()) {
                continue;
            }

            const std::string &weapon_name = weapon_it->second[munition_identity->store_index];
            const UnitDefinition *weapon_definition = unit_factory_.get_definition(weapon_name);
            if (!weapon_definition || weapon_definition->type != UnitType::Missile) {
                continue;
            }

            ResolvedMissileLaunchDefinition resolved{};
            resolved.munition_entity_id = static_cast<uint64_t>(child_id);
            resolved.platform_definition_name = munition_identity->platform_definition_name;
            resolved.weapon_definition_name = weapon_name;
            resolved.station_id = munition->station_id;
            resolved.platform_definition = platform_definition;
            resolved.weapon_definition = weapon_definition;

            if (munition->station_id == selected_station_id) {
                return resolved;
            }
        }
    }

    return std::nullopt;
}

flecs::entity SimulationKernelWeaponReleaseService::fire_missile(uint64_t attacker_id,
                                                                 uint64_t target_id) {
    auto attacker = ecs_.entity(attacker_id);
    if (!attacker.is_alive() || target_id == 0 || attacker_id == target_id) {
        return flecs::entity::null();
    }
    // Track memory may outlive its target. Reject before inventory, mount,
    // station, score, cooldown, or RNG state is touched.
    const auto missile_release_target = ecs_.entity(target_id);
    if (!missile_release_target.is_alive() || !missile_release_target.has<StableEntitySerial>() ||
        same_known_combat_side(attacker, missile_release_target) ||
        !platform_can_release_weapons(attacker)) {
        return flecs::entity::null();
    }

    const Transform *p = attacker.get<Transform>();
    const Velocity *v = attacker.get<Velocity>();
    const Alliance *side = attacker.get<Alliance>();
    Ammo *ammo = attacker.get_mut<Ammo>();
    WeaponCooldown *cooldown = attacker.get_mut<WeaponCooldown>();
    NavalWeaponSystem *naval_weapons = attacker.get_mut<NavalWeaponSystem>();
    Score *score = attacker.get_mut<Score>();
    const PilotAction *pilot = attacker.get<PilotAction>();

    if (!p || !v || !side) return flecs::entity::null();

    const ecs_world_info_t *info = ecs_get_world_info(ecs_.c_ptr());
    double current_time = info ? (double)info->world_time_total : 0.0;

    const bool has_naval_weapon_system = naval_weapons != nullptr;
    if (!has_naval_weapon_system && cooldown && cooldown->cooldown_s > 0.0 &&
        cooldown->last_fire_time >= 0.0) {
        if (current_time - cooldown->last_fire_time < cooldown->cooldown_s) {
            return flecs::entity::null();
        }
    }

    // Require an active contact or a tactically usable shared track on the target
    // to fire (prevents blind spam). A Naval VLS shooter may consume a fresh
    // DataLink/Fused track without a local sensor contact; this is the bounded
    // CEC-like relay seam, while non-naval callers remain contact-gated.
    const ContactList *contacts = attacker.get<ContactList>();
    const TrackDatabase *track_database = attacker.get<TrackDatabase>();
    bool has_track = false;
    Detection det{};
    if (contacts) {
        for (const auto &c : contacts->contacts) {
            if (c.target_id != target_id) continue;
            det = c;
            has_track = true;
            break;
        }
    }
    if (!has_track && naval_weapons && track_database) {
        for (const auto &track : track_database->tracks) {
            if (track.entity_id != target_id || !track_is_tactically_usable(track) ||
                (track.main_source != TrackSource::DataLink &&
                 track.main_source != TrackSource::Fused)) {
                continue;
            }
            det.target_id = track.entity_id;
            det.range = track.range;
            det.bearing = track.azimuth;
            det.elevation = track.elevation;
            det.closing_speed = 0.0;
            det.signal_strength = track.confidence;
            det.snr_db = 0.0;
            det.detection_prob_used = 1.0;
            det.measured_vr = 0.0;
            det.sensor_type = sensor_type_for_track_source(track.main_source);
            det.local_sensor_hit = false;
            det.timestamp = current_time;
            has_track = true;
            break;
        }
    }
    if (!has_track) {
        return flecs::entity::null();
    }

    const auto resolved_launch_definition = resolve_missile_launch_definition(attacker, pilot);
    MissileTuning resolved_tuning{};
    double missile_total_mass_kg = 80.0;
    if (resolved_launch_definition.has_value() && resolved_launch_definition->weapon_definition) {
        const UnitDefinition &weapon_definition = *resolved_launch_definition->weapon_definition;
        missile_total_mass_kg =
            std::max(1.0, weapon_definition.mass_kg > 0.0 ? weapon_definition.mass_kg : 80.0);
        if (weapon_definition.has_missile_tuning) {
            resolved_tuning = to_runtime_missile_tuning(weapon_definition.missile_tuning);
        }
    }
    if (has_explicit_global_missile_tuning(missile_tuning_)) {
        overlay_missile_tuning(&resolved_tuning, missile_tuning_);
    }
    const auto authored_decoy_field_is_valid = [](double value, double minimum, double maximum) {
        return std::isnan(value) || (std::isfinite(value) && value >= minimum && value <= maximum);
    };
    if (!authored_decoy_field_is_valid(resolved_tuning.seeker_decoy_rejection, 0.0, 1.0) ||
        !authored_decoy_field_is_valid(resolved_tuning.seeker_resolution_cell_m, 0.0,
                                       std::numeric_limits<double>::max())) {
        spdlog::warn("fire_missile rejected invalid authored decoy discrimination tuning");
        return flecs::entity::null();
    }
    if (!missile_launch_envelope_allows(resolved_tuning, det)) {
        return flecs::entity::null();
    }

    NavalWeaponMountDefinition *vls_mount = nullptr;
    if (naval_weapons) {
        const auto *target_pos = missile_release_target.get<Transform>();
        if (!target_pos || !std::isfinite(det.range) || det.range < 0.0) {
            return flecs::entity::null();
        }
        const double actual_range =
            std::hypot(target_pos->x - p->x, target_pos->y - p->y, target_pos->z - p->z);
        if (!std::isfinite(actual_range)) {
            return flecs::entity::null();
        }
        const double required_range_m = std::max(actual_range, det.range);
        vls_mount = naval_weapon_mounts::select_ready_vls_mount(naval_weapons, current_time,
                                                                required_range_m);
        if (!vls_mount) {
            spdlog::warn("Attacker {} has no ready VLS-SAM mount for range {:.1f} m.", attacker_id,
                         required_range_m);
            return flecs::entity::null();
        }
        if (!std::isfinite(vls_mount->engagement_range_m) || vls_mount->engagement_range_m <= 0.0 ||
            actual_range > vls_mount->engagement_range_m ||
            det.range > vls_mount->engagement_range_m) {
            return flecs::entity::null();
        }
        if (!naval_weapon_mounts::consume_mount_shot(vls_mount, current_time)) {
            return flecs::entity::null();
        }
    }
    const bool use_naval_vls = vls_mount != nullptr;
    if (use_naval_vls) {
        // VLS mount already admitted and consumed above.
    } else if (ammo) {
        if (ammo->missiles_remaining <= 0) {
            spdlog::warn("Attacker {} has no missiles remaining.", attacker_id);
            return flecs::entity::null();
        }
        ammo->missiles_remaining -= 1;
    } else {
        spdlog::warn("Attacker {} has no missile inventory or weapon mount.", attacker_id);
        return flecs::entity::null();
    }
    if (score) {
        score->missiles_fired += 1;
    }
    if (cooldown && !use_naval_vls) {
        cooldown->last_fire_time = current_time;
    }
    if (resolved_launch_definition.has_value() &&
        resolved_launch_definition->munition_entity_id != 0) {
        auto munition = ecs_.entity(resolved_launch_definition->munition_entity_id);
        if (munition.is_alive()) {
            if (Munition *mun = munition.get_mut<Munition>()) {
                mun->is_fired = true;
                munition.modified<Munition>();
            }
        }
    }

    if (use_naval_vls && vls_mount) {
        resolved_tuning.max_speed = std::max(300.0, vls_mount->projectile_speed_mps);
        resolved_tuning.turn_rate = 20.0;
        resolved_tuning.fuse_distance = 120.0;
        resolved_tuning.damage = 180.0;
        resolved_tuning.seeker_fov_deg = 120.0;
        resolved_tuning.seeker_lock_range = std::max(1000.0, vls_mount->engagement_range_m);
        resolved_tuning.guidance_delay_s = 1.0;
        resolved_tuning.guidance_update_period_s = 0.2;
        resolved_tuning.max_flight_time_s = 80.0;
        resolved_tuning.nav_gain = 3.5;
    }

    if (has_explicit_global_missile_tuning(missile_tuning_)) {
        overlay_missile_tuning(&resolved_tuning, missile_tuning_);
    }

    const double missile_max_speed = positive_or_default(resolved_tuning.max_speed, 1000.0);
    const double missile_turn_rate = positive_or_default(resolved_tuning.turn_rate, 35.0);
    const double missile_fuse_distance = positive_or_default(resolved_tuning.fuse_distance, 300.0);
    const double missile_damage = positive_or_default(resolved_tuning.damage, 120.0);
    WarheadProfile missile_warhead_profile =
        resolved_tuning.has_warhead_profile
            ? resolved_tuning.warhead_profile
            : make_synthetic_warhead_profile(missile_damage, missile_fuse_distance);
    if (!std::isfinite(missile_warhead_profile.lethal_radius_m)) {
        missile_warhead_profile.lethal_radius_m = missile_fuse_distance;
    }
    if (!std::isfinite(missile_warhead_profile.damage_scalar)) {
        missile_warhead_profile.damage_scalar = missile_damage;
        missile_warhead_profile.damage_scalar_synthetic = true;
    }
    FuzeProfile missile_fuze_profile = resolved_tuning.has_fuze_profile
                                           ? resolved_tuning.fuze_profile
                                           : make_synthetic_fuze_profile(missile_fuse_distance);
    if (!std::isfinite(missile_fuze_profile.trigger_radius_m)) {
        missile_fuze_profile.trigger_radius_m = missile_fuse_distance;
    }
    missile_fuze_profile.delay_s = std::max(0.0, missile_fuze_profile.delay_s);
    missile_fuze_profile.reliability = std::clamp(missile_fuze_profile.reliability, 0.0, 1.0);
    const double missile_seeker_fov = positive_or_default(resolved_tuning.seeker_fov_deg, 180.0);
    const double missile_seeker_range =
        positive_or_default(resolved_tuning.seeker_lock_range, 30000.0);
    const double missile_guidance_delay =
        nonnegative_or_default(resolved_tuning.guidance_delay_s, 0.0);
    const double missile_guidance_period =
        nonnegative_or_default(resolved_tuning.guidance_update_period_s, 0.0);
    const double missile_max_flight_time =
        positive_or_default(resolved_tuning.max_flight_time_s, 15.0);
    const double missile_nav_gain = positive_or_default(resolved_tuning.nav_gain, 3.0);
    const int missile_pn_los_rate_source =
        resolved_tuning.pn_los_rate_source ==
                static_cast<int>(MissilePnLosRateSource::WorldLosHistory)
            ? static_cast<int>(MissilePnLosRateSource::WorldLosHistory)
            : MissileGuidanceDefaults::kDefaultPnLosRateSource;
    const int missile_target_kinematics_estimator =
        resolved_tuning.target_kinematics_estimator ==
                    static_cast<int>(MissileTargetKinematicsEstimator::WorldCv) ||
                resolved_tuning.target_kinematics_estimator ==
                    static_cast<int>(MissileTargetKinematicsEstimator::WorldCva)
            ? resolved_tuning.target_kinematics_estimator
            : MissileGuidanceDefaults::kDefaultTargetKinematicsEstimator;
    const int missile_capture_guidance_mode =
        resolved_tuning.capture_guidance_mode ==
                static_cast<int>(MissileCaptureGuidanceMode::Disabled)
            ? static_cast<int>(MissileCaptureGuidanceMode::Disabled)
            : MissileGuidanceDefaults::kDefaultCaptureGuidanceMode;
    const double missile_target_tracker_alpha =
        std::clamp(finite_or_default(resolved_tuning.target_tracker_alpha,
                                     MissileGuidanceDefaults::kWorldCvTrackerAlpha),
                   0.0, 1.0);
    const double missile_target_tracker_beta =
        std::clamp(finite_or_default(resolved_tuning.target_tracker_beta,
                                     MissileGuidanceDefaults::kWorldCvTrackerBeta),
                   0.0, 2.0);
    const double missile_target_tracker_gamma =
        std::clamp(finite_or_default(resolved_tuning.target_tracker_gamma,
                                     MissileGuidanceDefaults::kWorldCvaTrackerGamma),
                   0.0, 1.0);
    const double missile_apn_target_accel_gain = nonnegative_or_default(
        resolved_tuning.apn_target_accel_gain, MissileGuidanceDefaults::kDefaultApnTargetAccelGain);

    double sensor_max_range = missile_seeker_range;
    double sensor_fov_deg = missile_seeker_fov;
    double sensor_scan_period = 0.05;
    double sensor_detection_prob = 0.98;
    double sensor_bearing_noise = 0.2;
    double sensor_range_noise = 10.0;
    double sensor_track_memory = 2.0;

    if (std::isfinite(resolved_tuning.sensor_max_range))
        sensor_max_range = resolved_tuning.sensor_max_range;
    if (std::isfinite(resolved_tuning.sensor_fov_deg))
        sensor_fov_deg = resolved_tuning.sensor_fov_deg;
    if (std::isfinite(resolved_tuning.sensor_scan_period))
        sensor_scan_period = resolved_tuning.sensor_scan_period;
    if (std::isfinite(resolved_tuning.sensor_detection_prob))
        sensor_detection_prob = resolved_tuning.sensor_detection_prob;
    if (std::isfinite(resolved_tuning.sensor_bearing_noise_std))
        sensor_bearing_noise = resolved_tuning.sensor_bearing_noise_std;
    if (std::isfinite(resolved_tuning.sensor_range_noise_std))
        sensor_range_noise = resolved_tuning.sensor_range_noise_std;
    if (std::isfinite(resolved_tuning.sensor_track_memory_s))
        sensor_track_memory = resolved_tuning.sensor_track_memory_s;

    const double propellant_mass_kg = clamp_missile_propellant_mass_kg(
        missile_total_mass_kg,
        finite_or_default(resolved_tuning.propellant_mass_kg,
                          default_propellant_mass_kg(missile_total_mass_kg)));
    const double reference_area_m2 = clamp_missile_reference_area_m2(
        resolved_tuning.reference_area_m2, default_reference_area_m2());
    const double boost_time_s = std::max(
        0.0, finite_or_default(resolved_tuning.boost_time_s, MissileGuidanceDefaults::kBoostTimeS));
    const double sustain_time_s =
        std::max(0.0, finite_or_default(resolved_tuning.sustain_time_s,
                                        MissileGuidanceDefaults::kSustainTimeS));
    const double track_memory_timeout_s =
        std::max(0.0, finite_or_default(resolved_tuning.track_break_time_s,
                                        MissileGuidanceDefaults::kTrackMemoryTimeoutS));
    const double bearing_filter_tau_s =
        std::max(0.0, finite_or_default(resolved_tuning.bearing_filter_tau_s,
                                        MissileGuidanceDefaults::kTrackFilterTauS));
    const double elevation_filter_tau_s =
        std::max(0.0, finite_or_default(resolved_tuning.elevation_filter_tau_s,
                                        MissileGuidanceDefaults::kTrackFilterTauS));
    const double range_filter_tau_s =
        std::max(0.0, finite_or_default(resolved_tuning.range_filter_tau_s,
                                        MissileGuidanceDefaults::kTrackFilterTauS));
    const double seeker_activation_range_m = finite_or_default(
        resolved_tuning.seeker_activation_range_m, std::numeric_limits<double>::quiet_NaN());
    const bool midcourse_datalink_supported = resolved_tuning.midcourse_datalink_supported;
    const bool terminal_seeker_active = !std::isfinite(seeker_activation_range_m) ||
                                        seeker_activation_range_m <= 0.0 ||
                                        det.range <= seeker_activation_range_m;
    const double max_lateral_g =
        std::max(0.1, finite_or_default(resolved_tuning.max_lateral_g,
                                        fallback_max_lateral_g(missile_turn_rate)));
    const double autopilot_tau_s =
        std::max(1.0e-3, finite_or_default(resolved_tuning.autopilot_tau_s,
                                           MissileGuidanceDefaults::kAutopilotTauS));
    const double max_accel_response_g_per_s =
        std::max(0.1, finite_or_default(resolved_tuning.max_accel_response_g_per_s,
                                        MissileGuidanceDefaults::kAccelResponseGps));
    const double cd0_subsonic =
        std::max(1.0e-4, finite_or_default(resolved_tuning.cd0_subsonic,
                                           MissileGuidanceDefaults::kCd0Subsonic));
    const double cd0_supersonic =
        std::max(1.0e-4, finite_or_default(resolved_tuning.cd0_supersonic,
                                           MissileGuidanceDefaults::kCd0Supersonic));
    const double induced_drag_k =
        std::max(0.0, finite_or_default(resolved_tuning.induced_drag_k,
                                        MissileGuidanceDefaults::kInducedDragScale));
    // Spawn Missile slightly in front
    double heading = std::atan2(v->vy, v->vx);
    double launch_x = p->x + 20.0 * std::cos(heading);
    double launch_y = p->y + 20.0 * std::sin(heading);
    const double launch_speed_mps = std::sqrt(v->vx * v->vx + v->vy * v->vy + v->vz * v->vz);
    const double boost_thrust_n = std::max(
        0.0, finite_or_default(resolved_tuning.boost_thrust_n,
                               default_boost_thrust_n(missile_total_mass_kg, missile_max_speed,
                                                      launch_speed_mps)));
    const double sustain_thrust_n =
        std::max(0.0, finite_or_default(resolved_tuning.sustain_thrust_n,
                                        default_sustain_thrust_n(boost_thrust_n)));

    // Site 2 (missile release): keeps its two mt19937 draws, in the same order, passed as
    // `words` alongside the entropy word they always mixed in, so the mt19937 stream position
    // is unchanged (Decision 3). The stream counts both words for state transfer itself.
    const auto missile_release_rng_words = rng_.draw_words<2>();
    const uint64_t missile_seed =
        stochastic_draw::draw_seed(ecs_, stochastic_draw::DrawSite::missile_release, current_time,
                                   {attacker, missile_release_target},
                                   {missile_release_rng_words[0], missile_release_rng_words[1]});

    const Mass mass = make_missile_mass_state(missile_total_mass_kg, propellant_mass_kg);
    const MassProperties mass_properties = make_missile_mass_properties(mass, reference_area_m2);

    Missile missile{};
    missile.attacker_id = attacker_id;
    missile.target_id = target_id;
    missile.max_speed = missile_max_speed;
    missile.turn_rate = missile_turn_rate;
    missile.fuse_distance = missile_fuse_distance;
    missile.damage = missile_damage;
    missile.seeker_fov_deg = missile_seeker_fov;
    missile.seeker_lock_range = missile_seeker_range;
    missile.guidance_delay_s = missile_guidance_delay;
    missile.guidance_update_period_s = missile_guidance_period;
    missile.last_guidance_time = -1.0;
    missile.launch_time = current_time;
    missile.max_flight_time_s = missile_max_flight_time;
    missile.nav_gain = missile_nav_gain;
    missile.pn_los_rate_source = missile_pn_los_rate_source;
    missile.target_kinematics_estimator = missile_target_kinematics_estimator;
    missile.capture_guidance_mode = missile_capture_guidance_mode;
    missile.target_tracker_alpha = missile_target_tracker_alpha;
    missile.target_tracker_beta = missile_target_tracker_beta;
    missile.target_tracker_gamma = missile_target_tracker_gamma;
    missile.apn_target_accel_gain = missile_apn_target_accel_gain;
    // Decoy discrimination: unauthored data keeps the seeker inert to decoys
    // (perfect rejection, no resolution cell).
    missile.seeker_decoy_rejection = std::isfinite(resolved_tuning.seeker_decoy_rejection)
                                         ? resolved_tuning.seeker_decoy_rejection
                                         : 1.0;
    missile.seeker_resolution_cell_m = std::isfinite(resolved_tuning.seeker_resolution_cell_m)
                                           ? resolved_tuning.seeker_resolution_cell_m
                                           : 0.0;
    // This field is integral: do not round-trip it through the floating-point
    // fallback helper before assigning it back to the missile.
    missile.autopilot_order =
        resolved_tuning.autopilot_order >= 0 ? resolved_tuning.autopilot_order : 1;
    missile.autopilot_damping = positive_or_default(resolved_tuning.autopilot_damping, 1.0);
    missile.guidance_mach_transonic_start = resolved_tuning.mach_transonic_start;
    missile.guidance_mach_transonic_end = resolved_tuning.mach_transonic_end;
    missile.guidance_cd0_power_on_ratio = resolved_tuning.cd0_power_on_ratio;
    missile.guidance_cd0_mach_breakpoints = resolved_tuning.cd0_mach_breakpoints;
    missile.guidance_cd0_mach_values = resolved_tuning.cd0_mach_values;
    missile.guidance_induced_drag_k_mach_breakpoints =
        resolved_tuning.induced_drag_k_mach_breakpoints;
    missile.guidance_induced_drag_k_mach_values = resolved_tuning.induced_drag_k_mach_values;
    missile.use_kalman_seeker = resolved_tuning.use_kalman_seeker;
    missile.active = true;
    const std::string catalog_weapon_name =
        (!use_naval_vls && resolved_launch_definition.has_value() &&
         resolved_launch_definition->weapon_definition != nullptr)
            ? resolved_launch_definition->weapon_definition->name
            : std::string{};
    if (!catalog_weapon_name.empty()) {
        const auto catalog_warhead =
            unit_factory_.resolve_catalog_warhead_profile(catalog_weapon_name);
        if (catalog_warhead && warhead_profiles_equal(*catalog_warhead, missile_warhead_profile)) {
            missile.bind_catalog_warhead_profile(catalog_weapon_name, catalog_warhead);
        } else {
            missile.set_warhead_profile_override(missile_warhead_profile);
        }
        const auto catalog_fuze = unit_factory_.resolve_catalog_fuze_profile(catalog_weapon_name);
        if (catalog_fuze && fuze_profiles_equal(*catalog_fuze, missile_fuze_profile)) {
            missile.bind_catalog_fuze_profile(catalog_weapon_name, catalog_fuze);
        } else {
            missile.set_fuze_profile_override(missile_fuze_profile);
        }
    } else {
        missile.set_warhead_profile_override(missile_warhead_profile);
        missile.set_fuze_profile_override(missile_fuze_profile);
    }
    missile.rng_state = missile_seed;
    missile.proximity_min_dist_m = std::numeric_limits<double>::infinity();
    missile.proximity_min_time_s = std::numeric_limits<double>::quiet_NaN();
    missile.proximity_last_dist_m = std::numeric_limits<double>::infinity();
    missile.proximity_min_local_forward_m = std::numeric_limits<double>::quiet_NaN();
    missile.proximity_min_local_right_m = std::numeric_limits<double>::quiet_NaN();
    missile.proximity_min_local_up_m = std::numeric_limits<double>::quiet_NaN();
    missile.proximity_last_sample_time_s = std::numeric_limits<double>::quiet_NaN();
    missile.proximity_last_missile_x_m = std::numeric_limits<double>::quiet_NaN();
    missile.proximity_last_missile_y_m = std::numeric_limits<double>::quiet_NaN();
    missile.proximity_last_missile_z_m = std::numeric_limits<double>::quiet_NaN();
    missile.proximity_last_target_x_m = std::numeric_limits<double>::quiet_NaN();
    missile.proximity_last_target_y_m = std::numeric_limits<double>::quiet_NaN();
    missile.proximity_last_target_z_m = std::numeric_limits<double>::quiet_NaN();
    missile.proximity_engaged = false;
    missile.fuze_delay_armed = false;
    missile.fuze_nearest_approach_time_s = std::numeric_limits<double>::quiet_NaN();
    missile.fuze_detonation_time_s = std::numeric_limits<double>::quiet_NaN();
    missile.fuze_detonation_heading_deg = std::numeric_limits<double>::quiet_NaN();
    missile.fuze_detonation_pitch_deg = std::numeric_limits<double>::quiet_NaN();
    missile.fuze_detonation_roll_deg = std::numeric_limits<double>::quiet_NaN();
    missile.fuze_sensor_opportunity_source = "none";
    missile.fuze_sensor_opportunity_score = 0.0;
    missile.fuze_terminal_track_valid = false;
    missile.fuze_target_detected = false;
    missile.fuze_target_detection_source = "none";
    missile.fuze_target_detection_confidence = 0.0;
    missile.fuze_target_detection_threshold = 0.0;
    missile.fuze_detonation_point_source = "unknown";
    missile.fuze_mechanism_coverage_score = 0.0;
    initialize_missile_launch_runtime(missile, MissileSharedLaunchRuntimeState{
                                                   current_time,
                                                   launch_speed_mps,
                                                   true,
                                                   det.range > 1.0e-3,
                                                   static_cast<int>(MissileSeekerMode::Track),
                                                   det.bearing,
                                                   det.elevation,
                                                   det.range,
                                                   det.closing_speed,
                                                   current_time,
                                                   track_memory_timeout_s,
                                                   current_time + boost_time_s + sustain_time_s,
                                                   boost_time_s,
                                                   sustain_time_s,
                                                   bearing_filter_tau_s,
                                                   elevation_filter_tau_s,
                                                   range_filter_tau_s,
                                                   boost_thrust_n,
                                                   sustain_thrust_n,
                                                   cd0_subsonic,
                                                   cd0_supersonic,
                                                   induced_drag_k,
                                                   max_lateral_g,
                                                   autopilot_tau_s,
                                                   max_accel_response_g_per_s,
                                                   seeker_activation_range_m,
                                                   midcourse_datalink_supported,
                                                   terminal_seeker_active,
                                                   resolved_tuning.cd0_mach_breakpoints,
                                                   resolved_tuning.cd0_mach_values,
                                                   resolved_tuning.induced_drag_k_mach_breakpoints,
                                                   resolved_tuning.induced_drag_k_mach_values,
                                               });

    Sensor sensor{};
    sensor.max_range = sensor_max_range;
    sensor.fov_deg = sensor_fov_deg;
    sensor.scan_period = sensor_scan_period;
    sensor.last_scan_time = -1.0;
    sensor.detection_prob = sensor_detection_prob;
    sensor.range_power = 2.0;
    sensor.bearing_noise_std = sensor_bearing_noise;
    sensor.range_noise_std = sensor_range_noise;
    sensor.track_memory_s = sensor_track_memory;
    sensor.aspect_influence = 0.2;
    sensor.doppler_notch_width = 20.0;
    sensor.reference_snr_db = 13.0;
    sensor.reference_range_m = std::max(1000.0, sensor_max_range);
    sensor.reference_rcs_m2 = 5.0;
    sensor.pfa = 1.0e-6;
    sensor.confirm_hits_m = 2;
    sensor.confirm_window_n = 3;
    sensor.velocity_noise_std = 3.0;
    sensor.alpha_beta_alpha = 0.65;
    sensor.alpha_beta_beta = 0.12;
    // The seeker sits at the missile's own position for the horizon check.
    sensor.antenna_height_m = 0.0;
    sensor.target_height_bias_m = 5.0;
    sensor.sea_clutter_sensitivity = 0.0;
    sensor.sea_state_loss_per_level = 0.0;
    sensor.ducting_gain_factor = 1.0;
    sensor.ducting_max_bonus_m = 0.0;
    sensor.bearing_only_min_range_m = 0.0;
    sensor.environment_domain = static_cast<int>(SensorEnvironmentDomain::Air);
    sensor.enable_ducting = false;
    sensor.sea_clutter_enabled = false;
    sensor.bearing_only = false;
    sensor.type = resolved_tuning.seeker_type >= 0
                      ? resolved_tuning.seeker_type
                      : static_cast<int>(sensor_max_range > 8000.0 ? SensorType::Radar
                                                                   : SensorType::Infrared);

    auto m = ecs_.entity()
                 .set<Transform>({launch_x, launch_y, p->z, p->heading, 0, 0})
                 .set<Velocity>({v->vx, v->vy, v->vz}) // Inherit platform velocity
                 .set<Alliance>({side->side})
                 .set<KeyEntity>({UnitType::Missile})
                 .set<Mass>(mass)
                 .set<MassProperties>(mass_properties)
                 .set<ForceAccumulator>({})
                 .set<Missile>(missile)
                 .set<Sensor>(sensor)
                 .set<ContactList>({})
                 .add<SimObject>(); // Tag for cleanup
    stamp_stable_serial(m);

    const int ammo_delta =
        use_naval_vls && vls_mount ? -std::max(1, vls_mount->ammo_per_shot) : (ammo ? -1 : 0);
    const double cooldown_delta_s = use_naval_vls && vls_mount
                                        ? vls_mount->cooldown_s
                                        : (cooldown ? cooldown->cooldown_s : 0.0);
    const std::string selected_launcher =
        use_naval_vls && vls_mount ? vls_mount->mount_id : "legacy:air_missile";
    const std::string selected_munition =
        resolved_launch_definition.has_value() &&
                !resolved_launch_definition->weapon_definition_name.empty()
            ? resolved_launch_definition->weapon_definition_name
            : (use_naval_vls ? "naval:vls_sam" : "legacy:missile");
    (void)launch_recorder_.record_legacy_launch_event(
        attacker_id, target_id, static_cast<uint64_t>(m.id()), selected_launcher, selected_munition,
        ammo_delta, cooldown_delta_s, current_time);

    spdlog::info("FOX 2! Missile {} fired by {} at {}", m.id(), attacker_id, target_id);
    return m;
}

bool SimulationKernelWeaponReleaseService::fire_naval_weapon(uint64_t attacker_id,
                                                             uint64_t target_id,
                                                             int weapon_type_code) {
    auto attacker = ecs_.entity(attacker_id);
    if (!attacker.is_alive() || target_id == 0 || attacker_id == target_id) {
        return false;
    }
    const auto requested_target = ecs_.entity(target_id);
    if (!requested_target.is_alive() || !requested_target.has<StableEntitySerial>() ||
        same_known_combat_side(attacker, requested_target) ||
        !platform_can_release_weapons(attacker)) {
        return false;
    }

    const Transform *attacker_pos = attacker.get<Transform>();
    const Transform *target_pos = requested_target.get<Transform>();
    const ContactList *contacts = attacker.get<ContactList>();
    const TrackDatabase *tracks = attacker.get<TrackDatabase>();
    NavalWeaponSystem *naval_weapons = attacker.get_mut<NavalWeaponSystem>();
    Score *score = attacker.get_mut<Score>();
    const NavalWeaponType weapon_type = static_cast<NavalWeaponType>(weapon_type_code);
    if (!attacker_pos || !target_pos || !naval_weapons ||
        (!contacts && (weapon_type != NavalWeaponType::Torpedo || !tracks))) {
        return false;
    }

    Detection det{};
    bool has_track = false;
    if (contacts) {
        for (const auto &c : contacts->contacts) {
            if (c.target_id != target_id) continue;
            det = c;
            has_track = true;
            break;
        }
    }
    const ecs_world_info_t *info = ecs_get_world_info(ecs_.c_ptr());
    const double current_time = info ? static_cast<double>(info->world_time_total) : 0.0;
    if (!has_track && weapon_type == NavalWeaponType::Torpedo && tracks) {
        for (const auto &track : tracks->tracks) {
            if (track.entity_id != target_id || !track_is_tactically_usable(track) ||
                track.classification != TrackClass::Hostile ||
                (track.main_source != TrackSource::DataLink &&
                 track.main_source != TrackSource::Fused &&
                 track.main_source != TrackSource::Sonar)) {
                continue;
            }
            det.target_id = track.entity_id;
            det.range = track.range;
            det.bearing = track.azimuth;
            det.elevation = track.elevation;
            det.signal_strength = track.confidence;
            det.sensor_type = sensor_type_for_track_source(track.main_source);
            det.local_sensor_hit = (track.main_source == TrackSource::Sonar);
            det.timestamp = current_time;
            has_track = true;
            break;
        }
    }
    if (!has_track || !std::isfinite(det.range) || det.range < 0.0) {
        return false;
    }

    const double actual_range =
        std::hypot(target_pos->x - attacker_pos->x, target_pos->y - attacker_pos->y,
                   target_pos->z - attacker_pos->z);
    if (!std::isfinite(actual_range)) {
        return false;
    }
    const double required_range_m = std::max(actual_range, det.range);
    NavalWeaponMountDefinition *mount = naval_weapon_mounts::select_ready_mount(
        naval_weapons, weapon_type, current_time, required_range_m);
    if (!mount || !naval_target_matches_mount_domain(ecs_, target_id, mount->target_domain)) {
        return false;
    }
    if (!std::isfinite(mount->engagement_range_m) || mount->engagement_range_m <= 0.0 ||
        actual_range > mount->engagement_range_m || det.range > mount->engagement_range_m) {
        return false;
    }
    if (!naval_weapon_mounts::consume_mount_shot(mount, current_time)) {
        return false;
    }

    const int ammo_delta = -std::max(1, mount->ammo_per_shot);
    const std::uint64_t launch_event_id = launch_recorder_.record_legacy_launch_event(
        attacker_id, target_id, 0,
        mount->mount_id.empty() ? naval_weapon_type_name(weapon_type) : mount->mount_id,
        naval_weapon_type_name(weapon_type), ammo_delta, mount->cooldown_s, current_time);

    double hit_probability = std::clamp(mount->hit_probability, 0.05, 0.99);
    auto target = requested_target;
    const bool target_is_missile = entity_is_missile(ecs_, target_id);
    if (weapon_type == NavalWeaponType::Ciws && mount->can_intercept_missiles &&
        target_is_missile) {
        const double close_range_threshold_m = std::max(300.0, mount->engagement_range_m * 0.75);
        if (det.range <= close_range_threshold_m) {
            hit_probability = 1.0;
        }
    }
    if (weapon_type == NavalWeaponType::Torpedo) {
        // Bounded acoustic terminal gate: a close, weapons-quality sonar cue
        // admits the authored torpedo effect path deterministically. The wider
        // envelope retains the mount's authored stochastic hit probability.
        const double terminal_threshold_m = std::max(1000.0, mount->engagement_range_m * 0.25);
        if (det.range <= terminal_threshold_m) {
            hit_probability = 1.0;
        }
    }
    // Both participants were admitted before the shot was consumed.
    const uint64_t rng_state =
        stochastic_draw::draw_seed(ecs_, stochastic_draw::DrawSite::naval_gun_ciws, current_time,
                                   {attacker, target}, {static_cast<uint64_t>(weapon_type_code)});
    const bool hit = stochastic_draw::uniform01(rng_state) <= hit_probability;

    if (weapon_type == NavalWeaponType::Ciws && mount->can_intercept_missiles &&
        target_is_missile) {
        if (hit) {
            const EngagementDamageStateSnapshot before =
                damage_recorder_.capture_engagement_damage_state(target_id);
            target.destruct();
            const EngagementDamageStateSnapshot after =
                damage_recorder_.capture_engagement_damage_state(target_id);
            launch_recorder_.set_pending_effects_launch_event_id(launch_event_id);
            EngagementEffectsDamageEventRecord event_record{};
            event_record.munition_entity_id = 0;
            event_record.target_id = target_id;
            event_record.before = before;
            event_record.after = after;
            event_record.effects.trigger_type = "naval_ciws_intercept";
            event_record.effects.outcome_state = "hit";
            event_record.effects.detonation_time_s = current_time;
            event_record.effects.nearest_approach_time_s = current_time;
            event_record.effects.quality = hit_probability;
            event_record.effects.confidence = 1.0;
            event_record.effects.effect_family = "kinetic_intercept";
            event_record.effects.warhead_profile_synthetic = true;
            event_record.effects.damage_scalar_synthetic = true;
            event_record.effects.fuze_type = "contact";
            event_record.effects.fuze_reliability = 1.0;
            event_record.effects.fuze_profile_synthetic = true;
            (void)damage_recorder_.record_effects_damage_event(std::move(event_record));
            if (score) {
                score->hits_landed += 1;
                score->kills_confirmed += 1;
            }
        } else {
            const EngagementDamageStateSnapshot state =
                damage_recorder_.capture_engagement_damage_state(target_id);
            launch_recorder_.set_pending_effects_launch_event_id(launch_event_id);
            EngagementEffectsDamageEventRecord event_record{};
            event_record.munition_entity_id = 0;
            event_record.target_id = target_id;
            event_record.before = state;
            event_record.after = state;
            event_record.effects.trigger_type = "naval_ciws_intercept";
            event_record.effects.outcome_state = "miss";
            event_record.effects.detonation_time_s = current_time;
            event_record.effects.nearest_approach_time_s = current_time;
            event_record.effects.quality = hit_probability;
            event_record.effects.confidence = 1.0;
            event_record.effects.effect_family = "kinetic_intercept";
            event_record.effects.warhead_profile_synthetic = true;
            event_record.effects.damage_scalar_synthetic = true;
            event_record.effects.fuze_type = "contact";
            event_record.effects.fuze_reliability = 1.0;
            event_record.effects.fuze_profile_synthetic = true;
            (void)damage_recorder_.record_effects_damage_event(std::move(event_record));
        }
        return true;
    }

    if (!hit) {
        const EngagementDamageStateSnapshot state =
            damage_recorder_.capture_engagement_damage_state(target_id);
        launch_recorder_.set_pending_effects_launch_event_id(launch_event_id);
        EngagementEffectsDamageEventRecord event_record{};
        event_record.munition_entity_id = 0;
        event_record.target_id = target_id;
        event_record.before = state;
        event_record.after = state;
        event_record.effects.trigger_type = weapon_type == NavalWeaponType::Torpedo
                                                ? "naval_torpedo_attack"
                                                : "naval_deck_gun_attack";
        event_record.effects.outcome_state = "miss";
        event_record.effects.detonation_time_s = current_time;
        event_record.effects.nearest_approach_time_s = current_time;
        event_record.effects.quality = hit_probability;
        event_record.effects.confidence = 1.0;
        event_record.effects.effect_family = "blast_fragmentation";
        event_record.effects.warhead_profile_synthetic = true;
        event_record.effects.damage_scalar_synthetic = true;
        event_record.effects.fuze_type = "proximity";
        event_record.effects.fuze_reliability = 1.0;
        event_record.effects.fuze_profile_synthetic = true;
        (void)damage_recorder_.record_effects_damage_event(std::move(event_record));
        return true;
    }

    const double applied_damage = mount->damage_per_hit > 0.0 ? mount->damage_per_hit : 60.0;
    const double fuse_distance = weapon_type == NavalWeaponType::DeckGun ? 25.0 : 40.0;
    launch_recorder_.set_pending_effects_launch_event_id(launch_event_id);
    (void)damage_bridge_.apply_proximity_hit(attacker_id, target_id, applied_damage, fuse_distance);
    return true;
}

bool SimulationKernelWeaponReleaseService::fire_ground_weapon(uint64_t attacker_id,
                                                              uint64_t target_id,
                                                              int weapon_type_code) {
    auto attacker = ecs_.entity(attacker_id);
    auto target = ecs_.entity(target_id);
    if (!attacker.is_alive() || !target.is_alive() || !platform_can_release_weapons(attacker) ||
        !entity_is_ground(ecs_, attacker_id) || !entity_is_ground(ecs_, target_id) ||
        !attacker.has<GroundInfantryCapability>() || !target.has<GroundInfantryCapability>() ||
        attacker_id == target_id) {
        return false;
    }
    if (!target.has<StableEntitySerial>()) {
        spdlog::warn("fire_ground_weapon rejected target {}: it carries no stable entity serial",
                     target_id);
        return false;
    }

    const Transform *attacker_transform = attacker.get<Transform>();
    const Transform *target_transform = target.get<Transform>();
    const ContactList *contacts = attacker.get<ContactList>();
    GroundWeaponState *weapon_state = attacker.get_mut<GroundWeaponState>();
    const Alliance *attacker_alliance = attacker.get<Alliance>();
    const Alliance *target_alliance = target.get<Alliance>();
    if (!attacker_transform || !target_transform || !contacts || !weapon_state ||
        weapon_state->weapons.empty()) {
        return false;
    }
    if (attacker_alliance && target_alliance && attacker_alliance->side != Side::Neutral &&
        attacker_alliance->side == target_alliance->side) {
        return false;
    }

    const Detection *track = find_contact_by_target_id(contacts, target_id);
    if (!track || !std::isfinite(track->range) || track->range < 0.0) {
        return false;
    }

    const int selected_index = weapon_state->selected_weapon_index;
    if (selected_index < 0 ||
        static_cast<std::size_t>(selected_index) >= weapon_state->weapons.size()) {
        return false;
    }
    GroundWeapon &weapon = weapon_state->weapons[static_cast<std::size_t>(selected_index)];
    if (static_cast<int>(weapon.weapon_type) != weapon_type_code ||
        weapon.weapon_type == GroundWeaponType::Unknown || weapon.ammunition <= 0 ||
        !std::isfinite(weapon.damage_per_hit) || weapon.damage_per_hit <= 0.0 ||
        !std::isfinite(weapon.engagement_range_m) || weapon.engagement_range_m <= 0.0) {
        return false;
    }

    const double dx = target_transform->x - attacker_transform->x;
    const double dy = target_transform->y - attacker_transform->y;
    const double dz = target_transform->z - attacker_transform->z;
    const double actual_range = std::sqrt(dx * dx + dy * dy + dz * dz);
    if (!std::isfinite(actual_range) || actual_range > weapon.engagement_range_m ||
        track->range > weapon.engagement_range_m) {
        return false;
    }

    const ecs_world_info_t *info = ecs_get_world_info(ecs_.c_ptr());
    const double current_time = info ? static_cast<double>(info->world_time_total) : 0.0;
    const double cooldown = std::max(0.0, weapon.cooldown_s);
    if (std::isfinite(weapon.last_fire_time_s) && weapon.last_fire_time_s >= 0.0 &&
        current_time - weapon.last_fire_time_s < cooldown) {
        return false;
    }

    // Terrain line of sight gates release before any state changes: a blocked
    // or unknown sight line consumes no ammunition, starts no cooldown, records
    // no launch, and draws no hit roll. Unknown terrain fails closed.
    const GroundInfantryCapability *attacker_capability = attacker.get<GroundInfantryCapability>();
    const GroundInfantryCapability *target_capability = target.get<GroundInfantryCapability>();
    const EnvironmentModelRef *environment_ref = ecs_.get<EnvironmentModelRef>();
    const auto sight = ground_direct_fire_detail::evaluate_ground_direct_fire_line_of_sight(
        environment_ref ? environment_ref->model : nullptr, *attacker_transform,
        *attacker_capability,
        ground_direct_fire_detail::held_ground_stance(attacker.get<MissionCommand>()),
        *target_transform, *target_capability,
        ground_direct_fire_detail::held_ground_stance(target.get<MissionCommand>()));
    if (sight.gate != ground_direct_fire_detail::GroundDirectFireSightGate::Visible) {
        spdlog::debug("fire_ground_weapon rejected target {}: {}", target_id,
                      ground_direct_fire_detail::ground_direct_fire_sight_gate_name(sight.gate));
        return false;
    }

    weapon.ammunition -= 1;
    weapon.last_fire_time_s = current_time;
    const std::uint64_t launch_event_id = launch_recorder_.record_legacy_launch_event(
        attacker_id, target_id, 0, "ground:rifle", "ground:rifle", -1, cooldown, current_time);

    const double hit_probability =
        std::clamp(std::isfinite(weapon.hit_probability) ? weapon.hit_probability : 0.0, 0.0, 1.0);
    const std::uint64_t seed = stochastic_draw::draw_seed(
        ecs_, stochastic_draw::DrawSite::ground_direct_fire, current_time, {attacker, target},
        {static_cast<std::uint64_t>(weapon_type_code)});
    const double sample = stochastic_draw::uniform01(seed);
    if (sample > hit_probability) {
        return true;
    }

    launch_recorder_.set_pending_effects_launch_event_id(launch_event_id);
    return damage_bridge_.apply_direct_hit(attacker_id, target_id, weapon.damage_per_hit);
}

bool SimulationKernelWeaponReleaseService::fire_ground_weapon_from_mission_command(
    uint64_t attacker_id) {
    auto attacker = ecs_.entity(attacker_id);
    if (!attacker.is_alive() || !entity_is_ground(ecs_, attacker_id) ||
        !attacker.has<GroundInfantryCapability>()) {
        return false;
    }

    const MissionCommand *mission = attacker.get<MissionCommand>();
    const ContactList *contacts = attacker.get<ContactList>();
    if (!mission_explicit_release_target_available(mission, contacts, attacker_id) ||
        !entity_is_ground(ecs_, mission->assigned_target_id)) {
        return false;
    }

    return fire_ground_weapon(attacker_id, mission->assigned_target_id,
                              static_cast<int>(GroundWeaponType::Rifle));
}

bool SimulationKernelWeaponReleaseService::fire_naval_weapon_from_mission_command(
    uint64_t attacker_id) {
    auto attacker = ecs_.entity(attacker_id);
    if (!attacker.is_alive()) {
        return false;
    }

    const MissionCommand *mission = attacker.get<MissionCommand>();
    const ContactList *contacts = attacker.get<ContactList>();
    const TrackDatabase *tracks = attacker.get<TrackDatabase>();
    const NavalWeaponSystem *naval_weapons = attacker.get<NavalWeaponSystem>();
    if (!mission || !mission->active || mission->weapon_release_consumed || !tracks ||
        !naval_weapons || naval_weapons->mounts.empty()) {
        return false;
    }
    if (!mission->authorization_to_fire || !naval_roe_allows_release(mission->roe_state) ||
        !naval_mission_authority_matches_shooter(mission, attacker_id)) {
        return false;
    }

    uint64_t target_id = 0;
    int weapon_type_code = 0;
    switch (mission->command_code) {
    case kMissionCommandCodeNavalAutoCloseInDefense:
        target_id = select_naval_mission_target_id(ecs_, attacker, tracks, contacts, mission,
                                                   entity_is_missile);
        weapon_type_code = static_cast<int>(NavalWeaponType::Ciws);
        break;
    case kMissionCommandCodeNavalSurfaceEngage:
        target_id = select_naval_mission_target_id(ecs_, attacker, tracks, contacts, mission,
                                                   entity_is_surface_target);
        weapon_type_code = static_cast<int>(NavalWeaponType::DeckGun);
        break;
    case kMissionCommandCodeNavalAswTorpedo:
        target_id = select_naval_mission_target_id(ecs_, attacker, tracks, contacts, mission,
                                                   entity_is_submarine, true);
        weapon_type_code = static_cast<int>(NavalWeaponType::Torpedo);
        break;
    default:
        return false;
    }

    if (target_id == 0) {
        return false;
    }
    return fire_naval_weapon(attacker_id, target_id, weapon_type_code);
}

bool SimulationKernelWeaponReleaseService::fire_naval_missile_from_mission_command(
    uint64_t attacker_id) {
    auto attacker = ecs_.entity(attacker_id);
    if (!attacker.is_alive()) {
        return false;
    }
    const MissionCommand *mission = attacker.get<MissionCommand>();
    const TrackDatabase *tracks = attacker.get<TrackDatabase>();
    const NavalWeaponSystem *weapons = attacker.get<NavalWeaponSystem>();
    if (!mission || mission->command_code != kMissionCommandCodeNavalAreaAirDefense ||
        !mission->active || mission->weapon_release_consumed || !mission->authorization_to_fire ||
        !naval_roe_allows_release(mission->roe_state) ||
        !naval_mission_authority_matches_shooter(mission, attacker_id) || !tracks || !weapons) {
        return false;
    }
    const SystemTrack *selected =
        find_tactical_track_by_target_id(tracks, mission->assigned_target_id);
    if (!selected || selected->classification != TrackClass::Hostile ||
        !release_target_available(attacker, ecs_.entity(selected->entity_id)) ||
        (!entity_is_missile(ecs_, selected->entity_id) &&
         !entity_is_aircraft(ecs_, selected->entity_id))) {
        return false;
    }
    return fire_missile(attacker_id, selected->entity_id).is_valid();
}

flecs::entity
SimulationKernelWeaponReleaseService::fire_weapon_from_pilot_action(uint64_t attacker_id) {
    auto attacker = ecs_.entity(attacker_id);
    if (!attacker.is_alive()) {
        return flecs::entity::null();
    }

    const PilotAction *pilot = attacker.get<PilotAction>();
    if (!pilot || !pilot->active || !pilot->master_arm || !pilot->fire_weapon) {
        return flecs::entity::null();
    }

    const MissionCommand *mission = attacker.get<MissionCommand>();
    if (mission && !mission->active) {
        mission = nullptr;
    }
    const ContactList *contacts = attacker.get<ContactList>();

    uint64_t target_id = 0;

    if (mission_explicit_release_target_available(mission, contacts, attacker_id)) {
        target_id = mission->assigned_target_id;
    }
    if (target_id == 0) {
        return flecs::entity::null();
    }
    return fire_missile(attacker_id, target_id);
}
