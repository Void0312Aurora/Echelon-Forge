#pragma once

#include "runtime/contracts/environment/terrain_elevation_readout.h"

#include <memory>
#include <string>
#include <utility>

class SimulationKernel;

namespace runtime::environment {

// Internal native setup authority, not a public identity, resource pin, Policy
// grant, read lease or persistent state. Only the actual kernel can issue it.
// The selected scope is the complete effective terrain Field in one World;
// numerical cells/tiles do not acquire independent commit ownership.
class TerrainResourceWriter {
  public:
    [[nodiscard]] const std::string &writer_id() const noexcept { return writer_id_; }
    [[nodiscard]] std::uint64_t world_index() const noexcept { return expected_.world_index(); }

  private:
    friend class ::SimulationKernel;
    TerrainResourceWriter(std::string writer_id, TerrainElevationReadout expected,
                          std::shared_ptr<const void> authority)
        : writer_id_(std::move(writer_id)), expected_(std::move(expected)),
          authority_(std::move(authority)) {}

    std::string writer_id_;
    TerrainElevationReadout expected_;
    // Keeps only the ephemeral authority alive, never the native owner/provider.
    std::shared_ptr<const void> authority_;
};

} // namespace runtime::environment
