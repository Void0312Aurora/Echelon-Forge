"""Qualify the standalone native value contracts from an independent install.

Run on the exact extracted source distribution in CI; local checkout execution
qualifies that checkout only. No project Python imports or engine build.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


PACKAGE = "EchelonForgeRuntimeContracts"
PUBLIC_ROOT = Path("include/echelon_forge/runtime_contracts")


def _run(*args: str | Path, check: bool = True) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(
        [str(arg) for arg in args],
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if check and result.returncode:
        raise RuntimeError(
            f"command failed: {args}\n{result.stdout}\n{result.stderr}"
        )
    return result


def _file_digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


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
            if path.is_file() and path.suffix in {".h", ".inc"}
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

        return {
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
    parser.add_argument("source_root", type=Path)
    args = parser.parse_args()
    print(json.dumps(qualify(args.source_root), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
