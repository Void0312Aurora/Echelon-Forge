#include "echelon_forge/kernel/declarations.h"

#include "echelon_forge/kernel/text.h"

#include <algorithm>
#include <set>
#include <utility>

namespace echelon_forge::kernel {
namespace {

[[nodiscard]] std::string key_label(const DeclarationKey &key) {
    return key.namespace_name + ":" + key.local_id + "@" +
           (key.exact_version ? *key.exact_version : "<unversioned>");
}

[[nodiscard]] std::optional<Diagnostic> key_issue(const DeclarationKey &key,
                                                  const std::string &path) {
    const std::string subject = key_label(key);
    if (!valid_utf8_name(key.namespace_name)) {
        return Diagnostic{"kernel.declaration.invalid_key", path + ".namespace_name", subject,
                          "namespace must be nonempty UTF-8 without NUL"};
    }
    if (!valid_utf8_name(key.local_id)) {
        return Diagnostic{"kernel.declaration.invalid_key", path + ".local_id", subject,
                          "local ID must be nonempty UTF-8 without NUL"};
    }
    if (key.exact_version && !valid_utf8_name(*key.exact_version)) {
        return Diagnostic{"kernel.declaration.invalid_key", path + ".exact_version", subject,
                          "a provided exact version must be nonempty UTF-8 without NUL"};
    }
    return std::nullopt;
}

struct BindingAnalysis {
    std::vector<BoundReference> references;
    std::vector<BindingIssue> issues;
};

// The pending declaration is visible only as a consumer. Target lookup always
// uses the existing index, preserving immediate registration's failure timing.
[[nodiscard]] BindingAnalysis
analyze_bindings(std::span<const DeclarationRecord> records,
                 const std::map<DeclarationKey, std::size_t> &lookup,
                 std::span<const ExplicitReference> references,
                 std::optional<std::span<const RequiredSlots>> required_slots,
                 const DeclarationRecord *pending = nullptr) {
    BindingAnalysis result;
    result.references.reserve(references.size());

    const auto find_record = [&](const DeclarationKey &key) -> const DeclarationRecord * {
        const auto found = lookup.find(key);
        return found == lookup.end() ? nullptr : &records[found->second];
    };
    const auto known_consumer = [&](const DeclarationKey &key) {
        return (pending && key == pending->key) || find_record(key) != nullptr;
    };

    std::map<DeclarationKey, std::size_t> coverage;
    if (required_slots) {
        for (std::size_t index = 0; index < required_slots->size(); ++index) {
            // First occurrence owns a consumer's slot contract. Duplicate
            // required-consumer rows are reported in their source-order pass.
            coverage.emplace((*required_slots)[index].consumer, index);
        }
    }
    std::map<DeclarationKey, std::set<std::string, Utf8Less>> seen_slots;

    for (std::size_t ordinal = 0; ordinal < references.size(); ++ordinal) {
        const auto &reference = references[ordinal];
        const std::string path = "$.references[" + std::to_string(ordinal) + "]";
        const std::size_t issue_begin = result.issues.size();
        const auto add = [&](Diagnostic diagnostic) {
            result.issues.push_back({std::move(diagnostic), reference.consumer, reference.slot,
                                     reference.target, BindingSource::reference, ordinal,
                                     std::nullopt});
        };
        const auto fail = [&](std::string code, std::string field, std::string detail) {
            add({std::move(code), path + field, key_label(reference.consumer), std::move(detail)});
        };

        const auto consumer_issue = key_issue(reference.consumer, path + ".consumer");
        if (consumer_issue) {
            add(*consumer_issue);
        }
        const bool valid_slot = valid_utf8_name(reference.slot);
        if (!valid_slot) {
            fail("kernel.binding.invalid_slot", ".slot", "slot must be nonempty UTF-8 without NUL");
        }
        const auto target_issue = key_issue(reference.target, path + ".target");
        if (target_issue) {
            add(*target_issue);
        }
        const bool valid_kind = valid_utf8_name(reference.expected_kind);
        if (!valid_kind) {
            fail("kernel.binding.invalid_kind", ".expected_kind",
                 "expected kind must be nonempty UTF-8 without NUL");
        }

        if (!consumer_issue && valid_slot) {
            if (!seen_slots[reference.consumer].emplace(reference.slot).second) {
                fail("kernel.binding.duplicate_slot", ".slot",
                     "consumer slot already occurs in an earlier reference");
            }
            if (const auto covered = coverage.find(reference.consumer); covered != coverage.end()) {
                const auto &slots = (*required_slots)[covered->second].slots;
                if (std::find(slots.begin(), slots.end(), reference.slot) == slots.end()) {
                    fail("kernel.binding.extra_slot", ".slot",
                         "slot is not declared by the consumer's required-slot contract");
                }
            }
        }
        if (!consumer_issue) {
            if (pending && reference.consumer != pending->key) {
                fail("kernel.binding.consumer_mismatch", ".consumer",
                     "immediate registration accepts only the pending consumer's references");
            } else if (!known_consumer(reference.consumer)) {
                fail("kernel.binding.unknown_consumer", ".consumer",
                     "consumer is not declared at the requested exact key");
            }
        }

        const DeclarationRecord *target = nullptr;
        if (!target_issue && valid_kind) {
            target = find_record(reference.target);
            if (target) {
                // An exact address has precedence over every other version.
                if (target->kind != reference.expected_kind) {
                    fail("kernel.binding.kind_mismatch", ".target",
                         "expected kind " + reference.expected_kind + "; exact target kind is " +
                             target->kind);
                } else if (reference.expected_content_pin) {
                    if (!target->content_pin) {
                        fail("kernel.binding.content_unavailable", ".expected_content_pin",
                             "target has no content identity for the requested pin");
                    } else if (*target->content_pin != *reference.expected_content_pin) {
                        fail("kernel.binding.content_mismatch", ".expected_content_pin",
                             "target content profile or digest differs from the requested pin");
                    }
                }
            } else {
                bool logical_name_exists = false;
                bool expected_kind_exists = false;
                std::string available_versions;
                std::set<std::string, Utf8Less> available_kinds;
                const DeclarationKey first_version{reference.target.namespace_name,
                                                   reference.target.local_id, std::nullopt};
                for (auto candidate = lookup.lower_bound(first_version); candidate != lookup.end();
                     ++candidate) {
                    const auto &key = candidate->first;
                    if (key.namespace_name != reference.target.namespace_name ||
                        key.local_id != reference.target.local_id) {
                        break;
                    }
                    logical_name_exists = true;
                    const auto &record = records[candidate->second];
                    available_kinds.emplace(record.kind);
                    if (record.kind == reference.expected_kind) {
                        expected_kind_exists = true;
                        if (!available_versions.empty()) {
                            available_versions += ", ";
                        }
                        available_versions +=
                            key.exact_version ? *key.exact_version : "<unversioned>";
                    }
                }
                if (!logical_name_exists) {
                    fail("kernel.binding.missing_reference", ".target",
                         "no declaration has the requested namespace and local ID");
                } else if (!expected_kind_exists) {
                    std::string kinds;
                    for (const auto &kind : available_kinds) {
                        if (!kinds.empty()) {
                            kinds += ", ";
                        }
                        kinds += kind;
                    }
                    fail("kernel.binding.kind_mismatch", ".target",
                         "expected kind " + reference.expected_kind + "; declared kinds: " + kinds);
                } else {
                    fail("kernel.binding.version_mismatch", ".target.exact_version",
                         "no exact version matches; available expected-kind versions: " +
                             available_versions);
                }
            }
        }
        if (result.issues.size() == issue_begin && target) {
            result.references.push_back({reference.consumer, reference.slot, *target, ordinal});
        }
    }

    if (required_slots) {
        for (std::size_t ordinal = 0; ordinal < required_slots->size(); ++ordinal) {
            const auto &required = (*required_slots)[ordinal];
            const std::string path = "$.required_slots[" + std::to_string(ordinal) + "]";
            const auto add = [&](Diagnostic diagnostic, std::string slot,
                                 std::optional<std::size_t> slot_ordinal = std::nullopt) {
                result.issues.push_back({std::move(diagnostic), required.consumer, std::move(slot),
                                         std::nullopt, BindingSource::required_slots, ordinal,
                                         slot_ordinal});
            };
            if (auto issue = key_issue(required.consumer, path + ".consumer")) {
                add(std::move(*issue), {});
                continue;
            }
            if (pending && required.consumer != pending->key) {
                add({"kernel.binding.consumer_mismatch", path + ".consumer",
                     key_label(required.consumer),
                     "immediate registration accepts only the pending consumer's slot contract"},
                    {});
            } else if (!known_consumer(required.consumer)) {
                add({"kernel.binding.unknown_consumer", path + ".consumer",
                     key_label(required.consumer),
                     "required-slot consumer is not declared at the requested exact key"},
                    {});
            }
            if (coverage.at(required.consumer) != ordinal) {
                add({"kernel.binding.duplicate_required_slots", path + ".consumer",
                     key_label(required.consumer),
                     "an earlier required-slot contract already covers this consumer"},
                    {});
                continue;
            }

            std::set<std::string, Utf8Less> declared_slots;
            for (std::size_t slot_ordinal = 0; slot_ordinal < required.slots.size();
                 ++slot_ordinal) {
                const auto &slot = required.slots[slot_ordinal];
                const std::string slot_path = path + ".slots[" + std::to_string(slot_ordinal) + "]";
                if (!valid_utf8_name(slot)) {
                    add({"kernel.binding.invalid_slot", slot_path, key_label(required.consumer),
                         "required slot must be nonempty UTF-8 without NUL"},
                        slot, slot_ordinal);
                    continue;
                }
                if (!declared_slots.emplace(slot).second) {
                    add({"kernel.binding.duplicate_slot", slot_path, key_label(required.consumer),
                         "slot is repeated in the required-slot contract"},
                        slot, slot_ordinal);
                    continue;
                }
                const auto consumer_slots = seen_slots.find(required.consumer);
                if (consumer_slots == seen_slots.end() || !consumer_slots->second.contains(slot)) {
                    add({"kernel.binding.missing_slot", slot_path, key_label(required.consumer),
                         "required slot has no explicit reference"},
                        slot, slot_ordinal);
                }
            }
        }
    }
    return result;
}

} // namespace

bool DeclarationKey::operator<(const DeclarationKey &other) const noexcept {
    if (namespace_name != other.namespace_name) {
        return Utf8Less{}(namespace_name, other.namespace_name);
    }
    if (local_id != other.local_id) {
        return Utf8Less{}(local_id, other.local_id);
    }
    if (exact_version.has_value() != other.exact_version.has_value()) {
        return !exact_version.has_value();
    }
    return exact_version && Utf8Less{}(*exact_version, *other.exact_version);
}

FrozenDeclarations::FrozenDeclarations(std::vector<DeclarationRecord> records,
                                       std::map<DeclarationKey, std::size_t> lookup)
    : records_(std::move(records)), lookup_(std::move(lookup)) {}

std::span<const DeclarationRecord> FrozenDeclarations::records() const noexcept {
    return records_;
}

const DeclarationRecord *FrozenDeclarations::find(const DeclarationKey &key) const noexcept {
    const auto found = lookup_.find(key);
    return found == lookup_.end() ? nullptr : &records_[found->second];
}

FrozenBindings::FrozenBindings(std::vector<BoundReference> references)
    : references_(std::move(references)) {}

std::span<const BoundReference> FrozenBindings::references() const noexcept {
    return references_;
}

const BoundReference *FrozenBindings::find(const DeclarationKey &consumer,
                                           std::string_view slot) const noexcept {
    const auto found =
        std::find_if(references_.begin(), references_.end(), [&](const auto &reference) {
            return reference.consumer == consumer && reference.slot == slot;
        });
    return found == references_.end() ? nullptr : &*found;
}

BindingReport bind_explicit(const FrozenDeclarations &declarations,
                            std::span<const ExplicitReference> references,
                            std::optional<std::span<const RequiredSlots>> required_slots) {
    auto analysis =
        analyze_bindings(declarations.records_, declarations.lookup_, references, required_slots);
    BindingReport report;
    report.issues = std::move(analysis.issues);
    if (report.issues.empty()) {
        report.bindings = FrozenBindings(std::move(analysis.references));
    }
    return report;
}

Status DeclarationIndex::check_registration(const DeclarationRecord &record) const {
    if (frozen_) {
        return Status::failure({"kernel.declaration.frozen",
                                {},
                                key_label(record.key),
                                "declaration index is frozen"});
    }
    if (auto issue = key_issue(record.key, "$.declaration.key")) {
        return Status::failure(std::move(*issue));
    }
    if (const auto *existing = find(record.key)) {
        return Status::failure({"kernel.declaration.duplicate", "$.declaration.key",
                                key_label(record.key),
                                "exact key already declared by " + existing->owner_ref +
                                    "; attempted owner " + record.owner_ref});
    }
    if (!valid_utf8_name(record.kind)) {
        return Status::failure({"kernel.declaration.invalid_kind", "$.declaration.kind",
                                key_label(record.key), "kind must be nonempty UTF-8 without NUL"});
    }
    return Status::success();
}

void DeclarationIndex::append(DeclarationRecord record) {
    records_.push_back(std::move(record));
    try {
        lookup_.emplace(records_.back().key, records_.size() - 1);
    } catch (...) {
        // Keep both containers unchanged if the lookup allocation fails.
        records_.pop_back();
        throw;
    }
}

Status DeclarationIndex::register_raw(const DeclarationRecord &record) {
    auto status = check_registration(record);
    if (!status) {
        return status;
    }
    append(record);
    return Status::success();
}

Status
DeclarationIndex::register_bound(const DeclarationRecord &record,
                                 std::span<const ExplicitReference> references,
                                 std::optional<std::span<const RequiredSlots>> required_slots) {
    auto status = check_registration(record);
    if (!status) {
        return status;
    }
    auto analysis = analyze_bindings(records_, lookup_, references, required_slots, &record);
    if (!analysis.issues.empty()) {
        return Status::failure(std::move(analysis.issues.front().diagnostic));
    }
    append(record);
    return Status::success();
}

Result<FrozenDeclarations> DeclarationIndex::freeze() {
    FrozenDeclarations snapshot(records_, lookup_);
    frozen_ = true;
    return Result<FrozenDeclarations>::success(std::move(snapshot));
}

std::span<const DeclarationRecord> DeclarationIndex::records() const noexcept {
    return records_;
}

const DeclarationRecord *DeclarationIndex::find(const DeclarationKey &key) const noexcept {
    const auto found = lookup_.find(key);
    return found == lookup_.end() ? nullptr : &records_[found->second];
}

} // namespace echelon_forge::kernel
