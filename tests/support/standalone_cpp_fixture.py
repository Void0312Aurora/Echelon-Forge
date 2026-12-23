"""Run deliberately standalone, non-runtime C++ qualification fixtures."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest


def run_standalone_cpp_fixture(
    source: Path,
    build_dir: Path,
    *,
    standard: int,
    includes: tuple[Path, ...] = (),
    arguments: tuple[str, ...] = (),
) -> str:
    """Exercise one isolated host compiler when available, not a native build.

    This is an optional GCC/Clang-style compiler lane. It neither assumes an
    installed native EF extension nor qualifies unsupported host toolchains.
    """
    compiler = shutil.which("c++")
    if compiler is None:
        pytest.skip("standalone c++ compiler unavailable for optional host qualification")
    executable = build_dir / ("fixture.exe" if os.name == "nt" else "fixture")
    command = [compiler, f"-std=c++{standard}", "-Wall", "-Wextra", "-Wpedantic", "-Werror"]
    for include in includes:
        command.extend(("-I", str(include)))
    command.extend((str(source), "-o", str(executable)))
    compiled = subprocess.run(
        command, cwd=build_dir, capture_output=True, text=True, check=False, timeout=60
    )
    assert compiled.returncode == 0, compiled.stderr
    executed = subprocess.run(
        [str(executable), *arguments], cwd=build_dir,
        capture_output=True, text=True, check=False, timeout=10,
    )
    assert executed.returncode == 0, executed.stderr
    return executed.stdout
