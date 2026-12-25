from __future__ import annotations

import json
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import copy
import gzip
import os
import shutil
import re
import subprocess
import sys
from pathlib import Path

import pytest

from tools.runners import ci_coverage_sharding as sharding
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


def timing_profile():
  return {
    "schema_version": 1,
    "provenance": {
      "run_id": 12, "checkout": "1" * 40, "compiler": "GCC",
      "flags": "--coverage -fprofile-update=atomic", "report": "serial/ef_test_all-1.xml",
    },
    "files": {
      "a.cpp": {"active_cases": 2, "duration_us": 80},
      "b.cpp": {"active_cases": 1, "duration_us": 20},
      "c.cpp": {"active_cases": 1, "duration_us": 0},
    },
  }


def test_coverage_timing_weights_include_unknown_changed_and_skipped_sources(tmp_path):
  profile_path = tmp_path / "hints.json"
  profile_path.write_text(json.dumps(timing_profile()), encoding="utf-8")
  profile = sharding.load_timing_hints(profile_path)
  a, b, c, d, external = [str(tmp_path / name) for name in
                           ("a.cpp", "b.cpp", "c.cpp", "d.cpp", "../a.cpp")]
  counts = {a: 3, b: 1, c: 2, d: 1, "skipped.cpp": 0, external: 1}
  weights, unknown = sharding.timing_weights(counts, tmp_path, profile)
  assert weights == {a: 120, b: 20, c: 2, d: 25, "skipped.cpp": 0, external: 25}
  assert unknown == [d, "skipped.cpp", external]
  # A timing hint cannot insert a removed source or omit a new one.
  only_new, unknown = sharding.timing_weights({"new.cpp": 2}, tmp_path, profile)
  assert only_new == {"new.cpp": 50} and unknown == ["new.cpp"]


def test_coverage_partition_minimizes_estimated_time_without_reordering_or_omitting_cases():
  inventory = [
    (("suite", filename, index, "case"), skipped)
    for filename, count, skipped in [
      ("skipped_first.cpp", 1, True), ("a.cpp", 2, False), ("b.cpp", 2, False),
      ("c.cpp", 2, False), ("d.cpp", 2, False), ("skipped_last.cpp", 1, True),
    ]
    for index in range(count)
  ]
  counts = sharding.source_counts(inventory)
  weights = dict(zip(counts, [0, 80, 10, 30, 40, 0], strict=True))
  assert sharding.partition(inventory) == [
    ["skipped_first.cpp", "a.cpp", "b.cpp"], ["c.cpp", "d.cpp", "skipped_last.cpp"],
  ]
  groups = sharding.partition(inventory, weights)
  assert groups == [
    ["skipped_first.cpp", "a.cpp"], ["b.cpp", "c.cpp", "d.cpp", "skipped_last.cpp"],
  ]
  assert [file for group in groups for file in group] == list(counts)
  assert all(sum(counts[file] for file in group) > 0 for group in groups)
  assert sharding.partition(inventory, weights) == groups
  with pytest.raises(RuntimeError, match="every discovered source"):
    sharding.partition(inventory, {"a.cpp": 80})
  with pytest.raises(RuntimeError, match="every discovered source"):
    sharding.partition(inventory, weights | {"c.cpp": 0})


@pytest.mark.parametrize("change", [
  {"schema_version": 2}, {"schema_version": True}, {"provenance": {}}, {"files": {}},
  {"files": {"../a.cpp": {"active_cases": 1, "duration_us": 1}}},
  {"files": {"a.cpp": {"active_cases": 0, "duration_us": 1}}},
  {"files": {"a.cpp": {"active_cases": True, "duration_us": 1}}},
  {"files": {"a.cpp": {"active_cases": 1, "duration_us": -1}}},
  {"files": {"a.cpp": {"active_cases": 1, "duration_us": 0}}},
])
def test_coverage_timing_profile_rejects_invalid_data(tmp_path, change):
  path = tmp_path / "hints.json"
  path.write_text(json.dumps(timing_profile() | change), encoding="utf-8")
  with pytest.raises(RuntimeError, match="timing hint"):
    sharding.load_timing_hints(path)


