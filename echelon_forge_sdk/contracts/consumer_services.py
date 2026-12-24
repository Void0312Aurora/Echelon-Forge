"""Concern-specific design boundaries for public Consumer SDK services.

The capability catalogue owns availability. These protocols describe the
intended separation of concerns, not a registry, negotiated offer, stable
schema, owner adapter or invocation API. Held endpoints deliberately have
no callable signature until their EF owners define and qualify the actual
request/result, admission and lifecycle contracts. Do not implement placeholder
endpoints or infer access from an annotation or structural type match.

The selected detached identity reader is the sole concrete read shape here;
it reuses the owner-qualified artifact result and is not a general replay
service. No service boundary mints authority or exposes private runtime objects.
"""

from __future__ import annotations

from pathlib import Path
from typing import Literal, NoReturn, Protocol, final

from echelon_forge_sdk.contracts.consumer_capabilities import ConsumerCapabilityFamily
from echelon_forge_sdk.contracts.runtime_identity_projection import VerifiedRuntimeIdentityArtifact

__all__ = [
    "HeldServiceEndpoint",
    "WorldAuthoringBoundary",
    "WorldEntityAccessBoundary",
    "EnvironmentBoundary",
    "DynamicsTimeBoundary",
    "InformationViewsBoundary",
    "AgencyPolicyTaskingBoundary",
    "ResourcesContentBoundary",
    "SnapshotEventsStreamingBoundary",
    "StateTransferBoundary",
    "ReplayOfflineBoundary",
    "ExperimentResearchBoundary",
    "BatchLearningBoundary",
    "DiagnosticsEvidenceBoundary",
    "AdministrationSecurityBoundary",
    "ExtensibilityToolingBoundary",
    "DetachedIdentityReader",
]


@final
class HeldServiceEndpoint:
    """A type marker, not a value, operation, empty result or availability status."""

    def __new__(cls) -> NoReturn:
        raise TypeError("held service endpoint has no qualified invocation contract")


class WorldAuthoringBoundary(Protocol):
    """EF-owned definition and source/product admission, distinct from live worlds."""

    family: Literal[ConsumerCapabilityFamily.WORLD_AUTHORING]
    discover_definitions_templates_catalogs: HeldServiceEndpoint
    define_import_validate_resolve: HeldServiceEndpoint
    generate_plan_compile: HeldServiceEndpoint
    inspect_products_dependencies_provenance_diagnostics: HeldServiceEndpoint
    configure_materialize_admitted_instance: HeldServiceEndpoint


class WorldEntityAccessBoundary(Protocol):
    """Admitted typed world projections, not raw ECS access or truth by default."""

    family: Literal[ConsumerCapabilityFamily.WORLD_ENTITY_ACCESS]
    enumerate_resolve_scoped_identities: HeldServiceEndpoint
    query_spatial_regions_and_pages: HeldServiceEndpoint
    query_components_representations_correspondence: HeldServiceEndpoint
    read_coherent_snapshot_revision: HeldServiceEndpoint
    describe_units_frames_datum_valid_time: HeldServiceEndpoint
    read_lifecycle_tombstones: HeldServiceEndpoint


class EnvironmentBoundary(Protocol):
    """Provider-owned environment facts with explicit coverage and availability."""

    family: Literal[ConsumerCapabilityFamily.ENVIRONMENT]
    discover_layers_and_supported_representations: HeldServiceEndpoint
    query_terrain_map_geometry: HeldServiceEndpoint
    query_water_coastline: HeldServiceEndpoint
    query_weather_sea_state: HeldServiceEndpoint
    query_illumination_visibility: HeldServiceEndpoint
    query_other_owner_environment_layers: HeldServiceEndpoint
    sample_point_bulk_region_time: HeldServiceEndpoint
    select_tiles_resolution_static_dynamic_data: HeldServiceEndpoint
    inspect_source_quality_coverage_availability: HeldServiceEndpoint


class DynamicsTimeBoundary(Protocol):
    """Single owner-controlled clock, cadence and commit; no SDK scheduler."""

    family: Literal[ConsumerCapabilityFamily.DYNAMICS_TIME]
    acquire_release_time_control: HeldServiceEndpoint
    advance_step_run_window: HeldServiceEndpoint
    schedule_execution: HeldServiceEndpoint
    pause_resume_stop_select_rate: HeldServiceEndpoint
    inspect_clock_step_cadence_barrier: HeldServiceEndpoint
    inspect_admitted_scope_commit_outcome: HeldServiceEndpoint


