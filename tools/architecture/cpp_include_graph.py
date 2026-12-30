#!/usr/bin/env python3
"""Scan maintained `src/**`, `include/**` and `native/kernel/**` C++ include directions.

This is a pure source-text scanner: it does not require a built `ef_core`/
`ef_py`, and it does not execute any C++ preprocessing. It resolves quoted
and angled include spellings against known project roots: first relative to
the including file's own directory,
then relative to `src/`, the independent public `include/` root or the narrow
kernel public include root. This is a syntactic approximation, not evaluated
target-specific compiler include precedence. Unresolvable includes (such as `<flecs.h>`,
`<spdlog/spdlog.h>`, `<nlohmann/json.hpp>`, and the standard library) are not
project edges and are skipped.

Used by:
- `tests/architecture/governance/test_cpp_include_direction.py` (the I38/T3
  include-direction gate).

Fine-grained groups follow the boundary rules already documented in each
`src/**/README.md` (see
`docs/architecture/standards/simulation_system_architecture_design.md` S15 G2
for the program-level framing).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
SRC_ROOT = REPO_ROOT / "src"

SOURCE_SUFFIXES = {".h", ".hpp", ".hxx", ".cpp", ".cc", ".cxx", ".inc"}

_INCLUDE_PATTERN = re.compile(
  r'^\s*#\s*include\s*(?:"(?P<quoted>[^"]+)"|<(?P<angled>[^>]+)>)'
)

# Ordered most-specific-prefix-first: the first matching entry wins.
_FINE_GROUP_PREFIXES: tuple[tuple[str, str], ...] = (
  ("core/mission/episode/detail", "core_mission_episode_detail"),
  ("core/mission/episode", "core_mission_episode"),
  ("core/mission/runtime", "core_mission_runtime"),
  ("core/mission", "core_mission_runtime"),  # mission/*.md-documented files outside runtime|episode
  ("core/engine", "core_engine"),
  ("core/geometry", "core_geometry"),
  ("core/interfaces", "core_interfaces"),
  ("runtime/compatibility", "runtime_facade"),
  ("runtime/facade", "runtime_facade"),
  ("runtime/providers", "runtime_providers"),
  ("runtime/composition", "runtime_composition"),
  ("runtime/contracts/public", "runtime_contracts_public"),
  ("runtime/contracts/identity_artifacts", "runtime_identity_artifacts"),
  ("runtime/contracts", "runtime_contracts"),
  ("content", "content"),
  ("components", "components"),
  ("models", "models"),
  ("systems", "systems"),
  ("interfaces/python", "interfaces_python"),
  ("gpu", "gpu"),
  ("tools", "tools"),
  ("tests", "tests"),
)


def classify_fine_group(relative_posix_path: str) -> str:
  """Classify a `src/`-relative posix path into a fine-grained group name."""
  if relative_posix_path == "main.cpp":
    return "main"
  for prefix, group in _FINE_GROUP_PREFIXES:
    if relative_posix_path == prefix or relative_posix_path.startswith(prefix + "/"):
      return group
  return "unclassified"


@dataclass(frozen=True)
class IncludeEdge:
  from_path: str  # POSIX path relative to REPO_ROOT
  line: int
  raw_include: str  # e.g. '#include "core/engine/simulation_kernel.h"'
  included_spelling: str  # e.g. "core/engine/simulation_kernel.h"
  to_path: str  # POSIX path relative to REPO_ROOT (resolved)
  from_group: str
  to_group: str

  def fingerprint(self) -> str:
    """Stable (file, line, include-text) identity used by the ratchet allowlist."""
    return f"{self.from_path}:{self.line}:{self.included_spelling}"


def iter_source_files(src_root: Path = SRC_ROOT) -> list[Path]:
  return sorted(
    path
    for path in src_root.rglob("*")
    if path.is_file() and path.suffix in SOURCE_SUFFIXES
  )


def iter_project_files(src_root: Path = SRC_ROOT, repo_root: Path = REPO_ROOT) -> list[Path]:
  return sorted(
    iter_source_files(src_root)
    + iter_source_files(repo_root / "include")
    + iter_source_files(repo_root / "native" / "kernel")
  )


def classify_project_file(path: Path, src_root: Path, repo_root: Path) -> str:
  if path.is_relative_to(src_root):
    return classify_fine_group(path.relative_to(src_root).as_posix())
  public_root = repo_root / "include" / "echelon_forge" / "runtime_contracts"
  if path.is_relative_to(public_root):
    return "runtime_contracts_public"
  kernel_root = repo_root / "native" / "kernel"
  if not path.is_relative_to(kernel_root):
    return "unclassified"
  relative = path.relative_to(kernel_root).as_posix()
  if relative.startswith(("tests/", "consumer/")):
    return "tests"
  if relative in {"include/echelon_forge/kernel/json.h", "src/json.cpp",
                  "include/echelon_forge/kernel/identity.h", "src/identity.cpp"}:
    return "native_kernel_json"
  if relative.startswith(("include/", "src/")):
    return "native_kernel"
  return "unclassified"


def _resolve_include(
  including_file: Path, spelling: str, src_root: Path, repo_root: Path
) -> Path | None:
  for root in (
    including_file.parent, src_root, repo_root / "include",
    repo_root / "native" / "kernel" / "include",
  ):
    candidate = (root / spelling).resolve()
    if candidate.is_relative_to(repo_root) and candidate.is_file():
      return candidate
  return None


def parse_file_includes(path: Path) -> list[tuple[int, str, str | None]]:
  """Return (line_no, raw_line, spelling) for quoted or angled #includes."""
  results: list[tuple[int, str, str | None]] = []
  text = path.read_text(encoding="utf-8", errors="replace")
  for line_no, line in enumerate(text.splitlines(), start=1):
    match = _INCLUDE_PATTERN.match(line)
    if not match:
      continue
    spelling = match.group("quoted") or match.group("angled")
    results.append((line_no, line.strip(), spelling))
  return results


