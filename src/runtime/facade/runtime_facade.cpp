#include "runtime/facade/runtime_facade_internal.h"

#include "runtime/facade/internal/world_batch_backend_provider.h"
#include "runtime/contracts/authority/runtime_authority_contract.h"
#include "runtime/contracts/composition/resolved_execution_plan.v1.generated.h"
#include "runtime/contracts/composition/runtime_composition_evidence.v1.generated.h"
#include "runtime/contracts/composition/mechanism_reference_manifest.v1.generated.h"
#include "core/engine/default_executable_composition_graph.h"

#include <nlohmann/json.hpp>

#include <cstddef>
#include <memory>
#include <stdexcept>
#include <utility>

namespace {
std::shared_ptr<const RuntimeCompositionEvidence>
admit_composition_identity(const std::string &plan_json) {
    const auto validation =
        runtime::authority_contracts::validate_resolved_execution_plan_json(plan_json);
    if (!validation.valid) {
        throw std::invalid_argument(validation.code + ":" + validation.detail);
    }
    const auto manifest_json =
        runtime::authority_contracts::resolved_manifest_from_execution_plan_json(plan_json);
    if (!manifest_json) {
        throw std::invalid_argument("closed execution plan has no resolved manifest");
    }
    runtime::composition_contracts::BuiltinExecutionProfile profile;
    if (!runtime::engine::admit_builtin_execution_profile(*manifest_json, &profile)) {
        throw std::invalid_argument(
            "closed execution plan does not select an exact owner manifest");
    }
    const auto plan = nlohmann::json::parse(plan_json);
    const auto &inputs = plan.at("owner_inputs");
    const auto &bindings = plan.at("input_bindings");
    const auto &resolved = inputs.at("resolved_manifest");
    const auto &manifest = resolved.at("manifest");
    const auto &backend = inputs.at("backend_request");
    RuntimeCompositionEvidence anchors;
    anchors.composition_id = manifest.at("composition_id");
    anchors.requested_profile_id = manifest.at("requested_profile").at("profile_id");
    anchors.requested_profile_version = manifest.at("requested_profile").at("profile_version");
    anchors.runtime_request_sha256 = bindings.at("request_sha256");
    anchors.requested_manifest_sha256 = bindings.at("requested_manifest_sha256");
    anchors.resolved_manifest_sha256 = bindings.at("resolved_manifest_sha256");
    anchors.catalog_lock_sha256 = bindings.at("catalog_lock_sha256");
    anchors.profile_projection_sha256 = bindings.at("profile_projection_sha256");
    anchors.resolver_contract_version = resolved.at("resolver_contract_version");
    for (const auto &provider : manifest.at("providers")) {
        anchors.provider_versions.push_back(
            {provider.at("provider_id"), provider.at("implementation_version")});
    }
    anchors.backend = {
        .provider_id = backend.at("provider_id"),
        .implementation_version = backend.at("provider_implementation_version"),
        .backend_profile_id = backend.at("backend_profile_id"),
        .admitted_capabilities =
            backend.at("required_capabilities").get<std::vector<std::string>>(),
    };
    anchors.executable_graph_sha256 =
        profile == runtime::composition_contracts::BuiltinExecutionProfile::DefaultCompatibility
            ? std::string(
                  runtime::composition_evidence_contracts::generated::kExecutableGraphSha256)
            : std::string(runtime::composition_contracts::generated::
                              kMechanismReferenceExecutableGraphSha256);
    anchors.stage_contract_version = manifest.at("contract_versions").at("stage");
    return std::make_shared<const RuntimeCompositionEvidence>(std::move(anchors));
}
} // namespace

RuntimeFacade::RuntimeFacade(std::size_t world_count)
    : RuntimeFacade(world_count,
                    std::string(runtime::contracts::generated::kDefaultResolvedExecutionPlanJson)) {
}

RuntimeFacade::RuntimeFacade(std::size_t world_count, std::string resolved_execution_plan_json)
    : identity_(std::make_shared<RuntimeFacadeIdentity>()) {
    identity_->admitted_composition = admit_composition_identity(resolved_execution_plan_json);
    runtime::backend_provider::WorldBatchBackendProviderMaterialization materialized =
        runtime::backend_provider::materialize_default_world_batch_backend(
            world_count, resolved_execution_plan_json);
    if (!materialized) {
        throw std::runtime_error(materialized.error.code + "@" + materialized.error.subject + ": " +
                                 materialized.error.detail);
    }
    identity_->backend_identity = std::move(materialized.identity);
    runtime_ = std::move(materialized.backend);
}

RuntimeFacade::RuntimeFacade(std::size_t world_count, std::string resolved_execution_plan_json,
                             std::string domain_profile, std::string pipeline_phase_policy)
    : identity_(std::make_shared<RuntimeFacadeIdentity>()) {
    const std::string effective_plan_json =
        resolved_execution_plan_json.empty()
            ? std::string(runtime::contracts::generated::kDefaultResolvedExecutionPlanJson)
            : std::move(resolved_execution_plan_json);
    if (!domain_profile.empty()) {
        (void)runtime::systems::parse_contribution_domain_mask(domain_profile);
    }
    if (!pipeline_phase_policy.empty()) {
        (void)runtime::systems::parse_pipeline_phase_policy(pipeline_phase_policy);
    }
    identity_->admitted_composition = admit_composition_identity(effective_plan_json);
    runtime::backend_provider::WorldBatchBackendProviderMaterialization materialized =
        runtime::backend_provider::materialize_default_world_batch_backend(
            world_count, effective_plan_json, domain_profile, pipeline_phase_policy);
    if (!materialized) {
        throw std::runtime_error(materialized.error.code + "@" + materialized.error.subject + ": " +
                                 materialized.error.detail);
    }
    identity_->backend_identity = std::move(materialized.identity);
    runtime_ = std::move(materialized.backend);
}

RuntimeFacade::RuntimeFacade(const RuntimeBatchConfig &config) : RuntimeFacade(config.world_count) {
    configure_batch(config);
}

// Out-of-line so std::unique_ptr<IWorldBatchBackend> can stay incomplete at
// the public header boundary.
RuntimeFacade::RuntimeFacade(RuntimeFacade &&) noexcept = default;
RuntimeFacade &RuntimeFacade::operator=(RuntimeFacade &&) noexcept = default;
RuntimeFacade::~RuntimeFacade() = default;

RuntimeNativeSnapshotFacts RuntimeFacade::native_snapshot_facts(std::size_t world_index) const {
    return runtime_->native_snapshot_facts(world_index);
}

std::unique_ptr<RuntimeFacadeNativeBranch>
RuntimeFacade::fork_native_branch(std::size_t world_index, std::string intervention_digest,
                                  std::uint64_t horizon) {
    return runtime_->fork_native_branch(world_index, std::move(intervention_digest), horizon);
}
