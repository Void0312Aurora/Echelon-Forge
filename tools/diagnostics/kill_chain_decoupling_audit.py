"""Calibration evidence admission and historical completion report projections.

These functions consume report dictionaries; they do not run physical experiments.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

from tools.diagnostics.kill_chain_decoupling_contracts import (
  CALIBRATION_ADMISSION_SCHEMA_VERSION,
  CALIBRATION_DELTA_GUARD_SCHEMA_VERSION,
  CALIBRATION_EVIDENCE_CONTRACT_SURFACE_SCHEMA_VERSION,
  CALIBRATION_EVIDENCE_PREFLIGHT_SCHEMA_VERSION,
  CALIBRATION_EVIDENCE_TEMPLATE_CHECK_SCHEMA_VERSION,
  CALIBRATION_EVIDENCE_TEMPLATE_SCHEMA_VERSION,
  CALIBRATION_LAYER_SPECS,
  CALIBRATION_PLAN_SCHEMA_VERSION,
  CALIBRATION_STAGE_IDS,
  CALIBRATION_SUPPLEMENTAL_EVIDENCE_CONTRACT_CHECK_SCHEMA_VERSION,
  CALIBRATION_SUPPLEMENTAL_EVIDENCE_CONTRACT_SCHEMA_VERSION,
  COMPLETION_AUDIT_SCHEMA_VERSION,
  DEFAULT_EXTERNAL_EVIDENCE_REPORT_PATH,
  EVIDENCE_UNBLOCK_ACTIONS,
  MANDATORY_EVIDENCE_NON_CLAIMS,
  MLF10_CALIBRATION_ADMISSION_REPORT_SCHEMA_VERSION,
  MLF10_EVIDENCE_REQUIRED_FIELDS,
  MLF10_POPULATION_FIELDS,
  MLF10_SCOPE_FIELDS,
  MLF10_V1_ELIGIBLE_AUTHORITY_FIELDS,
  REPO_ROOT,
  RUNTIME_FACADE_SCHEMA_VERSION,
  SUPPLEMENTAL_CONTRACT_AUTHORITY_FIELDS,
  SUPPLEMENTAL_EVIDENCE_RECORD_SCHEMA_VERSION,
  SUPPLEMENTAL_EVIDENCE_REQUIRED_FIELDS,
)

def _stage_report_has_required_stages(case: dict[str, Any]) -> bool:
  stages = {
    str(row.get("abstraction_stage", "") or "")
    for row in list(case.get("stage_abstractions", []) or [])
  }
  return {
    "approach",
    "fuze_decision",
    "warhead_load_field",
    "component_response",
    "consequence_projection",
  }.issubset(stages)

def _case_has_no_legacy_fuze_damage_multiplier_surface(case: dict[str, Any]) -> bool:
  effect = dict(case.get("effect", {}) or {})
  runtime_facade = dict(case.get("runtime_facade", {}) or {})
  serialized = json.dumps(
    {
      "effect": effect,
      "runtime_facade": runtime_facade,
    },
    sort_keys=True,
  )
  legacy_tokens = (
    "fuze_quality_damage_multiplier",
    "warhead_damage_scalar_before_fuze_quality",
    "warhead_damage_scalar_after_fuze_quality",
  )
  return not any(token in serialized for token in legacy_tokens)

def _display_repo_path(path: Path) -> str:
  try:
    return str(path.resolve().relative_to(REPO_ROOT))
  except Exception:
    return str(path)

def _external_calibration_evidence_status(
  report_path: Path | str | None,
) -> dict[str, Any]:
  if report_path is None or not str(report_path).strip():
    return {
      "source_ref": "",
      "report_available": False,
      "report_schema_version": "",
      "record_count": 0,
      "decision_counts": {},
      "admitted_record_count": 0,
      "admitted_authority_fields": [],
      "missing_authority_fields": [],
      "layer_gap_summary": [],
      "evidence_unblock_queue": [],
      "external_calibration_evidence_present": False,
      "blocked_by": ["external_calibration_evidence_report_not_configured"],
    }

  path = Path(report_path)
  if not path.is_absolute():
    path = REPO_ROOT / path
  source_ref = _display_repo_path(path)
  if not path.exists():
    return {
      "source_ref": source_ref,
      "report_available": False,
      "report_schema_version": "",
      "record_count": 0,
      "decision_counts": {},
      "admitted_record_count": 0,
      "admitted_authority_fields": [],
      "missing_authority_fields": [],
      "layer_gap_summary": [],
      "evidence_unblock_queue": [],
      "external_calibration_evidence_present": False,
      "blocked_by": ["external_calibration_evidence_report_missing"],
    }

  try:
    payload = json.loads(path.read_text(encoding="utf-8"))
  except Exception as exc:
    return {
      "source_ref": source_ref,
      "report_available": True,
      "report_schema_version": "",
      "record_count": 0,
      "decision_counts": {},
      "admitted_record_count": 0,
      "admitted_authority_fields": [],
      "missing_authority_fields": [],
      "layer_gap_summary": [],
      "evidence_unblock_queue": [],
      "external_calibration_evidence_present": False,
      "blocked_by": [f"external_calibration_evidence_report_unreadable:{type(exc).__name__}"],
    }
  if not isinstance(payload, dict):
    return {
      "source_ref": source_ref,
      "report_available": True,
      "report_schema_version": "",
      "record_count": 0,
      "decision_counts": {},
      "admitted_record_count": 0,
      "admitted_authority_fields": [],
      "missing_authority_fields": [],
      "layer_gap_summary": [],
      "evidence_unblock_queue": [],
      "external_calibration_evidence_present": False,
      "blocked_by": ["external_calibration_evidence_report_not_object"],
    }

  decision_counts = dict(payload.get("decision_counts", {}) or {})
  authority_boundary = dict(payload.get("authority_boundary", {}) or {})
  decisions = [
    dict(row)
    for row in list(payload.get("decisions", []) or [])
    if isinstance(row, dict)
  ]
  engineering_proxy_records = [
    row for row in decisions
    if str(row.get("classification", "") or "") in {
      "engineering_proxy",
      "retained_non_authoritative",
    }
    and str(row.get("gate_status", "") or "") in {"not_requested", "passed", ""}
  ]
  engineering_proxy_layer_ids = [
    layer_id for layer_id, _owner_stage, _scope, _evidence, _authorities in CALIBRATION_LAYER_SPECS
  ] if engineering_proxy_records else []
  admitted_from_counts = int(decision_counts.get("admitted", 0) or 0)
  admitted_from_boundary = int(
    authority_boundary.get("admitted_record_count", admitted_from_counts) or 0
  )
  admitted_count = max(admitted_from_counts, admitted_from_boundary)
  admitted_authority_fields = sorted(
    {
      str(row.get("authority_field", "") or "")
      for row in list(payload.get("admitted_authorities", []) or [])
      if isinstance(row, dict) and str(row.get("authority_field", "") or "")
    }
  )
  blockers: list[str] = []
  real_world_authority_blockers: list[str] = []
  schema = str(payload.get("schema_version", "") or "")
  if schema != MLF10_CALIBRATION_ADMISSION_REPORT_SCHEMA_VERSION:
    blockers.append("external_calibration_evidence_report_schema_invalid")
    real_world_authority_blockers.append("external_calibration_evidence_report_schema_invalid")
  if admitted_count <= 0:
    real_world_authority_blockers.append("no_admitted_external_calibration_evidence")
  if admitted_count > 0 and not admitted_authority_fields:
    blockers.append("admitted_external_evidence_without_authority_fields")
    real_world_authority_blockers.append("admitted_external_evidence_without_authority_fields")
  if engineering_proxy_records:
    blockers = [
      blocker for blocker in blockers
      if blocker != "no_admitted_external_calibration_evidence"
    ]
  layer_gap_summary = _external_evidence_layer_gap_summary(
    payload,
    admitted_authority_fields=set(admitted_authority_fields),
  )
  missing_authority_fields = sorted(
    {
      field
      for row in layer_gap_summary
      for field in list(row.get("missing_authority_fields", []) or [])
    }
  )

  return {
    "source_ref": source_ref,
    "report_available": True,
    "report_schema_version": schema,
    "source_manifest_ref": str(payload.get("source_manifest_ref", "") or ""),
    "record_count": int(payload.get("record_count", 0) or 0),
    "decision_counts": decision_counts,
    "admitted_record_count": admitted_count,
    "admitted_authority_fields": admitted_authority_fields,
    "missing_authority_fields": missing_authority_fields,
    "layer_gap_summary": layer_gap_summary,
    "evidence_unblock_queue": _external_evidence_unblock_queue(payload),
    "engineering_proxy_evidence_present": bool(engineering_proxy_records),
    "engineering_proxy_record_count": len(engineering_proxy_records),
    "engineering_proxy_record_ids": [
      str(row.get("evidence_id", "") or "")
      for row in engineering_proxy_records
      if str(row.get("evidence_id", "") or "")
    ],
    "engineering_proxy_layer_ids": engineering_proxy_layer_ids,
    "engineering_proxy_admission_mode": (
      "repository_engineering_proxy"
      if engineering_proxy_records else "not_available"
    ),
    "real_world_authority_blocked_by": sorted(set(real_world_authority_blockers)),
    "external_calibration_evidence_present": bool(engineering_proxy_records) or not blockers,
    "blocked_by": blockers,
  }

def _authority_to_layer_map() -> dict[str, dict[str, str]]:
  mapping: dict[str, dict[str, str]] = {}
  for layer_id, owner_stage, _scope, _evidence, required_authorities in CALIBRATION_LAYER_SPECS:
    for authority in required_authorities:
      mapping[str(authority)] = {
        "layer_id": str(layer_id),
        "owner_stage": str(owner_stage),
      }
  return mapping

def _external_evidence_unblock_queue(payload: dict[str, Any]) -> list[dict[str, Any]]:
  authority_to_layer = _authority_to_layer_map()
  decisions = [
    dict(row)
    for row in list(payload.get("decisions", []) or [])
    if isinstance(row, dict)
  ]
  queue: list[dict[str, Any]] = []
  for decision in decisions:
    classification = str(decision.get("classification", "") or "")
    if classification not in {"blocked", "rejected"}:
      continue
    authority_decisions = dict(decision.get("authority_decisions", {}) or {})
    requested_authority_fields: list[str] = []
    target_layer_ids: list[str] = []
    target_stage_ids: list[str] = []
    authority_blockers: set[str] = set()
    for authority, authority_decision_raw in authority_decisions.items():
      authority_name = str(authority or "")
      if authority_name not in authority_to_layer:
        continue
      authority_decision = dict(authority_decision_raw or {})
      requested = bool(authority_decision.get("requested"))
      decision_name = str(authority_decision.get("decision", "") or "")
      if not requested and decision_name == "not_requested":
        continue
      requested_authority_fields.append(authority_name)
      target_layer_ids.append(authority_to_layer[authority_name]["layer_id"])
      target_stage_ids.append(authority_to_layer[authority_name]["owner_stage"])
      for reason in list(authority_decision.get("reasons", []) or []):
        if str(reason or ""):
          authority_blockers.add(str(reason))
    if not requested_authority_fields:
      continue

    blocking_reasons = {
      str(reason)
      for reason in list(decision.get("blocking_reasons", []) or [])
      if str(reason or "")
    }
    all_reasons = sorted(blocking_reasons | authority_blockers)
    residuals = [
      str(residual)
      for residual in list(decision.get("residuals", []) or [])
      if str(residual or "")
    ]
    unblock_actions = [
      {
        "reason": reason,
        "required_closeout": EVIDENCE_UNBLOCK_ACTIONS.get(
          reason, "replace or re-audit evidence for this blocker"
        ),
      }
      for reason in all_reasons
    ]
    if residuals and "blocking_residuals_open" not in all_reasons:
      unblock_actions.append(
        {
          "reason": "residuals_present",
          "required_closeout": "close listed residuals before admission",
        }
      )

    queue.append(
      {
        "evidence_id": str(decision.get("evidence_id", "") or ""),
        "classification": classification,
        "gate_status": str(decision.get("gate_status", "") or ""),
        "target_layer_ids": sorted(set(target_layer_ids)),
        "target_stage_ids": sorted(set(target_stage_ids)),
        "requested_authority_fields": sorted(set(requested_authority_fields)),
        "blocking_reasons": all_reasons,
        "residuals": residuals,
        "unblock_actions": unblock_actions,
        "replacement_required": classification == "rejected",
        "admission_candidate_after_closeout": classification == "blocked",
        "open_item_count": len(all_reasons) + len(residuals),
      }
    )

  return sorted(
    queue,
    key=lambda row: (
      int(row.get("open_item_count", 0) or 0),
      ",".join(list(row.get("target_layer_ids", []) or [])),
      str(row.get("evidence_id", "") or ""),
    ),
  )

def _external_evidence_layer_gap_summary(
  payload: dict[str, Any],
  *,
  admitted_authority_fields: set[str],
) -> list[dict[str, Any]]:
  decisions = [
    dict(row)
    for row in list(payload.get("decisions", []) or [])
    if isinstance(row, dict)
  ]
  out: list[dict[str, Any]] = []
  for (
    layer_id,
    owner_stage,
    _allowed_scope,
    required_evidence,
    required_authorities,
  ) in CALIBRATION_LAYER_SPECS:
    required = set(required_authorities)
    admitted_for_layer = sorted(required & admitted_authority_fields)
    missing = sorted(required - admitted_authority_fields)
    related_ids: list[str] = []
    blocked_ids: list[str] = []
    reason_counts: dict[str, int] = {}
    for decision in decisions:
      authority_decisions = dict(decision.get("authority_decisions", {}) or {})
      evidence_id = str(decision.get("evidence_id", "") or "")
      related = False
      for authority in required:
        authority_decision = dict(authority_decisions.get(authority, {}) or {})
        authority_decision_name = str(authority_decision.get("decision", "") or "")
        if (
          bool(authority_decision.get("requested"))
          or (
            authority_decision_name
            and authority_decision_name != "not_requested"
          )
        ):
          related = True
          for reason in list(authority_decision.get("reasons", []) or []):
            key = str(reason or "")
            if key:
              reason_counts[key] = reason_counts.get(key, 0) + 1
      if not related:
        continue
      if evidence_id:
        related_ids.append(evidence_id)
      if str(decision.get("classification", "") or "") in {"blocked", "rejected"}:
        if evidence_id:
          blocked_ids.append(evidence_id)
        for reason in list(decision.get("blocking_reasons", []) or []):
          key = str(reason or "")
          if key:
            reason_counts[key] = reason_counts.get(key, 0) + 1
    out.append(
      {
        "layer_id": layer_id,
        "owner_stage": owner_stage,
        "required_authority_fields": list(required_authorities),
        "admitted_authority_fields": admitted_for_layer,
        "missing_authority_fields": missing,
        "related_evidence_ids": sorted(set(related_ids)),
        "blocked_evidence_ids": sorted(set(blocked_ids)),
        "blocking_reason_counts": dict(sorted(reason_counts.items())),
        "next_required_evidence": required_evidence,
        "gap_status": "admitted" if not missing else "missing_admitted_authority",
      }
    )
  return out

def _calibration_layer_rows(
  *,
  response_fields_on_load_rows: int,
  admitted_authority_fields: set[str],
  engineering_proxy_layer_ids: set[str] | None = None,
) -> list[dict[str, Any]]:
  rows: list[dict[str, Any]] = []
  proxy_layers = set(engineering_proxy_layer_ids or set())
  for layer_id, owner_stage, allowed_scope, required_evidence, required_authorities in CALIBRATION_LAYER_SPECS:
    admitted_for_layer = sorted(set(required_authorities) & admitted_authority_fields)
    proxy_admitted = str(layer_id) in proxy_layers
    blockers: list[str] = []
    if not admitted_for_layer and not proxy_admitted:
      blockers.append("external_calibration_evidence_missing")
    if layer_id == "target_response_data" and response_fields_on_load_rows > 0:
      blockers.append("p5_load_rows_still_carry_response_fields")
    rows.append(
      {
        "layer_id": layer_id,
        "owner_stage": owner_stage,
        "admission_granted": not blockers,
        "allowed_parameter_scope": allowed_scope,
        "required_evidence": required_evidence,
        "required_authority_fields": list(required_authorities),
        "admitted_authority_fields": admitted_for_layer,
        "engineering_proxy_admission_granted": proxy_admitted,
        "engineering_proxy_source": (
          "repository_engineering_proxy" if proxy_admitted else ""
        ),
        "admission_source": (
          "external_authority" if admitted_for_layer
          else ("engineering_proxy" if proxy_admitted else "missing")
        ),
        "single_layer_mutation_required": True,
        "stage_report_required": True,
        "blocked_by": blockers,
      }
    )
  return rows

def _single_layer_calibration_plan(
  *,
  layer_rows: list[dict[str, Any]],
  external_evidence_status: dict[str, Any],
  stage_report_available: bool,
  legacy_fuze_multiplier_removed: bool,
  runtime_dto_authority: bool,
  component_response_rows_available: bool,
  load_response_owner_clean: bool,
) -> dict[str, Any]:
  admitted_layers = [
    row for row in layer_rows if bool(row.get("admission_granted"))
  ]
  prerequisite_blockers: list[str] = []
  if not stage_report_available:
    prerequisite_blockers.append("stage_report_missing")
  if not runtime_dto_authority:
    prerequisite_blockers.append("runtime_dto_authority_missing")
  if not component_response_rows_available:
    prerequisite_blockers.append("component_response_rows_missing")
  if not legacy_fuze_multiplier_removed:
    prerequisite_blockers.append("legacy_fuze_quality_damage_multiplier_surface_present")
  if not load_response_owner_clean:
    prerequisite_blockers.append("p5_load_rows_still_carry_response_fields")
  external_blockers = list(external_evidence_status.get("blocked_by", []) or [])
  blockers = sorted(
    {
      *prerequisite_blockers,
      *([] if admitted_layers else ["external_calibration_evidence_missing"]),
      *external_blockers,
    }
  )

  plans: list[dict[str, Any]] = []
  for row in admitted_layers:
    owner_stage = str(row.get("owner_stage", "") or "")
    frozen_stage_ids = [
      stage_id for stage_id in CALIBRATION_STAGE_IDS if stage_id != owner_stage
    ]
    plans.append(
      {
        "layer_id": str(row.get("layer_id", "") or ""),
        "owner_stage": owner_stage,
        "target_stage_id": owner_stage,
        "admitted_authority_fields": list(
          row.get("admitted_authority_fields", []) or []
        ),
        "allowed_parameter_scope": str(row.get("allowed_parameter_scope", "") or ""),
        "mutation_scope": "single_layer_only",
        "dry_run_only": True,
        "runtime_parameter_retuning": False,
        "default_database_modified": False,
        "before_after_stage_report_required": True,
        "delta_guard_schema_version": CALIBRATION_DELTA_GUARD_SCHEMA_VERSION,
        "delta_guard_required": True,
        "frozen_stage_ids": frozen_stage_ids,
        "reject_if_changed_stage_ids": frozen_stage_ids,
        "required_comparison": {
          "before_stage_report_required": True,
          "after_stage_report_required": True,
          "target_stage_delta_required": True,
          "unrelated_stage_delta_allowed": False,
        },
        "blocked_by": [],
      }
    )

  return {
    "schema_version": CALIBRATION_PLAN_SCHEMA_VERSION,
    "plan_available": bool(plans),
    "dry_run_only": True,
    "delta_guard_schema_version": CALIBRATION_DELTA_GUARD_SCHEMA_VERSION,
    "delta_guard_required": True,
    "admitted_layer_count": len(plans),
    "blocked_by": blockers,
    "authority_boundary": {
      "runtime_parameter_retuning": False,
      "default_database_modified": False,
      "real_world_pk": False,
      "deterministic_fuze_authority": False,
      "calibration_authority": False,
    },
    "plans": plans,
  }

def external_evidence_preflight(
  report_path: Path | str | None = DEFAULT_EXTERNAL_EVIDENCE_REPORT_PATH,
) -> dict[str, Any]:
  external_status = _external_calibration_evidence_status(report_path)
  admitted_authority_fields = {
    str(field)
    for field in list(external_status.get("admitted_authority_fields", []) or [])
    if str(field)
  }
  layer_rows = _calibration_layer_rows(
    response_fields_on_load_rows=0,
    admitted_authority_fields=admitted_authority_fields,
    engineering_proxy_layer_ids=set(
      str(layer_id)
      for layer_id in list(external_status.get("engineering_proxy_layer_ids", []) or [])
    ),
  )
  admitted_layers = [
    row for row in layer_rows if bool(row.get("admission_granted"))
  ]
  missing_layers = [
    row for row in layer_rows if not bool(row.get("admission_granted"))
  ]
  unblock_queue = list(external_status.get("evidence_unblock_queue", []) or [])
  blockers = sorted(
    {
      *list(external_status.get("blocked_by", []) or []),
      *([] if admitted_layers else ["external_calibration_evidence_missing"]),
    }
  )
  return {
    "schema_version": CALIBRATION_EVIDENCE_PREFLIGHT_SCHEMA_VERSION,
    "status": "admitted_evidence_available" if admitted_layers else "blocked_or_missing_evidence",
    "source_ref": str(external_status.get("source_ref", "") or ""),
    "blocked_by": blockers,
    "external_evidence": external_status,
    "layer_admission_if_runtime_prerequisites_clean": layer_rows,
    "admitted_layer_count": len(admitted_layers),
    "missing_layer_count": len(missing_layers),
    "evidence_unblock_queue_count": len(unblock_queue),
    "next_action": (
      "run full kill-chain report and delta guard for admitted layers"
      if admitted_layers
      else "close evidence_unblock_queue items or use repository engineering proxy inputs"
    ),
    "runtime_prerequisites_assumed_clean": True,
    "simulation_run_required_for_final_admission": True,
    "authority_boundary": {
      "runtime_parameter_retuning": False,
      "default_database_modified": False,
      "real_world_pk": False,
      "deterministic_fuze_authority": False,
      "calibration_authority": False,
    },
  }

def _audit_row(
  item_id: str,
  *,
  requirement: str,
  closed: bool,
  evidence: dict[str, Any],
  blocked_by: list[str] | None = None,
  partial_surface_closed: bool = False,
  remaining_boundary: str = "",
) -> dict[str, Any]:
  blockers = sorted({str(item) for item in list(blocked_by or []) if str(item)})
  if closed:
    status = "closed"
  elif partial_surface_closed:
    status = "blocked_external_evidence"
  else:
    status = "incomplete"
  return {
    "item_id": str(item_id),
    "requirement": str(requirement),
    "status": status,
    "closed": bool(closed),
    "partial_surface_closed": bool(partial_surface_closed),
    "evidence": evidence,
    "blocked_by": blockers,
    "remaining_boundary": str(remaining_boundary),
  }

def kill_chain_completion_audit(report: dict[str, Any]) -> dict[str, Any]:
  """Project dated P0-P6 completion bookkeeping on explicit request.

  The audit is intentionally separate from the runtime guidance/proximity
  report. Its rows describe study completion and evidence closeout; they are
  not required to establish the behavioral stage, effects, or authority
  boundaries emitted by the core diagnostic.
  """
  guidance_cases = list(report.get("guidance_cases", []) or [])
  proximity_cases = list(report.get("proximity_sweep", []) or [])
  all_cases = [*guidance_cases, *proximity_cases]
  scalar_summary = dict(report.get("scalar_coupling_summary", {}) or {})
  flag_counts = dict(scalar_summary.get("coupling_flag_counts", {}) or {})
  load_summary = dict(report.get("component_load_factor_summary", {}) or {})
  facade_summary = dict(report.get("decoupled_facade_summary", {}) or {})
  admission = dict(report.get("calibration_admission", {}) or {})
  prerequisites = dict(admission.get("prerequisites", {}) or {})
  external_evidence = dict(admission.get("external_evidence", {}) or {})
  contract_surface = dict(admission.get("external_evidence_contract_surface", {}) or {})
  plan = dict(admission.get("single_layer_calibration_plan", {}) or {})

  stage_reports_closed = bool(all_cases) and all(
    _stage_report_has_required_stages(case) for case in all_cases
  )
  p0_closed = int(scalar_summary.get("scalar_count", 0) or 0) > 0 and int(
    scalar_summary.get("calibration_ready_scalar_count", 0) or 0
  ) > 0
  p1_closed = (
    int(report.get("guidance_case_count", 0) or 0) >= 4
    and int(report.get("proximity_case_count", 0) or 0) >= 7
    and stage_reports_closed
  )
  p2_closed = (
    str(facade_summary.get("runtime_facade_schema_version", "") or "")
    == RUNTIME_FACADE_SCHEMA_VERSION
    and bool(facade_summary.get("authority_boundary", {}).get("runtime_dto_authority"))
    and int(facade_summary.get("runtime_facade_case_count", 0) or 0) == len(all_cases)
  )
  p3_closed = bool(prerequisites.get("legacy_fuze_quality_damage_multiplier_removed"))
  p4_closed = int(flag_counts.get("component_load_named_factor_available", 0) or 0) > 0
  p5_closed = (
    int(load_summary.get("rows_with_response_fields_on_load_row", 0) or 0) == 0
    and int(facade_summary.get("component_response_row_count", 0) or 0) > 0
    and bool(facade_summary.get("runtime_response_rows_available"))
  )
  p6_surface_closed = (
    str(admission.get("schema_version", "") or "") == CALIBRATION_ADMISSION_SCHEMA_VERSION
    and bool(prerequisites.get("stage_report_available"))
    and bool(prerequisites.get("runtime_dto_authority"))
    and bool(prerequisites.get("component_response_rows_available"))
    and bool(prerequisites.get("legacy_fuze_quality_damage_multiplier_removed"))
    and bool(prerequisites.get("load_rows_response_owner_clean"))
    and str(plan.get("delta_guard_schema_version", "") or "")
    == CALIBRATION_DELTA_GUARD_SCHEMA_VERSION
    and "evidence_unblock_queue" in external_evidence
    and bool(contract_surface.get("contract_surface_closed"))
  )
  p6_closed = bool(admission.get("admission_granted"))
  p6_blockers = sorted(
    {
      *list(admission.get("blocked_by", []) or []),
      *list(external_evidence.get("blocked_by", []) or []),
      *list(plan.get("blocked_by", []) or []),
    }
  )

  rows = [
    _audit_row(
      "P0",
      requirement="scalar producer/owner/consumer coupling ledger exists",
      closed=p0_closed,
      evidence={
        "scalar_count": int(scalar_summary.get("scalar_count", 0) or 0),
        "calibration_ready_scalar_count": int(
          scalar_summary.get("calibration_ready_scalar_count", 0) or 0
        ),
      },
      remaining_boundary="diagnostic ledger only; no calibration authority released",
    ),
    _audit_row(
      "P1",
      requirement="guidance/proximity stage abstractions cover required baseline cases",
      closed=p1_closed,
      evidence={
        "guidance_case_count": int(report.get("guidance_case_count", 0) or 0),
        "proximity_case_count": int(report.get("proximity_case_count", 0) or 0),
        "stage_reports_closed": stage_reports_closed,
      },
      remaining_boundary="does not change default lethality result",
    ),
    _audit_row(
      "P2",
      requirement="runtime facade exposes DTO-backed kill-chain surface",
      closed=p2_closed,
      evidence={
        "runtime_facade_schema_version": str(
          facade_summary.get("runtime_facade_schema_version", "") or ""
        ),
        "runtime_dto_authority": bool(
          facade_summary.get("authority_boundary", {}).get("runtime_dto_authority")
        ),
        "runtime_facade_case_count": int(
          facade_summary.get("runtime_facade_case_count", 0) or 0
        ),
      },
      remaining_boundary="load-row response compatibility projection removed",
    ),
    _audit_row(
      "P3",
      requirement="legacy fuze-quality damage multiplier surface removed",
      closed=p3_closed,
      evidence={
        "legacy_fuze_quality_damage_multiplier_removed": bool(
          prerequisites.get("legacy_fuze_quality_damage_multiplier_removed")
        ),
      },
      remaining_boundary="does not claim deterministic fuze reliability",
    ),
    _audit_row(
      "P4",
      requirement="component load rows expose named load factors",
      closed=p4_closed,
      evidence={
        "component_load_named_factor_available": int(
          flag_counts.get("component_load_named_factor_available", 0) or 0
        ),
        "component_factor_rows": int(load_summary.get("row_count", 0) or 0),
      },
      remaining_boundary="aggregate effect_scale remains current load scalar; named factors available",
    ),
    _audit_row(
      "P5",
      requirement="component response owner migrated away from load rows",
      closed=p5_closed,
      evidence={
        "rows_with_response_fields_on_load_row": int(
          load_summary.get("rows_with_response_fields_on_load_row", 0) or 0
        ),
        "component_response_row_count": int(
          facade_summary.get("component_response_row_count", 0) or 0
        ),
        "runtime_response_rows_available": bool(
          facade_summary.get("runtime_response_rows_available")
        ),
      },
      remaining_boundary="load-row response fields and projection fallback physically removed",
    ),
    _audit_row(
      "P6",
      requirement="single-layer data calibration is admitted and guarded",
      closed=p6_closed,
      partial_surface_closed=p6_surface_closed,
      evidence={
        "admission_granted": bool(admission.get("admission_granted")),
        "admitted_record_count": int(
          external_evidence.get("admitted_record_count", 0) or 0
        ),
        "missing_authority_fields": list(
          external_evidence.get("missing_authority_fields", []) or []
        ),
        "evidence_unblock_queue_count": len(
          list(external_evidence.get("evidence_unblock_queue", []) or [])
        ),
        "engineering_proxy_evidence_present": bool(
          external_evidence.get("engineering_proxy_evidence_present")
        ),
        "engineering_proxy_record_count": int(
          external_evidence.get("engineering_proxy_record_count", 0) or 0
        ),
        "engineering_proxy_layer_ids": list(
          external_evidence.get("engineering_proxy_layer_ids", []) or []
        ),
        "single_layer_plan_available": bool(plan.get("plan_available")),
        "delta_guard_schema_version": str(
          plan.get("delta_guard_schema_version", "") or ""
        ),
        "contract_surface_schema_version": str(
          contract_surface.get("schema_version", "") or ""
        ),
        "contract_surface_closed": bool(
          contract_surface.get("contract_surface_closed")
        ),
        "supplemental_contract_authority_fields": list(
          contract_surface.get("supplemental_contract_authority_fields", []) or []
        ),
      },
      blocked_by=p6_blockers,
      remaining_boundary="engineering-proxy calibration only; real-world authority remains false",
    ),
  ]
  closed_count = sum(1 for row in rows if bool(row.get("closed")))
  incomplete_rows = [row for row in rows if not bool(row.get("closed"))]
  return {
    "schema_version": COMPLETION_AUDIT_SCHEMA_VERSION,
    "objective_ref": "kill_chain_mechanism_decoupling_analysis_20260621.P0-P6",
    "goal_complete": not incomplete_rows,
    "overall_status": "complete" if not incomplete_rows else "incomplete",
    "closed_item_count": closed_count,
    "total_item_count": len(rows),
    "blocked_item_ids": [
      str(row.get("item_id", ""))
      for row in incomplete_rows
      if str(row.get("status", "")) == "blocked_external_evidence"
    ],
    "incomplete_item_ids": [str(row.get("item_id", "")) for row in incomplete_rows],
    "items": rows,
    "authority_boundary": {
      "runtime_parameter_retuning": False,
      "default_database_modified": False,
      "real_world_pk": False,
      "deterministic_fuze_authority": False,
      "calibration_authority": False,
    },
  }

def _supplemental_contract_authority_scope(authority_field: str) -> str:
  if authority_field == "deterministic_fuze_authority":
    return "fuze_decision_model_only"
  if authority_field == "pk_authority":
    return "simulation_consequence_projection_only"
  return "unsupported"

def _layer_spec_by_id() -> dict[str, tuple[str, str, str, str, tuple[str, ...]]]:
  return {
    layer_id: (
      layer_id,
      owner_stage,
      allowed_scope,
      required_evidence,
      tuple(required_authorities),
    )
    for (
      layer_id,
      owner_stage,
      allowed_scope,
      required_evidence,
      required_authorities,
    ) in CALIBRATION_LAYER_SPECS
  }

def _supplemental_contract_record_template(
  *,
  layer_id: str,
  owner_stage: str,
  authority_field: str,
) -> dict[str, Any]:
  frozen_stage_ids = [
    stage_id for stage_id in CALIBRATION_STAGE_IDS if stage_id != owner_stage
  ]
  return {
    "schema_version": SUPPLEMENTAL_EVIDENCE_RECORD_SCHEMA_VERSION,
    "evidence_id": f"REPLACE-WITH-STABLE-ID-{layer_id}",
    "layer_id": layer_id,
    "owner_stage": owner_stage,
    "authority_field": authority_field,
    "authority_scope": _supplemental_contract_authority_scope(authority_field),
    "source_kind": "external_authority_package",
    "source_ref": "REPLACE-WITH-STABLE-URL-OR-ARTIFACT-REF",
    "provenance": "REPLACE-WITH-ACQUISITION-GENERATION-RETENTION-TRANSFORMATION-SUMMARY",
    "rights_status": "release_grade_admitted",
    "source_gate_status": "passed",
    "validation_status": "passed",
    "scope": {
      "target_type": "REPLACE-WITH-EXACT-TARGET-TYPE-OR-CONSEQUENCE-SCOPE",
      "weapon_family": "REPLACE-WITH-EXACT-WEAPON-FAMILY",
      "mechanism_family": "REPLACE-WITH-EXACT-MECHANISM-FAMILY",
      "aspect_bucket": "REPLACE-WITH-EXACT-ASPECT-BUCKET",
      "closure_bucket": "REPLACE-WITH-EXACT-CLOSURE-BUCKET",
      "miss_distance_bucket": "REPLACE-WITH-EXACT-MISS-DISTANCE-BUCKET",
      "decision_scope": "REPLACE-WITH-FUZE-OR-CONSEQUENCE-DECISION-SCOPE",
    },
    "population": {
      "identity": "REPLACE-WITH-POPULATION-IDENTITY",
      "denominator_name": "REPLACE-WITH-NAMED-DENOMINATOR",
      "sample_count": "REPLACE-WITH-POSITIVE-INTEGER",
      "filters": "REPLACE-WITH-EXPLICIT-FILTERS",
      "independence_assumption": "REPLACE-WITH-INDEPENDENCE-ASSUMPTION",
    },
    "uncertainty": {
      "method": "REPLACE-WITH-UNCERTAINTY-METHOD",
      "coverage": "REPLACE-WITH-COVERAGE-STATEMENT",
      "residuals": [],
    },
    "independent_review": {
      "status": "passed",
      "reviewer_ref": "REPLACE-WITH-STABLE-REVIEWER-SIGNOFF-REF",
    },
    "stage_delta_requirements": {
      "target_stage_id": owner_stage,
      "frozen_stage_ids": frozen_stage_ids,
      "reject_if_changed_stage_ids": frozen_stage_ids,
      "before_after_stage_report_required": True,
      "delta_guard_schema_version": CALIBRATION_DELTA_GUARD_SCHEMA_VERSION,
    },
    "non_claims": list(MANDATORY_EVIDENCE_NON_CLAIMS),
    "residuals": [],
  }

def _calibration_evidence_contract_surface() -> dict[str, Any]:
  layer_contracts: list[dict[str, Any]] = []
  for (
    layer_id,
    owner_stage,
    _allowed_scope,
    _required_evidence,
    required_authorities,
  ) in CALIBRATION_LAYER_SPECS:
    authority_fields = list(required_authorities)
    mlf10_fields = [
      field for field in authority_fields if field in MLF10_V1_ELIGIBLE_AUTHORITY_FIELDS
    ]
    supplemental_fields = [
      field for field in authority_fields if field in SUPPLEMENTAL_CONTRACT_AUTHORITY_FIELDS
    ]
    unsupported_fields = sorted(
      set(authority_fields) - set(mlf10_fields) - set(supplemental_fields)
    )
    layer_contracts.append(
      {
        "layer_id": layer_id,
        "owner_stage": owner_stage,
        "required_authority_fields": authority_fields,
        "mlf10_v1_authority_fields": mlf10_fields,
        "supplemental_contract_authority_fields": supplemental_fields,
        "unsupported_authority_fields": unsupported_fields,
        "contract_status": "contracted" if not unsupported_fields else "unsupported",
      }
    )

  supplemental_fields = sorted(
    {
      field
      for row in layer_contracts
      for field in list(row.get("supplemental_contract_authority_fields", []) or [])
    }
  )
  unsupported_fields = sorted(
    {
      field
      for row in layer_contracts
      for field in list(row.get("unsupported_authority_fields", []) or [])
    }
  )
  return {
    "schema_version": CALIBRATION_EVIDENCE_CONTRACT_SURFACE_SCHEMA_VERSION,
    "mlf10_v1_template_schema_version": CALIBRATION_EVIDENCE_TEMPLATE_SCHEMA_VERSION,
    "mlf10_v1_template_check_schema_version": CALIBRATION_EVIDENCE_TEMPLATE_CHECK_SCHEMA_VERSION,
    "supplemental_contract_schema_version": CALIBRATION_SUPPLEMENTAL_EVIDENCE_CONTRACT_SCHEMA_VERSION,
    "supplemental_contract_check_schema_version": CALIBRATION_SUPPLEMENTAL_EVIDENCE_CONTRACT_CHECK_SCHEMA_VERSION,
    "supplemental_record_schema_version": SUPPLEMENTAL_EVIDENCE_RECORD_SCHEMA_VERSION,
    "mlf10_v1_eligible_authority_fields": sorted(MLF10_V1_ELIGIBLE_AUTHORITY_FIELDS),
    "supplemental_contract_authority_fields": supplemental_fields,
    "unsupported_authority_fields": unsupported_fields,
    "contract_surface_closed": not unsupported_fields,
    "layer_contracts": layer_contracts,
    "authority_boundary": {
      "runtime_parameter_retuning": False,
      "default_database_modified": False,
      "real_world_pk": False,
      "deterministic_fuze_authority": False,
      "calibration_authority": False,
    },
  }

def external_evidence_supplemental_contract() -> dict[str, Any]:
  records: list[dict[str, Any]] = []
  layer_notes: list[dict[str, Any]] = []
  for (
    layer_id,
    owner_stage,
    allowed_scope,
    required_evidence,
    required_authorities,
  ) in CALIBRATION_LAYER_SPECS:
    supplemental_fields = [
      field
      for field in required_authorities
      if field in SUPPLEMENTAL_CONTRACT_AUTHORITY_FIELDS
    ]
    if not supplemental_fields:
      continue
    layer_notes.append(
      {
        "layer_id": layer_id,
        "owner_stage": owner_stage,
        "allowed_parameter_scope": allowed_scope,
        "required_evidence": required_evidence,
        "supplemental_contract_authority_fields": supplemental_fields,
      }
    )
    for authority_field in supplemental_fields:
      records.append(
        _supplemental_contract_record_template(
          layer_id=layer_id,
          owner_stage=owner_stage,
          authority_field=authority_field,
        )
      )

  return {
    "schema_version": CALIBRATION_SUPPLEMENTAL_EVIDENCE_CONTRACT_SCHEMA_VERSION,
    "status": "template_only_not_evidence",
    "purpose": "Supplemental P6 authority evidence contract for fields outside MLF-10 v1 manifest records",
    "record_schema_version": SUPPLEMENTAL_EVIDENCE_RECORD_SCHEMA_VERSION,
    "contract_record_count": len(records),
    "layer_contracts": layer_notes,
    "contract_records": records,
    "next_commands": {
      "check_contract_or_record": (
        "./.venv/bin/python tools/diagnostics/kill_chain_decoupling_probe.py "
        "--external-evidence-supplemental-contract-check <contract_or_record.json> "
        "--output <contract_check.json>"
      ),
      "full_report_after_authority_admission": (
        "./.venv/bin/python tools/diagnostics/kill_chain_decoupling_probe.py "
        "--external-evidence-report <admission_report.json> --output <kill_chain_report.json>"
      ),
      "delta_guard_after_layer_update": (
        "./.venv/bin/python tools/diagnostics/kill_chain_decoupling_probe.py "
        "--delta-guard-before <before.json> --delta-guard-after <after.json> "
        "--delta-guard-layer <layer_id> --output <delta_guard.json>"
      ),
    },
    "authority_boundary": {
      "runtime_parameter_retuning": False,
      "default_database_modified": False,
      "real_world_pk": False,
      "deterministic_fuze_authority": False,
      "calibration_authority": False,
    },
  }

def external_evidence_template() -> dict[str, Any]:
  layer_templates: list[dict[str, Any]] = []
  for (
    layer_id,
    owner_stage,
    allowed_scope,
    required_evidence,
    required_authorities,
  ) in CALIBRATION_LAYER_SPECS:
    authority_fields = list(required_authorities)
    eligible_fields = [
      field for field in authority_fields if field in MLF10_V1_ELIGIBLE_AUTHORITY_FIELDS
    ]
    separate_contract_fields = [
      field for field in authority_fields if field not in MLF10_V1_ELIGIBLE_AUTHORITY_FIELDS
    ]
    supplemental_contract_templates = [
      _supplemental_contract_record_template(
        layer_id=layer_id,
        owner_stage=owner_stage,
        authority_field=field,
      )
      for field in separate_contract_fields
      if field in SUPPLEMENTAL_CONTRACT_AUTHORITY_FIELDS
    ]
    record_template: dict[str, Any] | None = None
    if eligible_fields:
      record_template = {
        "schema_version": "mlf10.calibration_evidence.v1",
        "evidence_id": f"REPLACE-WITH-STABLE-ID-{layer_id}",
        "evidence_class": "calibration_candidate",
        "source_kind": "external_calibration_dataset",
        "source_ref": "REPLACE-WITH-STABLE-URL-OR-ARTIFACT-REF",
        "provenance": "REPLACE-WITH-ACQUISITION-GENERATION-RETENTION-TRANSFORMATION-SUMMARY",
        "rights_status": "release_grade_admitted",
        "source_gate_status": "passed",
        "validation_status": "passed",
        "scope": {
          "target_type": "REPLACE-WITH-EXACT-TARGET-TYPE",
          "weapon_family": "REPLACE-WITH-EXACT-WEAPON-FAMILY",
          "mechanism_family": "REPLACE-WITH-EXACT-MECHANISM-FAMILY",
          "aspect_bucket": "REPLACE-WITH-EXACT-ASPECT-BUCKET",
          "closure_bucket": "REPLACE-WITH-EXACT-CLOSURE-BUCKET",
          "miss_distance_bucket": "REPLACE-WITH-EXACT-MISS-DISTANCE-BUCKET",
        },
        "population": {
          "identity": "REPLACE-WITH-POPULATION-IDENTITY",
          "denominator_name": "REPLACE-WITH-NAMED-DENOMINATOR",
          "sample_count": "REPLACE-WITH-POSITIVE-INTEGER",
          "filters": "REPLACE-WITH-EXPLICIT-FILTERS",
          "independence_assumption": "REPLACE-WITH-INDEPENDENCE-ASSUMPTION",
        },
        "uncertainty": {
          "method": "REPLACE-WITH-UNCERTAINTY-METHOD",
          "coverage": "REPLACE-WITH-COVERAGE-STATEMENT",
          "residuals": [],
        },
        "independent_review": {
          "status": "passed",
          "reviewer_ref": "REPLACE-WITH-STABLE-REVIEWER-SIGNOFF-REF",
        },
        "authority_requests": {
          field: True for field in eligible_fields
        },
        "non_claims": list(MANDATORY_EVIDENCE_NON_CLAIMS),
        "residuals": [],
      }
    layer_templates.append(
      {
        "layer_id": layer_id,
        "owner_stage": owner_stage,
        "allowed_parameter_scope": allowed_scope,
        "required_evidence": required_evidence,
        "required_authority_fields": authority_fields,
        "mlf10_v1_eligible_authority_fields": eligible_fields,
        "separate_contract_required_authority_fields": separate_contract_fields,
        "mlf10_v1_manifest_record_template": record_template,
        "supplemental_contract_templates": supplemental_contract_templates,
        "admission_path": (
          "fill manifest record, rerun MLF-10 admission audit, then run kill-chain preflight/full report/delta guard"
          if eligible_fields
          else "fill supplemental contract, run supplemental contract check, then refresh the external admission path"
        ),
      }
    )

  return {
    "schema_version": CALIBRATION_EVIDENCE_TEMPLATE_SCHEMA_VERSION,
    "status": "template_only_not_evidence",
    "purpose": "P6 external evidence input contract for moving blocked layers toward admitted evidence",
    "manifest_schema_version": "mlf10.calibration_evidence_manifest.v1",
    "record_schema_version": "mlf10.calibration_evidence.v1",
    "admission_report_schema_version": MLF10_CALIBRATION_ADMISSION_REPORT_SCHEMA_VERSION,
    "mandatory_non_claims": list(MANDATORY_EVIDENCE_NON_CLAIMS),
    "mlf10_v1_eligible_authority_fields": sorted(MLF10_V1_ELIGIBLE_AUTHORITY_FIELDS),
    "supplemental_contract_schema_version": CALIBRATION_SUPPLEMENTAL_EVIDENCE_CONTRACT_SCHEMA_VERSION,
    "supplemental_record_schema_version": SUPPLEMENTAL_EVIDENCE_RECORD_SCHEMA_VERSION,
    "supplemental_contract_authority_fields": sorted(SUPPLEMENTAL_CONTRACT_AUTHORITY_FIELDS),
    "layer_templates": layer_templates,
    "next_commands": {
      "supplemental_contract": (
        "./.venv/bin/python tools/diagnostics/kill_chain_decoupling_probe.py "
        "--external-evidence-supplemental-contract --output <supplemental_contract.json>"
      ),
      "preflight_after_admission_report_refresh": (
        "./.venv/bin/python tools/diagnostics/kill_chain_decoupling_probe.py "
        "--external-evidence-preflight --external-evidence-report <admission_report.json> "
        "--output <preflight.json>"
      ),
      "full_report_after_preflight": (
        "./.venv/bin/python tools/diagnostics/kill_chain_decoupling_probe.py "
        "--external-evidence-report <admission_report.json> --output <kill_chain_report.json>"
      ),
      "delta_guard_after_layer_update": (
        "./.venv/bin/python tools/diagnostics/kill_chain_decoupling_probe.py "
        "--delta-guard-before <before.json> --delta-guard-after <after.json> "
        "--delta-guard-layer <layer_id> --output <delta_guard.json>"
      ),
    },
    "authority_boundary": {
      "runtime_parameter_retuning": False,
      "default_database_modified": False,
      "real_world_pk": False,
      "deterministic_fuze_authority": False,
      "calibration_authority": False,
    },
  }

def _placeholder_paths(value: Any, path: str = "$") -> list[str]:
  paths: list[str] = []
  if isinstance(value, str):
    if value.startswith("REPLACE-") or value.startswith("<") or value.endswith(">"):
      paths.append(path)
    return paths
  if isinstance(value, dict):
    for key, child in value.items():
      paths.extend(_placeholder_paths(child, f"{path}.{key}"))
    return paths
  if isinstance(value, list):
    for idx, child in enumerate(value):
      paths.extend(_placeholder_paths(child, f"{path}[{idx}]"))
  return paths

def _truthy_requested_authorities(authority_requests: dict[str, Any]) -> list[str]:
  return sorted(
    str(field)
    for field, value in authority_requests.items()
    if isinstance(value, bool) and value
  )

def _evidence_record_template_check(record: dict[str, Any], *, record_index: int) -> dict[str, Any]:
  blockers: set[str] = set()
  warnings: set[str] = set()
  missing_fields = [
    field for field in MLF10_EVIDENCE_REQUIRED_FIELDS if field not in record
  ]
  if missing_fields:
    blockers.add("required_fields_missing")
  placeholder_paths = _placeholder_paths(record)
  if placeholder_paths:
    blockers.add("placeholder_values_present")
  if str(record.get("schema_version", "") or "") != "mlf10.calibration_evidence.v1":
    blockers.add("record_schema_invalid")

  authority_requests = dict(record.get("authority_requests", {}) or {})
  malformed_authority_fields = sorted(
    str(field)
    for field, value in authority_requests.items()
    if not isinstance(value, bool)
  )
  if malformed_authority_fields:
    blockers.add("authority_request_value_not_boolean")
  requested_authorities = _truthy_requested_authorities(authority_requests)
  forbidden_authorities = sorted(
    field for field in requested_authorities if field not in MLF10_V1_ELIGIBLE_AUTHORITY_FIELDS
  )
  if forbidden_authorities:
    blockers.add("authority_field_requires_separate_contract")
  if not requested_authorities:
    warnings.add("no_authority_requested")
    return {
      "record_index": int(record_index),
      "evidence_id": str(record.get("evidence_id", "") or ""),
      "authority_candidate": False,
      "requested_authority_fields": [],
      "forbidden_authority_fields": [],
      "ready_for_mlf10_audit": False,
      "blocked_by": [],
      "warnings": sorted(warnings),
      "missing_required_fields": missing_fields,
      "placeholder_paths": placeholder_paths,
      "missing_scope_fields": [],
      "missing_population_fields": [],
      "sample_count_valid": None,
      "malformed_authority_fields": malformed_authority_fields,
      "missing_non_claims": [],
    }

  scope = dict(record.get("scope", {}) or {})
  missing_scope_fields = [
    field for field in MLF10_SCOPE_FIELDS if not str(scope.get(field, "") or "").strip()
  ]
  if missing_scope_fields:
    blockers.add("scope_fields_missing")

  population = dict(record.get("population", {}) or {})
  missing_population_fields = [
    field
    for field in MLF10_POPULATION_FIELDS
    if field != "sample_count" and not str(population.get(field, "") or "").strip()
  ]
  sample_count = population.get("sample_count")
  sample_count_valid = (
    isinstance(sample_count, int)
    and not isinstance(sample_count, bool)
    and int(sample_count) > 0
  )
  if missing_population_fields or not sample_count_valid:
    blockers.add("population_fields_invalid")

  uncertainty = dict(record.get("uncertainty", {}) or {})
  uncertainty_residuals = list(uncertainty.get("residuals", []) or [])
  if not str(uncertainty.get("method", "") or "").strip():
    blockers.add("uncertainty_method_missing")
  if not str(uncertainty.get("coverage", "") or "").strip():
    blockers.add("uncertainty_coverage_missing")
  if uncertainty_residuals:
    blockers.add("uncertainty_residuals_open")

  independent_review = dict(record.get("independent_review", {}) or {})
  if str(independent_review.get("status", "") or "") != "passed":
    blockers.add("independent_review_not_passed")
  if not str(independent_review.get("reviewer_ref", "") or "").strip():
    blockers.add("independent_reviewer_ref_missing")

  if str(record.get("rights_status", "") or "") != "release_grade_admitted":
    blockers.add("rights_not_release_grade_admitted")
  if str(record.get("source_gate_status", "") or "") != "passed":
    blockers.add("source_gate_not_passed")
  if str(record.get("validation_status", "") or "") != "passed":
    blockers.add("validation_not_passed")
  if list(record.get("residuals", []) or []):
    blockers.add("blocking_residuals_open")

  non_claims = {str(value) for value in list(record.get("non_claims", []) or [])}
  missing_non_claims = [
    claim for claim in MANDATORY_EVIDENCE_NON_CLAIMS if claim not in non_claims
  ]
  if missing_non_claims:
    blockers.add("mandatory_non_claims_missing")

  source_kind = str(record.get("source_kind", "") or "")
  if requested_authorities and source_kind not in {
    "external_calibration_dataset",
    "validated_physics_surrogate",
  }:
    blockers.add("source_kind_not_authority_eligible")

  return {
    "record_index": int(record_index),
    "evidence_id": str(record.get("evidence_id", "") or ""),
    "authority_candidate": bool(requested_authorities),
    "requested_authority_fields": requested_authorities,
    "forbidden_authority_fields": forbidden_authorities,
    "ready_for_mlf10_audit": not blockers,
    "blocked_by": sorted(blockers),
    "warnings": sorted(warnings),
    "missing_required_fields": missing_fields,
    "placeholder_paths": placeholder_paths,
    "missing_scope_fields": missing_scope_fields,
    "missing_population_fields": missing_population_fields,
    "sample_count_valid": sample_count_valid,
    "malformed_authority_fields": malformed_authority_fields,
    "missing_non_claims": missing_non_claims,
  }

def external_evidence_template_check(path: Path | str) -> dict[str, Any]:
  payload = _load_json_report(path)
  schema = str(payload.get("schema_version", "") or "")
  records: list[dict[str, Any]] = []
  non_record_layer_notes: list[dict[str, Any]] = []
  if schema == CALIBRATION_EVIDENCE_TEMPLATE_SCHEMA_VERSION:
    for row in list(payload.get("layer_templates", []) or []):
      if not isinstance(row, dict):
        continue
      template_record = row.get("mlf10_v1_manifest_record_template")
      if isinstance(template_record, dict):
        records.append(dict(template_record))
      else:
        non_record_layer_notes.append(
          {
            "layer_id": str(row.get("layer_id", "") or ""),
            "reason": "no_mlf10_v1_record_template",
            "separate_contract_required_authority_fields": list(
              row.get("separate_contract_required_authority_fields", []) or []
            ),
          }
        )
  elif schema == "mlf10.calibration_evidence_manifest.v1":
    records = [
      dict(row)
      for row in list(payload.get("evidence_records", []) or [])
      if isinstance(row, dict)
    ]
  elif schema == "mlf10.calibration_evidence.v1":
    records = [payload]
  else:
    return {
      "schema_version": CALIBRATION_EVIDENCE_TEMPLATE_CHECK_SCHEMA_VERSION,
      "status": "unsupported_input_schema",
      "source_ref": _display_repo_path(Path(path)),
      "input_schema_version": schema,
      "ready_for_mlf10_audit": False,
      "record_count": 0,
      "ready_record_count": 0,
      "blocked_record_count": 0,
      "blocked_by": ["unsupported_input_schema"],
      "records": [],
      "non_record_layer_notes": [],
      "authority_boundary": {
        "runtime_parameter_retuning": False,
        "default_database_modified": False,
        "real_world_pk": False,
        "deterministic_fuze_authority": False,
        "calibration_authority": False,
      },
    }

  checked_records = [
    _evidence_record_template_check(record, record_index=idx)
    for idx, record in enumerate(records)
  ]
  authority_candidate_records = [
    row for row in checked_records if bool(row.get("authority_candidate"))
  ]
  ready_record_count = sum(
    1 for row in authority_candidate_records if bool(row.get("ready_for_mlf10_audit"))
  )
  blocked_record_count = len(authority_candidate_records) - ready_record_count
  top_blockers = sorted(
    {
      blocker
      for row in authority_candidate_records
      for blocker in list(row.get("blocked_by", []) or [])
    }
  )
  return {
    "schema_version": CALIBRATION_EVIDENCE_TEMPLATE_CHECK_SCHEMA_VERSION,
    "status": "ready_for_mlf10_audit" if records and not top_blockers else "blocked_or_template_only",
    "source_ref": _display_repo_path(Path(path)),
    "input_schema_version": schema,
    "ready_for_mlf10_audit": bool(authority_candidate_records) and not top_blockers,
    "record_count": len(checked_records),
    "authority_candidate_record_count": len(authority_candidate_records),
    "ready_record_count": ready_record_count,
    "blocked_record_count": blocked_record_count,
    "blocked_by": top_blockers,
    "records": checked_records,
    "non_record_layer_notes": non_record_layer_notes,
    "next_action": (
      "run tools/diagnostics/calibration_admission_audit.py on a manifest containing the ready records"
      if records and not top_blockers
      else "replace placeholders, close blockers, and keep forbidden authorities in separate contracts"
    ),
    "authority_boundary": {
      "runtime_parameter_retuning": False,
      "default_database_modified": False,
      "real_world_pk": False,
      "deterministic_fuze_authority": False,
      "calibration_authority": False,
    },
  }

def _supplemental_contract_record_check(
  record: dict[str, Any],
  *,
  record_index: int,
) -> dict[str, Any]:
  blockers: set[str] = set()
  missing_fields = [
    field for field in SUPPLEMENTAL_EVIDENCE_REQUIRED_FIELDS if field not in record
  ]
  if missing_fields:
    blockers.add("required_fields_missing")
  placeholder_paths = _placeholder_paths(record)
  if placeholder_paths:
    blockers.add("placeholder_values_present")
  if str(record.get("schema_version", "") or "") != SUPPLEMENTAL_EVIDENCE_RECORD_SCHEMA_VERSION:
    blockers.add("record_schema_invalid")

  layer_id = str(record.get("layer_id", "") or "")
  owner_stage = str(record.get("owner_stage", "") or "")
  authority_field = str(record.get("authority_field", "") or "")
  layer_specs = _layer_spec_by_id()
  expected_spec = layer_specs.get(layer_id)
  expected_owner_stage = ""
  expected_authorities: tuple[str, ...] = ()
  if not expected_spec:
    blockers.add("layer_id_unknown")
  else:
    expected_owner_stage = expected_spec[1]
    expected_authorities = expected_spec[4]
    if owner_stage != expected_owner_stage:
      blockers.add("owner_stage_mismatch")
    if authority_field not in expected_authorities:
      blockers.add("authority_field_not_required_by_layer")
  if authority_field not in SUPPLEMENTAL_CONTRACT_AUTHORITY_FIELDS:
    blockers.add("authority_field_not_supplemental_contract_eligible")
  if (
    authority_field in SUPPLEMENTAL_CONTRACT_AUTHORITY_FIELDS
    and str(record.get("authority_scope", "") or "")
    != _supplemental_contract_authority_scope(authority_field)
  ):
    blockers.add("authority_scope_invalid")

  scope = dict(record.get("scope", {}) or {})
  missing_scope_fields = [
    field for field in (*MLF10_SCOPE_FIELDS, "decision_scope")
    if not str(scope.get(field, "") or "").strip()
  ]
  if missing_scope_fields:
    blockers.add("scope_fields_missing")

  population = dict(record.get("population", {}) or {})
  missing_population_fields = [
    field
    for field in MLF10_POPULATION_FIELDS
    if field != "sample_count" and not str(population.get(field, "") or "").strip()
  ]
  sample_count = population.get("sample_count")
  sample_count_valid = (
    isinstance(sample_count, int)
    and not isinstance(sample_count, bool)
    and int(sample_count) > 0
  )
  if missing_population_fields or not sample_count_valid:
    blockers.add("population_fields_invalid")

  uncertainty = dict(record.get("uncertainty", {}) or {})
  uncertainty_residuals = list(uncertainty.get("residuals", []) or [])
  if not str(uncertainty.get("method", "") or "").strip():
    blockers.add("uncertainty_method_missing")
  if not str(uncertainty.get("coverage", "") or "").strip():
    blockers.add("uncertainty_coverage_missing")
  if uncertainty_residuals:
    blockers.add("uncertainty_residuals_open")

  independent_review = dict(record.get("independent_review", {}) or {})
  if str(independent_review.get("status", "") or "") != "passed":
    blockers.add("independent_review_not_passed")
  if not str(independent_review.get("reviewer_ref", "") or "").strip():
    blockers.add("independent_reviewer_ref_missing")

  if str(record.get("rights_status", "") or "") != "release_grade_admitted":
    blockers.add("rights_not_release_grade_admitted")
  if str(record.get("source_gate_status", "") or "") != "passed":
    blockers.add("source_gate_not_passed")
  if str(record.get("validation_status", "") or "") != "passed":
    blockers.add("validation_not_passed")
  if str(record.get("source_kind", "") or "") not in {
    "external_authority_package",
    "validated_physics_surrogate",
  }:
    blockers.add("source_kind_not_authority_eligible")
  if list(record.get("residuals", []) or []):
    blockers.add("blocking_residuals_open")

  non_claims = {str(value) for value in list(record.get("non_claims", []) or [])}
  missing_non_claims = [
    claim for claim in MANDATORY_EVIDENCE_NON_CLAIMS if claim not in non_claims
  ]
  if missing_non_claims:
    blockers.add("mandatory_non_claims_missing")

  stage_delta = dict(record.get("stage_delta_requirements", {}) or {})
  expected_frozen = [
    stage_id for stage_id in CALIBRATION_STAGE_IDS if stage_id != expected_owner_stage
  ]
  if str(stage_delta.get("target_stage_id", "") or "") != expected_owner_stage:
    blockers.add("stage_delta_target_mismatch")
  if sorted(list(stage_delta.get("frozen_stage_ids", []) or [])) != sorted(expected_frozen):
    blockers.add("stage_delta_frozen_stage_mismatch")
  if sorted(list(stage_delta.get("reject_if_changed_stage_ids", []) or [])) != sorted(expected_frozen):
    blockers.add("stage_delta_reject_stage_mismatch")
  if not bool(stage_delta.get("before_after_stage_report_required")):
    blockers.add("before_after_stage_report_not_required")
  if (
    str(stage_delta.get("delta_guard_schema_version", "") or "")
    != CALIBRATION_DELTA_GUARD_SCHEMA_VERSION
  ):
    blockers.add("delta_guard_schema_missing")

  return {
    "record_index": int(record_index),
    "evidence_id": str(record.get("evidence_id", "") or ""),
    "layer_id": layer_id,
    "owner_stage": owner_stage,
    "authority_field": authority_field,
    "ready_for_authority_admission": not blockers,
    "blocked_by": sorted(blockers),
    "missing_required_fields": missing_fields,
    "placeholder_paths": placeholder_paths,
    "missing_scope_fields": missing_scope_fields,
    "missing_population_fields": missing_population_fields,
    "sample_count_valid": sample_count_valid,
    "missing_non_claims": missing_non_claims,
  }

def external_evidence_supplemental_contract_check(path: Path | str) -> dict[str, Any]:
  payload = _load_json_report(path)
  schema = str(payload.get("schema_version", "") or "")
  if schema == CALIBRATION_SUPPLEMENTAL_EVIDENCE_CONTRACT_SCHEMA_VERSION:
    records = [
      dict(row)
      for row in list(payload.get("contract_records", []) or [])
      if isinstance(row, dict)
    ]
  elif schema == SUPPLEMENTAL_EVIDENCE_RECORD_SCHEMA_VERSION:
    records = [payload]
  else:
    return {
      "schema_version": CALIBRATION_SUPPLEMENTAL_EVIDENCE_CONTRACT_CHECK_SCHEMA_VERSION,
      "status": "unsupported_input_schema",
      "source_ref": _display_repo_path(Path(path)),
      "input_schema_version": schema,
      "ready_for_authority_admission": False,
      "record_count": 0,
      "ready_record_count": 0,
      "blocked_record_count": 0,
      "blocked_by": ["unsupported_input_schema"],
      "records": [],
      "authority_boundary": {
        "runtime_parameter_retuning": False,
        "default_database_modified": False,
        "real_world_pk": False,
        "deterministic_fuze_authority": False,
        "calibration_authority": False,
      },
    }

  checked_records = [
    _supplemental_contract_record_check(record, record_index=idx)
    for idx, record in enumerate(records)
  ]
  ready_record_count = sum(
    1 for row in checked_records if bool(row.get("ready_for_authority_admission"))
  )
  blocked_record_count = len(checked_records) - ready_record_count
  top_blockers = sorted(
    {
      blocker
      for row in checked_records
      for blocker in list(row.get("blocked_by", []) or [])
    }
  )
  return {
    "schema_version": CALIBRATION_SUPPLEMENTAL_EVIDENCE_CONTRACT_CHECK_SCHEMA_VERSION,
    "status": "ready_for_authority_admission" if records and not top_blockers else "blocked_or_template_only",
    "source_ref": _display_repo_path(Path(path)),
    "input_schema_version": schema,
    "ready_for_authority_admission": bool(records) and not top_blockers,
    "record_count": len(checked_records),
    "ready_record_count": ready_record_count,
    "blocked_record_count": blocked_record_count,
    "blocked_by": top_blockers,
    "records": checked_records,
    "next_action": (
      "refresh external admission report, then run full kill-chain report and delta guard"
      if records and not top_blockers
      else "replace placeholders, close blockers, and rerun this supplemental contract check"
    ),
    "authority_boundary": {
      "runtime_parameter_retuning": False,
      "default_database_modified": False,
      "real_world_pk": False,
      "deterministic_fuze_authority": False,
      "calibration_authority": False,
    },
  }

def _normalize_guard_value(value: Any) -> Any:
  if isinstance(value, float):
    if not math.isfinite(value):
      return None
    return round(float(value), 12)
  if isinstance(value, dict):
    return {
      str(key): _normalize_guard_value(value[key])
      for key in sorted(value)
      if _normalize_guard_value(value[key]) is not None
    }
  if isinstance(value, list):
    return [
      normalized
      for normalized in (_normalize_guard_value(item) for item in value)
      if normalized is not None
    ]
  return value

def _stage_rows_by_id(case: dict[str, Any]) -> dict[str, dict[str, Any]]:
  rows = list(case.get("stage_abstractions", []) or [])
  return {
    str(row.get("abstraction_stage", "") or ""): dict(row)
    for row in rows
    if str(row.get("abstraction_stage", "") or "")
  }

def _case_id(case: dict[str, Any]) -> str:
  return str(case.get("case_id", "") or "")

def _report_cases_by_id(report: dict[str, Any]) -> dict[str, dict[str, Any]]:
  cases = [
    *list(report.get("guidance_cases", []) or []),
    *list(report.get("proximity_sweep", []) or []),
  ]
  return {_case_id(case): dict(case) for case in cases if _case_id(case)}

def _stage_guard_payload(row: dict[str, Any] | None) -> Any:
  if not row:
    return None
  return _normalize_guard_value(
    {
      "present": row.get("present"),
      "status": row.get("status"),
      "observed": dict(row.get("observed", {}) or {}),
      "coupling_flags": list(row.get("coupling_flags", []) or []),
    }
  )

def _plan_for_layer(report: dict[str, Any], layer_id: str) -> dict[str, Any] | None:
  plans = (
    report.get("calibration_admission", {})
    .get("single_layer_calibration_plan", {})
    .get("plans", [])
  )
  for plan in list(plans or []):
    if isinstance(plan, dict) and str(plan.get("layer_id", "") or "") == str(layer_id):
      return dict(plan)
  return None

def calibration_delta_guard(
  before_report: dict[str, Any],
  after_report: dict[str, Any],
  *,
  layer_id: str,
) -> dict[str, Any]:
  plan = _plan_for_layer(before_report, layer_id) or _plan_for_layer(after_report, layer_id)
  if not plan:
    return {
      "schema_version": CALIBRATION_DELTA_GUARD_SCHEMA_VERSION,
      "guard_passed": False,
      "layer_id": str(layer_id),
      "target_stage_id": "",
      "checked_case_count": 0,
      "changed_stage_ids": [],
      "stage_deltas": [],
      "blocked_by": ["single_layer_calibration_plan_missing"],
      "authority_boundary": {
        "runtime_parameter_retuning": False,
        "default_database_modified": False,
        "real_world_pk": False,
        "deterministic_fuze_authority": False,
        "calibration_authority": False,
      },
    }

  target_stage_id = str(plan.get("target_stage_id", "") or plan.get("owner_stage", "") or "")
  reject_if_changed = {
    str(stage_id)
    for stage_id in list(plan.get("reject_if_changed_stage_ids", []) or [])
    if str(stage_id)
  }
  before_cases = _report_cases_by_id(before_report)
  after_cases = _report_cases_by_id(after_report)
  common_case_ids = sorted(set(before_cases) & set(after_cases))
  stage_deltas: list[dict[str, Any]] = []
  changed_stage_ids: set[str] = set()
  target_stage_changed = False
  blockers: set[str] = set()
  if not common_case_ids:
    blockers.add("stage_report_case_overlap_missing")

  for cid in common_case_ids:
    before_stages = _stage_rows_by_id(before_cases[cid])
    after_stages = _stage_rows_by_id(after_cases[cid])
    stage_ids = sorted(set(before_stages) | set(after_stages))
    for stage_id in stage_ids:
      before_payload = _stage_guard_payload(before_stages.get(stage_id))
      after_payload = _stage_guard_payload(after_stages.get(stage_id))
      if before_payload == after_payload:
        continue
      changed_stage_ids.add(stage_id)
      if stage_id == target_stage_id:
        target_stage_changed = True
      if stage_id in reject_if_changed:
        blockers.add(f"frozen_stage_changed:{stage_id}")
      stage_deltas.append(
        {
          "case_id": cid,
          "stage_id": stage_id,
          "target_stage": stage_id == target_stage_id,
          "frozen_stage": stage_id in reject_if_changed,
        }
      )

  if target_stage_id and not target_stage_changed:
    blockers.add("target_stage_delta_missing")
  if not target_stage_id:
    blockers.add("target_stage_id_missing")

  return {
    "schema_version": CALIBRATION_DELTA_GUARD_SCHEMA_VERSION,
    "guard_passed": not blockers,
    "layer_id": str(layer_id),
    "target_stage_id": target_stage_id,
    "checked_case_count": len(common_case_ids),
    "changed_stage_ids": sorted(changed_stage_ids),
    "stage_deltas": stage_deltas,
    "blocked_by": sorted(blockers),
    "authority_boundary": {
      "runtime_parameter_retuning": False,
      "default_database_modified": False,
      "real_world_pk": False,
      "deterministic_fuze_authority": False,
      "calibration_authority": False,
    },
  }

def _calibration_admission_report(
  cases: list[dict[str, Any]],
  *,
  scalar_summary: dict[str, Any],
  component_load_factor_summary: dict[str, Any],
  decoupled_facade_summary: dict[str, Any],
  external_evidence_status: dict[str, Any],
) -> dict[str, Any]:
  response_fields_on_load_rows = int(
    component_load_factor_summary.get("rows_with_response_fields_on_load_row", 0)
    or 0
  )
  stage_report_available = bool(cases) and all(
    _stage_report_has_required_stages(case) for case in cases
  )
  legacy_fuze_multiplier_removed = bool(cases) and all(
    _case_has_no_legacy_fuze_damage_multiplier_surface(case) for case in cases
  )
  runtime_dto_authority = bool(
    decoupled_facade_summary.get("authority_boundary", {}).get("runtime_dto_authority")
  )
  component_response_rows_available = bool(
    decoupled_facade_summary.get("runtime_response_rows_available")
  )
  load_response_owner_clean = response_fields_on_load_rows == 0
  admitted_authority_fields = {
    str(field)
    for field in list(external_evidence_status.get("admitted_authority_fields", []) or [])
    if str(field)
  }
  layer_admission = _calibration_layer_rows(
    response_fields_on_load_rows=response_fields_on_load_rows,
    admitted_authority_fields=admitted_authority_fields,
    engineering_proxy_layer_ids=set(
      str(layer_id)
      for layer_id in list(
        external_evidence_status.get("engineering_proxy_layer_ids", []) or []
      )
    ),
  )
  external_calibration_evidence_present = any(
    bool(row.get("admission_granted")) for row in layer_admission
  )
  calibration_plan = _single_layer_calibration_plan(
    layer_rows=layer_admission,
    external_evidence_status=external_evidence_status,
    stage_report_available=stage_report_available,
    legacy_fuze_multiplier_removed=legacy_fuze_multiplier_removed,
    runtime_dto_authority=runtime_dto_authority,
    component_response_rows_available=component_response_rows_available,
    load_response_owner_clean=load_response_owner_clean,
  )

  blocker_checks = {
    "external_calibration_evidence_missing": not external_calibration_evidence_present,
    "p5_load_rows_still_carry_response_fields": not load_response_owner_clean,
    "stage_report_missing": not stage_report_available,
    "runtime_dto_authority_missing": not runtime_dto_authority,
    "component_response_rows_missing": not component_response_rows_available,
    "legacy_fuze_quality_damage_multiplier_surface_present": (
      not legacy_fuze_multiplier_removed
    ),
  }
  blockers = [name for name, active in blocker_checks.items() if active]
  admission_granted = not blockers
  engineering_proxy_evidence_present = bool(
    external_evidence_status.get("engineering_proxy_evidence_present")
  )
  if admission_granted and engineering_proxy_evidence_present and not admitted_authority_fields:
    admission_mode = "engineering_proxy_single_layer_guarded"
  elif admission_granted:
    admission_mode = "admitted_single_layer_guarded"
  elif blockers == ["external_calibration_evidence_missing"]:
    admission_mode = "fail_closed_until_external_evidence"
  else:
    admission_mode = "fail_closed_until_external_evidence_and_clean_owner_rows"

  return {
    "schema_version": CALIBRATION_ADMISSION_SCHEMA_VERSION,
    "admission_granted": admission_granted,
    "admission_mode": admission_mode,
    "authority_boundary": {
      "runtime_parameter_retuning": False,
      "default_database_modified": False,
      "real_world_pk": False,
      "deterministic_fuze_authority": False,
      "calibration_authority": False,
    },
    "prerequisites": {
      "stage_report_available": stage_report_available,
      "runtime_dto_authority": runtime_dto_authority,
      "component_response_rows_available": component_response_rows_available,
      "legacy_fuze_quality_damage_multiplier_removed": legacy_fuze_multiplier_removed,
      "load_rows_response_owner_clean": load_response_owner_clean,
      "external_calibration_evidence_present": external_calibration_evidence_present,
    },
    "cross_layer_leakage_guard": {
      "single_layer_mutation_required": True,
      "stage_report_required": True,
      "before_after_stage_delta_required": True,
      "blocked_if_unrelated_stage_changes": True,
    },
    "blocked_by": blockers,
    "layer_admission": layer_admission,
    "external_evidence": external_evidence_status,
    "external_evidence_contract_surface": _calibration_evidence_contract_surface(),
    "single_layer_calibration_plan": calibration_plan,
    "evidence_summary": {
      "case_count": len(cases),
      "scalar_count": int(scalar_summary.get("scalar_count", 0) or 0),
      "calibration_ready_scalar_count": int(
        scalar_summary.get("calibration_ready_scalar_count", 0) or 0
      ),
      "component_response_row_count": int(
        decoupled_facade_summary.get("component_response_row_count", 0) or 0
      ),
      "rows_with_response_fields_on_load_row": response_fields_on_load_rows,
      "external_evidence_source_ref": str(
        external_evidence_status.get("source_ref", "") or ""
      ),
      "external_admitted_record_count": int(
        external_evidence_status.get("admitted_record_count", 0) or 0
      ),
      "external_admitted_authority_fields": sorted(admitted_authority_fields),
      "engineering_proxy_record_count": int(
        external_evidence_status.get("engineering_proxy_record_count", 0) or 0
      ),
      "engineering_proxy_layer_ids": list(
        external_evidence_status.get("engineering_proxy_layer_ids", []) or []
      ),
    },
  }

def _load_json_report(path: Path | str) -> dict[str, Any]:
  with open(path, "r", encoding="utf-8") as handle:
    payload = json.load(handle)
  if not isinstance(payload, dict):
    raise ValueError(f"JSON report must be an object: {path}")
  return payload
