#include "runtime/contracts/composition/composition_validation.h"

#include "echelon_forge/kernel/graph.h"
#include "echelon_forge/kernel/json.h"
#include "runtime/contracts/composition/canonical_configuration.h"
#include "runtime/contracts/composition/composition_error.h"
#include "runtime/contracts/composition/composition_identity.h"
#include "runtime/contracts/composition/value_primitives.h"
#include "runtime/contracts/json_ingress.h"

#include <algorithm>
#include <array>
#include <cctype>
#include <set>
#include <stdexcept>
#include <string>
#include <tuple>
#include <utility>
#include <vector>

namespace runtime::composition {
namespace {
namespace contracts = composition_contracts;
namespace kernel = echelon_forge::kernel;
namespace detail = composition_validation_detail;
using runtime::composition_detail::is_sha256_hex;

constexpr std::array<std::string_view, 13> kKnownServiceKeys = {
    contracts::kServiceEnvironmentModel,
    contracts::kServiceUnitFactory,
    contracts::kServiceEffectsModel,
    contracts::kServiceSensorModel,
    contracts::kServiceAcousticModel,
    contracts::kServiceControlModel,
    contracts::kServiceGuidanceModel,
    contracts::kServiceEngagementEventRecorder,
    contracts::kServiceEngagementEventStore,
    contracts::kServiceWeaponReleaseDamageBridge,
    contracts::kServiceWeaponRelease,
    contracts::kServiceWorldBatchBackend,
    contracts::kServiceCompositionEvidenceSink,
};

// This is an opaque owner token, not a persisted Runtime ID or a new admitted
// grammar. Encoding every byte (including empty/NUL/invalid UTF-8) preserves the
// former typed-value duplicate/reference diagnostics while Runtime separately
// diagnoses its ID grammar. The kernel can then own the actual index/binding
// mechanics without imposing its name admission on malformed owner values.
[[nodiscard]] std::string token(std::string_view raw) {
    constexpr char hex[] = "0123456789abcdef";
    std::string result = "raw:";
    result.reserve(result.size() + raw.size() * 2);
    for (const unsigned char byte : raw) {
        result.push_back(hex[byte >> 4]);
        result.push_back(hex[byte & 0xf]);
    }
    return result;
}

[[nodiscard]] bool is_identifier(std::string_view value) noexcept {
    if (value.empty() || value.size() > 128 || value.front() < 'a' || value.front() > 'z') {
        return false;
    }
    bool after_separator = false;
    for (std::size_t index = 1; index < value.size(); ++index) {
        const char character = value[index];
        const bool alpha_numeric =
            (character >= 'a' && character <= 'z') || (character >= '0' && character <= '9');
        const bool separator = character == '.' || character == '_' || character == '-';
        if ((!alpha_numeric && !separator) || (separator && after_separator)) return false;
        after_separator = separator;
    }
    return !after_separator;
}

[[nodiscard]] bool is_version(std::string_view value) noexcept {
    std::size_t index = 0;
    for (int field = 0; field < 3; ++field) {
        const auto start = index;
        while (index < value.size() && value[index] >= '0' && value[index] <= '9')
            ++index;
        if (index == start) return false;
        if (field < 2) {
            if (index >= value.size() || value[index] != '.') return false;
            ++index;
        }
    }
    if (index == value.size()) return true;
    if (value[index] != '-' && value[index] != '+') return false;
    if (++index == value.size()) return false;
    for (; index < value.size(); ++index) {
        const auto character = static_cast<unsigned char>(value[index]);
        if (!std::isalnum(character) && value[index] != '.' && value[index] != '-') return false;
    }
    return true;
}

[[nodiscard]] bool is_known_service(std::string_view key) noexcept {
    return std::find(kKnownServiceKeys.begin(), kKnownServiceKeys.end(), key) !=
           kKnownServiceKeys.end();
}

void validate_canonical_configuration(contracts::CompositionValidationResult &result,
                                      std::string_view encoded, std::string_view path,
                                      std::string_view subject) {
    if (encoded.empty()) {
        result.add_issue(std::string(contracts::kErrorInvalidJsonType), std::string(path),
                         std::string(subject) + ": canonical JSON is required");
        return;
    }
    auto parsed = parse_bounded_json(encoded);
    if (!parsed) {
        result.add_issue(std::string(contracts::kErrorInvalidJsonType), std::string(path),
                         std::string(subject) + ": " + parsed.error().detail);
        return;
    }
    auto canonical = canonical_runtime_configuration(parsed.value().root());
    if (!canonical) {
        result.add_issue(canonical.error().code, std::string(path), std::string(subject));
    } else if (canonical.value() != encoded) {
        result.add_issue(std::string(contracts::kErrorInvalidJsonType), std::string(path),
                         std::string(subject) +
                             ": expected compact JSON with UTF-8 byte-sorted object keys");
    }
}

template <typename Range>
void validate_unique_strings(contracts::CompositionValidationResult &result, const Range &values,
                             std::string_view path) {
    kernel::DeclarationIndex values_index;
    for (const auto &value : values) {
        if (value.empty()) {
            result.add_issue(std::string(contracts::kErrorInvalidJsonType), std::string(path),
                             "array entries must not be empty");
        }
        auto registered = values_index.register_raw({detail::declaration_key("array_value", value),
                                                     "array_value", "runtime", std::nullopt, 0});
        if (!registered) {
            if (registered.error().code != "kernel.declaration.duplicate") {
                throw std::logic_error("Runtime array-token registration failed");
            }
            result.add_issue(std::string(contracts::kErrorDuplicateValue), std::string(path),
                             value);
        }
    }
}

template <typename Range>
void validate_nonempty_array(contracts::CompositionValidationResult &result, const Range &values,
                             std::string_view path) {
    if (values.empty()) {
        result.add_issue(std::string(contracts::kErrorInvalidJsonType), std::string(path),
                         "array must not be empty");
    }
}

[[nodiscard]] const contracts::CompositionProviderDescriptor *
provider_for(const contracts::SimulationCompositionManifest &manifest,
             const kernel::FrozenDeclarations &declarations, std::string_view id) {
    const auto *record = declarations.find(detail::declaration_key("provider", id));
    return record ? &manifest.providers[record->payload_index] : nullptr;
}
[[nodiscard]] const contracts::CompositionSystemContribution *
system_for(const contracts::SimulationCompositionManifest &manifest,
           const kernel::FrozenDeclarations &declarations, std::string_view id) {
    const auto *record = declarations.find(detail::declaration_key("system", id));
    return record ? &manifest.system_contributions[record->payload_index] : nullptr;
}

[[nodiscard]] const std::vector<std::string> *
required_services(const contracts::SimulationCompositionManifest &manifest,
                  const kernel::FrozenDeclarations &declarations,
                  const contracts::CompositionServiceBinding &binding) {
    if (binding.consumer_kind == "provider") {
        const auto *consumer = provider_for(manifest, declarations, binding.consumer_id);
        return consumer ? &consumer->required_services : nullptr;
    }
    if (binding.consumer_kind == "system") {
        const auto *consumer = system_for(manifest, declarations, binding.consumer_id);
        return consumer ? &consumer->required_services : nullptr;
    }
    return nullptr;
}

void validate_bindings(const contracts::SimulationCompositionManifest &manifest,
                       const kernel::FrozenDeclarations &declarations,
                       contracts::CompositionValidationResult &result) {
    std::vector<kernel::ExplicitReference> references;
    references.reserve(manifest.service_bindings.size());
    for (const auto &binding : manifest.service_bindings) {
        const bool known_kind =
            binding.consumer_kind == "provider" || binding.consumer_kind == "system";
        references.push_back(
            {detail::declaration_key(known_kind ? binding.consumer_kind : "invalid_consumer",
                                     binding.consumer_id),
             token(binding.service_key), detail::declaration_key("provider", binding.provider_id),
             "provider", std::nullopt});
    }
    std::vector<kernel::RequiredSlots> slots;
    std::vector<const kernel::DeclarationRecord *> consumers;
    for (const auto &record : declarations.records()) {
        const std::vector<std::string> *required = nullptr;
        if (record.kind == "provider") {
            required = &manifest.providers[record.payload_index].required_services;
        } else if (record.kind == "system") {
            required = &manifest.system_contributions[record.payload_index].required_services;
        }
        if (!required) continue;
        kernel::RequiredSlots row{record.key, {}};
        for (const auto &service : *required)
            row.slots.push_back(token(service));
        slots.push_back(std::move(row));
        consumers.push_back(&record);
    }
    // The common binder, not a Runtime count/map, owns duplicate slots, missing
    // slots and exact target/consumer joins. Source ordinals map failures back to
    // the original domain values; no encoded token or key-label parsing escapes.
    const auto report = kernel::bind_explicit(declarations, references,
                                              std::span<const kernel::RequiredSlots>(slots));
    for (const auto &issue : report.issues) {
        const auto &code = issue.diagnostic.code;
        if (issue.source == kernel::BindingSource::reference) {
            const auto &binding = manifest.service_bindings[issue.source_ordinal];
            if (code == "kernel.binding.missing_reference") {
                result.add_issue(std::string(contracts::kErrorUnknownProvider),
                                 "$.manifest.service_bindings.provider_id", binding.provider_id);
            } else if (code == "kernel.binding.unknown_consumer" &&
                       (binding.consumer_kind == "provider" || binding.consumer_kind == "system")) {
                result.add_issue(std::string(contracts::kErrorUnknownConsumer),
                                 "$.manifest.service_bindings.consumer_id", binding.consumer_id);
            } else if (code == "kernel.binding.duplicate_slot") {
                const auto *required = required_services(manifest, declarations, binding);
                if (required && std::find(required->begin(), required->end(),
                                          binding.service_key) != required->end()) {
                    result.add_issue(std::string(contracts::kErrorAmbiguousServiceBinding),
                                     binding.consumer_kind == "provider"
                                         ? "$.manifest.providers.required_services"
                                         : "$.manifest.system_contributions.required_services",
                                     binding.consumer_id + ":" + binding.service_key);
                }
            }
        } else if (code == "kernel.binding.missing_slot") {
            const auto &record = *consumers[issue.source_ordinal];
            const bool provider = record.kind == "provider";
            const auto &id =
                provider ? manifest.providers[record.payload_index].provider_id
                         : manifest.system_contributions[record.payload_index].contribution_id;
            const auto &required =
                provider ? manifest.providers[record.payload_index].required_services
                         : manifest.system_contributions[record.payload_index].required_services;
            result.add_issue(std::string(contracts::kErrorMissingServiceBinding),
                             provider ? "$.manifest.providers.required_services"
                                      : "$.manifest.system_contributions.required_services",
                             id + ":" + required[*issue.slot_ordinal]);
        }
        // Extra slots already have the independent owner "does not require"
        // issue. Duplicate required-slot entries already have duplicate_value.
    }
}

struct TopologicalOrder {
    std::vector<std::string> order;
    std::vector<std::string> cycle;
};
[[nodiscard]] TopologicalOrder
stable_topological_order(const contracts::SimulationCompositionManifest &manifest,
                         const kernel::FrozenDeclarations &declarations, std::string_view kind,
                         const std::vector<kernel::DependencyEdge> &edges) {
    std::vector<std::string> nodes;
    for (const auto &record : declarations.records()) {
        if (record.kind == kind) nodes.push_back(record.key.local_id);
    }
    auto graph = kernel::order_dependencies(nodes, edges);
    const auto raw_id = [&](const std::string &id) -> std::string {
        const auto *record = declarations.find({"runtime." + std::string(kind), id, std::nullopt});
        return kind == "provider"
                   ? manifest.providers[record->payload_index].provider_id
                   : manifest.system_contributions[record->payload_index].contribution_id;
    };
    TopologicalOrder result;
    for (const auto &id : graph.order)
        result.order.push_back(raw_id(id));
    for (const auto &id : graph.residual)
        result.cycle.push_back(raw_id(id));
    return result;
}
void edge(std::vector<kernel::DependencyEdge> &edges, std::string_view prerequisite,
          std::string_view dependent) {
    edges.push_back({token(prerequisite), token(dependent)});
}

[[nodiscard]] std::optional<contracts::CompositionScope>
expected_parent(contracts::CompositionScope scope) noexcept {
    switch (scope) {
    case contracts::CompositionScope::application:
        return std::nullopt;
    case contracts::CompositionScope::backend:
        return contracts::CompositionScope::application;
    case contracts::CompositionScope::batch:
        return contracts::CompositionScope::backend;
    case contracts::CompositionScope::world:
        return contracts::CompositionScope::batch;
    case contracts::CompositionScope::episode:
        return contracts::CompositionScope::world;
    }
    return std::nullopt;
}
[[nodiscard]] std::string_view expected_cardinality(contracts::CompositionScope scope) noexcept {
    return scope == contracts::CompositionScope::application ||
                   scope == contracts::CompositionScope::backend
               ? "singleton"
               : "one_per_parent";
}
[[nodiscard]] std::string_view
expected_rebuild_trigger(contracts::CompositionScope scope) noexcept {
    switch (scope) {
    case contracts::CompositionScope::application:
        return "host_reconfiguration_or_shutdown";
    case contracts::CompositionScope::backend:
        return "backend_switch_or_failure";
    case contracts::CompositionScope::batch:
        return "batch_resize_or_reconfiguration";
    case contracts::CompositionScope::world:
        return "world_replacement_or_composition_change";
    case contracts::CompositionScope::episode:
        return "reset_or_episode_completion";
    }
    return {};
}
} // namespace

namespace composition_validation_detail {
kernel::DeclarationKey declaration_key(std::string_view kind, std::string_view raw_id) {
    return {"runtime." + std::string(kind), token(raw_id), std::nullopt};
}

kernel::FrozenDeclarations
collect_declarations(const contracts::SimulationCompositionManifest &manifest,
                     contracts::CompositionValidationResult &result) {
    kernel::DeclarationIndex index;
    const auto add = [&](std::string_view kind, std::string_view id, std::size_t row,
                         std::string_view path) {
        auto registered = index.register_raw(
            {declaration_key(kind, id), std::string(kind), "runtime", std::nullopt, row});
        if (!registered) {
            if (registered.error().code != "kernel.declaration.duplicate") {
                throw std::logic_error("Runtime declaration-token registration failed");
            }
            result.add_issue(std::string(contracts::kErrorDuplicateId), std::string(path),
                             std::string(id));
        }
    };
    for (std::size_t i = 0; i < manifest.plugins.size(); ++i)
        add("plugin", manifest.plugins[i].plugin_id, i, "$.manifest.plugins");
    for (std::size_t i = 0; i < manifest.providers.size(); ++i)
        add("provider", manifest.providers[i].provider_id, i, "$.manifest.providers");
    for (std::size_t i = 0; i < manifest.component_contributions.size(); ++i)
        add("component", manifest.component_contributions[i].component_id, i,
            "$.manifest.component_contributions");
    for (std::size_t i = 0; i < manifest.system_contributions.size(); ++i)
        add("system", manifest.system_contributions[i].contribution_id, i,
            "$.manifest.system_contributions");
    auto frozen = index.freeze();
    if (!frozen) throw std::logic_error("Runtime declaration freeze failed");
    return std::move(frozen).value();
}

void normalize_issues(contracts::CompositionValidationResult &result) {
    auto &issues = result.issues;
    std::sort(issues.begin(), issues.end(), [](const auto &left, const auto &right) {
        return std::tie(left.code, left.path, left.detail) <
               std::tie(right.code, right.path, right.detail);
    });
    issues.erase(std::unique(issues.begin(), issues.end(),
                             [](const auto &left, const auto &right) {
                                 return left.code == right.code && left.path == right.path &&
                                        left.detail == right.detail;
                             }),
                 issues.end());
    result.valid = issues.empty();
}

void validate_values(const contracts::ResolvedSimulationComposition &resolved,
                     const kernel::FrozenDeclarations &declarations,
                     contracts::CompositionValidationResult &result) {
    const auto &manifest = resolved.manifest;
    if (resolved.schema_version != contracts::kResolvedManifestSchemaVersion) {
        result.add_issue(std::string(contracts::kErrorUnsupportedSchemaVersion), "$.schema_version",
                         std::string(contracts::kResolvedManifestSchemaVersion));
    }
    if (resolved.resolver_contract_version != contracts::kResolverContractVersion) {
        result.add_issue(std::string(contracts::kErrorUnsupportedSchemaVersion),
                         "$.resolver_contract_version",
                         std::string(contracts::kResolverContractVersion));
    }
    if (!is_sha256_hex(resolved.requested_manifest_sha256)) {
        result.add_issue(std::string(contracts::kErrorInvalidIdentifier),
                         "$.requested_manifest_sha256", "expected lowercase SHA-256");
    }
    if (!is_sha256_hex(resolved.resolved_manifest_sha256)) {
        result.add_issue(std::string(contracts::kErrorInvalidIdentifier),
                         "$.resolved_manifest_sha256", "expected lowercase SHA-256");
    }
    if (manifest.schema_version != contracts::kManifestSchemaVersion) {
        result.add_issue(std::string(contracts::kErrorUnsupportedSchemaVersion),
                         "$.manifest.schema_version",
                         std::string(contracts::kManifestSchemaVersion));
    }
    if (manifest.contract_versions.composition != contracts::kCompositionContractVersion) {
        result.add_issue(std::string(contracts::kErrorUnsupportedSchemaVersion),
                         "$.manifest.contract_versions.composition",
                         std::string(contracts::kCompositionContractVersion));
    }
    if (!is_identifier(manifest.composition_id)) {
        result.add_issue(std::string(contracts::kErrorInvalidIdentifier),
                         "$.manifest.composition_id", manifest.composition_id);
    }
    for (const auto *version :
         {&manifest.contract_versions.composition, &manifest.contract_versions.runtime,
          &manifest.contract_versions.content, &manifest.contract_versions.stage,
          &manifest.requested_profile.profile_version}) {
        if (!is_version(*version))
            result.add_issue(std::string(contracts::kErrorInvalidVersion),
                             "$.manifest.contract_versions", *version);
    }
    if (!is_identifier(manifest.requested_profile.profile_id)) {
        result.add_issue(std::string(contracts::kErrorInvalidIdentifier),
                         "$.manifest.requested_profile.profile_id",
                         manifest.requested_profile.profile_id);
    }
    validate_nonempty_array(result, manifest.plugins, "$.manifest.plugins");
    validate_nonempty_array(result, manifest.providers, "$.manifest.providers");
    for (const auto &plugin : manifest.plugins) {
        if (!is_identifier(plugin.plugin_id) || !is_identifier(plugin.implementation_id))
            result.add_issue(std::string(contracts::kErrorInvalidIdentifier), "$.manifest.plugins",
                             plugin.plugin_id);
        if (!is_version(plugin.plugin_version))
            result.add_issue(std::string(contracts::kErrorInvalidVersion), "$.manifest.plugins",
                             plugin.plugin_version);
        validate_unique_strings(result, plugin.host_support, "$.manifest.plugins.host_support");
        validate_nonempty_array(result, plugin.host_support, "$.manifest.plugins.host_support");
        for (const auto &host : plugin.host_support) {
            if (host != "native" && host != "cordis")
                result.add_issue(std::string(contracts::kErrorInvalidJsonType),
                                 "$.manifest.plugins.host_support", host);
        }
        validate_unique_strings(result, plugin.required_capabilities,
                                "$.manifest.plugins.required_capabilities");
        validate_unique_strings(result, plugin.conflicts, "$.manifest.plugins.conflicts");
        if (plugin.composition_contract_range.empty())
            result.add_issue(std::string(contracts::kErrorInvalidJsonType),
                             "$.manifest.plugins.composition_contract_range", plugin.plugin_id);
        if (plugin.determinism_class != "truth_affecting_deterministic" &&
            plugin.determinism_class != "diagnostics_only")
            result.add_issue(std::string(contracts::kErrorInvalidJsonType),
                             "$.manifest.plugins.determinism_class", plugin.determinism_class);
        if (plugin.artifact.kind != "repository_builtin" &&
            plugin.artifact.kind != "native_package" && plugin.artifact.kind != "cordis_package")
            result.add_issue(std::string(contracts::kErrorInvalidJsonType),
                             "$.manifest.plugins.artifact.kind", plugin.artifact.kind);
        if (plugin.artifact.identity.empty())
            result.add_issue(std::string(contracts::kErrorInvalidJsonType),
                             "$.manifest.plugins.artifact.identity", plugin.plugin_id);
        if (plugin.artifact.sha256 && !is_sha256_hex(*plugin.artifact.sha256))
            result.add_issue(std::string(contracts::kErrorInvalidIdentifier),
                             "$.manifest.plugins.artifact.sha256", plugin.plugin_id);
        validate_canonical_configuration(result, plugin.canonical_configuration_json,
                                         "$.manifest.plugins.configuration", plugin.plugin_id);
    }
    for (const auto &provider : manifest.providers) {
        if (!is_identifier(provider.provider_id) || !is_identifier(provider.plugin_id))
            result.add_issue(std::string(contracts::kErrorInvalidIdentifier),
                             "$.manifest.providers", provider.provider_id);
        if (!is_version(provider.implementation_version))
            result.add_issue(std::string(contracts::kErrorInvalidVersion),
                             "$.manifest.providers.implementation_version",
                             provider.implementation_version);
        if (!declarations.find(declaration_key("plugin", provider.plugin_id)))
            result.add_issue(std::string(contracts::kErrorUnknownPlugin),
                             "$.manifest.providers.plugin_id", provider.plugin_id);
        if (!contracts::is_valid_scope(provider.scope))
            result.add_issue(std::string(contracts::kErrorInvalidScopePolicy),
                             "$.manifest.providers.scope", provider.provider_id);
        if (provider.cardinality != "one_per_scope")
            result.add_issue(std::string(contracts::kErrorInvalidScopePolicy),
                             "$.manifest.providers.cardinality", provider.provider_id);
        validate_unique_strings(result, provider.offered_services,
                                "$.manifest.providers.offered_services");
        validate_unique_strings(result, provider.required_services,
                                "$.manifest.providers.required_services");
        validate_unique_strings(result, provider.required_capabilities,
                                "$.manifest.providers.required_capabilities");
        validate_unique_strings(result, provider.after_provider_ids,
                                "$.manifest.providers.after_provider_ids");
        validate_unique_strings(result, provider.conflicts, "$.manifest.providers.conflicts");
        validate_nonempty_array(result, provider.offered_services,
                                "$.manifest.providers.offered_services");
        if (provider.restart_policy != "rebuild_scope_generation" &&
            provider.restart_policy != "process_restart" &&
            provider.restart_policy != "diagnostics_restart")
            result.add_issue(std::string(contracts::kErrorInvalidJsonType),
                             "$.manifest.providers.restart_policy", provider.provider_id);
        if (provider.teardown_policy != "reverse_dependency_order")
            result.add_issue(std::string(contracts::kErrorInvalidJsonType),
                             "$.manifest.providers.teardown_policy", provider.provider_id);
        for (const auto &service : provider.offered_services) {
            if (!is_known_service(service))
                result.add_issue(std::string(contracts::kErrorUnknownService),
                                 "$.manifest.providers.offered_services", service);
        }
        for (const auto &service : provider.required_services) {
            if (!is_known_service(service))
                result.add_issue(std::string(contracts::kErrorUnknownService),
                                 "$.manifest.providers.required_services", service);
        }
        validate_canonical_configuration(result, provider.canonical_configuration_json,
                                         "$.manifest.providers.configuration",
                                         provider.provider_id);
    }
    for (const auto &component : manifest.component_contributions) {
        if (component.component_id.empty() || !is_identifier(component.registration_id))
            result.add_issue(std::string(contracts::kErrorInvalidIdentifier),
                             "$.manifest.component_contributions", component.component_id);
        if (!declarations.find(declaration_key("plugin", component.plugin_id)))
            result.add_issue(std::string(contracts::kErrorUnknownPlugin),
                             "$.manifest.component_contributions.plugin_id", component.plugin_id);
    }
    for (const auto &system : manifest.system_contributions) {
        if (!is_identifier(system.contribution_id) ||
            !is_identifier(system.registration_factory_id))
            result.add_issue(std::string(contracts::kErrorInvalidIdentifier),
                             "$.manifest.system_contributions", system.contribution_id);
        if (!declarations.find(declaration_key("plugin", system.plugin_id)))
            result.add_issue(std::string(contracts::kErrorUnknownPlugin),
                             "$.manifest.system_contributions.plugin_id", system.plugin_id);
        validate_unique_strings(result, system.required_services,
                                "$.manifest.system_contributions.required_services");
        validate_unique_strings(result, system.required_components,
                                "$.manifest.system_contributions.required_components");
        validate_unique_strings(result, system.provided_components,
                                "$.manifest.system_contributions.provided_components");
        validate_unique_strings(result, system.semantic_stage_ids,
                                "$.manifest.system_contributions.semantic_stage_ids");
        validate_unique_strings(result, system.executable_node_ids,
                                "$.manifest.system_contributions.executable_node_ids");
        validate_unique_strings(result, system.read_state_shards,
                                "$.manifest.system_contributions.read_state_shards");
        validate_unique_strings(result, system.write_state_shards,
                                "$.manifest.system_contributions.write_state_shards");
        validate_unique_strings(result, system.required_barriers,
                                "$.manifest.system_contributions.required_barriers");
        validate_unique_strings(result, system.required_capabilities,
                                "$.manifest.system_contributions.required_capabilities");
        validate_unique_strings(result, system.after, "$.manifest.system_contributions.after");
        validate_unique_strings(result, system.before, "$.manifest.system_contributions.before");
        validate_unique_strings(result, system.conflicts,
                                "$.manifest.system_contributions.conflicts");
        if (system.domain != "common" && system.domain != "air" && system.domain != "naval" &&
            system.domain != "ground" && system.domain != "cross_domain" &&
            system.domain != "diagnostics")
            result.add_issue(std::string(contracts::kErrorInvalidJsonType),
                             "$.manifest.system_contributions.domain", system.domain);
        for (const auto &service : system.required_services) {
            if (!is_known_service(service))
                result.add_issue(std::string(contracts::kErrorUnknownService),
                                 "$.manifest.system_contributions.required_services", service);
        }
        for (const auto &component : system.required_components) {
            if (!declarations.find(declaration_key("component", component)))
                result.add_issue(std::string(contracts::kErrorUnknownComponent),
                                 "$.manifest.system_contributions.required_components", component);
        }
    }

    validate_bindings(manifest, declarations, result);
    std::vector<kernel::DependencyEdge> provider_edges;
    std::vector<kernel::DependencyEdge> system_edges;
    for (const auto &binding : manifest.service_bindings) {
        const auto *supplier = provider_for(manifest, declarations, binding.provider_id);
        if (!is_known_service(binding.service_key))
            result.add_issue(std::string(contracts::kErrorUnknownService),
                             "$.manifest.service_bindings.service_key", binding.service_key);
        if (binding.consumer_kind == "provider" || binding.consumer_kind == "system") {
            const auto *required = required_services(manifest, declarations, binding);
            if (required && std::find(required->begin(), required->end(), binding.service_key) ==
                                required->end()) {
                result.add_issue(std::string(contracts::kErrorUnknownService),
                                 "$.manifest.service_bindings.service_key",
                                 binding.consumer_kind == "provider"
                                     ? "provider consumer does not require service"
                                     : "system consumer does not require service");
            }
            if (binding.consumer_kind == "provider") {
                const auto *consumer = provider_for(manifest, declarations, binding.consumer_id);
                if (supplier && consumer) {
                    if (!contracts::can_supply_scope(supplier->scope, consumer->scope))
                        result.add_issue(std::string(contracts::kErrorScopeCaptureViolation),
                                         "$.manifest.service_bindings",
                                         binding.provider_id + "->" + binding.consumer_id);
                    edge(provider_edges, binding.provider_id, binding.consumer_id);
                }
            }
        } else {
            result.add_issue(std::string(contracts::kErrorInvalidJsonType),
                             "$.manifest.service_bindings.consumer_kind", binding.consumer_kind);
        }
        if (supplier &&
            std::find(supplier->offered_services.begin(), supplier->offered_services.end(),
                      binding.service_key) == supplier->offered_services.end())
            result.add_issue(std::string(contracts::kErrorServiceNotOffered),
                             "$.manifest.service_bindings.provider_id",
                             binding.provider_id + ":" + binding.service_key);
    }
    for (const auto &record : declarations.records()) {
        if (record.kind == "provider") {
            const auto &provider = manifest.providers[record.payload_index];
            for (const auto &dependency : provider.after_provider_ids) {
                if (!declarations.find(declaration_key("provider", dependency)))
                    result.add_issue(std::string(contracts::kErrorUnknownProvider),
                                     "$.manifest.providers.after_provider_ids", dependency);
                else
                    edge(provider_edges, dependency, provider.provider_id);
            }
            for (const auto &conflict : provider.conflicts) {
                if (declarations.find(declaration_key("provider", conflict)))
                    result.add_issue(std::string(contracts::kErrorProviderConflict),
                                     "$.manifest.providers.conflicts",
                                     provider.provider_id + ":" + conflict);
            }
        } else if (record.kind == "system") {
            const auto &system = manifest.system_contributions[record.payload_index];
            for (const auto &dependency : system.after) {
                if (!declarations.find(declaration_key("system", dependency)))
                    result.add_issue(std::string(contracts::kErrorUnknownSystemDependency),
                                     "$.manifest.system_contributions.after", dependency);
                else
                    edge(system_edges, dependency, system.contribution_id);
            }
            for (const auto &successor : system.before) {
                if (!declarations.find(declaration_key("system", successor)))
                    result.add_issue(std::string(contracts::kErrorUnknownSystemDependency),
                                     "$.manifest.system_contributions.before", successor);
                else
                    edge(system_edges, system.contribution_id, successor);
            }
            for (const auto &conflict : system.conflicts) {
                if (declarations.find(declaration_key("system", conflict)))
                    result.add_issue(std::string(contracts::kErrorSystemConflict),
                                     "$.manifest.system_contributions.conflicts",
                                     system.contribution_id + ":" + conflict);
            }
        }
    }
    const auto provider_order =
        stable_topological_order(manifest, declarations, "provider", provider_edges);
    if (!provider_order.cycle.empty())
        result.add_issue(std::string(contracts::kErrorProviderDependencyCycle),
                         "$.manifest.providers", provider_order.cycle.front());
    else if (provider_order.order != resolved.provider_construction_order)
        result.add_issue(std::string(kErrorResolvedOrderMismatch), "$.provider_construction_order",
                         "resolved provider order is not the stable native order");
    const auto system_order =
        stable_topological_order(manifest, declarations, "system", system_edges);
    if (!system_order.cycle.empty())
        result.add_issue(std::string(contracts::kErrorSystemDependencyCycle),
                         "$.manifest.system_contributions", system_order.cycle.front());
    else if (system_order.order != resolved.system_registration_order)
        result.add_issue(std::string(kErrorResolvedOrderMismatch), "$.system_registration_order",
                         "resolved system order is not the stable native order");

    if (!is_identifier(manifest.backend_request.backend_profile_id))
        result.add_issue(std::string(contracts::kErrorInvalidIdentifier),
                         "$.manifest.backend_request.backend_profile_id",
                         manifest.backend_request.backend_profile_id);
    validate_unique_strings(result, manifest.backend_request.required_capabilities,
                            "$.manifest.backend_request.required_capabilities");
    const auto *backend =
        provider_for(manifest, declarations, manifest.backend_request.provider_id);
    if (!backend ||
        std::find(backend->offered_services.begin(), backend->offered_services.end(),
                  contracts::kServiceWorldBatchBackend) == backend->offered_services.end())
        result.add_issue(std::string(contracts::kErrorBackendProviderMismatch),
                         "$.manifest.backend_request.provider_id",
                         manifest.backend_request.provider_id);
    std::set<contracts::CompositionScope> scope_rows;
    for (const auto &policy : manifest.scope_policies) {
        const bool valid_scope = contracts::is_valid_scope(policy.scope);
        const bool valid_parent =
            !policy.parent_scope || contracts::is_valid_scope(*policy.parent_scope);
        if (!valid_scope || !valid_parent || !scope_rows.emplace(policy.scope).second ||
            policy.parent_scope != expected_parent(policy.scope) ||
            policy.cardinality != expected_cardinality(policy.scope) ||
            policy.rebuild_trigger != expected_rebuild_trigger(policy.scope)) {
            result.add_issue(std::string(contracts::kErrorInvalidScopePolicy),
                             "$.manifest.scope_policies",
                             std::string(contracts::to_string(policy.scope)));
        }
    }
    if (scope_rows.size() != 5)
        result.add_issue(std::string(contracts::kErrorInvalidScopePolicy),
                         "$.manifest.scope_policies", "exact five-scope hierarchy is required");
    const auto &reconfiguration = manifest.reconfiguration_policy;
    if (reconfiguration.truth_affecting_change != "rebuild_scope_generation" ||
        reconfiguration.active_episode_change != "forbidden")
        result.add_issue(std::string(contracts::kErrorInvalidReconfigurationPolicy),
                         "$.manifest.reconfiguration_policy",
                         "truth-affecting active mutation is forbidden");
    validate_unique_strings(result, reconfiguration.allowed_barriers,
                            "$.manifest.reconfiguration_policy.allowed_barriers");
    validate_nonempty_array(result, reconfiguration.allowed_barriers,
                            "$.manifest.reconfiguration_policy.allowed_barriers");
    const auto &evidence = manifest.evidence_policy;
    if (evidence.canonicalization != contracts::kCanonicalizationId ||
        evidence.hash_algorithm != contracts::kCanonicalHashAlgorithm ||
        !evidence.include_provider_versions || !evidence.include_graph_hash ||
        !evidence.include_scope_generations)
        result.add_issue(std::string(contracts::kErrorInvalidEvidencePolicy),
                         "$.manifest.evidence_policy", "v1 evidence identity fields are mandatory");
    validate_unique_strings(result, manifest.compatibility_claims,
                            "$.manifest.compatibility_claims");
    if (is_sha256_hex(resolved.requested_manifest_sha256) &&
        is_sha256_hex(resolved.resolved_manifest_sha256)) {
        const auto identity = compute_composition_identity(resolved);
        if (!identity)
            result.add_issue(identity.error().code, identity.error().subject,
                             identity.error().detail);
        else {
            if (identity.value().requested_manifest_sha256 != resolved.requested_manifest_sha256)
                result.add_issue(std::string(kErrorManifestHashMismatch),
                                 "$.requested_manifest_sha256",
                                 identity.value().requested_manifest_sha256);
            if (identity.value().resolved_manifest_sha256 != resolved.resolved_manifest_sha256)
                result.add_issue(std::string(kErrorManifestHashMismatch),
                                 "$.resolved_manifest_sha256",
                                 identity.value().resolved_manifest_sha256);
        }
    }
}
} // namespace composition_validation_detail

composition_contracts::CompositionValidationResult validate_resolved_composition_value(
    const composition_contracts::ResolvedSimulationComposition &resolved) {
    composition_contracts::CompositionValidationResult result;
    auto declarations =
        composition_validation_detail::collect_declarations(resolved.manifest, result);
    composition_validation_detail::validate_values(resolved, declarations, result);
    composition_validation_detail::normalize_issues(result);
    return result;
}
} // namespace runtime::composition
