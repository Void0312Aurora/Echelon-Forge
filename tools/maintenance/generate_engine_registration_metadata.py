"""Generate the installable view of engine-owned contribution metadata."""

from __future__ import annotations

from pathlib import Path

from python.simulation.composition.registry_metadata import (
  RegistryMetadata,
  parse_registry_metadata,
  render_registry_metadata,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
REGISTRY_SOURCE_PATH = REPO_ROOT / "src/core/engine/system_contribution_registry_rows.inc"
OUTPUT_PATH = REPO_ROOT / "python/simulation/composition/_native_registry_metadata_generated.py"


def checked_registry_metadata() -> RegistryMetadata:
  """Read declarations and reject stale packaged metadata at maintenance entry."""
  metadata = parse_registry_metadata(REGISTRY_SOURCE_PATH.read_text(encoding="utf-8"))
  expected = render_registry_metadata(metadata).encode("utf-8")
  if not OUTPUT_PATH.is_file() or OUTPUT_PATH.read_bytes() != expected:
    raise ValueError("stale engine registration metadata; run the Runtime artifact graph generator")
  return metadata


if __name__ == "__main__":
    raise SystemExit(
        "Standalone renderer retired. Use python -m tools.maintenance.runtime_composition_artifacts generate or check."
    )
