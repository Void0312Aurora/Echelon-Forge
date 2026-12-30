#pragma once

#include "runtime/contracts/builtin_execution_profile.h"

#include <algorithm>
#include <cctype>
#include <optional>
#include <stdexcept>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

namespace runtime::scheduler {

inline constexpr bool kClockDomainAdvisoryOnly = true;

inline constexpr std::string_view kReadSnapshotPolicyPreWindow = "pre_window";
inline constexpr std::string_view kReadSnapshotPolicyPostInjection = "post_injection";
inline constexpr std::string_view kReadSnapshotPolicySameWindow = "same_window";
inline constexpr std::string_view kReadSnapshotPolicyCommitted = "committed";
inline constexpr std::string_view kReadSnapshotPolicyDiagnosticOnly = "diagnostic_only";

inline constexpr std::string_view kWriteCommitPolicyStagePublish = "stage_publish";
inline constexpr std::string_view kWriteCommitPolicyWindowCommit = "window_commit";
inline constexpr std::string_view kWriteCommitPolicyDelayedEvent = "delayed_event";
inline constexpr std::string_view kWriteCommitPolicyExportOnly = "export_only";
inline constexpr std::string_view kWriteCommitPolicyDiagnosticOnly = "diagnostic_only";

inline constexpr std::string_view kFacadeVisibilityInternal = "internal";
inline constexpr std::string_view kFacadeVisibilityMaintainedSurface = "maintained_facade_surface";
inline constexpr std::string_view kFacadeVisibilityMaintainedExport = "maintained_facade_export";
inline constexpr std::string_view kFacadeVisibilityAdapterProjection = "adapter_projection";
inline constexpr std::string_view kFacadeVisibilityDiagnosticsOnly = "diagnostics_only";

struct StageNodeManifest {
    std::string node_id;
    std::vector<std::string> semantic_stage;
    std::string owner_module;
    std::vector<std::string> input_packets;
    std::vector<std::string> output_packets;
    std::vector<std::string> read_state_shards;
    std::vector<std::string> write_state_shards;
    std::string read_snapshot_policy;
    std::string write_commit_policy;
    std::string clock_domain;
    std::string latency_policy;
    std::string sync_policy;
    std::vector<std::string> allowed_same_window_edges;
    std::vector<std::string> required_barriers;
    std::vector<std::string> event_families_emitted;
    std::vector<std::string> diagnostic_trace_obligations;
    std::string facade_visibility;
    bool adapter_projection_allowed = false;

    bool operator==(const StageNodeManifest &) const = default;
};

struct StageNodeManifestValidationResult {
    bool valid = true;
    std::vector<std::string> errors;

