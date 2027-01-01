#pragma once

#include <cmath>
#include <cstddef>
#include <cstdint>
#include <stdexcept>
#include <vector>

#include "core/engine/simulation_kernel.h"
#include "runtime/contracts/world_batch_contracts.h"

namespace world_batch_setup {

inline void validate_reset_seeds(std::size_t world_count, const std::vector<std::uint32_t> &seeds) {
    if (!seeds.empty() && seeds.size() != 1 && seeds.size() != world_count) {
        throw std::invalid_argument("seeds must have size 0, 1, or world_count");
    }
}

inline void validate_time_steps(std::size_t world_count, const std::vector<double> &time_steps) {
    if (!time_steps.empty() && time_steps.size() != 1 && time_steps.size() != world_count) {
        throw std::invalid_argument("time_steps must have size 0, 1, or world_count");
    }
    for (double dt : time_steps) {
        // Zero is the legacy native DTO encoding of an absent scenario value.
        if (!std::isfinite(dt) || dt < 0.0) {
            throw std::invalid_argument(
                "time_steps must be finite and nonnegative (zero selects the default)");
        }
    }
}

inline void apply_setup_time_step(SimulationKernel &world, std::size_t world_index,
                                  const std::vector<double> &time_steps) {
    const double dt = time_steps.empty()
                          ? 0.0
                          : (time_steps.size() == 1 ? time_steps[0] : time_steps[world_index]);
    world.set_time_step(dt == 0.0 ? SimulationKernel::kDefaultTimeStepS : dt);
}

inline void apply_terrain_assignments(SimulationKernel &world,
                                      const std::vector<WorldTerrainAssignment> &assignments,
                                      const std::vector<std::size_t> &grouped_indices) {
    for (const std::size_t item_index : grouped_indices) {
        const std::string &terrain_type = assignments[item_index].terrain_type.empty()
                                              ? WorldTerrainAssignment{}.terrain_type
                                              : assignments[item_index].terrain_type;
        world.set_terrain_type(terrain_type);
    }
}

inline void apply_setup_terrain_assignments(SimulationKernel &world,
                                            const std::vector<WorldTerrainAssignment> &assignments,
                                            const std::vector<std::size_t> &grouped_indices) {
    if (grouped_indices.empty()) {
        world.set_terrain_type(WorldTerrainAssignment{}.terrain_type);
        return;
    }
    apply_terrain_assignments(world, assignments, grouped_indices);
}

inline void apply_wind_assignments(SimulationKernel &world,
                                   const std::vector<WorldWindAssignment> &assignments,
                                   const std::vector<std::size_t> &grouped_indices) {
    for (const std::size_t item_index : grouped_indices) {
        const auto &item = assignments[item_index];
        world.set_wind(item.speed_mps, item.dir_from_deg, item.shear_mps_per_km);
    }
}

inline void apply_setup_wind_assignments(SimulationKernel &world,
                                         const std::vector<WorldWindAssignment> &assignments,
                                         const std::vector<std::size_t> &grouped_indices) {
    if (grouped_indices.empty()) {
        const WorldWindAssignment calm{};
        world.set_wind(calm.speed_mps, calm.dir_from_deg, calm.shear_mps_per_km);
        return;
    }
    apply_wind_assignments(world, assignments, grouped_indices);
}

inline void apply_sun_assignments(SimulationKernel &world,
                                  const std::vector<WorldSunAssignment> &assignments,
                                  const std::vector<std::size_t> &grouped_indices) {
    for (const std::size_t item_index : grouped_indices) {
        const auto &item = assignments[item_index];
        world.set_sun_direction(item.azimuth_deg, item.elevation_deg);
    }
}

inline void apply_setup_sun_assignments(SimulationKernel &world,
                                        const std::vector<WorldSunAssignment> &assignments,
                                        const std::vector<std::size_t> &grouped_indices) {
    if (grouped_indices.empty()) {
        // Reset to defaults so a re-setup never inherits a stale sun.
        const WorldSunAssignment noon{};
        world.set_sun_direction(noon.azimuth_deg, noon.elevation_deg);
        return;
    }
    apply_sun_assignments(world, assignments, grouped_indices);
}

inline void apply_setup_geodetic_anchor_assignments(
    SimulationKernel &world, const std::vector<WorldGeodeticAnchorAssignment> &assignments,
    const std::vector<std::size_t> &grouped_indices) {
    // Reset to the documented default so a re-setup never inherits a stale anchor.
    WorldGeodeticAnchorAssignment anchor{};
    for (const std::size_t item_index : grouped_indices) {
        anchor = assignments[item_index];
    }
    world.set_geodetic_anchor(anchor.latitude_deg, anchor.longitude_deg, anchor.height_m);
}

inline void append_zones(SimulationKernel &world, const std::vector<WorldZoneDefinition> &zones,
                         const std::vector<std::size_t> &grouped_indices) {
    for (const std::size_t item_index : grouped_indices) {
        const auto &zone = zones[item_index];
        world.add_zone(zone.name, zone.x, zone.y, zone.width, zone.length, zone.heading,
                       zone.surface_type);
    }
}

inline void replace_zones(SimulationKernel &world, const std::vector<WorldZoneDefinition> &zones,
                          const std::vector<std::size_t> &grouped_indices) {
    world.clear_zones();
    append_zones(world, zones, grouped_indices);
}

inline void
apply_setup_maritime_assignments(SimulationKernel &world,
                                 const std::vector<WorldMaritimeAssignment> &assignments,
                                 const std::vector<std::size_t> &grouped_indices) {
    if (grouped_indices.empty() || !assignments[grouped_indices.front()].configured) {
        world.clear_maritime_state();
        return;
    }
    const auto &item = assignments[grouped_indices.front()];
    world.set_maritime_state(item.sea_state, item.wave_heading_deg, item.wave_period_s);
}

inline std::uint32_t resolve_reset_seed(std::size_t world_index, std::size_t world_count,
                                        const std::vector<std::uint32_t> &seeds) {
    validate_reset_seeds(world_count, seeds);
    std::uint32_t seed = static_cast<std::uint32_t>(42 + world_index);
    if (seeds.size() == world_count) {
        seed = seeds[world_index];
    } else if (seeds.size() == 1) {
        seed = static_cast<std::uint32_t>(seeds[0] + static_cast<std::uint32_t>(world_index));
    }
    return seed;
}

} // namespace world_batch_setup