class InformationViewsBoundary(Protocol):
    """Information visibility is distinct from world truth and diagnostic access."""

    family: Literal[ConsumerCapabilityFamily.INFORMATION_VIEWS]
    discover_role_scoped_view_contracts: HeldServiceEndpoint
    read_observation: HeldServiceEndpoint
    read_organization_information: HeldServiceEndpoint
    read_admitted_truth: HeldServiceEndpoint
    read_spectator_presentation: HeldServiceEndpoint
    read_admitted_diagnostics: HeldServiceEndpoint
    inspect_field_provenance_validity_visibility: HeldServiceEndpoint


class AgencyPolicyTaskingBoundary(Protocol):
    """Owner-approved roles, policy binding and decision/interaction lifecycle."""

    family: Literal[ConsumerCapabilityFamily.AGENCY_POLICY_TASKING]
    discover_agents_roles_relationships: HeldServiceEndpoint
    describe_typed_observation_action_contracts: HeldServiceEndpoint
    admit_bind_select_policy_resource: HeldServiceEndpoint
    attach_external_policy_or_human_participant: HeldServiceEndpoint
    manage_participant_lifecycle: HeldServiceEndpoint
    read_admitted_observation_decision_context: HeldServiceEndpoint
    submit_typed_decision_proposal: HeldServiceEndpoint
    submit_intent_task_command: HeldServiceEndpoint
    exchange_admitted_messages: HeldServiceEndpoint
    inspect_owner_authorization_cadence_hold_outcome: HeldServiceEndpoint


class ResourcesContentBoundary(Protocol):
    """UAA owner selection/acquisition and admission, not consumer asset authority."""

    family: Literal[ConsumerCapabilityFamily.RESOURCES_CONTENT]
    discover_logical_resources: HeldServiceEndpoint
    resolve_exact_owner_version_pin_variant: HeldServiceEndpoint
    inspect_metadata_dependencies_provenance: HeldServiceEndpoint
    evaluate_rights_access_and_admission: HeldServiceEndpoint
    acquire_verify_immutable_bytes: HeldServiceEndpoint
    transfer_bulk_chunks: HeldServiceEndpoint
    manage_bounded_scoped_cache: HeldServiceEndpoint
    request_owner_author_compile_publish: HeldServiceEndpoint


class SnapshotEventsStreamingBoundary(Protocol):
    """Owner publication and independent streams, not one universal lossless bus."""

    family: Literal[ConsumerCapabilityFamily.SNAPSHOT_EVENTS_STREAMING]
    read_coherent_snapshot_with_source_cursor: HeldServiceEndpoint
    subscribe_lifecycle_and_events: HeldServiceEndpoint
    subscribe_state_deltas_and_tombstones: HeldServiceEndpoint
    subscribe_observations: HeldServiceEndpoint
    subscribe_telemetry: HeldServiceEndpoint
    subscribe_diagnostics_and_operation_results: HeldServiceEndpoint
    select_scope_filters_delivery_and_retention: HeldServiceEndpoint
    inspect_epochs_cursors_and_base_revisions: HeldServiceEndpoint
    resume_reconnect_or_resynchronize: HeldServiceEndpoint
    manage_backpressure_overflow_gap_and_cancel: HeldServiceEndpoint


class StateTransferBoundary(Protocol):
    """Executable state closure and lifecycle, distinct from a read-only snapshot."""

    family: Literal[ConsumerCapabilityFamily.STATE_TRANSFER]
    checkpoint_save: HeldServiceEndpoint
    validate_state_rng_clock_pending_work_closure: HeldServiceEndpoint
    validate_composition_resource_policy_closure: HeldServiceEndpoint
    inspect_compatibility_portability: HeldServiceEndpoint
    restore: HeldServiceEndpoint
    fork_branch: HeldServiceEndpoint
    inspect_generation_identity_remap_continuity: HeldServiceEndpoint
    inspect_transfer_receipt_failure_recovery: HeldServiceEndpoint