def test_checked_in_coverage_timing_profile_is_valid():
  profile = sharding.load_timing_hints()
  assert profile["provenance"]["flags"] == sharding.COVERAGE_COMPILE_FLAGS
  assert profile["files"]


def test_coverage_sharding_preserves_doctest_inventory_and_subcases(tmp_path):
  # Pinned doctest XML lists skipped cases only in --no-skip discovery and
  # marks filtered-out cases as skipped in execution (including whole shards).
  inventory_report = tmp_path / "inventory.xml"
  inventory_report.write_text("""
    <doctest>
      <TestCase name="same" testsuite="one" filename="a.cpp" line="1" skipped="false"/>
      <TestCase name="same" testsuite="one" filename="a.cpp" line="2" skipped="true"/>
      <TestCase name="same" testsuite="two" filename="b.cpp" line="1" skipped="false"/>
      <TestCase name="same" testsuite="two" filename="b.cpp" line="1" skipped="false"/>
      <TestCase name="last" filename="c.cpp" line="1" skipped="false"/>
      <OverallResultsTestCases unskipped="5"/>
    </doctest>
  """, encoding="utf-8")
  inventory = sharding.discovery_report(inventory_report)
  assert sharding.partition(inventory) == [["a.cpp"], ["b.cpp", "c.cpp"]]
  assert sharding.source_filter(["b.cpp", "c.cpp"]) == "--source-file=b.cpp,c.cpp"
  with pytest.raises(RuntimeError, match="metacharacters"):
    sharding.source_filter(["a*.cpp"])

  result = tmp_path / "execution.xml"
  result.write_text("""
    <doctest>
      <TestSuite name="one">
        <TestCase name="same" filename="a.cpp" line="1">
          <SubCase name="left" filename="a.cpp" line="3">
            <SubCase name="nested" filename="a.cpp" line="4"/>
          </SubCase>
          <SubCase name="right" filename="a.cpp" line="5"/>
          <OverallResultsAsserts successes="2" failures="0" test_case_success="true"/>
        </TestCase>
        <TestCase name="same" filename="a.cpp" line="2" skipped="true"/>
      </TestSuite>
      <TestSuite name="two">
        <TestCase name="same" filename="b.cpp" line="1" skipped="true"/>
        <TestCase name="same" filename="b.cpp" line="1" skipped="true"/>
      </TestSuite>
      <TestSuite><TestCase name="last" filename="c.cpp" line="1" skipped="true"/></TestSuite>
      <OverallResultsTestCases successes="1" failures="0" skipped="4"/>
    </doctest>
  """, encoding="utf-8")
  observations = sharding.execution_report(result)
  passed = observations[0]
  assert passed.status == "passed"
  assert passed.assertions == (2, 0)
  assert passed.subcases == (
    ("left", "a.cpp", 3, (("nested", "a.cpp", 4, ()),)),
    ("right", "a.cpp", 5, ()),
  )
  expected = Counter((case, "passed" if case[1] == "a.cpp" and not skipped else "skipped")
                     for case, skipped in inventory)
  observed = Counter((obs.case, obs.status) for obs in observations)
  sharding.compare_cases(expected, observed, "valid shard")
  # Same global count, wrong identity or multiplicity must fail.
  wrong = Counter(observed)
  wrong[observations[1].case, "skipped"] += 1
  wrong[observations[-1].case, "skipped"] -= 1
  with pytest.raises(RuntimeError, match="multiplicity mismatch"):
    sharding.compare_cases(expected, wrong, "wrong shard")