    void add_error(std::string error) {
        valid = false;
        errors.push_back(std::move(error));
    }
};

inline const std::vector<StageNodeManifest> &stage_node_manifest_registry_seed();

inline bool is_blank(std::string_view value) {
    return std::all_of(value.begin(), value.end(),
                       [](unsigned char c) { return std::isspace(c) != 0; });
}

inline bool contains_value(const std::vector<std::string> &items, std::string_view expected) {
    return std::find(items.begin(), items.end(), expected) != items.end();
}

inline bool declares_same_window_publish(const StageNodeManifest &manifest) {
    return manifest.write_commit_policy == kWriteCommitPolicyStagePublish ||
           manifest.latency_policy.find("same_window") != std::string::npos ||
           contains_value(manifest.required_barriers, "stage_publish");
}

inline bool declares_event_like_outputs(const StageNodeManifest &manifest) {
    return std::any_of(
        manifest.output_packets.begin(), manifest.output_packets.end(),
        [](const std::string &packet) {
            constexpr std::string_view kEventSuffix = "Event";
            constexpr std::string_view kReportSuffix = "Report";
            return (packet.size() >= kEventSuffix.size() && packet.ends_with(kEventSuffix)) ||
                   (packet.size() >= kReportSuffix.size() && packet.ends_with(kReportSuffix));
        });
}

inline bool is_maintained_scheduler_truth(const StageNodeManifest &manifest) {
    return manifest.facade_visibility != kFacadeVisibilityAdapterProjection &&
           manifest.facade_visibility != kFacadeVisibilityDiagnosticsOnly &&
           manifest.write_commit_policy != kWriteCommitPolicyDiagnosticOnly;
}

inline bool is_selected_slice_strict_clock_domain_node(const StageNodeManifest &manifest) {
    return manifest.node_id == "fire_control_launch.v1" ||
           manifest.node_id == "effects_damage.v1" || manifest.node_id == "observation_export.v1";
}

inline std::vector<const StageNodeManifest *>
enumerate_selected_slice_strict_clock_domain_manifests() {
    std::vector<const StageNodeManifest *> manifests;
    for (const auto &manifest : stage_node_manifest_registry_seed()) {
        if (is_selected_slice_strict_clock_domain_node(manifest)) {
            manifests.push_back(&manifest);
        }
    }
    return manifests;
}

inline StageNodeManifestValidationResult
validate_stage_node_manifest(const StageNodeManifest &manifest) {
    StageNodeManifestValidationResult result{};

    if (is_blank(manifest.node_id)) {
        result.add_error("node_id is required");
    }
    if (manifest.semantic_stage.empty()) {
        result.add_error("semantic_stage is required");
    }
    if (is_blank(manifest.owner_module)) {
        result.add_error("owner_module is required");
    }
    if (manifest.input_packets.empty()) {
        result.add_error("input_packets is required for a stage node manifest");
    }
    if (manifest.output_packets.empty()) {
        result.add_error("output_packets is required");
    }
    if (manifest.read_state_shards.empty()) {
        result.add_error("read_state_shards is required");
    }
    if (is_blank(manifest.read_snapshot_policy)) {
        result.add_error("read_snapshot_policy is required");
    }
    if (is_blank(manifest.write_commit_policy)) {
        result.add_error("write_commit_policy is required");
    }
    if (is_blank(manifest.clock_domain)) {
        result.add_error("clock_domain is required");
    }
    if (is_blank(manifest.latency_policy)) {
        result.add_error("latency_policy is required");
    }
    if (is_blank(manifest.sync_policy)) {
        result.add_error("sync_policy is required");
    }
    if (manifest.required_barriers.empty()) {
        result.add_error("required_barriers is required");
    }
    if (manifest.diagnostic_trace_obligations.empty()) {
        result.add_error("diagnostic_trace_obligations is required");
    }
    if (is_blank(manifest.facade_visibility)) {
        result.add_error("facade_visibility is required");
    }

    if (declares_same_window_publish(manifest) && manifest.allowed_same_window_edges.empty()) {
        result.add_error("allowed_same_window_edges is required for same-window publish claims");
    }
    if (manifest.write_commit_policy == kWriteCommitPolicyStagePublish &&
        !contains_value(manifest.required_barriers, "stage_publish")) {
        result.add_error("stage_publish manifests must declare the stage_publish barrier");
    }
    if (manifest.facade_visibility == kFacadeVisibilityAdapterProjection &&
        !manifest.adapter_projection_allowed) {
        result.add_error("adapter_projection visibility requires adapter_projection_allowed");
    }
    if (declares_event_like_outputs(manifest)) {
        if (manifest.event_families_emitted.empty()) {
            result.add_error("event-emitting manifests must declare event_families_emitted");
        }
        if (manifest.diagnostic_trace_obligations.empty()) {
            result.add_error("event-emitting manifests must declare diagnostic_trace_obligations");
        }
    }

    return result;
}

inline StageNodeManifestValidationResult
validate_stage_node_manifest_registry(const std::vector<StageNodeManifest> &registry) {
    StageNodeManifestValidationResult result{};
    std::vector<std::string> seen_ids;
    seen_ids.reserve(registry.size());

    for (const auto &manifest : registry) {
        if (contains_value(seen_ids, manifest.node_id)) {
            result.add_error("duplicate node_id: " + manifest.node_id);
            continue;
        }

        seen_ids.push_back(manifest.node_id);
        const StageNodeManifestValidationResult manifest_result =
            validate_stage_node_manifest(manifest);
        for (const auto &error : manifest_result.errors) {
            result.add_error(manifest.node_id + ": " + error);
        }
    }

    if (registry.empty()) {
        result.add_error("registry seed must not be empty");
    }

    return result;
}

inline const std::vector<StageNodeManifest> &stage_node_manifest_registry_seed() {
    static const std::vector<StageNodeManifest> registry = {
        StageNodeManifest{
            .node_id = "fire_control_launch.v1",
            .semantic_stage = {"P7 FireControlLaunch"},
            .owner_module = "src/core/engine/simulation_kernel_weapon_api.cpp",
            .input_packets = {"LaunchRequest", "TrackPacket"},
            .output_packets = {"LaunchEvent", "DiagnosticsTrace"},
            .read_state_shards = {"track", "engagement", "control", "command"},
            .write_state_shards = {"engagement"},
            .read_snapshot_policy = std::string(kReadSnapshotPolicyPostInjection),
            .write_commit_policy = std::string(kWriteCommitPolicyWindowCommit),
            .clock_domain = "event_driven_or_fire_control_cadence",
            .latency_policy = "window_commit_same_timestamp",
            .sync_policy = "host_owned",
            .allowed_same_window_edges = {},
            .required_barriers = {"input_injection", "window_commit"},
            .event_families_emitted = {"fire_control_and_launch"},
            .diagnostic_trace_obligations =
                {
                    "launch_request_id",
                    "launch_event_id",
                    "input_snapshot_version",
                    "barrier_id",
                    "world_id",
                },
            .facade_visibility = std::string(kFacadeVisibilityMaintainedSurface),
            .adapter_projection_allowed = false,
        },
        StageNodeManifest{
            .node_id = "effects_damage.v1",
            .semantic_stage =
                {
                    "P9 EffectsDamage",
                    "P9.1 NearestApproach",
                    "P9.2 FuzeEvaluation",
                    "P9.3 WarheadMechanism",
                    "P9.4 SpatialCoverage",
                    "P9.5 ComponentLoad",
                    "P9.6 ComponentDamage",
                    "P9.7 PlatformConsequence",
                },
            .owner_module = "src/core/engine/simulation_kernel_damage_debug_api.cpp",
            .input_packets = {"EffectsEvent", "MunitionLifecyclePacket"},
            .output_packets =
                {
                    "NearestApproachEvent",
                    "FuzeEvaluationEvent",
                    "WarheadMechanismEvent",
                    "SpatialCoverageEvent",
                    "ComponentLoadEvent",
                    "ComponentDamageEvent",
                    "PlatformConsequenceEvent",
                    "DamageReport",
                    "DiagnosticsTrace",
                },
            .read_state_shards = {"engagement", "physics", "damage"},
            .write_state_shards = {"damage"},
            .read_snapshot_policy = std::string(kReadSnapshotPolicyCommitted),
            .write_commit_policy = std::string(kWriteCommitPolicyWindowCommit),
            .clock_domain = "event_driven_effects_resolution",
            .latency_policy = "window_commit_same_timestamp",
            .sync_policy = "host_owned",
            .allowed_same_window_edges = {},
            .required_barriers = {"window_commit"},
            .event_families_emitted = {"lethality_chain", "effects_and_damage"},
            .diagnostic_trace_obligations =
                {
                    "chain_id",
                    "event_id",
                    "parent_event_id",
                    "lethality_stage",
                    "effects_event_id",
                    "damage_report_id",
                    "source_snapshot_version",
                    "affected_entity_ref",
                    "barrier_id",
                },
            .facade_visibility = std::string(kFacadeVisibilityInternal),
            .adapter_projection_allowed = false,
        },
        StageNodeManifest{
            .node_id = "observation_export.v1",
            .semantic_stage = {"P10 ObservationExport"},
            .owner_module = "src/runtime/facade/runtime_facade.cpp",
            .input_packets = {"LaunchEvent", "DamageReport", "PlatformConsequenceEvent",
                              "DiagnosticsTrace"},
            .output_packets = {"ObservationBatchPacket", "DiagnosticsTrace"},
            .read_state_shards = {"engagement", "damage", "observation"},
            .write_state_shards = {"observation"},
            .read_snapshot_policy = std::string(kReadSnapshotPolicyCommitted),
            .write_commit_policy = std::string(kWriteCommitPolicyExportOnly),
            .clock_domain = "window_export",
            .latency_policy = "export_after_window_commit",
            .sync_policy = "explicit_export",
            .allowed_same_window_edges = {},
            .required_barriers = {"window_commit", "export"},
            .event_families_emitted = {"observation_and_export"},
            .diagnostic_trace_obligations =
                {
                    "source_snapshot_version",
                    "export_barrier_id",
                    "observation_packet_version",
                    "launch_event_id",
                    "damage_report_id",
                },
            .facade_visibility = std::string(kFacadeVisibilityMaintainedExport),
            .adapter_projection_allowed = false,
        },
        StageNodeManifest{
            .node_id = "launch_request_adapter_projection.v1",
            .semantic_stage = {"P7 FireControlLaunch"},
            .owner_module = "src/runtime/facade/runtime_facade.cpp",
            .input_packets = {"LaunchRequest"},
            .output_packets = {"DiagnosticsTrace"},
            .read_state_shards = {"engagement"},
            .write_state_shards = {},
            .read_snapshot_policy = std::string(kReadSnapshotPolicyDiagnosticOnly),
            .write_commit_policy = std::string(kWriteCommitPolicyDiagnosticOnly),
            .clock_domain = "adapter_projection_passthrough",
            .latency_policy = "best_effort_diagnostics",
            .sync_policy = "diagnostics_only",
            .allowed_same_window_edges = {},
            .required_barriers = {"input_injection", "export"},
            .event_families_emitted = {},
            .diagnostic_trace_obligations =
                {
                    "source_id",
                    "adapter_projection_label",
                    "input_snapshot_version",
                },
            .facade_visibility = std::string(kFacadeVisibilityAdapterProjection),
            .adapter_projection_allowed = true,
        },
        StageNodeManifest{
            .node_id = "observation_trace_diagnostics.v1",
            .semantic_stage = {"P10 ObservationExport"},
            .owner_module = "src/runtime/facade/runtime_facade.cpp",
            .input_packets = {"DiagnosticsTrace"},
            .output_packets = {"DiagnosticsTrace"},
            .read_state_shards = {"observation"},
            .write_state_shards = {},
            .read_snapshot_policy = std::string(kReadSnapshotPolicyDiagnosticOnly),
            .write_commit_policy = std::string(kWriteCommitPolicyDiagnosticOnly),
            .clock_domain = "diagnostics_export_slot",
            .latency_policy = "best_effort_diagnostics",
            .sync_policy = "diagnostics_only",
            .allowed_same_window_edges = {},
            .required_barriers = {"export"},
            .event_families_emitted = {},
            .diagnostic_trace_obligations =
                {
                    "trace_id",
                    "parent_trace_id",
                    "observation_packet_version",
                },
            .facade_visibility = std::string(kFacadeVisibilityDiagnosticsOnly),
            .adapter_projection_allowed = false,
        },
    };
    return registry;
}

inline std::vector<const StageNodeManifest *> enumerate_maintained_stage_node_manifests() {
    std::vector<const StageNodeManifest *> manifests;
    for (const auto &manifest : stage_node_manifest_registry_seed()) {
        if (is_maintained_scheduler_truth(manifest)) {
            manifests.push_back(&manifest);
        }
    }
    return manifests;
}

// The default seed and its maintained three-node view stay frozen. This is an
// owner-selected extension of that same catalog, not a second manifest registry
// or an execution permit. Only a previously admitted reference profile selects
// these six native systems; clock-domain declarations remain advisory here.
inline const std::vector<StageNodeManifest> &
stage_node_manifest_registry_for_profile(composition_contracts::BuiltinExecutionProfile profile) {
    using Profile = composition_contracts::BuiltinExecutionProfile;
    if (profile == Profile::DefaultCompatibility) {
        return stage_node_manifest_registry_seed();
    }
    if (profile != Profile::MechanismReferenceV1) {
        throw std::invalid_argument("unknown stage manifest execution profile");
    }
    static const std::vector<StageNodeManifest> registry = [] {
        auto entries = stage_node_manifest_registry_seed();
        // write_state_shards describes persistent business publication. Scratch
        // flows through these typed packets and read snapshots; sampling resets
        // the entire entity-local workspace at reference_step_reset. Scratch is
        // not assigned fictitious exclusive shard writers. The shared fail-stop
        // latch is diagnostic control state, not a second business publisher.
        entries.insert(
            entries.end(),
            {
                StageNodeManifest{
                    .node_id = "reference.sample_environment.v1",
                    .semantic_stage = {"reference.sample_environment.v1"},
                    .owner_module = "src/systems/physics/reference_physics_systems.cpp",
                    .input_packets = {"Temperature.v1", "Velocity3.v1", "Position3.v1"},
                    .output_packets = {"Temperature.v1", "Velocity3.v1"},
                    .read_state_shards = {"environment", "transform", "reference.thermal.state",
                                          "reference.motion.state"},
                    .write_state_shards = {},
                    .read_snapshot_policy = std::string(kReadSnapshotPolicyCommitted),
                    .write_commit_policy = "scratch_only",
                    .clock_domain = "reference_fixed_step_seconds",
                    .latency_policy = "same_window_after_post_update_and_workspace_reset",
                    .sync_policy = "serial_native_phase_dependency",
                    .allowed_same_window_edges =
                        {"reference.sample_environment.v1->reference.thermal_flow.v1",
                         "reference.sample_environment.v1->reference.motion_force.v1"},
                    .required_barriers = {"native_fixed_step", "reference_step_reset"},
                    .event_families_emitted = {},
                    .diagnostic_trace_obligations = {"failed", "failed_entity_id", "reason"},
                    .facade_visibility = std::string(kFacadeVisibilityInternal),
                    .adapter_projection_allowed = false,
                },
                StageNodeManifest{
                    .node_id = "reference.thermal_flow.v1",
                    .semantic_stage = {"reference.thermal_flow.v1"},
                    .owner_module = "src/systems/physics/reference_physics_systems.cpp",
                    .input_packets = {"Temperature.v1"},
                    .output_packets = {"HeatFlow.v1"},
                    .read_state_shards = {"reference.thermal.state", "reference.workspace.sample"},
                    .write_state_shards = {},
                    .read_snapshot_policy = std::string(kReadSnapshotPolicySameWindow),
                    .write_commit_policy = "scratch_only",
                    .clock_domain = "reference_fixed_step_seconds",
                    .latency_policy = "same_window_after_environment_sample",
                    .sync_policy = "serial_native_phase_dependency",
                    .allowed_same_window_edges =
                        {"reference.thermal_flow.v1->reference.thermal_integrate.v1"},
                    .required_barriers = {"native_fixed_step"},
                    .event_families_emitted = {},
                    .diagnostic_trace_obligations = {"failed", "failed_entity_id", "reason"},
                    .facade_visibility = std::string(kFacadeVisibilityInternal),
                    .adapter_projection_allowed = false,
                },
                StageNodeManifest{
                    .node_id = "reference.thermal_integrate.v1",
                    .semantic_stage = {"reference.thermal_integrate.v1"},
                    .owner_module = "src/systems/physics/reference_physics_systems.cpp",
                    .input_packets = {"HeatFlow.v1", "Temperature.v1"},
                    .output_packets = {"Temperature.v1"},
                    .read_state_shards = {"reference.thermal.state",
                                          "reference.workspace.thermal_flow"},
                    .write_state_shards = {},
                    .read_snapshot_policy = std::string(kReadSnapshotPolicySameWindow),
                    .write_commit_policy = "scratch_only",
                    .clock_domain = "reference_fixed_step_seconds",
                    .latency_policy = "same_window_explicit_euler_candidate_only",
                    .sync_policy = "serial_native_phase_dependency",
                    .allowed_same_window_edges =
                        {"reference.thermal_integrate.v1->reference.publish.v1"},
                    .required_barriers = {"native_fixed_step"},
                    .event_families_emitted = {},
                    .diagnostic_trace_obligations = {"failed", "failed_entity_id", "reason"},
                    .facade_visibility = std::string(kFacadeVisibilityInternal),
                    .adapter_projection_allowed = false,
                },
                StageNodeManifest{
                    .node_id = "reference.motion_force.v1",
                    .semantic_stage = {"reference.motion_force.v1"},
                    .owner_module = "src/systems/physics/reference_physics_systems.cpp",
                    .input_packets = {"Velocity3.v1"},
                    .output_packets = {"Force3.v1"},
                    .read_state_shards = {"reference.motion.state", "reference.workspace.sample"},
                    .write_state_shards = {},
                    .read_snapshot_policy = std::string(kReadSnapshotPolicySameWindow),
                    .write_commit_policy = "scratch_only",
                    .clock_domain = "reference_fixed_step_seconds",
                    .latency_policy = "same_window_after_environment_sample",
                    .sync_policy = "serial_native_phase_dependency",
                    .allowed_same_window_edges =
                        {"reference.motion_force.v1->reference.motion_integrate.v1"},
                    .required_barriers = {"native_fixed_step"},
                    .event_families_emitted = {},
                    .diagnostic_trace_obligations = {"failed", "failed_entity_id", "reason"},
                    .facade_visibility = std::string(kFacadeVisibilityInternal),
                    .adapter_projection_allowed = false,
                },
                StageNodeManifest{
                    .node_id = "reference.motion_integrate.v1",
                    .semantic_stage = {"reference.motion_integrate.v1"},
                    .owner_module = "src/systems/physics/reference_physics_systems.cpp",
                    .input_packets = {"Force3.v1", "Position3.v1", "Velocity3.v1"},
                    .output_packets = {"Position3.v1", "Velocity3.v1"},
                    .read_state_shards = {"reference.motion.state",
                                          "reference.workspace.motion_force"},
                    .write_state_shards = {},
                    .read_snapshot_policy = std::string(kReadSnapshotPolicySameWindow),
                    .write_commit_policy = "scratch_only",
                    .clock_domain = "reference_fixed_step_seconds",
                    .latency_policy = "same_window_semi_implicit_euler_candidate_only",
                    .sync_policy = "serial_native_phase_dependency",
                    .allowed_same_window_edges =
                        {"reference.motion_integrate.v1->reference.publish.v1"},
                    .required_barriers = {"native_fixed_step"},
                    .event_families_emitted = {},
                    .diagnostic_trace_obligations = {"failed", "failed_entity_id", "reason"},
                    .facade_visibility = std::string(kFacadeVisibilityInternal),
                    .adapter_projection_allowed = false,
                },
                StageNodeManifest{
                    .node_id = "reference.publish.v1",
                    .semantic_stage = {"reference.publish.v1"},
                    .owner_module = "src/systems/physics/reference_physics_systems.cpp",
                    .input_packets = {"Temperature.v1", "Position3.v1", "Velocity3.v1"},
                    .output_packets = {"Temperature.v1", "Position3.v1", "Velocity3.v1"},
                    .read_state_shards = {"reference.thermal.state", "reference.motion.state",
                                          "reference.workspace.thermal_candidate",
                                          "reference.workspace.motion_candidate"},
                    .write_state_shards = {"reference.thermal.state", "reference.motion.state",
                                           "transform", "velocity"},
                    .read_snapshot_policy = std::string(kReadSnapshotPolicySameWindow),
                    .write_commit_policy = std::string(kWriteCommitPolicyStagePublish),
                    .clock_domain = "reference_fixed_step_seconds",
                    .latency_policy = "same_window_after_all_reference_candidates_validate",
                    .sync_policy = "serial_native_phase_dependency",
                    .allowed_same_window_edges =
                        {"reference.thermal_integrate.v1->reference.publish.v1",
                         "reference.motion_integrate.v1->reference.publish.v1"},
                    .required_barriers = {"native_fixed_step", "all_reference_candidates_validated",
                                          "stage_publish"},
                    .event_families_emitted = {},
                    .diagnostic_trace_obligations = {"failed", "failed_entity_id", "reason",
                                                     "publication_index"},
                    .facade_visibility = std::string(kFacadeVisibilityInternal),
                    .adapter_projection_allowed = false,
                },
            });
        return entries;
    }();
    return registry;
}

inline std::vector<const StageNodeManifest *>
enumerate_maintained_stage_node_manifests(composition_contracts::BuiltinExecutionProfile profile) {
    std::vector<const StageNodeManifest *> manifests;
    for (const auto &manifest : stage_node_manifest_registry_for_profile(profile)) {
        if (is_maintained_scheduler_truth(manifest)) {
            manifests.push_back(&manifest);
        }
    }
    return manifests;
}

// The P10 producer binds both readouts to the same committed window. A
// diagnostic adapter with matching DTO names is not an equivalent producer.
inline bool supports_exact_observation_export(const StageNodeManifest &node) {
    return node.node_id == "observation_export.v1" && node.clock_domain == "window_export" &&
           !node.adapter_projection_allowed && node.allowed_same_window_edges.empty() &&
           validate_stage_node_manifest(node).valid && is_maintained_scheduler_truth(node) &&
           contains_value(node.semantic_stage, "P10 ObservationExport") &&
           node.facade_visibility == kFacadeVisibilityMaintainedExport &&
           node.read_snapshot_policy == kReadSnapshotPolicyCommitted &&
           node.write_commit_policy == kWriteCommitPolicyExportOnly &&
           node.latency_policy == "export_after_window_commit" &&
           node.sync_policy == "explicit_export" &&
           contains_value(node.required_barriers, "window_commit") &&
           contains_value(node.required_barriers, "export") &&
           contains_value(node.output_packets, "ObservationBatchPacket") &&
           contains_value(node.output_packets, "DiagnosticsTrace") &&
           contains_value(node.diagnostic_trace_obligations, "source_snapshot_version") &&
           contains_value(node.diagnostic_trace_obligations, "observation_packet_version") &&
           contains_value(node.diagnostic_trace_obligations, "export_barrier_id");
}

inline const StageNodeManifest *
find_stage_node_manifest(std::string_view node_id,
                         composition_contracts::BuiltinExecutionProfile profile) {
    const auto &registry = stage_node_manifest_registry_for_profile(profile);
    const auto it = std::find_if(
        registry.begin(), registry.end(),
        [node_id](const StageNodeManifest &manifest) { return manifest.node_id == node_id; });
    return it == registry.end() ? nullptr : &(*it);
}

inline const StageNodeManifest *find_stage_node_manifest(std::string_view node_id) {
    const auto &registry = stage_node_manifest_registry_seed();
    const auto it = std::find_if(
        registry.begin(), registry.end(),
        [node_id](const StageNodeManifest &manifest) { return manifest.node_id == node_id; });
    if (it == registry.end()) {
        return nullptr;
    }
    return &(*it);
}

// The three strict-window v1 contracts are frozen across the maintained
// profiles. The seed constrains compatibility; only the selected catalog can
// supply a writer. A second final writer cannot be hidden by a different id.
inline const StageNodeManifest *
selected_window_writer(const std::vector<StageNodeManifest> &catalog, std::string_view node_id) {
    const auto *contract = find_stage_node_manifest(node_id);
    if (!contract || !is_selected_slice_strict_clock_domain_node(*contract)) {
        return nullptr;
    }
    const StageNodeManifest *selected = nullptr;
    for (const auto &node : catalog) {
        if (node.node_id == node_id) {
            if (selected || node != *contract) {
                return nullptr;
            }
            selected = &node;
        } else if (is_maintained_scheduler_truth(node)) {
            for (const auto &shard : contract->write_state_shards) {
                if (contains_value(node.write_state_shards, shard)) {
                    return nullptr;
                }
            }
        }
    }
    return selected;
}

inline std::optional<StageNodeManifestValidationResult>
validate_stage_node_manifest_registry_seed() {
    const StageNodeManifestValidationResult result =
        validate_stage_node_manifest_registry(stage_node_manifest_registry_seed());
    if (result.valid) {
        return std::nullopt;
    }
    return result;
}

} // namespace runtime::scheduler
