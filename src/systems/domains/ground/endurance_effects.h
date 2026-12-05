#pragma once

#include <algorithm>
#include <cmath>

#include "components/domains/ground/physiology/endurance_ground.h"
#include "components/domains/ground/tasking/ground_tasking_enums.h"
#include "core/interfaces/environment_model.h"

namespace ground_infantry_endurance_detail {

inline double finite_nonnegative(double value) {
    return std::isfinite(value) ? std::max(0.0, value) : 0.0;
}

inline double stance_cost_units_per_s(const GroundInfantryEnduranceProfile &profile,
                                      GroundStance stance) {
    switch (stance) {
    case GroundStance::Stand:
        return finite_nonnegative(profile.stand_cost_units_per_s);
    case GroundStance::Crouch:
        return finite_nonnegative(profile.crouch_cost_units_per_s);
    case GroundStance::Prone:
        return finite_nonnegative(profile.prone_cost_units_per_s);
    }
    return 0.0;
}

inline double surface_effort_multiplier(IEnvironmentModel::SurfaceType surface) {
    using Surface = IEnvironmentModel::SurfaceType;
    switch (surface) {
    case Surface::Concrete:
    case Surface::Asphalt:
        return 1.0;
    case Surface::HardPacked:
        return 1.10;
    case Surface::SoftDirt:
        return 1.35;
    case Surface::Water:
    case Surface::Obstacle:
        return 0.0;
    }
    return 0.0;
}

inline double slope_effort_multiplier(double slope_deg) {
    if (!std::isfinite(slope_deg) || slope_deg < 0.0) {
        return 1.0;
    }
    return 1.0 + std::clamp(slope_deg, 0.0, 60.0) / 60.0;
}

inline double vegetation_effort_multiplier(double density) {
    if (!std::isfinite(density)) {
        return 1.0;
    }
    return 1.0 + 0.25 * std::clamp(density, 0.0, 1.0);
}

inline double terrain_effort_multiplier(const IEnvironmentModel::TerrainCell &terrain,
                                        double slope_deg) {
    return surface_effort_multiplier(terrain.type) * slope_effort_multiplier(slope_deg) *
           vegetation_effort_multiplier(terrain.vegetation_density);
}

inline double stamina_fraction(const GroundInfantryEnduranceProfile &profile,
                               const GroundInfantryEnduranceState &state) {
    const double maximum = finite_nonnegative(profile.max_stamina_units);
    if (maximum <= 0.0) {
        return 0.0;
    }
    return std::clamp(finite_nonnegative(state.stamina_units) / maximum, 0.0, 1.0);
}

inline double effective_speed_scale(const GroundInfantryEnduranceProfile &profile,
                                    const GroundInfantryEnduranceState &state) {
    const double minimum = std::clamp(finite_nonnegative(profile.exhausted_speed_scale), 0.0, 1.0);
    const double fraction = stamina_fraction(profile, state);
    return minimum + (1.0 - minimum) * fraction;
}

inline double bounded_dt(double dt) {
    return std::isfinite(dt) && dt > 0.0 ? dt : 0.0;
}

} // namespace ground_infantry_endurance_detail