def build_edges(
  files: list[Path] | None = None,
  *,
  src_root: Path = SRC_ROOT,
  repo_root: Path = REPO_ROOT,
) -> list[IncludeEdge]:
  """Build the maintained include-edge list, including the standalone foundation.

  Includes resolving to `src_root`, the independent public include tree or the
  kernel public include root count as
  project edges, with either quote spelling. Third-party/system includes are skipped.

  `src_root`/`repo_root` default to this repository's real `src/` tree, but
  may be overridden (e.g. with a `tmp_path`-backed throwaway tree rooted the
  same way, `<root>/src/...`) so governance tests can exercise the gate
  against a synthetic violation without touching real source files.
  """
  src_root = src_root.resolve()
  repo_root = repo_root.resolve()
  edges: list[IncludeEdge] = []
  for path in files if files is not None else iter_project_files(src_root, repo_root):
    path = path.resolve()
    from_group = classify_project_file(path, src_root, repo_root)
    for line_no, raw_line, spelling in parse_file_includes(path):
      if spelling is None:
        continue
      resolved = _resolve_include(path, spelling, src_root, repo_root)
      if resolved is None:
        continue  # unresolvable quoted include (third-party or generated)
      to_group = classify_project_file(resolved, src_root, repo_root)
      edges.append(
        IncludeEdge(
          from_path=path.relative_to(repo_root).as_posix(),
          line=line_no,
          raw_include=raw_line,
          included_spelling=spelling,
          to_path=resolved.relative_to(repo_root).as_posix(),
          from_group=from_group,
          to_group=to_group,
        )
      )
  return edges


