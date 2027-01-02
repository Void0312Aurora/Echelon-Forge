#include "runtime/facade/runtime_facade_internal.h"

#include "runtime/contracts/cuda_resident_backend_admission.h"
#include "runtime/contracts/fidelity_profile_contracts.h"

#include <limits>
#include <stdexcept>
#include <string>

namespace {

using namespace runtime_facade_internal;

runtime::fidelity::FidelityProfileRequest
fidelity_contract_request_from_facade(const RuntimeFidelityRequest &request) {
    return runtime::fidelity::FidelityProfileRequest{
        .request_label = request.request_label,
        .backend_profile_id = request.backend_profile_id,
        .parity_budget_ref = request.parity_budget_ref,
        .model_family_scope = request.model_family_scope,
        .validation_gate = request.validation_gate,
        .facade_evidence_refs = request.facade_evidence_refs,
        .requests_adaptive_scheduling = false,
        .requests_learned_model_provider = false,
        .requests_approximate_execution = false,
        .requests_exact_gpu_backend =
            request.provider_family != kRuntimeFidelityProviderFamilyNone &&
            request.provider_family != kRuntimeFidelityProviderFamilyReferenceCpu &&
            request.provider_family != "resident" && request.provider_family != "resident_state" &&
            request.provider_family != "shadow",
        .requests_resident_state =
            request.provider_family == "resident" || request.provider_family == "resident_state",
        .requests_shadow_compare = request.provider_family == "shadow",
    };
}

RuntimeFidelityAdmission runtime_fidelity_admission_from_contract(
    const RuntimeFidelityRequest &request,
    const runtime::fidelity::FidelityProfileAdmissionResult &contract_result) {
    RuntimeFidelityAdmission admission{};
    admission.admitted = contract_result.admitted;
    admission.baseline_exact_evaluation = contract_result.baseline_exact_evaluation;
    admission.request_label = contract_result.request_label;
    admission.backend_profile_id = contract_result.backend_profile_id;
    admission.parity_budget_ref = contract_result.parity_budget_ref;
    admission.requested_provider_family = request.provider_family;
    admission.rejection_reason = contract_result.rejection_reason;
    admission.errors = contract_result.errors;
    admission.evidence_refs = contract_result.evidence_refs;
    return admission;
}

runtime::cuda_resident::BackendRequest
backend_contract_request_from_facade(const RuntimeBackendRequest &request) {
    return runtime::cuda_resident::BackendRequest{
        .backend_profile_id = request.backend_profile_id,
        .capability_manifest_id = request.capability_manifest_id,
        .parity_budget_ref = request.parity_budget_ref,
        .requested_feature_ids = request.requested_feature_ids,
        .allow_unmaintained_candidate = request.allow_unmaintained_candidate,
    };
}

RuntimeBackendAdmission backend_admission_from_contract(
    const runtime::cuda_resident::BackendAdmissionResult &contract_result) {
    return RuntimeBackendAdmission{
        .admitted = contract_result.admitted,
        .maintained_selection = contract_result.maintained_selection,
        .experimental_selection = contract_result.experimental_selection,
        .backend_profile_id = contract_result.backend_profile_id,
        .capability_manifest_id = contract_result.capability_manifest_id,
        .parity_budget_ref = contract_result.parity_budget_ref,
        .admitted_feature_ids = contract_result.admitted_feature_ids,
        .rejection_reason = contract_result.rejection_reason,
        .errors = contract_result.errors,
    };
}

} // namespace

void RuntimeFacade::configure_batch(const RuntimeBatchConfig &config) {
    // Keep every public world-count mutation on the same incarnation path.
    // Calling the backend directly here would let shrink/regrow recreate a
    // world at generation 1 without invalidating commit-time evidence.
    resize(config.world_count);
    set_worker_threads(config.worker_threads);
}

RuntimeBatchConfig RuntimeFacade::batch_config() const noexcept {
    const runtime::backend::Configuration config = runtime_->configuration();
    return RuntimeBatchConfig{
        .world_count = config.world_count,
        .worker_threads = config.worker_threads,
    };
}

std::string RuntimeFacade::domain_profile() const {
    return runtime_->configuration().domain_profile;
}

std::string RuntimeFacade::pipeline_phase_policy() const {
    return runtime_->configuration().pipeline_phase_policy;
}

