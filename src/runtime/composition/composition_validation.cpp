#include "runtime/composition/lifecycle_adapter.h"

#include "runtime/contracts/composition/composition_validation.h"

#include <nlohmann/json.hpp>

#include <algorithm>
#include <stdexcept>
#include <typeinfo>
#include <vector>

namespace runtime::composition {
namespace {
namespace contracts = composition_contracts;
namespace kernel = echelon_forge::kernel;
namespace detail = composition_validation_detail;

[[nodiscard]] bool factory_identity_agrees(const kernel::FactoryDeclaration &factory,
                                           const contracts::CompositionProviderDescriptor &provider,
                                           const contracts::CompositionPluginDescriptor &plugin) {
    try {
        return factory.identity_bytes == runtime_factory_identity(provider, plugin);
    } catch (const nlohmann::json::type_error &) {
        // A malformed typed UTF-8 value is already diagnosed by the read-only
        // owner. It must not turn catalog agreement into a throwing API.
        return false;
    }
}
} // namespace

contracts::CompositionValidationResult
validate_resolved_composition(const contracts::ResolvedSimulationComposition &resolved,
                              const kernel::FactoryCatalog &catalog) {
    contracts::CompositionValidationResult result;
    const auto &manifest = resolved.manifest;
    // One real kernel snapshot serves read-only admission and catalog joins.
    // There is no second Runtime plugin/provider/system/reference index.
    const auto declarations = detail::collect_declarations(manifest, result);
    detail::validate_values(resolved, declarations, result);
    if (!catalog.frozen()) {
        result.add_issue(std::string(kErrorCatalogNotFrozen), "$.catalog",
                         "provider catalog must be frozen before validation");
    }
    kernel::DeclarationIndex service_types;
    std::vector<const std::type_info *> native_types;
    for (const auto &provider : manifest.providers) {
        const auto *factory = catalog.declaration(runtime_factory_key(provider.provider_id));
        if (!factory) {
            result.add_issue(std::string(kErrorFactoryNotFound), "$.catalog", provider.provider_id);
            continue;
        }
        const auto *plugin =
            declarations.find(detail::declaration_key("plugin", provider.plugin_id));
        if (!plugin ||
            !factory_identity_agrees(*factory, provider, manifest.plugins[plugin->payload_index])) {
            result.add_issue(std::string(kErrorFactoryMetadataMismatch), "$.catalog",
                             provider.provider_id);
            continue;
        }
        for (const auto &key : provider.offered_services) {
            const auto offer = std::find_if(factory->offers.begin(), factory->offers.end(),
                                            [&](const auto &entry) { return entry.key == key; });
            const auto *type = offer == factory->offers.end() ? nullptr : offer->native_type;
            if (!type) {
                result.add_issue(std::string(kErrorFactoryServiceTypeMissing), "$.catalog",
                                 provider.provider_id + ":" + key);
                continue;
            }
            const auto service_key = detail::declaration_key("service_type", key);
            if (const auto *existing = service_types.find(service_key)) {
                if (*native_types[existing->payload_index] != *type) {
                    result.add_issue(std::string(kErrorServiceTypeMismatch), "$.catalog", key);
                }
            } else {
                const auto ordinal = native_types.size();
                native_types.push_back(type);
                auto registered = service_types.register_raw(
                    {service_key, "service_type", "runtime", std::nullopt, ordinal});
                if (!registered)
                    throw std::logic_error("Runtime service-type token registration failed");
            }
        }
    }
    detail::normalize_issues(result);
    return result;
}
} // namespace runtime::composition
