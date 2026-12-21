#pragma once

#include "runtime/contracts/builtin_execution_profile.h"

#include <array>
#include <cstddef>
#include <cstdint>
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

enum class ContributionDomain : std::uint32_t {
    Core = 1u << 0,
    Air = 1u << 1,
    Naval = 1u << 2,
    Ground = 1u << 3,
    EW = 1u << 4,
    All = Core | Air | Naval | Ground | EW,
};

constexpr ContributionDomain operator|(ContributionDomain lhs, ContributionDomain rhs) noexcept {
    return static_cast<ContributionDomain>(static_cast<std::uint32_t>(lhs) |
                                           static_cast<std::uint32_t>(rhs));
}

constexpr ContributionDomain operator&(ContributionDomain lhs, ContributionDomain rhs) noexcept {
    return static_cast<ContributionDomain>(static_cast<std::uint32_t>(lhs) &
                                           static_cast<std::uint32_t>(rhs));
}

constexpr bool has_domain(ContributionDomain mask, ContributionDomain domain) noexcept {
    return static_cast<std::uint32_t>(mask & domain) == static_cast<std::uint32_t>(domain);
}

[[nodiscard]] ContributionDomain parse_contribution_domain_mask(std::string_view spec);
[[nodiscard]] std::string contribution_domain_mask_name(ContributionDomain mask);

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
    // Historical linear registration predecessor in the full DefaultCompatibility
    // / MechanismReferenceV1 chain. Distinct from required_systems below: never
    // rewritten during domain-subset composition.
    std::string_view after_contribution_id;
    RegistrationFunction register_system;
    // Hard causal system predecessors that must be admitted before this system
    // in every valid composition (full or domain subset).
    std::span<const std::string_view> required_systems{};
    // Mandatory ECS components queried by this system (optional readouts are
    // intentionally omitted).
    std::span<const std::string_view> required_components{};
};

struct KernelSystemContribution {
    std::string_view contribution_id;
    std::string_view stage_id;
    std::size_t stage_order;
    RegistrationFunction register_system;
    std::span<const std::string_view> required_components{};
};

enum class TopologyValidationMode : std::uint8_t {
    // Enforces dense stage_order (0..N-1), strict linear after_contribution_id
    // chaining, and all required_systems / required_components dependencies.
    StrictFullLinearOrder = 0,
    // Validates a domain-scoped subset without rewriting historical linear
    // predecessors: enforces strictly increasing stage_order, preserved relative
    // ordering for any present after_contribution_id, and complete closure of
    // every required_systems and required_components dependency.
    DomainSubsetClosure = 1,
};

struct DomainContributionManifest {
    ContributionDomain domain;
    std::string_view domain_name;
    std::span<const ComponentContribution> components;
    std::span<const SystemContribution> systems;
};

struct ComposedDomainProfile {
    ContributionDomain domain_mask = ContributionDomain::Core;
    std::vector<ComponentContribution> components;
    std::vector<SystemContribution> systems;
    std::vector<KernelSystemContribution> kernel_systems;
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
[[nodiscard]] DomainContributionManifest domain_contribution_manifest(ContributionDomain domain);
[[nodiscard]] std::span<const DomainContributionManifest> all_domain_contribution_manifests();
// Composes a domain-scoped subset (always including Core) by closing transitively
// over every selected system's required_systems and required_components without
// mutating canonical stage_order or after_contribution_id metadata.
[[nodiscard]] ComposedDomainProfile compose_domain_profile(ContributionDomain domain_mask);
[[nodiscard]] bool validate_contribution_topology(
    std::span<const ComponentContribution> components, std::span<const SystemContribution> systems,
    std::span<const KernelSystemContribution> kernel_systems, std::string *error = nullptr,
    TopologyValidationMode mode = TopologyValidationMode::StrictFullLinearOrder) noexcept;
[[nodiscard]] bool validate_selected_contribution_graph(BuiltinExecutionProfile profile,
                                                        std::string *error = nullptr) noexcept;
enum class SemanticPipelinePhase : std::uint8_t {
    PreTickReset = 0,
    CommandIngress = 1,
    MotionAndKinematics = 2,
    EWAndEmissions = 3,
    Sensing = 4,
    TrackFusionAndDataLink = 5,
    WeaponReleaseAndGuidance = 6,
    EffectsAndDamage = 7,
    PostTickProjection = 8,
    Count = 9,
};

inline constexpr std::size_t kSemanticPipelinePhaseCount =
    static_cast<std::size_t>(SemanticPipelinePhase::Count);

enum class PipelinePhasePolicy : std::uint8_t {
    LegacyRegistrationOrder = 0,
    SemanticCausalPhases = 1,
};

[[nodiscard]] PipelinePhasePolicy parse_pipeline_phase_policy(std::string_view spec);
[[nodiscard]] std::string_view pipeline_phase_policy_name(PipelinePhasePolicy policy) noexcept;

struct SemanticPhaseHandles {
    std::array<std::uint64_t, kSemanticPipelinePhaseCount> phase_ids{};

    [[nodiscard]] std::uint64_t id(SemanticPipelinePhase phase) const noexcept {
        return phase_ids[static_cast<std::size_t>(phase)];
    }
};

[[nodiscard]] std::string_view semantic_pipeline_phase_name(SemanticPipelinePhase phase) noexcept;
[[nodiscard]] SemanticPipelinePhase
semantic_pipeline_phase_for_contribution(std::string_view contribution_id);
[[nodiscard]] SemanticPhaseHandles register_semantic_pipeline_phases(flecs::world &ecs);
void apply_semantic_pipeline_phases(
    flecs::world &ecs, const std::vector<std::pair<std::string, std::string>> &installed_nodes);

// Registers the complete native owner view. The reference profile first
// bootstraps the common schema before appending its types, so Flecs' process-
// global C++ type ids agree across default and reference worlds.
void register_selected_contributions(
    flecs::world &ecs, BuiltinExecutionProfile profile,
    std::vector<std::pair<std::string, std::string>> *installed_nodes = nullptr);

void register_selected_contributions(
    flecs::world &ecs, BuiltinExecutionProfile profile, PipelinePhasePolicy phase_policy,
    std::vector<std::pair<std::string, std::string>> *installed_nodes = nullptr);

// Registers a domain-scoped subset composed from the per-domain manifests
// (always including Core and the transitive closure of required_systems /
// required_components). Consumed by SimulationKernel, WorldBatchRuntime,
// ef_py, and ScenarioLoader domain-profile selection (#392).
void register_domain_profile(
    flecs::world &ecs, ContributionDomain domain_mask,
    std::vector<std::pair<std::string, std::string>> *installed_nodes = nullptr);

void register_domain_profile(
    flecs::world &ecs, ContributionDomain domain_mask, PipelinePhasePolicy phase_policy,
    std::vector<std::pair<std::string, std::string>> *installed_nodes = nullptr);

// Compatibility entry for existing raw component fixtures; delegates to the
// same selected registry rather than maintaining a second registration loop.
void register_default_component_contributions(flecs::world &ecs);

} // namespace runtime::systems
