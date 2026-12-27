#include "runtime/contracts/composition/composition_json.h"

#include "echelon_forge/kernel/json.h"
#include "runtime/contracts/composition/canonical_configuration.h"
#include "runtime/contracts/json_ingress.h"

#include <initializer_list>
#include <optional>
#include <string>
#include <utility>
#include <vector>

namespace runtime::composition {
namespace {

namespace contracts = composition_contracts;
namespace kernel = echelon_forge::kernel;
using Cursor = kernel::JsonCursor;

// Runtime keeps its stable error categories and legacy subject spelling. The
// structural reader owns type checks, closed-object ordering and actual paths.
class ParseContext {
  public:
    [[nodiscard]] bool failed() const noexcept { return error_.has_value(); }

    [[nodiscard]] kernel::Diagnostic take_error() { return std::move(error_.value()); }

    void fail(std::string_view code, std::string subject, std::string detail,
              std::string path = {}) {
        if (!error_) {
            if (path.empty()) {
                path = subject;
            }
            error_ = runtime_error(code, std::move(subject), std::move(detail), std::move(path));
        }
    }

    void fail_reader(const kernel::Diagnostic &issue, std::string subject = {}) {
        const auto code =
            issue.code == "kernel.json.unexpected_field" ? contracts::kErrorUnexpectedField
            : issue.code == "kernel.json.missing_field"  ? contracts::kErrorMissingField
                                                         : contracts::kErrorInvalidJsonType;
        fail(code, subject.empty() ? issue.path : std::move(subject), issue.detail, issue.path);
    }

    [[nodiscard]] bool exact_object(const Cursor &value, std::string_view path,
                                    std::initializer_list<std::string_view> fields) {
        const auto issues = kernel::exact_object(value, fields);
        if (issues.empty()) {
            return true;
        }
        const auto &issue = issues.front();
        const bool field_issue = issue.code == "kernel.json.unexpected_field" ||
                                 issue.code == "kernel.json.missing_field";
        fail_reader(issue,
                    field_issue ? std::string(path) + "." + issue.subject : std::string(path));
        return false;
    }

    [[nodiscard]] std::string string_field(const Cursor &object, std::string_view field,
                                           std::string_view path) {
        const std::string subject = std::string(path) + "." + std::string(field);
        auto member = object.member(field);
        if (!member) {
            fail_reader(member.error(), subject);
            return {};
        }
        auto result = kernel::read_string(member.value());
        if (!result) {
            fail_reader(result.error(), subject);
            return {};
        }
        return std::move(result).value();
    }

    [[nodiscard]] bool bool_field(const Cursor &object, std::string_view field,
                                  std::string_view path) {
        const std::string subject = std::string(path) + "." + std::string(field);
        auto member = object.member(field);
        if (!member) {
            fail_reader(member.error(), subject);
            return false;
        }
        auto result = kernel::read_bool(member.value());
        if (!result) {
            fail_reader(result.error(), subject);
            return false;
        }
        return result.value();
    }

    [[nodiscard]] std::vector<std::string> string_array(const Cursor &value,
                                                        std::string_view path) {
        auto result = kernel::read_string_array(value);
        if (!result) {
            const auto &issue = result.error();
            // All schema-owned array names are identifiers. Keep their old
            // subject prefix while the reader supplies the failing element.
            const auto suffix = std::string_view(issue.path).substr(value.path().size());
            fail_reader(issue, std::string(path) + std::string(suffix));
            return {};
        }
        return std::move(result).value();
    }

