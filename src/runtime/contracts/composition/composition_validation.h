#pragma once

#include "echelon_forge/kernel/declarations.h"
#include "runtime/contracts/composition/composition_error.h"
#include "runtime/contracts/simulation_composition_contract.h"

#include <string_view>

namespace runtime::composition {

// Read-only Runtime value admission, including claimed identities and dependency
// orders. This neither needs factories nor grants native execution authority.
[[nodiscard]] composition_contracts::CompositionValidationResult
validate_resolved_composition_value(
    const composition_contracts::ResolvedSimulationComposition &resolved);

// Private source-tree cooperation between the read-only owner and catalog-aware
// adapter. The kernel snapshot is the only ID index; payload_index refers into
// the caller's immutable DTO vectors, never an object or an instance address.
namespace composition_validation_detail {
[[nodiscard]] echelon_forge::kernel::DeclarationKey declaration_key(std::string_view kind,
                                                                    std::string_view raw_id);
[[nodiscard]] echelon_forge::kernel::FrozenDeclarations
collect_declarations(const composition_contracts::SimulationCompositionManifest &manifest,
                     composition_contracts::CompositionValidationResult &result);
void validate_values(const composition_contracts::ResolvedSimulationComposition &resolved,
                     const echelon_forge::kernel::FrozenDeclarations &declarations,
                     composition_contracts::CompositionValidationResult &result);
void normalize_issues(composition_contracts::CompositionValidationResult &result);
} // namespace composition_validation_detail

} // namespace runtime::composition
