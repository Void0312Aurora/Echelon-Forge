"""Exercise a real C/C++ compiler launcher before an explicit CI cache pilot.

The fixture is isolated from the retained compiler cache and contains no product
sources. A clean rebuild must hit the cache and an incremental header edit
must rebuild both languages using Ninja's replayed dependency information.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory


COUNTERS = ("cache_miss", "preprocessed_cache_hit", "direct_cache_hit")


def cache_stats(output: str) -> dict[str, int]:
    values: dict[str, int] = {}
    for line in output.splitlines():
        field, sep, value = line.partition("\t")
        if sep and field in COUNTERS:
            if field in values or not value.isdecimal():
                raise ValueError(f"invalid cache counter: {field}")
            values[field] = int(value)
    if set(values) != set(COUNTERS):
        raise ValueError("cache statistics are missing required counters")
    return values


def require_counts(stats: dict[str, int], *, warm: bool) -> None:
    expected = "preprocessed_cache_hit" if warm else "cache_miss"
    unexpected = "cache_miss" if warm else "preprocessed_cache_hit"
    if stats[expected] < 2 or stats[unexpected] != 0 or stats["direct_cache_hit"] != 0:
        raise ValueError(f"unexpected {'warm' if warm else 'cold/changed'} fixture counters: {stats}")


def write_fixture(root: Path) -> None:
    (root / "CMakeLists.txt").write_text(
        "cmake_minimum_required(VERSION 3.20)\n"
        "project(cache_probe LANGUAGES C CXX)\n"
        "add_executable(cache_probe fixture.c main.cpp)\n", encoding="utf-8")
    (root / "value.h").write_text("#define VALUE 17\n", encoding="utf-8")
    (root / "fixture.c").write_text('#include "value.h"\nint c_value(void) { return VALUE; }\n', encoding="utf-8")
    (root / "main.cpp").write_text(
        '#include "value.h"\n#include <cstdio>\nextern "C" int c_value(void);\n'
        'int main() { std::printf("%d\\n", VALUE + c_value()); }\n', encoding="utf-8")


def output(args: list[str], env: dict[str, str]) -> str:
    return subprocess.check_output(args, env=env, text=True).strip()


def probe() -> dict[str, dict[str, int]]:
    launcher = shutil.which("ccache")
    if not launcher or not os.environ.get("CCACHE_CONFIGPATH"):
        raise ValueError("explicit ccache launcher and configuration required")
    with TemporaryDirectory(prefix="ef-compiler-cache-probe-") as tmp:
        root = Path(tmp)
        source = root / "source"
        source.mkdir()
        build = root / "build"
        env = dict(os.environ, CCACHE_DIR=str(root / "cache"))
        # Use exactly the pilot's non-relaxed configuration, but never the
        # persistent cache for this small independent correctness fixture.
        for key, expected in (("compiler_check", "content"), ("direct_mode", "false"), ("sloppiness", "")):
            if output([launcher, "--get-config", key], env) != expected:
                raise ValueError(f"unexpected compiler cache setting: {key}")
        write_fixture(source)

        def configure() -> None:
            subprocess.run(["cmake", "-S", str(source), "-B", str(build), "-G", "Ninja",
                            "-DCMAKE_BUILD_TYPE=Release",
                            f"-DCMAKE_C_COMPILER_LAUNCHER={launcher}",
                            f"-DCMAKE_CXX_COMPILER_LAUNCHER={launcher}"], env=env, check=True,
                           stdout=sys.stderr)

        def build_and_verify(expected: str, *, warm: bool) -> dict[str, int]:
            subprocess.run([launcher, "--zero-stats"], env=env, check=True, stdout=sys.stderr)
            subprocess.run(["cmake", "--build", str(build), "--parallel", "2"],
                           env=env, check=True, stdout=sys.stderr)
            if output([str(build / "cache_probe")], env) != expected:
                raise ValueError("cache fixture executable did not observe its exact header value")
            counts = cache_stats(output([launcher, "--print-stats"], env))
            require_counts(counts, warm=warm)
            return counts

        configure()
        cold = build_and_verify("34", warm=False)
        # A separate clean build must consume cache hits; an existing Ninja
        # output would prove nothing about the compiler launcher.
        shutil.rmtree(build)
        configure()
        warm = build_and_verify("34", warm=True)
        # Do not touch the source files or delete the warm build. The cached
        # dependency files must have taught Ninja that both sources use value.h.
        (source / "value.h").write_text("#define VALUE 23\n", encoding="utf-8")
        changed = build_and_verify("46", warm=False)
        return {"cold": cold, "warm": warm, "header_changed": changed}


if __name__ == "__main__":
    print(json.dumps(probe(), sort_keys=True))
