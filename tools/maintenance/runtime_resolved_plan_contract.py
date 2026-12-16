"""Repository CLI for closed resolved execution plans."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any
import sys

REPO_ROOT = Path(__file__).resolve().parents[2]
if __package__ in (None, ""):
  sys.path.insert(0, str(REPO_ROOT))

from python.simulation.composition import plan
from python.simulation.composition.manifest import canonical_json_bytes

BACKEND_SCHEMA_PATH = REPO_ROOT / "src/runtime/contracts/composition/runtime_backend_provider_request.v1.schema.json"
SCHEMA_PATH = REPO_ROOT / "src/runtime/contracts/composition/resolved_execution_plan.v1.schema.json"
GENERATED_HEADER_PATH = REPO_ROOT / "src/runtime/contracts/composition/resolved_execution_plan.v1.generated.h"
FIXTURE_DIR = REPO_ROOT / "tests/architecture/composition/fixtures"
DEFAULT_OUTPUT = FIXTURE_DIR / "default_resolved_execution_plan.v1.json"


def _read(path: Path) -> dict[str, Any]:
  return json.loads(path.read_text(encoding="utf-8"))


def _default_inputs() -> tuple[dict[str, Any], ...]:
  return tuple(_read(FIXTURE_DIR / name) for name in (
    "default_runtime_composition_request.v1.json",
    "default_admitted_catalog_lock.v1.json",
    "default_runtime_profile_projection.v1.json",
    "default_backend_provider_request.v1.json",
    "default_compatibility_manifest.requested.json",
    "default_compatibility_manifest.resolved.json",
  ))


def main(argv: list[str] | None = None) -> int:
  parser = argparse.ArgumentParser()
  parser.add_argument("command", choices=("generate", "validate"))
  parser.add_argument("--plan", type=Path, default=DEFAULT_OUTPUT)
  args = parser.parse_args(argv)
  if args.command == "generate" and args.plan.resolve() == DEFAULT_OUTPUT.resolve():
    from tools.maintenance.runtime_composition_artifacts import main as artifacts_main
    return artifacts_main(["generate"])
  inputs = _default_inputs()
  if args.command == "generate":
    value = plan.build_closed_plan(*inputs)
    args.plan.write_bytes(canonical_json_bytes(value))
    print(value["plan_sha256"])
    return 0
  value = _read(args.plan)
  # Optional structural validation belongs to the repository CLI/test boundary.
  import jsonschema

  jsonschema.Draft202012Validator(plan.plan_schema()).validate(value)
  plan.validate_closed_plan(value, *inputs)
  print(value["plan_sha256"])
  return 0


if __name__ == "__main__":
  raise SystemExit(main())
