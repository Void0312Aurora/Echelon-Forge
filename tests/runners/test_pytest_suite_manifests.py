from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from python.testing.suite_manifest import resolve_pytest_entry
from tools.runners import run_scenario_contract


REPO_ROOT = Path(__file__).resolve().parents[2]
PYTEST_SUITE_MANIFESTS = (
  REPO_ROOT / "tests" / "smoke" / "ci_smoke_suite.json",
)
CONTRACT_SUITE_MANIFESTS = (
  REPO_ROOT / "tests" / "smoke" / "ci_contract_suite.json",
)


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