std::string RuntimeFacade::composition_certification_status() const {
    if (identity_ == nullptr || identity_->certification_status ==
                                    RuntimeCompositionCertificationStatus::UncertifiedDevelopment) {
        return "uncertified_development";
    }
    return "certified_maintained";
}

RuntimeBatchFailureStatus RuntimeFacade::batch_failure_status() const {
    const runtime::backend::BatchFailureStatus status = runtime_->failure_status();
    return {
        .healthy = status.healthy,
        .generation = status.generation,
        .requires_host_recreate = status.requires_host_recreate,
        .failure_reason = status.failure_reason,
    };
}

RuntimeCapabilities RuntimeFacade::capabilities() const noexcept {
    return RuntimeCapabilities{
        .supports_batch_runtime = runtime_ != nullptr,
        .supports_compiled_episode_controller = false,
        .supports_compiled_execution_step = true,
        .supports_gpu_visual = false,
        .supports_gpu_observation = false,
        .supports_gpu_flight_shaping = false,
        .supports_device_observation_view = false,
        .supports_resident_state = false,
        .supports_exact_gpu_backend = false,
        .supports_shadow_compare = false,
        .maintained_baseline_backend_profile_id = std::string(kMaintainedBaselineBackendProfileId),
        .maintained_baseline_parity_budget_ref = std::string(kMaintainedBaselineParityBudgetRef),
        .maintained_baseline_profile_status = std::string(kMaintainedBaselineProfileStatus),
        .device_observation_view_candidate_profile_id =
            std::string(kDeviceObservationViewCandidateProfileId),
        .device_observation_view_rejection_reason =
            std::string(kDeviceObservationViewRejectionReason),
        .exact_gpu_backend_candidate_profile_id = std::string(kExactGpuBackendCandidateProfileId),
        .exact_gpu_backend_rejection_reason = std::string(kExactGpuBackendRejectionReason),
        .resident_state_candidate_profile_id = std::string(kResidentStateCandidateProfileId),
        .resident_state_candidate_parity_budget_ref =
            std::string(kResidentStateCandidateParityBudgetRef),
        .resident_state_rejection_reason = std::string(kResidentStateRejectionReason),
        .shadow_compare_candidate_profile_id = std::string(kShadowCompareCandidateProfileId),
        .shadow_compare_candidate_parity_budget_ref =
            std::string(kShadowCompareCandidateParityBudgetRef),
        .shadow_compare_rejection_reason = std::string(kShadowCompareRejectionReason),
        .multi_fidelity_rejection_reason = std::string(kMultiFidelityRejectionReason),
    };
}

RuntimeBackendAdmission
RuntimeFacade::admit_backend_request(const RuntimeBackendRequest &request) const {
    // RB2 freezes the request/admission contract but does not construct a CUDA
    // backend. Keeping availability false here makes candidate selection fail
    // closed even in builds that contain older CUDA helper experiments.
    const runtime::cuda_resident::BackendAvailability availability{
        .compiled_experimental_backend = false,
    };
    return backend_admission_from_contract(runtime::cuda_resident::admit_backend_request(
        backend_contract_request_from_facade(request), availability));
}

std::vector<runtime::scheduler::StageNodeManifest>
RuntimeFacade::maintained_stage_node_manifests() const {
    if (!runtime_ || !batch_failure_status().healthy || !export_composition_evidence().available)
        return {};
    return runtime_->maintained_stage_node_manifests();
}

