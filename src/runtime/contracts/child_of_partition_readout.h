#pragma once

#include <algorithm>
#include <cstdint>
#include <memory>
#include <optional>
#include <utility>
#include <vector>

#include "runtime/contracts/state_source_reference.h"
#include "runtime/contracts/world_batch_contracts.h"

class SimulationKernel;
class WorldBatchRuntime;

namespace runtime::state {

struct ChildOfPartitionNode {
    std::uint64_t entity_id = 0;
    std::uint64_t entity_serial = 0;
    std::uint64_t parent_id = 0; // Zero only for the selected root.

    bool operator==(const ChildOfPartitionNode &) const = default;
};

// Immutable index of the actual SimObject ChildOf subtree of one top-level
// native root. Neither this selection nor its source facts grant read/write
// authority. This is a value-current index, not a causal mutation journal,
// lock, portable entity identity, hierarchy editor or state-transfer codec.
class ChildOfPartitionReadout {
  public:
    [[nodiscard]] WorldEntityRef root() const noexcept { return root_; }
    [[nodiscard]] const StateSourceReference &source() const noexcept { return source_; }
    [[nodiscard]] const std::vector<ChildOfPartitionNode> &nodes() const noexcept {
        return *nodes_;
    }
    [[nodiscard]] std::optional<std::uint64_t> parent_of(std::uint64_t entity_id) const noexcept {
        const auto found = std::lower_bound(
            nodes_->begin(), nodes_->end(), entity_id,
            [](const ChildOfPartitionNode &node, std::uint64_t id) { return node.entity_id < id; });
        if (found == nodes_->end() || found->entity_id != entity_id) return std::nullopt;
        return found->parent_id;
    }

  private:
    friend class ::SimulationKernel;
    friend class ::WorldBatchRuntime;

    ChildOfPartitionReadout(WorldEntityRef root, StateSourceReference source,
                            std::shared_ptr<const std::vector<ChildOfPartitionNode>> nodes)
        : root_(root), source_(std::move(source)), nodes_(std::move(nodes)) {}

    [[nodiscard]] bool same_current_source(const ChildOfPartitionReadout &other) const noexcept {
        return root_.world_index == other.root_.world_index &&
               root_.entity_id == other.root_.entity_id &&
               source_.same_current_source(other.source_) && *nodes_ == *other.nodes_;
    }

    WorldEntityRef root_;
    StateSourceReference source_;
    std::shared_ptr<const std::vector<ChildOfPartitionNode>> nodes_;
};

} // namespace runtime::state