@pytest.mark.parametrize("changes,match", [
  ('skipped="4"', "inconsistent execution report"),
  ('test_case_success="false"', "inconsistent execution report"),
  ('<OverallResultsAsserts successes="1" failures="0"/>', "test_case_success"),
])
def test_coverage_sharding_rejects_incomplete_case_result(tmp_path, changes, match):
  result = tmp_path / "result.xml"
  summary = "successes=\"1\" failures=\"0\" skipped=\"0\""
  outcome = '<OverallResultsAsserts successes="1" failures="0" test_case_success="true"/>'
  if changes.startswith("skipped"):
    summary = summary.replace('skipped="0"', changes)
  elif changes.startswith("test_case_success"):
    outcome = outcome.replace('test_case_success="true"', changes)
  else:
    outcome = changes
  result.write_text(f"""
    <doctest><TestSuite><TestCase name="example" filename="a.cpp" line="1">
      {outcome}
    </TestCase></TestSuite><OverallResultsTestCases {summary}/></doctest>
  """, encoding="utf-8")
  with pytest.raises((RuntimeError, KeyError), match=match):
    sharding.execution_report(result)


@pytest.mark.parametrize("change", ["file", "line", "branch", "function", "branch_identity"])
def test_coverage_sharding_parity_requires_exact_covered_and_uncovered_identities(tmp_path, change):
  serial = {
    "gcovr/format_version": "0.15",
    "files": [{
      "file": "src/a.cpp",
      "lines": [
        {"line_number": 3, "count": 5, "branches": [
          {"count": 1, "source_block_id": 1, "destination_block_id": 2},
          {"count": 0, "source_block_id": 1, "destination_block_id": 3},
        ]},
        {"line_number": 4, "count": 0, "branches": []},
      ],
      "functions": [{"name": "a", "execution_count": 5}, {"name": "b", "execution_count": 0}],
    }],
  }
  candidate = copy.deepcopy(serial)
  # Different raw counter multiplicities are expected from multiple processes.
  candidate["files"][0]["lines"][0]["count"] = 7
  candidate["files"][0]["lines"][0]["branches"][0]["count"] = 4
  candidate["files"][0]["functions"][0]["execution_count"] = 7
  control_path, candidate_path = tmp_path / "serial.json", tmp_path / "sharded.json"
  control_path.write_text(json.dumps(serial), encoding="utf-8")
  candidate_path.write_text(json.dumps(candidate), encoding="utf-8")
  sharding.compare_coverage(control_path, candidate_path, tmp_path)
  assert json.loads((tmp_path / "coverage-parity.json").read_text())["match"]

  # Same totals with different covered/uncovered elements still fails.
  file = candidate["files"][0]
  if change == "file":
    file["file"] = "src/different.cpp"
  elif change == "line":
    file["lines"][0]["count"], file["lines"][1]["count"] = 0, 1
  elif change == "branch":
    branches = file["lines"][0]["branches"]
    branches[0]["count"], branches[1]["count"] = 0, 1
  elif change == "function":
    file["functions"][0]["execution_count"], file["functions"][1]["execution_count"] = 0, 1
  else:
    file["lines"][0]["branches"][1]["destination_block_id"] = 4
  candidate_path.write_text(json.dumps(candidate), encoding="utf-8")
  with pytest.raises(RuntimeError, match="identities differ"):
    sharding.compare_coverage(control_path, candidate_path, tmp_path)
  assert not json.loads((tmp_path / "coverage-parity.json").read_text())["match"]


@pytest.mark.parametrize("language", ["C", "CXX"])
def test_coverage_sharding_requires_atomic_profile_flags(tmp_path, language):
  flags = {"C": sharding.COVERAGE_COMPILE_FLAGS, "CXX": sharding.COVERAGE_COMPILE_FLAGS}
  flags[language] = "--coverage -O0 -g"
  (tmp_path / "CMakeCache.txt").write_text(
    "CMAKE_C_COMPILER:FILEPATH=/usr/bin/gcc\nCMAKE_CXX_COMPILER:FILEPATH=/usr/bin/g++\n"
    + "".join(f"CMAKE_{lang}_FLAGS:STRING={value}\n" for lang, value in flags.items()),
    encoding="utf-8",
  )
  with pytest.raises(RuntimeError, match="exact atomic GCC Coverage"):
    sharding.tool_evidence(tmp_path)


