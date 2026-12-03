#!/usr/bin/env python3
"""Compatibility API and CLI for physical kill-chain and evidence reports."""

from __future__ import annotations

import argparse as argparse
import json as json
import math as math
import os as os
import random as random
import sys as sys
from pathlib import (
  Path as Path,
)
from typing import (
  Any as Any,
)

_REPO_ROOT_HINT = str(Path(__file__).resolve().parents[2])
if _REPO_ROOT_HINT not in sys.path:
  sys.path.insert(0, _REPO_ROOT_HINT)
from python.runtime_bootstrap import (
  ensure_repo_imports as ensure_repo_imports,
  resolve_repo_path as resolve_repo_path,
  repo_root as repo_root,
)

ensure_repo_imports()

REPO_ROOT = Path(repo_root())

from python.content.unit_loadout import (
  station_for as station_for,
)
from tools.diagnostics.common import (
  finite_float as finite_float,
  native_stdout_to_stderr as native_stdout_to_stderr,
)
import ef_py as ef_py  # noqa: E402
from tools.diagnostics._air_combat_weapon_employment_process_probe_impl.lethality_abstraction import (
  _lethality_chain_decoupling_summary as _lethality_chain_decoupling_summary,
  _lethality_chain_stage_abstractions as _lethality_chain_stage_abstractions,
)
from tools.diagnostics._air_combat_weapon_employment_process_probe_impl.lethality_chain import (
  _lethality_chain_rows as _lethality_chain_rows,
)
from tools.diagnostics._air_combat_weapon_employment_process_probe_impl.lethality_scalar_ledger import (
  SCALAR_LEDGER_SCHEMA_VERSION as SCALAR_LEDGER_SCHEMA_VERSION,
  _effect_summary_scalar_ledger as _effect_summary_scalar_ledger,
  _lethality_chain_scalar_ledger as _lethality_chain_scalar_ledger,
  _scalar_coupling_summary as _scalar_coupling_summary,
)

