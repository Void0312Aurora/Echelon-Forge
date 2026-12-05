#pragma once

#include <algorithm>
#include <cmath>

struct GroundInfantryEnduranceProfile {
    double max_stamina_units = 100.0;
    double initial_stamina_fraction = 1.0;
    double movement_cost_units_per_m = 0.05;
    double stand_cost_units_per_s = 0.0;
    double crouch_cost_units_per_s = 0.01;
    double prone_cost_units_per_s = 0.02;
    double recovery_rate_units_per_s = 0.05;
    double recovery_delay_s = 2.0;
    double exhausted_speed_scale = 0.25;
};

struct GroundInfantryEnduranceState {
    double stamina_units = 100.0;
    double recovery_timer_s = 0.0;
    double work_rate_units_per_s = 0.0;
    double effective_speed_scale = 1.0;
    bool exhausted = false;
};

struct GroundInfantryWorkSample {
    double requested_speed_mps = 0.0;
    double applied_speed_mps = 0.0;
    double moved_distance_m = 0.0;
    double terrain_effort_multiplier = 1.0;
    double damage_mobility_scale = 1.0;
    int stance_code = 0;
    bool command_active = false;
    bool blocked = false;
};

inline GroundInfantryEnduranceState
make_ground_infantry_endurance_state(const GroundInfantryEnduranceProfile &profile) {
    GroundInfantryEnduranceState state{};
    const double initial_fraction = std::clamp(
        std::isfinite(profile.initial_stamina_fraction) ? profile.initial_stamina_fraction : 1.0,
        0.0, 1.0);
    state.stamina_units = std::max(0.0, profile.max_stamina_units) * initial_fraction;
    state.exhausted = state.stamina_units <= 0.0;
    return state;
}
