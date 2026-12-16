"""Repository CLI for the owner-admitted runtime profile projection."""

from __future__ import annotations

import argparse
from pathlib import Path
import sys

REPO_ROOT = Path(__file__).resolve().parents[2]
if __package__ in (None, ""):
  sys.path.insert(0, str(REPO_ROOT))

from python.simulation.composition import profile, projection

PROJECTION_FIXTURE_PATH = REPO_ROOT / (
  "tests/architecture/composition/fixtures/default_runtime_profile_projection.v1.json"
)
PROJECTION_SCHEMA_PATH = REPO_ROOT / (
  "src/runtime/contracts/composition/runtime_profile_projection.v1.schema.json"
)
INVALID_MATRIX_PATH = REPO_ROOT / (
  "tests/architecture/composition/fixtures/invalid_profile_projection_matrix.v1.json"
)


def main(argv: list[str] | None = None) -> int:
  parser = argparse.ArgumentParser()
  parser.add_argument("command", choices=("generate", "validate"))
  parser.add_argument("--projection", type=Path)
  args = parser.parse_args(argv)
  if args.command == "generate":
    from tools.maintenance.runtime_composition_artifacts import main as artifacts_main
    return artifacts_main(["generate"])
  if args.projection is None:
    raise SystemExit("validate requires --projection")
  fixture_dir = REPO_ROOT / "tests/architecture/composition/fixtures"
  try:
    value = projection.parse_request_json(args.projection.read_text(encoding="utf-8"))
    request = projection.parse_request_json((fixture_dir / "default_runtime_composition_request.v1.json").read_text(encoding="utf-8"))
    lock = projection.parse_request_json((fixture_dir / "default_admitted_catalog_lock.v1.json").read_text(encoding="utf-8"))
    requested = projection.parse_request_json((fixture_dir / "default_compatibility_manifest.requested.json").read_text(encoding="utf-8"))
    resolved = projection.parse_request_json((fixture_dir / "default_compatibility_manifest.resolved.json").read_text(encoding="utf-8"))
  except (OSError, UnicodeError, ValueError, RecursionError) as error:
    print(f"profile.input_error: {error}", file=sys.stderr)
    return 1
  issues = profile.validate_profile_projection(value, request, lock, requested, resolved)
  if issues:
    for issue in issues:
      print(f"{issue.code}@{issue.path}: {issue.detail}")
    return 1
  print(value["projection_sha256"])
  return 0


if __name__ == "__main__":
  raise SystemExit(main())
