from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest


REPO_ROOT = Path(__file__).resolve().parents[3]
PRIMARY_LANES = {"fast", "qualification", "nightly", "release", "research"}


def _configured_build() -> Path | None:
  candidates: list[Path] = []
  configured = os.environ.get("CMO_BUILD_DIR")
  if configured:
    candidates.append(Path(configured))
  candidates.extend(
    REPO_ROOT / name
    for name in ("build-workshop", "build-long-horizon-p5c-shared", "build")
  )
  for candidate in candidates:
    path = candidate if candidate.is_absolute() else REPO_ROOT / candidate
    if (path / "CTestTestfile.cmake").is_file():
      return path
  return None


def _ctest_inventory() -> list[dict[str, object]]:
  build = _configured_build()
  ctest = shutil.which("ctest")
  if build is None or ctest is None:
    pytest.skip("a configured CTest build and ctest executable are required")
  result = subprocess.run(
    [ctest, "--test-dir", str(build), "-N", "-C", "Release", "--show-only=json-v1"],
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


def test_every_native_ctest_entry_declares_one_primary_lane() -> None:
  tests = _ctest_inventory()
  assert tests
  missing: list[str] = []
  invalid: list[tuple[str, list[str]]] = []
  for row in tests:
    name = str(row.get("name", ""))
    labels = _labels(row)
    if not labels & PRIMARY_LANES:
      missing.append(name)
    if not labels:
      invalid.append((name, sorted(labels)))
  assert not missing, f"CTest entries without a primary lane label: {missing}"
  assert not invalid, f"CTest entries without labels: {invalid}"


def test_native_lane_labels_cover_the_declared_lane_audiences() -> None:
  tests = _ctest_inventory()
  labels: set[str] = set()
  for row in tests:
    labels.update(_labels(row))
  assert PRIMARY_LANES <= labels
  assert "native" in labels


def test_p5b_qualification_selector_preserves_the_existing_native_gates() -> None:
  selected = {
    str(row["name"])
    for row in _ctest_inventory()
    if "p5b" in _labels(row)
  }
  assert selected == {
    "runtime_run_recorder",
    "runtime_run_recorder_boundary",
    "runtime_kernel_candidate",
    "runtime_kernel_candidate_parity",
  }


def test_candidate_parity_target_is_scoped_to_qualification_lane() -> None:
  cmake = (REPO_ROOT / "CMakeLists.txt").read_text(encoding="utf-8")
  assert (
    'set_tests_properties(\n'
    '    runtime_kernel_candidate_parity\n'
    '    PROPERTIES LABELS "qualification;native;p5b"\n'
    ')'
  ) in cmake
  workflow = (REPO_ROOT / ".github" / "workflows" / "ci-smoke.yml").read_text(encoding="utf-8")
  release_job = workflow.split("  build-and-test:\n", 1)[1]
  assert "ef_runtime_kernel_candidate_parity_test" not in release_job
  qualification_job = workflow.split("  p5b-windows-qualification:\n", 1)[1].split(
    "  build-and-test:\n", 1
  )[0]
  assert "ef_runtime_kernel_candidate_parity_test" in qualification_job
