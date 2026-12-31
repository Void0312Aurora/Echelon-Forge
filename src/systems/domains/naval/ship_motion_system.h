#pragma once

#include <algorithm>
#include <cmath>
#include <numbers>
#include <stdexcept>

#include <flecs.h>

#include "systems/core/publication_latch.h"

#include "components/basic/common.h"
#include "components/basic/stable_identity.h"
#include "components/domains/naval/command/mission_command_naval.h"
#include "components/domains/naval/command/station_keeping.h"
#include "components/command/pilot_action.h"
#include "components/combat/common/damage_common.h"
#include "components/domains/naval/platform/ship_maneuvering.h"
#include "components/domains/naval/platform/ship_platform.h"
#include "components/physics/forces.h"
#include "core/interfaces/environment_model.h"

namespace {

inline double ship_wave_heading_factor_deg(double wave_heading_deg, double ship_heading_deg) {
    const double rel_deg = std::remainder(wave_heading_deg - ship_heading_deg, 360.0);
    return std::abs(rel_deg);
}

inline double ship_head_seas_factor(double wave_heading_deg, double ship_heading_deg) {
    const double abs_rel_deg = ship_wave_heading_factor_deg(wave_heading_deg, ship_heading_deg);
    // Wave direction is the incoming bearing: relative 0 is head seas,
    // 180 is following seas. Only waves ahead of the beam contribute here.
    const double head_component = std::cos(Math::to_radians(abs_rel_deg));
    return std::clamp(head_component, 0.0, 1.0);
}

inline double ship_beam_seas_factor(double wave_heading_deg, double ship_heading_deg) {
    const double abs_rel_deg = ship_wave_heading_factor_deg(wave_heading_deg, ship_heading_deg);
    const double beam_component = std::abs(std::sin(Math::to_radians(abs_rel_deg)));
    return std::clamp(beam_component, 0.0, 1.0);
}

inline double ship_sea_state_scale(double sea_state) {
    return std::clamp(sea_state / 6.0, 0.0, 1.0);
}

inline bool ship_pilot_action_requests_manual_takeover(const PilotAction &pilot) {
    constexpr double kPrimaryAxisDeadband = 0.05;
    constexpr double kThrottleDeadband = 0.05;
    return bool(pilot.active) && (std::abs(pilot.stick_roll) > kPrimaryAxisDeadband ||
                                  std::abs(pilot.rudder) > kPrimaryAxisDeadband ||
                                  std::abs(pilot.throttle - 0.5) > kThrottleDeadband);
}

// Resolve a stationing directive onto an ordered heading and speed through the
// velocity-command station-keeping law
// (components/domains/naval/command/station_keeping.h). Returns false, leaving
// the outputs untouched, when the intent carries no usable station.
inline bool resolve_ship_station_command(flecs::world world, const Transform &own_transform,
                                         const NavalCommandIntent &naval_intent,
                                         double fallback_heading_deg,
                                         double *commanded_heading_deg_out,
                                         double *commanded_speed_mps_out,
                                         double minimum_maneuver_speed_mps) {
    if (commanded_heading_deg_out == nullptr || commanded_speed_mps_out == nullptr) {
        return false;
    }
    const auto stationing = mission_command_naval_stationing_directive(naval_intent);
    const std::uint64_t reference_entity_id = stationing.reference_entity_id;
    const double station_radius_m = std::max(0.0, stationing.station_radius_m);
    if (reference_entity_id == 0 || station_radius_m <= 0.0) {
        return false;
    }

    const auto reference_entity = world.entity(reference_entity_id);
    if (!reference_entity.is_alive()) {
        return false;
    }

    const Transform *reference_transform = reference_entity.get<Transform>();
    const Velocity *reference_velocity = reference_entity.get<Velocity>();
    if (reference_transform == nullptr || reference_velocity == nullptr) {
        return false;
    }
    if (!std::isfinite(reference_transform->x) || !std::isfinite(reference_transform->y) ||
        !std::isfinite(reference_velocity->vx) || !std::isfinite(reference_velocity->vy)) {
        throw std::runtime_error("ship station reference must be finite");
    }

    const naval_station_keeping::StationCommand command =
        naval_station_keeping::station_keeping_command(
            reference_transform->x, reference_transform->y, reference_velocity->vx,
            reference_velocity->vy, stationing.station_bearing_deg, station_radius_m,
            own_transform.x, own_transform.y, fallback_heading_deg, minimum_maneuver_speed_mps,
            own_transform.heading);
    *commanded_heading_deg_out = Math::normalize_heading_deg(command.heading_deg);
    *commanded_speed_mps_out = std::max(0.0, command.speed_mps);
    return true;
}

} // namespace

// Private candidates are local to a single invocation, not ECS state or a
// second motion projection. Only existing Transform/Velocity/AngularVelocity
// fields are published, after the complete ship population has succeeded.
void register_ship_motion_system(flecs::world &ecs);

namespace ship_motion {
// Native lifecycle integration, not a facade or transferable authority. A world
// without this system has no ship execution to fence. Reset clears a latched
// fault only after the engine has retired the previous episode population.
void require_quiescent(const flecs::world &world);
[[nodiscard]] runtime::systems::PublicationLatch *prepare_reset(const flecs::world &world);
} // namespace ship_motion
