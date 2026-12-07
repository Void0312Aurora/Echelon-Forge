#pragma once

#include "runtime/composition/composition_error.h"
#include "runtime/composition/provider_catalog.h"
#include "runtime/contracts/builtin_execution_profile.h"

#include <memory>
#include <cstdint>
#include <array>
#include <mutex>
#include <string>
#include <string_view>
#include <typeinfo>
#include <vector>

namespace flecs {
class world;
}

class IAcousticModel;
class IControlModel;
class IEffectsModel;
class IEngagementEventStore;
class IEnvironmentModel;
class IGuidanceModel;
class ISensorModel;
class IUnitFactory;
class IWeaponReleaseService;
class SimulationKernel;
class SimulationKernelRngStream;
struct MissileTuning;

namespace runtime::providers {

class DefaultSimulationComposition {
  public:
    ~DefaultSimulationComposition();

    DefaultSimulationComposition(const DefaultSimulationComposition &) = delete;
    DefaultSimulationComposition &operator=(const DefaultSimulationComposition &) = delete;
    DefaultSimulationComposition(DefaultSimulationComposition &&) = delete;
    DefaultSimulationComposition &operator=(DefaultSimulationComposition &&) = delete;

    [[nodiscard]] std::string requested_manifest_sha256() const;
    [[nodiscard]] std::string resolved_manifest_sha256() const;
    [[nodiscard]] std::uint64_t world_generation() const noexcept;
    [[nodiscard]] std::array<std::uint64_t, 5> scope_generations() const noexcept;
    [[nodiscard]] composition::CompositionStatus rebuild_world(std::string_view barrier);
    void stop() noexcept;

  private:
    struct Impl;
    explicit DefaultSimulationComposition(std::unique_ptr<Impl> impl) noexcept;

    [[nodiscard]] IEnvironmentModel *environment_model() const noexcept;
    [[nodiscard]] IUnitFactory *unit_factory() const noexcept;
    [[nodiscard]] IEffectsModel *effects_model() const noexcept;
    [[nodiscard]] ISensorModel *sensor_model() const noexcept;
    [[nodiscard]] IAcousticModel *acoustic_model() const noexcept;
    [[nodiscard]] IControlModel *control_model() const noexcept;
    [[nodiscard]] IGuidanceModel *guidance_model() const noexcept;
    [[nodiscard]] IEngagementEventStore *engagement_event_store() const noexcept;
    [[nodiscard]] IWeaponReleaseService *weapon_release_service() const noexcept;
    template <typename T>
    [[nodiscard]] composition::ServiceHandle<T>
    provider_service(std::string_view provider_id, std::string_view service_key) const {
        return composition::ServiceHandle<T>(
            provider_service_handle(provider_id, service_key, typeid(T)));
    }
    [[nodiscard]] composition::detail::UntypedServiceHandle
    provider_service_handle(std::string_view provider_id, std::string_view service_key,
                            const std::type_info &requested_type) const noexcept;

    friend class ::SimulationKernel;
    friend composition::CompositionResult<std::unique_ptr<DefaultSimulationComposition>>
    build_default_simulation_composition(
        SimulationKernel &kernel, flecs::world &world, MissileTuning &missile_tuning,
        SimulationKernelRngStream &rng, std::string_view resolved_manifest_json,
        const std::vector<std::shared_ptr<composition::IProviderFactory>>
            &additional_provider_factories);
    friend composition::CompositionResult<std::unique_ptr<DefaultSimulationComposition>>
    build_default_simulation_composition_impl(
        SimulationKernel &kernel, flecs::world &world, MissileTuning &missile_tuning,
        SimulationKernelRngStream &rng, std::string_view resolved_manifest_json,
        std::string_view fail_effect_provider,
        const std::vector<std::shared_ptr<composition::IProviderFactory>>
            &additional_provider_factories);

    std::unique_ptr<Impl> impl_;
};

using DefaultSimulationCompositionResult =
    composition::CompositionResult<std::unique_ptr<DefaultSimulationComposition>>;

// Materialize the repository-owned default compatibility artifact from the
// generated contract header. Default callers use these exact bytes; the
// production builder itself never interprets an empty manifest as fallback
// authority.
[[nodiscard]] std::string default_compatibility_resolved_manifest_json();

// A distinct, immutable owner artifact; it never extends the default artifact
// in place and does not admit arbitrary contribution rows or graph execution.
[[nodiscard]] std::string mechanism_reference_resolved_manifest_json();
[[nodiscard]] composition::CompositionResult<composition_contracts::BuiltinExecutionProfile>
admit_simulation_composition_profile(std::string_view resolved_manifest_json);

// Parse and bind an externally supplied resolved artifact to the exact native
// executable graph before SimulationKernel registers anything into Flecs.
[[nodiscard]] composition::CompositionStatus
validate_default_simulation_composition_manifest(std::string_view resolved_manifest_json);

[[nodiscard]] DefaultSimulationCompositionResult build_default_simulation_composition(
    SimulationKernel &kernel, flecs::world &world, MissileTuning &missile_tuning,
    SimulationKernelRngStream &rng, std::string_view resolved_manifest_json,
    const std::vector<std::shared_ptr<composition::IProviderFactory>>
        &additional_provider_factories = {});

} // namespace runtime::providers
