from __future__ import annotations

import pytest

import ast
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]


pytestmark = pytest.mark.static_check


def _runtime_python_sources() -> list[Path]:
  return sorted(
    path
    for path in REPO_ROOT.joinpath("python", "rl", "runtime").rglob("*.py")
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


def test_maintained_role_helper_call_sites_do_not_pass_adapter_projection_provenance() -> None:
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


def test_maintained_intents_do_not_inline_default_role_helpers() -> None:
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
