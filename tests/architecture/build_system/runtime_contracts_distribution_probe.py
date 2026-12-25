"""Qualify the standalone native value contracts from an independent install.

Run on the exact extracted source distribution in CI; local checkout execution
qualifies that checkout only. No project Python imports or engine build.
"""
from __future__ import annotations

import argparse
import ctypes
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


PACKAGE = "EchelonForgeRuntimeContracts"
PUBLIC_ROOT = Path("include/echelon_forge/runtime_contracts")


def _run(*args: str | Path, check: bool = True, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(
        [str(arg) for arg in args],
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        check=False, env=env,
    )
    if check and result.returncode:
        raise RuntimeError(
            f"command failed: {args}\n{result.stdout}\n{result.stderr}"
        )
    return result


def _file_digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _exercise_ctypes(library: Path) -> None:
    """A second actual language adopter of the installed C call boundary."""
    value = ctypes.c_uint64
    kind = ctypes.c_uint32
    count = ctypes.c_size_t
    pointer = ctypes.POINTER(value)
    lib = ctypes.CDLL(str(library))
    generation = lib.ef_runtime_identity_c_v1_contract_generation
    generation.argtypes, generation.restype = [], kind
    words = lib.ef_runtime_identity_c_v1_word_count
    words.argtypes, words.restype = [kind, kind, ctypes.POINTER(count)], kind
    valid = lib.ef_runtime_identity_c_v1_well_formed
    valid.argtypes, valid.restype = [kind, kind, pointer, count, ctypes.POINTER(kind)], kind
    equal = lib.ef_runtime_identity_c_v1_equal
    equal.argtypes, equal.restype = [kind, kind, pointer, count, pointer, count, ctypes.POINTER(kind)], kind
    assert generation() == 1
    # Identity is only a detached local shape; assert no truncation of uint64.
    first = (value * 2)((1 << 64) - 1, (1 << 53) + 1)
    second = (value * 2)((1 << 64) - 1, 1 << 53)
    zero = (value * 2)(0, 0)
    size, result = count(99), kind(99)
    assert words(1, 1, ctypes.byref(size)) == 0 and size.value == 2
    assert valid(1, 1, first, 2, ctypes.byref(result)) == 0 and result.value == 1
    assert valid(1, 1, zero, 2, ctypes.byref(result)) == 0 and result.value == 0
    assert equal(1, 1, first, 2, second, 2, ctypes.byref(result)) == 0 and result.value == 0
    assert equal(1, 1, first, 2, first, 2, ctypes.byref(result)) == 0 and result.value == 1
    assert valid(1, 9, first, 2, ctypes.byref(result)) == 2 and result.value == 1
    assert valid(2, 1, first, 2, ctypes.byref(result)) == 1 and result.value == 1
    assert valid(1, 1, first, 1, ctypes.byref(result)) == 4 and result.value == 1


    # Independently exercise every v1 call kind, including each scalar
    # word's significant bits and structural zero rules. The ABI slot order
    # is deliberately spelled out from the public header rather than read
    # from the implementation or native object memory.
    layouts = {
        1: (2, ((0, 1),), ()),
        2: (4, ((0, 1), (2, 3)), ()),
        3: (5, ((0, 1), (2, 3)), (4,)),
        4: (7, ((0, 1), (2, 3)), (4, 6)),
        5: (9, ((0, 1), (2, 3)), (4, 6, 7, 8)),
        6: (10, ((0, 1), (2, 3), (7, 8)), (4, 6, 9)),
        7: (11, ((0, 1), (2, 3), (7, 8)), (4, 6, 9, 10)),
        8: (11, ((0, 1), (2, 3), (7, 8)), (4, 6, 9, 10)),
    }
    for selected_kind, (word_count, nonzero_pairs, nonzero_scalars) in layouts.items():
        raw = [(1 << 64) - 1 - index * 1234567 for index in range(word_count)]
        base = (value * word_count)(*raw)
        size.value = 99
        assert words(1, selected_kind, ctypes.byref(size)) == 0 and size.value == word_count
        assert valid(1, selected_kind, base, word_count, ctypes.byref(result)) == 0 and result.value == 1
        for index in range(word_count):
            changed = list(raw)
            changed[index] = 0
            candidate = (value * word_count)(*changed)
            assert valid(1, selected_kind, candidate, word_count, ctypes.byref(result)) == 0
            assert result.value == (index not in nonzero_scalars)
            assert equal(1, selected_kind, base, word_count, candidate, word_count, ctypes.byref(result)) == 0
            assert result.value == 0
            assert equal(1, selected_kind, candidate, word_count, candidate, word_count, ctypes.byref(result)) == 0
            assert result.value == 1
        for left, right in nonzero_pairs:
            changed = list(raw)
            changed[left] = changed[right] = 0
            candidate = (value * word_count)(*changed)
            assert valid(1, selected_kind, candidate, word_count, ctypes.byref(result)) == 0 and result.value == 0
        result.value = 99
        assert valid(1, selected_kind, base, word_count - 1, ctypes.byref(result)) == 4
        assert result.value == 99
        assert equal(1, selected_kind, base, word_count, base, word_count - 1, ctypes.byref(result)) == 4
        assert result.value == 99
        assert valid(2, selected_kind, base, word_count, ctypes.byref(result)) == 1
        assert result.value == 99


def _qualify_c_api(source: Path, work: Path, consumer: Path,
                   default_members: set[Path], default_source_files: dict[Path, Path]) -> dict[str, object]:
    """Opt-in shared C ABI candidate, independent of default/static product."""
    build, prefix, relocated = work / "c-build", work / "c-install", work / "relocated c package"
    independent = work / "c-consumer-build"
    _run("cmake", "-S", source / "native/runtime_contracts", "-B", build,
         "-DCMAKE_BUILD_TYPE=Release", f"-DCMAKE_INSTALL_PREFIX={prefix}",
         "-DEF_BUILD_RUNTIME_IDENTITY_C_API=ON")
    _run("cmake", "--build", build, "--config", "Release", "--parallel", "2")
    _run("cmake", "--install", build, "--config", "Release")
    prefix.rename(relocated)
    shutil.copyfile(source / "native/runtime_contracts/consumer/identity_c.c", consumer / "identity_c.c")
    _run("cmake", "-S", consumer, "-B", independent, "-DCMAKE_BUILD_TYPE=Release",
         f"-DEF_CONTRACTS_INSTALL_PREFIX={relocated}", "-DEF_CONTRACTS_TEST_C_API=ON")
    _run("cmake", "--build", independent, "--config", "Release", "--parallel", "2")
    lib, linker, compiler, compiler_version = (independent / "c-package-Release.txt").read_text(encoding="utf-8").splitlines()
    library, link_file = Path(lib).resolve(strict=True), Path(linker).resolve(strict=True)
    if not (library.is_relative_to(relocated) and link_file.is_relative_to(relocated)):
        raise AssertionError("C consumer did not use the relocated installed product")
    env = dict(os.environ)
    env["PATH"] = str(library.parent) + os.pathsep + env.get("PATH", "")
    _run("ctest", "--test-dir", independent, "-C", "Release", "--no-tests=error", "--output-on-failure", env=env)
    # On Windows the dynamic library is loaded by exact absolute path (with
    # system/installed dependencies); the external C consumer uses the selected
    # DLL directory in its subprocess only. No source/build fallback.
    _run(sys.executable, "-I", "-S", "-B", Path(__file__).resolve(), "--candidate-ctypes", library)
    header = PUBLIC_ROOT / "runtime_identity_c.h"
    expected = default_members | {header, library.relative_to(relocated), link_file.relative_to(relocated)}
    actual = {path.relative_to(relocated): path for path in relocated.rglob("*") if path.is_file()}
    if set(actual) != expected:
        raise AssertionError(f"candidate C package inventory drift: {set(actual) ^ expected}")
    for relative, original in (default_source_files | {header: source / header}).items():
        if actual[relative].read_bytes() != original.read_bytes():
            raise AssertionError(f"candidate C package source drift: {relative}")
    return {
        "candidate_installed_c11_consumer": "passed", "candidate_ctypes_consumer": "passed",
        "candidate_c_contract_generation": 1, "candidate_ctypes_all_identity_kinds": "passed",
        "default_package_has_no_c_api": True,
        "candidate_c_api_library": library.relative_to(relocated).as_posix(),
        "candidate_c_toolchain": {"id": compiler, "version": compiler_version},
        "candidate_installed_files": {relative.as_posix(): _file_digest(path) for relative, path in sorted(actual.items())},
        "candidate_c_live_owner_or_cross_release_abi_qualified": False,
    }


def qualify(source_root: Path) -> dict[str, object]:
    source = source_root.resolve(strict=True)
    if Path(__file__).resolve().parents[3] != source:
        raise ValueError("execute the probe from the selected EF source tree")

    with tempfile.TemporaryDirectory(prefix="ef-native-contracts-") as work_path:
        work = Path(work_path).resolve(strict=True)
        if work.is_relative_to(source):
            raise ValueError("choose a temporary directory outside the EF source tree")
        build = work / "build"
        prefix = work / "install"
        relocated = work / "relocated package"
        consumer = work / "consumer"
        independent_build = work / "consumer-build"

        _run(
            "cmake", "-S", source / "native/runtime_contracts", "-B", build,
            "-DCMAKE_BUILD_TYPE=Release", f"-DCMAKE_INSTALL_PREFIX={prefix}",
        )
        _run("cmake", "--build", build, "--config", "Release", "--parallel", "2")
        _run("cmake", "--install", build, "--config", "Release")

        # Import only the relocated product, not the source/build-tree alias.
        prefix.rename(relocated)
        consumer.mkdir()
        shutil.copyfile(
            source / "native/runtime_contracts/consumer/CMakeLists.txt",
            consumer / "CMakeLists.txt",
        )
        shutil.copyfile(
            source / "src/tests/test_runtime_identity_contracts.cpp",
            consumer / "main.cpp",
        )
        configure = (
            "cmake", "-S", consumer, "-DCMAKE_BUILD_TYPE=Release",
            f"-DEF_CONTRACTS_INSTALL_PREFIX={relocated}",
        )
        _run(*configure, "-B", independent_build)
        _run("cmake", "--build", independent_build, "--config", "Release", "--parallel", "2")
        _run(
            "ctest", "--test-dir", independent_build, "-C", "Release",
            "--no-tests=error", "--output-on-failure",
        )

        (
            version, archive_path, cmake_version, compiler_id, compiler_version,
            system_name, system_processor, pointer_size,
        ) = (independent_build / "package-Release.txt").read_text(
            encoding="utf-8"
        ).splitlines()
        archive = Path(archive_path).resolve(strict=True)
        if not archive.is_relative_to(relocated / "lib"):
            raise AssertionError("consumer used an archive outside the relocated install")

        # Verify the exact package inventory. Compare installed public bytes
        # and licenses to source; no private runtime, JSON or engine artifacts.
        source_files = {
            path.relative_to(source): path
            for path in (source / PUBLIC_ROOT).rglob("*")
            if path.is_file() and path.suffix in {".h", ".inc"} and path.name != "runtime_identity_c.h"
        }
        for name in ("LICENSE", "THIRD_PARTY_NOTICES.md"):
            source_files[Path("share/licenses") / PACKAGE / name] = source / name
        metadata = {
            Path("lib/cmake") / PACKAGE / f"{PACKAGE}{suffix}.cmake"
            for suffix in ("Config", "ConfigVersion", "Targets", "Targets-release")
        }
        expected = source_files.keys() | metadata | {archive.relative_to(relocated)}
        files = {
            path.relative_to(relocated): path
            for path in relocated.rglob("*")
            if path.is_file()
        }
        if set(files) != expected:
            raise AssertionError(
                f"unexpected install inventory: extra={set(files) - expected}, "
                f"missing={expected - set(files)}"
            )
        for relative, source_file in source_files.items():
            if files[relative].read_bytes() != source_file.read_bytes():
                raise AssertionError(f"installed source bytes drifted: {relative}")

        # A version request without EXACT does not silently select a newer
        # package: the product's own ConfigVersion enforces exact matching.
        major, minor, patch = (int(part) for part in version.split("."))
        if patch:
            incompatible = f"{major}.{minor}.{patch - 1}"
        elif minor:
            incompatible = f"{major}.{minor - 1}.0"
        elif major:
            incompatible = f"{major - 1}.0.0"
        else:
            incompatible = "0.0.1"
        result = _run(
            *configure, "-B", work / "incompatible-build",
            f"-DEF_CONTRACTS_REQUIRED_VERSION={incompatible}",
            "-DEF_CONTRACTS_TEST_COMPATIBLE_VERSION_REQUEST=ON", check=False,
        )
        message = result.stdout + result.stderr
        if (
            result.returncode == 0
            or PACKAGE not in message
            or incompatible not in message
            or "not compatible" not in message
        ):
            raise AssertionError(f"expected incompatible-version refusal:\n{message}")

        c_api = _qualify_c_api(source, work, consumer, set(files), source_files)
        return {
            **c_api,
            "installed_native_runtime_contracts_consumer": "passed",
            "source_form": "sdist" if (source / "PKG-INFO").is_file() else "checkout",
            "package_version": version,
            "relocated_install": "passed",
            "incompatible_version_refused": incompatible,
            "installed_files": {
                relative.as_posix(): _file_digest(files[relative])
                for relative in sorted(files)
            },
            "platform": sys.platform,
            "toolchain": {
                "cmake_version": cmake_version,
                "compiler_id": compiler_id,
                "compiler_version": compiler_version,
                "system_name": system_name,
                "system_processor": system_processor,
                "pointer_size_bytes": int(pointer_size),
                "configuration": "Release",
            },
            "live_owner_or_cross_release_abi_qualified": False,
        }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source_root", type=Path, nargs="?")
    parser.add_argument("--candidate-ctypes", type=Path)
    args = parser.parse_args()
    if (args.source_root is None) == (args.candidate_ctypes is None):
        parser.error("select exactly one source root or installed C FFI library")
    if args.candidate_ctypes is not None:
        _exercise_ctypes(args.candidate_ctypes.resolve(strict=True))
        return 0
    print(json.dumps(qualify(args.source_root), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