from tools.diagnostics.kill_chain_decoupling_contracts import (
  AGGREGATE_COUPLED_COMPONENT_LOAD_FIELDS as AGGREGATE_COUPLED_COMPONENT_LOAD_FIELDS,
  CALIBRATION_ADMISSION_SCHEMA_VERSION as CALIBRATION_ADMISSION_SCHEMA_VERSION,
  CALIBRATION_DELTA_GUARD_SCHEMA_VERSION as CALIBRATION_DELTA_GUARD_SCHEMA_VERSION,
  CALIBRATION_EVIDENCE_CONTRACT_SURFACE_SCHEMA_VERSION as CALIBRATION_EVIDENCE_CONTRACT_SURFACE_SCHEMA_VERSION,
  CALIBRATION_EVIDENCE_PREFLIGHT_SCHEMA_VERSION as CALIBRATION_EVIDENCE_PREFLIGHT_SCHEMA_VERSION,
  CALIBRATION_EVIDENCE_TEMPLATE_CHECK_SCHEMA_VERSION as CALIBRATION_EVIDENCE_TEMPLATE_CHECK_SCHEMA_VERSION,
  CALIBRATION_EVIDENCE_TEMPLATE_SCHEMA_VERSION as CALIBRATION_EVIDENCE_TEMPLATE_SCHEMA_VERSION,
  CALIBRATION_LAYER_SPECS as CALIBRATION_LAYER_SPECS,
  CALIBRATION_PLAN_SCHEMA_VERSION as CALIBRATION_PLAN_SCHEMA_VERSION,
  CALIBRATION_STAGE_IDS as CALIBRATION_STAGE_IDS,
  CALIBRATION_SUPPLEMENTAL_EVIDENCE_CONTRACT_CHECK_SCHEMA_VERSION as CALIBRATION_SUPPLEMENTAL_EVIDENCE_CONTRACT_CHECK_SCHEMA_VERSION,
  CALIBRATION_SUPPLEMENTAL_EVIDENCE_CONTRACT_SCHEMA_VERSION as CALIBRATION_SUPPLEMENTAL_EVIDENCE_CONTRACT_SCHEMA_VERSION,
  COMPLETION_AUDIT_SCHEMA_VERSION as COMPLETION_AUDIT_SCHEMA_VERSION,
  DEFAULT_DATABASE_PATH as DEFAULT_DATABASE_PATH,
  DEFAULT_EXTERNAL_EVIDENCE_REPORT_PATH as DEFAULT_EXTERNAL_EVIDENCE_REPORT_PATH,
  DEFAULT_GUIDANCE_CASES as DEFAULT_GUIDANCE_CASES,
  DEFAULT_PROXIMITY_DISTANCES_M as DEFAULT_PROXIMITY_DISTANCES_M,
  DEFAULT_WARHEAD_SPATIAL_PROJECTION as DEFAULT_WARHEAD_SPATIAL_PROJECTION,
  EVIDENCE_UNBLOCK_ACTIONS as EVIDENCE_UNBLOCK_ACTIONS,
  FACADE_SCHEMA_VERSION as FACADE_SCHEMA_VERSION,
  GUIDANCE_MECHANISM_PROFILE_DEFAULTS as GUIDANCE_MECHANISM_PROFILE_DEFAULTS,
  GUIDANCE_MECHANISM_PROFILE_RANGES as GUIDANCE_MECHANISM_PROFILE_RANGES,
  GUIDANCE_TUNING_OVERRIDE_FIELDS as GUIDANCE_TUNING_OVERRIDE_FIELDS,
  LOAD_ONLY_COMPONENT_FIELDS as LOAD_ONLY_COMPONENT_FIELDS,
  MANDATORY_EVIDENCE_NON_CLAIMS as MANDATORY_EVIDENCE_NON_CLAIMS,
  MLF10_CALIBRATION_ADMISSION_REPORT_SCHEMA_VERSION as MLF10_CALIBRATION_ADMISSION_REPORT_SCHEMA_VERSION,
  MLF10_EVIDENCE_REQUIRED_FIELDS as MLF10_EVIDENCE_REQUIRED_FIELDS,
  MLF10_POPULATION_FIELDS as MLF10_POPULATION_FIELDS,
  MLF10_SCOPE_FIELDS as MLF10_SCOPE_FIELDS,
  MLF10_V1_ELIGIBLE_AUTHORITY_FIELDS as MLF10_V1_ELIGIBLE_AUTHORITY_FIELDS,
  RESPONSE_COMPONENT_FIELDS as RESPONSE_COMPONENT_FIELDS,
  RUNTIME_FACADE_SCHEMA_VERSION as RUNTIME_FACADE_SCHEMA_VERSION,
  RUNTIME_PROJECTION_PROFILE_SCHEMA_VERSION as RUNTIME_PROJECTION_PROFILE_SCHEMA_VERSION,
  SCHEMA_VERSION as SCHEMA_VERSION,
  SUPPLEMENTAL_CONTRACT_AUTHORITY_FIELDS as SUPPLEMENTAL_CONTRACT_AUTHORITY_FIELDS,
  SUPPLEMENTAL_EVIDENCE_RECORD_SCHEMA_VERSION as SUPPLEMENTAL_EVIDENCE_RECORD_SCHEMA_VERSION,
  SUPPLEMENTAL_EVIDENCE_REQUIRED_FIELDS as SUPPLEMENTAL_EVIDENCE_REQUIRED_FIELDS,
  WARHEAD_SPATIAL_PROJECTION_DEFAULTS as WARHEAD_SPATIAL_PROJECTION_DEFAULTS,
)

from tools.diagnostics.kill_chain_decoupling_reports import (
  _apply_guidance_tuning_overrides as _apply_guidance_tuning_overrides,
  _bool_attr as _bool_attr,
  _component_load_factor_rows as _component_load_factor_rows,
  _component_load_factor_summary as _component_load_factor_summary,
  _decoupled_facade as _decoupled_facade,
  _event_effect_summary as _event_effect_summary,
  _facade_summary as _facade_summary,
  _field_present as _field_present,
  _finite_or_none as _finite_or_none,
  _float_attr as _float_attr,
  _guidance_runtime_trace_sample as _guidance_runtime_trace_sample,
  _int_attr as _int_attr,
  _last_or_none as _last_or_none,
  _load_row_response_fields as _load_row_response_fields,
  _make_detection as _make_detection,
  _make_fuze_profile as _make_fuze_profile,
  _make_kernel as _make_kernel,
  _make_warhead_profile as _make_warhead_profile,
  _normalize_guidance_mechanism_profile as _normalize_guidance_mechanism_profile,
  _present_fields as _present_fields,
  _product_or_none as _product_or_none,
  _relative_detection_from_truth as _relative_detection_from_truth,
  _runtime_component_load_rows as _runtime_component_load_rows,
  _runtime_component_response_rows as _runtime_component_response_rows,
  _runtime_component_response_scalar_ledger as _runtime_component_response_scalar_ledger,
  _runtime_facade as _runtime_facade,
  _runtime_projection_profile as _runtime_projection_profile,
  _safe_ratio as _safe_ratio,
  _select_weapon_station as _select_weapon_station,
  _set_unit_truth_state as _set_unit_truth_state,
  _spawn_geometry_pair as _spawn_geometry_pair,
  _spawn_structured_f16_pair as _spawn_structured_f16_pair,
  _stage_diagnostics_from_events as _stage_diagnostics_from_events,
  _stage_observed as _stage_observed,
  _str_attr as _str_attr,
  generate_physical_report as generate_physical_report,
  missile_velocity_toward_origin as missile_velocity_toward_origin,
  run_guidance_case as run_guidance_case,
  run_proximity_case as run_proximity_case,
)

