"""T3 C++ layer-boundary include-direction gate (I38 slice 1).

Parses every `#include` edge under `src/**`, classifies both endpoints into
the fine-grained layer groups documented by each `src/**/README.md`, and
fails on any edge whose direction is not sanctioned by
`tools/architecture/cpp_include_graph.FINE_GROUP_ALLOWED_TARGETS` unless the
edge is explicitly ratcheted in
`tests/architecture/fixtures/cpp_include_direction_allowlist_20260720.json`.

This is a ratchet, not a freeze: the allowlist may only shrink (an entry is
removed once its structural coupling is resolved, most likely by the T3
physical link-unit split) and the gate fails loudly if an entry stops
reproducing, so the allowlist cannot silently rot into a stale document.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

if TYPE_CHECKING:
  from tools.architecture.cpp_include_graph import IncludeEdge

REPO_ROOT = Path(__file__).resolve().parents[3]
ALLOWLIST_FIXTURE = (
  REPO_ROOT
  / "tests"
  / "architecture"
  / "fixtures"
  / "cpp_include_direction_allowlist_20260720.json"
)

# Outermost consumer groups the src/README and per-directory READMEs document
# as legitimate callers into runtime/facade (the Python binding boundary and
# exempt dev/test/GPU-experiment consumers); everything else must reach the
# facade only indirectly, never by #include.
FACADE_PERMITTED_CALLERS = frozenset(
  {"runtime_facade", "interfaces_python", "gpu", "tools", "tests", "main"}
)

# content/README.md's explicit "Dependency Direction" section.
CONTENT_FORBIDDEN_TARGETS = frozenset(
  {"core_engine", "runtime_facade", "interfaces_python", "core_mission_runtime", "core_mission_episode", "core_mission_episode_detail"}
)


def _load_allowlist_payload() -> dict:
  return json.loads(ALLOWLIST_FIXTURE.read_text(encoding="utf-8"))


def _allowlist_by_fingerprint() -> dict[str, dict]:
  payload = _load_allowlist_payload()
  by_fingerprint: dict[str, dict] = {}
  for entry in payload["entries"]:
    fingerprint = f'{entry["file"]}:{entry["line"]}:{entry["include"]}'
    assert fingerprint not in by_fingerprint, f"duplicate allowlist fingerprint: {fingerprint}"
    by_fingerprint[fingerprint] = entry
  return by_fingerprint


def _cannot_be_exempted(edge: IncludeEdge) -> bool:
  from tools.architecture.cpp_include_graph import NO_INCOMING_MAINTAINED_EDGES

  return (
    (edge.to_group == "runtime_facade" and edge.from_group not in FACADE_PERMITTED_CALLERS)
    or (edge.from_group == "content" and edge.to_group in CONTENT_FORBIDDEN_TARGETS)
    or (edge.to_group in NO_INCOMING_MAINTAINED_EDGES and edge.from_group not in NO_INCOMING_MAINTAINED_EDGES)
  )


def _unexpected_edges(edges: list[IncludeEdge], allowlist: dict) -> list[IncludeEdge]:
  from tools.architecture.cpp_include_graph import is_violation

  return [
    edge for edge in edges
    if _cannot_be_exempted(edge)
    or (is_violation(edge) and edge.fingerprint() not in allowlist)
  ]


@pytest.mark.static_check
def test_allowlist_fixture_entries_are_well_formed_and_match_current_classification() -> None:
  from tools.architecture.cpp_include_graph import (
    FINE_GROUP_ALLOWED_TARGETS,
    classify_fine_group,
  )

  allowlist = _allowlist_by_fingerprint()

  for fingerprint, entry in allowlist.items():
    for key in ("file", "line", "include", "from_group", "to_group"):
      assert str(entry.get(key, "")).strip(), f"{fingerprint} missing/blank required field {key!r}"

    source_path = REPO_ROOT / entry["file"]
    assert source_path.is_file(), f"{fingerprint} references a missing file"

    from_group = classify_fine_group(source_path.relative_to(REPO_ROOT / "src").as_posix())
    assert from_group == entry["from_group"], (
      f"{fingerprint}: recorded from_group {entry['from_group']!r} no longer matches "
      f"current classification {from_group!r}"
    )

    included_path = source_path.parent / entry["include"]
    if not included_path.is_file():
      included_path = REPO_ROOT / "src" / entry["include"]
    assert included_path.is_file(), f"{fingerprint}: include target does not resolve to a real file"
    to_group = classify_fine_group(included_path.relative_to(REPO_ROOT / "src").as_posix())
    assert to_group == entry["to_group"], (
      f"{fingerprint}: recorded to_group {entry['to_group']!r} no longer matches "
      f"current classification {to_group!r}"
    )

    # Every ratcheted entry must be a real, currently-classified violation;
    # an entry that the policy would already allow is either stale or was
    # mis-scoped when it was added.
    assert entry["to_group"] not in FINE_GROUP_ALLOWED_TARGETS.get(entry["from_group"], frozenset()), (
      f"{fingerprint}: {entry['from_group']} -> {entry['to_group']} is already policy-allowed; "
      "remove this now-unnecessary allowlist entry"
    )


@pytest.mark.static_check
def test_include_direction_gate_has_no_new_violations_beyond_the_ratchet_allowlist() -> None:
  from tools.architecture.cpp_include_graph import build_edges, is_violation

  allowlist = _allowlist_by_fingerprint()
  edges = build_edges()
  found_violations = [edge for edge in edges if is_violation(edge)]

  unexpected = _unexpected_edges(edges, allowlist)
  seen_fingerprints: set[str] = set()
  for edge in found_violations:
    fingerprint = edge.fingerprint()
    if fingerprint in allowlist:
      seen_fingerprints.add(fingerprint)
      continue

  assert unexpected == [], (
    "New include-direction violation(s) not covered by the ratchet allowlist "
    f"({ALLOWLIST_FIXTURE.relative_to(REPO_ROOT).as_posix()}). Either fix the "
    "include direction, or add an attributed allowlist entry if the coupling "
    "is a pre-existing structural one deferred to the T3 physical split: "
    + "; ".join(
      f"{edge.from_path}:{edge.line} [{edge.from_group} -> {edge.to_group}] {edge.raw_include}"
      for edge in unexpected
    )
  )

  stale = sorted(set(allowlist) - seen_fingerprints)
  assert stale == [], (
    "Allowlist entries no longer reproduced by the scan (the violation was "
    f"fixed, or the line/include text moved) -- remove or update them: {stale}"
  )


@pytest.mark.static_check
@pytest.mark.parametrize("header", ["policy_contracts.h", "engagement_contracts.h"])
def test_policy_and_engagement_contracts_do_not_include_core_or_engine(header: str) -> None:
  source = (REPO_ROOT / "src/runtime/contracts" / header).read_text(encoding="utf-8")
  includes = re.findall(r'^\s*#\s*include\s+[<"]([^>"]+)[>"]', source, re.MULTILINE)
  assert not [path for path in includes if "core/" in path or "engine/" in path]


def test_gate_rejects_an_injected_violation_not_covered_by_the_allowlist(tmp_path: Path) -> None:
  """Negative self-test (no real source files touched): build a throwaway
  `src/` tree with one new components -> core_engine violation and confirm
  the same allowlist cross-check the real gate runs would fail on it."""
  from tools.architecture.cpp_include_graph import build_edges, is_violation

  fake_repo = tmp_path / "fake_repo"
  fake_src = fake_repo / "src"
  (fake_src / "components").mkdir(parents=True)
  (fake_src / "core" / "engine").mkdir(parents=True)
  (fake_src / "core" / "engine" / "widget.h").write_text("#pragma once\n", encoding="utf-8")
  offending_file = fake_src / "components" / "offender.h"
  offending_file.write_text(
    '#pragma once\n#include "core/engine/widget.h"\n',
    encoding="utf-8",
  )

  edges = build_edges(src_root=fake_src, repo_root=fake_repo)
  injected_violations = [edge for edge in edges if is_violation(edge)]

  assert len(injected_violations) == 1
  injected = injected_violations[0]
  assert (injected.from_group, injected.to_group) == ("components", "core_engine")

  allowlist = _allowlist_by_fingerprint()
  assert injected.fingerprint() not in allowlist, (
    "the injected fingerprint accidentally collided with a real allowlist "
    "entry; rename the synthetic fixture files"
  )

  assert _unexpected_edges(edges, allowlist) == [injected]


@pytest.mark.parametrize("source,target", [
  ("components/offender.h", "runtime/facade/widget.h"),
  ("content/offender.h", "core/engine/widget.h"),
  ("core/engine/offender.h", "tools/widget.h"),
])
def test_strict_boundaries_cannot_be_bypassed_by_allowlisting(tmp_path: Path, source: str, target: str) -> None:
  from tools.architecture.cpp_include_graph import build_edges

  src = tmp_path / "src"
  for relative, text in ((target, "#pragma once\n"), (source, f'#include "{target}"\n')):
    path = src / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
  edges = build_edges(src_root=src, repo_root=tmp_path)
  assert len(edges) == 1
  assert _unexpected_edges(edges, {edges[0].fingerprint(): {}}) == edges


@pytest.mark.static_check
def test_direction_policy_groups_stay_in_sync_with_the_maintained_src_tree() -> None:
  """All maintained include roots must have a known fine-grained owner."""
  from tools.architecture.cpp_include_graph import (
    SOURCE_SUFFIXES, classify_project_file, iter_project_files,
  )

  files = set(iter_project_files())
  public_files = {
    path for path in (REPO_ROOT / "include").rglob("*")
    if path.is_file() and path.suffix in SOURCE_SUFFIXES
  }
  assert public_files
  assert public_files <= files, "public include root omitted from source inventory"
  unclassified = [
    path
    for path in files
    if classify_project_file(path, REPO_ROOT / "src", REPO_ROOT) == "unclassified"
  ]
  assert unclassified == [], (
    "add a src/**/README.md-backed group + policy entry in "
    f"tools/architecture/cpp_include_graph.py for: {unclassified}"
  )


@pytest.mark.parametrize("spelling", [
  '"echelon_forge/runtime_contracts/example.h"',
  '<echelon_forge/runtime_contracts/example.h>',
])
def test_public_contract_owner_is_scanned_without_private_dependency(
  tmp_path: Path, spelling: str,
) -> None:
  from tools.architecture.cpp_include_graph import build_edges, is_violation

  files = {
    "include/echelon_forge/runtime_contracts/example.h":
      '#include <echelon_forge/runtime_contracts/detail/fields.inc>\n',
    "include/echelon_forge/runtime_contracts/detail/fields.inc": "",
    "src/runtime/contracts/public/example.cpp": f"#include {spelling}\n",
    "src/tests/sample.cpp": f"#include {spelling}\n",
  }
  for relative, text in files.items():
    path = tmp_path / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
  edges = build_edges(src_root=tmp_path / "src", repo_root=tmp_path)
  assert len(edges) == 3
  assert all(edge.to_group == "runtime_contracts_public" for edge in edges)
  assert sum(edge.from_group == "runtime_contracts_public" for edge in edges) == 2
  assert not any(is_violation(edge) for edge in edges)


@pytest.mark.parametrize("source,spelling", [
  ("include/echelon_forge/runtime_contracts/example.h", '"runtime/contracts/private.h"'),
  ("include/echelon_forge/runtime_contracts/example.h", '<runtime/contracts/private.h>'),
  ("src/runtime/contracts/public/example.cpp", '"../private.h"'),
])
def test_public_contract_private_back_edge_is_rejected(
  tmp_path: Path, source: str, spelling: str,
) -> None:
  from tools.architecture.cpp_include_graph import build_edges, is_violation

  for relative, text in (
    (source, f"#include {spelling}\n"),
    ("src/runtime/contracts/private.h", "#pragma once\n"),
  ):
    path = tmp_path / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
  edges = build_edges(src_root=tmp_path / "src", repo_root=tmp_path)
  assert len(edges) == 1
  assert edges[0].from_group == "runtime_contracts_public"
  assert edges[0].to_group == "runtime_contracts"
  assert is_violation(edges[0])


def test_unowned_public_header_does_not_bypass_direction_gate(tmp_path: Path) -> None:
  from tools.architecture.cpp_include_graph import build_edges, is_violation

  for relative, text in (
    ("include/unknown/a.h", '#include "b.h"\n'),
    ("include/unknown/b.h", "#pragma once\n"),
  ):
    path = tmp_path / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
  edges = build_edges(src_root=tmp_path / "src", repo_root=tmp_path)
  assert len(edges) == 1
  assert edges[0].from_group == edges[0].to_group == "unclassified"
  assert is_violation(edges[0])


def test_private_contract_does_not_acquire_public_target_dependency(tmp_path: Path) -> None:
  from tools.architecture.cpp_include_graph import build_edges, is_violation

  for relative, text in (
    ("src/runtime/contracts/private.h", '#include <echelon_forge/runtime_contracts/example.h>\n'),
    ("include/echelon_forge/runtime_contracts/example.h", "#pragma once\n"),
  ):
    path = tmp_path / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
  edges = build_edges(src_root=tmp_path / "src", repo_root=tmp_path)
  assert len(edges) == 1
  assert edges[0].from_group == "runtime_contracts"
  assert edges[0].to_group == "runtime_contracts_public"
  assert is_violation(edges[0])


def test_actual_native_facade_consumes_only_public_identity_vocabulary(tmp_path: Path) -> None:
  from tools.architecture.cpp_include_graph import build_edges, is_violation

  files = {
    "src/runtime/facade/runtime_facade.h": (
      "#include <echelon_forge/runtime_contracts/runtime_identity.h>\n"
      "#include <echelon_forge/runtime_contracts/other.h>\n"
    ),
    "src/runtime/facade/runtime_facade_types.h":
      "#include <echelon_forge/runtime_contracts/runtime_identity.h>\n",
    "src/runtime/facade/other.cpp":
      "#include <echelon_forge/runtime_contracts/runtime_identity.h>\n",
    "src/runtime/contracts/private.h":
      "#include <echelon_forge/runtime_contracts/runtime_identity.h>\n",
    "src/core/engine/widget.h":
      "#include <echelon_forge/runtime_contracts/runtime_identity.h>\n",
    "include/echelon_forge/runtime_contracts/runtime_identity.h": "#pragma once\n",
    "include/echelon_forge/runtime_contracts/other.h": "#pragma once\n",
  }
  for relative, text in files.items():
    path = tmp_path / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
  edges = build_edges(src_root=tmp_path / "src", repo_root=tmp_path)
  assert len(edges) == 6
  approved = [edge for edge in edges if not is_violation(edge)]
  assert len(approved) == 1
  assert approved[0].from_path == "src/runtime/facade/runtime_facade.h"
  assert approved[0].to_path == "include/echelon_forge/runtime_contracts/runtime_identity.h"


@pytest.mark.parametrize("spelling", ['"echelon_forge/kernel/hash.h"', '<echelon_forge/kernel/hash.h>'])
@pytest.mark.parametrize("back_edge", ['"core/engine/widget.h"', '"../../../src/core/engine/widget.h"'])
def test_kernel_edges_are_classified_and_domain_back_edges_are_rejected(
  tmp_path: Path, spelling: str, back_edge: str,
) -> None:
  from tools.architecture.cpp_include_graph import build_edges, is_violation

  files = {
    "src/runtime/composition/reader.cpp": f"#include {spelling}\n",
    "src/core/engine/widget.h": "#pragma once\n",
    "native/kernel/include/echelon_forge/kernel/hash.h": "#pragma once\n",
    "native/kernel/src/hash.cpp": f"#include {back_edge}\n",
  }
  for relative, text in files.items():
    path = tmp_path / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")

  edges = build_edges(src_root=tmp_path / "src", repo_root=tmp_path)
  assert {(edge.from_group, edge.to_group) for edge in edges} == {
    ("runtime_composition", "native_kernel"), ("native_kernel", "core_engine"),
  }
  violations = [edge for edge in edges if is_violation(edge)]
  assert len(violations) == 1
  assert violations[0].from_group == "native_kernel"


@pytest.mark.parametrize("owner", ["runtime/contracts/composition", "runtime/composition"])
@pytest.mark.parametrize("header", ["json", "identity"])
def test_runtime_readers_consume_optional_json_but_core_cannot_depend_on_it(
  tmp_path: Path, owner: str, header: str,
) -> None:
  from tools.architecture.cpp_include_graph import build_edges, is_violation

  files = {
    f"src/{owner}/reader.cpp": f'#include "echelon_forge/kernel/{header}.h"\n',
    f"native/kernel/include/echelon_forge/kernel/{header}.h": "#pragma once\n",
    "native/kernel/src/lifecycle.cpp": f'#include "echelon_forge/kernel/{header}.h"\n',
    "native/kernel/src/identity.cpp": f'#include "echelon_forge/kernel/{header}.h"\n',
  }
  for relative, text in files.items():
    path = tmp_path / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
  edges = build_edges(src_root=tmp_path / "src", repo_root=tmp_path)
  violations = [edge for edge in edges if is_violation(edge)]
  assert len(edges) == 3
  assert len(violations) == 1
  assert (violations[0].from_group, violations[0].to_group) == (
    "native_kernel", "native_kernel_json",
  )


@pytest.mark.parametrize("owner", ["core/engine", "models/physics"])
def test_native_byte_hash_consumers_do_not_gain_lifecycle_or_json_edges(
  tmp_path: Path, owner: str,
) -> None:
  from tools.architecture.cpp_include_graph import build_edges, is_violation

  files = {
    f"src/{owner}/identity.cpp": ''.join(
      f'#include "echelon_forge/kernel/{name}.h"\n'
      for name in ("hash", "lifecycle", "json", "identity")
    ),
    **{f"native/kernel/include/echelon_forge/kernel/{name}.h": "#pragma once\n"
       for name in ("hash", "lifecycle", "json", "identity")},
  }
  for relative, text in files.items():
    path = tmp_path / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
  edges = build_edges(src_root=tmp_path / "src", repo_root=tmp_path)
  assert len(edges) == 4
  assert {edge.included_spelling for edge in edges if is_violation(edge)} == {
    "echelon_forge/kernel/lifecycle.h", "echelon_forge/kernel/json.h",
    "echelon_forge/kernel/identity.h",
  }



def test_native_content_preflight_has_only_the_selected_private_metadata_edge(tmp_path: Path) -> None:
  from tools.architecture.cpp_include_graph import build_edges, is_violation

  paths = ("src/models/core/default_unit_factory_preflight.cpp", "src/models/core/unrelated.cpp")
  headers = ("declarations", "lifecycle", "json")
  for relative in paths:
    path = tmp_path / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(''.join(f'#include "echelon_forge/kernel/{name}.h"\n' for name in headers), encoding="utf-8")
  for name in headers:
    path = tmp_path / f"native/kernel/include/echelon_forge/kernel/{name}.h"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("#pragma once\n", encoding="utf-8")
  edges = build_edges(src_root=tmp_path / "src", repo_root=tmp_path)
  assert len(edges) == len(paths) * len(headers)
  assert {(edge.from_path, edge.included_spelling) for edge in edges if not is_violation(edge)} == {
    (paths[0], "echelon_forge/kernel/declarations.h"),
  }

def test_environment_file_bytes_edge_does_not_expand_model_kernel_access(tmp_path: Path) -> None:
  from tools.architecture.cpp_include_graph import build_edges, is_violation

  files = {
    "src/models/environment/default_environment_model.cpp":
      '#include "echelon_forge/kernel/file_bytes.h"\n'
      '#include "echelon_forge/kernel/lifecycle.h"\n',
    "src/models/environment/other.cpp": '#include "echelon_forge/kernel/file_bytes.h"\n',
    "native/kernel/include/echelon_forge/kernel/file_bytes.h": "#pragma once\n",
    "native/kernel/include/echelon_forge/kernel/lifecycle.h": "#pragma once\n",
  }
  for relative, content in files.items():
    path = tmp_path / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
  edges = build_edges(src_root=tmp_path / "src", repo_root=tmp_path)
  assert len(edges) == 3
  allowed = [edge for edge in edges if not is_violation(edge)]
  assert len(allowed) == 1
  assert allowed[0].from_path == "src/models/environment/default_environment_model.cpp"
  assert allowed[0].to_path == "native/kernel/include/echelon_forge/kernel/file_bytes.h"
