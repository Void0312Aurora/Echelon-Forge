#include "runtime/facade/runtime_facade_internal.h"

#include <algorithm>
#include <array>
#include <string>
#include <string_view>
#include <utility>

namespace {

namespace evidence = runtime::composition_evidence_contracts;

RuntimeCompositionEvidenceResult unavailable(std::string code, std::string detail) {
    return {
        .available = false,
        .evidence = {},
        .error_code = std::move(code),
        .error_detail = std::move(detail),
    };
}

constexpr std::array<std::string_view, 5> kScopeNames = {"application", "backend", "batch", "world",
                                                         "episode"};

} // namespace

RuntimeCompositionEvidenceResult RuntimeFacade::export_composition_evidence() const {
    if (runtime_ == nullptr || identity_ == nullptr) {
        return unavailable("composition_evidence.runtime_unavailable",
                           "facade runtime identity is not available");
    }
    if (identity_->certification_status ==
        RuntimeCompositionCertificationStatus::UncertifiedDevelopment) {
        return unavailable("composition_evidence.uncertified_development_composition",
                           "uncertified development composition (" + domain_profile() + ", " +
                               pipeline_phase_policy() +
                               ") is not eligible for certified maintained composition evidence");
    }
    if (!identity_->admitted_composition) {
        return unavailable("composition_evidence.runtime_unavailable",
                           "facade runtime identity is not available");
    }

    const runtime::backend::Diagnostics diagnostics = runtime_->diagnostics();
    if (diagnostics.world_compositions.empty()) {
        return unavailable("composition_evidence.no_realized_worlds",
                           "zero-world facade has no realized composition evidence");
    }
    if (diagnostics.world_compositions.size() != diagnostics.world_count) {
        return unavailable("composition_evidence.world_count_mismatch",
                           "backend diagnostics omitted a realized world");
    }
    const auto &backend_identity = identity_->backend_identity;
    const auto &anchors = *identity_->admitted_composition;
    if (backend_identity.provider_id != anchors.backend.provider_id ||
        backend_identity.implementation_version != anchors.backend.implementation_version ||
        backend_identity.backend_profile_id != anchors.backend.backend_profile_id ||
        backend_identity.admitted_capabilities != anchors.backend.admitted_capabilities) {
        return unavailable(
            "composition_evidence.backend_identity_mismatch",
            "materialized backend identity does not match the admitted plan owner anchor: " +
                backend_identity.provider_id + "@" + backend_identity.implementation_version + "/" +
                backend_identity.backend_profile_id +
                "/capabilities=" + std::to_string(backend_identity.admitted_capabilities.size()));
    }

    RuntimeCompositionEvidence value = anchors;
    value.backend = {
        .provider_id = backend_identity.provider_id,
        .implementation_version = backend_identity.implementation_version,
        .backend_profile_id = backend_identity.backend_profile_id,
        .admitted_capabilities = backend_identity.admitted_capabilities,
    };
    value.host_mode = identity_->host_context.host_mode;
    value.binding_version = identity_->host_context.binding_version;
    std::vector<std::string> topology;

    for (const auto &world : diagnostics.world_compositions) {
        topology.push_back(world.cpu_scheduler_topology_json);
        if (world.requested_manifest_sha256 != value.requested_manifest_sha256 ||
            world.resolved_manifest_sha256 != value.resolved_manifest_sha256 ||
            world.executable_graph_sha256 != value.executable_graph_sha256) {
            return unavailable(
                "composition_evidence.runtime_identity_mismatch",
                "realized world identity does not match the admitted plan owner anchor");
        }
        evidence::WorldInstanceEvidence world_evidence;
        world_evidence.world_index = world.world_index;
        for (std::size_t index = 0; index < kScopeNames.size(); ++index) {
            const std::string instance_prefix =
                "composition:" + std::to_string(identity_->composition_incarnation) +
                "/world:" + std::to_string(world.world_index);
            world_evidence.scope_generations.push_back({
                .scope = std::string(kScopeNames[index]),
                .instance_id = instance_prefix + "/" + std::string(kScopeNames[index]),
                .generation = world.scope_generations[index],
            });
        }
        value.world_instances.push_back(std::move(world_evidence));
    }

    value = evidence::seal_runtime_composition_evidence(std::move(value));
    const auto validation = evidence::validate_runtime_composition_evidence(value);
    if (!validation.valid) {
        const std::string detail =
            validation.issues.empty()
                ? "runtime evidence failed validation"
                : validation.issues.front().code + "@" + validation.issues.front().path;
        return unavailable("composition_evidence.invalid_runtime_evidence", detail);
    }
    return {
        .available = true,
        .evidence = std::move(value),
        .error_code = {},
        .error_detail = {},
        .cpu_scheduler_topology_json = std::move(topology),
    };
}

RuntimeCompositionEvidenceComparison
RuntimeFacade::compare_composition_evidence(const RuntimeCompositionEvidence &expected) const {
    const RuntimeCompositionEvidenceResult actual = export_composition_evidence();
    if (!actual.available) {
        return {
            .compatible = false,
            .mismatches = {"actual:" + actual.error_code},
        };
    }
    return evidence::compare_runtime_composition_evidence(expected, actual.evidence);
}
