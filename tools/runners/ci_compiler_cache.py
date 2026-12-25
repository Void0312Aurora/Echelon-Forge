"""Prove strict Linux compiler-cache correctness and record real build evidence.

The temporary Git/CMake fixture is independent of every retained cache. Warm
rebuilds, a localized new commit, a shared-header edit, and changed compiler
flags have distinct expected hit/miss and executable behavior. Coverage has
the additional obligation to reproduce usable GCC notes/data.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
from pathlib import Path
import shutil
import subprocess
import sys
import sysconfig
from tempfile import TemporaryDirectory


COUNTERS = ("cache_miss", "preprocessed_cache_hit", "direct_cache_hit")
PROFILES = ("checkout", "wheel", "coverage", "cuda-host")
COVERAGE_COMPILE_FLAGS = "--coverage -O0 -g -fprofile-update=atomic"
# GCC's --coverage driver shorthand appends these flags after ordinary
# options, so only the external C-counter experiment spells them explicitly.
COVERAGE_EXPLICIT_C_FLAGS = "-fprofile-arcs -ftest-coverage -O0 -g -fprofile-update=atomic"
STRICT_CONFIG = {
    "compiler_check": "content",
    "direct_mode": "false",
    "sloppiness": "",
    "hash_dir": "true",
    "ignore_options": "",
    "ignore_headers_in_manifest": "",
    "depend_mode": "false",
    "inode_cache": "false",
    "base_dir": "",
    "remote_storage": "",
    "remote_only": "false",
    "prefix_command": "",
    "prefix_command_cpp": "",
    "disable": "false",
    "stats": "true",
}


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


def require_counts(stats: dict[str, int], *, misses: int, hits: int) -> None:
    if stats != {"cache_miss": misses, "preprocessed_cache_hit": hits, "direct_cache_hit": 0}:
        raise ValueError(f"unexpected fixture counters (wanted misses={misses}, hits={hits}): {stats}")


def actual_counts(stats: dict[str, int]) -> None:
    if not stats["cache_miss"] + stats["preprocessed_cache_hit"]:
        raise ValueError("no cacheable compiler invocations observed")
    if stats["direct_cache_hit"]:
        raise ValueError("unexpected direct-mode compiler cache hit")


def write_fixture(root: Path) -> None:
    (root / "CMakeLists.txt").write_text(
        "cmake_minimum_required(VERSION 3.20)\n"
        "project(cache_probe LANGUAGES C CXX)\n"
        "add_executable(cache_probe fixture.c main.cpp)\n"
        "if(NOT DEFINED PROBE_OFFSET)\n  set(PROBE_OFFSET 0)\nendif()\n"
        'target_compile_definitions(cache_probe PRIVATE OFFSET=${PROBE_OFFSET})\n',
        encoding="utf-8",
    )
    (root / "value.h").write_text(
        "#ifndef OFFSET\n#define OFFSET 0\n#endif\n#define VALUE (17 + OFFSET)\n", encoding="utf-8"
    )
    (root / "fixture.c").write_text('#include "value.h"\nint c_value(void) { return VALUE; }\n', encoding="utf-8")
    (root / "main.cpp").write_text(
        '#include "value.h"\n#include <cstdio>\nextern "C" int c_value(void);\n'
        'int main() { std::printf("%d\\n", VALUE + c_value()); }\n', encoding="utf-8"
    )


def output(args: list[str], env: dict[str, str] | None = None) -> str:
    return subprocess.check_output(args, env=env, text=True).strip()


def strict_configuration(version: str) -> dict[str, str]:
    """Preserve the second preprocessing pass across ccache 4.x versions."""
    match = re.match(r"^ccache version (4)\.(\d+)(?:\.\d+)?(?:\s|$)", version)
    if not match:
        raise ValueError("unsupported ccache version; review strict configuration policy")
    config = dict(STRICT_CONFIG)
    # 4.12 removed the option to skip the second pass, so it is always
    # performed. Earlier releases must explicitly enable and verify it.
    if int(match[2]) < 12:
        config["run_second_cpp"] = "true"
    return config


def write_configuration(launcher: str, env: dict[str, str]) -> None:
    config = strict_configuration(output([launcher, "--version"], env))
    config["max_size"] = "1G"
    path = Path(env["CCACHE_CONFIGPATH"])
    path.write_text("".join(f"{key} = {value}\n" for key, value in config.items()), encoding="utf-8")
    verify_configuration(launcher, env)


def verify_configuration(launcher: str, env: dict[str, str]) -> None:
    for key, expected in strict_configuration(output([launcher, "--version"], env)).items():
        if output([launcher, "--get-config", key], env) != expected:
            raise ValueError(f"unexpected compiler cache setting: {key}")


def compiler_path(name: str) -> str:
    path = shutil.which(name)
    if not path:
        raise ValueError(f"compiler/tool unavailable: {name}")
    return str(Path(path).resolve(strict=True))


def file_digest(path: str) -> str:
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def build_contract_fingerprint(repo: Path) -> str:
    """Use exact tracked build policy; generated CMake files never enter the key."""
    entries = subprocess.check_output(
        ["git", "-C", str(repo), "ls-tree", "-r", "-z", "HEAD"]
    ).split(b"\0")
    relevant = []
    for entry in entries:
        if not entry:
            continue
        _, path = entry.split(b"\t", 1)
        if (path.rsplit(b"/", 1)[-1] == b"CMakeLists.txt" or path.endswith(b".cmake")
                or path.startswith((b"cmake/", b"requirements/", b".github/actions/linux-compiler-cache/"))
                or path in (b"pyproject.toml", b"tools/runners/ci_compiler_cache.py",
                            b".github/workflows/ci-smoke.yml", b".github/workflows/coverage-baseline.yml",
                            b".github/workflows/ci-cuda-compile.yml")):
            relevant.append(entry)
    return hashlib.sha256(b"\0".join(relevant)).hexdigest()


def toolchain_fingerprint(profile: str, cc: str, cxx: str) -> str:
    """Hash runner/tool identities and strict config, not source revisions.

    The namespace also covers tracked build policy inputs, while ccache hashes
    actual compiler flags and preprocessed source contents.
    """
    config = os.environ.get("CCACHE_CONFIGPATH")
    if not config:
        raise ValueError("explicit ccache configuration required")
    launcher = compiler_path("ccache")
    verify_configuration(launcher, dict(os.environ))
    if profile not in PROFILES:
        raise ValueError(f"unsupported compiler-cache profile: {profile}")
    tools = {}
    for name in ("ccache", "cmake", "ninja", cc, cxx):
        path = compiler_path(name)
        tools[name] = {"digest": file_digest(path), "version": output([path, "--version"])}
    # GCC dispatches actual compilation and assembly to separate binaries.
    for compiler, program in ((cc, "cc1"), (cxx, "cc1plus"), (cc, "as"), (cc, "ld")):
        path = compiler_path(output([compiler, f"-print-prog-name={program}"]))
        tools[program] = {"digest": file_digest(path)}
    if profile == "cuda-host":
        path = compiler_path("nvcc")
        tools["nvcc"] = {"digest": file_digest(path), "version": output([path, "--version"])}
    identity = {
        "profile": profile,
        "image": [os.environ.get("ImageOS"), os.environ.get("ImageVersion")],
        "architecture": os.uname().machine,
        "config": file_digest(config),
        "build_contract": build_contract_fingerprint(Path.cwd()),
        "python": sys.version,
        "python_soabi": sysconfig.get_config_var("SOABI"),
        "toolchain": tools,
    }
    return hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()


def verify_coverage(build: Path, source: Path, gcov: str, env: dict[str, str]) -> None:
    """Warm replay must generate new data readable against reproduced notes."""
    for name in ("fixture.c", "main.cpp"):
        notes = list(build.rglob(f"{name}.gcno"))
        if len(notes) != 1 or not notes[0].with_suffix(".gcda").is_file():
            raise ValueError(f"coverage notes/data missing for {name}")
        result = subprocess.run(
            [gcov, "-o", str(notes[0].with_suffix(".o")), str(source / name)],
            cwd=build, env=env, text=True, capture_output=True, check=True,
        )
        if "Lines executed:100.00%" not in result.stdout:
            raise ValueError(f"coverage fixture did not execute recorded lines for {name}: {result.stdout}")


def probe(profile: str = "checkout", cc: str = "cc", cxx: str = "c++") -> dict:
    launcher = compiler_path("ccache")
    if not os.environ.get("CCACHE_CONFIGPATH"):
        raise ValueError("explicit ccache launcher and configuration required")
    if profile not in PROFILES:
        raise ValueError(f"unsupported compiler-cache profile: {profile}")
    with TemporaryDirectory(prefix="ef-compiler-cache-probe-") as tmp:
        root = Path(tmp)
        source = root / "source"
        source.mkdir()
        build = root / "build"
        env = dict(os.environ, CCACHE_DIR=str(root / "cache"))
        verify_configuration(launcher, env)
        write_fixture(source)

        # Actual Git revisions: local source is intentionally changed across clean builds.
        def commit(message: str) -> str:
            subprocess.run(["git", "add", "."], cwd=source, env=env, check=True, stdout=sys.stderr)
            subprocess.run(["git", "-c", "user.name=CI cache probe", "-c", "user.email=ci@example.invalid",
                            "-c", "commit.gpgsign=false", "commit", "-qm", message],
                           cwd=source, env=env, check=True)
            return subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=source, env=env, text=True).strip()

        subprocess.run(["git", "init", "-q", str(source)], env=env, check=True)
        initial = commit("initial compiler fixture")
        coverage = profile == "coverage"
        gcov = compiler_path(output([cc, "-print-prog-name=gcov"])) if coverage else None

        def configure(offset: int = 0) -> None:
            flags = ["-DCMAKE_BUILD_TYPE=Release"]
            if coverage:
                flags = ["-DCMAKE_BUILD_TYPE=Debug", f"-DCMAKE_C_FLAGS={COVERAGE_COMPILE_FLAGS}",
                         f"-DCMAKE_CXX_FLAGS={COVERAGE_COMPILE_FLAGS}", "-DCMAKE_EXE_LINKER_FLAGS=--coverage"]
            subprocess.run(["cmake", "-S", str(source), "-B", str(build), "-G", "Ninja",
                            f"-DPROBE_OFFSET={offset}", f"-DCMAKE_C_COMPILER={compiler_path(cc)}",
                            f"-DCMAKE_CXX_COMPILER={compiler_path(cxx)}",
                            f"-DCMAKE_C_COMPILER_LAUNCHER={launcher}",
                            f"-DCMAKE_CXX_COMPILER_LAUNCHER={launcher}", *flags],
                           env=env, check=True, stdout=sys.stderr)

        def build_and_verify(expected: str, *, misses: int, hits: int) -> dict[str, int]:
            subprocess.run([launcher, "--zero-stats"], env=env, check=True, stdout=sys.stderr)
            subprocess.run(["cmake", "--build", str(build), "--parallel", "2"],
                           env=env, check=True, stdout=sys.stderr)
            for data in build.rglob("*.gcda"):
                data.unlink()
            if output([str(build / "cache_probe")], env) != expected:
                raise ValueError("cache fixture executable did not observe its exact source/flag values")
            if gcov:
                verify_coverage(build, source, gcov, env)
            counts = cache_stats(output([launcher, "--print-stats"], env))
            require_counts(counts, misses=misses, hits=hits)
            return counts

        configure()
        cold = build_and_verify("34", misses=2, hits=0)
        shutil.rmtree(build)
        configure()
        warm = build_and_verify("34", misses=0, hits=2)
        # A new commit changes only one source; a clean build must recompile that
        # TU and replay the other, not merely reuse a previous build directory.
        (source / "fixture.c").write_text(
            '#include "value.h"\nint c_value(void) { return VALUE + 5; }\n', encoding="utf-8"
        )
        localized_revision = commit("localized source mutation")
        shutil.rmtree(build)
        configure()
        localized = build_and_verify("39", misses=1, hits=1)
        # Leave the mixed hit/miss build intact: Ninja must track the header in
        # BOTH cached and newly compiled dependency information.
        (source / "value.h").write_text(
            "#ifndef OFFSET\n#define OFFSET 0\n#endif\n#define VALUE (23 + OFFSET)\n", encoding="utf-8"
        )
        header_revision = commit("shared header mutation")
        changed = build_and_verify("51", misses=2, hits=0)
        configure(offset=4)
        flags = build_and_verify("59", misses=2, hits=0)
        return {"profile": profile, "initial_commit": initial, "localized_commit": localized_revision,
                "header_commit": header_revision, "cold": cold, "warm": warm, "localized": localized,
                "header_changed": changed, "flags_changed": flags}


def cmake_values(build: Path) -> dict[str, str]:
    values = {}
    for line in (build / "CMakeCache.txt").read_text(encoding="utf-8").splitlines():
        field, sep, value = line.partition("=")
        if sep and ":" in field and not field.startswith(("#", "//")):
            values[field.split(":", 1)[0]] = value
    return values


def source_cache_counts(log: Path, source: Path, build: Path) -> dict[str, int]:
    """Count actual source compiles, excluding configure probes/dependencies."""
    counts = dict.fromkeys(COUNTERS, 0)
    product_roots = [(source / name).resolve() for name in ("src", "native")]
    in_product = False
    for line in log.read_text(encoding="utf-8").splitlines():
        if line.startswith("# "):
            path = (build / line[2:]).resolve()
            in_product = any(path.is_relative_to(root) for root in product_roots)
        elif in_product and line in counts:
            counts[line] += 1
    return counts


def verify_build(build: Path, source: Path, profile: str, cc: str, cxx: str) -> dict:
    """Verify the actual compiler launcher/configuration and observed calls."""
    verify_configuration(compiler_path("ccache"), dict(os.environ))
    values = cmake_values(build)
    expected = {
        "CMAKE_HOME_DIRECTORY": str(source.resolve(strict=True)),
        "CMAKE_C_COMPILER": compiler_path(cc),
        "CMAKE_CXX_COMPILER": compiler_path(cxx),
        "CMAKE_C_COMPILER_LAUNCHER": compiler_path("ccache"),
        "CMAKE_CXX_COMPILER_LAUNCHER": compiler_path("ccache"),
    }
    for key, value in expected.items():
        actual = values.get(key)
        if not actual or str(Path(actual).resolve(strict=True)) != value:
            raise ValueError(f"actual build does not use expected {key}: {actual!r}")
    expected_options = {"CMAKE_BUILD_TYPE": "Debug" if profile == "coverage" else "Release"}
    if profile == "wheel":
        expected_options.update(BUILD_TESTING="OFF", EF_PRODUCTION_FACADE_ONLY="ON",
                                EF_BUILD_DIAGNOSTICS_BINDINGS="OFF")
    if profile == "coverage":
        expected_options.update(
            CMAKE_C_FLAGS=COVERAGE_COMPILE_FLAGS, CMAKE_CXX_FLAGS=COVERAGE_COMPILE_FLAGS,
            CMAKE_EXE_LINKER_FLAGS="--coverage", CMAKE_SHARED_LINKER_FLAGS="--coverage",
        )
        if not any(build.rglob("*.gcno")):
            raise ValueError("actual instrumented build produced no GCC coverage notes")
    if profile == "cuda-host":
        expected_options.update(EF_ENABLE_CUDA_RESIDENT_BACKEND="ON", EF_ENABLE_CUDA_EXPERIMENTS="ON",
                                CMAKE_CUDA_ARCHITECTURES="86")
        if values.get("CMAKE_CUDA_COMPILER_LAUNCHER"):
            raise ValueError("CUDA-device compiler must not use the host-cache experiment")
    for key, expected_value in expected_options.items():
        if values.get(key) != expected_value:
            raise ValueError(f"actual build has unexpected {key}: {values.get(key)!r}")
    counts = cache_stats(output(["ccache", "--print-stats"]))
    actual_counts(counts)
    if profile == "wheel":
        # PEP 517 configure and build are one operation. Aggregate counters
        # include configure probes; require separate product-source counters.
        source_counts = source_cache_counts(Path(os.environ["CCACHE_STATSLOG"]), source, build)
        actual_counts(source_counts)
        return {"aggregate": counts, "product_sources": source_counts}
    return counts


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("probe", "fingerprint", "verify", "write-config"), nargs="?", default="probe")
    parser.add_argument("--profile", choices=PROFILES, default="checkout")
    parser.add_argument("--cc", default="cc")
    parser.add_argument("--cxx", default="c++")
    parser.add_argument("--build", type=Path)
    parser.add_argument("--source", type=Path)
    args = parser.parse_args()
    if args.command == "write-config":
        write_configuration(compiler_path("ccache"), dict(os.environ))
    elif args.command == "fingerprint":
        print(toolchain_fingerprint(args.profile, args.cc, args.cxx))
    elif args.command == "verify":
        if args.build is None or args.source is None:
            parser.error("verify requires --build and --source")
        print(json.dumps(verify_build(args.build, args.source, args.profile, args.cc, args.cxx), sort_keys=True))
    else:
        print(json.dumps(probe(args.profile, args.cc, args.cxx), sort_keys=True))


if __name__ == "__main__":
    main()
