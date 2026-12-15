#!/usr/bin/env python3
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any
import xml.etree.ElementTree as ET

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from python.testing.suite_manifest import load_pytest_suite_manifest, resolve_pytest_entry


DEFAULT_PYTHON_SOURCES = ("gym_envs", "python")
# Preserve the existing src/ production scope and include the extracted native
# foundation. Test implementations and the example consumer are not production.
DEFAULT_GCOVR_FILTERS = ("src/", "native/kernel/")
DEFAULT_GCOVR_EXCLUDES = ("src/tests/.*", "native/kernel/tests/.*", "native/kernel/consumer/.*")


class UnavailableCoverageReportError(RuntimeError):
    pass


def _resolve_repo_or_abs(path: str) -> Path:
    # Report destinations are host filesystem paths (including symlink
    # resolution), not the portable slash-separated suite-entry contract.
    raw = str(path).strip()
    if not raw:
        raise ValueError("paths must be non-empty")
    candidate = Path(raw)
    if not candidate.is_absolute():
        candidate = REPO_ROOT / candidate
    return candidate.resolve()


def _module_available(name: str) -> bool:
    return importlib.util.find_spec(name) is not None


def _venv_tool(name: str) -> str | None:
    executable = Path(sys.executable).resolve().with_name(name)
    if executable.exists() and os.access(executable, os.X_OK):
        return str(executable)
    return shutil.which(name)


def _python_module_tool(name: str) -> list[str] | None:
    executable = _venv_tool(name)
    if executable:
        return [executable]
    if _module_available(name):
        return [sys.executable, "-m", name]
    return None


