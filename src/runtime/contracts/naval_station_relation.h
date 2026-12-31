#pragma once

#include "runtime/contracts/state_source_reference.h"
#include "runtime/contracts/world_batch_contracts.h"

#include <memory>
#include <string>
#include <utility>
#include <vector>

class SimulationKernel;
class WorldBatchRuntime;

namespace runtime::naval {

struct StationRelationEdge {
    std::uint64_t entity_id = 0;
    std::uint64_t entity_serial = 0;
    MissionCommandNaval::StationingDirective station;
    std::uint64_t reference_serial = 0;
    bool operator==(const StationRelationEdge &) const = default;
};

// Value-current index of selected sources' existing NavalCommandIntent station
// relations. Target motion is deliberately not a dependency: ShipMotion samples
// its prior physical publication each step. The logical label orders the set
// of source serials; edges use this owner's local id order. Matching labels
// do not establish a shared World lifetime, currentness or write permission.
class StationRelationReadout {
  public:
    [[nodiscard]] std::uint64_t world_index() const noexcept { return world_index_; }
    [[nodiscard]] const state::StateSourceReference &source() const noexcept { return source_; }
    [[nodiscard]] const std::vector<StationRelationEdge> &edges() const noexcept { return *edges_; }

  private:
    friend class ::SimulationKernel;
    friend class ::WorldBatchRuntime;
    StationRelationReadout(std::uint64_t world_index, state::StateSourceReference source,
                           std::shared_ptr<const std::vector<StationRelationEdge>> edges)
        : world_index_(world_index), source_(std::move(source)), edges_(std::move(edges)) {}
    [[nodiscard]] bool same_current_source(const StationRelationReadout &other) const noexcept {
        return world_index_ == other.world_index_ && source_.same_current_source(other.source_) &&
               *edges_ == *other.edges_;
    }
    std::uint64_t world_index_;
    state::StateSourceReference source_;
    std::shared_ptr<const std::vector<StationRelationEdge>> edges_;
};

struct StationRelationUpdate {
    std::uint64_t entity_id = 0;
    MissionCommandNaval::StationingDirective station;
};

// Explicit trusted native setup authority for exactly the selected source rows,
// not read/decision/Agency permission, a queued order or a transferable resource.
// Copies share one reservation. Dropping its last copy releases it; success
// consumes it. Failed validation preserves both commands and the reservation.
class StationRelationWriter {
  public:
    [[nodiscard]] const std::string &writer_id() const noexcept { return writer_id_; }
    [[nodiscard]] std::uint64_t world_index() const noexcept { return expected_.world_index(); }

  private:
    friend class ::SimulationKernel;
    StationRelationWriter(std::string writer_id, StationRelationReadout expected,
                          std::shared_ptr<const void> authority)
        : writer_id_(std::move(writer_id)), expected_(std::move(expected)),
          authority_(std::move(authority)) {}
    std::string writer_id_;
    StationRelationReadout expected_;
    std::shared_ptr<const void> authority_;
};

} // namespace runtime::naval