def test_coverage_sharding_retains_failed_compare_but_never_qualifies(tmp_path):
  report = {
    "gcovr/format_version": "0.15",
    "files": [{"file": "src/a.cpp", "lines": [
      {"line_number": 1, "count": 1, "branches": [{"count": 1}]},
    ], "functions": [{"name": "example", "execution_count": 1}]}],
  }
  original, serial, candidate = (tmp_path / name for name in ("control.json", "serial.json", "candidate.json"))
  original.write_text(json.dumps(report), encoding="utf-8")
  candidate.write_text(json.dumps(report), encoding="utf-8")
  report["files"][0]["lines"][0]["branches"][0]["count"] = 0
  serial.write_text(json.dumps(report), encoding="utf-8")
  evidence = {}
  sharding.record_coverage_comparison(original, serial, tmp_path, evidence, "xml-control-coverage-parity.json")
  sharding.record_coverage_comparison(original, candidate, tmp_path, evidence, "coverage-parity.json")
  sharding.record_coverage_comparison(serial, candidate, tmp_path, evidence, "serial-sharded-coverage-parity.json")
  assert evidence["coverage_comparisons"] == {
    "xml-control-coverage-parity.json": False,
    "coverage-parity.json": True,
    "serial-sharded-coverage-parity.json": False,
  }
  assert json.loads((tmp_path / "execution.json").read_text()) == evidence
  with pytest.raises(RuntimeError, match="identities differ"):
    sharding.require_coverage_comparisons(evidence)
  with pytest.raises(RuntimeError, match="comparison missing"):
    sharding.require_coverage_comparisons({"coverage_comparisons": {"coverage-parity.json": True}})
  sharding.require_coverage_comparisons({
    "coverage_comparisons": {name: True for name in evidence["coverage_comparisons"]},
  })
  serial.write_text("{}", encoding="utf-8")
  with pytest.raises(KeyError):
    sharding.record_coverage_comparison(original, serial, tmp_path, {}, "invalid.json")


@pytest.mark.parametrize("cache,dart", [
  ("1500", ""), ("1500", "TimeOut: 3000\n"), ("0", "TimeOut: 0\n"),
  ("-1", "TimeOut: -1\n"), ("", "TimeOut: 1500\n"),
  ("1500", "TimeOut: 1500\nTimeOut: 1500\n"), ("1.5", "TimeOut: 1.5\n"),
])
def test_coverage_sharding_rejects_missing_or_inconsistent_ctest_timeout(tmp_path, cache, dart):
  (tmp_path / "CMakeCache.txt").write_text(f"DART_TESTING_TIMEOUT:STRING={cache}\n")
  (tmp_path / "DartConfiguration.tcl").write_text(dart)
  with pytest.raises(RuntimeError, match="configured CTest timeout"):
    sharding.configured_ctest_timeout(tmp_path)


@pytest.mark.parametrize("bad", [None, "missing", "extra", "disable", "args", "fixture", "label", "timeout"])
def test_coverage_sharding_rejects_ctest_selection_or_execution_policy_drift(tmp_path, monkeypatch, bad):
  build = tmp_path / "build"
  build.mkdir()
  (build / "CMakeCache.txt").write_text("DART_TESTING_TIMEOUT:STRING=1500\n")
  (build / "DartConfiguration.tcl").write_text("TimeOut: 1500\n")
  tests = []
  for name in ("ef_test_all", "kernel_core", "kernel_json"):
    executable = build / name
    executable.touch()
    tests.append({"name": name, "command": [str(executable)], "properties": [
      {"name": "LABELS", "value": ["nightly", "native"]},
      {"name": "WORKING_DIRECTORY", "value": str(tmp_path)},
    ]})
  if bad == "missing":
    tests.pop()
  elif bad == "extra":
    tests.append(tests[0])
  elif bad == "disable":
    tests[0]["properties"].append({"name": "DISABLED", "value": True})
  elif bad == "args":
    tests[0]["command"].append("--test-case=selected")
  elif bad == "fixture":
    tests[0]["properties"].append({"name": "FIXTURES_REQUIRED", "value": ["setup"]})
  elif bad == "label":
    tests[0]["properties"][0]["value"] = ["native"]
  elif bad == "timeout":
    tests[0]["properties"].append({"name": "TIMEOUT", "value": 3000})
  monkeypatch.setattr(sharding.subprocess, "run", lambda *args, **kwargs:
                      subprocess.CompletedProcess(args, 0, stdout=json.dumps({"tests": tests})))
  if bad is None:
    suites = sharding.configured_suites(build, tmp_path)
    assert {suite.name: suite.timeout_seconds for suite in suites} == {
      "ef_test_all": 1500, "kernel_core": 1500, "kernel_json": 1500,
    }
  else:
    with pytest.raises(RuntimeError, match="configured CTest selection|unsupported CTest"):
      sharding.configured_suites(build, tmp_path)


