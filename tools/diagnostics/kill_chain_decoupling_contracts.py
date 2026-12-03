"""Shared kill-chain schema identifiers, field contracts, and experiment defaults."""

from __future__ import annotations

from pathlib import Path

from python.runtime_bootstrap import repo_root, resolve_repo_path

REPO_ROOT = Path(repo_root())

SCHEMA_VERSION = "a2.kill_chain_decoupling_probe.v1"
FACADE_SCHEMA_VERSION = "a2.kill_chain_decoupled_facade.v1"
RUNTIME_FACADE_SCHEMA_VERSION = "a2.kill_chain_runtime_facade.v1"
RUNTIME_PROJECTION_PROFILE_SCHEMA_VERSION = (
  "a2.kill_chain_runtime_projection_profile.v1"
)
CALIBRATION_ADMISSION_SCHEMA_VERSION = "a2.kill_chain_calibration_admission.v1"
CALIBRATION_PLAN_SCHEMA_VERSION = "a2.kill_chain_single_layer_calibration_plan.v1"
CALIBRATION_DELTA_GUARD_SCHEMA_VERSION = "a2.kill_chain_calibration_delta_guard.v1"
CALIBRATION_EVIDENCE_PREFLIGHT_SCHEMA_VERSION = "a2.kill_chain_calibration_evidence_preflight.v1"
COMPLETION_AUDIT_SCHEMA_VERSION = "a2.kill_chain_completion_audit.v1"
CALIBRATION_EVIDENCE_TEMPLATE_SCHEMA_VERSION = "a2.kill_chain_calibration_evidence_template.v1"
CALIBRATION_EVIDENCE_TEMPLATE_CHECK_SCHEMA_VERSION = "a2.kill_chain_calibration_evidence_template_check.v1"
CALIBRATION_EVIDENCE_CONTRACT_SURFACE_SCHEMA_VERSION = "a2.kill_chain_calibration_evidence_contract_surface.v1"
CALIBRATION_SUPPLEMENTAL_EVIDENCE_CONTRACT_SCHEMA_VERSION = "a2.kill_chain_calibration_supplemental_evidence_contract.v1"
CALIBRATION_SUPPLEMENTAL_EVIDENCE_CONTRACT_CHECK_SCHEMA_VERSION = "a2.kill_chain_calibration_supplemental_evidence_contract_check.v1"
SUPPLEMENTAL_EVIDENCE_RECORD_SCHEMA_VERSION = "a2.kill_chain_supplemental_authority_evidence.v1"
MLF10_CALIBRATION_ADMISSION_REPORT_SCHEMA_VERSION = "mlf10.calibration_admission_report.v1"
DEFAULT_DATABASE_PATH = Path(resolve_repo_path("examples", "config", "database"))
DEFAULT_EXTERNAL_EVIDENCE_REPORT_PATH = (
  REPO_ROOT
  / "docs/systems/effects/reviews/a2_high_fidelity_damage_model_20260602/missile_lethality_evidence_20260619/"
  "missile_lethality_calibration_gates/mlf10_calibration_admission_report_20260619.json"
)
DEFAULT_GUIDANCE_CASES = (
  {"case_id": "aim120_16km_left_20deg", "range_m": 16000.0, "bearing_deg": -20.0},
  {"case_id": "aim120_16km_right_20deg", "range_m": 16000.0, "bearing_deg": 20.0},
  {"case_id": "aim120_8km_left_30deg", "range_m": 8000.0, "bearing_deg": -30.0},
  {"case_id": "aim120_8km_right_30deg", "range_m": 8000.0, "bearing_deg": 30.0},
)
GUIDANCE_TUNING_OVERRIDE_FIELDS = frozenset(
  {
    "apn_target_accel_gain",
    "autopilot_damping",
    "autopilot_order",
    "autopilot_tau_s",
    "bearing_filter_tau_s",
    "capture_guidance_mode",
    "elevation_filter_tau_s",
    "guidance_update_period_s",
    "max_accel_response_g_per_s",
    "max_lateral_g",
    "nav_gain",
    "pn_los_rate_source",
    "range_filter_tau_s",
    "target_kinematics_estimator",
    "target_tracker_alpha",
    "target_tracker_beta",
    "target_tracker_gamma",
    "track_break_time_s",
  }
)
GUIDANCE_MECHANISM_PROFILE_DEFAULTS = {
  "capture_mode": 1,
  "capture_base_range_mode": 0,
  "capture_terminal_weight_mode": 0,
  "capture_lead_blend_mode": 0,
  "pn_mode": 0,
  "lead_mode": 2,
  "kinematics_source": 0,
  "apn_mode": 1,
}
GUIDANCE_MECHANISM_PROFILE_RANGES = {
  "capture_mode": (0, 1),
  "capture_base_range_mode": (0, 1),
  "capture_terminal_weight_mode": (0, 2),
  "capture_lead_blend_mode": (0, 2),
  "pn_mode": (0, 3),
  "lead_mode": (0, 2),
  "kinematics_source": (0, 1),
  "apn_mode": (0, 1),
}
DEFAULT_PROXIMITY_DISTANCES_M = (0.5, 2.0, 4.0, 8.0, 10.96, 12.0, 15.0)
WARHEAD_SPATIAL_PROJECTION_DEFAULTS = {
  "blast": (0.55, 1.0, 20.0),
  "fragmentation": (0.45, 1.0, 18.0),
  "blast_fragmentation": (0.45, 1.0, 18.0),
  "continuous_rod": (0.32, 1.0, 11.0),
  "hit_to_kill": (0.24, 1.0, 6.0),
}
DEFAULT_WARHEAD_SPATIAL_PROJECTION = (0.35, 1.0, 12.0)
LOAD_ONLY_COMPONENT_FIELDS = (
  "direct_hit",
  "distance_m",
  "fragment_energy_j",
  "fragment_density_per_m2",
  "penetration_margin",
  "blast_overpressure_kpa",
  "blast_impulse_kpa_ms",
  "blast_scaled_distance_m_kg13",
  "rod_cut_margin",
  "surface_incidence_cos",
)
RESPONSE_COMPONENT_FIELDS = (
  "component_threshold_scale",
  "component_failure_probability",
  "component_failure_sample",
  "component_failure_primary_mode",
  "component_failure_primary_mode_severity",
  "component_integrity_before",
  "component_integrity_after",
)
AGGREGATE_COUPLED_COMPONENT_LOAD_FIELDS = ("effect_scale",)
CALIBRATION_STAGE_IDS = (
  "approach",
  "fuze_decision",
  "warhead_load_field",
  "component_response",
  "consequence_projection",
)
CALIBRATION_LAYER_SPECS = (
  (
    "fuze_data",
    "fuze_decision",
    "reliability, detection window, delay, detonation probability",
    "fuze profile evidence with no warhead-load or response-curve edits",
    ("deterministic_fuze_authority",),
  ),
  (
    "warhead_data",
    "warhead_load_field",
    "projection radius, fragment mass/count/velocity, blast decay, pattern",
    "warhead evidence with no fuze reliability or component-threshold edits",
    ("effect_scale_authority",),
  ),
  (
    "target_response_data",
    "component_response",
    "component thresholds, armor/exposure, redundancy, failure-mode probability",
    "target response evidence after response owner rows are clean",
    ("component_failure_probability_authority",),
  ),
  (
    "consequence_data",
    "consequence_projection",
    "component-failure to platform loss/reward mapping",
    "consequence mapping evidence with fixed upstream component responses",
    ("pk_authority",),
  ),
)
EVIDENCE_UNBLOCK_ACTIONS = {
  "blocking_residuals_open": "close listed residuals and attach reviewer-visible closeout evidence",
  "component_fragility_provenance_missing": "provide component fragility provenance for the requested response authority",
  "independent_review_not_passed": "complete independent review with pass decision",
  "independent_reviewer_ref_missing": "attach independent reviewer reference",
  "population_sample_count_invalid": "provide a valid release-grade population/sample count",
  "rights_not_release_grade_admitted": "attach release-grade rights and allowed-output signoff",
  "source_gate_not_passed": "pass the source eligibility gate",
  "uncertainty_coverage_missing": "provide uncertainty coverage for the claimed scope",
  "uncertainty_method_missing": "provide uncertainty method and assumptions",
  "uncertainty_residuals_open": "close uncertainty residuals",
  "validation_not_passed": "complete validation package for the claimed authority field",
}
MLF10_V1_ELIGIBLE_AUTHORITY_FIELDS = {
  "component_failure_probability_authority",
  "effect_scale_authority",
}
SUPPLEMENTAL_CONTRACT_AUTHORITY_FIELDS = {
  "deterministic_fuze_authority",
  "pk_authority",
}
MANDATORY_EVIDENCE_NON_CLAIMS = (
  "real_world_pk",
  "deterministic_fuze_reliability",
  "reward_authority",
  "entity_deletion_authority",
  "out_of_scope_weapon_truth",
  "out_of_scope_target_truth",
)
MLF10_EVIDENCE_REQUIRED_FIELDS = (
  "schema_version",
  "evidence_id",
  "evidence_class",
  "source_kind",
  "source_ref",
  "provenance",
  "rights_status",
  "source_gate_status",
  "validation_status",
  "scope",
  "population",
  "uncertainty",
  "independent_review",
  "authority_requests",
  "non_claims",
  "residuals",
)
MLF10_SCOPE_FIELDS = (
  "target_type",
  "weapon_family",
  "mechanism_family",
  "aspect_bucket",
  "closure_bucket",
  "miss_distance_bucket",
)
MLF10_POPULATION_FIELDS = (
  "identity",
  "denominator_name",
  "sample_count",
  "filters",
  "independence_assumption",
)
SUPPLEMENTAL_EVIDENCE_REQUIRED_FIELDS = (
  "schema_version",
  "evidence_id",
  "layer_id",
  "owner_stage",
  "authority_field",
  "authority_scope",
  "source_kind",
  "source_ref",
  "provenance",
  "rights_status",
  "source_gate_status",
  "validation_status",
  "scope",
  "population",
  "uncertainty",
  "independent_review",
  "stage_delta_requirements",
  "non_claims",
  "residuals",
)
