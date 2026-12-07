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

// Compatibility entry for existing raw component fixtures; delegates to the
// same selected registry rather than maintaining a second registration loop.
void register_default_component_contributions(flecs::world &ecs);

} // namespace runtime::systems
