#pragma once

#include "echelon_forge/kernel/lifecycle.h"
#include "runtime/contracts/composition/composition_error.h"
#include "runtime/contracts/simulation_composition_contract.h"

#include <string>
#include <string_view>
#include <vector>

namespace runtime::composition {

// Runtime owns this semantic identity. Registration, immutable snapshots,
// duplicate rejection, factory lifetime and service-type checks belong to the
// kernel catalog; this is not a second Runtime catalog or construction context.
struct RuntimeFactoryMetadata {
    std::string provider_id;
    std::string plugin_id;
    std::string implementation_version;
    composition_contracts::CompositionScope scope = composition_contracts::CompositionScope::world;
    std::string canonical_configuration_json;
    composition_contracts::CompositionPluginDescriptor plugin;
};

[[nodiscard]] echelon_forge::kernel::DeclarationKey
runtime_factory_key(std::string_view provider_id);
[[nodiscard]] std::string runtime_factory_identity(const RuntimeFactoryMetadata &metadata);
[[nodiscard]] std::string
runtime_factory_identity(const composition_contracts::CompositionProviderDescriptor &provider,
                         const composition_contracts::CompositionPluginDescriptor &plugin);

class RuntimeFactory : public echelon_forge::kernel::ProviderFactory {
  public:
    [[nodiscard]] virtual RuntimeFactoryMetadata metadata() const = 0;
    // Complete enumeration, including offers not selected by the admitted DTO.
    // Recomputed with live metadata on every declaration() call so mutation
    // during construction/commit remains detectable by the real kernel.
    [[nodiscard]] virtual std::vector<echelon_forge::kernel::ServiceDeclaration>
    services() const = 0;
    [[nodiscard]] echelon_forge::kernel::FactoryDeclaration declaration() const final;
};

// Domain ingress and diagnostic adaptation only: the actual kernel catalog
// remains the sole registration/snapshot/ownership mechanism. The metadata read
// here supplies logical Runtime subjects; it is not retained as a live cache.
[[nodiscard]] echelon_forge::kernel::Status
register_runtime_factory(echelon_forge::kernel::FactoryCatalog &catalog,
                         std::shared_ptr<RuntimeFactory> factory);

// Map neutral mechanism failures at the Runtime adapter, without changing domain
// admission categories or relabeling arbitrary provider-supplied errors.
[[nodiscard]] echelon_forge::kernel::Diagnostic
runtime_lifecycle_error(echelon_forge::kernel::Diagnostic diagnostic);

} // namespace runtime::composition