# --- Direction policy -------------------------------------------------------
#
# Per-fine-group allowed target groups, derived directly from the "Allowed" /
# "Forbidden" / "Dependency Direction" sections already documented in each
# `src/**/README.md` (see the I38 registration for the source citations).
# A group may always include its own group; that is implicit and omitted
# below. Any edge whose `to_group` is not in the `from_group`'s allowed set
# (and is not the same group) is a direction violation.
FINE_GROUP_ALLOWED_TARGETS: dict[str, frozenset[str]] = {
  # The independent core has no domain, adapter or optional JSON dependency.
  "native_kernel": frozenset(),
  "native_kernel_json": frozenset({"native_kernel"}),
  # The independent ef_runtime_contracts identity target has no dependency
  # on private DTOs or implementation targets. Its headers and implementation
  # are one owner; tests may consume that owner without granting others access.
  "runtime_contracts_public": frozenset(),
  # The passive artifact owner consumes exactly the independent DTOs and
  # byte/JSON owners. It has no host/facade/engine/provider dependencies.
  "runtime_identity_artifacts": frozenset({"runtime_contracts_public", "native_kernel", "native_kernel_json"}),
  # Pure leaf DTOs: "must not own runtime orchestration logic"; no documented
  # allowance to depend on anything outside its own tree.
  "components": frozenset(),
  # "core/engine and models/core may consume content/. content/ does not
  # depend on core/engine, runtime/facade, or interfaces/python."
  # (components are used by unit_definition.h; core/interfaces is the
  # abstract-contract leaf content is allowed to describe types against.)
  "content": frozenset({"components", "core_interfaces"}),
  # "Model interfaces ... does not provide default implementations." Pure
  # abstraction leaf; may reference components for shared value types.
  # `runtime/contracts` is the T1 DTO-schema-owned vocabulary
  # ("referenced by the facade, engine, Python bindings, and tests");
  # `IEffectsModel`/event-builder/recorder interfaces here declare methods
  # against those schema-owned DTO shapes rather than duplicating fields.
  # `content` supplies the `UnitDefinition` value type referenced by
  # `IUnitFactory`'s signature (`core/engine`, the boundary that calls
  # through this interface, is separately documented as allowed to consume
  # `content/`).
  "core_interfaces": frozenset({"components", "runtime_contracts", "content"}),
  # "Pure C++ query services callable by core/engine or systems/ ... If a
  # query begins to depend on the lifecycle of a specific world owner,
  # ownership should be kept in core/engine" -> geometry must not depend on
  # engine/mission/facade.
  "core_geometry": frozenset({"components", "core_interfaces"}),
  # "This layer may depend on systems/, models/, components/, content/, and
  # core/interfaces. It does not depend on runtime/facade or
  # interfaces/python." core_geometry is a sibling query service engine may
  # call into; runtime_contracts is an explicitly shared DTO leaf ("Types
  # here may be referenced by the facade, engine, ...").
  "core_engine": frozenset(
    {
      "systems",
      "models",
      "components",
      "content",
      "core_interfaces",
      "core_geometry",
      "runtime_contracts",
      "runtime_providers",
    }
  ),
  # "This layer may consume components/command, components/tasking, the
  # public API of core/engine, and mission-related DTOs. It should not
  # depend on runtime/facade or interfaces/python." `core/geometry` is a
  # pure query-service leaf explicitly documented as "callable by
  # core/engine or systems/"; mission runtime kernels (e.g. waypoint/
  # approach shaping) call the same spatial-query leaf engine uses.
  "core_mission_runtime": frozenset(
    {"components", "core_engine", "core_interfaces", "runtime_contracts", "core_geometry"}
  ),
  # "episode/ may depend on runtime/." `episode/detail/` is documented as
  # "internal helpers used only by the episode controller" -- i.e. the
  # controller (`episode/`) is expected to #include its own `detail/`
  # helpers; that is the primary direction the split exists for.
  "core_mission_episode": frozenset(
    {
      "components",
      "core_engine",
      "core_interfaces",
      "runtime_contracts",
      "core_mission_runtime",
      "core_mission_episode_detail",
      "core_geometry",
    }
  ),
  # "episode/detail/ may depend on episode/ and runtime/, but should not
  # become a public cross-layer entry point" (the "not a public entry point"
  # half is a caller-side rule, checked separately).
  "core_mission_episode_detail": frozenset(
    {
      "components",
      "core_engine",
      "core_interfaces",
      "runtime_contracts",
      "core_mission_runtime",
      "core_mission_episode",
      "core_geometry",
    }
  ),
  # "provides capabilities ... to systems/ and core/engine"; "Helpers that
  # depend only on component data and contracts from core/interfaces";
  # content's README explicitly carves out "models/core ... may consume
  # content/". `runtime_contracts` supplies schema-owned capability DTOs
  # (e.g. `platform_capability_contracts.h`) that `default_unit_factory.h`
  # projects typed spawn evidence against (T1 DTO-schema pattern).
  "models": frozenset({"core_interfaces", "components", "content", "runtime_contracts"}),
  # "Code here consumes components/ and models/, and is registered and
  # scheduled by core/engine" -> systems must not depend upward on engine.
  # `runtime_contracts` is the same schema-owned DTO leaf engine/mission are
  # allowed to reference (engagement/lifecycle event contracts here).
  "systems": frozenset({"components", "models", "core_interfaces", "runtime_contracts"}),
  # "stores the stable DTOs shared between runtime/facade and lower-level
  # runtime owners ... must not own world state ... Forbidden: ...Pulling in
  # core/engine/* just for include convenience." Pure leaf; may reference
  # components for shared value types.
  # Read-only composition contracts consume the optional structural reader, not
  # its private backend. The independent kernel core still has no JSON edge.
  "runtime_contracts": frozenset({"components", "native_kernel", "native_kernel_json"}),
  # Runtime admission/lowering uses the real kernel catalog and session. It
  # remains independent of engine, facade, Flecs, models, and bindings.
  "runtime_composition": frozenset({"runtime_contracts", "native_kernel", "native_kernel_json"}),
  # Native provider catalogs are the explicit integration seam between the
  # host-neutral composition kernel and engine/model owners. They may bind
  # admitted native implementations, but do not become a second composition
  # or facade owner.
  "runtime_providers": frozenset(
    {
      "runtime_composition",
      "runtime_contracts",
      "core_engine",
      "core_interfaces",
      "components",
      "models",
      "native_kernel",
    }
  ),
  # "Combined calls to core/engine and core/mission" (Allowed); contracts is
  # the facade's own DTO vocabulary. "Directly including core/engine/* in
  # *_types.h or facade public headers" is prohibited -- that header-scoped
  # refinement is checked by a dedicated existing gate
  # (test_runtime_facade_contract_boundaries.py) and by the header-vs-impl
  # split enforced in this module's report, not by widening this matrix.
  "runtime_facade": frozenset(
    {"runtime_contracts", "core_engine", "core_mission_runtime", "core_mission_episode", "components", "core_interfaces", "gpu", "native_kernel"}
  ),
  # "exposes runtime/facade, required compatibility APIs from core, and the
  # relevant data types to Python." Documented as the outermost consumer;
  # treated as exempt/permissive for the direction gate (see README citation
  # in the governance test and the I38 registration note).
  "interfaces_python": frozenset(
    {
      "runtime_facade",
      "runtime_contracts",
      "runtime_composition",
      "core_engine",
      "core_mission_runtime",
      "core_mission_episode",
      "core_mission_episode_detail",
      "core_geometry",
      "core_interfaces",
      "components",
      "models",
      "systems",
      "content",
      "gpu",
      "native_kernel",
    }
  ),
  # "GPU helpers, batch packet runtime ... must not silently alter the
  # canonical world-step semantics"; links `ef_core` publicly. Treated as an
  # exempt consumer group (like interfaces_python) rather than gated into
  # the engine/mission/facade ring; must not depend on interfaces_python
  # (that direction is never documented and would invert the Python binding
  # boundary).
  "gpu": frozenset(
    {
      "core_engine",
      "core_mission_runtime",
      "core_mission_episode",
      "runtime_facade",
      "runtime_contracts",
      "runtime_composition",
      "components",
      "core_interfaces",
      "content",
      "models",
      "systems",
      "native_kernel",
    }
  ),
  # "development-time utilities ... may call runtime APIs for probing."
  # Exempt consumer; the corresponding "no reverse dependency FROM
  # runtime/facade, core/, or interfaces/python" half is enforced by
  # checking that nothing else targets `tools`.
  "tools": frozenset(
    {
      "core_engine",
      "core_mission_runtime",
      "core_mission_episode",
      "core_mission_episode_detail",
      "runtime_facade",
      "runtime_contracts",
      "runtime_identity_artifacts",
      "components",
      "core_interfaces",
      "core_geometry",
      "content",
      "models",
      "systems",
      "interfaces_python",
      "gpu",
      "native_kernel",
    }
  ),
  # C++ doctest suite: exempt consumer, may reach anywhere (diagnostic path,
  # not a maintained application path; mirrors G1's "test paths are counted
  # but do not increase the maintained metric").
  "tests": frozenset(
    {
      "native_kernel_json",
      "runtime_contracts_public",
      "runtime_identity_artifacts",
      "core_engine",
      "core_mission_runtime",
      "core_mission_episode",
      "core_mission_episode_detail",
      "runtime_facade",
      "runtime_contracts",
      "runtime_composition",
      "components",
      "core_interfaces",
      "core_geometry",
      "content",
      "models",
      "systems",
      "gpu",
      "native_kernel",
    }
  ),
  # `ef_app` standalone local-testing entry point; documented as needing to
  # "include/use SimulationKernel" directly.
  "main": frozenset({"core_engine", "core_mission_runtime", "runtime_facade", "components", "core_interfaces"}),
}

