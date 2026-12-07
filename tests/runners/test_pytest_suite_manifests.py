from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any

from python.testing.suite_manifest import resolve_pytest_entry
from tools.runners import run_scenario_contract


REPO_ROOT = Path(__file__).resolve().parents[2]
PYTEST_SUITE_MANIFESTS = (
  REPO_ROOT / "tests" / "smoke" / "ci_smoke_suite.json",
  REPO_ROOT / "tests" / "suites" / "architecture_guard_suite.json",
)
CONTRACT_SUITE_MANIFESTS = (
  REPO_ROOT / "tests" / "smoke" / "ci_contract_suite.json",
)
ARCHITECTURE_GUARD_SUITE = PYTEST_SUITE_MANIFESTS[1]


def _load_json(path: Path) -> dict[str, Any]:
  data = json.loads(path.read_text(encoding="utf-8"))
  assert isinstance(data, dict), f"{path} must contain a JSON object"
  return data


def test_pytest_suite_manifest_entries_resolve_to_existing_base_paths() -> None:
  for manifest_path in PYTEST_SUITE_MANIFESTS:
    suite = _load_json(manifest_path)
    entries = suite.get("paths")
    assert isinstance(entries, list) and entries, f"{manifest_path} has no paths"
    for entry in entries:
      assert isinstance(entry, str) and entry.strip(), (
        f"{manifest_path} contains an invalid pytest entry: {entry!r}"
      )
      check_path = resolve_pytest_entry(entry, REPO_ROOT).check_path
      assert Path(check_path).exists(), (
        f"{manifest_path} contains a stale pytest entry: {entry}"
      )


def test_execution_manifests_declare_owner_failure_audience_and_execution_strategy() -> None:
  for manifest_path in (*PYTEST_SUITE_MANIFESTS, *CONTRACT_SUITE_MANIFESTS):
    suite = _load_json(manifest_path)
    for key in ("owner", "failure_audience", "execution_strategy"):
      value = suite.get(key)
      assert isinstance(value, str) and value.strip(), (
        f"{manifest_path} must declare a non-empty {key}"
      )


def test_contract_suite_manifest_entries_resolve_to_existing_specs() -> None:
  for manifest_path in CONTRACT_SUITE_MANIFESTS:
    specs = run_scenario_contract._load_suite_specs(
      manifest_path.relative_to(REPO_ROOT).as_posix(),
      str(REPO_ROOT),
    )
    assert specs, f"{manifest_path} has no specs"
    for spec_path in specs:
      assert Path(spec_path).exists(), (
        f"{manifest_path} contains a stale contract spec entry: {spec_path}"
      )


def test_no_capitalized_archive_dir_under_contracts() -> None:
  assert not (REPO_ROOT / "tests" / "contracts" / "Archive").exists()


def test_ci_smoke_owns_rfc_static_admission_negative_fixtures() -> None:
  suite = _load_json(PYTEST_SUITE_MANIFESTS[0])
  entries = suite["paths"]
  assert "tests/smoke/test_rfc_static_admission.py" in entries
  controls = suite["control_lifecycle"]["controls"]
  control = next(item for item in controls if item["id"] == "rfc_static_admission_smoke")
  assert "tests/smoke/test_rfc_static_admission.py" in control["coverage"]
  assert "tests/suites/architecture_guard_suite.json" in control["coverage"]


def test_ci_smoke_uses_explicit_files_or_nodeids_not_directories() -> None:
  entries = _load_json(PYTEST_SUITE_MANIFESTS[0])["paths"]
  directory_entries = []
  for entry in entries:
    check_path = resolve_pytest_entry(entry, REPO_ROOT).check_path
    if Path(check_path).is_dir():
      directory_entries.append(entry)

  assert not directory_entries, (
    "ci smoke should list explicit files or nodeids so new tests are not "
    f"promoted accidentally: {directory_entries}"
  )


def _architecture_test_files() -> set[str]:
  return {
    path.relative_to(REPO_ROOT).as_posix()
    for path in (REPO_ROOT / "tests" / "architecture").rglob("test_*.py")
  }


def _tier_suite_paths(manifest_path: Path) -> list[str]:
  """Load a tier manifest's paths and reject duplicate entries up front."""
  paths = _load_json(manifest_path)["paths"]
  duplicates = sorted(
    entry for entry, count in Counter(paths).items() if count > 1
  )
  assert not duplicates, (
    f"{manifest_path} lists duplicate entries: {duplicates}"
  )
  return paths


def test_architecture_tier_suites_partition_the_architecture_test_files() -> None:
  guard = set(_tier_suite_paths(ARCHITECTURE_GUARD_SUITE))

  missing = _architecture_test_files() - guard
  assert not missing, (
    "every tests/architecture test file must be listed in architecture_guard_suite.json: "
    f"{sorted(missing)}"
  )

  stale = guard - _architecture_test_files()
  assert not stale, f"architecture_guard_suite.json contains stale entries: {sorted(stale)}"
