from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest


PATCH = Path(__file__).resolve().parents[3] / "cmake/patches/pinned_dependency_diagnostics.cmake"
NANOBIND = {
    "nanobind.h": (
        "// Core C++ headers that nanobind depends on\n#include <cstdint>\n"
        "// Implementation. The nb_*.h files should only be included through nanobind.h\n"
        '#include "nb_python.h"\n'
    ),
    "nb_cast.h": (
        "template <typename T> using cast_t = typename make_caster<T>::template Cast<T>;\n"
        "out = caster.operator detail::cast_t<T>();\n"
        "return caster.operator detail::cast_t<T>();\n"
    ),
    "nb_func.h": (
        "cap->func(in.template get<Is>().operator cast_t<Args>()...);\n"
        "cap->func((in.template get<Is>())\n"
        "                                      .operator cast_t<Args>()...),\n"
    ),
}
FMT = (
    "  const auto& arg = arg_mapper<Context>().map(FMT_FORWARD(val));\n\n"
    + "\n".join(
        f"!std::is_same<decltype(arg), const {name}&>::value"
        for name in ("unformattable_char", "unformattable_const", "unformattable_pointer", "unformattable")
    )
)


def _sources(root: Path) -> dict[str, Path]:
    result = {}
    for name, text in NANOBIND.items():
        path = root / "nanobind/include/nanobind" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        result[name] = path
    path = root / "spdlog/include/spdlog/fmt/bundled/core.h"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(FMT, encoding="utf-8")
    result["core.h"] = path
    return result


def _apply(root: Path) -> subprocess.CompletedProcess[str]:
    cmake = shutil.which("cmake")
    assert cmake, "CMake is required to validate the dependency patch"
    return subprocess.run(
        [
            cmake,
            f"-DNANOBIND_SOURCE_DIR={(root / 'nanobind').as_posix()}",
            f"-DSPDLOG_SOURCE_DIR={(root / 'spdlog').as_posix()}",
            "-P",
            str(PATCH),
        ],
        text=True,
        capture_output=True,
        check=False,
        timeout=30,
    )


def test_dependency_diagnostics_patch_is_idempotent(tmp_path: Path) -> None:
    paths = _sources(tmp_path)
    result = _apply(tmp_path)
    assert result.returncode == 0, result.stderr
    contents = {name: path.read_bytes() for name, path in paths.items()}
    assert contents["nanobind.h"].index(b'#include "nb_python.h"') < contents["nanobind.h"].index(
        b"#include <cstdint>"
    )
    assert contents["nanobind.h"].count(b'#include "nb_python.h"') == 1
    assert b"return caster.operator result_type();" in contents["nb_cast.h"]
    assert contents["nb_func.h"].count(b"caster_explicit_cast<Args>") == 2
    assert b"auto&& arg" in contents["core.h"]
    assert b"using arg_type = remove_cvref_t<decltype(arg)>;" in contents["core.h"]
    assert b"const unformattable" not in contents["core.h"]
    second = _apply(tmp_path)
    assert second.returncode == 0, second.stderr
    assert {name: path.read_bytes() for name, path in paths.items()} == contents


@pytest.mark.parametrize("name", [*NANOBIND, "core.h"])
@pytest.mark.parametrize("mode", ["missing", "duplicate_original", "duplicate_patched"])
def test_dependency_diagnostics_patch_rejects_drift_atomically(tmp_path: Path, name: str, mode: str) -> None:
    paths = _sources(tmp_path)
    path = paths[name]
    if mode == "duplicate_patched":
        result = _apply(tmp_path)
        assert result.returncode == 0, result.stderr
    contents = path.read_text(encoding="utf-8")
    path.write_text("unexpected upstream revision\n" if mode == "missing" else contents * 2, encoding="utf-8")
    before = {key: value.read_bytes() for key, value in paths.items()}
    result = _apply(tmp_path)
    assert result.returncode != 0
    assert "requires exactly one pinned" in result.stderr
    assert {key: value.read_bytes() for key, value in paths.items()} == before
