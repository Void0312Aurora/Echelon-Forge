"""Source readers shared by the runtime facade boundary checks."""

from __future__ import annotations

from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
RUNTIME_CONTRACTS = REPO_ROOT / "src" / "runtime" / "contracts"
RUNTIME_FACADE = REPO_ROOT / "src" / "runtime" / "facade"
CORE_SRC = REPO_ROOT / "src" / "core"
RUNTIME_FACADE_SOURCE_FILES = (
  RUNTIME_FACADE / "runtime_facade_world_setup.cpp",
  RUNTIME_FACADE / "runtime_facade_config.cpp",
  RUNTIME_FACADE / "runtime_facade_query.cpp",
  RUNTIME_FACADE / "runtime_facade_command_api.cpp",
  RUNTIME_FACADE / "runtime_facade_packet.cpp",
  RUNTIME_FACADE / "runtime_facade.cpp",
  RUNTIME_FACADE / "runtime_facade_internal.h",
)


def runtime_bindings_source_text() -> str:
  """Join the decomposed runtime bindings in registration order."""
  from tests.architecture.structural_boundaries.helpers import bindings_runtime_text

  return bindings_runtime_text()


def runtime_facade_source_text() -> str:
  return "\n".join(
    path.read_text(encoding="utf-8") for path in RUNTIME_FACADE_SOURCE_FILES
  )


__all__ = tuple(name for name in globals() if not name.startswith("__"))
