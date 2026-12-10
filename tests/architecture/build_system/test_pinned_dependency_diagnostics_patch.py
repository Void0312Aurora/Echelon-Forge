from __future__ import annotations

import os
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
        "                                     .operator cast_t<Args>()...),\n"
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


@pytest.mark.parametrize("newline", ["\n", "\r\n"], ids=["lf", "crlf"])
def test_dependency_diagnostics_patch_is_idempotent(tmp_path: Path, newline: str) -> None:
    paths = _sources(tmp_path)
    for path in paths.values():
        normalized = path.read_bytes().replace(b"\r\n", b"\n")
        path.write_bytes(normalized.replace(b"\n", newline.encode("ascii")))
    result = _apply(tmp_path)
    assert result.returncode == 0, result.stderr
    contents = {name: path.read_bytes() for name, path in paths.items()}
    assert contents["nanobind.h"].index(b'#include "nb_python.h"') < contents["nanobind.h"].index(
        b"#include <cstdint>"
    )
    assert contents["nanobind.h"].count(b'#include "nb_python.h"') == 1
    assert b"return caster.operator result_type();" in contents["nb_cast.h"]
    assert contents["nb_func.h"].count(b"caster_explicit_cast<Args>") == 2
    normalized_core = contents["core.h"].replace(b"\r\n", b"\n")
    assert (
        b"decltype(arg_mapper<Context>().map(FMT_FORWARD(val))) arg =\n"
        b"      arg_mapper<Context>().map(FMT_FORWARD(val));"
    ) in normalized_core
    assert b"auto&& arg" not in normalized_core
    assert b"using arg_type = remove_cvref_t<decltype(arg)>;" in normalized_core
    for sentinel in ("unformattable_char", "unformattable_const", "unformattable_pointer", "unformattable"):
        assert normalized_core.count(f"std::is_same<arg_type, {sentinel}>::value".encode()) == 1
    assert b"const unformattable" not in normalized_core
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


def test_dependency_diagnostics_patch_rejects_previous_auto_ref_postimage(tmp_path: Path) -> None:
    paths = _sources(tmp_path)
    core = paths["core.h"]
    core.write_text(FMT.replace("const auto& arg", "auto&& arg"), encoding="utf-8")
    before = {name: path.read_bytes() for name, path in paths.items()}
    result = _apply(tmp_path)
    assert result.returncode != 0
    assert "requires exactly one pinned" in result.stderr
    assert {name: path.read_bytes() for name, path in paths.items()} == before


# Execute the project's actual FetchContent declaration and recovery commands.
# A supplied source tree skips PATCH_COMMAND, so direct cmake -P tests alone
# cannot catch a missing recovery step. No network, Python headers or compiler
# are needed here; this is not a MinGW binary-build qualification.
VISIBILITY_GUARD = (
    '#if defined(__GNUC__)\n'
    '#  define NB_NAMESPACE nanobind __attribute__((visibility("hidden")))\n'
    '#else\n#  define NB_NAMESPACE nanobind\n#endif\n'
)


