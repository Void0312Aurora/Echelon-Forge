#pragma once

#include <cstdint>
#include <memory>
#include <stdexcept>
#include <string>
#include <utility>

namespace runtime::state {

enum class StateKind : std::uint8_t { Entity, Field, Relation };

// Owner-local semantic source facts shared by actual entity and field readers.
// Labels/revisions are not content pins, grants, portable identities or leases.
// The weak scope distinguishes live instances without retaining their owners;
// only the actual owner can establish currentness against its present source.
class StateSourceReference {
  public:
    StateSourceReference(StateKind kind, std::string state_id, std::uint64_t logical_revision,
                         std::string representation_id, std::uint64_t representation_revision,
                         std::weak_ptr<const void> owner_epoch)
        : kind_(kind), state_id_(std::move(state_id)), logical_revision_(logical_revision),
          representation_id_(std::move(representation_id)),
          representation_revision_(representation_revision), owner_epoch_(std::move(owner_epoch)) {
        if (state_id_.empty() || representation_id_.empty()) {
            throw std::invalid_argument("state source requires semantic and representation labels");
        }
    }

    [[nodiscard]] StateKind kind() const noexcept { return kind_; }
    [[nodiscard]] const std::string &state_id() const noexcept { return state_id_; }
    [[nodiscard]] std::uint64_t logical_revision() const noexcept { return logical_revision_; }
    [[nodiscard]] const std::string &representation_id() const noexcept {
        return representation_id_;
    }
    [[nodiscard]] std::uint64_t representation_revision() const noexcept {
        return representation_revision_;
    }

    // An enclosing World lifetime does not replace the provider/source lifetime.
    // Both must still match. Detached users cannot certify either token.
    [[nodiscard]] StateSourceReference within_scope(std::weak_ptr<const void> scope_epoch) const {
        auto scoped = *this;
        scoped.scope_epoch_ = std::move(scope_epoch);
        scoped.has_scope_ = true;
        return scoped;
    }

    [[nodiscard]] bool same_state_instance(const StateSourceReference &other) const noexcept {
        return !owner_epoch_.expired() && !other.owner_epoch_.expired() &&
               !owner_epoch_.owner_before(other.owner_epoch_) &&
               !other.owner_epoch_.owner_before(owner_epoch_) && kind_ == other.kind_ &&
               state_id_ == other.state_id_ && has_scope_ == other.has_scope_ &&
               (!has_scope_ || (!scope_epoch_.expired() && !other.scope_epoch_.expired() &&
                                !scope_epoch_.owner_before(other.scope_epoch_) &&
                                !other.scope_epoch_.owner_before(scope_epoch_)));
    }

    [[nodiscard]] bool same_logical_revision(const StateSourceReference &other) const noexcept {
        return same_state_instance(other) && logical_revision_ == other.logical_revision_;
    }

    [[nodiscard]] bool same_current_source(const StateSourceReference &other) const noexcept {
        return same_logical_revision(other) && representation_id_ == other.representation_id_ &&
               representation_revision_ == other.representation_revision_;
    }

  private:
    StateKind kind_;
    std::string state_id_;
    std::uint64_t logical_revision_;
    std::string representation_id_;
    std::uint64_t representation_revision_;
    std::weak_ptr<const void> owner_epoch_;
    std::weak_ptr<const void> scope_epoch_;
    bool has_scope_ = false;
};

} // namespace runtime::state
