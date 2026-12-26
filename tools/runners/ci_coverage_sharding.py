"""Opt-in native coverage execution experiment; the normal CTest lane is unchanged."""
from __future__ import annotations

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import subprocess
import sys
import tempfile
from time import monotonic
import xml.etree.ElementTree as ET

from tools.runners import ci_coverage_runtime_evidence as runtime_evidence
from tools.runners import measure_test_coverage as coverage
from tools.runners.ci_compiler_cache import COVERAGE_COMPILE_FLAGS, COVERAGE_EXPLICIT_C_FLAGS, cmake_values

SELECTOR = r"^(ef_test_all|kernel_core|kernel_json)$"
EXPECTED_TESTS = {"ef_test_all", "kernel_core", "kernel_json"}
# Two workers match the existing instrumented build's conservative CPU budget.
WORKERS = 2
TIMING_HINTS = Path(__file__).with_name("ci_coverage_timing_hints.json")
Case = tuple[str, str, int, str]  # suite, source file, line, name


@dataclass(frozen=True)
class Suite:
    name: str
    command: tuple[str, ...]
    cwd: Path
    timeout_seconds: int


@dataclass(frozen=True)
class Observation:
    case: Case
    status: str
    assertions: tuple[int, int] | None = None
    subcases: tuple = ()