class ReplayOfflineBoundary(Protocol):
    """Historical read versus independently admitted executable replay/branch."""

    family: Literal[ConsumerCapabilityFamily.REPLAY_OFFLINE]
    discover_select_recorded_sources: HeldServiceEndpoint
    verify_recorded_manifest_resources_and_bytes: HeldServiceEndpoint
    read_recorded_snapshots_events_provenance: HeldServiceEndpoint
    seek_time_align_compare: HeldServiceEndpoint
    inspect_gaps_source_switch_and_view_invalidation: HeldServiceEndpoint
    request_qualified_replay: HeldServiceEndpoint
    request_admitted_branch: HeldServiceEndpoint


class ExperimentResearchBoundary(Protocol):
    """Experiment-owned definitions, resolved inputs, runs and actual evidence."""

    family: Literal[ConsumerCapabilityFamily.EXPERIMENT_RESEARCH]
    discover_definitions_protocols: HeldServiceEndpoint
    resolve_input_lock_configs_seeds: HeldServiceEndpoint
    submit_runs_and_jobs: HeldServiceEndpoint
    track_cancel_recover_run: HeldServiceEndpoint
    repeat_compare_reproduce: HeldServiceEndpoint
    request_admitted_counterfactual_branches: HeldServiceEndpoint
    acquire_metrics_traces_artifacts: HeldServiceEndpoint
    verify_run_receipt_and_provenance_bindings: HeldServiceEndpoint


class BatchLearningBoundary(Protocol):
    """Expected member scope, independent fault domains and owned bulk layouts."""

    family: Literal[ConsumerCapabilityFamily.BATCH_LEARNING]
    query_command_observe_batch: HeldServiceEndpoint
    select_expected_vectorized_world_member_scope: HeldServiceEndpoint
    inspect_order_masks_alignment_units_frames_time: HeldServiceEndpoint
    inspect_per_member_and_aggregate_outcomes: HeldServiceEndpoint
    acquire_typed_bulk_arrays_and_buffers: HeldServiceEndpoint
    negotiate_host_device_views_lifetime_ownership: HeldServiceEndpoint
    select_throughput_controls_and_learning_adapters: HeldServiceEndpoint


class DiagnosticsEvidenceBoundary(Protocol):
    """Scoped diagnostics and execution evidence; no fabricated receipt/status."""

    family: Literal[ConsumerCapabilityFamily.DIAGNOSTICS_EVIDENCE]
    inspect_structured_errors_scoped_faults: HeldServiceEndpoint
    acquire_admitted_logs_traces: HeldServiceEndpoint
    inspect_build_plan_config_identity_provenance: HeldServiceEndpoint
    inspect_authoritative_operation_status: HeldServiceEndpoint
    acquire_admitted_artifacts_receipts: HeldServiceEndpoint
    distinguish_ordinary_admin_evidence_access: HeldServiceEndpoint


class AdministrationSecurityBoundary(Protocol):
    """Deployment-specific authorization, isolation and administration concerns."""

    family: Literal[ConsumerCapabilityFamily.ADMINISTRATION_SECURITY]
    authenticate_principal: HeldServiceEndpoint
    authorize_scope_bind_capability: HeldServiceEndpoint
    manage_revocation_and_cancellation: HeldServiceEndpoint
    inspect_admitted_audit: HeldServiceEndpoint
    govern_quotas_and_isolation: HeldServiceEndpoint
    inspect_health_manage_service_lifecycle: HeldServiceEndpoint


class ExtensibilityToolingBoundary(Protocol):
    """Reviewed extension and developer tooling, separate from provider SPI."""

    family: Literal[ConsumerCapabilityFamily.EXTENSIBILITY_TOOLING]
    describe_approved_versioned_extensions: HeldServiceEndpoint
    discover_register_admitted_extensions: HeldServiceEndpoint
    inspect_public_schemas_generate_bindings: HeldServiceEndpoint
    use_diagnostic_conformance_developer_tools: HeldServiceEndpoint
    discover_maintained_integration_examples: HeldServiceEndpoint


class DetachedIdentityReader(Protocol):
    """A reader already selected for the existing exact detached identity profile.

    The actual client negotiates the profile and requires an independent pin;
    this protocol does not establish either fact. It cannot be substituted for
    the held replay/manifest/stream or live-world interfaces above.
    """

    def read(self, artifact_dir: Path) -> VerifiedRuntimeIdentityArtifact: ...
