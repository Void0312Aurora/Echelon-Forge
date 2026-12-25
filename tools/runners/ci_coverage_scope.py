"""Verify the opt-in external Flecs coverage-counter exclusion against the built graph."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import shlex
import subprocess

from tools.io_utils import write_json_output
from tools.runners.ci_compiler_cache import COVERAGE_COMPILE_FLAGS, COVERAGE_EXPLICIT_C_FLAGS, cmake_values

OPTION = "EF_COVERAGE_OMIT_EXTERNAL_FLECS_COUNTERS"
OPTIMIZE_OPTION = "EF_COVERAGE_OPTIMIZE_EXTERNAL_FLECS"
DISABLE = {"-fno-profile-arcs", "-fno-test-coverage"}


def require(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


def actual_commands(build: Path, source: Path, flecs_root: Path, *, optimize: bool = False) -> tuple[Path, int]:
    rows = json.loads((build / "compile_commands.json").read_text(encoding="utf-8"))
    require(isinstance(rows, list) and bool(rows), "missing configured compile commands")
    external = []
    checked = 0
    for row in rows:
        directory = Path(row["directory"])
        file = (directory / row["file"]).resolve()
        args = shlex.split(row["command"])
        obj = (directory / args[args.index("-o") + 1]).resolve()
        require(obj.is_relative_to(build), f"compile output outside build: {obj}")
        enable = {"-fprofile-arcs", "-ftest-coverage"} if file.suffix == ".c" else {"--coverage"}
        require(enable.issubset(args) and "-fprofile-update=atomic" in args
                and all(arg == "-fprofile-update=atomic" for arg in args
                        if arg.startswith("-fprofile-update=")),
                f"compile command lost atomic coverage: {file}")
        optimization = [arg for arg in args if arg.startswith("-O")]
        # Project-owned C/C++ remains Debug -O0 even when external C is optimized.
        if file.is_relative_to(source / "src") or file.is_relative_to(source / "native"):
            require(optimization and optimization[-1] == "-O0",
                    f"project coverage optimization changed: {file}")
        disabled = DISABLE.intersection(args)
        require(not any(arg.startswith(("-fprofile-filter-files", "-fprofile-exclude-files"))
                        for arg in args), f"unexpected profile file selector: {file}")
        if disabled:
            require(disabled == DISABLE and file == flecs_root / "flecs.c"
                    and obj.relative_to(build).parts[:2] == ("CMakeFiles", "ef_flecs.dir")
                    and "--coverage" not in args
                    and all(args.index(flag) > max(args.index(on) for on in enable)
                            for flag in DISABLE),
                    f"unexpectedly disabled coverage outside external Flecs: {file}")
            require(optimization == (["-O0", "-O2"] if optimize else ["-O0"])
                    and not any(arg.startswith(("-DNDEBUG", "-flto", "-ffast-math")) for arg in args),
                    f"unexpected external Flecs optimization or assertion flags: {file}")
            external.append(obj)
        elif obj.is_file():
            require(obj.with_suffix(".gcno").is_file(), f"built object missing coverage notes: {obj}")
            checked += 1
    require(len(external) == 1 and checked > 0, "expected one external omission and instrumented built objects")
    require(not flecs_root.is_relative_to(source / "src")
            and not flecs_root.is_relative_to(source / "native"), "Flecs source is a project source")
    obj = external[0]
    require(obj.is_file() and not obj.with_suffix(".gcno").exists()
            and not obj.with_suffix(".gcda").exists(), "external Flecs counter scope not reflected in build")
    return obj, checked


def verify_dependencies(build: Path, source: Path, flecs_root: Path, obj: Path) -> list[str]:
    raw = subprocess.check_output(["ninja", "-t", "deps", str(obj.relative_to(build))],
                                  cwd=build, text=True)
    lines = raw.splitlines()
    require(bool(lines) and "(VALID)" in lines[0], "no valid Flecs compiler dependency evidence")
    paths = [(build / line.strip()).resolve() for line in lines[1:] if line.strip()]
    require(flecs_root / "flecs.c" in paths, "Flecs dependency list lacks external source")
    for path in paths:
        require(not path.is_relative_to(source) or path.is_relative_to(flecs_root),
                f"external Flecs includes a project/build-owned input: {path}")
    return sorted(map(str, paths))


def verify(build: Path) -> dict:
    build = build.resolve()
    cache = cmake_values(build)
    require(cache.get(OPTION) == "ON" and cache.get("CMAKE_GENERATOR") == "Ninja",
            "external counter scope requires explicit Ninja experiment")
    expected = {"CMAKE_C_FLAGS": COVERAGE_EXPLICIT_C_FLAGS, "CMAKE_CXX_FLAGS": COVERAGE_COMPILE_FLAGS}
    require(all(cache.get(key) == value for key, value in expected.items()), "global instrumentation changed")
    source = Path(cache["CMAKE_HOME_DIRECTORY"]).resolve()
    deps = Path(cache.get("FETCHCONTENT_BASE_DIR", str(build / "_deps")))
    flecs_root = (deps / "flecs-src").resolve()
    # Experiment is limited to the ordinary populated external dependency.
    require(not cache.get("FETCHCONTENT_SOURCE_DIR_FLECS") and flecs_root.is_relative_to(build),
            "external source override is outside the experiment")
    optimize = cache.get(OPTIMIZE_OPTION) == "ON"
    obj, checked = actual_commands(build, source, flecs_root, optimize=optimize)
    inputs = verify_dependencies(build, source, flecs_root, obj)
    return {"external_object": str(obj.relative_to(build)), "instrumented_built_objects": checked,
            "external_inputs": inputs, "global_compile_flags": expected,
            "external_optimization": "-O2" if optimize else "-O0"}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    write_json_output(args.output, verify(args.build))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
