#include "interfaces/python/bindings_runtime_detail.h"

#include <cstddef>
#include <cstdint>
#include <nanobind/stl/optional.h>
#include <string>
#include <utility>
#include <vector>

#include "runtime/facade/runtime_facade.h"

void bind_runtime_runtime(nb::module_ &m) {
    nb::class_<runtime::scheduler::StageNodeManifest> stage_node_manifest_class(
        m, "StageNodeManifest");
    stage_node_manifest_class.def(nb::init<>())
        .def_rw("node_id", &runtime::scheduler::StageNodeManifest::node_id)
        .def_rw("semantic_stage", &runtime::scheduler::StageNodeManifest::semantic_stage)
        .def_rw("owner_module", &runtime::scheduler::StageNodeManifest::owner_module)
        .def_rw("input_packets", &runtime::scheduler::StageNodeManifest::input_packets)
        .def_rw("output_packets", &runtime::scheduler::StageNodeManifest::output_packets)
        .def_rw("read_state_shards", &runtime::scheduler::StageNodeManifest::read_state_shards)
        .def_rw("write_state_shards", &runtime::scheduler::StageNodeManifest::write_state_shards)
        .def_rw("read_snapshot_policy",
                &runtime::scheduler::StageNodeManifest::read_snapshot_policy)
        .def_rw("write_commit_policy", &runtime::scheduler::StageNodeManifest::write_commit_policy)
        .def_rw("clock_domain", &runtime::scheduler::StageNodeManifest::clock_domain)
        .def_rw("latency_policy", &runtime::scheduler::StageNodeManifest::latency_policy)
        .def_rw("sync_policy", &runtime::scheduler::StageNodeManifest::sync_policy)
        .def_rw("allowed_same_window_edges",
                &runtime::scheduler::StageNodeManifest::allowed_same_window_edges)
        .def_rw("required_barriers", &runtime::scheduler::StageNodeManifest::required_barriers)
        .def_rw("event_families_emitted",
                &runtime::scheduler::StageNodeManifest::event_families_emitted)
        .def_rw("diagnostic_trace_obligations",
                &runtime::scheduler::StageNodeManifest::diagnostic_trace_obligations)
        .def_rw("facade_visibility", &runtime::scheduler::StageNodeManifest::facade_visibility)
        .def_rw("adapter_projection_allowed",
                &runtime::scheduler::StageNodeManifest::adapter_projection_allowed);

    namespace rtc = echelon_forge::runtime_contracts::v1;
    // Plain value projections; no caller-created runtime owner or privilege.
    nb::class_<rtc::RuntimeIdentity128>(m, "RuntimeIdentity128")
        .def_ro("high", &rtc::RuntimeIdentity128::high)
        .def_ro("low", &rtc::RuntimeIdentity128::low)
        .def("well_formed", &rtc::RuntimeIdentity128::well_formed)
        .def("__eq__", [](const rtc::RuntimeIdentity128 &a, const rtc::RuntimeIdentity128 &b) {
            return a == b;
        });
    nb::class_<rtc::RuntimeHostIdentity>(m, "RuntimeHostIdentity")
        .def_prop_ro("host_id", [](const rtc::RuntimeHostIdentity &ref) { return ref.host_id; })
        .def_prop_ro("boot_id", [](const rtc::RuntimeHostIdentity &ref) { return ref.boot_id; })
        .def("well_formed", &rtc::RuntimeHostIdentity::well_formed)
        .def("__eq__", [](const rtc::RuntimeHostIdentity &a, const rtc::RuntimeHostIdentity &b) {
            return a == b;
        });
    nb::class_<rtc::RuntimeIncarnationRef>(m, "RuntimeIncarnationRef")
        .def_prop_ro("host", [](const rtc::RuntimeIncarnationRef &ref) { return ref.host; })
        .def_ro("incarnation_epoch", &rtc::RuntimeIncarnationRef::incarnation_epoch)
        .def("well_formed", &rtc::RuntimeIncarnationRef::well_formed)
        .def("__eq__", [](const rtc::RuntimeIncarnationRef &a,
                          const rtc::RuntimeIncarnationRef &b) { return a == b; });
    nb::class_<rtc::RuntimeWorldRef>(m, "RuntimeWorldRef")
        .def_prop_ro("incarnation", [](const rtc::RuntimeWorldRef &ref) { return ref.incarnation; })
        .def_ro("world_slot", &rtc::RuntimeWorldRef::world_slot)
        .def_ro("world_generation", &rtc::RuntimeWorldRef::world_generation)
        .def("well_formed", &rtc::RuntimeWorldRef::well_formed)
        .def("__eq__",
             [](const rtc::RuntimeWorldRef &a, const rtc::RuntimeWorldRef &b) { return a == b; });
    nb::class_<rtc::RuntimeEntityRef>(m, "RuntimeEntityRef")
        .def_prop_ro("world", [](const rtc::RuntimeEntityRef &ref) { return ref.world; })
        .def_ro("entity_id", &rtc::RuntimeEntityRef::entity_id)
        .def_ro("entity_generation", &rtc::RuntimeEntityRef::entity_generation)
        .def("well_formed", &rtc::RuntimeEntityRef::well_formed)
        .def("__eq__",
             [](const rtc::RuntimeEntityRef &a, const rtc::RuntimeEntityRef &b) { return a == b; });

    nb::class_<rtc::RuntimeEpisodeRef>(m, "RuntimeEpisodeRef")
        .def_prop_ro("world", [](const rtc::RuntimeEpisodeRef &ref) { return ref.world; })
        .def_prop_ro("episode_id", [](const rtc::RuntimeEpisodeRef &ref) { return ref.episode_id; })
        .def_ro("episode_generation", &rtc::RuntimeEpisodeRef::episode_generation)
        .def("well_formed", &rtc::RuntimeEpisodeRef::well_formed)
        .def("__eq__", [](const rtc::RuntimeEpisodeRef &a, const rtc::RuntimeEpisodeRef &b) {
            return a == b;
        });
    nb::class_<rtc::RuntimeRequestRef>(m, "RuntimeRequestRef")
        .def_prop_ro("episode", [](const rtc::RuntimeRequestRef &ref) { return ref.episode; })
        .def_ro("request_sequence", &rtc::RuntimeRequestRef::request_sequence)
        .def("well_formed", &rtc::RuntimeRequestRef::well_formed)
        .def("__eq__", [](const rtc::RuntimeRequestRef &a, const rtc::RuntimeRequestRef &b) {
            return a == b;
        });
    nb::class_<rtc::RuntimeResultRef>(m, "RuntimeResultRef")
        .def_prop_ro("request", [](const rtc::RuntimeResultRef &ref) { return ref.request; })
        .def("well_formed", &rtc::RuntimeResultRef::well_formed)
        .def("__eq__",
             [](const rtc::RuntimeResultRef &a, const rtc::RuntimeResultRef &b) { return a == b; });

    nb::class_<RuntimeNativeSnapshotFacts>(m, "RuntimeNativeSnapshotFacts")
        .def(nb::init<>())
        .def_rw("step", &RuntimeNativeSnapshotFacts::step)
        .def_rw("state_digest", &RuntimeNativeSnapshotFacts::state_digest)
        .def_rw("event_cursor", &RuntimeNativeSnapshotFacts::event_cursor)
        .def_rw("rng_digest", &RuntimeNativeSnapshotFacts::rng_digest)
        .def_rw("terminated", &RuntimeNativeSnapshotFacts::terminated)
        .def_ro("episode_seed", &RuntimeNativeSnapshotFacts::episode_seed)
        .def("well_formed", &RuntimeNativeSnapshotFacts::well_formed);

    nb::class_<RuntimeNativeSnapshotExpectation>(m, "RuntimeNativeSnapshotExpectation")
        // Return detached facts by value. The bound owner token has no
        // public constructor, mutable state or serialization mechanism.
        .def_prop_ro("facts", [](const RuntimeNativeSnapshotExpectation &expected) {
            return expected.facts();
        });
    nb::enum_<RuntimeNativeSnapshotCheckStatus>(m, "RuntimeNativeSnapshotCheckStatus")
        .value("Current", RuntimeNativeSnapshotCheckStatus::Current)
        .value("RetiredExpectation", RuntimeNativeSnapshotCheckStatus::RetiredExpectation)
        .value("WrongOwner", RuntimeNativeSnapshotCheckStatus::WrongOwner)
        .value("StaleState", RuntimeNativeSnapshotCheckStatus::StaleState)
        .value("SourceRejected", RuntimeNativeSnapshotCheckStatus::SourceRejected)
        .value("InvalidRequest", RuntimeNativeSnapshotCheckStatus::InvalidRequest);
    nb::class_<RuntimeNativeSnapshotCheckResult>(m, "RuntimeNativeSnapshotCheckResult")
        .def_ro("status", &RuntimeNativeSnapshotCheckResult::status)
        .def_ro("diagnostic", &RuntimeNativeSnapshotCheckResult::diagnostic)
        .def("current", &RuntimeNativeSnapshotCheckResult::current);

    nb::enum_<RuntimeNativeBranchForkStatus>(m, "RuntimeNativeBranchForkStatus")
        .value("Forked", RuntimeNativeBranchForkStatus::Forked)
        .value("RetiredExpectation", RuntimeNativeBranchForkStatus::RetiredExpectation)
        .value("WrongOwner", RuntimeNativeBranchForkStatus::WrongOwner)
        .value("StaleState", RuntimeNativeBranchForkStatus::StaleState)
        .value("SourceRejected", RuntimeNativeBranchForkStatus::SourceRejected)
        .value("InvalidRequest", RuntimeNativeBranchForkStatus::InvalidRequest)
        .value("CloneFailed", RuntimeNativeBranchForkStatus::CloneFailed);
    // The existing move-only result owns the unpublished child. Transfer it
    // explicitly at most once; a refused or consumed result has no child.
    nb::class_<RuntimeNativeBranchForkResult>(m, "RuntimeNativeBranchForkResult")
        .def_ro("status", &RuntimeNativeBranchForkResult::status)
        .def_ro("diagnostic", &RuntimeNativeBranchForkResult::diagnostic)
        .def(
            "take_branch",
            [](RuntimeNativeBranchForkResult &result) { return result.branch.release(); },
            nb::rv_policy::take_ownership);

    nb::class_<RuntimeFacadeNativeBranch>(m, "RuntimeFacadeNativeBranch")
        .def("valid", &RuntimeFacadeNativeBranch::valid)
        .def("domain_profile", &RuntimeFacadeNativeBranch::domain_profile)
        .def("pipeline_phase_policy", &RuntimeFacadeNativeBranch::pipeline_phase_policy)
        .def("composition_certification_status",
             &RuntimeFacadeNativeBranch::composition_certification_status)
        .def("runtime_world_ref", &RuntimeFacadeNativeBranch::runtime_world_ref)
        .def("runtime_world_ref_is_current",
             &RuntimeFacadeNativeBranch::runtime_world_ref_is_current, nb::arg("expected"))
        .def("snapshot_facts", &RuntimeFacadeNativeBranch::snapshot_facts)
        .def("snapshot_expectation", &RuntimeFacadeNativeBranch::snapshot_expectation)
        .def("validate_snapshot_expectation",
             &RuntimeFacadeNativeBranch::validate_snapshot_expectation, nb::arg("expected"))
        .def("fork_native_branch_if_current",
             &RuntimeFacadeNativeBranch::fork_native_branch_if_current, nb::arg("expected"),
             nb::arg("intervention_digest"), nb::arg("horizon"))
        .def("step_pilot_actions", &RuntimeFacadeNativeBranch::step_pilot_actions,
             nb::arg("actions"))
        .def("read_observation_packet", &RuntimeFacadeNativeBranch::read_observation_packet,
             nb::arg("refs"))
        .def(
            "checkpoint",
            [](const RuntimeFacadeNativeBranch &self) { return self.checkpoint().release(); },
            nb::rv_policy::take_ownership)
        .def(
            "fork_native_branch",
            [](const RuntimeFacadeNativeBranch &self, std::string intervention_digest,
               std::uint64_t horizon) {
                return self.fork_native_branch(std::move(intervention_digest), horizon).release();
            },
            nb::arg("intervention_digest"), nb::arg("horizon"), nb::rv_policy::take_ownership);

    nb::class_<RuntimeCapabilities> runtime_capabilities_class(m, "RuntimeCapabilities");
    runtime_capabilities_class.def(nb::init<>());
#define EF_RUNTIME_CAPABILITIES_FIELD(type, name, default_value)                                   \
    runtime_capabilities_class.def_rw(#name, &RuntimeCapabilities::name);
#include "runtime/facade/detail/runtime/runtime_capabilities.inc"

    nb::class_<RuntimeBatchConfig> runtime_batch_config_class(m, "RuntimeBatchConfig");
    runtime_batch_config_class.def(nb::init<>());
#define EF_RUNTIME_BATCH_CONFIG_FIELD(type, name, default_value)                                   \
    runtime_batch_config_class.def_rw(#name, &RuntimeBatchConfig::name);
#include "runtime/facade/detail/runtime/runtime_batch_config.inc"

    nb::class_<runtime::composition_evidence_contracts::ProviderVersionEvidence>(
        m, "RuntimeProviderVersionEvidence")
        .def(nb::init<>())
        .def_rw("provider_id",
                &runtime::composition_evidence_contracts::ProviderVersionEvidence::provider_id)
        .def_rw("implementation_version", &runtime::composition_evidence_contracts::
                                              ProviderVersionEvidence::implementation_version);

    nb::class_<runtime::composition_evidence_contracts::BackendEvidence>(
        m, "RuntimeBackendCompositionEvidence")
        .def(nb::init<>())
        .def_rw("provider_id",
                &runtime::composition_evidence_contracts::BackendEvidence::provider_id)
        .def_rw("implementation_version",
                &runtime::composition_evidence_contracts::BackendEvidence::implementation_version)
        .def_rw("backend_profile_id",
                &runtime::composition_evidence_contracts::BackendEvidence::backend_profile_id)
        .def_rw("admitted_capabilities",
                &runtime::composition_evidence_contracts::BackendEvidence::admitted_capabilities);

    nb::class_<runtime::composition_evidence_contracts::ScopeGenerationEvidence>(
        m, "RuntimeScopeGenerationEvidence")
        .def(nb::init<>())
        .def_rw("scope", &runtime::composition_evidence_contracts::ScopeGenerationEvidence::scope)
        .def_rw("instance_id",
                &runtime::composition_evidence_contracts::ScopeGenerationEvidence::instance_id)
        .def_rw("generation",
                &runtime::composition_evidence_contracts::ScopeGenerationEvidence::generation);

    nb::class_<runtime::composition_evidence_contracts::WorldInstanceEvidence>(
        m, "RuntimeWorldInstanceEvidence")
        .def(nb::init<>())
        .def_rw("world_index",
                &runtime::composition_evidence_contracts::WorldInstanceEvidence::world_index)
        .def_rw("scope_generations",
                &runtime::composition_evidence_contracts::WorldInstanceEvidence::scope_generations);

    nb::class_<RuntimeCompositionEvidence>(m, "RuntimeCompositionEvidence")
        .def(nb::init<>())
        .def_rw("schema_version", &RuntimeCompositionEvidence::schema_version)
        .def_rw("evidence_contract_version", &RuntimeCompositionEvidence::evidence_contract_version)
        .def_rw("composition_id", &RuntimeCompositionEvidence::composition_id)
        .def_rw("requested_profile_id", &RuntimeCompositionEvidence::requested_profile_id)
        .def_rw("requested_profile_version", &RuntimeCompositionEvidence::requested_profile_version)
        .def_rw("runtime_request_sha256", &RuntimeCompositionEvidence::runtime_request_sha256)
        .def_rw("requested_manifest_sha256", &RuntimeCompositionEvidence::requested_manifest_sha256)
        .def_rw("resolved_manifest_sha256", &RuntimeCompositionEvidence::resolved_manifest_sha256)
        .def_rw("catalog_lock_sha256", &RuntimeCompositionEvidence::catalog_lock_sha256)
        .def_rw("profile_projection_sha256", &RuntimeCompositionEvidence::profile_projection_sha256)
        .def_rw("resolver_contract_version", &RuntimeCompositionEvidence::resolver_contract_version)
        .def_rw("provider_versions", &RuntimeCompositionEvidence::provider_versions)
        .def_rw("backend", &RuntimeCompositionEvidence::backend)
        .def_rw("executable_graph_sha256", &RuntimeCompositionEvidence::executable_graph_sha256)
        .def_rw("stage_contract_version", &RuntimeCompositionEvidence::stage_contract_version)
        .def_rw("host_mode", &RuntimeCompositionEvidence::host_mode)
        .def_rw("binding_version", &RuntimeCompositionEvidence::binding_version)
        .def_rw("world_instances", &RuntimeCompositionEvidence::world_instances)
        .def_rw("canonicalization", &RuntimeCompositionEvidence::canonicalization)
        .def_rw("hash_algorithm", &RuntimeCompositionEvidence::hash_algorithm)
        .def_rw("canonical_json", &RuntimeCompositionEvidence::canonical_json)
        .def_rw("evidence_sha256", &RuntimeCompositionEvidence::evidence_sha256);

    nb::class_<RuntimeCompositionEvidenceResult>(m, "RuntimeCompositionEvidenceResult")
        .def(nb::init<>())
        .def_rw("available", &RuntimeCompositionEvidenceResult::available)
        .def_rw("evidence", &RuntimeCompositionEvidenceResult::evidence)
        .def_rw("error_code", &RuntimeCompositionEvidenceResult::error_code)
        .def_rw("error_detail", &RuntimeCompositionEvidenceResult::error_detail)
        .def_rw("cpu_scheduler_topology_json",
                &RuntimeCompositionEvidenceResult::cpu_scheduler_topology_json);

    nb::class_<RuntimeCompositionEvidenceComparison>(m, "RuntimeCompositionEvidenceComparison")
        .def(nb::init<>())
        .def_rw("compatible", &RuntimeCompositionEvidenceComparison::compatible)
        .def_rw("mismatches", &RuntimeCompositionEvidenceComparison::mismatches);

    nb::class_<RuntimeBackendRequest>(m, "RuntimeBackendRequest")
        .def(nb::init<>())
        .def_rw("backend_profile_id", &RuntimeBackendRequest::backend_profile_id)
        .def_rw("capability_manifest_id", &RuntimeBackendRequest::capability_manifest_id)
        .def_rw("parity_budget_ref", &RuntimeBackendRequest::parity_budget_ref)
        .def_rw("requested_feature_ids", &RuntimeBackendRequest::requested_feature_ids)
        .def_rw("allow_unmaintained_candidate",
                &RuntimeBackendRequest::allow_unmaintained_candidate);

    nb::class_<RuntimeBackendAdmission>(m, "RuntimeBackendAdmission")
        .def(nb::init<>())
        .def_rw("admitted", &RuntimeBackendAdmission::admitted)
        .def_rw("maintained_selection", &RuntimeBackendAdmission::maintained_selection)
        .def_rw("experimental_selection", &RuntimeBackendAdmission::experimental_selection)
        .def_rw("backend_profile_id", &RuntimeBackendAdmission::backend_profile_id)
        .def_rw("capability_manifest_id", &RuntimeBackendAdmission::capability_manifest_id)
        .def_rw("parity_budget_ref", &RuntimeBackendAdmission::parity_budget_ref)
        .def_rw("rejection_reason", &RuntimeBackendAdmission::rejection_reason)
        .def_rw("errors", &RuntimeBackendAdmission::errors);

    nb::class_<RuntimeFidelityRequest> runtime_fidelity_request_class(m, "RuntimeFidelityRequest");
    runtime_fidelity_request_class.def(nb::init<>());
#define EF_RUNTIME_FIDELITY_REQUEST_FIELD(type, name, default_value)                               \
    runtime_fidelity_request_class.def_rw(#name, &RuntimeFidelityRequest::name);
#include "runtime/facade/detail/runtime/runtime_fidelity_request.inc"

    nb::class_<RuntimeFidelityAdmission> runtime_fidelity_admission_class(
        m, "RuntimeFidelityAdmission");
    runtime_fidelity_admission_class.def(nb::init<>());
#define EF_RUNTIME_FIDELITY_ADMISSION_FIELD(type, name, default_value)                             \
    runtime_fidelity_admission_class.def_rw(#name, &RuntimeFidelityAdmission::name);
#include "runtime/facade/detail/runtime/runtime_fidelity_admission.inc"

    nb::class_<DeviceResidentOutputDescriptor> device_resident_output_descriptor_class(
        m, "DeviceResidentOutputDescriptor");
    device_resident_output_descriptor_class.def(nb::init<>());
#define EF_RESIDENT_DEVICE_OUTPUT_DESCRIPTOR_FIELD(type, name, default_value)                      \
    device_resident_output_descriptor_class.def_rw(#name, &DeviceResidentOutputDescriptor::name);
#include "runtime/facade/detail/runtime/resident_device_output_descriptor.inc"
}
