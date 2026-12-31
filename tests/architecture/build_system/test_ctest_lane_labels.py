from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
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


def _cmake_cache_enabled(cache: list[str], name: str) -> bool:
  """Read a cache variable using CMake's false-constant rules, not its spelling/type."""
  for line in cache:
    if line.startswith(("#", "//")) or "=" not in line:
      continue
    key, value = line.split("=", 1)
    if key.split(":", 1)[0] != name:
      continue
    return (
      value.upper() not in {"", "0", "OFF", "NO", "FALSE", "N", "IGNORE"}
      and value != "NOTFOUND"
      and not value.endswith("-NOTFOUND")
    )
  return False


@pytest.mark.parametrize("value,enabled", [
  ("ON", True), ("TRUE", True), ("YES", True), ("Y", True), ("1", True),
  ("on", True), ("True", True), ("2", True), ("-1", True), ("0.5", True),
  ("custom", True), ("OFF", False), ("FALSE", False), ("NO", False),
  ("N", False), ("0", False), ("", False), ("IGNORE", False),
  ("NOTFOUND", False), ("dependency-NOTFOUND", False), ("off", False),
  ("notfound", True), ("dependency-notfound", True), ("dependency-NotFound", True),
])
@pytest.mark.parametrize("cache_type", ["BOOL", "STRING"])
def test_cmake_cache_boolean_values_are_not_tied_to_on_or_cache_type(
  value: str, enabled: bool, cache_type: str,
) -> None:
  cache = ["//EF_KERNEL_WITH_JSON:BOOL=ON", "#EF_KERNEL_WITH_JSON:BOOL=ON",
           "OTHER:BOOL=ON", f"EF_KERNEL_WITH_JSON:{cache_type}={value}"]
  assert _cmake_cache_enabled(cache, "EF_KERNEL_WITH_JSON") is enabled
  assert not _cmake_cache_enabled(cache, "MISSING")


@pytest.mark.static_check
def test_passive_identity_artifacts_have_independent_fast_native_selections() -> None:
  selected = _ctest_inventory(
    "-L", "fast", "-R", "^runtime_identity_(artifacts|artifact_handoff)$",
  )
  rows = {str(row["name"]): row for row in selected}
  assert set(rows) == {"runtime_identity_artifacts", "runtime_identity_artifact_handoff"}
  for row in rows.values():
    assert {"fast", "native"} <= _labels(row)
    assert "release" not in _labels(row)
    assert row.get("command"), f"build the passive identity target for {row['name']} first"
  native = rows["runtime_identity_artifacts"]["command"]
  handoff = rows["runtime_identity_artifact_handoff"]["command"]
  assert Path(native[0]).stem == "ef_runtime_identity_artifacts_test"
  assert Path(handoff[-2]).name == "check_native_identity_artifact.py"
  assert Path(handoff[-1]).stem == "ef_runtime_identity_artifact_check"
  assert Path(handoff[-1]).is_file()


@pytest.mark.static_check
def test_physical_process_qualification_entries_do_not_repeat_release_aggregate() -> None:
  inventory = {str(row["name"]): row for row in _ctest_inventory()}
  aggregate = inventory["ef_test_all"]
  assert aggregate["command"]
  for name in (
    "reference_physics_admission",
    "reference_physics_execution",
    "aerodynamics_publication",
    "sensor_publication",
    "ship_motion_publication",
    "submarine_publication",
  ):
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
  if _cmake_cache_enabled(cache, "EF_KERNEL_BUILD_TESTS"):
    expected.add("kernel_core")
    if _cmake_cache_enabled(cache, "EF_KERNEL_WITH_JSON"):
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


@pytest.mark.parametrize("core,json", [
  ("ON", "ON"), ("TRUE", "TRUE"), ("YES", "YES"), ("1", "1"),
  ("on", "True"), ("2", "0.5"), ("custom", "Y"),
  ("ON", "notfound"), ("ON", "dependency-notfound"), ("ON", "dependency-NotFound"),
  ("ON", "FALSE"), ("ON", "IGNORE"), ("ON", "dependency-NOTFOUND"),
  ("OFF", "ON"), ("NO", "YES"), ("0", "1"), ("", "ON"),
])
def test_nightly_selection_agrees_with_real_cmake_boolean_evaluation(
  tmp_path: Path, monkeypatch: pytest.MonkeyPatch, core: str, json: str,
) -> None:
  cmake = shutil.which("cmake")
  ctest = shutil.which("ctest")
  if cmake is None or ctest is None or shutil.which("ninja") is None:
    pytest.skip("CMake, CTest and Ninja are required for the compiler-free inventory regression")
  source = tmp_path / "source"
  source.mkdir()
  (source / "CMakeLists.txt").write_text(
    'cmake_minimum_required(VERSION 3.20)\n'
    'project(CTestSelectionRegression LANGUAGES NONE)\n'
    'include(CTest)\n'
    'option(EF_KERNEL_BUILD_TESTS "Register core inventory" ON)\n'
    'option(EF_KERNEL_WITH_JSON "Register JSON inventory" ON)\n'
    'add_test(NAME ef_test_all COMMAND "${SELECTION_PYTHON}" --version)\n'
    'set_tests_properties(ef_test_all PROPERTIES LABELS nightly)\n'
    'if(EF_KERNEL_BUILD_TESTS AND BUILD_TESTING)\n'
    '  add_test(NAME kernel_core COMMAND "${CMAKE_COMMAND}" --version)\n'
    '  set_tests_properties(kernel_core PROPERTIES LABELS "fast;nightly;native;kernel")\n'
    '  if(EF_KERNEL_WITH_JSON)\n'
    '    add_test(NAME kernel_json COMMAND "${CMAKE_CTEST_COMMAND}" --version)\n'
    '    set_tests_properties(kernel_json PROPERTIES LABELS "fast;nightly;native;kernel")\n'
    '  endif()\n'
    'endif()\n',
    encoding="utf-8",
  )
  build = tmp_path / "build"
  result = subprocess.run(
    [cmake, "-S", str(source), "-B", str(build), "-G", "Ninja", "-DBUILD_TESTING=ON",
     f"-DEF_KERNEL_BUILD_TESTS:BOOL={core}", f"-DEF_KERNEL_WITH_JSON:BOOL={json}",
     f"-DSELECTION_PYTHON:FILEPATH={sys.executable}"],
    capture_output=True, text=True, check=False,
  )
  assert result.returncode == 0, f"inventory configure failed:\n{result.stdout}\n{result.stderr}"
  monkeypatch.setitem(globals(), "_configured_build", lambda: build)
  test_nightly_coverage_selects_aggregate_and_independent_kernel_suites()
