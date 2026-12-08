#pragma once

#include <cstdint>
#include <string>

struct EmbarkedAirOps {
    std::string helo_unit_name{};
    std::uint64_t active_helo_entity_id = 0;
    double launch_altitude_m = 180.0;
    double launch_offset_forward_m = 120.0;
    double launch_offset_starboard_m = 0.0;
    double recover_range_m = 250.0;
    double relay_refresh_s = 3.0;
    int max_sorties_per_cycle = 0;
    double launch_interval_s = 0.0;
    double recovery_interval_s = 0.0;
    double turnaround_time_s = 0.0;
    int sorties_started = 0;
    double last_launch_time_s = -1.0;
    double last_recovery_time_s = -1.0;
    bool enabled = false;
    bool relay_oth_targeting = true;
    bool helo_airborne = false;
};
