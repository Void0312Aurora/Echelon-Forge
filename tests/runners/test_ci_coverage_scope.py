"""The manual external-counter experiment cannot omit any retained project code."""
import json
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

from tools.runners import ci_coverage_scope as scope


def test_compile_command_scope_fails_on_any_other_omission_or_missing_notes(tmp_path):
    source = tmp_path
    build = source / "build"
    flecs = build / "_deps/flecs-src"
    flecs.mkdir(parents=True)
    foreign = build / "CMakeFiles/ef_flecs.dir/_deps/flecs-src/flecs.c.o"
    project = build / "CMakeFiles/ef_core.dir/src/core.cpp.o"
    for obj in (foreign, project):
        obj.parent.mkdir(parents=True)
        obj.touch()
    notes = project.with_suffix(".gcno")
    notes.touch()
    common = "gcc --coverage -O0 -g -fprofile-update=atomic"
    if sys.platform == "win32":
        # shlex parses the Linux commands captured by the experiment. Fixture
        # paths use portable forward slashes even when source tests run on Windows.
        common = common.replace("gcc", "gcc.exe")
    rows = [
        {"directory": str(build), "file": (flecs / "flecs.c").as_posix(),
         "command": f'{common.replace("--coverage", "-fprofile-arcs -ftest-coverage")} -fno-profile-arcs -fno-test-coverage -o "{foreign.as_posix()}"'},
        {"directory": str(build), "file": (source / "src/core.cpp").as_posix(),
         "command": f'{common} -o "{project.as_posix()}"'},
    ]
    path = build / "compile_commands.json"

    def write():
        path.write_text(json.dumps(rows), encoding="utf-8")

    write()
    assert scope.actual_commands(build, source, flecs) == (foreign, 1)
    notes.unlink()
    with pytest.raises(RuntimeError, match="missing coverage notes"):
        scope.actual_commands(build, source, flecs)
    notes.touch()
    rows[1]["command"] += " -fno-profile-arcs -fno-test-coverage"
    write()
    with pytest.raises(RuntimeError, match="outside external Flecs"):
        scope.actual_commands(build, source, flecs)


def test_external_dependency_evidence_rejects_project_header(tmp_path, monkeypatch):
    build = tmp_path / "build"
    flecs = build / "_deps/flecs-src"
    obj = build / "flecs.c.o"
    monkeypatch.setattr(subprocess, "check_output", lambda *args, **kw:
                        f"flecs.c.o: #deps 2 (VALID)\n    {flecs / 'flecs.c'}\n    {tmp_path / 'src/api.h'}\n")
    with pytest.raises(RuntimeError, match="project/build-owned"):
        scope.verify_dependencies(build, tmp_path, flecs, obj)


@pytest.mark.skipif(sys.platform != "linux" or not all(shutil.which(x) for x in ("cmake", "ninja", "gcc", "g++")),
                    reason="actual GNU/Ninja build probe requires Linux tools")
def test_actual_gcc_external_only_counter_scope(tmp_path):
    root = tmp_path / "source"
    build = root / "build"
    flecs = build / "_deps/flecs-src"
    flecs.mkdir(parents=True)
    (root / "src").mkdir()
    (flecs / "flecs.c").write_text("int external(void) { return 7; }\n", encoding="utf-8")
    (root / "src/main.cpp").write_text(
        'extern "C" int external(void); int main() {return external()!=7;}\n', encoding="utf-8")
    (root / "CMakeLists.txt").write_text("""
cmake_minimum_required(VERSION 3.20)
project(probe LANGUAGES C CXX)
option(EF_COVERAGE_OMIT_EXTERNAL_FLECS_COUNTERS "probe" ON)
add_library(ef_flecs STATIC "${CMAKE_BINARY_DIR}/_deps/flecs-src/flecs.c")
target_compile_options(ef_flecs PRIVATE -fno-profile-arcs -fno-test-coverage)
add_executable(probe src/main.cpp)
target_link_libraries(probe PRIVATE ef_flecs)
""", encoding="utf-8")
    subprocess.run(["cmake", "-S", str(root), "-B", str(build), "-G", "Ninja",
                    "-DCMAKE_BUILD_TYPE=Debug", "-DCMAKE_EXPORT_COMPILE_COMMANDS=ON",
                    "-DCMAKE_C_COMPILER=gcc", "-DCMAKE_CXX_COMPILER=g++",
                    f"-DCMAKE_C_FLAGS={scope.COVERAGE_EXPLICIT_C_FLAGS}",
                    f"-DCMAKE_CXX_FLAGS={scope.COVERAGE_COMPILE_FLAGS}"], check=True)
    subprocess.run(["cmake", "--build", str(build)], check=True)
    result = scope.verify(build)
    assert result["instrumented_built_objects"] == 1
    assert result["external_object"].endswith("flecs.c.o")
    subprocess.run([str(build / "probe")], check=True)
    assert len(list(build.rglob("*.gcda"))) == 1
