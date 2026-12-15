#pragma once

#include "echelon_forge/kernel/lifecycle.h"
#include "runtime/composition/runtime_factory.h"
#include "runtime/contracts/composition/composition_validation.h"
#include "runtime/contracts/simulation_composition_contract.h"

#include <cstddef>
#include <cstdint>
#include <memory>
#include <mutex>
#include <string>
#include <string_view>

namespace runtime::composition {

[[nodiscard]] composition_contracts::CompositionValidationResult
validate_resolved_composition(const composition_contracts::ResolvedSimulationComposition &resolved,
                              const echelon_forge::kernel::FactoryCatalog &catalog);

// Runtime owns admitted DTOs, their identity and rebuild policy. The kernel
// session is the sole owner of factories, instances, effects, typed borrows,
// transactional replacement, generations and reverse teardown.
class RuntimeComposition {
  public:
    RuntimeComposition() = delete;
    ~RuntimeComposition();
    RuntimeComposition(const RuntimeComposition &) = delete;
    RuntimeComposition &operator=(const RuntimeComposition &) = delete;
    RuntimeComposition(RuntimeComposition &&) noexcept;
    RuntimeComposition &operator=(RuntimeComposition &&) = delete;

    [[nodiscard]] bool frozen() const noexcept;
    [[nodiscard]] bool shutdown() const noexcept;
    [[nodiscard]] std::size_t provider_count() const noexcept;
    [[nodiscard]] std::uint64_t
    scope_generation(composition_contracts::CompositionScope scope) const noexcept;
    [[nodiscard]] std::string requested_manifest_sha256() const;
    [[nodiscard]] std::string resolved_manifest_sha256() const;

    template <typename T>
    [[nodiscard]] echelon_forge::kernel::BorrowedService<T>
    service_for(std::string_view consumer_kind, std::string_view consumer_id,
                std::string_view service_key) const {
        const auto owner = impl_;
        auto lock = lock_operation(owner);
        const auto session = borrow_session();
        return session ? session->service_for<T>(
                             {std::string(consumer_kind), std::string(consumer_id)}, service_key)
                       : echelon_forge::kernel::BorrowedService<T>{};
    }

    template <typename T>
    [[nodiscard]] echelon_forge::kernel::BorrowedService<T>
    root_service(std::string_view provider_id, std::string_view service_key) const {
        const auto owner = impl_;
        auto lock = lock_operation(owner);
        const auto session = borrow_session();
        return session ? session->root_service<T>(provider_id, service_key)
                       : echelon_forge::kernel::BorrowedService<T>{};
    }

    [[nodiscard]] echelon_forge::kernel::Status
    rebuild_scope(composition_contracts::CompositionScope scope, std::string_view barrier);
    [[nodiscard]] echelon_forge::kernel::Status
    rebuild_scope(composition_contracts::CompositionScope scope, std::string_view barrier,
                  composition_contracts::ResolvedSimulationComposition replacement,
                  const echelon_forge::kernel::FactoryCatalog &catalog);
    void stop() noexcept;

  private:
    struct Impl;
    friend echelon_forge::kernel::Result<RuntimeComposition>
    realize_runtime_composition(composition_contracts::ResolvedSimulationComposition,
                                const echelon_forge::kernel::FactoryCatalog &);

    explicit RuntimeComposition(std::shared_ptr<Impl> impl) noexcept;
    [[nodiscard]] std::shared_ptr<echelon_forge::kernel::CompositionSession> borrow_session() const;
    [[nodiscard]] static std::unique_lock<std::recursive_mutex>
    lock_operation(const std::shared_ptr<Impl> &owner);

    // Operations keep a local owner reference before entering user callbacks.
    // A callback can move/destroy the public wrapper, not its active operation.
    std::shared_ptr<Impl> impl_;
};

[[nodiscard]] echelon_forge::kernel::Result<RuntimeComposition>
realize_runtime_composition(composition_contracts::ResolvedSimulationComposition resolved,
                            const echelon_forge::kernel::FactoryCatalog &catalog);

} // namespace runtime::composition