def test_coverage_sharding_fails_closed_on_missing_or_unowned_data(tmp_path):
  build = tmp_path / "build"
  build.mkdir()
  prefix = tmp_path / "worker"
  root = prefix / "gcov"
  tree = root / build.relative_to(build.anchor)
  tree.mkdir(parents=True)
  (build / "main.gcno").touch()
  with pytest.raises(RuntimeError, match="no execution data"):
    sharding.isolated_profile(prefix, build)
  (tree / "main.gcda").touch()
  (tree / "unexpected.gcda").touch()
  with pytest.raises(RuntimeError, match="no corresponding build notes"):
    sharding.isolated_profile(prefix, build)
  (tree / "unexpected.gcda").unlink()
  (root / "elsewhere.gcda").touch()
  with pytest.raises(RuntimeError, match="outside the selected build"):
    sharding.isolated_profile(prefix, build)
  (root / "elsewhere.gcda").unlink()
  assert sharding.isolated_profile(prefix, build) == tree
  (build / "main.gcda").touch()
  with pytest.raises(RuntimeError, match="pre-existing"):
    sharding.materialize(tree, build)


@pytest.mark.skipif(sys.platform != "linux" or any(shutil.which(name) is None
                    for name in ("gcc", "gcov", "gcov-tool")), reason="requires Linux GCC profiling tools")
def test_coverage_sharding_real_gcc_merge_retains_subsequent_unpartitioned_writes(tmp_path):
  build = tmp_path / "build"
  build.mkdir()
  source = tmp_path / "sample.c"
  source.write_text("""
#include <stdlib.h>
int choose(int x) {
  if (x == 1) return 1;
  if (x == 2) return 2;
  return 3;
}
int main(int argc, char **argv) { return choose(atoi(argv[1])) == atoi(argv[1]) ? 0 : 1; }
""", encoding="utf-8")
  binary = build / "sample"
  subprocess.run(["gcc", "--coverage", "-O0", "-g", str(source), "-o", str(binary)],
                 check=True, capture_output=True)
  regular_env = {key: value for key, value in os.environ.items()
                 if key not in {"GCOV_PREFIX", "GCOV_PREFIX_STRIP"}}

  def run_shard(value):
    prefix = tmp_path / f"shard-{value}"
    subprocess.run([str(binary), str(value)], check=True, capture_output=True,
                   env={**regular_env, "GCOV_PREFIX": str(prefix / "gcov"), "GCOV_PREFIX_STRIP": "0"})
    return sharding.isolated_profile(prefix, build)

  with ThreadPoolExecutor(max_workers=2) as pool:
    trees = list(pool.map(run_shard, (1, 2)))
  assert not list(build.rglob("*.gcda"))
  notes = {path.name for path in build.rglob("*.gcno")}
  assert notes
  merged = sharding.merge_profiles(trees, build, tmp_path, tmp_path)
  files = sharding.materialize(merged, build)
  assert {path.with_suffix(".gcno").name for path in files} == notes

  def counts():
    note = next(build.rglob("*.gcno"))
    subprocess.run(["gcov", "--json-format", str(note)], cwd=build, check=True, capture_output=True)
    report = next(build.glob("*.gcov.json.gz"))
    with gzip.open(report, "rt", encoding="utf-8") as stream:
      payload = json.load(stream)
    report.unlink()
    function = next(fn for file in payload["files"] for fn in file["functions"]
                    if fn["name"] == "choose")
    return function["execution_count"]

  assert counts() == 2
  # The retained Python phase may load instrumented native code with no
  # GCOV_PREFIX. Existing merged counters must be incremented, not overwritten.
  subprocess.run([str(binary), "3"], env=regular_env, check=True, capture_output=True)
  assert counts() == 3
  assert {path.name for path in build.rglob("*.gcno")} == notes


