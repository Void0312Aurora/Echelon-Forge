"""Pinned acquisition uses the existing CMake owner and fails closed."""
import os
from pathlib import Path
import re
import shutil
import subprocess

import pytest


ROOT = Path(__file__).resolve().parents[2]
pytestmark = pytest.mark.skipif(not shutil.which("cmake") or not shutil.which("git"),
                                reason="requires real Git and CMake")


def command(*args, **kwargs):
    return subprocess.run(list(map(str, args)), capture_output=True, text=True, **kwargs)


@pytest.fixture
def fixture_module(tmp_path):
    upstream = tmp_path / "upstream"
    upstream.mkdir()

    def git(*args):
        return command("git", "-C", upstream, *args, check=True).stdout.strip()

    git("init", "--quiet")
    git("config", "user.name", "Fixture")
    git("config", "user.email", "fixture@example.invalid")
    for header in ("include/nlohmann/json.hpp", "doctest/doctest.h"):
        path = upstream / header
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("// exact fixture header\n")
    git("add", ".")
    git("commit", "-qm", "pinned")
    pin = git("rev-parse", "HEAD")
    (upstream / "after.txt").write_text("not part of the pin")
    git("add", ".")
    git("commit", "-qm", "later")
    root = tmp_path / "source"
    root.mkdir()
    module = (ROOT / "cmake/kernel_dependencies.cmake").read_text()
    # Replace only the live declarations in this disposable fixture; the
    # acquisition, verification and FetchContent integration are unmodified.
    for name in ("json", "doctest"):
        module, count = re.subn(rf"set\(_{name}_repository [^\n]+\)",
                                f'set(_{name}_repository "{upstream.as_uri()}")', module)
        assert count == 1
        module, count = re.subn(rf"set\(_{name}_revision [0-9a-f]{{40}}\)",
                                f"set(_{name}_revision {pin})", module)
        assert count == 1
    (root / "kernel_dependencies.cmake").write_text(module)
    (root / "CMakeLists.txt").write_text("""
cmake_minimum_required(VERSION 3.20)
project(exact_fetch_fixture NONE)
include(kernel_dependencies.cmake)
ef_make_kernel_dependency_available(nlohmann_json)
ef_make_kernel_dependency_available(doctest)
if (NOT TARGET nlohmann_json::nlohmann_json OR NOT TARGET doctest::doctest)
    message(FATAL_ERROR "kernel dependency targets missing")
endif()
""")
    return root, upstream, pin


def test_real_exact_shallow_fetch_warm_offline_and_dirty_rejection(fixture_module, tmp_path):
    root, _, pin = fixture_module
    build = tmp_path / "build"

    def configure(*args):
        return command("cmake", "-S", root, "-B", build, "-DEF_KERNEL_SHALLOW_FETCH=ON", *args)

    result = configure()
    assert result.returncode == 0, result.stdout + result.stderr
    for name in ("nlohmann_json", "doctest"):
        source = build / "_deps" / f"{name}-src"
        assert command("git", "-C", source, "rev-parse", "HEAD", check=True).stdout.strip() == pin
        assert command("git", "-C", source, "rev-parse", "--is-shallow-repository",
                       check=True).stdout.strip() == "true"
        assert not (source / "after.txt").exists()
    # The experiment must not persist a user-source override in CMakeCache.
    for line in (build / "CMakeCache.txt").read_text().splitlines():
        if line.startswith(("FETCHCONTENT_SOURCE_DIR_DOCTEST:", "FETCHCONTENT_SOURCE_DIR_NLOHMANN_JSON:")):
            assert line.partition("=")[2] == ""
    result = configure("-DFETCHCONTENT_FULLY_DISCONNECTED=ON")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "Acquiring " not in result.stdout
    (build / "_deps/doctest-src/untracked").touch()
    result = configure("-DFETCHCONTENT_FULLY_DISCONNECTED=ON")
    assert result.returncode != 0 and "local changes" in result.stderr


@pytest.mark.skipif(os.name == "nt", reason="uses a shell wrapper around git")
@pytest.mark.parametrize("failures", [2, 3])
def test_stopped_download_is_tried_three_times(fixture_module, tmp_path, failures):
    root, _, _ = fixture_module
    log = tmp_path / "fetches"
    log.touch()
    git = tmp_path / "git"
    git.write_text(f"""#!/bin/sh
case " $* " in *" fetch "*)
    echo >> '{log}'
    [ "$(wc -l < '{log}')" -gt {failures} ] || exit 128
esac
exec '{shutil.which("git")}' "$@"
""")
    git.chmod(0o755)
    result = command("cmake", "-S", root, "-B", tmp_path / "build", "-DEF_KERNEL_SHALLOW_FETCH=ON",
                     f"-DGIT_EXECUTABLE={git}")
    assert (result.returncode == 0) == (failures < 3), result.stdout + result.stderr
    assert ("nlohmann_json exact fetch failed (128)" in result.stderr) == (failures == 3)


def test_cold_fully_disconnected_cannot_fetch(fixture_module, tmp_path):
    root, _, _ = fixture_module
    result = command("cmake", "-S", root, "-B", tmp_path / "offline",
                     "-DEF_KERNEL_SHALLOW_FETCH=ON", "-DFETCHCONTENT_FULLY_DISCONNECTED=ON")
    assert result.returncode != 0 and "absent in fully disconnected" in result.stderr


def test_explicit_source_override_still_rejects_wrong_pin(fixture_module, tmp_path):
    root, upstream, _ = fixture_module
    result = command("cmake", "-S", root, "-B", tmp_path / "override",
                     "-DEF_KERNEL_SHALLOW_FETCH=ON", f"-DFETCHCONTENT_SOURCE_DIR_NLOHMANN_JSON={upstream}")
    assert result.returncode != 0 and "expected" in result.stderr and "found" in result.stderr


def test_changed_pin_rejects_existing_checkout_without_overwrite(fixture_module, tmp_path):
    root, upstream, pin = fixture_module
    build = tmp_path / "build"
    cmd = ("cmake", "-S", root, "-B", build, "-DEF_KERNEL_SHALLOW_FETCH=ON")
    first = command(*cmd)
    assert first.returncode == 0, first.stdout + first.stderr
    new = command("git", "-C", upstream, "rev-parse", "HEAD", check=True).stdout.strip()
    module = root / "kernel_dependencies.cmake"
    module.write_text(module.read_text().replace(pin, new))
    result = command(*cmd)
    assert result.returncode != 0 and "expected" in result.stderr
    assert command("git", "-C", build / "_deps/nlohmann_json-src", "rev-parse", "HEAD",
                   check=True).stdout.strip() == pin


def test_submodule_cannot_be_silently_omitted(fixture_module, tmp_path):
    root, upstream, pin = fixture_module
    command("git", "-C", upstream, "update-index", "--add", "--cacheinfo",
            f"160000,{pin},dependency", check=True)
    command("git", "-C", upstream, "commit", "-qm", "gitlink", check=True)
    new = command("git", "-C", upstream, "rev-parse", "HEAD", check=True).stdout.strip()
    module = root / "kernel_dependencies.cmake"
    module.write_text(module.read_text().replace(pin, new))
    build = tmp_path / "build"
    result = command("cmake", "-S", root, "-B", build, "-DEF_KERNEL_SHALLOW_FETCH=ON")
    assert result.returncode != 0 and "cannot omit submodules" in result.stderr
    assert not (build / "_deps/nlohmann_json-src").exists()
