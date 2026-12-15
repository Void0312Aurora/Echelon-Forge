#include "runtime/composition/runtime_factory.h"

#include "runtime/contracts/composition/value_primitives.h"

#include <nlohmann/json.hpp>

#include <array>
#include <exception>
#include <stdexcept>
#include <utility>

namespace runtime::composition {
namespace {
using Json = nlohmann::json;

[[nodiscard]] bool complete_metadata(const RuntimeFactoryMetadata &identity) {
    const auto &plugin = identity.plugin;
    return !identity.provider_id.empty() && !identity.plugin_id.empty() &&
           !identity.implementation_version.empty() &&
           composition_contracts::is_valid_scope(identity.scope) &&
           !identity.canonical_configuration_json.empty() &&
           plugin.plugin_id == identity.plugin_id && !plugin.implementation_id.empty() &&
           !plugin.plugin_version.empty() && !plugin.composition_contract_range.empty() &&
           !plugin.host_support.empty() && !plugin.artifact.kind.empty() &&
           !plugin.artifact.identity.empty() && !plugin.canonical_configuration_json.empty();
}
} // namespace

echelon_forge::kernel::DeclarationKey runtime_factory_key(std::string_view provider_id) {
    // Runtime v1 uniqueness is provider ID, not provider ID plus version.
    return {"runtime.provider", std::string(provider_id), std::nullopt};
}

std::string runtime_factory_identity(const RuntimeFactoryMetadata &metadata) {
    namespace contracts = composition_contracts;
    const auto plugin = composition_detail::canonical_plugin(metadata.plugin);
    // Opaque identity bytes, not a new persisted manifest/profile. Keep owner
    // configuration bytes exact; manifest admission separately verifies them.
    return Json{
        {"provider_id", metadata.provider_id},
        {"plugin_id", metadata.plugin_id},
        {"implementation_version", metadata.implementation_version},
        {"scope", contracts::to_string(metadata.scope)},
        {"configuration_bytes", metadata.canonical_configuration_json},
        {"plugin",
         {{"plugin_id", plugin.plugin_id},
          {"implementation_id", plugin.implementation_id},
          {"plugin_version", plugin.plugin_version},
          {"composition_contract_range", plugin.composition_contract_range},
          {"host_support", plugin.host_support},
          {"determinism_class", plugin.determinism_class},
          {"artifact",
           {{"kind", plugin.artifact.kind},
            {"identity", plugin.artifact.identity},
            {"sha256", plugin.artifact.sha256 ? Json(*plugin.artifact.sha256) : Json(nullptr)}}},
          {"required_capabilities", plugin.required_capabilities},
          {"conflicts", plugin.conflicts},
          {"configuration_bytes", plugin.canonical_configuration_json}}}}
        .dump();
}

std::string
runtime_factory_identity(const composition_contracts::CompositionProviderDescriptor &provider,
                         const composition_contracts::CompositionPluginDescriptor &plugin) {
    return runtime_factory_identity({provider.provider_id, provider.plugin_id,
                                     provider.implementation_version, provider.scope,
                                     provider.canonical_configuration_json, plugin});
}

echelon_forge::kernel::FactoryDeclaration RuntimeFactory::declaration() const {
    const auto identity = metadata();
    if (!complete_metadata(identity)) {
        throw std::invalid_argument("Runtime factory identity metadata is incomplete or invalid");
    }
    return {runtime_factory_key(identity.provider_id), runtime_factory_identity(identity),
            services()};
}

echelon_forge::kernel::Status
register_runtime_factory(echelon_forge::kernel::FactoryCatalog &catalog,
                         std::shared_ptr<RuntimeFactory> factory) {
    namespace kernel = echelon_forge::kernel;
    if (catalog.frozen()) {
        return kernel::Status::failure(
            runtime_error(kErrorCatalogFrozen, {}, "provider catalog is frozen"));
    }
    if (!factory) {
        return kernel::Status::failure(
            runtime_error(kErrorInvalidFactory, {}, "factory and provider_id are required"));
    }
    RuntimeFactoryMetadata metadata;
    try {
        metadata = factory->metadata();
    } catch (const std::exception &error) {
        return kernel::Status::failure(runtime_error(kErrorInvalidFactory, {}, error.what()));
    } catch (...) {
        return kernel::Status::failure(
            runtime_error(kErrorInvalidFactory, {}, "factory metadata threw an unknown exception"));
    }
    if (!complete_metadata(metadata)) {
        return kernel::Status::failure(
            runtime_error(kErrorInvalidFactory, metadata.provider_id,
                          "factory identity metadata is incomplete or invalid"));
    }
    // Registration takes a fresh complete declaration, and the kernel retains
    // and rechecks it before/after construction and effect commit. This ingress
    // read exists only to preserve Runtime's provider-ID diagnostic contract.
    auto registered = catalog.register_factory(std::move(factory));
    if (registered) return kernel::Status::success();
    auto issue = runtime_lifecycle_error(registered.error());
    if (issue.code == kErrorDuplicateFactory || issue.code == kErrorInvalidFactory) {
        issue.subject = metadata.provider_id;
    }
    return kernel::Status::failure(std::move(issue));
}

echelon_forge::kernel::Diagnostic
runtime_lifecycle_error(echelon_forge::kernel::Diagnostic diagnostic) {
    const std::array<std::pair<std::string_view, std::string_view>, 20> codes{{
        {"kernel.catalog.frozen", kErrorCatalogFrozen},
        {"kernel.catalog.not_frozen", kErrorCatalogNotFrozen},
        {"kernel.declaration.duplicate", kErrorDuplicateFactory},
        {"kernel.catalog.invalid_factory", kErrorInvalidFactory},
        {"kernel.lifecycle.factory_not_found", kErrorFactoryNotFound},
        {"kernel.lifecycle.factory_identity_mismatch", kErrorFactoryMetadataMismatch},
        {"kernel.lifecycle.service_type_mismatch", kErrorServiceTypeMismatch},
        {"kernel.lifecycle.service_not_offered", kErrorFactoryServiceTypeMissing},
        {"kernel.lifecycle.order_mismatch", kErrorResolvedOrderMismatch},
        {"kernel.lifecycle.construction_failed", kErrorProviderConstructionFailed},
        {"kernel.lifecycle.invalid_effect", kErrorProviderConstructionFailed},
        {"kernel.lifecycle.effect_adoption_failed", kErrorProviderConstructionFailed},
        {"kernel.lifecycle.effect_commit_failed", kErrorLifecycleEffectCommitFailed},
        {"kernel.lifecycle.handover_unsupported", kErrorLifecycleHandoverUnsupported},
        {"kernel.lifecycle.operation_in_progress", kErrorLifecycleOperationInProgress},
        {"kernel.lifecycle.service_unavailable", kErrorServiceUnavailable},
        {"kernel.lifecycle.stopped", kErrorRuntimeShutdown},
        {"kernel.lifecycle.not_frozen", kErrorRuntimeNotFrozen},
        {"kernel.lifecycle.replacement_boundary", kErrorReplacementBoundaryViolation},
        {"kernel.lifecycle.generation_exhausted", kErrorProviderConstructionFailed},
    }};
    for (const auto &[mechanism, owner] : codes) {
        if (diagnostic.code == mechanism) {
            diagnostic.code = owner;
            break;
        }
    }
    return diagnostic;
}

} // namespace runtime::composition
