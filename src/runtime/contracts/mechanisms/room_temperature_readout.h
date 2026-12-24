#pragma once

#include <cmath>
#include <cstdint>
#include <memory>
#include <optional>
#include <stdexcept>
#include <string>
#include <utility>

#include "runtime/contracts/state_source_reference.h"
#include "runtime/contracts/world_batch_contracts.h"

class SimulationKernel;
class WorldBatchRuntime;

namespace runtime::mechanisms::reference_physics {

// Read-only, detached view of one admitted ordinary room's published state.
// The copied source values remain meaningful as history. Currentness can
// only be checked by the selected live owner; the weak epoch is not a lease,
// portable identity, state-transfer resource, or authority to modify a room.
class RoomTemperatureReadout {
  public:
    [[nodiscard]] WorldEntityRef ref() const noexcept { return ref_; }
    // Actual admitted spawn serial (within this owner lifetime), not an artifact digest.
    [[nodiscard]] std::uint64_t source_entity_serial() const noexcept {
        return source_entity_serial_;
    }
    [[nodiscard]] const std::string &binding_id() const noexcept { return binding_id_; }
    [[nodiscard]] const std::string &graph_identity_digest() const noexcept {
        return graph_identity_digest_;
    }
    [[nodiscard]] const std::string &parameter_overrides_sha256() const noexcept {
        return parameter_overrides_sha256_;
    }
    [[nodiscard]] const std::string &identity_digest() const noexcept { return identity_digest_; }
    [[nodiscard]] std::uint64_t publication_index() const noexcept { return publication_index_; }
    [[nodiscard]] const state::StateSourceReference &source() const noexcept { return source_; }
    [[nodiscard]] double source_temperature_kelvin() const noexcept { return source_kelvin_; }
    [[nodiscard]] std::optional<double> source_publication_interval_seconds() const noexcept {
        return source_publication_interval_seconds_;
    }
    [[nodiscard]] const std::string &unit() const noexcept { return unit_; }
    [[nodiscard]] double value() const noexcept {
        return unit_ == "celsius" ? source_kelvin_ - 273.15 : source_kelvin_;
    }

    // Reproject the same source, not an already rounded/derived value. This
    // preserves source identity and the exact original Kelvin representation.
    // No inverse from an arbitrary scalar or aggregate is admitted.
    [[nodiscard]] RoomTemperatureReadout reproject(const std::string &unit) const {
        if (unit != "kelvin" && unit != "celsius") {
            throw std::invalid_argument(
                "room temperature readout supports only kelvin and celsius");
        }
        auto projected = *this;
        projected.unit_ = unit;
        return projected;
    }

  private:
    friend class ::SimulationKernel;
    friend class ::WorldBatchRuntime;

    RoomTemperatureReadout(WorldEntityRef ref, std::uint64_t source_entity_serial,
                           std::string binding_id, std::string graph_identity_digest,
                           std::string parameter_overrides_sha256, std::string identity_digest,
                           std::uint64_t publication_index, double source_kelvin,
                           std::optional<double> source_publication_interval_seconds,
                           std::weak_ptr<const void> owner_epoch)
        : ref_(ref), source_entity_serial_(source_entity_serial),
          binding_id_(std::move(binding_id)),
          graph_identity_digest_(std::move(graph_identity_digest)),
          parameter_overrides_sha256_(std::move(parameter_overrides_sha256)),
          identity_digest_(std::move(identity_digest)), publication_index_(publication_index),
          source_kelvin_(source_kelvin),
          source_publication_interval_seconds_(source_publication_interval_seconds),
          source_(state::StateKind::Entity,
                  "ordinary_room." + std::to_string(source_entity_serial) + ".temperature",
                  publication_index, "ordinary_room.temperature.kelvin.binary64", publication_index,
                  std::move(owner_epoch)) {}

    [[nodiscard]] bool same_current_source(const RoomTemperatureReadout &other) const noexcept {
        return source_.same_current_source(other.source_) &&
               ref_.world_index == other.ref_.world_index &&
               ref_.entity_id == other.ref_.entity_id &&
               source_entity_serial_ == other.source_entity_serial_ &&
               binding_id_ == other.binding_id_ &&
               graph_identity_digest_ == other.graph_identity_digest_ &&
               parameter_overrides_sha256_ == other.parameter_overrides_sha256_ &&
               identity_digest_ == other.identity_digest_ &&
               publication_index_ == other.publication_index_ &&
               source_publication_interval_seconds_ == other.source_publication_interval_seconds_ &&
               source_kelvin_ == other.source_kelvin_ &&
               std::signbit(source_kelvin_) == std::signbit(other.source_kelvin_);
    }

    WorldEntityRef ref_;
    std::uint64_t source_entity_serial_;
    std::string binding_id_;
    std::string graph_identity_digest_;
    std::string parameter_overrides_sha256_;
    std::string identity_digest_;
    std::uint64_t publication_index_;
    double source_kelvin_;
    std::optional<double> source_publication_interval_seconds_;
    state::StateSourceReference source_;
    std::string unit_ = "kelvin";
};

} // namespace runtime::mechanisms::reference_physics