# Groups that must never be the *target* of an edge from any other group
# (i.e. nothing may depend on them): dev tools and the test suite are
# consumers only, never dependencies of maintained code.
NO_INCOMING_MAINTAINED_EDGES: frozenset[str] = frozenset({"tools", "tests"})


def is_violation(edge: IncludeEdge) -> bool:
  if "unclassified" in (edge.from_group, edge.to_group):
    return True
  if edge.from_group == edge.to_group:
    return False
  # Graph/topology and reference-parameter owners hash their exact bytes at the
  # neutral leaf; this does not admit kernel lifecycle or optional JSON into
  # model/engine code. See their boundary READMEs and the native migration scope.
  if edge.from_group in {"core_engine", "models"} and edge.to_path == "native/kernel/include/echelon_forge/kernel/hash.h":
    return False
  # Row 74 moves the existing size-checked raw-file read to the native
  # neutral leaf. Only the actual Environment implementation may select it;
  # no model-wide foundation, schema or lifecycle dependency is granted.
  if (edge.from_path == "src/models/environment/default_environment_model.cpp"
      and edge.to_path == "native/kernel/include/echelon_forge/kernel/file_bytes.h"):
    return False
  # The frozen content preflight cutover selects immutable station metadata
  # only. Keep the declaration dependency private to that implementation TU;
  # arbitrary model code still cannot acquire the declaration/lifecycle API.
  if (edge.from_path == "src/models/core/default_unit_factory_preflight.cpp"
      and edge.to_path == "native/kernel/include/echelon_forge/kernel/declarations.h"):
    return False
  # The selected catalog owner reuses structural JSON, byte facts and finite
  # declaration/recursive-materialization mechanics below all domain layers.
  # This does not admit kernel lifecycle or a general content/runtime dependency.
  catalog_foundation_edges = {
    "src/content/unit_catalog.cpp": {"declarations.h", "file_bytes.h", "hash.h", "json.h"},
    "src/content/unit_definition_loader.cpp": {"declarations.h", "graph.h"},
  }
  if (edge.to_path.startswith("native/kernel/include/echelon_forge/kernel/")
      and edge.to_path.rsplit("/", 1)[-1] in catalog_foundation_edges.get(edge.from_path, set())):
    return False
  # The actual Native facade issues public host, incarnation, world and
  # admitted entity identities. Permit the selected identity vocabulary only
  # at the actual facade entry point. Shared batch/backend DTOs must not pull
  # public identity headers into otherwise independent compilation targets.
  if (edge.from_path == "src/runtime/facade/runtime_facade.h"
      and edge.to_path == "include/echelon_forge/runtime_contracts/runtime_identity.h"):
    return False
  if edge.to_group in NO_INCOMING_MAINTAINED_EDGES and edge.from_group not in NO_INCOMING_MAINTAINED_EDGES:
    return True
  allowed = FINE_GROUP_ALLOWED_TARGETS.get(edge.from_group)
  if allowed is None:
    return True  # unclassified from-group: fail closed
  return edge.to_group not in allowed


__all__ = tuple(name for name in globals() if not name.startswith("_"))
