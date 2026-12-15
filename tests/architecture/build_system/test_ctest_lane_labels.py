from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest


REPO_ROOT = Path(__file__).resolve().parents[3]


def _configured_build() -> Path | None:
  candidates: list[Path] = []
  configured = os.environ.get("CMO_BUILD_DIR")
  if configured:
    path = Path(configured)
    path = path if path.is_absolute() else REPO_ROOT / path
    if not (path / "CTestTestfile.cmake").is_file():
      raise FileNotFoundError(f"CMO_BUILD_DIR has no configured CTest inventory: {path}")
    return path
  candidates.extend(
    REPO_ROOT / name
    for name in ("build-workshop", "build-long-horizon-p5c-shared", "build")
  )
  for candidate in candidates:
    path = candidate if candidate.is_absolute() else REPO_ROOT / candidate
    if (path / "CTestTestfile.cmake").is_file():
      return path
  return None


def test_explicit_ctest_build_does_not_fall_back_to_a_discovered_build(
  monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
  fallback = tmp_path / "build-workshop"
  fallback.mkdir()
  (fallback / "CTestTestfile.cmake").touch()
  monkeypatch.setitem(globals(), "REPO_ROOT", tmp_path)
  monkeypatch.setenv("CMO_BUILD_DIR", "missing-build")
  with pytest.raises(FileNotFoundError, match="CMO_BUILD_DIR has no configured CTest inventory"):
    _configured_build()


def test_explicit_ctest_build_resolves_relative_to_repository(
  monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
  selected = tmp_path / "selected-build"
  selected.mkdir()
  (selected / "CTestTestfile.cmake").touch()
  monkeypatch.setitem(globals(), "REPO_ROOT", tmp_path)
  monkeypatch.setenv("CMO_BUILD_DIR", "selected-build")
  assert _configured_build() == selected


def _ctest_inventory(*selection: str) -> list[dict[str, object]]:
  build = _configured_build()
  ctest = shutil.which("ctest")
  if build is None or ctest is None:
    pytest.skip("a configured CTest build and ctest executable are required")
  result = subprocess.run(
    [ctest, "--test-dir", str(build), "-N", "-C", "Release", "--show-only=json-v1", *selection],
    cwd=REPO_ROOT,
    capture_output=True,
    text=True,
    check=False,
  )
  assert result.returncode == 0, f"ctest inventory failed:\n{result.stdout}\n{result.stderr}"
  payload = json.loads(result.stdout)
  tests = payload.get("tests")
  assert isinstance(tests, list) and tests, "configured CTest inventory is empty"
  return [row for row in tests if isinstance(row, dict)]


def _labels(row: dict[str, object]) -> set[str]:
  labels: set[str] = set()
  properties = row.get("properties", [])
  for item in properties if isinstance(properties, list) else []:
    if not isinstance(item, dict) or item.get("name") != "LABELS":
      continue
    value = item.get("value")
    if isinstance(value, list):
      labels.update(str(label) for label in value)
    elif value is not None:
      labels.add(str(value))
  return labels


@pytest.mark.static_check
def test_reference_physics_qualification_entries_do_not_repeat_release_aggregate() -> None:
  inventory = {str(row["name"]): row for row in _ctest_inventory()}
  aggregate = inventory["ef_test_all"]
  assert aggregate["command"]
  for name in ("reference_physics_admission", "reference_physics_execution"):
    focused = inventory[name]
    labels = _labels(focused)
    assert "qualification" in labels
    assert "release" not in labels
    assert focused["command"][0] == aggregate["command"][0]
    assert any(str(arg).startswith("--test-suite=") for arg in focused["command"][1:])


@pytest.mark.static_check
def test_nightly_coverage_selects_aggregate_and_independent_kernel_suites() -> None:
  _ctest_inventory()  # Keep the existing unavailable-build skip/error contract.
  build = _configured_build()
  assert build is not None
  cache = (build / "CMakeCache.txt").read_text(encoding="utf-8").splitlines()
  expected = {"ef_test_all"}
  if "EF_KERNEL_BUILD_TESTS:BOOL=ON" in cache:
    expected.add("kernel_core")
    if "EF_KERNEL_WITH_JSON:BOOL=ON" in cache:
      expected.add("kernel_json")
  selected = _ctest_inventory(
    "-L", "nightly", "-R", "^(ef_test_all|kernel_core|kernel_json)$",
  )
  assert {str(row["name"]) for row in selected} == expected
  commands = []
  for row in selected:
    assert row.get("command"), f"build the coverage test executable for {row['name']} first"
    assert Path(row["command"][0]).is_file()
    assert not any(str(arg).startswith("--test-suite=") for arg in row["command"][1:])
    commands.append(row["command"][0])
    if row["name"] != "ef_test_all":
      assert {"fast", "nightly", "native", "kernel"} <= _labels(row)
  assert len(set(commands)) == len(expected), "coverage must execute each independent suite"
