#pragma once

#include "core/engine/simulation_kernel.h"
#include "runtime/providers/default_simulation_provider_catalog.h"

// Opt-in native owner access. The provider integration boundary supplies the
// typed handle; the core kernel header does not depend on the catalog.
template <typename T>
echelon_forge::kernel::BorrowedService<T>
SimulationKernel::provider_service(std::string_view provider_id,
                                   std::string_view service_key) const {
    auto composition_lock = acquire_composition_operation();
    ensure_active("provider_service");
    return composition_ ? composition_->provider_service<T>(provider_id, service_key)
                        : echelon_forge::kernel::BorrowedService<T>{};
}
