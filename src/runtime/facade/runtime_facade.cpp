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
    const auto manifest_json =
        runtime::authority_contracts::resolved_manifest_from_execution_plan_json(plan_json);
    if (!manifest_json) {
        throw std::invalid_argument(manifest_json.error().code + ":" +
                                    manifest_json.error().detail);
    }
    runtime::composition_contracts::BuiltinExecutionProfile profile;
    if (!runtime::engine::admit_builtin_execution_profile(manifest_json.value(), &profile)) {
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

void verify_certified_realized_identities(const RuntimeFacadeIdentity &identity,
                                          const IWorldBatchBackend &backend) {
    if (!identity.admitted_composition) {
        throw std::logic_error("certified facade is missing admitted composition anchors");
    }
    const auto &anchors = *identity.admitted_composition;
    const runtime::backend::Diagnostics diagnostics = backend.diagnostics();
    for (const auto &world : diagnostics.world_compositions) {
        if (world.requested_manifest_sha256 != anchors.requested_manifest_sha256 ||
            world.resolved_manifest_sha256 != anchors.resolved_manifest_sha256 ||
            world.executable_graph_sha256 != anchors.executable_graph_sha256) {
            throw std::logic_error(
                "realized world identity does not match the admitted certified plan anchor");
        }
    }
}
} // namespace

RuntimeFacade::RuntimeFacade(std::size_t world_count)
    : RuntimeFacade(world_count,
                    std::string(runtime::contracts::generated::kDefaultResolvedExecutionPlanJson)) {
}

RuntimeFacade::RuntimeFacade(std::size_t world_count, std::string resolved_execution_plan_json)
    : identity_(std::make_shared<RuntimeFacadeIdentity>()) {
    if (resolved_execution_plan_json.empty()) {
        throw std::invalid_argument(
            "resolved_execution_plan_json must not be empty; use the default constructor for the "
            "certified default plan");
    }
    identity_->certification_status = RuntimeCompositionCertificationStatus::CertifiedMaintained;
    identity_->admitted_composition = admit_composition_identity(resolved_execution_plan_json);
    runtime::backend_provider::WorldBatchBackendProviderMaterialization materialized =
        runtime::backend_provider::materialize_default_world_batch_backend(
            world_count, resolved_execution_plan_json);
    if (!materialized) {
        throw std::runtime_error(materialized.error.code + "@" + materialized.error.subject + ": " +
                                 materialized.error.detail);
    }
    verify_certified_realized_identities(*identity_, *materialized.backend);
    identity_->backend_identity = std::move(materialized.identity);
    runtime_ = std::move(materialized.backend);
}

RuntimeFacade::RuntimeFacade(DevelopmentCompositionTag, std::size_t world_count,
                             std::string domain_profile, std::string pipeline_phase_policy)
    : identity_(std::make_shared<RuntimeFacadeIdentity>()) {
    identity_->certification_status = RuntimeCompositionCertificationStatus::UncertifiedDevelopment;
    identity_->admitted_composition = nullptr;
    const std::string bootstrap_plan_json(
        runtime::contracts::generated::kDefaultResolvedExecutionPlanJson);
    runtime::backend_provider::WorldBatchBackendProviderMaterialization materialized =
        runtime::backend_provider::materialize_default_world_batch_backend(
            world_count, bootstrap_plan_json, domain_profile, pipeline_phase_policy);
    if (!materialized) {
        throw std::runtime_error(materialized.error.code + "@" + materialized.error.subject + ": " +
                                 materialized.error.detail);
    }
    identity_->backend_identity = std::move(materialized.identity);
    runtime_ = std::move(materialized.backend);
}

RuntimeFacade RuntimeFacade::create_development_composition(std::size_t world_count,
                                                            std::string domain_profile,
                                                            std::string pipeline_phase_policy) {
    if (domain_profile.empty()) {
        throw std::invalid_argument("domain_profile must not be empty");
    }
    if (pipeline_phase_policy.empty()) {
        throw std::invalid_argument("pipeline_phase_policy must not be empty");
    }
    const auto mask = runtime::systems::parse_contribution_domain_mask(domain_profile);
    const auto policy = runtime::systems::parse_pipeline_phase_policy(pipeline_phase_policy);
    if (mask == runtime::systems::ContributionDomain::All &&
        policy == runtime::systems::PipelinePhasePolicy::SemanticCausalPhases) {
        return RuntimeFacade(world_count);
    }
    return RuntimeFacade(DevelopmentCompositionTag{}, world_count,
                         runtime::systems::contribution_domain_mask_name(mask),
                         std::string(runtime::systems::pipeline_phase_policy_name(policy)));
}

RuntimeFacade::RuntimeFacade(const RuntimeBatchConfig &config) : RuntimeFacade(config.world_count) {
    configure_batch(config);
}

// Out-of-line so std::unique_ptr<IWorldBatchBackend> can stay incomplete at
// the public header boundary.
RuntimeFacade::RuntimeFacade(RuntimeFacade &&) noexcept = default;
RuntimeFacade &RuntimeFacade::operator=(RuntimeFacade &&) noexcept = default;
RuntimeFacade::~RuntimeFacade() = default;

runtime::mechanisms::reference_physics::RoomTemperatureReadout
RuntimeFacade::read_room_temperature(const WorldEntityRef &ref, const std::string &unit) const {
    if (!runtime_) {
        throw std::logic_error("room temperature source facade is unavailable");
    }
    return runtime_->read_room_temperature(ref, unit);
}

bool RuntimeFacade::room_temperature_readout_is_current(
    const runtime::mechanisms::reference_physics::RoomTemperatureReadout &readout) const {
    return runtime_ && runtime_->room_temperature_readout_is_current(readout);
}

RuntimeNativeSnapshotFacts RuntimeFacade::native_snapshot_facts(std::size_t world_index) const {
    return runtime_->native_snapshot_facts(world_index);
}

RuntimeNativeSnapshotExpectation
RuntimeFacade::native_snapshot_expectation(std::size_t world_index) const {
    if (!runtime_) {
        throw std::logic_error("native snapshot source facade is unavailable");
    }
    return runtime_->native_snapshot_expectation(world_index);
}

RuntimeNativeSnapshotCheckResult RuntimeFacade::validate_native_snapshot_expectation(
    std::size_t world_index, const RuntimeNativeSnapshotExpectation &expected) const {
    if (!runtime_) {
        return {.status = RuntimeNativeSnapshotCheckStatus::SourceRejected,
                .diagnostic = "native snapshot source facade is unavailable"};
    }
    return runtime_->validate_native_snapshot_expectation(world_index, expected);
}

RuntimeNativeBranchForkResult RuntimeFacade::fork_native_branch_if_current(
    std::size_t world_index, const RuntimeNativeSnapshotExpectation &expected,
    std::string intervention_digest, std::uint64_t horizon) {
    if (!runtime_) {
        return {.status = RuntimeNativeBranchForkStatus::SourceRejected,
                .diagnostic = "native branch source facade is unavailable"};
    }
    return runtime_->fork_native_branch_if_current(world_index, expected,
                                                   std::move(intervention_digest), horizon);
}

std::unique_ptr<RuntimeFacadeNativeBranch>
RuntimeFacade::fork_native_branch(std::size_t world_index, std::string intervention_digest,
                                  std::uint64_t horizon) {
    return runtime_->fork_native_branch(world_index, std::move(intervention_digest), horizon);
}