  private:
    std::optional<kernel::Diagnostic> error_;
};

[[nodiscard]] std::string canonical_configuration(ParseContext &context, const Cursor &value) {
    auto result = canonical_runtime_configuration(value);
    if (!result) {
        const auto &issue = result.error();
        context.fail(issue.code, issue.subject, issue.detail, issue.path);
        return {};
    }
    return std::move(result).value();
}

[[nodiscard]] std::optional<contracts::CompositionScope>
parse_scope(ParseContext &context, const Cursor &value, std::string_view path) {
    auto text = kernel::read_string(value);
    if (!text) {
        context.fail(contracts::kErrorInvalidJsonType, std::string(path), "expected scope string",
                     std::string(value.path()));
        return std::nullopt;
    }
    const auto &scope = text.value();
    if (scope == contracts::kScopeApplication) {
        return contracts::CompositionScope::application;
    }
    if (scope == contracts::kScopeBackend) {
        return contracts::CompositionScope::backend;
    }
    if (scope == contracts::kScopeBatch) {
        return contracts::CompositionScope::batch;
    }
    if (scope == contracts::kScopeWorld) {
        return contracts::CompositionScope::world;
    }
    if (scope == contracts::kScopeEpisode) {
        return contracts::CompositionScope::episode;
    }
    context.fail(contracts::kErrorInvalidScopePolicy, std::string(path), scope,
                 std::string(value.path()));
    return std::nullopt;
}

[[nodiscard]] contracts::CompositionArtifactRef
parse_artifact(ParseContext &context, const Cursor &value, std::string_view path) {
    contracts::CompositionArtifactRef result;
    if (!context.exact_object(value, path, {"kind", "identity", "sha256"})) {
        return result;
    }
    result.kind = context.string_field(value, "kind", path);
    result.identity = context.string_field(value, "identity", path);
    const auto digest = value.member("sha256").value();
    if (digest.kind() == kernel::JsonKind::null) {
        result.sha256 = std::nullopt;
    } else {
        auto text = kernel::read_string(digest);
        if (text) {
            result.sha256 = std::move(text).value();
        } else {
            context.fail(contracts::kErrorInvalidJsonType, std::string(path) + ".sha256",
                         "expected string or null", std::string(digest.path()));
        }
    }
    return result;
}

[[nodiscard]] contracts::CompositionPluginDescriptor
parse_plugin(ParseContext &context, const Cursor &value, std::string_view path) {
    contracts::CompositionPluginDescriptor result;
    if (!context.exact_object(value, path,
                              {
                                  "plugin_id",
                                  "implementation_id",
                                  "plugin_version",
                                  "composition_contract_range",
                                  "host_support",
                                  "determinism_class",
                                  "artifact",
                                  "required_capabilities",
                                  "conflicts",
                                  "configuration",
                              })) {
        return result;
    }
    result.plugin_id = context.string_field(value, "plugin_id", path);
    result.implementation_id = context.string_field(value, "implementation_id", path);
    result.plugin_version = context.string_field(value, "plugin_version", path);
    result.composition_contract_range =
        context.string_field(value, "composition_contract_range", path);
    result.host_support = context.string_array(value.member("host_support").value(),
                                               std::string(path) + ".host_support");
    result.determinism_class = context.string_field(value, "determinism_class", path);
    result.artifact =
        parse_artifact(context, value.member("artifact").value(), std::string(path) + ".artifact");
    result.required_capabilities =
        context.string_array(value.member("required_capabilities").value(),
                             std::string(path) + ".required_capabilities");
    result.conflicts =
        context.string_array(value.member("conflicts").value(), std::string(path) + ".conflicts");
    result.canonical_configuration_json =
        canonical_configuration(context, value.member("configuration").value());
    return result;
}

[[nodiscard]] contracts::CompositionProviderDescriptor
parse_provider(ParseContext &context, const Cursor &value, std::string_view path) {
    contracts::CompositionProviderDescriptor result;
    if (!context.exact_object(value, path,
                              {
                                  "provider_id",
                                  "plugin_id",
                                  "implementation_version",
                                  "scope",
                                  "cardinality",
                                  "offered_services",
                                  "required_services",
                                  "required_capabilities",
                                  "conflicts",
                                  "after_provider_ids",
                                  "restart_policy",
                                  "teardown_policy",
                                  "configuration",
                              })) {
        return result;
    }
    result.provider_id = context.string_field(value, "provider_id", path);
    result.plugin_id = context.string_field(value, "plugin_id", path);
    result.implementation_version = context.string_field(value, "implementation_version", path);
    const auto scope =
        parse_scope(context, value.member("scope").value(), std::string(path) + ".scope");
    if (scope) {
        result.scope = *scope;
    }
    result.cardinality = context.string_field(value, "cardinality", path);
    result.offered_services = context.string_array(value.member("offered_services").value(),
                                                   std::string(path) + ".offered_services");
    result.required_services = context.string_array(value.member("required_services").value(),
                                                    std::string(path) + ".required_services");
    result.required_capabilities =
        context.string_array(value.member("required_capabilities").value(),
                             std::string(path) + ".required_capabilities");
    result.conflicts =
        context.string_array(value.member("conflicts").value(), std::string(path) + ".conflicts");
    result.after_provider_ids = context.string_array(value.member("after_provider_ids").value(),
                                                     std::string(path) + ".after_provider_ids");
    result.restart_policy = context.string_field(value, "restart_policy", path);
    result.teardown_policy = context.string_field(value, "teardown_policy", path);
    result.canonical_configuration_json =
        canonical_configuration(context, value.member("configuration").value());
    return result;
}

[[nodiscard]] contracts::CompositionSystemContribution
parse_system(ParseContext &context, const Cursor &value, std::string_view path) {
    contracts::CompositionSystemContribution result;
    if (!context.exact_object(value, path,
                              {
                                  "contribution_id",
                                  "plugin_id",
                                  "registration_factory_id",
                                  "domain",
                                  "required_services",
                                  "required_components",
                                  "provided_components",
                                  "semantic_stage_ids",
                                  "executable_node_ids",
                                  "read_state_shards",
                                  "write_state_shards",
                                  "required_barriers",
                                  "required_capabilities",
                                  "conflicts",
                                  "after",
                                  "before",
                              })) {
        return result;
    }
    result.contribution_id = context.string_field(value, "contribution_id", path);
    result.plugin_id = context.string_field(value, "plugin_id", path);
    result.registration_factory_id = context.string_field(value, "registration_factory_id", path);
    result.domain = context.string_field(value, "domain", path);
    const auto parse_array = [&](std::string_view field) {
        return context.string_array(value.member(field).value(),
                                    std::string(path) + "." + std::string(field));
    };
    result.required_services = parse_array("required_services");
    result.required_components = parse_array("required_components");
    result.provided_components = parse_array("provided_components");
    result.semantic_stage_ids = parse_array("semantic_stage_ids");
    result.executable_node_ids = parse_array("executable_node_ids");
    result.read_state_shards = parse_array("read_state_shards");
    result.write_state_shards = parse_array("write_state_shards");
    result.required_barriers = parse_array("required_barriers");
    result.required_capabilities = parse_array("required_capabilities");
    result.conflicts = parse_array("conflicts");
    result.after = parse_array("after");
    result.before = parse_array("before");
    return result;
}

[[nodiscard]] ManifestParseResult parse_manifest_value(ParseContext &context, const Cursor &root,
                                                       std::string base_path) {
    contracts::SimulationCompositionManifest manifest;
    if (!context.exact_object(root, base_path,
                              {
                                  "schema_version",
                                  "composition_id",
                                  "contract_versions",
                                  "requested_profile",
                                  "plugins",
                                  "providers",
                                  "service_bindings",
                                  "component_contributions",
                                  "system_contributions",
                                  "backend_request",
                                  "scope_policies",
                                  "reconfiguration_policy",
                                  "evidence_policy",
                                  "compatibility_claims",
                              })) {
        return ManifestParseResult::failure(context.take_error());
    }
    manifest.schema_version = context.string_field(root, "schema_version", base_path);
    manifest.composition_id = context.string_field(root, "composition_id", base_path);

    const auto versions = root.member("contract_versions").value();
    const std::string versions_path = base_path + ".contract_versions";
    if (context.exact_object(versions, versions_path,
                             {"composition", "runtime", "content", "stage"})) {
        manifest.contract_versions = {
            context.string_field(versions, "composition", versions_path),
            context.string_field(versions, "runtime", versions_path),
            context.string_field(versions, "content", versions_path),
            context.string_field(versions, "stage", versions_path),
        };
    }

    const auto profile = root.member("requested_profile").value();
    const std::string profile_path = base_path + ".requested_profile";
    if (context.exact_object(profile, profile_path, {"profile_id", "profile_version"})) {
        manifest.requested_profile = {
            context.string_field(profile, "profile_id", profile_path),
            context.string_field(profile, "profile_version", profile_path),
        };
    }

    // These loops lower named Runtime DTO arrays, not structural JSON primitives.
    const auto parse_object_array = [&](std::string_view field, auto &&parser, auto &target) {
        const auto values = root.member(field).value();
        const std::string field_path = base_path + "." + std::string(field);
        if (values.kind() != kernel::JsonKind::array) {
            context.fail(contracts::kErrorInvalidJsonType, field_path, "expected array",
                         std::string(values.path()));
            return;
        }
        target.reserve(values.size());
        for (std::size_t index = 0; index < values.size() && !context.failed(); ++index) {
            target.push_back(parser(context, values.element(index).value(),
                                    field_path + "[" + std::to_string(index) + "]"));
        }
    };
    parse_object_array("plugins", parse_plugin, manifest.plugins);
    parse_object_array("providers", parse_provider, manifest.providers);

    const auto bindings = root.member("service_bindings").value();
    const std::string bindings_path = base_path + ".service_bindings";
    if (bindings.kind() != kernel::JsonKind::array) {
        context.fail(contracts::kErrorInvalidJsonType, bindings_path, "expected array",
                     std::string(bindings.path()));
    } else {
        for (std::size_t index = 0; index < bindings.size() && !context.failed(); ++index) {
            const auto path = bindings_path + "[" + std::to_string(index) + "]";
            const auto value = bindings.element(index).value();
            if (!context.exact_object(
                    value, path, {"consumer_kind", "consumer_id", "service_key", "provider_id"})) {
                break;
            }
            manifest.service_bindings.push_back({
                context.string_field(value, "consumer_kind", path),
                context.string_field(value, "consumer_id", path),
                context.string_field(value, "service_key", path),
                context.string_field(value, "provider_id", path),
            });
        }
    }

    const auto components = root.member("component_contributions").value();
    const std::string components_path = base_path + ".component_contributions";
    if (components.kind() != kernel::JsonKind::array) {
        context.fail(contracts::kErrorInvalidJsonType, components_path, "expected array",
                     std::string(components.path()));
    } else {
        for (std::size_t index = 0; index < components.size() && !context.failed(); ++index) {
            const auto path = components_path + "[" + std::to_string(index) + "]";
            const auto value = components.element(index).value();
            if (!context.exact_object(value, path,
                                      {"component_id", "plugin_id", "registration_id"})) {
                break;
            }
            manifest.component_contributions.push_back({
                context.string_field(value, "component_id", path),
                context.string_field(value, "plugin_id", path),
                context.string_field(value, "registration_id", path),
            });
        }
    }
    parse_object_array("system_contributions", parse_system, manifest.system_contributions);

    const auto backend = root.member("backend_request").value();
    const std::string backend_path = base_path + ".backend_request";
    if (context.exact_object(backend, backend_path,
                             {"backend_profile_id", "provider_id", "required_capabilities"})) {
        manifest.backend_request = {
            context.string_field(backend, "backend_profile_id", backend_path),
            context.string_field(backend, "provider_id", backend_path),
            context.string_array(backend.member("required_capabilities").value(),
                                 backend_path + ".required_capabilities"),
        };
    }

    const auto scopes = root.member("scope_policies").value();
    const std::string scopes_path = base_path + ".scope_policies";
    if (scopes.kind() != kernel::JsonKind::array) {
        context.fail(contracts::kErrorInvalidJsonType, scopes_path, "expected array",
                     std::string(scopes.path()));
    } else {
        for (std::size_t index = 0; index < scopes.size() && !context.failed(); ++index) {
            const auto path = scopes_path + "[" + std::to_string(index) + "]";
            const auto value = scopes.element(index).value();
            if (!context.exact_object(
                    value, path, {"scope", "parent_scope", "cardinality", "rebuild_trigger"})) {
                break;
            }
            const auto scope = parse_scope(context, value.member("scope").value(), path + ".scope");
            const auto parent_value = value.member("parent_scope").value();
            std::optional<contracts::CompositionScope> parent;
            if (parent_value.kind() != kernel::JsonKind::null) {
                parent = parse_scope(context, parent_value, path + ".parent_scope");
            }
            if (scope) {
                manifest.scope_policies.push_back({
                    *scope,
                    parent,
                    context.string_field(value, "cardinality", path),
                    context.string_field(value, "rebuild_trigger", path),
                });
            }
        }
    }

    const auto reconfiguration = root.member("reconfiguration_policy").value();
    const std::string reconfiguration_path = base_path + ".reconfiguration_policy";
    if (context.exact_object(
            reconfiguration, reconfiguration_path,
            {"truth_affecting_change", "active_episode_change", "allowed_barriers"})) {
        manifest.reconfiguration_policy = {
            context.string_field(reconfiguration, "truth_affecting_change", reconfiguration_path),
            context.string_field(reconfiguration, "active_episode_change", reconfiguration_path),
            context.string_array(reconfiguration.member("allowed_barriers").value(),
                                 reconfiguration_path + ".allowed_barriers"),
        };
    }

    const auto evidence = root.member("evidence_policy").value();
    const std::string evidence_path = base_path + ".evidence_policy";
    if (context.exact_object(evidence, evidence_path,
                             {
                                 "canonicalization",
                                 "hash_algorithm",
                                 "include_provider_versions",
                                 "include_graph_hash",
                                 "include_scope_generations",
                             })) {
        manifest.evidence_policy = {
            context.string_field(evidence, "canonicalization", evidence_path),
            context.string_field(evidence, "hash_algorithm", evidence_path),
            context.bool_field(evidence, "include_provider_versions", evidence_path),
            context.bool_field(evidence, "include_graph_hash", evidence_path),
            context.bool_field(evidence, "include_scope_generations", evidence_path),
        };
    }
    manifest.compatibility_claims = context.string_array(
        root.member("compatibility_claims").value(), base_path + ".compatibility_claims");

    if (context.failed()) {
        return ManifestParseResult::failure(context.take_error());
    }
    return ManifestParseResult::success(std::move(manifest));
}

[[nodiscard]] kernel::Result<kernel::JsonDocument>
parse_runtime_document(std::string_view json_text) {
    auto parsed = parse_bounded_json(json_text);
    if (!parsed) {
        const auto &issue = parsed.error();
        const auto subject = issue.code == "kernel.json.duplicate_key" ? issue.path : "$";
        return kernel::Result<kernel::JsonDocument>::failure(
            runtime_error(contracts::kErrorInvalidJsonType, subject, issue.detail, issue.path));
    }
    return parsed;
}

} // namespace

ManifestParseResult parse_simulation_composition_manifest_json(std::string_view json_text) {
    auto parsed = parse_runtime_document(json_text);
    if (!parsed) {
        return ManifestParseResult::failure(parsed.error());
    }
    ParseContext context;
    return parse_manifest_value(context, parsed.value().root(), "$");
}

ResolvedCompositionParseResult parse_resolved_composition_json(std::string_view json_text) {
    auto parsed = parse_runtime_document(json_text);
    if (!parsed) {
        return ResolvedCompositionParseResult::failure(parsed.error());
    }
    const auto root = parsed.value().root();
    ParseContext context;
    if (!context.exact_object(root, "$",
                              {
                                  "schema_version",
                                  "resolver_contract_version",
                                  "requested_manifest_sha256",
                                  "resolved_manifest_sha256",
                                  "provider_construction_order",
                                  "system_registration_order",
                                  "manifest",
                              })) {
        return ResolvedCompositionParseResult::failure(context.take_error());
    }

    contracts::ResolvedSimulationComposition resolved;
    resolved.schema_version = context.string_field(root, "schema_version", "$");
    resolved.resolver_contract_version =
        context.string_field(root, "resolver_contract_version", "$");
    resolved.requested_manifest_sha256 =
        context.string_field(root, "requested_manifest_sha256", "$");
    resolved.resolved_manifest_sha256 = context.string_field(root, "resolved_manifest_sha256", "$");
    resolved.provider_construction_order = context.string_array(
        root.member("provider_construction_order").value(), "$.provider_construction_order");
    resolved.system_registration_order = context.string_array(
        root.member("system_registration_order").value(), "$.system_registration_order");
    auto manifest = parse_manifest_value(context, root.member("manifest").value(), "$.manifest");
    if (!manifest) {
        return ResolvedCompositionParseResult::failure(manifest.error());
    }
    resolved.manifest = std::move(manifest).value();
    if (context.failed()) {
        return ResolvedCompositionParseResult::failure(context.take_error());
    }
    return ResolvedCompositionParseResult::success(std::move(resolved));
}

} // namespace runtime::composition
