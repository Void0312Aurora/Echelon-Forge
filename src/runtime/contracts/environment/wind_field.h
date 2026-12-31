#pragma once

#include "components/basic/environment_data.h"
#include "runtime/contracts/environment/wind_field_parameters.h"
#include "runtime/contracts/state_source_reference.h"

#include <array>
#include <bit>
#include <cmath>
#include <memory>
#include <string>
#include <utility>

class SimulationKernel;
class WorldBatchRuntime;

namespace runtime::environment {

class WindFieldReadout {
  public:
    [[nodiscard]] std::uint64_t world_index() const noexcept { return world_index_; }
    [[nodiscard]] const state::StateSourceReference &source() const noexcept { return source_; }
    [[nodiscard]] double altitude_m() const noexcept { return altitude_m_; }
    [[nodiscard]] Vec3 wind_to_mps() const noexcept { return wind_to_mps_; }

  private:
    friend class ::SimulationKernel;
    friend class ::WorldBatchRuntime;
    WindFieldReadout(std::uint64_t world_index, state::StateSourceReference source,
                     double altitude_m, Vec3 wind)
        : world_index_(world_index), source_(std::move(source)), altitude_m_(altitude_m),
          wind_to_mps_(wind) {}
    [[nodiscard]] bool same_current_source(const WindFieldReadout &other) const noexcept {
        const auto bits = [](double v) { return std::bit_cast<std::uint64_t>(v); };
        return world_index_ == other.world_index_ && source_.same_current_source(other.source_) &&
               bits(altitude_m_) == bits(other.altitude_m_) &&
               std::array{bits(wind_to_mps_.x), bits(wind_to_mps_.y), bits(wind_to_mps_.z)} ==
                   std::array{bits(other.wind_to_mps_.x), bits(other.wind_to_mps_.y),
                              bits(other.wind_to_mps_.z)};
    }
    std::uint64_t world_index_;
    state::StateSourceReference source_;
    double altitude_m_;
    Vec3 wind_to_mps_;
};

// Trusted native setup authority for the whole analytic wind Field, distinct
// from terrain, a read receipt, Policy decision rights or a spatial partition.
// Copies share a reservation; success consumes it, dropping the last releases it.
class WindFieldWriter {
  public:
    [[nodiscard]] const std::string &writer_id() const noexcept { return writer_id_; }
    [[nodiscard]] std::uint64_t world_index() const noexcept { return expected_.world_index(); }

  private:
    friend class ::SimulationKernel;
    WindFieldWriter(std::string id, WindFieldReadout expected,
                    std::shared_ptr<const void> authority)
        : writer_id_(std::move(id)), expected_(std::move(expected)),
          authority_(std::move(authority)) {}
    std::string writer_id_;
    WindFieldReadout expected_;
    std::shared_ptr<const void> authority_;
};

enum class WindFieldAdmission { Admitted, SourceNotCurrent, InvalidParameters };

} // namespace runtime::environment
