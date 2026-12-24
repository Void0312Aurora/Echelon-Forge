"""Measure the Windows qualification builds and gate the manual MSVC cache pilot.

Resource samples are system-wide, not attributable to individual compiler
processes. The experimental launcher is never used by an ordinary CI build.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import ctypes
import hashlib
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import sysconfig
from tempfile import TemporaryDirectory
import time
from urllib.request import urlopen
from zipfile import ZipFile

from tools.runners.ci_compiler_cache import write_fixture


SCCACHE_VERSION = "0.17.0"
SCCACHE_ARCHIVE = f"sccache-v{SCCACHE_VERSION}-x86_64-pc-windows-msvc.zip"
# Mozilla v0.17.0 GitHub release asset SHA256; never execute an unverified tool.
SCCACHE_ARCHIVE_SHA256 = "e94cfc5b58cbe439302f586c1d1bd7980c2cd371d47bdf385ade657411e6f3ac"
PHASES = ("native-configure", "native-build", "wheel-build")
# This qualification builds Release only. In a multi-config generator, the
# initial compiler test otherwise defaults to Debug and may request /Zi PDBs.
NINJA_NATIVE_RELEASE_ARGS = ("-DCMAKE_CONFIGURATION_TYPES=Release", "-DCMAKE_TRY_COMPILE_CONFIGURATION=Release")
LAUNCHER_KEYS = ("CMAKE_C_COMPILER_LAUNCHER", "CMAKE_CXX_COMPILER_LAUNCHER")


def output(args: list[str], env: dict[str, str] | None = None) -> str:
    return subprocess.check_output(args, env=env, text=True).strip()


def report(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def sha256(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def msvc_environment() -> dict[str, str]:
    """Get the installed x64 MSVC command environment without exporting secrets."""
    vswhere = Path(os.environ["ProgramFiles(x86)"]) / "Microsoft Visual Studio/Installer/vswhere.exe"
    install = output([str(vswhere), "-latest", "-products", "*", "-requires",
                      "Microsoft.VisualStudio.Component.VC.Tools.x86.x64", "-property", "installationPath"])
    vcvars = Path(install) / "VC/Auxiliary/Build/vcvars64.bat"
    if not install or not vcvars.is_file():
        raise RuntimeError("x64 MSVC development environment unavailable")
    raw = subprocess.check_output(f'cmd.exe /d /u /c call "{vcvars}" >nul && set', encoding="utf-16-le")
    env = {key: value for line in raw.splitlines()
           if (key := line.partition("=")[0]) and (value := line.partition("=")[2])}
    if not shutil.which("cl.exe", path=env.get("PATH", env.get("Path", ""))):
        raise RuntimeError("x64 MSVC compiler unavailable")
    # Force English when installed, but the fixture must prove the actual Ninja
    # dependency replay; VSLANG alone cannot establish that it works.
    env = {key: value for key, value in env.items() if key.upper() not in {
        "CMAKE_GENERATOR_PLATFORM", "CMAKE_GENERATOR_TOOLSET", "CMAKE_GENERATOR_INSTANCE",
    }}
    env["VSLANG"] = "1033"
    return env


def compiler_path(env: dict[str, str], name: str) -> Path:
    path = shutil.which(name, path=env.get("PATH", env.get("Path", "")))
    if not path:
        raise RuntimeError(f"required experiment tool unavailable: {name}")
    return Path(path).resolve()


def toolchain_identity(env: dict[str, str]) -> dict:
    cl = compiler_path(env, "cl.exe")
    tools = {"cl.exe": sha256(cl), "link.exe": sha256(compiler_path(env, "link.exe"))}
    for frontend in ("c1.dll", "c1xx.dll", "c2.dll", "1033/clui.dll"):
        path = cl.parent / frontend
        if path.is_file():
            tools[frontend] = sha256(path)
    return {
        "compiler_tools": tools,
        "cmake": output(["cmake", "--version"], env),
        "ninja": output(["ninja", "--version"], env),
        "python": sys.version,
        "python_abi": sysconfig.get_config_var("SOABI"),
        "python_extension_suffix": sysconfig.get_config_var("EXT_SUFFIX"),
        "python_cache_tag": sys.implementation.cache_tag,
        "vc_tools": env.get("VCToolsVersion", ""),
        "windows_sdk": env.get("WindowsSDKVersion", ""),
        "image": os.environ.get("ImageOS", ""),
        "image_version": os.environ.get("ImageVersion", ""),
        "diagnostics_language": env["VSLANG"],
    }


def install_launcher(root: Path) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    archive = root / SCCACHE_ARCHIVE
    url = f"https://github.com/mozilla/sccache/releases/download/v{SCCACHE_VERSION}/{SCCACHE_ARCHIVE}"
    with urlopen(url, timeout=90) as remote, archive.open("wb") as local:
        shutil.copyfileobj(remote, local)
    if sha256(archive) != SCCACHE_ARCHIVE_SHA256:
        raise RuntimeError("sccache archive digest mismatch")
    executable = root / "sccache.exe"
    with ZipFile(archive) as zipped:
        entries = [item for item in zipped.infolist() if Path(item.filename).name == "sccache.exe"]
        if len(entries) != 1:
            raise RuntimeError("expected exactly one launcher in release archive")
        with zipped.open(entries[0]) as source, executable.open("wb") as target:
            shutil.copyfileobj(source, target)
    if output([str(executable), "--version"]) != f"sccache {SCCACHE_VERSION}":
        raise RuntimeError("unexpected Windows launcher version")
    return executable


def launcher_arguments(launcher: Path, *, wheel: bool = False) -> list[str]:
    """Set target compiler launchers, not inherited CMake probe environment."""
    # Forward slashes avoid CMake escaping Windows path separators. Preserve the
    # entire argument as one element, including any spaces in the path.
    prefix = "--config-settings=cmake.define." if wheel else "-D"
    return [f"{prefix}{key}={launcher.resolve().as_posix()}" for key in LAUNCHER_KEYS]


def cache_environment(env: dict[str, str]) -> dict[str, str]:
    return {key: value for key, value in env.items()
            if not key.upper().startswith("SCCACHE_") and key.upper() not in LAUNCHER_KEYS}


@contextmanager
def cache_server(env: dict[str, str], launcher: Path, directory: Path):
    # Explicit local-only cache configuration; discard inherited remote/build
    # cache settings. Use a distinct daemon for each command and fixture.
    env = cache_environment(env)
    directory.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="ef-sccache-config-") as tmp:
        config = Path(tmp) / "config.toml"
        config.write_text("", encoding="utf-8")
        with socket.socket() as port_probe:
            port_probe.bind(("127.0.0.1", 0))
            port = port_probe.getsockname()[1]
        env.update(SCCACHE_CONF=str(config), SCCACHE_DIR=str(directory),
                   SCCACHE_CACHE_SIZE="1G", SCCACHE_DIRECT="false",
                   SCCACHE_SERVER_PORT=str(port), SCCACHE_IDLE_TIMEOUT="0")
        subprocess.run([str(launcher), "--start-server"], env=env, check=True)
        try:
            yield env
        finally:
            subprocess.run([str(launcher), "--stop-server"], env=env, check=True)


def cache_counts(document: dict) -> dict[str, int]:
    if document.get("use_preprocessor_cache_mode") is not False:
        raise RuntimeError("launcher must prove preprocessor-cache mode is disabled")
    stats = document["stats"]

    def count(name: str) -> int:
        values = stats[name]["counts"].values()
        if not all(type(value) is int and value >= 0 for value in values):
            raise ValueError(f"invalid launcher statistics for {name}")
        return sum(values)

    scalar_errors = [stats[key] for key in ("cache_read_errors", "cache_write_errors", "cache_timeouts")]
    if not all(type(value) is int and value >= 0 for value in scalar_errors):
        raise ValueError("invalid cache error counters")
    return {"hits": count("cache_hits"), "misses": count("cache_misses"),
            "errors": count("cache_errors") + sum(scalar_errors)}


def launcher_stats(launcher: Path, env: dict[str, str]) -> dict:
    return json.loads(output([str(launcher), "--show-stats", "--stats-format=json"], env))


def require_fixture_counts(counts: dict[str, int], *, warm: bool) -> None:
    if counts["errors"] or counts["hits"] != (2 if warm else 0) or counts["misses"] != (0 if warm else 2):
        raise RuntimeError(f"unexpected MSVC fixture {'warm' if warm else 'cold/changed'} counters: {counts}")


def require_uncached_configure(document: dict) -> None:
    counts = cache_counts(document)
    requests = document["stats"]["compile_requests"]
    if type(requests) is not int or requests != 0 or any(counts.values()):
        raise RuntimeError(f"configure probes reached the product cache: {requests=}, {counts=}")


def probe(launcher: Path, *, wheel: bool, env: dict[str, str]) -> dict:
    """Cold + clean warm + incremental shared-header edit through actual Ninja."""
    with TemporaryDirectory(prefix="ef-msvc-cache-probe-") as tmp:
        root = Path(tmp)
        source, build = root / "source", root / "build"
        source.mkdir()
        write_fixture(source)
        # CMake intentionally fails some feature/OS probes (e.g. pthread on
        # Windows). A failed preprocessing probe is a cache error in sccache.
        # Exercise this boundary for both actual Ninja generators.
        with (source / "CMakeLists.txt").open("a", encoding="utf-8") as fixture:
            fixture.write(
                'include(CheckCSourceCompiles)\n'
                'check_c_source_compiles("#error intentional negative platform probe\\n'
                'int main(void) { return 0; }" EF_CACHE_EXPECTED_NEGATIVE)\n'
                'if(EF_CACHE_EXPECTED_NEGATIVE)\n'
                '  message(FATAL_ERROR "Expected negative compiler probe unexpectedly succeeded")\n'
                'endif()\n'
            )
        generator = "Ninja" if wheel else "Ninja Multi-Config"
        with cache_server(env, launcher, root / "cache") as trial:
            def configure() -> dict:
                subprocess.run([str(launcher), "--zero-stats"], env=trial, check=True, stdout=sys.stderr)
                subprocess.run(["cmake", "-S", str(source), "-B", str(build), "-G", generator,
                                "-DCMAKE_BUILD_TYPE=Release", "-DPROBE_OFFSET=0", "-DCMAKE_C_COMPILER=cl.exe",
                                "-DCMAKE_CXX_COMPILER=cl.exe", *launcher_arguments(launcher),
                                *(() if wheel else NINJA_NATIVE_RELEASE_ARGS)],
                               env=trial, check=True, stdout=sys.stderr)
                stats = launcher_stats(launcher, trial)
                require_uncached_configure(stats)
                return stats

            def build_and_check(expected: str, *, warm: bool) -> dict:
                subprocess.run([str(launcher), "--zero-stats"], env=trial, check=True, stdout=sys.stderr)
                subprocess.run(["cmake", "--build", str(build), "--config", "Release", "--parallel", "2"],
                               env=trial, check=True, stdout=sys.stderr)
                executable = build / ("cache_probe.exe" if wheel else "Release/cache_probe.exe")
                if output([str(executable)], trial) != expected:
                    raise RuntimeError("MSVC fixture did not observe its exact header value")
                counts = cache_counts(launcher_stats(launcher, trial))
                require_fixture_counts(counts, warm=warm)
                return counts

            cold_configure = configure()
            check_experiment_identity(cmake_cache_identity(build), wheel=wheel, launcher=launcher)
            cold = build_and_check("34", warm=False)
            shutil.rmtree(build)
            warm_configure = configure()
            warm = build_and_check("34", warm=True)
            # The current build must have recorded dependencies from CACHE HITS,
            # not just from original compiler invocations. No clean rebuild here.
            (source / "value.h").write_text("#define VALUE 23\n", encoding="utf-8")
            changed = build_and_check("46", warm=False)
            return {"generator": generator, "cold": cold, "warm": warm, "header_changed": changed,
                    "cold_configure": cold_configure, "warm_configure": warm_configure}


class MemoryStatus(ctypes.Structure):
    _fields_ = [("length", ctypes.c_uint32), ("load", ctypes.c_uint32),
                ("total_physical", ctypes.c_uint64), ("available_physical", ctypes.c_uint64),
                ("total_page_file", ctypes.c_uint64), ("available_page_file", ctypes.c_uint64),
                ("total_virtual", ctypes.c_uint64), ("available_virtual", ctypes.c_uint64),
                ("available_extended_virtual", ctypes.c_uint64)]


class FileTime(ctypes.Structure):
    _fields_ = [("low", ctypes.c_uint32), ("high", ctypes.c_uint32)]

    def ticks(self) -> int:
        return (self.high << 32) | self.low


def system_sample() -> tuple[int, int, int, int]:
    """Total and used physical RAM bytes; cumulative total and idle CPU ticks."""
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    memory = MemoryStatus()
    memory.length = ctypes.sizeof(memory)
    idle, kernel_time, user = FileTime(), FileTime(), FileTime()
    if not kernel.GlobalMemoryStatusEx(ctypes.byref(memory)) or not kernel.GetSystemTimes(
        ctypes.byref(idle), ctypes.byref(kernel_time), ctypes.byref(user)
    ):
        raise ctypes.WinError(ctypes.get_last_error())
    return memory.total_physical, memory.total_physical - memory.available_physical, kernel_time.ticks() + user.ticks(), idle.ticks()


def resources(samples: list[tuple[int, int, int, int]]) -> dict:
    percentages = []
    total_ticks = idle_ticks = 0
    for previous, current in zip(samples, samples[1:]):
        elapsed, idle = current[2] - previous[2], current[3] - previous[3]
        if elapsed > 0 and 0 <= idle <= elapsed:
            total_ticks += elapsed
            idle_ticks += idle
            percentages.append(100 * (elapsed - idle) / elapsed)
    return {
        "logical_cpus": os.cpu_count(),
        "system_physical_ram_bytes": samples[0][0],
        "system_peak_used_ram_bytes_sampled": max(sample[1] for sample in samples),
        "system_mean_cpu_busy_percent": round(100 * (total_ticks - idle_ticks) / total_ticks, 2) if total_ticks else None,
        "system_peak_cpu_busy_percent_sampled": round(max(percentages), 2) if percentages else None,
        "samples": len(samples),
    }


def measure(command: list[str], env: dict[str, str], sample=system_sample) -> dict:
    samples = [sample()]
    start = time.monotonic()
    with subprocess.Popen(command, env=env) as process:
        result = process.poll()
        while result is None:
            try:
                result = process.wait(timeout=1)
            except subprocess.TimeoutExpired:
                pass
            samples.append(sample())
        if len(samples) == 1:
            samples.append(sample())
    return {"elapsed_seconds": round(time.monotonic() - start, 3), "returncode": result, **resources(samples)}


def cmake_cache_identity(root: Path) -> dict[str, str]:
    """Retain actual CMake generator and toolchain/launcher fields, not guesses."""
    cache = root / "CMakeCache.txt"
    if not cache.is_file():
        raise RuntimeError("expected configured build identity unavailable")
    keys = {"CMAKE_GENERATOR", "CMAKE_GENERATOR_PLATFORM", "CMAKE_GENERATOR_TOOLSET",
            "CMAKE_BUILD_TYPE", "CMAKE_CONFIGURATION_TYPES", "CMAKE_TRY_COMPILE_CONFIGURATION", "CMAKE_MAKE_PROGRAM", "CMAKE_CACHE_MAJOR_VERSION",
            "CMAKE_CACHE_MINOR_VERSION", "CMAKE_CACHE_PATCH_VERSION",
            "CMAKE_C_COMPILER", "CMAKE_CXX_COMPILER",
            "CMAKE_C_COMPILER_LAUNCHER", "CMAKE_CXX_COMPILER_LAUNCHER"}
    actual = {}
    for line in cache.read_text(encoding="utf-8").splitlines():
        field, sep, value = line.partition("=")
        key = field.partition(":")[0]
        if sep and key in keys:
            actual[key] = value
    if not actual.get("CMAKE_GENERATOR"):
        raise RuntimeError("CMake generator identity unavailable")
    return actual


def check_experiment_identity(identity: dict[str, str], *, wheel: bool, launcher: Path | None) -> None:
    expected = "Ninja" if wheel else "Ninja Multi-Config"
    if identity.get("CMAKE_GENERATOR") != expected:
        raise RuntimeError("requested Ninja generator was not used")
    if not wheel and (identity.get("CMAKE_CONFIGURATION_TYPES") != "Release"
                      or identity.get("CMAKE_TRY_COMPILE_CONFIGURATION") != "Release"):
        raise RuntimeError("native Ninja configuration must use Release for the compiler probe and build")
    for lang in ("C", "CXX"):
        compiler = identity.get(f"CMAKE_{lang}_COMPILER", "")
        if Path(compiler).name.casefold() != "cl.exe":
            raise RuntimeError(f"unexpected experimental {lang} compiler: {compiler}")
        actual = identity.get(f"CMAKE_{lang}_COMPILER_LAUNCHER", "")
        if launcher is not None and Path(actual).resolve() != launcher.resolve():
            raise RuntimeError(f"requested {lang} launcher was not used")
        if launcher is None and actual:
            raise RuntimeError(f"unexpected cache launcher in no-cache {lang} control")


def settings() -> tuple[int, str, bool]:
    parallel = os.environ.get("EF_CI_WINDOWS_PARALLELISM", "2")
    generator = os.environ.get("EF_CI_WINDOWS_GENERATOR", "visual-studio")
    cache = os.environ.get("EF_CI_WINDOWS_COMPILER_CACHE", "false")
    if parallel not in {"2", "3", "4"} or generator not in {"visual-studio", "ninja"} or cache not in {"true", "false"}:
        raise ValueError("invalid Windows build experiment settings")
    if cache == "true" and generator != "ninja":
        raise ValueError("Windows compiler cache experiment requires Ninja")
    return int(parallel), generator, cache == "true"


def prepare(kind: str, root: Path, receipt: Path) -> None:
    parallel, generator, cache = settings()
    if generator != "ninja" or not cache:
        raise ValueError("cannot prepare an unrequested Windows cache experiment")
    launcher = install_launcher(root)
    env = msvc_environment()
    identity = toolchain_identity(env)
    evidence = {"toolchain": identity, "launcher_sha256": sha256(launcher), "parallelism": parallel,
                "commit": output(["git", "rev-parse", "HEAD"]),
                "tree": output(["git", "rev-parse", "HEAD^{tree}"]),
                "mode": kind, "probe": probe(launcher, wheel=kind == "wheel", env=env)}
    report(receipt, evidence)
    # Exact toolchain/image, cache configuration, and build kind; candidate/build
    # inputs are bound separately in the workflow's cache key.
    fingerprint = hashlib.sha256(json.dumps({**identity, "launcher": sha256(launcher),
                                             "kind": kind, "generator": evidence["probe"]["generator"],
                                             "config": "Release", "native_release_args": NINJA_NATIVE_RELEASE_ARGS, "direct": False}, sort_keys=True).encode()).hexdigest()
    with Path(os.environ["GITHUB_OUTPUT"]).open("a", encoding="utf-8") as stream:
        stream.write(f"fingerprint={fingerprint}\n")


def run_phase(phase: str, receipt: Path, root: Path, command: list[str]) -> int:
    parallel, generator, cache = settings()
    wheel = phase == "wheel-build"
    env = msvc_environment() if generator == "ninja" else dict(os.environ)
    if generator == "ninja" and phase == "native-configure":
        command = [*command, *NINJA_NATIVE_RELEASE_ARGS]
    if generator == "ninja" and wheel:
        env["CMAKE_GENERATOR"] = "Ninja"
        env["CC"] = "cl.exe"
        env["CXX"] = "cl.exe"
    if wheel:
        env["CMAKE_BUILD_PARALLEL_LEVEL"] = str(parallel)
    launcher = root / "sccache.exe" if cache else None
    if launcher is not None and not launcher.is_file():
        raise RuntimeError("cache requested without verified launcher")
    evidence = {
        "phase": phase, "requested_parallelism": parallel, "requested_generator_mode": generator,
        "cache_experiment": cache, "commit": output(["git", "rev-parse", "HEAD"]),
        "tree": output(["git", "rev-parse", "HEAD^{tree}"]),
        "runner_image": os.environ.get("ImageOS", ""), "runner_image_version": os.environ.get("ImageVersion", ""),
        "cmake_version": output(["cmake", "--version"], env), "python_version": sys.version,
    }
    if generator == "ninja":
        evidence["experimental_toolchain"] = toolchain_identity(env)
    if launcher is None:
        result = measure(command, env)
    else:
        proof = json.loads(receipt.with_name("compiler-cache-probe.json").read_text(encoding="utf-8"))
        expected = {"mode": "wheel" if wheel else "native", "parallelism": parallel,
                    "commit": evidence["commit"], "tree": evidence["tree"],
                    "toolchain": evidence["experimental_toolchain"], "launcher_sha256": sha256(launcher)}
        if any(proof.get(key) != value for key, value in expected.items()):
            raise RuntimeError("cache probe receipt does not match this build's candidate and toolchain")
        expected_generator = "Ninja" if wheel else "Ninja Multi-Config"
        if proof["probe"]["generator"] != expected_generator:
            raise RuntimeError("cache probe generator does not match build")
        for stage in ("cold", "warm", "header_changed"):
            require_fixture_counts(proof["probe"][stage], warm=stage == "warm")
        for stage in ("cold_configure", "warm_configure"):
            require_uncached_configure(proof["probe"][stage])
        # Native build reuses the configured launchers; isolated PEP 517 wheel
        # uses scikit-build-core's CMake defines, not inherited launcher env.
        if phase == "native-configure" or wheel:
            command = [*command, *launcher_arguments(launcher, wheel=wheel)]
        with cache_server(env, launcher, root / "cache") as active:
            result = measure(command, active)
            report(receipt, {**evidence, **result})
            evidence["cache_stats"] = launcher_stats(launcher, active)
    evidence.update(result)
    report(receipt, evidence)  # Keep metrics even when compilation fails.
    if result["returncode"]:
        return result["returncode"]
    build = Path(os.environ["SKBUILD_BUILD_DIR"]) if wheel else Path("build-windows-qualification")
    evidence["configured_build"] = cmake_cache_identity(build)
    report(receipt, evidence)
    if generator == "ninja":
        configured = evidence["configured_build"]
        check_experiment_identity(configured, wheel=wheel, launcher=launcher)
        selected_cl = compiler_path(env, "cl.exe")
        if any(sha256(compiler_path(env, configured[f"CMAKE_{lang}_COMPILER"])) != sha256(selected_cl)
               for lang in ("C", "CXX")):
            raise RuntimeError("configured MSVC compiler differs from the probed compiler")
    if launcher is not None:
        if phase == "native-configure":
            require_uncached_configure(evidence["cache_stats"])
        else:
            counts = cache_counts(evidence["cache_stats"])
            if counts["errors"] or not (counts["hits"] + counts["misses"] > 2):
                raise RuntimeError(f"product build did not demonstrate error-free compiler-cache use: {counts}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    prep = sub.add_parser("prepare")
    prep.add_argument("kind", choices=("native", "wheel"))
    prep.add_argument("root", type=Path)
    prep.add_argument("receipt", type=Path)
    run = sub.add_parser("measure")
    run.add_argument("phase", choices=PHASES)
    run.add_argument("root", type=Path)
    run.add_argument("receipt", type=Path)
    # A positional executable followed by REMAINDER survives PowerShell native
    # argument handling; bare "--" is consumed by PowerShell before Python.
    run.add_argument("executable", choices=("cmake", "python"))
    run.add_argument("args", nargs=argparse.REMAINDER)
    args = parser.parse_args(argv)
    if args.command == "prepare":
        prepare(args.kind, args.root, args.receipt)
        return 0
    if not args.args or args.executable != ("python" if args.phase == "wheel-build" else "cmake"):
        parser.error("measure requires the build command for the selected phase")
    return run_phase(args.phase, args.receipt, args.root, [args.executable, *args.args])


if __name__ == "__main__":
    raise SystemExit(main())