from tools.diagnostics.kill_chain_decoupling_audit import (
  _audit_row as _audit_row,
  _authority_to_layer_map as _authority_to_layer_map,
  _calibration_admission_report as _calibration_admission_report,
  _calibration_evidence_contract_surface as _calibration_evidence_contract_surface,
  _calibration_layer_rows as _calibration_layer_rows,
  _case_has_no_legacy_fuze_damage_multiplier_surface as _case_has_no_legacy_fuze_damage_multiplier_surface,
  _case_id as _case_id,
  _display_repo_path as _display_repo_path,
  _evidence_record_template_check as _evidence_record_template_check,
  _external_calibration_evidence_status as _external_calibration_evidence_status,
  _external_evidence_layer_gap_summary as _external_evidence_layer_gap_summary,
  _external_evidence_unblock_queue as _external_evidence_unblock_queue,
  _layer_spec_by_id as _layer_spec_by_id,
  _load_json_report as _load_json_report,
  _normalize_guard_value as _normalize_guard_value,
  _placeholder_paths as _placeholder_paths,
  _plan_for_layer as _plan_for_layer,
  _report_cases_by_id as _report_cases_by_id,
  _single_layer_calibration_plan as _single_layer_calibration_plan,
  _stage_guard_payload as _stage_guard_payload,
  _stage_report_has_required_stages as _stage_report_has_required_stages,
  _stage_rows_by_id as _stage_rows_by_id,
  _supplemental_contract_authority_scope as _supplemental_contract_authority_scope,
  _supplemental_contract_record_check as _supplemental_contract_record_check,
  _supplemental_contract_record_template as _supplemental_contract_record_template,
  _truthy_requested_authorities as _truthy_requested_authorities,
  calibration_delta_guard as calibration_delta_guard,
  external_evidence_preflight as external_evidence_preflight,
  external_evidence_supplemental_contract as external_evidence_supplemental_contract,
  external_evidence_supplemental_contract_check as external_evidence_supplemental_contract_check,
  external_evidence_template as external_evidence_template,
  external_evidence_template_check as external_evidence_template_check,
  kill_chain_completion_audit as kill_chain_completion_audit,
)

def generate_report(
  *,
  database_path: Path = DEFAULT_DATABASE_PATH,
  external_evidence_report_path: Path | str | None = DEFAULT_EXTERNAL_EVIDENCE_REPORT_PATH,
  guidance_cases: tuple[dict[str, Any], ...] = DEFAULT_GUIDANCE_CASES,
  proximity_distances_m: tuple[float, ...] = DEFAULT_PROXIMITY_DISTANCES_M,
  include_guidance: bool = True,
  include_proximity: bool = True,
  seed: int = 20260621,
) -> dict[str, Any]:
  """Compose the supported report with its historical calibration projection."""
  report = generate_physical_report(
    database_path=database_path,
    guidance_cases=guidance_cases,
    proximity_distances_m=proximity_distances_m,
    include_guidance=include_guidance,
    include_proximity=include_proximity,
    seed=seed,
  )
  # Reinsert case lists after admission to preserve the serialized key order.
  guidance_results = report.pop("guidance_cases")
  proximity_results = report.pop("proximity_sweep")
  report["calibration_admission"] = _calibration_admission_report(
    [*guidance_results, *proximity_results],
    scalar_summary=report["scalar_coupling_summary"],
    component_load_factor_summary=report["component_load_factor_summary"],
    decoupled_facade_summary=report["decoupled_facade_summary"],
    external_evidence_status=_external_calibration_evidence_status(
      external_evidence_report_path
    ),
  )
  report["guidance_cases"] = guidance_results
  report["proximity_sweep"] = proximity_results
  return report

def _parse_distances(value: str) -> tuple[float, ...]:
  if not str(value).strip():
    return DEFAULT_PROXIMITY_DISTANCES_M
  return tuple(float(item.strip()) for item in str(value).split(",") if item.strip())