def _run(
    cmd: list[str],
    *,
    capture: bool = False,
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    print(f"[coverage] running: {' '.join(cmd)}", flush=True)
    return subprocess.run(
        cmd,
        cwd=REPO_ROOT,
        check=False,
        text=True,
        capture_output=capture,
        env=env,
    )


def _write_captured(path: Path, proc: subprocess.CompletedProcess[str]) -> None:
    content = ""
    if proc.stdout:
        content += proc.stdout
    if proc.stderr:
        if content and not content.endswith("\n"):
            content += "\n"
        content += proc.stderr
    path.write_text(content, encoding="utf-8")


def _python_coverage(
    *,
    suite_path: Path | None,
    output_dir: Path,
    sources: list[str],
    pytest_args: list[str],
    pytest_paths: list[str] | None = None,
) -> list[dict[str, Any]]:
    if not _module_available("coverage"):
        raise UnavailableCoverageReportError(
            "coverage is not installed; install the smoke coverage dependencies first"
        )

    output_dir.mkdir(parents=True, exist_ok=True)
    data_file = output_dir / ".coverage"
    if pytest_paths:
        resolved_paths = []
        for entry in pytest_paths:
            resolved = resolve_pytest_entry(entry, REPO_ROOT)
            if resolved.missing:
                raise FileNotFoundError(f"pytest coverage path is missing: {entry}")
            resolved_paths.append(resolved.resolved)
    else:
        assert suite_path is not None, "a suite or explicit pytest paths are required"
        manifest = load_pytest_suite_manifest(suite_path, REPO_ROOT)
        if manifest.missing_entries:
            missing = "\n".join(f"  - {entry.raw}" for entry in manifest.missing_entries)
            raise FileNotFoundError(f"pytest suite {suite_path} has stale entries:\n{missing}")
        resolved_paths = [entry.resolved for entry in manifest.entries]
    source_arg = ",".join(sources)
    results: list[dict[str, Any]] = []

    # Reuse an explicitly requested pytest report; otherwise keep one beside
    # the coverage reports. Only this invocation may supply execution evidence.
    junit_path = output_dir / "python-pytest.xml"
    for index, arg in enumerate(pytest_args):
        if arg in ("--junitxml", "--junit-xml") and index + 1 < len(pytest_args):
            junit_path = _resolve_repo_or_abs(pytest_args[index + 1])
        elif arg.startswith(("--junitxml=", "--junit-xml=")):
            junit_path = _resolve_repo_or_abs(arg.split("=", 1)[1])
    junit_path.unlink(missing_ok=True)

    run_cmd = [
        sys.executable,
        "-m",
        "coverage",
        "run",
        f"--data-file={data_file}",
        f"--source={source_arg}",
        "-m",
        "pytest",
        "-q",
        *resolved_paths,
        *pytest_args,
        f"--junitxml={junit_path}",
    ]
    proc = _run(run_cmd)
    results.append({"name": "python-coverage-run", "returncode": proc.returncode})

    try:
        report = ET.parse(junit_path).getroot()
        executed = sum(
            case.find("skipped") is None and case.find("error") is None
            for case in report.iter("testcase")
        )
        execution_errors = sum(1 for _ in report.iter("error"))
        reason = "pytest reported no executed test outcomes (passed or failed)"
    except (OSError, ET.ParseError) as exc:
        executed = 0
        execution_errors = 0
        reason = f"pytest execution report is unavailable or invalid: {exc}"
    results.append({
        "name": "python-test-execution", "returncode": 0 if executed else 1,
        "executed_tests": executed, "report": str(junit_path),
        **({"reason": reason} if not executed else {}),
    })
    results.append({
        "name": "python-test-execution-errors",
        "returncode": 1 if execution_errors else 0,
        "execution_errors": execution_errors,
        "report": str(junit_path),
        **({"reason": "pytest reported one or more testcase execution errors"}
           if execution_errors else {}),
    })

    report_cmd = [
        sys.executable,
        "-m",
        "coverage",
        "report",
        f"--data-file={data_file}",
        "-m",
    ]
    report_proc = _run(report_cmd, capture=True)
    _write_captured(output_dir / "python-coverage.txt", report_proc)
    if report_proc.stdout:
        print(report_proc.stdout, end="")
    if report_proc.stderr:
        print(report_proc.stderr, end="", file=sys.stderr)
    results.append(
        {"name": "python-coverage-report", "returncode": report_proc.returncode}
    )

    xml_proc = _run(
        [
            sys.executable,
            "-m",
            "coverage",
            "xml",
            f"--data-file={data_file}",
            "-o",
            str(output_dir / "python-coverage.xml"),
        ]
    )
    results.append({"name": "python-coverage-xml", "returncode": xml_proc.returncode})

    json_proc = _run(
        [
            sys.executable,
            "-m",
            "coverage",
            "json",
            f"--data-file={data_file}",
            "-o",
            str(output_dir / "python-coverage.json"),
        ]
    )
    results.append(
        {"name": "python-coverage-json", "returncode": json_proc.returncode}
    )
    if json_proc.returncode == 0:
        payload = json.loads((output_dir / "python-coverage.json").read_text(encoding="utf-8"))
        if int(payload.get("totals", {}).get("covered_lines", 0)) <= 0:
            results.append({
                "name": "python-coverage-data",
                "returncode": 1,
                "reason": "coverage reported no executed source lines for the selected sources",
            })
    return results


def _cpp_coverage(
    *,
    object_dir: Path,
    output_dir: Path,
    filters: list[str],
    excludes: list[str],
) -> list[dict[str, Any]]:
    gcovr = _python_module_tool("gcovr")
    if not gcovr:
        raise UnavailableCoverageReportError(
            "gcovr is not installed; install the smoke coverage dependencies first"
        )
    if not object_dir.exists():
        raise UnavailableCoverageReportError(
            f"C++ coverage object directory is missing: {object_dir}"
        )
    if not any(object_dir.rglob("*.gcno")):
        raise UnavailableCoverageReportError(
            f"C++ build has no coverage instrumentation (.gcno): {object_dir}"
        )
    if not any(object_dir.rglob("*.gcda")):
        # An instrumented build without execution data is not an unavailable
        # toolchain. Never turn a forgotten/empty test run into a skipped report.
        return [{
            "name": "cpp-coverage-data",
            "returncode": 1,
            "reason": f"C++ coverage has no execution data (.gcda): {object_dir}",
        }]

    output_dir.mkdir(parents=True, exist_ok=True)
    base_cmd = [
        *gcovr,
        "-r",
        str(REPO_ROOT),
        "--object-directory",
        str(object_dir),
        # GCC can emit negative branch counts for instrumented header-only
        # control flow (GCC bug 68080).  Keep the retained report usable while
        # preserving the parser diagnostic in gcovr's warning output.
        "--gcov-ignore-parse-errors=negative_hits.warn",
        # CMake compiler-identification probes are not project objects. Their
        # generated source lives outside gcov's project working directory.
        "--gcov-exclude-directories",
        r".*/CMakeFiles/[^/]+/CompilerId[^/]*(/.*)?$",
        str(object_dir),
    ]
    for filter_pattern in filters:
        base_cmd.extend(["--filter", filter_pattern])
    for exclude_pattern in excludes:
        base_cmd.extend(["--exclude", exclude_pattern])

    # Parse this build once; all formats must describe the same observation.
    # Existing gcda may be cumulative; reporting it does not prove a fresh run.
    json_path = output_dir / "cpp-gcovr.json"
    proc = _run([
        *base_cmd,
        "--txt-summary",
        "--xml-pretty", "--xml", str(output_dir / "cpp-gcovr.xml"),
        "--json-pretty", "--json", str(json_path),
    ], capture=True)
    _write_captured(output_dir / "cpp-gcovr-summary.txt", proc)
    if proc.stdout:
        print(proc.stdout, end="")
    if proc.stderr:
        print(proc.stderr, end="", file=sys.stderr)
    results: list[dict[str, Any]] = [{"name": "cpp-gcovr", "returncode": proc.returncode}]
    if proc.returncode == 0:
        payload = json.loads(json_path.read_text(encoding="utf-8"))
        lines = [line for file in payload.get("files", []) for line in file.get("lines", [])]
        if not lines or not any(int(line.get("count", 0)) > 0 for line in lines):
            results.append({
                "name": "cpp-coverage-data",
                "returncode": 1,
                "reason": "gcovr reported no executed source lines for the selected filters",
            })
    return results


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Generate retained Python coverage and optional C++ gcovr reports from "
            "a suite manifest or an explicit pytest selection."
        )
    )
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument(
        "--suite",
        help="Pytest suite manifest; defaults to the smoke suite if no selection is given.",
    )
    selection.add_argument(
        "--pytest-paths",
        nargs="+",
        help="Files, directories or node IDs to pass directly to pytest; no new manifest.",
    )
    parser.add_argument(
        "--output-dir",
        default="coverage-reports",
        help="Directory for retained coverage reports.",
    )
    parser.add_argument(
        "--python-source",
        action="append",
        default=None,
        help=(
            "Python source root passed to coverage. Repeat to add roots; defaults "
            "to gym_envs and python."
        ),
    )
    parser.add_argument(
        "--skip-python",
        action="store_true",
        help="Skip Python coverage generation.",
    )
    parser.add_argument(
        "--cpp-object-dir",
        default=os.environ.get("CMO_BUILD_DIR", "build-coverage"),
        help="Coverage-instrumented CMake build directory for gcovr.",
    )
    parser.add_argument(
        "--gcovr-filter",
        action="append",
        default=None,
        help="gcovr source filter. Repeat to add filters; defaults to src/ and native/kernel/.",
    )
    parser.add_argument(
        "--gcovr-exclude",
        action="append",
        default=None,
        help=(
            "gcovr exclude regex. Repeat to add excludes; defaults to src/tests/.*, "
            "native/kernel/tests/.* and native/kernel/consumer/.*."
        ),
    )
    parser.add_argument(
        "--skip-cpp",
        action="store_true",
        help="Skip C++ gcovr report generation.",
    )
    parser.add_argument(
        "--allow-test-failures",
        action="store_true",
        help="Write reports but exit 0 when only the pytest coverage run failed.",
    )
    parser.add_argument(
        "--skip-unavailable-reports",
        action="store_true",
        help=(
            "Skip report families whose tools or build artifacts are unavailable, "
            "while recording the skip in metadata."
        ),
    )
    parser.add_argument(
        "--pytest-args",
        nargs=argparse.REMAINDER,
        default=[],
        help="Additional args passed through to pytest after the suite paths.",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    output_dir = _resolve_repo_or_abs(str(args.output_dir))
    output_dir.mkdir(parents=True, exist_ok=True)
    suite_path = (
        None if args.pytest_paths else _resolve_repo_or_abs(
            str(args.suite or "tests/smoke/ci_smoke_suite.json")
        )
    )

    results: list[dict[str, Any]] = []
    if not args.skip_python:
        try:
            results.extend(
                _python_coverage(
                    suite_path=suite_path,
                    output_dir=output_dir,
                    sources=list(args.python_source or DEFAULT_PYTHON_SOURCES),
                    pytest_args=list(args.pytest_args or []),
                    pytest_paths=args.pytest_paths,
                )
            )
        except UnavailableCoverageReportError as exc:
            if not args.skip_unavailable_reports:
                raise
            print(f"[coverage] skipping Python coverage: {exc}", file=sys.stderr)
            results.append(
                {
                    "name": "python-coverage",
                    "returncode": 0,
                    "skipped": str(exc),
                }
            )

    if not args.skip_cpp:
        try:
            results.extend(
                _cpp_coverage(
                    object_dir=_resolve_repo_or_abs(str(args.cpp_object_dir)),
                    output_dir=output_dir,
                    filters=list(args.gcovr_filter or DEFAULT_GCOVR_FILTERS),
                    excludes=list(args.gcovr_exclude or DEFAULT_GCOVR_EXCLUDES),
                )
            )
        except UnavailableCoverageReportError as exc:
            if not args.skip_unavailable_reports:
                raise
            print(f"[coverage] skipping C++ coverage: {exc}", file=sys.stderr)
            results.append(
                {
                    "name": "cpp-gcovr",
                    "returncode": 0,
                    "skipped": str(exc),
                }
            )

    metadata = {
        "suite": str(suite_path) if suite_path is not None else None,
        "pytest_paths": args.pytest_paths or [],
        "output_dir": str(output_dir),
        "python_sources": list(args.python_source or DEFAULT_PYTHON_SOURCES),
        "cpp_object_dir": str(_resolve_repo_or_abs(str(args.cpp_object_dir))),
        "gcovr_filters": list(args.gcovr_filter or DEFAULT_GCOVR_FILTERS),
        "gcovr_excludes": list(args.gcovr_exclude or DEFAULT_GCOVR_EXCLUDES),
        "results": results,
    }
    (output_dir / "coverage-run-metadata.json").write_text(
        json.dumps(metadata, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )

    failing = [
        result
        for result in results
        if int(result.get("returncode", 0)) != 0
        and not (
            args.allow_test_failures
            and str(result.get("name")) == "python-coverage-run"
            and int(result.get("returncode", 0)) == 1
        )
    ]
    if failing:
        print("[coverage] one or more coverage commands failed:", file=sys.stderr)
        for result in failing:
            print(
                f"  - {result['name']}: exit {result['returncode']}",
                file=sys.stderr,
            )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
