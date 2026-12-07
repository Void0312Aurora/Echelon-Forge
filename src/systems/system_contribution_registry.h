#pragma once

#include "runtime/contracts/builtin_execution_profile.h"

#include <cstddef>
#include <span>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

namespace flecs {
struct world;
}

namespace runtime::systems {

using RegistrationFunction = void (*)(flecs::world &);

struct ComponentContribution {
    std::string_view component_id;
    std::string_view registration_id;
    RegistrationFunction register_component;
};

struct SystemContribution {
    std::string_view contribution_id;
    std::string_view registration_factory_id;
    std::string_view domain;
    std::string_view stage_id;
    std::size_t stage_order;
    std::string_view after_contribution_id;
    RegistrationFunction register_system;
};

struct KernelSystemContribution {
    std::string_view contribution_id;
    std::string_view stage_id;
    std::size_t stage_order;
    RegistrationFunction register_system;
};

using composition_contracts::BuiltinExecutionProfile;
using composition_contracts::kDefaultCompatibilityProfileId;
using composition_contracts::kMechanismReferenceProfileId;

// Immutable owner-selected views of this registry, not caller-provided rows.
// The reference view preserves the complete default prefix and appends only
// the bounded native reference-physics contributions.
struct SelectedContributionView {
    BuiltinExecutionProfile profile;
    std::string_view profile_id;
    std::span<const ComponentContribution> components;
    std::span<const SystemContribution> systems;
    std::span<const KernelSystemContribution> kernel_systems;
};

[[nodiscard]] SelectedContributionView selected_contribution_view(BuiltinExecutionProfile profile);
[[nodiscard]] bool validate_selected_contribution_graph(BuiltinExecutionProfile profile,
                                                        std::string *error = nullptr) noexcept;
// Registers the complete native owner view. The reference profile first
// bootstraps the common schema before appending its types, so Flecs' process-
// global C++ type ids agree across default and reference worlds.
void register_selected_contributions(
    flecs::world &ecs, BuiltinExecutionProfile profile,
    std::vector<std::pair<std::string, std::string>> *installed_nodes = nullptr);
void register_selected_component_contributions(flecs::world &ecs, BuiltinExecutionProfile profile);
void register_selected_system_contributions(
    flecs::world &ecs, BuiltinExecutionProfile profile,
    std::vector<std::pair<std::string, std::string>> *installed_nodes = nullptr);

// This is the native admission surface for the built-in graph.  Cordis or a
// host may describe a candidate package, but only this owner-derived registry
// can install components and systems into the Flecs world.
[[nodiscard]] std::span<const ComponentContribution> default_component_contributions() noexcept;
[[nodiscard]] std::span<const SystemContribution> default_system_contributions() noexcept;
[[nodiscard]] std::span<const KernelSystemContribution> kernel_system_contributions() noexcept;

// Both functions fail closed if the registry no longer matches the frozen
// default compatibility artifact. These remain the default-compatibility
// entry points; opt-in profiles use the selected wrappers.
void register_default_component_contributions(flecs::world &ecs);
void register_default_system_contributions(
    flecs::world &ecs, std::vector<std::pair<std::string, std::string>> *installed_nodes = nullptr);

[[nodiscard]] bool validate_default_contribution_graph(std::string *error = nullptr) noexcept;

} // namespace runtime::systems
