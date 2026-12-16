"""Repository CLI for runtime composition evidence."""

from __future__ import annotations

import argparse
from pathlib import Path
import sys
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
if __package__ in (None, ""):
  sys.path.insert(0, str(REPO_ROOT))

from python.simulation.composition import evidence, projection


FIXTURES = REPO_ROOT / "tests/architecture/composition/fixtures"
REQUEST_PATH = FIXTURES / "default_runtime_composition_request.v1.json"
LOCK_PATH = FIXTURES / "default_admitted_catalog_lock.v1.json"
PROJECTION_PATH = FIXTURES / "default_runtime_profile_projection.v1.json"
BACKEND_REQUEST_PATH = FIXTURES / "default_backend_provider_request.v1.json"
RESOLVED_PATH = FIXTURES / "default_compatibility_manifest.resolved.json"
EVIDENCE_PATH = FIXTURES / "default_runtime_composition_evidence.v1.json"
INVALID_MATRIX_PATH = FIXTURES / "invalid_runtime_composition_evidence_matrix.v1.json"
SCHEMA_PATH = REPO_ROOT / (
  "src/runtime/contracts/composition/runtime_composition_evidence.v1.schema.json"
)
GENERATED_HEADER_PATH = REPO_ROOT / (
  "src/runtime/contracts/composition/runtime_composition_evidence.v1.generated.h"
)
REGISTRY_PATH = REPO_ROOT / "src/core/engine/system_contribution_registry_rows.inc"


def _read(path: Path) -> dict[str, Any]:
  return projection.parse_request_json(path.read_text(encoding="utf-8"))


def _inputs() -> tuple[dict[str, Any], ...]:
  return tuple(
    _read(path)
    for path in (REQUEST_PATH, LOCK_PATH, PROJECTION_PATH, BACKEND_REQUEST_PATH, RESOLVED_PATH)
  )


def main() -> int:
  parser = argparse.ArgumentParser()
  parser.add_argument("command", choices=("generate", "check", "validate"))
  parser.add_argument("--evidence", type=Path, default=EVIDENCE_PATH)
  args = parser.parse_args()
  if args.command in {"generate", "check"}:
    from tools.maintenance.runtime_composition_artifacts import main as artifacts_main
    return artifacts_main([args.command])
  try:
    issues = evidence.validate_evidence(_read(args.evidence), *_inputs(), registry_source=REGISTRY_PATH.read_text(encoding="utf-8"))
  except (OSError, UnicodeError, ValueError, RecursionError) as error:
    print(f"evidence.input_error: {error}", file=sys.stderr)
    return 1
  for issue in issues:
    print(f"{issue.code}@{issue.path}: {issue.detail}", file=sys.stderr)
  return 1 if issues else 0


if __name__ == "__main__":
  raise SystemExit(main())
