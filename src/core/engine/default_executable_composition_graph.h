#pragma once

#include "runtime/contracts/builtin_execution_profile.h"

#include <string>

namespace runtime::composition_contracts {
struct ResolvedSimulationComposition;
}

namespace runtime::engine {

// Bind the executable fields of a resolved default graph to the only native
// component/system registration functions that SimulationKernel can invoke.
[[nodiscard]] bool validate_default_executable_composition_graph(
    const composition_contracts::ResolvedSimulationComposition &resolved,
    std::string *error = nullptr) noexcept;

[[nodiscard]] bool validate_executable_composition_graph(
    const composition_contracts::ResolvedSimulationComposition &resolved,
    composition_contracts::BuiltinExecutionProfile profile, std::string *error = nullptr) noexcept;

// Core-facing immutable artifact admission for hosts; no system registry or
// provider catalog needs to cross the facade include boundary.
[[nodiscard]] bool
admit_builtin_execution_profile(std::string_view resolved_manifest_json,
                                composition_contracts::BuiltinExecutionProfile *profile,
                                std::string *error = nullptr);

} // namespace runtime::engine
