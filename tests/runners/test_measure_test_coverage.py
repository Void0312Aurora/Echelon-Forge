from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

from tools.runners import measure_test_coverage


def test_main_records_unavailable_cpp_report_when_requested(
  tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
  output_dir = tmp_path / "coverage-reports"
  monkeypatch.setattr(
    sys,
    "argv",
    [
      "measure_test_coverage.py",
      "--skip-python",
      "--skip-unavailable-reports",
      "--cpp-object-dir",
      str(tmp_path / "missing-build"),
      "--output-dir",
      str(output_dir),
    ],
  )

  assert measure_test_coverage.main() == 0

  metadata = json.loads(
    (output_dir / "coverage-run-metadata.json").read_text(encoding="utf-8")
  )
  assert len(metadata["results"]) == 1
  assert metadata["results"][0]["name"] == "cpp-gcovr"
  assert metadata["results"][0]["returncode"] == 0
  assert metadata["results"][0]["skipped"]


@pytest.mark.parametrize("covered_lines,expected", [(0, 1), (1, 0)])
def test_python_coverage_executes_pytest_and_requires_source_hits(tmp_path, monkeypatch, covered_lines, expected):
  selected = tmp_path / "test_example.py"
  selected.write_text("def test_example():\n  assert True\n", encoding="utf-8")
  calls = []

  def run(cmd, **kwargs):
    calls.append(cmd)
    if "run" in cmd:
      (tmp_path / "reports/python-pytest.xml").write_text(
        '<testsuites><testsuite><testcase name="example" /></testsuite></testsuites>',
        encoding="utf-8",
      )
    if "json" in cmd:
      (tmp_path / "reports/python-coverage.json").write_text(
        json.dumps({"totals": {"covered_lines": covered_lines}}), encoding="utf-8",
      )
    return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

  monkeypatch.setattr(measure_test_coverage, "_module_available", lambda name: True)
  monkeypatch.setattr(measure_test_coverage, "_run", run)
  results = measure_test_coverage._python_coverage(
    suite_path=None, output_dir=tmp_path / "reports", sources=["python"],
    pytest_paths=[str(selected) + "::test_example"], pytest_args=["-ra"],
  )

  cmd = calls[0]
  assert cmd[:4] == [sys.executable, "-m", "coverage", "run"]
  assert cmd[6:-1] == ["-m", "pytest", "-q", str(selected) + "::test_example", "-ra"]
  assert max(result["returncode"] for result in results) == expected


@pytest.mark.parametrize("mode,expected", [
  ("skip", 1), ("collect-only", 1), ("setup-error", 1),
  ("mixed-setup-error", 1), ("pass", 0), ("fail", 0),
])
def test_real_coverage_requires_test_outcomes_even_with_import_hits(tmp_path, monkeypatch, mode, expected):
  package = tmp_path / "sample_source"
  package.mkdir()
  (package / "__init__.py").write_text("VALUE = 1\n", encoding="utf-8")
  selected = tmp_path / "test_sample.py"
  suite = tmp_path / "suite.json"
  if mode == "mixed-setup-error":
    suite.write_text(json.dumps({"paths": [
      "test_sample.py::test_pass", "test_sample.py::test_setup_error",
    ]}), encoding="utf-8")
    selected.write_text(
      "import pytest\n"
      "from sample_source import VALUE\n"
      "def test_pass():\n  assert VALUE == 1\n"
      "@pytest.fixture\n"
      "def broken_setup():\n  raise RuntimeError('setup failed')\n"
      "def test_setup_error(broken_setup):\n  assert VALUE == 1\n",
      encoding="utf-8",
    )
  else:
    suite.write_text(json.dumps({"paths": ["test_sample.py::test_sample"]}), encoding="utf-8")
    prefix = "import pytest\nfrom sample_source import VALUE\n"
    if mode == "skip":
      prefix += '@pytest.mark.skip(reason="not executed")\n'
    elif mode == "setup-error":
      prefix += '@pytest.fixture(autouse=True)\ndef broken_setup():\n  raise RuntimeError("setup failed")\n'
    selected.write_text(prefix + f"def test_sample():\n  assert VALUE == {2 if mode == 'fail' else 1}\n", encoding="utf-8")
  output = tmp_path / "reports"
  custom_junit = tmp_path / "custom-results.xml"
  custom_junit.write_text('<testsuite><testcase name="stale" /></testsuite>', encoding="utf-8")
  monkeypatch.setattr(measure_test_coverage, "REPO_ROOT", tmp_path)
  monkeypatch.setenv("PYTEST_DISABLE_PLUGIN_AUTOLOAD", "1")
  monkeypatch.setattr(sys, "argv", [
    "coverage", "--skip-cpp", "--allow-test-failures", "--output-dir", str(output),
    "--python-source", "sample_source", "--suite", str(suite),
    "--pytest-args", "--basetemp", str(tmp_path / "pytest-temp"),
    "--junitxml", str(custom_junit), *(["--collect-only"] if mode == "collect-only" else []),
  ])
  assert measure_test_coverage.main() == expected
  hits = json.loads((output / "python-coverage.json").read_text(encoding="utf-8"))
  assert hits["totals"]["covered_lines"] > 0
  metadata = json.loads((output / "coverage-run-metadata.json").read_text(encoding="utf-8"))
  execution = next(row for row in metadata["results"] if row["name"] == "python-test-execution")
  assert execution["executed_tests"] == (1 if mode in ("pass", "fail", "mixed-setup-error") else 0)
  assert execution["report"] == str(custom_junit)
  execution_errors = next(
    row for row in metadata["results"] if row["name"] == "python-test-execution-errors"
  )
  assert execution_errors["execution_errors"] == (1 if mode in ("setup-error", "mixed-setup-error") else 0)
  assert execution_errors["report"] == str(custom_junit)


def test_coverage_selection_modes_are_exclusive(monkeypatch):
  monkeypatch.setattr(sys, "argv", [
    "coverage", "--suite", "smoke.json", "--pytest-paths", "tests/runners",
  ])
  with pytest.raises(SystemExit) as exc:
    measure_test_coverage.parse_args()
  assert exc.value.code == 2


@pytest.mark.parametrize("mode,entry,error", [
  ("explicit", "missing.py", FileNotFoundError),
  ("explicit", "test_example.py::", ValueError),
  ("suite", "missing.py", FileNotFoundError),
])
def test_coverage_selection_rejects_stale_or_blank_nodes(tmp_path, monkeypatch, mode, entry, error):
  (tmp_path / "test_example.py").touch()
  monkeypatch.setattr(measure_test_coverage, "REPO_ROOT", tmp_path)
  monkeypatch.setattr(measure_test_coverage, "_module_available", lambda name: True)
  suite = tmp_path / "suite.json"
  suite.write_text(json.dumps({"paths": [entry]}), encoding="utf-8")
  with pytest.raises(error):
    measure_test_coverage._python_coverage(
      suite_path=suite if mode == "suite" else None,
      output_dir=tmp_path / "reports", sources=["python"],
      pytest_paths=[entry] if mode == "explicit" else None, pytest_args=[],
    )


@pytest.mark.parametrize("source,included", [
  ("src/core/engine/simulation_kernel.cpp", True),
  ("src/runtime/contracts/composition/composition_identity.cpp", True),
  ("src/runtime/composition/lifecycle_adapter.cpp", True),
  ("native/kernel/src/hash.cpp", True),
  ("native/kernel/src/lifecycle.cpp", True),
  ("native/kernel/include/echelon_forge/kernel/result.h", True),
  ("src/tests/test_main.cpp", False),
  ("native/kernel/tests/test_hash.cpp", False),
  ("native/kernel/consumer/main.cpp", False),
  ("build/_deps/flecs-src/src/addons/json/serialize.c", False),
  ("build/_deps/nanobind-src/src/nb_internals.cpp", False),
  ("build/CMakeFiles/CompilerIdCXX/CMakeCXXCompilerId.cpp", False),
  ("include/echelon_forge/runtime_contracts/runtime_identity.h", False),
  ("native/other/src/example.cpp", False),
  ("src_extra/example.cpp", False),
  ("native/kernel_extra/src/example.cpp", False),
])
def test_default_cpp_selection_covers_production_not_tests_consumers_or_dependencies(source, included):
  # gcovr matches repository-relative, slash-separated paths from the start.
  # The runner forwards these regexes unchanged; it does not normalize paths.
  selected = (
    any(re.match(pattern, source) for pattern in measure_test_coverage.DEFAULT_GCOVR_FILTERS)
    and not any(re.match(pattern, source) for pattern in measure_test_coverage.DEFAULT_GCOVR_EXCLUDES)
  )
  assert selected is included


@pytest.mark.parametrize("filters,excludes", [
  (None, None),
  (["selected/first/", "selected/second/"], None),
  (None, ["src/generated/.*", "native/kernel/src/generated/.*"]),
  (["selected/first/", "selected/second/"], ["selected/first/tests/.*", "selected/second/examples/.*"]),
])
def test_main_forwards_default_or_explicit_cpp_selection_to_gcovr(tmp_path, monkeypatch, filters, excludes):
  objects = tmp_path / "build"
  objects.mkdir()
  (objects / "example.gcno").touch()
  (objects / "example.gcda").touch()
  output = tmp_path / "reports"
  argv = [
    "coverage", "--skip-python", "--cpp-object-dir", str(objects),
    "--output-dir", str(output),
  ]
  for pattern in filters or []:
    argv.extend(["--gcovr-filter", pattern])
  for pattern in excludes or []:
    argv.extend(["--gcovr-exclude", pattern])
  monkeypatch.setattr(sys, "argv", argv)
  monkeypatch.setattr(measure_test_coverage, "REPO_ROOT", tmp_path)
  monkeypatch.setattr(measure_test_coverage, "_venv_tool", lambda name: None)
  monkeypatch.setattr(measure_test_coverage, "_module_available", lambda name: True)
  calls = []

  def run(cmd, **kwargs):
    calls.append(cmd)
    (output / "cpp-gcovr.json").write_text(
      json.dumps({"files": [{"lines": [{"count": 1}]}]}), encoding="utf-8",
    )
    return subprocess.CompletedProcess(cmd, 0, stdout="summary", stderr="")

  monkeypatch.setattr(measure_test_coverage, "_run", run)
  assert measure_test_coverage.main() == 0
  assert len(calls) == 1
  cmd = calls[0]
  assert cmd[:3] == [sys.executable, "-m", "gcovr"]
  assert cmd[cmd.index("-r") + 1] == str(tmp_path)
  assert cmd[cmd.index("--object-directory") + 1] == str(objects)
  assert [cmd[index + 1] for index, arg in enumerate(cmd) if arg == "--filter"] == list(
    measure_test_coverage.DEFAULT_GCOVR_FILTERS if filters is None else filters
  )
  assert [cmd[index + 1] for index, arg in enumerate(cmd) if arg == "--exclude"] == list(
    measure_test_coverage.DEFAULT_GCOVR_EXCLUDES if excludes is None else excludes
  )
  assert cmd[cmd.index("--json") + 1] == str(output / "cpp-gcovr.json")
  assert cmd[cmd.index("--xml") + 1] == str(output / "cpp-gcovr.xml")
  assert "--txt-summary" in cmd
  assert "--gcov-ignore-errors=all" not in cmd
  metadata = json.loads((output / "coverage-run-metadata.json").read_text(encoding="utf-8"))
  assert metadata["gcovr_filters"] == list(
    measure_test_coverage.DEFAULT_GCOVR_FILTERS if filters is None else filters
  )
  assert metadata["gcovr_excludes"] == list(
    measure_test_coverage.DEFAULT_GCOVR_EXCLUDES if excludes is None else excludes
  )
  assert metadata["results"] == [{"name": "cpp-gcovr", "returncode": 0}]


def test_cpp_report_without_instrumentation_is_unavailable(tmp_path, monkeypatch):
  monkeypatch.setattr(measure_test_coverage, "_python_module_tool", lambda name: ["gcovr"])
  with pytest.raises(measure_test_coverage.UnavailableCoverageReportError, match="instrumentation"):
    measure_test_coverage._cpp_coverage(
      object_dir=tmp_path, output_dir=tmp_path / "reports", filters=[], excludes=[],
    )


def test_missing_cpp_execution_data_fails_even_when_unavailable_reports_can_skip(tmp_path, monkeypatch):
  (tmp_path / "example.gcno").touch()
  monkeypatch.setattr(measure_test_coverage, "_python_module_tool", lambda name: ["gcovr"])
  monkeypatch.setattr(sys, "argv", [
    "coverage", "--skip-python", "--skip-unavailable-reports",
    "--cpp-object-dir", str(tmp_path), "--output-dir", str(tmp_path / "reports"),
  ])
  assert measure_test_coverage.main() == 1
  payload = json.loads((tmp_path / "reports/coverage-run-metadata.json").read_text(encoding="utf-8"))
  result = payload["results"][0]
  assert result["name"] == "cpp-coverage-data"
  assert ".gcda" in result["reason"]
  assert "skipped" not in result


@pytest.mark.parametrize("lines,expected", [([], 1), ([{"count": 0}], 1), ([{"count": 1}], 0)])
def test_cpp_formats_share_one_scan_and_require_executed_lines(tmp_path, monkeypatch, lines, expected):
  objects = tmp_path / "build"
  objects.mkdir()
  (objects / "example.gcno").touch()
  (objects / "example.gcda").touch()
  output = tmp_path / "reports"
  calls = []
  monkeypatch.setattr(measure_test_coverage, "_venv_tool", lambda name: None)
  monkeypatch.setattr(measure_test_coverage, "_module_available", lambda name: True)

  def run(cmd, **kwargs):
    calls.append(cmd)
    (output / "cpp-gcovr.json").write_text(json.dumps({"files": [{"lines": lines}]}), encoding="utf-8")
    return subprocess.CompletedProcess(cmd, 0, stdout="summary", stderr="")

  monkeypatch.setattr(measure_test_coverage, "_run", run)
  results = measure_test_coverage._cpp_coverage(
    object_dir=objects, output_dir=output, filters=["src/"], excludes=["src/tests/.*"],
  )
  assert len(calls) == 1
  assert calls[0][:3] == [sys.executable, "-m", "gcovr"]
  assert str(objects) in calls[0]
  assert "--xml" in calls[0] and "--json" in calls[0] and "--txt-summary" in calls[0]
  assert "--gcov-ignore-errors=all" not in calls[0]
  assert max(result["returncode"] for result in results) == expected


@pytest.mark.parametrize("pytest_status,expected", [(1, 0), (2, 1), (3, 1), (4, 1), (5, 1)])
def test_allow_test_failures_does_not_mask_collection_or_no_tests(tmp_path, monkeypatch, pytest_status, expected):
  monkeypatch.setattr(sys, "argv", [
    "coverage", "--skip-cpp", "--allow-test-failures", "--output-dir", str(tmp_path),
  ])
  monkeypatch.setattr(measure_test_coverage, "_python_coverage", lambda **kwargs: [
    {"name": "python-coverage-run", "returncode": pytest_status},
  ])
  assert measure_test_coverage.main() == expected
