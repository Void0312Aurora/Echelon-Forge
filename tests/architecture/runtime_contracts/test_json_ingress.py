"""Runtime parses JSON only through `src/runtime/contracts/json_ingress.h`.

That header sets the depth and byte budgets. A direct parser call elsewhere has no
budget, so it must be listed here with the reason why its input needs none.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
SCANNED = ("src/runtime", "src/core/engine")
INGRESS = "src/runtime/contracts/json_ingress.h"
DIRECT_PARSE = re.compile(r"\b(?:[Jj]son\s*::\s*(?:parse|sax_parse|accept)|parse_json)\s*\(")

# file: (number of direct calls, why the input needs no budget)
EXCEPTIONS = {
  "src/core/engine/default_executable_composition_graph.cpp": (
    3, "compares a manifest already admitted through the ingress with the built-in one"),
  "src/core/engine/native_world_state_codec.cpp": (
    2, "reads Flecs output and the world state another kernel in this process wrote"),
  "src/core/engine/native_scenario_settings_codec.cpp": (
    1, "reads the settings another kernel in this process wrote"),
  "src/runtime/contracts/authority/runtime_authority_contract.cpp": (
    4, "builds a DOM of text the ingress admits before the DOM is used"),
  "src/runtime/contracts/composition/composition_identity.cpp": (
    1, "re-reads canonical text produced from an admitted configuration"),
  "src/runtime/contracts/composition/runtime_composition_projection_contract.cpp": (
    3, "builds a DOM of text already admitted through the ingress"),
  "src/runtime/contracts/identity_artifacts/runtime_identity_artifact.cpp": (
    3, "is a separate leaf that passes its own 16-level, 4 KiB limits, or reads its own output"),
  "src/runtime/facade/runtime_facade.cpp": (
    1, "re-reads an execution plan already admitted through the ingress"),
  "src/runtime/facade/runtime_facade_native_owner.cpp": (
    2, "reads the world state this process has just serialized"),
}


@pytest.mark.static_check
def test_runtime_parses_json_only_through_the_bounded_ingress() -> None:
  found = {}
  for root in SCANNED:
    for path in sorted((REPO_ROOT / root).rglob("*")):
      name = path.relative_to(REPO_ROOT).as_posix()
      if path.suffix in {".cpp", ".h", ".inc"} and name != INGRESS:
        calls = len(DIRECT_PARSE.findall(path.read_text(encoding="utf-8")))
        if calls:
          found[name] = calls
  assert found == {name: calls for name, (calls, _) in EXCEPTIONS.items()}, (
    f"use runtime::parse_bounded_json from {INGRESS}, or list the call with its reason"
  )
