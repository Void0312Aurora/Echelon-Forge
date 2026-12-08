from __future__ import annotations

import pytest

import ast
from pathlib import Path

from tests.support.xmacro_text import expand_header_field_incs


REPO_ROOT = Path(__file__).resolve().parents[3]
POLICY_CONTRACTS = REPO_ROOT / "src" / "runtime" / "contracts" / "policy_contracts.h"
FACADE_TYPES = REPO_ROOT / "src" / "runtime" / "facade" / "runtime_facade_types.h"
AGENT_SHIM = REPO_ROOT / "python" / "tasking_contracts" / "common" / "agent_contracts.py"


pytestmark = pytest.mark.static_check


def _runtime_python_sources() -> list[Path]:
  return sorted(
    path
    for path in REPO_ROOT.joinpath("python", "rl", "runtime").rglob("*.py")
    if path != AGENT_SHIM
  )


def _call_name(node: ast.Call) -> str:
  if isinstance(node.func, ast.Name):
    return node.func.id
  if isinstance(node.func, ast.Attribute):
    return node.func.attr
  return ""


def _keyword_names(node: ast.Call) -> set[str]:
  return {str(keyword.arg) for keyword in node.keywords if keyword.arg is not None}


def _is_maintained_keyword(keyword: ast.keyword) -> bool:
  if keyword.arg != "maintained_status":
    return False
  value = keyword.value
  return (
    (isinstance(value, ast.Name) and value.id == "MAINTAINED")
    or (isinstance(value, ast.Constant) and value.value == "maintained")
  )


def _is_maintained_call(node: ast.Call) -> bool:
  return any(_is_maintained_keyword(keyword) for keyword in node.keywords)


def _is_default_role_call(node: ast.AST) -> bool:
  return (
    isinstance(node, ast.Call)
    and _call_name(node) in {"single_agent_role", "roster_slot_role"}
    and "information_state_source" not in _keyword_names(node)
  )


def test_decision_belief_contract_stays_separate_from_observation_packet_types() -> None:
  policy_header = POLICY_CONTRACTS.read_text(encoding="utf-8")
  belief_section = policy_header.split("struct DecisionBelief", 1)[1].split("};", 1)[0]

  assert "ObservationBatchPacket" not in belief_section
  assert "std::vector<AgentObservation>" not in belief_section
  assert "source_observation_versions" in belief_section
  assert "memory_or_estimator_ref" in belief_section
  assert "confidence_shape" in belief_section


def test_observation_packet_remains_facade_side_data_product() -> None:
  # ObservationBatchPacket's provenance field is schema-owned (I31): expand
  # the X-macro #include so this still matches the compiled field shape.
  facade_header = expand_header_field_incs(FACADE_TYPES.read_text(encoding="utf-8"))

  assert "struct ObservationBatchPacket" in facade_header
  assert "struct DecisionBelief" not in facade_header
  assert "InformationStateSource provenance" in facade_header
  assert "InformationStateSource packet_provenance" in facade_header
  assert "InformationStateSource diagnostics_provenance" in facade_header


def test_wp24l_maintained_role_helper_call_sites_do_not_pass_adapter_projection_provenance() -> None:
  violations: list[tuple[str, int, str]] = []

  for path in _runtime_python_sources():
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
      if not isinstance(node, ast.Call):
        continue
      name = _call_name(node)
      if name not in {"single_agent_role", "roster_slot_role"}:
        continue
      if not _is_maintained_call(node):
        continue
      for keyword in node.keywords:
        if keyword.arg == "information_state_source" and ast.unparse(keyword.value).find(
          "OBS_AGENT_OBSERVATION_ADAPTER_PROJECTION"
        ) >= 0:
          violations.append((path.relative_to(REPO_ROOT).as_posix(), node.lineno, name))

  assert not violations, (
    "maintained role helper call sites must not opt back into adapter projection provenance: "
    f"{violations}"
  )


def test_wp24l_maintained_intents_do_not_inline_default_role_helpers() -> None:
  violations: list[tuple[str, int, str]] = []

  for path in _runtime_python_sources():
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
      if not isinstance(node, ast.Call):
        continue
      name = _call_name(node)
      if name not in {"ActionIntent", "CoordinationIntent"}:
        continue
      if not _is_maintained_call(node):
        continue
      for keyword in node.keywords:
        if keyword.arg == "role" and _is_default_role_call(keyword.value):
          violations.append((path.relative_to(REPO_ROOT).as_posix(), node.lineno, name))

  assert not violations, (
    "maintained intent call sites must not rely on default single_agent_role()/roster_slot_role() "
    f"with ambiguous provenance: {violations}"
  )


def test_wp24l_runtime_window_actions_require_explicit_maintained_provenance_and_authorization() -> None:
  adapter_source = (
    REPO_ROOT / "python" / "rl" / "runtime" / "world_batch" / "adapter.py"
  ).read_text(encoding="utf-8")
  single_world_source = (
    REPO_ROOT / "python" / "rl" / "runtime" / "single_world_batch_runtime.py"
  ).read_text(encoding="utf-8")
  leader_world_source = (
    REPO_ROOT / "python" / "rl" / "runtime" / "leader_world_batch_runtime.py"
  ).read_text(encoding="utf-8")

  assert "def _runtime_window_authorized_action_role(" in adapter_source
  assert "ef_py.authorize_maintained_action_intent(" in adapter_source
  assert "information_state_label: str | None = None" in adapter_source
  assert "unsupported provenance label" in adapter_source
  assert "requires explicit maintained " in adapter_source
  assert "ObservationPacket/DecisionBelief provenance and AgentRole authorization" in adapter_source

  for source in (single_world_source, leader_world_source):
    assert 'information_state_label="facade_observation_packet"' in source
