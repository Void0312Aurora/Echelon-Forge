#!/usr/bin/env python3
"""Repository CLI I/O for the Runtime request and catalog-lock owner."""
from __future__ import annotations

import argparse
from pathlib import Path
import sys

REPO_ROOT = Path(__file__).resolve().parents[2]
if __package__ in (None, ""):
  sys.path.insert(0, str(REPO_ROOT))

from python.simulation.composition import projection


REQUEST_SCHEMA_PATH = REPO_ROOT / (
  "src/runtime/contracts/composition/runtime_composition_request.v1.schema.json"
)
LOCK_SCHEMA_PATH = REPO_ROOT / (
  "src/runtime/contracts/composition/admitted_catalog_lock.v1.schema.json"
)
AUTHORITY_SCHEMA_PATH = REPO_ROOT / (
  "src/runtime/contracts/composition/owner_authority_registry.v1.schema.json"
)
REQUEST_FIXTURE_PATH = REPO_ROOT / (
  "tests/architecture/composition/fixtures/default_runtime_composition_request.v1.json"
)
LOCK_FIXTURE_PATH = REPO_ROOT / (
  "tests/architecture/composition/fixtures/default_admitted_catalog_lock.v1.json"
)
AUTHORITY_FIXTURE_PATH = REPO_ROOT / (
  "tests/architecture/composition/fixtures/owner_authority_registry.v1.json"
)
INVALID_MATRIX_PATH = REPO_ROOT / (
  "tests/architecture/composition/fixtures/invalid_projection_matrix.v1.json"
)

def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
  parser = argparse.ArgumentParser(description=__doc__)
  parser.add_argument("command", choices=("generate", "validate"))
  parser.add_argument("--request", type=Path)
  parser.add_argument("--lock", type=Path)
  return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
  args = parse_args(argv)
  if args.command == "generate":
    from tools.maintenance.runtime_composition_artifacts import main as artifacts_main
    return artifacts_main(["generate"])
  if args.request is None or args.lock is None:
    raise SystemExit("validate requires --request and --lock")
  try:
    request = projection.parse_request_json(args.request.read_text(encoding="utf-8"))
    lock = projection.parse_request_json(args.lock.read_text(encoding="utf-8"))
  except (OSError, UnicodeError, ValueError, RecursionError) as error:
    print(f"projection.input_error: {error}")
    return 2
  issues = projection.validate_request(request) + projection.validate_catalog_lock(lock, request=request)
  if issues:
    for issue in sorted(issues):
      print(f"{issue.code}@{issue.path}: {issue.detail}")
    return 1
  print(projection.request_identity(request))
  print(projection.catalog_lock_identity(lock))
  return 0


if __name__ == "__main__":
  raise SystemExit(main())
