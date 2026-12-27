#include "runtime/contracts/runtime_composition_projection_contract.h"
#include "runtime/contracts/composition/value_primitives.h"
#include "runtime/contracts/json_ingress.h"

#include "echelon_forge/kernel/hash.h"
#include "echelon_forge/kernel/json.h"

#include <nlohmann/json.hpp>

#include <algorithm>
#include <array>
#include <exception>
#include <initializer_list>
#include <regex>
#include <set>
#include <string>
#include <string_view>
#include <tuple>
#include <utility>
#include <vector>

namespace runtime::projection_contracts {
namespace {

namespace kernel = echelon_forge::kernel;
using Cursor = kernel::JsonCursor;
using Json = nlohmann::json;
using composition_detail::is_ascii;
using composition_detail::is_sha256_hex;

constexpr std::array<std::string_view, 6> kCategories = {
    kCategoryModel,  kCategorySystem,   kCategoryBackend,
    kCategoryDomain, kCategoryEvidence, kCategorySecurity,
};

void add_issue(ProjectionValidationResult &result, std::string_view code, std::string path,
               std::string detail) {
    result.issues.push_back({std::string(code), std::move(path), std::move(detail)});
}

[[nodiscard]] bool is_identifier(std::string_view value) {
    static const std::regex pattern(R"(^[a-z][a-z0-9]*(?:[._-][a-z0-9]+)*$)");
    return std::regex_match(value.begin(), value.end(), pattern);
}

[[nodiscard]] bool is_version(std::string_view value) {
    static const std::regex pattern(R"(^[0-9]+\.[0-9]+\.[0-9]+(?:[-+][0-9A-Za-z.-]+)?$)");
    return std::regex_match(value.begin(), value.end(), pattern);
}

[[nodiscard]] bool string_equals(const Cursor &value, std::string_view expected) {
    auto text = kernel::read_string(value);
    return text && text.value() == expected;
}

[[nodiscard]] bool string_field(const Cursor &object, const char *field, std::string_view path,
                                ProjectionValidationResult &result, bool identifier = false,
                                bool version = false) {
    auto member = object.member(field);
    if (!member) {
        add_issue(result, "projection.invalid_json_type", std::string(path) + "." + field,
                  "expected string");
        return false;
    }
    auto text = kernel::read_string(member.value());
    if (!text) {
        add_issue(result, "projection.invalid_json_type", std::string(path) + "." + field,
                  "expected string");
        return false;
    }
    const auto &value = text.value();
    if (value.empty() || !is_ascii(value) || (identifier && !is_identifier(value)) ||
        (version && !is_version(value))) {
        add_issue(result,
                  identifier ? "projection.invalid_identifier"
                  : version  ? "projection.invalid_version"
                             : "projection.invalid_string_value",
                  std::string(path) + "." + field, "invalid string value");
        return false;
    }
    return true;
}

[[nodiscard]] bool string_array(const Cursor &object, const char *field, std::string_view path,
                                ProjectionValidationResult &result) {
    auto member = object.member(field);
    if (!member || member.value().kind() != kernel::JsonKind::array) {
        add_issue(result, "projection.invalid_json_type", std::string(path) + "." + field,
                  "expected string array");
        return false;
    }
    std::set<std::string> seen;
    bool valid = true;
    const auto &values = member.value();
    // Projection accumulates each item and duplicate issue rather than adopting
    // the fail-first string-array policy used by the Runtime manifest parser.
    for (std::size_t index = 0U; index < values.size(); ++index) {
        const auto item_path = std::string(path) + "." + field + "[" + std::to_string(index) + "]";
        auto text = kernel::read_string(values.element(index).value());
        if (!text) {
            add_issue(result, "projection.invalid_json_type", item_path, "expected string");
            valid = false;
            continue;
        }
        const auto &value = text.value();
        if (value.empty() || !is_ascii(value)) {
            add_issue(result, "projection.invalid_string_value", item_path,
                      "expected non-empty ASCII NFC string");
            valid = false;
        }
        if (!seen.insert(value).second) {
            add_issue(result, "projection.duplicate_value", std::string(path) + "." + field,
                      "values must be unique");
            valid = false;
        }
    }
    return valid;
}

[[nodiscard]] bool exact_object(const Cursor &value, std::string_view path,
                                std::initializer_list<std::string_view> fields,
                                ProjectionValidationResult &result) {
    const auto issues = kernel::exact_object(value, fields, kernel::MissingFieldOrder::declared);
    for (const auto &issue : issues) {
        if (issue.code == "kernel.json.unexpected_field") {
            add_issue(result, "projection.unexpected_field",
                      std::string(path) + "." + issue.subject, "field is not in v1 contract");
        } else if (issue.code == "kernel.json.missing_field") {
            add_issue(result, "projection.missing_field", std::string(path) + "." + issue.subject,
                      "required field is missing");
        } else {
            add_issue(result, "projection.invalid_json_type", std::string(path), "expected object");
        }
    }
    return issues.empty();
}

// Projection owns an accumulating ASCII/depth/number admission profile. Its
// policy differs from the fail-first Runtime configuration helper; structural
// traversal and primitive decoding still come exclusively from kernel cursors.
[[nodiscard]] bool canonical_value(const Cursor &value, std::string_view path,
                                   ProjectionValidationResult &result, std::size_t depth = 0U) {
    if (depth > 64U) {
        add_issue(result, "projection.configuration_depth_exceeded", std::string(path),
                  "maximum depth is 64");
        return false;
    }
    if (value.kind() == kernel::JsonKind::string) {
        const auto text = kernel::read_string(value);
        if (!is_ascii(text.value())) {
            add_issue(result, "projection.invalid_string_value", std::string(path),
                      "configuration strings must be ASCII");
            return false;
        }
        return true;
    }
    if (value.kind() == kernel::JsonKind::floating) {
        add_issue(result, "projection.noncanonical_configuration", std::string(path),
                  "floating-point values are forbidden");
        return false;
    }
    if (value.kind() == kernel::JsonKind::signed_integer ||
        value.kind() == kernel::JsonKind::unsigned_integer) {
        const auto integer = kernel::read_int64(value);
        if (!integer) {
            add_issue(result, "projection.noncanonical_configuration", std::string(path),
                      "integer outside signed 64-bit range");
            return false;
        }
    }
    if (value.kind() == kernel::JsonKind::array) {
        bool valid = true;
        for (std::size_t index = 0U; index < value.size(); ++index) {
            valid = canonical_value(value.element(index).value(),
                                    std::string(path) + "[" + std::to_string(index) + "]", result,
                                    depth + 1U) &&
                    valid;
        }
        return valid;
    }
    if (value.kind() == kernel::JsonKind::object) {
        bool valid = true;
        const auto members = value.members();
        for (const auto &member : members.value()) {
            if (!is_ascii(member.name)) {
                add_issue(result, "projection.invalid_string_value",
                          std::string(path) + "." + member.name,
                          "configuration keys must be ASCII");
                valid = false;
            }
            valid = canonical_value(member.value, std::string(path) + "." + member.name, result,
                                    depth + 1U) &&
                    valid;
        }
        return valid;
    }
    return true;
}

// The private owned representations below encode the existing projection
// canonical-byte contract; they make no structural/schema admission decisions.
[[nodiscard]] std::string canonical_request(Json request) {
    auto sort_array = [&request](const char *field) {
        auto &values = request[field];
        std::sort(values.begin(), values.end(), [](const Json &left, const Json &right) {
            return left.get<std::string>() < right.get<std::string>();
        });
    };
    sort_array("required_capabilities");
    sort_array("required_policies");
    return request.dump();
}

[[nodiscard]] std::string canonical_authority(Json registry) {
    registry.erase("canonical_json");
    registry.erase("registry_sha256");
    return registry.dump();
}

void validate_request_value(const Cursor &request, ProjectionValidationResult &result) {
    if (!string_equals(request.member("schema_version").value(),
                       "echelon_forge.runtime_composition_request.v1")) {
        add_issue(result, "projection.unsupported_schema_version", "$.schema_version",
                  "request schema version mismatch");
    }
    // Preserve independent failures and the established owner field order.
    (void)string_field(request, "request_id", "$", result, true);
    (void)string_field(request, "request_version", "$", result, false, true);
    const auto versions = request.member("contract_versions").value();
    if (exact_object(versions, "$.contract_versions",
                     {"composition", "runtime", "content", "stage"}, result)) {
        for (const auto field : {"composition", "runtime", "content", "stage"}) {
            (void)string_field(versions, field, "$.contract_versions", result, false, true);
        }
    }
    const auto intent = request.member("intent").value();
    if (exact_object(intent, "$.intent", {"simulation_id", "policy_id", "evaluation_id"}, result)) {
        for (const auto field : {"simulation_id", "policy_id", "evaluation_id"}) {
            (void)string_field(intent, field, "$.intent", result, true);
        }
    }
    const auto profile = request.member("requested_profile").value();
    if (exact_object(profile, "$.requested_profile", {"profile_id", "profile_version"}, result)) {
        (void)string_field(profile, "profile_id", "$.requested_profile", result, true);
        (void)string_field(profile, "profile_version", "$.requested_profile", result, false, true);
    }
    (void)string_array(request, "required_capabilities", "$", result);
    (void)string_array(request, "required_policies", "$", result);
}

[[nodiscard]] std::string expected_owner(std::string_view category) {
    if (category == kCategoryModel) return "owner.model";
    if (category == kCategorySystem) return "owner.scheduler";
    if (category == kCategoryBackend) return "owner.backend";
    if (category == kCategoryDomain) return "owner.domain";
    if (category == kCategoryEvidence) return "owner.evidence";
    if (category == kCategorySecurity) return "owner.security";
    return {};
}

void validate_authority_value(const Cursor &authority, ProjectionValidationResult &result) {
    (void)string_field(authority, "registry_id", "$", result, true);
    (void)string_field(authority, "registry_version", "$", result, false, true);
    if (!string_equals(authority.member("registry_id").value(), kOwnerAuthorityRegistryId) ||
        !string_equals(authority.member("registry_version").value(), "1.0.0")) {
        add_issue(result, "projection.authority_registry_mismatch", "$",
                  "authority identity mismatch");
    }
    const auto categories = authority.member("categories").value();
    if (categories.kind() != kernel::JsonKind::array || categories.size() != kCategories.size()) {
        add_issue(result, "projection.invalid_authority", "$.categories",
                  "authority must list every category exactly once");
        return;
    }
    for (std::size_t index = 0U; index < kCategories.size(); ++index) {
        const auto path = "$.categories[" + std::to_string(index) + "]";
        const auto row = categories.element(index).value();
        if (!exact_object(row, path, {"category", "owner_id"}, result)) {
            continue;
        }
        if (!string_equals(row.member("category").value(), kCategories[index]) ||
            !string_equals(row.member("owner_id").value(), expected_owner(kCategories[index]))) {
            add_issue(result, "projection.invalid_authority", path,
                      "category owner does not match repository authority");
        }
    }
}

[[nodiscard]] std::string canonical_lock(Json lock) {
    lock.erase("canonical_json");
    lock.erase("lock_sha256");
    auto &authorities = lock["category_authorities"];
    std::sort(authorities.begin(), authorities.end(), [](const Json &left, const Json &right) {
        return left.at("category").get<std::string>() < right.at("category").get<std::string>();
    });
    auto &entries = lock["entries"];
    for (auto &entry : entries) {
        auto &capabilities = entry["capabilities"];
        std::sort(capabilities.begin(), capabilities.end(),
                  [](const Json &left, const Json &right) {
                      return left.get<std::string>() < right.get<std::string>();
                  });
    }
    std::sort(entries.begin(), entries.end(), [](const Json &left, const Json &right) {
        return std::tie(left.at("category").get_ref<const std::string &>(),
                        left.at("descriptor_id").get_ref<const std::string &>()) <
               std::tie(right.at("category").get_ref<const std::string &>(),
                        right.at("descriptor_id").get_ref<const std::string &>());
    });
    return lock.dump();
}

} // namespace

ProjectionValidationResult
validate_runtime_composition_projection_json(std::string_view request_json,
                                             std::string_view lock_json,
                                             std::string_view authority_registry_json) {
    ProjectionValidationResult result;
    // Keep all three documents alive for every cursor borrow. Kernel rejects
    // decoded duplicate names before any owner canonical DOM is materialized.
    auto request_document = parse_bounded_json(request_json);
    if (!request_document) {
        add_issue(result, "projection.input_error",
                  request_document.error().code == "kernel.json.duplicate_key"
                      ? request_document.error().path
                      : "$",
                  request_document.error().detail);
        return result;
    }
    auto lock_document = parse_bounded_json(lock_json);
    if (!lock_document) {
        add_issue(result, "projection.input_error",
                  lock_document.error().code == "kernel.json.duplicate_key"
                      ? lock_document.error().path
                      : "$",
                  lock_document.error().detail);
        return result;
    }
    auto authority_document = parse_bounded_json(authority_registry_json);
    if (!authority_document) {
        add_issue(result, "projection.input_error",
                  authority_document.error().code == "kernel.json.duplicate_key"
                      ? authority_document.error().path
                      : "$",
                  authority_document.error().detail);
        return result;
    }
    const auto request = request_document.value().root();
    const auto lock = lock_document.value().root();
    const auto authority = authority_document.value().root();
    try {
        // A private one-time canonical representation retains v1 hash behavior,
        // including diagnostics after invalid float/configuration values. None
        // of the structural validators below parses dumps or uses this DOM.
        const auto request_value = Json::parse(request_json.begin(), request_json.end());
        const auto lock_value = Json::parse(lock_json.begin(), lock_json.end());
        const auto authority_value =
            Json::parse(authority_registry_json.begin(), authority_registry_json.end());
        if (!exact_object(request, "$",
                          {"schema_version", "request_id", "request_version", "contract_versions",
                           "intent", "requested_profile", "required_capabilities",
                           "required_policies", "configuration"},
                          result)) {
            return result;
        }
        if (!exact_object(lock, "$",
                          {"schema_version", "contract_version", "lock_id", "lock_version",
                           "request_schema_version", "request_sha256", "authority_registry_sha256",
                           "category_authorities", "entries", "canonicalization", "hash_algorithm",
                           "canonical_json", "lock_sha256"},
                          result)) {
            return result;
        }
        if (!exact_object(authority, "$",
                          {"schema_version", "registry_id", "registry_version", "categories",
                           "canonicalization", "hash_algorithm", "canonical_json",
                           "registry_sha256"},
                          result)) {
            return result;
        }
        validate_request_value(request, result);
        validate_authority_value(authority, result);
        (void)string_field(lock, "lock_id", "$", result, true);
        (void)string_field(lock, "lock_version", "$", result, false, true);
        if (!string_equals(lock.member("contract_version").value(),
                           kAdmittedCatalogLockContractVersion)) {
            add_issue(result, "projection.unsupported_contract_version", "$.contract_version",
                      "catalog-lock contract version mismatch");
        }
        if (!string_equals(request.member("schema_version").value(),
                           "echelon_forge.runtime_composition_request.v1") ||
            !string_equals(lock.member("schema_version").value(),
                           kAdmittedCatalogLockSchemaVersion) ||
            !string_equals(authority.member("schema_version").value(),
                           kOwnerAuthorityRegistrySchemaVersion) ||
            !string_equals(lock.member("request_schema_version").value(),
                           "echelon_forge.runtime_composition_request.v1")) {
            add_issue(result, "projection.unsupported_schema_version", "$.schema_version",
                      "schema version mismatch");
        }
        if (!string_equals(authority.member("registry_id").value(), kOwnerAuthorityRegistryId) ||
            !string_equals(authority.member("canonicalization").value(), kCanonicalizationId) ||
            !string_equals(authority.member("hash_algorithm").value(), kHashAlgorithm) ||
            !string_equals(lock.member("canonicalization").value(), kCanonicalizationId) ||
            !string_equals(lock.member("hash_algorithm").value(), kHashAlgorithm)) {
            add_issue(result, "projection.invalid_identity", "$.canonicalization",
                      "identity algorithm or registry id mismatch");
        }
        (void)canonical_value(request.member("configuration").value(), "$.configuration", result);
        const auto request_hash = kernel::sha256_hex(canonical_request(request_value));
        const auto authority_hash = kernel::sha256_hex(canonical_authority(authority_value));
        if (!string_equals(authority.member("canonical_json").value(),
                           canonical_authority(authority_value))) {
            add_issue(result, "projection.canonical_bytes_mismatch", "$.canonical_json",
                      "authority canonical bytes mismatch");
        }
        if (!string_equals(authority.member("registry_sha256").value(), authority_hash)) {
            add_issue(result, "projection.identity_mismatch", "$.registry_sha256",
                      "authority identity mismatch");
        }
        if (!string_equals(lock.member("request_sha256").value(), request_hash)) {
            add_issue(result, "projection.request_identity_mismatch", "$.request_sha256",
                      "does not match request");
        }
        if (!string_equals(lock.member("authority_registry_sha256").value(), authority_hash)) {
            add_issue(result, "projection.authority_registry_mismatch",
                      "$.authority_registry_sha256", "does not match authority registry");
        }
        auto recorded_lock_bytes = kernel::read_string(lock.member("canonical_json").value());
        if (!recorded_lock_bytes || recorded_lock_bytes.value() != canonical_lock(lock_value)) {
            add_issue(result, "projection.canonical_bytes_mismatch", "$.canonical_json",
                      "lock canonical bytes mismatch");
        }
        const auto lock_hash = kernel::sha256_hex(canonical_lock(lock_value));
        if (!string_equals(lock.member("lock_sha256").value(), lock_hash)) {
            add_issue(result, "projection.identity_mismatch", "$.lock_sha256",
                      "lock identity mismatch");
        }
        const auto category_authorities = lock.member("category_authorities").value();
        const auto entries = lock.member("entries").value();
        if (category_authorities.kind() != kernel::JsonKind::array ||
            entries.kind() != kernel::JsonKind::array) {
            add_issue(result, "projection.invalid_json_type", "$.entries", "expected arrays");
            result.valid = result.issues.empty();
            return result;
        }
        std::set<std::string> categories;
        std::set<std::string> authority_rows;
        std::set<std::string> entry_categories;
        std::set<std::string> entry_ids;
        std::set<std::string> capabilities;
        for (std::size_t index = 0; index < category_authorities.size(); ++index) {
            const auto authority_row = category_authorities.element(index).value();
            if (!exact_object(authority_row, "$.category_authorities", {"category", "owner_id"},
                              result)) {
                add_issue(result, "projection.invalid_authority", "$.category_authorities",
                          "invalid authority row");
                continue;
            }
            auto category_text = kernel::read_string(authority_row.member("category").value());
            auto owner_text = kernel::read_string(authority_row.member("owner_id").value());
            if (!category_text || !owner_text) {
                add_issue(result, "projection.invalid_authority", "$.category_authorities",
                          "invalid authority row");
                continue;
            }
            const auto &category = category_text.value();
            const auto &owner = owner_text.value();
            if (expected_owner(category).empty() || owner != expected_owner(category)) {
                add_issue(result, "projection.owner_authority_mismatch", "$.category_authorities",
                          "owner does not match repository authority");
            }
            if (!authority_rows.insert(category).second) {
                add_issue(result, "projection.duplicate_value", "$.category_authorities",
                          "category has two owners");
            }
            categories.insert(category);
        }
        for (const auto category : kCategories) {
            if (!categories.contains(std::string(category))) {
                add_issue(result, "projection.missing_category", "$.category_authorities",
                          "authority category is missing");
            }
        }
        for (std::size_t index = 0; index < entries.size(); ++index) {
            const auto entry = entries.element(index).value();
            if (!exact_object(entry, "$.entries",
                              {"category", "owner_id", "descriptor_id", "implementation_id",
                               "implementation_version", "capabilities", "provenance",
                               "trust_decision"},
                              result)) {
                add_issue(result, "projection.invalid_entry", "$.entries", "invalid entry shape");
                continue;
            }
            auto category_text = kernel::read_string(entry.member("category").value());
            auto owner_text = kernel::read_string(entry.member("owner_id").value());
            auto descriptor = kernel::read_string(entry.member("descriptor_id").value());
            auto implementation = kernel::read_string(entry.member("implementation_id").value());
            auto version = kernel::read_string(entry.member("implementation_version").value());
            auto decision = kernel::read_string(entry.member("trust_decision").value());
            if (!category_text || !owner_text || !descriptor || !implementation || !version ||
                !decision) {
                add_issue(result, "projection.invalid_entry", "$.entries",
                          "entry scalar field has wrong type");
                continue;
            }
            const auto &category = category_text.value();
            const auto &owner = owner_text.value();
            entry_categories.insert(category);
            if (expected_owner(category).empty()) {
                add_issue(result, "projection.unknown_category", "$.entries.category",
                          "category is not admitted in v1");
            }
            if (expected_owner(category).empty() || owner != expected_owner(category) ||
                !is_identifier(owner) || !is_identifier(descriptor.value()) ||
                !is_identifier(implementation.value()) || !is_version(version.value())) {
                add_issue(result, "projection.owner_mismatch", "$.entries",
                          "entry owner does not match authority");
            }
            if (decision.value() != "admitted") {
                add_issue(result, "projection.unadmitted_implementation",
                          "$.entries.trust_decision", "only admitted entries may be locked");
            }
            const auto entry_key = category + "\x1f" + descriptor.value();
            if (!entry_ids.insert(entry_key).second) {
                add_issue(result, "projection.duplicate_entry", "$.entries",
                          "descriptor is repeated");
            }
            const auto entry_capabilities = entry.member("capabilities").value();
            if (entry_capabilities.kind() == kernel::JsonKind::array) {
                std::set<std::string> row_capabilities;
                for (std::size_t item = 0; item < entry_capabilities.size(); ++item) {
                    auto capability = kernel::read_string(entry_capabilities.element(item).value());
                    if (!capability || capability.value().empty() ||
                        !is_ascii(capability.value()) ||
                        !row_capabilities.insert(capability.value()).second) {
                        add_issue(result, "projection.invalid_string_value",
                                  "$.entries.capabilities",
                                  "capabilities must be unique non-empty ASCII strings");
                    } else {
                        capabilities.insert(capability.value());
                    }
                }
            } else {
                add_issue(result, "projection.invalid_json_type", "$.entries.capabilities",
                          "expected string array");
            }
            const auto provenance = entry.member("provenance").value();
            if (!exact_object(provenance, "$.entries.provenance",
                              {"artifact_kind", "artifact_identity", "artifact_sha256"}, result)) {
                add_issue(result, "projection.invalid_provenance", "$.entries.provenance",
                          "invalid provenance shape");
            } else {
                auto kind = kernel::read_string(provenance.member("artifact_kind").value());
                auto identity = kernel::read_string(provenance.member("artifact_identity").value());
                if (!kind || !identity) {
                    add_issue(result, "projection.invalid_provenance", "$.entries.provenance",
                              "invalid provenance shape");
                    continue;
                }
                const auto digest = provenance.member("artifact_sha256").value();
                auto digest_text = kernel::read_string(digest);
                const bool valid_digest = digest_text && is_sha256_hex(digest_text.value());
                if (kind.value() != "repository_builtin" && kind.value() != "native_package" &&
                    kind.value() != "cordis_package") {
                    add_issue(result, "projection.invalid_provenance",
                              "$.entries.provenance.artifact_kind", "unknown artifact kind");
                }
                if (identity.value().empty() || !is_ascii(identity.value())) {
                    add_issue(result, "projection.invalid_provenance",
                              "$.entries.provenance.artifact_identity",
                              "invalid artifact identity");
                }
                if (digest.kind() != kernel::JsonKind::null && !valid_digest) {
                    add_issue(result, "projection.invalid_provenance",
                              "$.entries.provenance.artifact_sha256", "expected SHA-256 or null");
                }
                if ((kind.value() == "native_package" || kind.value() == "cordis_package") &&
                    !valid_digest) {
                    add_issue(result, "projection.provenance_hash_required",
                              "$.entries.provenance.artifact_sha256",
                              "package provenance must carry a SHA-256");
                }
            }
        }
        for (const auto category : kCategories) {
            if (!entry_categories.contains(std::string(category))) {
                add_issue(result, "projection.missing_category", "$.entries",
                          "request-bound lock must admit every category");
            }
        }
        const auto required_capabilities = request.member("required_capabilities").value();
        if (required_capabilities.kind() == kernel::JsonKind::array) {
            for (std::size_t index = 0; index < required_capabilities.size(); ++index) {
                auto required = kernel::read_string(required_capabilities.element(index).value());
                if (required && !capabilities.contains(required.value())) {
                    add_issue(result, "projection.unmet_capability", "$.entries",
                              "required capability is not covered");
                }
            }
        }
        result.valid = result.issues.empty();
        return result;
    } catch (const Json::exception &error) {
        add_issue(result, "projection.input_error", "$", error.what());
    } catch (const std::exception &error) {
        add_issue(result, "projection.input_error", "$", error.what());
    }
    result.valid = false;
    return result;
}

} // namespace runtime::projection_contracts