def require(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


def write_json(path: Path, data: object) -> None:
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def configured_ctest_timeout(build: Path) -> int:
    """Use the same positive timeout as the original CTest command."""
    cache = cmake_values(build).get("DART_TESTING_TIMEOUT", "")
    dart = [line.partition(":")[2].strip()
            for line in (build / "DartConfiguration.tcl").read_text(encoding="utf-8").splitlines()
            if line.startswith("TimeOut:")]
    require(len(dart) == 1 and cache == dart[0]
            and cache.isascii() and cache.isdecimal() and int(cache) > 0,
            "missing, invalid or inconsistent configured CTest timeout")
    return int(cache)


def configured_suites(build: Path, output: Path) -> list[Suite]:
    result = subprocess.run(
        ["ctest", "--test-dir", str(build), "-L", "nightly", "-R", SELECTOR,
         "--show-only=json-v1"], check=True, capture_output=True, text=True,
    )
    (output / "ctest-inventory.json").write_text(result.stdout, encoding="utf-8")
    tests = json.loads(result.stdout)["tests"]
    require(Counter(test["name"] for test in tests) == Counter(EXPECTED_TESTS),
            "configured CTest selection has missing, extra or duplicate suites")
    timeout_seconds = configured_ctest_timeout(build)
    suites = []
    for test in tests:
        properties = {entry["name"]: entry["value"] for entry in test["properties"]}
        # Do not silently bypass a newly added CTest fixture, timeout, environment,
        # dependency, skip/expected-failure rule, wrapper or other execution policy.
        require(set(properties) == {"LABELS", "WORKING_DIRECTORY"}
                and "nightly" in properties["LABELS"],
                f"unsupported CTest properties for {test['name']}: {properties}")
        command = tuple(test["command"])
        require(len(command) == 1 and Path(command[0]).is_file()
                and Path(command[0]).resolve().is_relative_to(build),
                f"unsupported CTest command for {test['name']}: {command}")
        cwd = Path(properties["WORKING_DIRECTORY"])
        require(cwd.is_absolute() and cwd.is_dir(), f"invalid CTest cwd: {cwd}")
        suites.append(Suite(test["name"], command, cwd, timeout_seconds))
    return suites


def case_identity(element: ET.Element, suite: str) -> Case:
    return (suite, element.attrib["filename"], int(element.attrib["line"]),
            element.attrib["name"])


def boolean(value: str) -> bool:
    require(value in {"true", "false"}, f"invalid doctest boolean {value!r}")
    return value == "true"


def discovery_report(path: Path) -> list[tuple[Case, bool]]:
    report = ET.parse(path).getroot()
    require(report.tag == "doctest", f"unexpected doctest report: {path}")
    cases = [
        (case_identity(case, case.get("testsuite", "")), boolean(case.attrib["skipped"]))
        for case in report.findall("TestCase")
    ]
    summary = report.find("OverallResultsTestCases")
    require(summary is not None and int(summary.attrib["unskipped"]) == len(cases)
            and bool(cases), f"incomplete or empty inventory: {path}")
    return cases


def subcase_tree(element: ET.Element) -> tuple:
    return tuple(
        (node.attrib["name"], node.attrib["filename"], int(node.attrib["line"]),
         subcase_tree(node))
        for node in element.findall("SubCase")
    )


def execution_report(path: Path) -> list[Observation]:
    report = ET.parse(path).getroot()
    require(report.tag == "doctest", f"unexpected doctest report: {path}")
    observations = []
    for suite in report.findall("TestSuite"):
        for case in suite.findall("TestCase"):
            identity = case_identity(case, suite.get("name", ""))
            if boolean(case.get("skipped", "false")):
                require(case.find("OverallResultsAsserts") is None,
                        f"skipped case includes execution result: {identity}")
                observations.append(Observation(identity, "skipped"))
                continue
            assertions = case.find("OverallResultsAsserts")
            require(assertions is not None, f"case has no outcome: {identity}")
            status = "passed" if boolean(assertions.attrib["test_case_success"]) else "failed"
            observations.append(Observation(
                identity, status,
                (int(assertions.attrib["successes"]), int(assertions.attrib["failures"])),
                subcase_tree(case),
            ))
    summary = report.find("OverallResultsTestCases")
    statuses = Counter(obs.status for obs in observations)
    require(summary is not None and bool(observations)
            and all(int(summary.attrib[key]) == statuses[status]
                    for key, status in (("successes", "passed"), ("failures", "failed"),
                                        ("skipped", "skipped"))),
            f"incomplete or inconsistent execution report: {path}")
    return observations


def compare_cases(expected: Counter, observed: Counter, context: str) -> None:
    if expected != observed:
        raise RuntimeError(
            f"{context}: identity/status/multiplicity mismatch; "
            f"missing={list((expected - observed).items())[:10]}, "
            f"unexpected={list((observed - expected).items())[:10]}"
        )


def source_counts(inventory: list[tuple[Case, bool]]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for case, skipped in inventory:
        counts[case[1]] = counts.get(case[1], 0) + int(not skipped)
    return counts


def load_timing_hints(path: Path = TIMING_HINTS) -> dict:
    """Load measured scheduling hints, never an authority on test membership."""
    profile = json.loads(path.read_text(encoding="utf-8"))
    require(isinstance(profile, dict) and type(profile.get("schema_version")) is int
            and profile["schema_version"] == 1
            and isinstance(profile.get("provenance"), dict)
            and isinstance(profile.get("files"), dict) and bool(profile["files"]),
            f"invalid Coverage timing hint profile: {path}")
    provenance = profile["provenance"]
    checkout = provenance.get("checkout")
    require(type(provenance.get("run_id")) is int and provenance["run_id"] > 0
            and isinstance(checkout, str) and len(checkout) == 40
            and all(char in "0123456789abcdef" for char in checkout)
            and all(isinstance(provenance.get(key), str) and bool(provenance[key])
                    for key in ("compiler", "flags", "report")),
            f"missing Coverage timing hint provenance: {path}")
    for file, row in profile["files"].items():
        key = PurePosixPath(file)
        require(bool(key.parts) and not key.is_absolute() and ".." not in key.parts
                and key.as_posix() == file and isinstance(row, dict)
                and type(row.get("active_cases")) is int and row["active_cases"] > 0
                and type(row.get("duration_us")) is int and row["duration_us"] >= 0,
                f"invalid Coverage timing hint for {file!r}: {path}")
    require(sum(row["duration_us"] for row in profile["files"].values()) > 0,
            f"Coverage timing hints have no measured duration: {path}")
    return profile


def timing_weights(counts: dict[str, int], root: Path, profile: dict) -> tuple[dict[str, int], list[str]]:
    """Estimate from per-file mean time; unseen files use the global mean."""
    hints = profile["files"]
    total_us = sum(row["duration_us"] for row in hints.values())
    total_cases = sum(row["active_cases"] for row in hints.values())
    weights = {}
    unknown = []
    for file, count in counts.items():
        path = Path(file)
        relative = path.relative_to(root) if path.is_absolute() and path.is_relative_to(root) else path
        row = hints.get(relative.as_posix())
        if row is None:
            unknown.append(file)
            duration, measured_cases = total_us, total_cases
        else:
            duration, measured_cases = row["duration_us"], row["active_cases"]
        # Integer weights keep tie-breaking deterministic, even for very fast
        # cases. Newly discovered active cases always contribute positive work.
        weights[file] = max(count, (duration * count + measured_cases - 1) // measured_cases)
    return weights, unknown


def partition(inventory: list[tuple[Case, bool]],
              weights: dict[str, int] | None = None) -> list[list[str]]:
    """Minimize the larger estimated workload across two contiguous whole-file groups."""
    counts = source_counts(inventory)
    if weights is None:
        weights = counts
    require(weights.keys() == counts.keys() and
            all(weights[file] >= count for file, count in counts.items()),
            "partition weights must cover every discovered source with positive active work")
    files = list(counts)
    total = sum(weights.values())
    active = sum(counts.values())
    candidates = []
    left_weight = left_count = 0
    for index, file in enumerate(files[:-1], 1):
        left_weight += weights[file]
        left_count += counts[file]
        if 0 < left_count < active:
            candidates.append((abs(2 * left_weight - total), index))
    require(bool(candidates), "aggregate needs active cases in at least two source files")
    _, split = min(candidates)
    return [files[:split], files[split:]]


def source_filter(files: list[str]) -> str:
    # doctest has a wildcard-list syntax, not a literal path option.
    require(all(file and not any(char in file for char in "*?\\,") for file in files),
            "source paths contain unsupported doctest filter metacharacters")
    return "--source-file=" + ",".join(files)


def run_doctest(suite: Suite, args: list[str], report: Path, profile: Path,
                *, deadline: float | None = None) -> float:
    profile.mkdir(parents=True)
    temporary = profile / "tmp"
    temporary.mkdir()
    env = {
        **os.environ,
        "GCOV_PREFIX": str(profile / "gcov"),
        "GCOV_PREFIX_STRIP": "0",
        "TMPDIR": str(temporary), "TMP": str(temporary), "TEMP": str(temporary),
    }
    command = [*suite.command, *args, "--reporters=xml", f"--out={report}"]
    print(f"[coverage-sharding] {report.stem}: {suite.name}", flush=True)
    start = monotonic()
    if deadline is None:
        deadline = start + suite.timeout_seconds
    timeout_message = (f"{report.stem}: {suite.name} exceeded its configured "
                       f"CTest timeout of {suite.timeout_seconds}s; see {report} and log")
    with report.with_suffix(".log").open("w", encoding="utf-8") as log:
        remaining = deadline - monotonic()
        require(remaining > 0, timeout_message)
        try:
            proc = subprocess.run(command, cwd=suite.cwd, env=env, stdout=log,
                                  stderr=subprocess.STDOUT, check=False, timeout=remaining)
        except subprocess.TimeoutExpired as exc:
            log.write(f"\n{timeout_message}\n")
            raise RuntimeError(timeout_message) from exc
    end = monotonic()
    require(end <= deadline, timeout_message)
    elapsed = end - start
    with report.with_suffix(".log").open("rb") as log:
        require(not any(b"libgcov profiling error" in line.lower() for line in log),
                f"{report.stem}: GCC reported a profile write error")
    require(proc.returncode == 0,
            f"{report.stem}: {suite.name} exited {proc.returncode}; see {report} and log")
    return elapsed


def discover(suite: Suite, output: Path, scratch: Path) -> list[tuple[Case, bool]]:
    all_report = output / f"{suite.name}-inventory.xml"
    active_report = output / f"{suite.name}-active.xml"
    # Discovery itself runs an instrumented executable. Never merge those counters.
    for report, args, label in (
        (all_report, ["--list-test-cases", "--no-skip"], "all"),
        (active_report, ["--list-test-cases"], "active"),
    ):
        profile = scratch / f"{suite.name}-{label}-discovery"
        run_doctest(suite, args, report, profile)
        shutil.rmtree(profile)
    complete = discovery_report(all_report)
    active = discovery_report(active_report)
    compare_cases(Counter((case, False) for case, skipped in complete if not skipped),
                  Counter(active), f"{suite.name} original active selection")
    return complete


def run_selection(suite: Suite, inventory: list[tuple[Case, bool]],
                  files: list[str] | None, report: Path, prefix: Path,
                  *, deadline: float) -> tuple[list[Observation], float]:
    expected = Counter(
        (case, "skipped" if skipped or (files is not None and case[1] not in files) else "passed")
        for case, skipped in inventory
    )
    elapsed = run_doctest(
        suite, ["--duration=true", *(["--case-sensitive", source_filter(files)] if files else [])],
        report, prefix, deadline=deadline,
    )
    observations = execution_report(report)
    compare_cases(expected, Counter((obs.case, obs.status) for obs in observations), report.stem)
    # Check the relative order within each original whole-file selection too.
    require([obs.case for obs in observations if obs.status != "skipped"] ==
            [case for case, skipped in inventory
             if not skipped and (files is None or case[1] in files)],
            f"{report.stem}: doctest changed execution order")
    return observations, elapsed


def profile_files(tree: Path, build: Path) -> set[Path]:
    require(tree.is_dir() and not tree.is_symlink(), f"missing profile tree: {tree}")
    paths = set()
    for path in tree.rglob("*.gcda"):
        relative = path.relative_to(tree)
        notes = (build / relative).with_suffix(".gcno")
        require(path.is_file() and not path.is_symlink()
                and path.resolve().is_relative_to(tree)
                and notes.is_file() and not notes.is_symlink()
                and notes.resolve().is_relative_to(build),
                f"profile has no corresponding build notes: {path}")
        paths.add(relative)
    require(bool(paths), f"no execution data: {tree}")
    return paths


def isolated_profile(prefix: Path, build: Path) -> Path:
    root = prefix / "gcov"
    tree = root / build.relative_to(build.anchor)
    owned = profile_files(tree, build)
    require({tree / path for path in owned} == set(root.rglob("*.gcda")),
            f"GCC wrote execution data outside the selected build path: {prefix}")
    return tree


def ensure_clean(build: Path) -> None:
    require(not any(build.rglob("*.gcda")),
            f"unexpected pre-existing gcov execution data in {build}; use a fresh build")


def merge_profiles(trees: list[Path], build: Path, scratch: Path, output: Path) -> Path:
    require(bool(trees), "no profiles to merge")
    require(len(set(trees)) == len(trees) and all(
        tree.resolve().is_relative_to(scratch.resolve()) and tree.resolve() != scratch.resolve()
        for tree in trees
    ), "merge sources must be distinct owned scratch profiles")
    merged = trees[0]
    union = profile_files(merged, build)
    for index, tree in enumerate(trees[1:], 1):
        union |= profile_files(tree, build)
        destination = scratch / f"merge-{index}"
        require(not destination.exists(), f"merge destination already exists: {destination}")
        result = subprocess.run(
            ["gcov-tool", "merge", str(merged), str(tree), "-o", str(destination)],
            check=False, capture_output=True, text=True,
        )
        (output / f"merge-{index}.log").write_text(result.stdout + result.stderr, encoding="utf-8")
        # Reject warnings as well as failures: gcov-tool may otherwise discard
        # inconsistent counters while leaving seemingly valid files.
        require(result.returncode == 0 and not (result.stdout + result.stderr).strip(),
                f"gcov-tool merge failed/diagnosed an inconsistency; see merge-{index}.log")
        require(profile_files(destination, build) == union,
                f"gcov-tool merge lost or introduced profile paths at step {index}")
        # Sources are owned by this phase's disposable scratch tree.
        # Do not keep a full extra intermediate profile per merge.
        shutil.rmtree(merged)
        shutil.rmtree(tree)
        merged = destination
    return merged


def materialize(tree: Path, build: Path) -> set[Path]:
    paths = profile_files(tree, build)
    ensure_clean(build)
    for path in sorted(paths):
        shutil.copy2(tree / path, build / path)
    require({(build / path) for path in paths} == set(build.rglob("*.gcda")),
            "published profile inventory mismatch")
    return paths


def coverage_presence(value: object, key: str = "") -> object:
    # Counts differ naturally (binary startup, repeated initialization). Preserve
    # all identity/structure, covered vs uncovered lines/branches/functions/calls
    # and block coverage, including non-code/excluded markers. A structural
    # difference or new uncovered/covered element is not a passing experiment.
    if key in {"count", "execution_count", "returned"}:
        require(type(value) is int, f"unsupported gcovr counter: {value!r}")
        return value > 0
    if isinstance(value, dict):
        return {field: coverage_presence(item, field) for field, item in value.items()}
    if isinstance(value, list):
        return [coverage_presence(item) for item in value]
    return value


class CoverageParityError(RuntimeError):
    """Complete reports were compared, but their covered identities differ."""


def compare_coverage(serial: Path, sharded: Path, output: Path, *,
                     filename: str = "coverage-parity.json") -> None:
    def by_file(path: Path) -> tuple[str, dict]:
        raw = json.loads(path.read_text(encoding="utf-8"))
        files = raw["files"]
        require(isinstance(raw["gcovr/format_version"], str) and isinstance(files, list),
                f"unsupported gcovr report: {path}")
        for file in files:
            require(isinstance(file["lines"], list) and isinstance(file["functions"], list),
                    f"incomplete gcovr file: {file['file']}")
            for line in file["lines"]:
                require(type(line["line_number"]) is int and type(line["count"]) is int
                        and isinstance(line["branches"], list)
                        and all(type(branch["count"]) is int for branch in line["branches"]),
                        f"incomplete gcovr line or branch: {file['file']}")
            for function in file["functions"]:
                require(isinstance(function["name"], str) and type(function["execution_count"]) is int,
                        f"incomplete gcovr function: {file['file']}")
        # Canonicalize and digest one file at a time to bound comparison memory.
        # This encodes every retained identity, multiplicity and presence bit,
        # not merely the aggregate percentages.
        result = {
            file["file"]: hashlib.sha256(json.dumps(
                coverage_presence(file), sort_keys=True, separators=(",", ":"),
            ).encode("utf-8")).hexdigest()
            for file in files
        }
        require(bool(files) and len(result) == len(files),
                f"empty or duplicate gcovr source inventory: {path}")
        return raw["gcovr/format_version"], result

    baseline_version, baseline = by_file(serial)
    candidate_version, candidate = by_file(sharded)
    require(baseline_version == candidate_version, "gcovr report formats differ")
    missing = sorted(set(baseline) - set(candidate))
    extra = sorted(set(candidate) - set(baseline))
    changed = sorted(file for file in set(baseline) & set(candidate)
                     if baseline[file] != candidate[file])
    write_json(output / filename, {
        "missing_files": missing, "extra_files": extra, "changed_files": changed,
        "serial_files": len(baseline), "sharded_files": len(candidate),
        "match": not (missing or extra or changed),
    })
    if missing or extra or changed:
        raise CoverageParityError(
            f"covered/uncovered gcovr identities differ; see {filename} and full JSON reports")


def record_coverage_comparison(first: Path, second: Path, output: Path, evidence: dict,
                               filename: str) -> None:
    # A real identity mismatch is a failed experiment, but collecting the
    # remaining profile reports first distinguishes control instability from
    # sharding-specific changes. Malformed/incomplete evidence still aborts
    # immediately; only the explicit covered-identity failure is deferred.
    try:
        compare_coverage(first, second, output, filename=filename)
    except CoverageParityError as exc:
        print(f"[coverage-sharding] recorded failed comparison: {exc}", flush=True)
        matched = False
    else:
        matched = True
    evidence.setdefault("coverage_comparisons", {})[filename] = matched
    write_json(output / "execution.json", evidence)


def require_coverage_comparisons(evidence: dict) -> None:
    expected = {"xml-control-coverage-parity.json", "coverage-parity.json",
                "serial-sharded-coverage-parity.json"}
    results = evidence.get("coverage_comparisons", {})
    require(set(results) == expected and all(value is True for value in results.values()),
            f"covered/uncovered gcovr identities differ or comparison missing: {results}")


def retained_cpp_report(build: Path, output: Path) -> Path:
    results = coverage._cpp_coverage(
        object_dir=build, output_dir=output,
        filters=list(coverage.DEFAULT_GCOVR_FILTERS), excludes=list(coverage.DEFAULT_GCOVR_EXCLUDES),
    )
    require(all(result["returncode"] == 0 for result in results),
            f"retained C++ reporting failed: {results}")
    return output / "cpp-gcovr.json"


def original_ctest(build: Path, output: Path) -> tuple[set[Path], float]:
    """Run the literal old coverage test command, with no changed reporter or environment."""
    ensure_clean(build)
    output.mkdir()
    start = monotonic()
    with (output / "ctest.log").open("w", encoding="utf-8") as log:
        proc = subprocess.run(
            ["ctest", "--test-dir", str(build), "-L", "nightly", "-R", SELECTOR,
             "--output-on-failure", "--no-tests=error"],
            cwd=coverage.REPO_ROOT, stdout=log, stderr=subprocess.STDOUT, check=False,
        )
    elapsed = monotonic() - start
    test_log = build / "Testing" / "Temporary" / "LastTest.log"
    if test_log.is_file():
        shutil.copy2(test_log, output / "LastTest.log")
    require(proc.returncode == 0, f"original CTest control failed; see {output / 'ctest.log'}")
    require(test_log.is_file(), "original CTest did not produce an execution log")
    with (output / "LastTest.log").open("rb") as log:
        require(not any(b"libgcov profiling error" in line.lower() for line in log),
                "original CTest control reported a profile write error")
    return profile_files(build, build), elapsed


def clear_owned(build: Path, paths: set[Path]) -> None:
    # Fresh-build invariant: remove only data this invocation observed/created,
    # never coverage notes or unrelated execution data.
    require(set(build.rglob("*.gcda")) == {build / path for path in paths},
            "profile inventory changed before cleanup")
    for path in paths:
        (build / path).unlink()
    ensure_clean(build)


def tool_evidence(build: Path, *, diagnostic_header_exclusion: bool = False) -> dict:
    def call(command: list[str]) -> str:
        return subprocess.run(command, cwd=Path(__file__).resolve().parents[2],
                              check=True, capture_output=True, text=True).stdout.strip()

    cache = cmake_values(build)
    compilers = {key: cache[key] for key in ("CMAKE_C_COMPILER", "CMAKE_CXX_COMPILER")
                 if key in cache}
    require(set(compilers) == {"CMAKE_C_COMPILER", "CMAKE_CXX_COMPILER"}, "missing configured compiler")
    compile_flags = {key: cache.get(key) for key in ("CMAKE_C_FLAGS", "CMAKE_CXX_FLAGS")}
    omit_external = cache.get("EF_COVERAGE_OMIT_EXTERNAL_FLECS_COUNTERS") == "ON"
    expected_flags = {
        "CMAKE_C_FLAGS": COVERAGE_EXPLICIT_C_FLAGS if omit_external else COVERAGE_COMPILE_FLAGS,
        "CMAKE_CXX_FLAGS": COVERAGE_COMPILE_FLAGS,
    }
    if diagnostic_header_exclusion:
        # This branch is dedicated to a diagnostic experiment. The ordinary
        # qualification path never sets this flag or accepts any selector.
        from tools.runners.ci_coverage_header_probe import exclusion_flag
        require(not omit_external, "isolate one coverage-scope change at a time")
        expected_flags["CMAKE_CXX_FLAGS"] += " " + exclusion_flag(build)
    require(compile_flags == expected_flags,
            f"expected exact atomic GCC Coverage compiler flags: {compile_flags}")
    reporting_tool = coverage._python_module_tool("gcovr")
    require(reporting_tool is not None, "gcovr required for retained native reporting")
    gcov_tool_version = call(["gcov-tool", "--version"]).splitlines()[0]
    gcov_version = call(["gcov", "--version"]).splitlines()[0]
    require(gcov_tool_version.split()[-1] == gcov_version.split()[-1],
            "gcov and gcov-tool versions differ")
    versions = {name: call([path, "--version"]).splitlines()[0]
                for name, path in compilers.items()}
    require(all(version.split()[-1] == gcov_version.split()[-1] for version in versions.values()),
            "configured compiler and gcov versions differ")
    return {
        "checkout": call(["git", "rev-parse", "HEAD"]),
        "checkout_tree": call(["git", "rev-parse", "HEAD^{tree}"]),
        "checkout_tracked_status": call(["git", "status", "--porcelain", "--untracked-files=no"]),
        "compilers": compilers,
        "compile_flags": compile_flags,
        "omit_external_flecs_counters": omit_external,
        "optimize_external_flecs": cache.get("EF_COVERAGE_OPTIMIZE_EXTERNAL_FLECS") == "ON",
        "compiler_versions": versions,
        "gcov": gcov_version, "gcov_tool": gcov_tool_version,
        "gcovr": call([*reporting_tool, "--version"]),
        "ctest": call(["ctest", "--version"]),
        "available_cpus": len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else os.cpu_count(),
        "free_build_bytes": shutil.disk_usage(build).free,
    }


def execute(build: Path, output: Path, mode: str, *, diagnostic_header_exclusion: bool = False) -> None:
    require(not any(os.environ.get(key) for key in
                    ("EF_COMPOSITION_PARITY_REPORT_PATH", "GCOV_PREFIX", "GCOV_PREFIX_STRIP")),
            "external composition report or gcov redirection is incompatible with isolated coverage")
    require(build.is_dir() and any(build.rglob("*.gcno")), f"missing instrumented build: {build}")
    ensure_clean(build)
    output.mkdir(parents=True, exist_ok=False)
    require(shutil.which("gcov-tool") is not None, "gcov-tool is required")
    suites = configured_suites(build, output)
    start = monotonic()
    evidence: dict = {
        "mode": mode, "workers": WORKERS, "runs": {},
        "ctest_timeout_seconds": {suite.name: suite.timeout_seconds for suite in suites},
        "environment": tool_evidence(build, diagnostic_header_exclusion=diagnostic_header_exclusion),
        "original_ctest": ["ctest", "--test-dir", str(build), "-L", "nightly", "-R",
                           SELECTOR, "--output-on-failure", "--no-tests=error"],
    }
    write_json(output / "execution.json", evidence)

    if mode == "compare":
        control_dir = output / "ctest-control"
        with runtime_evidence.measure(output / "ctest-control-runtime.json"):
            control_paths, control_seconds = original_ctest(build, control_dir)
        evidence["runs"]["ctest-control"] = {
            "phase_wall_seconds": control_seconds, "profile_files": len(control_paths),
            "profile_inventory": sorted(map(str, control_paths)),
        }
        write_json(output / "execution.json", evidence)
        control_report = retained_cpp_report(build, control_dir)
        clear_owned(build, control_paths)

    with tempfile.TemporaryDirectory(prefix="coverage-profiles-", dir=build.parent) as temp:
        scratch = Path(temp)
        discovery_start = monotonic()
        inventories = {suite.name: discover(suite, output, scratch) for suite in suites}
        aggregate = inventories["ef_test_all"]
        counts = source_counts(aggregate)
        profile = load_timing_hints()
        weights, unknown = timing_weights(counts, Path(__file__).resolve().parents[2], profile)
        groups = partition(aggregate, weights)
        count_groups = partition(aggregate)
        evidence["partition"] = {
            "strategy": "measured-contiguous-two-way",
            "timing_provenance": profile["provenance"],
            "estimated_file_us": weights,
            "unknown_sources": unknown,
            "estimated_shard_us": [sum(weights[file] for file in group) for group in groups],
            "count_baseline_groups": count_groups,
            "count_baseline_estimated_shard_us": [
                sum(weights[file] for file in group) for group in count_groups
            ],
        }
        evidence["discovery_wall_seconds"] = monotonic() - discovery_start
        evidence["source_groups"] = groups
        evidence["active_counts"] = {
            suite.name: sum(not skipped for _, skipped in inventories[suite.name]) for suite in suites
        }
        evidence["shard_active_counts"] = [
            sum(not skipped and case[1] in group
                for case, skipped in inventories["ef_test_all"])
            for group in groups
        ]
        write_json(output / "execution.json", evidence)

        def run_phase(phase: str) -> tuple[dict[str, Counter], set[Path]]:
            phase_start = monotonic()
            folder = output / phase
            folder.mkdir()
            work = scratch / phase
            work.mkdir()
            all_observations = {}
            all_trees = []
            timings = {}
            profile_inventories = {}
            for suite in suites:
                selections = groups if phase == "sharded" and suite.name == "ef_test_all" else [None]
                inventory = inventories[suite.name]
                # CTest gives the original aggregate one wall-clock budget, not
                # one budget per partition. Independent kernels retain theirs.
                deadline = monotonic() + suite.timeout_seconds

                def run_one(index: int, files: list[str] | None):
                    name = f"{suite.name}-{index + 1}"
                    prefix = work / name
                    observations, elapsed = run_selection(
                        suite, inventory, files, folder / f"{name}.xml", prefix, deadline=deadline)
                    return observations, elapsed, isolated_profile(prefix, build)

                if len(selections) > 1:
                    # Only the aggregate shards are concurrent. Both independent
                    # kernel suites remain unpartitioned and execute in CTest order.
                    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
                        futures = [pool.submit(run_one, index, files)
                                   for index, files in enumerate(selections)]
                        runs = [future.result() for future in futures]
                else:
                    runs = [run_one(0, None)]

                observations = Counter(obs for rows, _, _ in runs for obs in rows
                                       if obs.status != "skipped")
                compare_cases(Counter(case for case, skipped in inventory if not skipped),
                              Counter(obs.case for obs in observations.elements()),
                              f"{phase}/{suite.name} complete executed case union")
                all_observations[suite.name] = observations
                trees = [tree for _, _, tree in runs]
                object_sets = [profile_files(tree, build) for tree in trees]
                require(all(paths == object_sets[0] for paths in object_sets),
                        f"{suite.name}: aggregate shards emitted different object inventories")
                profile_inventories[suite.name] = sorted(map(str, object_sets[0]))
                all_trees.extend(trees)
                timings[suite.name] = [elapsed for _, elapsed, _ in runs]

            merge_start = monotonic()
            paths = materialize(merge_profiles(all_trees, build, work, folder), build)
            shutil.rmtree(work)
            merge_seconds = monotonic() - merge_start
            evidence["runs"][phase] = {
                "execution_seconds": timings, "phase_wall_seconds": monotonic() - phase_start,
                "merge_and_publish_seconds": merge_seconds,
                "profile_files": len(paths), "profile_inventory": profile_inventories,
            }
            write_json(output / "execution.json", evidence)
            return all_observations, paths

        if mode == "compare":
            with runtime_evidence.measure(output / "serial-runtime.json"):
                baseline, serial_paths = run_phase("serial")
            serial_report = retained_cpp_report(build, output / "serial")
            require(control_paths == serial_paths,
                    "original CTest vs XML control .gcda object inventories differ")
            record_coverage_comparison(control_report, serial_report, output, evidence,
                                       "xml-control-coverage-parity.json")
            clear_owned(build, serial_paths)
        with runtime_evidence.measure(output / "sharded-runtime.json"):
            candidate, sharded_paths = run_phase("sharded")
        if mode == "compare":
            require(serial_paths == sharded_paths and
                    evidence["runs"]["serial"]["profile_inventory"] ==
                    evidence["runs"]["sharded"]["profile_inventory"],
                    "serial vs sharded .gcda object inventories differ")
            for suite in suites:
                compare_cases(baseline[suite.name], candidate[suite.name],
                              f"{suite.name} serial vs sharded outcomes/assertions/subcases")
            sharded_report = retained_cpp_report(build, output / "sharded")
            record_coverage_comparison(control_report, sharded_report, output, evidence,
                                       "coverage-parity.json")
            record_coverage_comparison(serial_report, sharded_report, output, evidence,
                                       "serial-sharded-coverage-parity.json")
    evidence["total_wall_seconds"] = monotonic() - start
    evidence["discovery_case_parity"] = True
    evidence["serial_case_parity"] = mode == "compare"
    evidence["original_ctest_cpp_presence_parity"] = (
        mode == "compare" and all(evidence["coverage_comparisons"].values()))
    write_json(output / "execution.json", evidence)
    if mode == "compare":
        require_coverage_comparisons(evidence)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--mode", choices=("sharded", "compare"), required=True)
    args = parser.parse_args()
    try:
        execute(args.build.resolve(), args.output.resolve(), args.mode)
    except (OSError, RuntimeError, ValueError, KeyError, ET.ParseError, subprocess.SubprocessError) as exc:
        print(f"[coverage-sharding] error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