RuntimeFidelityAdmission
RuntimeFacade::admit_fidelity_request(const RuntimeFidelityRequest &request) const {
    RuntimeFidelityRequest normalized = request;
    if (normalized.provider_family.empty()) {
        normalized.provider_family = std::string(kRuntimeFidelityProviderFamilyNone);
    }

    const auto claim = fidelity_contract_request_from_facade(normalized);
    const auto contract = runtime::fidelity::admit_fidelity_profile_request(claim);
    if (!contract.admitted) {
        return runtime_fidelity_admission_from_contract(normalized, contract);
    }
    const auto reject = [&](std::string_view reason, std::string error) {
        return runtime_fidelity_admission_from_contract(
            normalized,
            runtime::fidelity::reject_fidelity_request(claim, reason, std::move(error)));
    };
    // Diagnostics require a healthy batch. Ask the failed-closed owner first;
    // a failed or moved-from facade must not dereference an absent runtime.
    if (runtime_) {
        const auto health = batch_failure_status();
        if (!health.healthy) {
            return reject("fidelity_profile_requires_healthy_batch", health.failure_reason);
        }
    }
    const auto realized = export_composition_evidence();
    if (!realized.available) {
        return reject("fidelity_profile_requires_realized_composition", realized.error_code);
    }
    const auto &backend = realized.evidence.backend;
    if (backend.provider_id != runtime::backend_provider::kBuiltinFlecsCpuProviderId ||
        backend.backend_profile_id != contract.backend_profile_id ||
        !runtime::parity::contains_value(backend.admitted_capabilities,
                                         runtime::backend_provider::kCpuExactCapabilityId)) {
        return reject("fidelity_profile_backend_incompatible", backend.provider_id);
    }

    // Read the same already certified backend's catalog. Do not derive a
    // second profile selection from an id, or fall back to the default seed.
    const auto *node = runtime::scheduler::selected_window_writer(
        runtime_->maintained_stage_node_manifests(), kObservationExportNodeId);
    if (!node || !runtime::scheduler::supports_exact_observation_export(*node)) {
        return reject("fidelity_profile_export_incompatible",
                      std::string(kObservationExportNodeId));
    }
    auto admission = runtime_fidelity_admission_from_contract(normalized, contract);
    admission.selected_provider_family = normalized.provider_family;
    admission.selected_stage_node_id = node->node_id;
    return admission;
}

std::size_t RuntimeFacade::world_count() const noexcept {
    return runtime_->configuration().world_count;
}

void RuntimeFacade::resize(std::size_t world_count) {
    const std::size_t current_world_count = runtime_->configuration().world_count;
    if (world_count == current_world_count) {
        return;
    }
    if (identity_ == nullptr ||
        identity_->composition_incarnation == std::numeric_limits<std::uint64_t>::max()) {
        throw std::overflow_error("runtime facade composition incarnation exhausted");
    }
    // Advance before reconfiguration. If backend allocation throws after a
    // partial mutation, previously sealed windows still fail closed instead of
    // retaining an ABA-compatible incarnation.
    ++identity_->composition_incarnation;
    runtime_->configure(runtime::backend::ConfigureRequest{.world_count = world_count});
}

void RuntimeFacade::set_worker_threads(std::size_t worker_threads) noexcept {
    runtime_->configure(runtime::backend::ConfigureRequest{.worker_threads = worker_threads});
}

std::size_t RuntimeFacade::worker_threads() const noexcept {
    return runtime_->configuration().worker_threads;
}

std::size_t RuntimeFacade::effective_worker_threads() const noexcept {
    return runtime_->configuration().effective_worker_threads;
}

bool RuntimeFacade::load_database(const std::string &path) {
    return runtime_
        ->load_content(runtime::backend::ContentRequest{
            .kind = runtime::backend::ContentKind::Database,
            .path = &path,
        })
        .loaded;
}

runtime::content::UnitCatalogResult
RuntimeFacade::admit_unit_catalog(const runtime::content::UnitCatalogRequest &request) {
    if (identity_->backend_identity.provider_id !=
        runtime::backend_provider::kBuiltinFlecsCpuProviderId) {
        return {.status = runtime::content::UnitCatalogAdmission::UnsupportedBackend,
                .diagnostic = "unit_catalog.backend_unsupported"};
    }
    return runtime_
        ->load_content(runtime::backend::ContentRequest{
            .kind = runtime::backend::ContentKind::SelectedUnitCatalog,
            .unit_catalog = &request,
        })
        .unit_catalog;
}

int RuntimeFacade::resolve_default_loadout_station(std::size_t world_index,
                                                   const std::string &platform,
                                                   const std::string &store) const {
    return runtime_->resolve_default_loadout_station(world_index, platform, store);
}

bool RuntimeFacade::load_unit_definitions(const std::string &path, std::string *error) {
    runtime::backend::ContentResult result =
        runtime_->load_content(runtime::backend::ContentRequest{
            .kind = runtime::backend::ContentKind::UnitDefinitions,
            .path = &path,
        });
    if (error != nullptr) {
        *error = result.error;
    }
    return result.loaded;
}