def _source_override_project(root: Path, newline: str = "\n") -> tuple[Path, dict[str, Path]]:
    paths = _sources(root)
    defs = root / "nanobind/include/nanobind/nb_defs.h"
    defs.write_text(VISIBILITY_GUARD, encoding="utf-8")
    paths["nb_defs.h"] = defs
    for path in paths.values():
        path.write_bytes(path.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", newline.encode("ascii")))
    (root / "nanobind/CMakeLists.txt").write_text(
        'file(WRITE "${CMAKE_CURRENT_BINARY_DIR}/supplied-source-configured.txt" "supplied source\\n")\n',
        encoding="utf-8",
    )
    project = root / "project"
    patches = project / "cmake/patches"
    patches.mkdir(parents=True)
    for name in ("nanobind_mingw_visibility.cmake", PATCH.name):
        shutil.copyfile(PATCH.parent / name, patches / name)
    cmake_source = (PATCH.parents[2] / "CMakeLists.txt").read_text(encoding="utf-8")
    declaration = "FetchContent_Declare(\n    nanobind\n"
    assert cmake_source.count(declaration) == 1
    recovery_end = "\nfunction(ef_binding_dependency_headers"
    assert cmake_source.count(recovery_end) == 1
    commands = declaration + cmake_source.split(declaration, 1)[1].split(
        recovery_end, 1
    )[0]
    (project / "CMakeLists.txt").write_text(
        "cmake_minimum_required(VERSION 3.20)\n"
        "project(nanobind_source_override_probe LANGUAGES NONE)\n"
        "include(FetchContent)\n" + commands,
        encoding="utf-8",
    )
    return project, paths


def _configure_source_override(root: Path, project: Path) -> subprocess.CompletedProcess[str]:
    cmake = shutil.which("cmake")
    assert cmake, "CMake is required to validate supplied dependency sources"
    ninja = shutil.which("ninja")
    assert ninja, "Ninja is required for the compiler-independent configure probe"
    return subprocess.run(
        [cmake, "-S", str(project), "-B", str(root / "build"),
         "-G", "Ninja", f"-DCMAKE_MAKE_PROGRAM={Path(ninja).as_posix()}",
         f"-DFETCHCONTENT_SOURCE_DIR_NANOBIND={(root / 'nanobind').as_posix()}",
         "-DFETCHCONTENT_FULLY_DISCONNECTED=ON"],
        text=True, capture_output=True, check=False, timeout=30,
    )


@pytest.mark.parametrize("newline", ["\n", "\r\n"], ids=["lf", "crlf"])
@pytest.mark.parametrize("already_patched", [False, True], ids=["pristine", "patched"])
def test_nanobind_source_override_applies_both_patches(
    tmp_path: Path, newline: str, already_patched: bool,
) -> None:
    project, paths = _source_override_project(tmp_path, newline)
    original = {name: path.read_bytes() for name, path in paths.items()}
    if already_patched:
        result = _apply(tmp_path)
        assert result.returncode == 0, result.stderr
        defs = paths["nb_defs.h"]
        defs.write_bytes(defs.read_bytes().replace(
            b"#if defined(__GNUC__)", b"#if defined(__GNUC__) && !defined(_WIN32)"
        ))
    before = {name: path.read_bytes() for name, path in paths.items()}
    first = _configure_source_override(tmp_path, project)
    assert first.returncode == 0, first.stdout + first.stderr
    assert (tmp_path / "build/_deps/nanobind-build/supplied-source-configured.txt").is_file()
    contents = {name: path.read_bytes() for name, path in paths.items()}
    assert b"#if defined(__GNUC__) && !defined(_WIN32)\n#  define NB_NAMESPACE" in (
        contents["nb_defs.h"].replace(b"\r\n", b"\n")
    )
    assert contents["nanobind.h"].index(b'#include "nb_python.h"') < contents["nanobind.h"].index(
        b"#include <cstdint>"
    )
    assert b"return caster.operator result_type();" in contents["nb_cast.h"]
    assert contents["nb_func.h"].count(b"caster_explicit_cast<Args>") == 2
    # The unrelated spdlog tree was never passed to this configure.
    assert contents["core.h"] == before["core.h"]
    if already_patched:
        assert contents == before
    else:
        assert all(contents[name] != original[name] for name in (*NANOBIND, "nb_defs.h"))
    second = _configure_source_override(tmp_path, project)
    assert second.returncode == 0, second.stdout + second.stderr
    assert {name: path.read_bytes() for name, path in paths.items()} == contents


@pytest.mark.parametrize("header", ["nb_defs.h", "nb_cast.h"], ids=["visibility", "diagnostics"])
def test_nanobind_source_override_patch_failure_stops_configure(tmp_path: Path, header: str) -> None:
    project, paths = _source_override_project(tmp_path)
    paths[header].write_text("unexpected upstream revision\n", encoding="utf-8")
    diagnostics_before = {name: paths[name].read_bytes() for name in NANOBIND}
    result = _configure_source_override(tmp_path, project)
    assert result.returncode != 0
    diagnostic = "MinGW visibility patch does not apply" if header == "nb_defs.h" else "requires exactly one pinned"
    assert diagnostic in result.stdout + result.stderr
    if header == "nb_defs.h":
        assert {name: paths[name].read_bytes() for name in NANOBIND} == diagnostics_before


# Opt-in integration qualification uses the actual pinned headers, not a model of
# arg_mapper. Keep source/build/temp copies private and leave the supplied source
# untouched. The regular synthetic tests above remain dependency-independent.
@pytest.fixture(scope="module")
def real_fmt(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, str]:
    source_env = os.environ.get("EF_PINNED_SPDLOG_SOURCE_DIR")
    if not source_env:
        pytest.skip("Set EF_PINNED_SPDLOG_SOURCE_DIR for real pinned fmt 9.1 qualification")
    source = Path(source_env)
    revision = subprocess.run(
        ["git", "-C", str(source), "rev-parse", "HEAD"],
        text=True, capture_output=True, check=False, timeout=30,
    )
    assert revision.returncode == 0, revision.stderr
    assert revision.stdout.strip() == "7c02e204c92545f869e2f04edaab1f19fe8b19fd"
    compiler = shutil.which(os.environ.get("EF_FMT_DIAGNOSTIC_CXX", "g++"))
    assert compiler, "GCC is required for opt-in fmt diagnostic qualification"
    root = tmp_path_factory.mktemp("real-fmt")
    _sources(root)
    shutil.copytree(source / "include", root / "spdlog/include", dirs_exist_ok=True)
    result = _apply(root)
    assert result.returncode == 0, result.stderr
    return root, compiler


def _compile_real_fmt(real_fmt: tuple[Path, str], name: str, source: str) -> subprocess.CompletedProcess[str]:
    root, compiler = real_fmt
    path = root / f"{name}.cpp"
    path.write_text(source, encoding="utf-8")
    return subprocess.run(
        [compiler, "-std=c++20", "-O3", "-Wall", "-Wextra", "-Wpedantic",
         "-Wdangling-reference", "-Werror=dangling-reference",
         f"-I{root / 'spdlog/include'}", str(path), "-o", str(root / name), "-pthread"],
        text=True, capture_output=True, check=False, timeout=120,
    )


REAL_FMT_COMMON = r'''
#include <spdlog/spdlog.h>
#include <type_traits>
#include <utility>
struct Noncopyable {
  int value;
  explicit Noncopyable(int v) : value(v) {}
  Noncopyable(const Noncopyable&) = delete;
  Noncopyable(Noncopyable&&) = delete;
};
template <> struct fmt::formatter<Noncopyable> : fmt::formatter<int> {
  auto format(const Noncopyable& value, fmt::format_context& ctx) const
      -> decltype(ctx.out()) {
    return fmt::formatter<int>::format(value.value, ctx);
  }
};
struct MutableOnly {
  int value;
  explicit MutableOnly(int v) : value(v) {}
  MutableOnly(const MutableOnly&) = delete;
  MutableOnly(MutableOnly&&) = delete;
};
template <> struct fmt::formatter<MutableOnly> : fmt::formatter<int> {
  auto format(MutableOnly& value, fmt::format_context& ctx) const
      -> decltype(ctx.out()) {
    return fmt::formatter<int>::format(value.value, ctx);
  }
};
struct MissingFormatter {};
using Context = fmt::format_context;
using Mapper = fmt::detail::arg_mapper<Context>;
template <class T> using Mapped = decltype(Mapper().map(std::declval<T>()));
static_assert(FMT_VERSION == 90100);
'''


@pytest.mark.parametrize("eol_define", [None, r'"\n"', r'"\r\n"'], ids=["native-eol", "lf-eol", "crlf-eol"])
def test_real_fmt_mapped_values_and_noncopyable_references(
    real_fmt: tuple[Path, str], eol_define: str | None,
) -> None:
    eol_config = f"#define SPDLOG_EOL {eol_define}\n" if eol_define is not None else ""
    result = _compile_real_fmt(real_fmt, "positive", eol_config + REAL_FMT_COMMON + r'''
#include <spdlog/sinks/ostream_sink.h>
#include <cassert>
#include <memory>
#include <sstream>
#include <string>
#include <string_view>
static_assert(std::is_same<Mapped<std::string&>, fmt::string_view>::value);
static_assert(std::is_same<Mapped<const std::string&>, fmt::string_view>::value);
static_assert(std::is_same<Mapped<std::string&&>, fmt::string_view>::value);
static_assert(std::is_same<Mapped<std::string_view&>, fmt::string_view>::value);
static_assert(std::is_same<Mapped<fmt::string_view&>, fmt::string_view>::value);
static_assert(std::is_same<Mapped<Noncopyable&>, Noncopyable&>::value);
static_assert(std::is_same<Mapped<const Noncopyable&>, const Noncopyable&>::value);
static_assert(std::is_same<Mapped<Noncopyable&&>, Noncopyable&>::value);
static_assert(std::is_same<Mapped<MutableOnly&>, MutableOnly&>::value);
static_assert(std::is_same<Mapped<MutableOnly&&>, MutableOnly&>::value);
template <class T> void verify_identity(T&& val) {
  decltype(Mapper().map(std::forward<T>(val))) arg =
      Mapper().map(std::forward<T>(val));
  static_assert(std::is_lvalue_reference<decltype(arg)>::value);
  assert(std::addressof(arg) == std::addressof(val));
  auto mapped = fmt::detail::make_value<Context>(std::forward<T>(val));
  assert(mapped.custom.value == std::addressof(val));
}
int main() {
  std::string s = "mutable";
  const std::string cs = "constant";
  std::string_view sv = "std-view";
  fmt::string_view fv = "fmt-view";
  Noncopyable nc(41);
  const Noncopyable cnc(42);
  MutableOnly mo(43);
  verify_identity(nc);
  verify_identity(cnc);
  verify_identity(Noncopyable(44));
  verify_identity(mo);
  verify_identity(MutableOnly(45));
  decltype(Mapper().map(s)) view = Mapper().map(s);
  static_assert(!std::is_reference<decltype(view)>::value);
  assert(view.data() == s.data() && view.size() == s.size());
  assert(fmt::format("{}|{}|{}|{}|{}|{}", s, cs, std::string("temporary"), sv, fv,
                     "literal") == "mutable|constant|temporary|std-view|fmt-view|literal");
  assert(fmt::format("{} {} {} {} {}", nc, cnc, Noncopyable(44), mo,
                     MutableOnly(45)) == "41 42 44 43 45");
  auto args = fmt::make_format_args(s, cs, nc, cnc, mo);
  assert(fmt::vformat("{} {} {} {} {}", args) == "mutable constant 41 42 43");
  std::ostringstream stream;
  auto sink = std::make_shared<spdlog::sinks::ostream_sink_mt>(stream);
  spdlog::logger logger("mapping", sink);
  logger.set_pattern("%v");
  logger.info("{}|{}|{}|{}|{}", s, cs, std::string("temporary"), nc, Noncopyable(44));
  logger.info("{}|{}", mo, MutableOnly(45));
  logger.flush();
  const std::string eol = spdlog::details::os::default_eol;
  assert(stream.str() == "mutable|constant|temporary|41|44" + eol + "43|45" + eol);
}
''')
    assert result.returncode == 0, result.stderr
    assert not result.stderr, result.stderr
    root, _ = real_fmt
    run = subprocess.run([str(root / "positive")], text=True, capture_output=True, check=False, timeout=30)
    assert run.returncode == 0, run.stderr


@pytest.mark.parametrize(("name", "declaration", "diagnostic"), [
    ("unformattable_char", "wchar_t value = L'x';", "Mixing character types is disallowed."),
    ("unformattable_const", "const MutableOnly value(0);", "Cannot format a const argument."),
    ("unformattable_pointer", "int pointed = 0; int* value = &pointed;",
     "Formatting of non-void pointers is disallowed."),
    ("unformattable", "MissingFormatter value{};", "Cannot format an argument."),
])
def test_real_fmt_sentinels_keep_static_asserts(
    real_fmt: tuple[Path, str], name: str, declaration: str, diagnostic: str,
) -> None:
    result = _compile_real_fmt(real_fmt, name, REAL_FMT_COMMON + f'''
int main() {{
  {declaration}
  static_assert(std::is_same<decltype(Mapper().map(value)), fmt::detail::{name}>::value);
  auto rejected = fmt::detail::make_value<Context>(value);
  (void)rejected;
}}
''')
    assert result.returncode != 0
    assert "static assertion failed" in result.stderr, result.stderr
    assert diagnostic in result.stderr, result.stderr
