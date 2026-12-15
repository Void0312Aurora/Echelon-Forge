#pragma once

#include "echelon_forge/kernel/result.h"

#include <cstddef>
#include <map>
#include <optional>
#include <span>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

namespace echelon_forge::kernel {

struct DeclarationKey {
    std::string namespace_name;
    std::string local_id;
    // nullopt is exactly unversioned, not a wildcard or a latest-version request.
    std::optional<std::string> exact_version;

    bool operator==(const DeclarationKey &) const = default;
    [[nodiscard]] bool operator<(const DeclarationKey &other) const noexcept;
};

struct ContentPin {
    // Opaque owner-supplied identity; both fields participate in equality.
    // The kernel neither computes a digest nor selects a canonical profile.
    std::string profile;
    std::string digest;

    bool operator==(const ContentPin &) const = default;
};

struct DeclarationRecord {
    DeclarationKey key;
    std::string kind;
    std::string owner_ref;
    std::optional<ContentPin> content_pin;
    // A token into the associated owner snapshot, not an object or an address.
    std::size_t payload_index = 0;

    bool operator==(const DeclarationRecord &) const = default;
};

struct ExplicitReference {
    DeclarationKey consumer;
    std::string slot;
    DeclarationKey target;
    std::string expected_kind;
    std::optional<ContentPin> expected_content_pin;
};

struct RequiredSlots {
    DeclarationKey consumer;
    std::vector<std::string> slots;
};

class DeclarationIndex;
struct BindingReport;

class FrozenDeclarations {
  public:
    FrozenDeclarations(const FrozenDeclarations &) = default;
    FrozenDeclarations(FrozenDeclarations &&) noexcept = default;
    FrozenDeclarations &operator=(const FrozenDeclarations &other) {
        if (this != &other) {
            FrozenDeclarations copy(other);
            *this = std::move(copy);
        }
        return *this;
    }
    FrozenDeclarations &operator=(FrozenDeclarations &&) noexcept = default;

    // Metadata copies in registration order. Views end with this snapshot.
    [[nodiscard]] std::span<const DeclarationRecord> records() const noexcept;
    [[nodiscard]] const DeclarationRecord *find(const DeclarationKey &key) const noexcept;

  private:
    friend class DeclarationIndex;
    friend BindingReport bind_explicit(const FrozenDeclarations &,
                                       std::span<const ExplicitReference>,
                                       std::optional<std::span<const RequiredSlots>>);
    FrozenDeclarations(std::vector<DeclarationRecord> records,
                       std::map<DeclarationKey, std::size_t> lookup);

    std::vector<DeclarationRecord> records_;
    std::map<DeclarationKey, std::size_t> lookup_;
};

enum class BindingSource { reference, required_slots };

struct BindingIssue {
    Diagnostic diagnostic;
    DeclarationKey consumer;
    std::string slot;
    std::optional<DeclarationKey> target;
    BindingSource source = BindingSource::reference;
    // Zero-based position in references or required_slots, selected by source.
    std::size_t source_ordinal = 0;
    // Present for an issue at a particular required_slots[i].slots[j].
    std::optional<std::size_t> slot_ordinal;
};

struct BoundReference {
    DeclarationKey consumer;
    std::string slot;
    DeclarationRecord target;
    std::size_t source_ordinal = 0;
};

class FrozenBindings {
  public:
    FrozenBindings(const FrozenBindings &) = default;
    FrozenBindings(FrozenBindings &&) noexcept = default;
    FrozenBindings &operator=(const FrozenBindings &other) {
        if (this != &other) {
            FrozenBindings copy(other);
            *this = std::move(copy);
        }
        return *this;
    }
    FrozenBindings &operator=(FrozenBindings &&) noexcept = default;

    // Request order, with detached target metadata and only the owner payload token.
    [[nodiscard]] std::span<const BoundReference> references() const noexcept;
    [[nodiscard]] const BoundReference *find(const DeclarationKey &consumer,
                                             std::string_view slot) const noexcept;

  private:
    friend BindingReport bind_explicit(const FrozenDeclarations &,
                                       std::span<const ExplicitReference>,
                                       std::optional<std::span<const RequiredSlots>>);
    explicit FrozenBindings(std::vector<BoundReference> references);

    std::vector<BoundReference> references_;
};

struct BindingReport {
    // Engaged only on complete success; no usable partial bindings on issues.
    std::optional<FrozenBindings> bindings;
    // Reference issues follow source order, then required-slot source order.
    std::vector<BindingIssue> issues;

    [[nodiscard]] bool valid() const noexcept { return issues.empty() && bindings.has_value(); }
};

[[nodiscard]] BindingReport
bind_explicit(const FrozenDeclarations &declarations, std::span<const ExplicitReference> references,
              std::optional<std::span<const RequiredSlots>> required_slots = std::nullopt);

class DeclarationIndex {
  public:
    DeclarationIndex() = default;
    // Independent structural copies support staging alongside an owner's table.
    DeclarationIndex(const DeclarationIndex &) = default;
    DeclarationIndex(DeclarationIndex &&) noexcept = default;
    DeclarationIndex &operator=(const DeclarationIndex &other) {
        if (this != &other) {
            DeclarationIndex copy(other);
            *this = std::move(copy);
        }
        return *this;
    }
    DeclarationIndex &operator=(DeclarationIndex &&) noexcept = default;

    [[nodiscard]] Status register_raw(const DeclarationRecord &record);
    // Duplicate check precedes binding. Only the pending consumer's references
    // are accepted, and targets must already be registered: a pending self
    // reference is not resolved by the record that has yet to be appended.
    [[nodiscard]] Status
    register_bound(const DeclarationRecord &record, std::span<const ExplicitReference> references,
                   std::optional<std::span<const RequiredSlots>> required_slots = std::nullopt);
    // One-way registration closure; repeat calls return equivalent detached copies.
    [[nodiscard]] Result<FrozenDeclarations> freeze();
    [[nodiscard]] bool frozen() const noexcept { return frozen_; }
    [[nodiscard]] std::span<const DeclarationRecord> records() const noexcept;
    [[nodiscard]] const DeclarationRecord *find(const DeclarationKey &key) const noexcept;

  private:
    [[nodiscard]] Status check_registration(const DeclarationRecord &record) const;
    void append(DeclarationRecord record);

    bool frozen_ = false;
    std::vector<DeclarationRecord> records_;
    std::map<DeclarationKey, std::size_t> lookup_;
};

} // namespace echelon_forge::kernel