def build_arg_parser() -> argparse.ArgumentParser:
  parser = argparse.ArgumentParser(
    description="Generate decoupled kill-chain diagnostics for guidance/proximity slices."
  )
  parser.add_argument(
    "--database",
    default=str(DEFAULT_DATABASE_PATH),
    help="Runtime database directory.",
  )
  parser.add_argument(
    "--mode",
    choices=("all", "guidance", "proximity"),
    default="all",
    help="Subset to run.",
  )
  parser.add_argument(
    "--proximity-distances-m",
    default=",".join(str(value) for value in DEFAULT_PROXIMITY_DISTANCES_M),
    help="Comma-separated local proximity distances for the sweep.",
  )
  parser.add_argument("--seed", type=int, default=20260621)
  parser.add_argument(
    "--external-evidence-report",
    default=str(DEFAULT_EXTERNAL_EVIDENCE_REPORT_PATH),
    help="Optional MLF-10 calibration admission report used by the P6 gate.",
  )
  parser.add_argument(
    "--external-evidence-preflight",
    action="store_true",
    help="Only inspect the external evidence report and emit P6 admission preflight JSON.",
  )
  parser.add_argument(
    "--external-evidence-template",
    action="store_true",
    help="Emit a P6 external evidence input template without rerunning simulation.",
  )
  parser.add_argument(
    "--external-evidence-template-check",
    default="",
    help="Validate a P6 evidence template, manifest draft, or evidence record for MLF-10 audit readiness.",
  )
  parser.add_argument(
    "--external-evidence-supplemental-contract",
    action="store_true",
    help="Emit supplemental P6 evidence contracts for authority fields outside MLF-10 v1.",
  )
  parser.add_argument(
    "--external-evidence-supplemental-contract-check",
    default="",
    help="Validate a supplemental P6 evidence contract or record for authority admission readiness.",
  )
  parser.add_argument(
    "--completion-audit-report",
    default="",
    help="Existing kill-chain report JSON to audit for P0-P6 completion without rerunning simulation.",
  )
  parser.add_argument(
    "--delta-guard-before",
    default="",
    help="Existing before-report JSON for P6 single-layer calibration delta guard.",
  )
  parser.add_argument(
    "--delta-guard-after",
    default="",
    help="Existing after-report JSON for P6 single-layer calibration delta guard.",
  )
  parser.add_argument(
    "--delta-guard-layer",
    default="",
    help="Layer id to validate for --delta-guard-before/--delta-guard-after.",
  )
  parser.add_argument("--output", default="", help="Optional JSON output path.")
  return parser

def main(argv: list[str] | None = None) -> int:
  args = build_arg_parser().parse_args(argv)
  if args.delta_guard_before or args.delta_guard_after or args.delta_guard_layer:
    if not (args.delta_guard_before and args.delta_guard_after and args.delta_guard_layer):
      raise SystemExit(
        "--delta-guard-before, --delta-guard-after, and --delta-guard-layer must be provided together"
      )
    report = calibration_delta_guard(
      _load_json_report(Path(args.delta_guard_before)),
      _load_json_report(Path(args.delta_guard_after)),
      layer_id=str(args.delta_guard_layer),
    )
  elif str(args.completion_audit_report).strip():
    report = kill_chain_completion_audit(
      _load_json_report(Path(args.completion_audit_report))
    )
  elif bool(args.external_evidence_template):
    report = external_evidence_template()
  elif str(args.external_evidence_template_check).strip():
    report = external_evidence_template_check(
      Path(args.external_evidence_template_check)
    )
  elif bool(args.external_evidence_supplemental_contract):
    report = external_evidence_supplemental_contract()
  elif str(args.external_evidence_supplemental_contract_check).strip():
    report = external_evidence_supplemental_contract_check(
      Path(args.external_evidence_supplemental_contract_check)
    )
  elif bool(args.external_evidence_preflight):
    report = external_evidence_preflight(Path(args.external_evidence_report))
  else:
    with native_stdout_to_stderr():
      report = generate_report(
        database_path=Path(args.database),
        proximity_distances_m=_parse_distances(args.proximity_distances_m),
        include_guidance=str(args.mode) in {"all", "guidance"},
        include_proximity=str(args.mode) in {"all", "proximity"},
        seed=int(args.seed),
        external_evidence_report_path=Path(args.external_evidence_report),
      )
  text = json.dumps(report, indent=2, ensure_ascii=True)
  if args.output:
    out_path = os.path.abspath(args.output)
    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as handle:
      handle.write(text)
      handle.write("\n")
  print(text)
  return 0

if __name__ == "__main__":
  raise SystemExit(main())
