#include "runtime/contracts/composition/composition_identity.h"
#include "runtime/contracts/composition/canonical_configuration.h"
#include "runtime/contracts/composition/value_primitives.h"
#include "runtime/contracts/json_ingress.h"
#include "echelon_forge/kernel/hash.h"
#include "echelon_forge/kernel/json.h"

#include <nlohmann/json.hpp>

#include <algorithm>
#include <array>
#include <bit>
#include <iomanip>
#include <sstream>
#include <string_view>
#include <utility>
#include <vector>

namespace runtime::composition {
namespace {

namespace contracts = composition_contracts;
namespace kernel = echelon_forge::kernel;
using Json = nlohmann::json;

using composition_detail::is_ascii;

[[nodiscard]] bool json_uses_ascii_text(const Json &value) {
    if (value.is_string()) {
        return is_ascii(value.get_ref<const std::string &>());
    }
    if (value.is_array()) {
        return std::all_of(value.begin(), value.end(), json_uses_ascii_text);
    }
    if (value.is_object()) {
        for (auto iterator = value.begin(); iterator != value.end(); ++iterator) {
            if (!is_ascii(iterator.key()) || !json_uses_ascii_text(iterator.value())) {
                return false;
            }
        }
    }
    return true;
}

[[nodiscard]] kernel::Result<Json> parse_configuration(std::string_view encoded,
                                                       std::string subject) {
    auto document = parse_bounded_json(encoded);
    if (!document) {
        return kernel::Result<Json>::failure(
            runtime_error(contracts::kErrorInvalidJsonType, std::move(subject),
                          document.error().detail, document.error().path));
    }
    auto canonical = canonical_runtime_configuration(document.value().root());
    if (!canonical) {
        auto error = canonical.error();
        error.subject = std::move(subject);
        return kernel::Result<Json>::failure(std::move(error));
    }
    return kernel::Result<Json>::success(Json::parse(canonical.value()));
}

[[nodiscard]] kernel::Result<Json>
manifest_json(const contracts::SimulationCompositionManifest &value) {
    const auto manifest = composition_detail::canonical_manifest(value);
    Json plugins = Json::array();
    for (const auto &plugin : manifest.plugins) {
        auto configuration =
            parse_configuration(plugin.canonical_configuration_json, plugin.plugin_id);
        if (!configuration) {
            return kernel::Result<Json>::failure(configuration.error());
        }
        Json artifact = {
            {"identity", plugin.artifact.identity},
            {"kind", plugin.artifact.kind},
            {"sha256",
             plugin.artifact.sha256.has_value() ? Json(*plugin.artifact.sha256) : Json(nullptr)},
        };
        plugins.push_back({
            {"artifact", std::move(artifact)},
            {"composition_contract_range", plugin.composition_contract_range},
            {"configuration", std::move(configuration).value()},
            {"conflicts", plugin.conflicts},
            {"determinism_class", plugin.determinism_class},
            {"host_support", plugin.host_support},
            {"implementation_id", plugin.implementation_id},
            {"plugin_id", plugin.plugin_id},
            {"plugin_version", plugin.plugin_version},
            {"required_capabilities", plugin.required_capabilities},
        });
    }

    Json providers = Json::array();
    for (const auto &provider : manifest.providers) {
        if (!contracts::is_valid_scope(provider.scope)) {
            return kernel::Result<Json>::failure(
                runtime_error(contracts::kErrorInvalidScopePolicy, provider.provider_id,
                              "provider scope is outside the v1 scope domain"));
        }
        auto configuration =
            parse_configuration(provider.canonical_configuration_json, provider.provider_id);
        if (!configuration) {
            return kernel::Result<Json>::failure(configuration.error());
        }
        providers.push_back({
            {"after_provider_ids", provider.after_provider_ids},
            {"cardinality", provider.cardinality},
            {"configuration", std::move(configuration).value()},
            {"conflicts", provider.conflicts},
            {"implementation_version", provider.implementation_version},
            {"offered_services", provider.offered_services},
            {"plugin_id", provider.plugin_id},
            {"provider_id", provider.provider_id},
            {"required_capabilities", provider.required_capabilities},
            {"required_services", provider.required_services},
            {"restart_policy", provider.restart_policy},
            {"scope", contracts::to_string(provider.scope)},
            {"teardown_policy", provider.teardown_policy},
        });
    }

    Json bindings = Json::array();
    for (const auto &binding : manifest.service_bindings) {
        bindings.push_back({
            {"consumer_id", binding.consumer_id},
            {"consumer_kind", binding.consumer_kind},
            {"provider_id", binding.provider_id},
            {"service_key", binding.service_key},
        });
    }

    Json components = Json::array();
    for (const auto &component : manifest.component_contributions) {
        components.push_back({
            {"component_id", component.component_id},
            {"plugin_id", component.plugin_id},
            {"registration_id", component.registration_id},
        });
    }

    Json systems = Json::array();
    for (const auto &system : manifest.system_contributions) {
        systems.push_back({
            {"after", system.after},
            {"before", system.before},
            {"conflicts", system.conflicts},
            {"contribution_id", system.contribution_id},
            {"domain", system.domain},
            {"executable_node_ids", system.executable_node_ids},
            {"plugin_id", system.plugin_id},
            {"provided_components", system.provided_components},
            {"read_state_shards", system.read_state_shards},
            {"registration_factory_id", system.registration_factory_id},
            {"required_barriers", system.required_barriers},
            {"required_capabilities", system.required_capabilities},
            {"required_components", system.required_components},
            {"required_services", system.required_services},
            {"semantic_stage_ids", system.semantic_stage_ids},
            {"write_state_shards", system.write_state_shards},
        });
    }

    Json scopes = Json::array();
    for (const auto &scope : manifest.scope_policies) {
        if (!contracts::is_valid_scope(scope.scope) ||
            (scope.parent_scope.has_value() && !contracts::is_valid_scope(*scope.parent_scope))) {
            return kernel::Result<Json>::failure(runtime_error(
                contracts::kErrorInvalidScopePolicy, "$.manifest.scope_policies",
                "scope policy contains an invalid typed scope", "$.manifest.scope_policies"));
        }
        scopes.push_back({
            {"cardinality", scope.cardinality},
            {"parent_scope", scope.parent_scope.has_value()
                                 ? Json(contracts::to_string(*scope.parent_scope))
                                 : Json(nullptr)},
            {"rebuild_trigger", scope.rebuild_trigger},
            {"scope", contracts::to_string(scope.scope)},
        });
    }

    Json result = {
        {"backend_request",
         {
             {"backend_profile_id", manifest.backend_request.backend_profile_id},
             {"provider_id", manifest.backend_request.provider_id},
             {"required_capabilities", manifest.backend_request.required_capabilities},
         }},
        {"compatibility_claims", manifest.compatibility_claims},
        {"component_contributions", std::move(components)},
        {"composition_id", manifest.composition_id},
        {"contract_versions",
         {
             {"composition", manifest.contract_versions.composition},
             {"content", manifest.contract_versions.content},
             {"runtime", manifest.contract_versions.runtime},
             {"stage", manifest.contract_versions.stage},
         }},
        {"evidence_policy",
         {
             {"canonicalization", manifest.evidence_policy.canonicalization},
             {"hash_algorithm", manifest.evidence_policy.hash_algorithm},
             {"include_graph_hash", manifest.evidence_policy.include_graph_hash},
             {"include_provider_versions", manifest.evidence_policy.include_provider_versions},
             {"include_scope_generations", manifest.evidence_policy.include_scope_generations},
         }},
        {"plugins", std::move(plugins)},
        {"providers", std::move(providers)},
        {"reconfiguration_policy",
         {
             {"active_episode_change", manifest.reconfiguration_policy.active_episode_change},
             {"allowed_barriers", manifest.reconfiguration_policy.allowed_barriers},
             {"truth_affecting_change", manifest.reconfiguration_policy.truth_affecting_change},
         }},
        {"requested_profile",
         {
             {"profile_id", manifest.requested_profile.profile_id},
             {"profile_version", manifest.requested_profile.profile_version},
         }},
        {"schema_version", manifest.schema_version},
        {"scope_policies", std::move(scopes)},
        {"service_bindings", std::move(bindings)},
        {"system_contributions", std::move(systems)},
    };
    if (!json_uses_ascii_text(result)) {
        return kernel::Result<Json>::failure(runtime_error(
            contracts::kErrorInvalidJsonType, "$.manifest",
            "v1 native admission accepts ASCII text only until a shared NFC normalizer is linked",
            "$.manifest"));
    }
    return kernel::Result<Json>::success(std::move(result));
}

} // namespace

CompositionIdentityResult
compute_composition_identity(const composition_contracts::ResolvedSimulationComposition &resolved) {
    auto manifest = manifest_json(resolved.manifest);
    if (!manifest) {
        return CompositionIdentityResult::failure(manifest.error());
    }
    const std::string requested_hash = echelon_forge::kernel::sha256_hex(manifest.value().dump());
    Json resolved_payload = {
        {"manifest", manifest.value()},
        {"provider_construction_order", resolved.provider_construction_order},
        {"requested_manifest_sha256", requested_hash},
        {"resolver_contract_version", resolved.resolver_contract_version},
        {"schema_version", resolved.schema_version},
        {"system_registration_order", resolved.system_registration_order},
    };
    return CompositionIdentityResult::success(
        {requested_hash, echelon_forge::kernel::sha256_hex(resolved_payload.dump())});
}

} // namespace runtime::composition
