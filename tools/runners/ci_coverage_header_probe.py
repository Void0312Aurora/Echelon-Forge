"""Paired diagnostic of out-of-report JSON header instrumentation, not qualification.

Only the pinned third-party header directory may lose counters, never source
owned by the project. Compare actual compile commands, every compiler-note
function identity, all executed native observations and retained coverage.
The ordinary workflow and default coverage instrumentation remain unchanged.
"""
from __future__ import annotations

from collections import Counter
import json
from pathlib import Path
import re
import shlex
import subprocess
import sys

from tools.runners import ci_coverage_runtime_evidence as resources
from tools.runners import ci_coverage_sharding as sharding
from tools.runners.ci_compiler_cache import COVERAGE_COMPILE_FLAGS

HEADER_ROOT = "_deps/nlohmann_json-src/include/nlohmann"
FUNCTION = re.compile(r"FUNCTION ident=.*?, `(.*)' (.*):(\d+:\d+-\d+:\d+(?:, [^\n]*)?)$")


def exclusion_flag(build: Path) -> str:
    root = str(build.resolve() / HEADER_ROOT)
    # The hosted workspace has a simple absolute path. Reject paths that
    # would require shell/regex escaping rather than broadening the selector.
    sharding.require(re.fullmatch(r"/[A-Za-z0-9_/-]+", root) is not None,
                     "unsupported path for exact external-header probe")
    return f"-fprofile-exclude-files=^{root}/.*"


def run(*args: str, **kwargs):
    return subprocess.run(args, check=True, **kwargs)


def configure(build: Path, filtered: bool) -> None:
    flags = COVERAGE_COMPILE_FLAGS + (f" {exclusion_flag(build)}" if filtered else "")
    run("cmake", "-S", ".", "-B", str(build), "-G", "Ninja",
        "-DCMAKE_BUILD_TYPE=Debug", "-DCMAKE_EXPORT_COMPILE_COMMANDS=ON",
        "-DBUILD_TESTING=ON", "-DEF_KERNEL_BUILD_TESTS=ON", "-DEF_KERNEL_WITH_JSON=ON",
        "-DEF_KERNEL_SHALLOW_FETCH=ON",
        f"-DPython_EXECUTABLE={sys.executable}", f"-DCMAKE_C_FLAGS={COVERAGE_COMPILE_FLAGS}",
        f"-DCMAKE_CXX_FLAGS={flags}", "-DCMAKE_EXE_LINKER_FLAGS=--coverage",
        "-DCMAKE_SHARED_LINKER_FLAGS=--coverage")
    run("cmake", "--build", str(build), "--target", "ef_core", "ef_py", "ef_test",
        "ef_kernel_test", "ef_kernel_json_test", "-j2")


def canonical_commands(build: Path, filtered: bool) -> Counter:
    rows = json.loads((build / "compile_commands.json").read_text(encoding="utf-8"))
    result = Counter()
    seen = 0
    for row in rows:
        args = shlex.split(row["command"])
        selectors = [a for a in args if a.startswith(("-fprofile-exclude-files", "-fprofile-filter-files"))]
        is_cpp = Path(row["file"]).suffix in {".cpp", ".cxx", ".cc", ".C"}
        expected = [exclusion_flag(build)] if filtered and is_cpp else []
        sharding.require(selectors == expected, f"unexpected profile selector: {row['file']}")
        seen += is_cpp
        if expected:
            args.remove(expected[0])
        normalized = [row["file"], row["directory"], *args]
        result[tuple(s.replace(str(build), "<build>") for s in normalized)] += 1
    sharding.require(seen > 0, "no C++ compile commands")
    return result


def note_functions(build: Path) -> Counter:
    """Inspect actual .gcno metadata, including unexecuted project functions."""
    result = Counter()
    for note in sorted(build.rglob("*.gcno")):
        text = run("gcov-dump", "-p", str(note), capture_output=True, text=True).stdout
        cwd_rows = [line.partition(":cwd: ")[2] for line in text.splitlines() if ":cwd: " in line]
        sharding.require(len(cwd_rows) == 1, f"missing compiler working directory: {note}")
        for line in text.splitlines():
            if "FUNCTION ident=" not in line:
                continue
            match = FUNCTION.search(line)
            sharding.require(match is not None, f"unsupported compiler-note identity: {note}")
            name, file, location = match.groups()
            source = str((Path(cwd_rows[0]) / file).resolve()).replace(str(build), "<build>")
            result[(note.relative_to(build).as_posix(), name, source, location)] += 1
    sharding.require(bool(result), "empty compiler-note function inventory")
    return result


def check_notes(control: Counter, experiment: Counter) -> dict:
    removed, extra = control - experiment, experiment - control
    prefix = "<build>/" + HEADER_ROOT + "/"
    unexpected = [entry for entry in removed if not entry[2].startswith(prefix)]
    report = {"control_functions": sum(control.values()), "experiment_functions": sum(experiment.values()),
              "removed_functions": sum(removed.values()), "unexpected_removed": unexpected,
              "extra": list(extra), "match": bool(removed) and not unexpected and not extra}
    return report


def native_observations(output: Path) -> Counter:
    return Counter(row for report in (output / "sharded").glob("*.xml")
                   for row in sharding.execution_report(report) if row.status != "skipped")


def phase(build: Path, output: Path, *, filtered: bool) -> tuple[Counter, Path]:
    with resources.measure(output / "native-runtime.json"):
        sharding.execute(build, output / "execution", "sharded", diagnostic_header_exclusion=filtered)
    report = sharding.retained_cpp_report(build, output / "native-coverage")
    return native_observations(output / "execution"), report


def main() -> None:
    output = Path("coverage-header-probe").resolve()
    output.mkdir()
    control, experiment = (Path(f"build-coverage-header-{mode}").resolve()
                           for mode in ("control", "experiment"))
    for build, filtered in ((control, False), (experiment, True)):
        configure(build, filtered)
        pin = run("git", "-C", str(build / "_deps/nlohmann_json-src"), "rev-parse", "HEAD",
                  capture_output=True, text=True).stdout.strip()
        sharding.require(pin == "9cca280a4d0ccf0c08f47a99aa71d1b0e52f8d03", "wrong JSON source pin")
    sharding.require(canonical_commands(control, False) == canonical_commands(experiment, True),
                     "compile commands changed beyond exact diagnostic header flag")
    notes = check_notes(note_functions(control), note_functions(experiment))
    sharding.write_json(output / "compiler-note-parity.json", notes)
    sharding.require(notes["match"], "unexpected project or external compiler-note differences")
    results = []
    for build, filtered, name in ((control, False, "control"), (experiment, True, "experiment")):
        folder = output / name
        folder.mkdir()
        results.append(phase(build, folder, filtered=filtered))
    a, b = results
    sharding.require(bool(a[0]), "missing executed native observations")
    sharding.compare_cases(a[0], b[0], "paired native outcomes/assertions/subcases")
    sharding.compare_coverage(a[1], b[1], output)
    timings = [json.loads((output / name / "native-runtime.json").read_text())["wall_seconds"]
               for name in ("control", "experiment")]
    sharding.write_json(output / "result.json", {"diagnostic_only": True, "native_observations": sum(a[0].values()),
                        "coverage_presence_match": True, "control_seconds": timings[0],
                        "experiment_seconds": timings[1]})


if __name__ == "__main__":
    main()
