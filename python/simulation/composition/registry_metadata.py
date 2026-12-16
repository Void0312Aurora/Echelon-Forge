"""Structural projection of the engine-owned registration declaration rows.

Native type/function tokens are consumed only by the engine registrar. They
are verified as row syntax during projection, not offered as a Python
execution registry. This owner accepts source text, never locates source files.
"""

from __future__ import annotations

import re
from typing import NamedTuple

from python.simulation.composition.contract_shapes import duplicate_ordinals


class ComponentRegistration(NamedTuple):
  component_id: str
  registration_id: str


class KernelRegistration(NamedTuple):
  contribution_id: str
  stage_id: str
  stage_order: int


class SystemRegistration(NamedTuple):
  contribution_id: str
  registration_factory_id: str
  domain: str
  stage_id: str
  stage_order: int
  after_contribution_id: str


class RegistryMetadata(NamedTuple):
  default_components: tuple[ComponentRegistration, ...]
  kernel_systems: tuple[KernelRegistration, ...]
  default_systems: tuple[SystemRegistration, ...]
  reference_components: tuple[ComponentRegistration, ...]
  reference_systems: tuple[SystemRegistration, ...]


class RegistryCensusError(ValueError):
  """Missing, malformed or changed registry declarations require owner review."""


_MACRO_NAMES = (
  "EF_DEFAULT_COMPONENT_CONTRIBUTIONS",
  "EF_KERNEL_SYSTEM_CONTRIBUTIONS",
  "EF_DEFAULT_SYSTEM_CONTRIBUTIONS",
  "EF_REFERENCE_COMPONENT_CONTRIBUTIONS",
  "EF_REFERENCE_SYSTEM_CONTRIBUTIONS",
)
# The restricted row format is intentional: reject unsupported syntax instead
# of partially matching a declaration and silently losing an engine row.
_CPP_NAME = r"[A-Za-z_]\w*(?:::[A-Za-z_]\w*)*"
_STRING = r'"([A-Za-z0-9_.:/-]+)"'
_OPTIONAL_STRING = r'"([A-Za-z0-9_.:/-]*)"'
_ORDER = r"(0|[1-9][0-9]*)"
_COMPONENT = re.compile(
  r"\s*X\(\s*" + _CPP_NAME + r",\s*" + _STRING + r",\s*" + _STRING + r"\s*\)"
)
_KERNEL = re.compile(
  r"\s*X\(\s*" + r",\s*".join((_STRING, _STRING, _ORDER, _CPP_NAME)) + r"\s*\)"
)
_SYSTEM = re.compile(
  r"\s*X\(\s*" + r",\s*".join(
    (_STRING, _STRING, _STRING, _STRING, _ORDER, _OPTIONAL_STRING, _CPP_NAME)
  ) + r"\s*\)"
)


def _rows(body: str, pattern: re.Pattern[str], name: str) -> list[tuple[str, ...]]:
  rows = []
  while body.strip():
    match = pattern.match(body)
    if match is None:
      raise RegistryCensusError(f"malformed native contribution row in {name}: {body.strip()[:120]}")
    rows.append(match.groups())
    body = body[match.end():]
  return rows


def _unique(rows: tuple, field_index: int, name: str) -> None:
  if duplicate_ordinals(rows, key=lambda row: row[field_index]):
    raise RegistryCensusError(f"duplicate native contribution metadata identifier in {name}")


def parse_registry_metadata(source: str) -> RegistryMetadata:
  """Parse all five declarative macros, preserving actual registration order."""
  declarations = {}
  # The engine declaration file contains only comments, whitespace and these
  # macros. The row grammar checks the entirety of each line-spliced macro.
  for line in re.sub(r"\\\r?\n", "", source).splitlines():
    if not line.strip() or line.lstrip().startswith("//"):
      continue
    match = re.fullmatch(r"#define\s+(\w+)\(X\)\s*(.*)", line)
    if match is None:
      raise RegistryCensusError("expected exactly the five owner macros in the registry declaration")
    name, body = match.groups()
    if name not in _MACRO_NAMES or name in declarations:
      raise RegistryCensusError("expected exactly the five owner macros in the registry declaration")
    declarations[name] = body
  if set(declarations) != set(_MACRO_NAMES):
    raise RegistryCensusError("expected exactly the five owner macros in the registry declaration")

  def components(name: str) -> tuple[ComponentRegistration, ...]:
    return tuple(ComponentRegistration(*row) for row in _rows(declarations[name], _COMPONENT, name))

  def kernel(name: str) -> tuple[KernelRegistration, ...]:
    return tuple(KernelRegistration(id_, stage, int(order)) for id_, stage, order in
                 _rows(declarations[name], _KERNEL, name))

  def systems(name: str) -> tuple[SystemRegistration, ...]:
    return tuple(SystemRegistration(id_, factory, domain, stage, int(order), after)
                 for id_, factory, domain, stage, order, after in
                 _rows(declarations[name], _SYSTEM, name))

  metadata = RegistryMetadata(
    components(_MACRO_NAMES[0]),
    kernel(_MACRO_NAMES[1]),
    systems(_MACRO_NAMES[2]),
    components(_MACRO_NAMES[3]),
    systems(_MACRO_NAMES[4]),
  )
  default_census = tuple(len(rows) for rows in metadata[:3])
  if default_census != (94, 3, 37):
    raise RegistryCensusError(
      f"registry census is {default_census[0]} components, {default_census[1]} kernel systems "
      f"and {default_census[2]} resolved systems; the recorded census is 94 components, "
      "3 kernel systems and 37 resolved systems. Review the owner declaration and "
      "census pin, then use the maintained artifact graph: "
      "python -S -B -m tools.maintenance.runtime_composition_artifacts generate; "
      "verify with the corresponding check command "
      "(docs/architecture/standards/runtime_composition_baseline.md)."
    )
  reference_census = (len(metadata.reference_components), len(metadata.reference_systems))
  if reference_census != (7, 6):
    raise RegistryCensusError(
      f"reference registry census is {reference_census[0]} components and "
      f"{reference_census[1]} systems; the recorded census is 7 components and 6 systems."
    )
  all_components = metadata.default_components + metadata.reference_components
  all_systems = metadata.default_systems + metadata.reference_systems
  _unique(all_components, 0, "components")
  _unique(all_components, 1, "component registrations")
  _unique(all_systems, 0, "systems")
  _unique(metadata.kernel_systems, 0, "kernel systems")
  return metadata


def render_registry_metadata(metadata: RegistryMetadata) -> str:
  """Deterministic source for installed, immutable structural registry metadata."""
  lines = [
    '"""Generated structural metadata; edit the engine declaration, not this file."""',
    "# Generated by tools/maintenance/generate_engine_registration_metadata.py",
    "from python.simulation.composition.registry_metadata import (",
    "  ComponentRegistration,",
    "  KernelRegistration,",
    "  RegistryMetadata,",
    "  SystemRegistration,",
    ")",
    "",
    "REGISTRY_METADATA = RegistryMetadata(",
  ]
  for name, rows in zip(metadata._fields, metadata, strict=True):
    lines.append(f"  {name}=(")
    for row in rows:
      # Emit primitive values in a named immutable record. The generator does
      # not need to import or evaluate any C++ symbols.
      arguments = ", ".join(repr(value) for value in row)
      lines.append(f"    {type(row).__name__}({arguments}),")
    lines.append("  ),")
  lines.append(")")
  return "\n".join(lines) + "\n"
