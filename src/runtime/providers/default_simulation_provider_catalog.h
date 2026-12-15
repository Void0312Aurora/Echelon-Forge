#pragma once

#include "runtime/composition/lifecycle_adapter.h"
#include "runtime/composition/runtime_factory.h"
#include "runtime/contracts/composition/composition_error.h"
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
struct world;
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
    [[nodiscard]] echelon_forge::kernel::Status rebuild_world(std::string_view barrier);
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
    [[nodiscard]] echelon_forge::kernel::BorrowedService<T>
    provider_service(std::string_view provider_id, std::string_view service_key) const {
        auto lock = acquire_operation();
        const auto *runtime = runtime_composition();
        return runtime ? runtime->root_service<T>(provider_id, service_key)
                       : echelon_forge::kernel::BorrowedService<T>{};
    }
    [[nodiscard]] std::unique_lock<std::recursive_mutex> acquire_operation() const;
    [[nodiscard]] const composition::RuntimeComposition *runtime_composition() const noexcept;

    friend class ::SimulationKernel;
    friend echelon_forge::kernel::Result<std::unique_ptr<DefaultSimulationComposition>>
    build_default_simulation_composition(
        SimulationKernel &kernel, flecs::world &world, MissileTuning &missile_tuning,
        SimulationKernelRngStream &rng, std::string_view resolved_manifest_json,
        const std::vector<std::shared_ptr<composition::RuntimeFactory>>
            &additional_provider_factories);
    friend echelon_forge::kernel::Result<std::unique_ptr<DefaultSimulationComposition>>
    build_default_simulation_composition_impl(
        SimulationKernel &kernel, flecs::world &world, MissileTuning &missile_tuning,
        SimulationKernelRngStream &rng, std::string_view resolved_manifest_json,
        std::string_view fail_effect_provider,
        const std::vector<std::shared_ptr<composition::RuntimeFactory>>
            &additional_provider_factories);

    std::unique_ptr<Impl> impl_;
};

using DefaultSimulationCompositionResult =
    echelon_forge::kernel::Result<std::unique_ptr<DefaultSimulationComposition>>;

// Materialize the repository-owned default compatibility artifact from the
// generated contract header. Default callers use these exact bytes; the
// production builder itself never interprets an empty manifest as fallback
// authority.
[[nodiscard]] std::string default_compatibility_resolved_manifest_json();

// A distinct, immutable owner artifact; it never extends the default artifact
// in place and does not admit arbitrary contribution rows or graph execution.
[[nodiscard]] std::string mechanism_reference_resolved_manifest_json();
[[nodiscard]] echelon_forge::kernel::Result<composition_contracts::BuiltinExecutionProfile>
admit_simulation_composition_profile(std::string_view resolved_manifest_json);

[[nodiscard]] DefaultSimulationCompositionResult build_default_simulation_composition(
    SimulationKernel &kernel, flecs::world &world, MissileTuning &missile_tuning,
    SimulationKernelRngStream &rng, std::string_view resolved_manifest_json,
    const std::vector<std::shared_ptr<composition::RuntimeFactory>> &additional_provider_factories =
        {});

} // namespace runtime::providers
