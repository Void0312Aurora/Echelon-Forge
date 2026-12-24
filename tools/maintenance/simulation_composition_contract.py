#!/usr/bin/env python3
"""Repository CLI for the Runtime-owned simulation composition manifest."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys


REPO_ROOT = Path(__file__).resolve().parents[2]
if __package__ in (None, ""):
  sys.path.insert(0, str(REPO_ROOT))

from echelon_forge_sdk.composition.identity import reject_duplicate_json_pairs
from python.simulation.composition import manifest as contract


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
  parser = argparse.ArgumentParser(description=__doc__)
  parser.add_argument(
    "command",
    choices=("schema", "fixtures", "check", "validate", "resolve"),
  )
  parser.add_argument("--manifest", type=Path)
  return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
  args = parse_args(argv)
  if args.command in {"schema", "fixtures", "check"}:
    from tools.maintenance.runtime_composition_artifacts import main as artifacts_main
    return artifacts_main(["check" if args.command == "check" else "generate"])
  if args.manifest is None:
    raise SystemExit("--manifest is required for validate/resolve")
  try:
    manifest = json.loads(args.manifest.read_text(encoding="utf-8"), object_pairs_hook=reject_duplicate_json_pairs, parse_float=lambda value: (_ for _ in ()).throw(ValueError(f"noncanonical number {value}")))
  except (OSError, UnicodeError, ValueError, RecursionError) as exc:
    print(
      contract.pretty_json_text(
        {
          "valid": False,
          "issues": [
            contract.ValidationIssue("composition.invalid_json_type", "$", str(exc)).to_dict()
          ],
        }
      ),
      end="",
    )
    return 1
  if args.command == "validate":
    issues = contract.validate_manifest(manifest)
    print(contract.pretty_json_text({"valid": not issues, "issues": [row.to_dict() for row in issues]}), end="")
    return 1 if issues else 0
  if args.command == "resolve":
    try:
      resolved = contract.resolve_manifest(manifest)
    except contract.ContractError as exc:
      print(contract.pretty_json_text({"valid": False, "issues": [row.to_dict() for row in exc.issues]}), end="")
      return 1
    print(contract.pretty_json_text(resolved), end="")
    return 0
  raise AssertionError(args.command)


if __name__ == "__main__":
  sys.exit(main())