@pytest.mark.parametrize("returncode,message", [(2, "test failed"), (0, "libgcov profiling error")])
def test_coverage_sharding_rejects_failed_process_or_profile_write(tmp_path, monkeypatch, returncode, message):
  suite = sharding.Suite("ef_test_all", ("example",), tmp_path, 1500)

  def failed(command, **kwargs):
    kwargs["stdout"].write(message)
    return subprocess.CompletedProcess(command, returncode)

  monkeypatch.setattr(sharding.subprocess, "run", failed)
  report = tmp_path / "report.xml"
  with pytest.raises(RuntimeError, match="exited 2|profile write error"):
    sharding.run_doctest(suite, [], report, tmp_path / "profile")
  assert message in report.with_suffix(".log").read_text(encoding="utf-8")


def test_coverage_sharding_workers_share_original_aggregate_deadline(tmp_path, monkeypatch):
  suite = sharding.Suite("ef_test_all", ("example",), tmp_path, 1500)
  remaining = []
  clock = iter([10, 11, 12, 20, 21, 22])
  monkeypatch.setattr(sharding, "monotonic", lambda: next(clock))

  def succeeds(command, **kwargs):
    remaining.append(kwargs["timeout"])
    return subprocess.CompletedProcess(command, 0)

  monkeypatch.setattr(sharding.subprocess, "run", succeeds)
  for index in range(2):
    sharding.run_doctest(suite, [], tmp_path / f"shard-{index}.xml",
                         tmp_path / f"profile-{index}", deadline=1500)
  assert remaining == [1489, 1479]


def test_coverage_sharding_timeout_fails_closed_and_retains_log(tmp_path, monkeypatch):
  suite = sharding.Suite("ef_test_all", ("example",), tmp_path, 1500)
  monkeypatch.setattr(sharding, "monotonic", lambda: 100)

  def times_out(command, **kwargs):
    assert kwargs["timeout"] == 45
    kwargs["stdout"].write("partial execution\n")
    raise subprocess.TimeoutExpired(command, kwargs["timeout"])

  monkeypatch.setattr(sharding.subprocess, "run", times_out)
  report = tmp_path / "timeout.xml"
  with pytest.raises(RuntimeError, match="configured CTest timeout of 1500s"):
    sharding.run_doctest(suite, [], report, tmp_path / "profile", deadline=145)
  assert "partial execution" in report.with_suffix(".log").read_text()
  assert "configured CTest timeout" in report.with_suffix(".log").read_text()
  with pytest.raises(RuntimeError, match="configured CTest timeout"):
    sharding.run_doctest(suite, [], tmp_path / "expired.xml",
                         tmp_path / "expired-profile", deadline=100)


def test_coverage_sharding_rejects_merge_diagnostics_even_with_zero_exit(tmp_path, monkeypatch):
  build = tmp_path / "build"
  build.mkdir()
  (build / "unit.gcno").touch()
  trees = [tmp_path / "one", tmp_path / "two"]
  for tree in trees:
    tree.mkdir()
    (tree / "unit.gcda").touch()
  monkeypatch.setattr(sharding.subprocess, "run", lambda *args, **kwargs:
                      subprocess.CompletedProcess(args, 0, stdout="", stderr="counter mismatch"))
  with pytest.raises(RuntimeError, match="merge failed/diagnosed"):
    sharding.merge_profiles(trees, build, tmp_path, tmp_path)
  assert all((tree / "unit.gcda").exists() for tree in trees)
  assert (tmp_path / "merge-1.log").read_text(encoding="utf-8") == "counter mismatch"
