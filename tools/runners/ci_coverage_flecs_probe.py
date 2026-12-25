"""Disposable paired same-runner diagnostic; never a full Coverage qualification."""
from collections import Counter
from pathlib import Path
import json
import subprocess
import sys
from tempfile import TemporaryDirectory

from tools.runners import ci_coverage_runtime_evidence as resources
from tools.runners import ci_coverage_scope as scope
from tools.runners import ci_coverage_sharding as sharding
from tools.runners.ci_compiler_cache import COVERAGE_COMPILE_FLAGS, COVERAGE_EXPLICIT_C_FLAGS

# These existing test identities are selected from the longest round-11 cases,
# spanning whole-runtime construction, native parallel runtime, and model use.
# No production/test source code, assertions, or normal gate is changed.
CASES = {
    "release_admission consumes shared platform damage authority",
    "concurrent multi-worker world failures record both faults deterministically without data races",
    "warhead severity distinguishes light heavy SAM and heavy scalar in each domain",
}
MODES = (("omit-O0-first", True, False), ("omit-O2-first", True, True),
         ("omit-O2-repeat", True, True), ("omit-O0-repeat", True, False),
         ("all-counters-control", False, False))


def configure(build: Path, omit: bool, optimize: bool) -> None:
    subprocess.run([
        "cmake", "-S", ".", "-B", str(build), "-G", "Ninja", "-DCMAKE_BUILD_TYPE=Debug",
        "-DBUILD_TESTING=ON", "-DEF_KERNEL_BUILD_TESTS=ON", "-DEF_KERNEL_WITH_JSON=ON",
        f"-DPython_EXECUTABLE={sys.executable}",
        f"-DCMAKE_C_FLAGS={COVERAGE_EXPLICIT_C_FLAGS if omit else COVERAGE_COMPILE_FLAGS}",
        f"-DCMAKE_CXX_FLAGS={COVERAGE_COMPILE_FLAGS}", "-DCMAKE_EXE_LINKER_FLAGS=--coverage",
        "-DCMAKE_SHARED_LINKER_FLAGS=--coverage", "-DCMAKE_EXPORT_COMPILE_COMMANDS=ON",
        f"-DEF_COVERAGE_OMIT_EXTERNAL_FLECS_COUNTERS={'ON' if omit else 'OFF'}",
        f"-DEF_COVERAGE_OPTIMIZE_EXTERNAL_FLECS={'ON' if optimize else 'OFF'}",
    ], check=True)
    subprocess.run(["cmake", "--build", str(build), "--target", "ef_test", "ef_kernel_test",
                    "ef_kernel_json_test", "-j2"], check=True)


def main() -> None:
    build = Path("build-coverage-probe").resolve()
    output = Path("coverage-flecs-probe").resolve()
    output.mkdir(exist_ok=False)
    baseline = None
    previous = None
    records = {}
    external_object = None
    commands_baseline = None
    with TemporaryDirectory(prefix="coverage-flecs-profiles-", dir=build.parent) as temp:
        work = Path(temp)
        for name, omit, optimize in MODES:
            folder = output / name
            folder.mkdir()
            if previous != (omit, optimize):
                configure(build, omit, optimize)
                previous = (omit, optimize)
            if omit:
                verified = scope.verify(build)
                sharding.require(verified["external_optimization"] == ("-O2" if optimize else "-O0"),
                                 "external optimization mode mismatch")
                external_object = build / verified["external_object"]
                sharding.write_json(folder / "external-scope.json", verified)
            else:
                sharding.require(external_object is not None and external_object.with_suffix(".gcno").is_file(),
                                 "all-counter control has no external coverage notes")
            # Ensure every C++ command is literally identical across variants.
            rows = json.loads((build / "compile_commands.json").read_text(encoding="utf-8"))
            cxx_commands = sorted((row["file"], row["command"]) for row in rows
                                  if Path(row["file"]).suffix in {".cpp", ".cc", ".cxx"})
            sharding.require(bool(cxx_commands), "missing C++ build commands")
            if commands_baseline is None:
                commands_baseline = cxx_commands
            else:
                sharding.require(cxx_commands == commands_baseline, "project C++ compile commands changed")
            sharding.write_json(folder / "environment.json", sharding.tool_evidence(build))
            sharding.ensure_clean(build)
            suite = next(s for s in sharding.configured_suites(build, folder) if s.name == "ef_test_all")
            inventory = sharding.discover(suite, folder, work / name)
            picked = [(case, skipped) for case, skipped in inventory if case[3] in CASES]
            sharding.require(Counter(case[3] for case, _ in picked) == Counter(CASES)
                             and all(not skipped for _, skipped in picked), "diagnostic identities changed")
            report = folder / "selected.xml"
            with resources.measure(folder / "runtime.json"):
                elapsed = sharding.run_doctest(suite, ["--case-sensitive", "--duration=true",
                    "--test-case=" + ",".join(sorted(CASES))], report, work / name / "selected")
            observations = sharding.execution_report(report)
            sharding.compare_cases(Counter((case, "passed" if not skipped and case[3] in CASES else "skipped")
                                           for case, skipped in inventory),
                                   Counter((obs.case, obs.status) for obs in observations), name)
            results = Counter(obs for obs in observations if obs.status == "passed")
            if baseline is None:
                baseline = results
            else:
                sharding.compare_cases(baseline, results, name + " assertions/subcases")
            sharding.ensure_clean(build)
            records[name] = {"omitted_external_counters": omit, "optimized_external_c": optimize,
                             "wall_seconds": elapsed, "active_cases": len(results)}
            sharding.write_json(output / "result.json", {"diagnostic_only": True, "runs": records})


if __name__ == "__main__":
    main()
