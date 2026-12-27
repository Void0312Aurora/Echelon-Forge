#pragma once

#include <bit>
#include <cstdint>
#include <memory>
#include <utility>

#include "runtime/contracts/state_source_reference.h"

class SimulationKernel;
class WorldBatchRuntime;

namespace runtime::environment {

// Detached reading of the existing effective scalar elevation (metres),
// including its existing analytic fallback. It is NOT the raw paired raster
// query, a datum conversion, a coherent surface sample, or movement permission.
class TerrainElevationReadout {
  public:
    [[nodiscard]] std::uint64_t world_index() const noexcept { return world_index_; }
    [[nodiscard]] const state::StateSourceReference &source() const noexcept { return source_; }
    [[nodiscard]] double x_m() const noexcept { return x_m_; }
    [[nodiscard]] double y_m() const noexcept { return y_m_; }
    [[nodiscard]] double elevation_m() const noexcept { return elevation_m_; }

  private:
    friend class ::SimulationKernel;
    friend class ::WorldBatchRuntime;

    TerrainElevationReadout(std::uint64_t world_index, state::StateSourceReference source,
                            double x_m, double y_m, double elevation_m)
        : world_index_(world_index), source_(std::move(source)), x_m_(x_m), y_m_(y_m),
          elevation_m_(elevation_m) {}

    [[nodiscard]] bool same_current_source(const TerrainElevationReadout &other) const noexcept {
        return world_index_ == other.world_index_ && source_.same_current_source(other.source_) &&
               std::bit_cast<std::uint64_t>(x_m_) == std::bit_cast<std::uint64_t>(other.x_m_) &&
               std::bit_cast<std::uint64_t>(y_m_) == std::bit_cast<std::uint64_t>(other.y_m_) &&
               std::bit_cast<std::uint64_t>(elevation_m_) ==
                   std::bit_cast<std::uint64_t>(other.elevation_m_);
    }

    std::uint64_t world_index_;
    state::StateSourceReference source_;
    double x_m_;
    double y_m_;
    double elevation_m_;
};

} // namespace runtime::environment
