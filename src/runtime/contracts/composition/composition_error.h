#pragma once

#include "echelon_forge/kernel/result.h"

#include <string>
#include <string_view>
#include <utility>

namespace runtime::composition {

inline constexpr std::string_view kErrorCatalogFrozen = "runtime.composition.catalog_frozen";
inline constexpr std::string_view kErrorCatalogNotFrozen = "runtime.composition.catalog_not_frozen";
inline constexpr std::string_view kErrorDuplicateFactory = "runtime.composition.duplicate_factory";
inline constexpr std::string_view kErrorInvalidFactory = "runtime.composition.invalid_factory";
inline constexpr std::string_view kErrorFactoryNotFound = "runtime.composition.factory_not_found";
inline constexpr std::string_view kErrorFactoryServiceTypeMissing =
    "runtime.composition.factory_service_type_missing";
inline constexpr std::string_view kErrorResolvedOrderMismatch =
    "runtime.composition.resolved_order_mismatch";
inline constexpr std::string_view kErrorProviderConstructionFailed =
    "runtime.composition.provider_construction_failed";
inline constexpr std::string_view kErrorLifecycleEffectCommitFailed =
    "runtime.composition.lifecycle_effect_commit_failed";
inline constexpr std::string_view kErrorLifecycleHandoverUnsupported =
    "runtime.composition.lifecycle_handover_unsupported";
inline constexpr std::string_view kErrorLifecycleOperationInProgress =
    "runtime.composition.lifecycle_operation_in_progress";
inline constexpr std::string_view kErrorServiceUnavailable =
    "runtime.composition.service_unavailable";
inline constexpr std::string_view kErrorServiceTypeMismatch =
    "runtime.composition.service_type_mismatch";
inline constexpr std::string_view kErrorRuntimeNotFrozen = "runtime.composition.runtime_not_frozen";
inline constexpr std::string_view kErrorRuntimeShutdown = "runtime.composition.runtime_shutdown";
inline constexpr std::string_view kErrorScopeOwnerMismatch =
    "runtime.composition.scope_owner_mismatch";
inline constexpr std::string_view kErrorScopeGenerationStale =
    "runtime.composition.scope_generation_stale";
inline constexpr std::string_view kErrorRebuildBarrierRejected =
    "runtime.composition.rebuild_barrier_rejected";
inline constexpr std::string_view kErrorReplacementBoundaryViolation =
    "runtime.composition.replacement_boundary_violation";
inline constexpr std::string_view kErrorFactoryMetadataMismatch =
    "runtime.composition.factory_metadata_mismatch";
inline constexpr std::string_view kErrorManifestHashMismatch =
    "runtime.composition.manifest_hash_mismatch";
inline constexpr std::string_view kErrorExecutableGraphMismatch =
    "runtime.composition.executable_graph_mismatch";

// Runtime owns its diagnostic categories and subject semantics, not a second
// optional-based result implementation. Paths remain separate from logical IDs.
[[nodiscard]] inline echelon_forge::kernel::Diagnostic runtime_error(std::string_view code,
                                                                     std::string subject,
                                                                     std::string detail,
                                                                     std::string path = {}) {
    return {std::string(code), std::move(path), std::move(subject), std::move(detail)};
}

} // namespace runtime::composition
