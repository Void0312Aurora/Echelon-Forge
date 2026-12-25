"""Manual Visual Studio/MSBuild compiler-cache proof; not a routine CI launcher.

MSBuild (not CMake's Ninja/Make compiler launcher) selects the verified
masquerading cl.exe through CLToolPath and per-TU MultiToolTask. Configuration,
linking, tracker settings, project flags and all qualification gates stay intact.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from urllib.request import urlopen
from zipfile import ZipFile

from tools.runners.ci_compiler_cache import strict_configuration, write_fixture
from tools.runners.ci_windows_build import (
    cmake_cache_identity, compiler_path, measure, msvc_environment, output, report,
    settings, sha256, toolchain_identity,
)

VERSION = "4.14.4"
ARCHIVE = f"ccache-{VERSION}-windows-x86_64.zip"
ARCHIVE_SHA256 = "e3084bd3660319dd27d561edb95e33a926b11ca1617985ea50ed8a2ec24fe80e"
MODES = ("native", "wheel")
CACHE_COUNTERS = ("cache_miss", "preprocessed_cache_hit", "direct_cache_hit")
# Preserve compiler pass-through for unsupported options (e.g. the Native
# mandatory /FI dependency fence). Do not change flags to manufacture hits.
BYPASS = {"unsupported_compiler_option", "could_not_use_precompiled_header"}
# The pinned release's --print-stats IDs. Explicitly account for all invocation
# reasons: a successful compile can still have a caching/tracking problem.
FAILURES = {
    "autoconf_test", "bad_compiler_arguments", "bad_input_file", "bad_output_file",
    "called_for_link", "called_for_preprocessing", "compile_failed",
    "compiler_check_failed", "compiler_produced_no_output",
    "compiler_produced_empty_output", "compiler_produced_stdout",
    "could_not_find_compiler", "could_not_use_modules", "disabled",
    "error_hashing_extra_file", "internal_error", "missing_cache_file",
    "modified_input_file", "multiple_source_files", "no_input_file",
    "output_to_stdout", "preprocessor_error", "recache", "remote_storage_error",
    "remote_storage_timeout", "unsupported_code_directive",
    "unsupported_environment_variable", "unsupported_source_encoding",
    "unsupported_source_language",
}
# Metadata/storage counters are not independent compiler-request outcomes.
NON_OUTCOMES = {
    "cache_size_kibibyte", "cleanups_performed", "direct_cache_miss",
    "files_in_cache", "local_storage_hit", "local_storage_miss",
    "local_storage_read_hit", "local_storage_read_miss", "local_storage_write",
    "max_cache_size_kibibyte", "max_files_in_cache",
    "obsolete_max_files", "obsolete_max_size", "preprocessed_cache_miss",
    "stats_zeroed_timestamp", "stats_updated_timestamp",
}
REMOTE_COUNTERS = {
    "remote_storage_hit", "remote_storage_miss", "remote_storage_read_hit",
    "remote_storage_read_miss", "remote_storage_write",
}
EXPECTED_FIXTURE = {
    "cold": (0, 3), "warm": (3, 0), "unchanged": (0, 0),
    "source_changed": (0, 1), "header_changed": (0, 3), "flags_changed": (0, 3),
}


def requested(kind: str) -> int:
    parallel, generator, ninja_cache = settings()
    if (kind not in MODES or generator != "visual-studio" or ninja_cache
            or os.environ.get("EF_CI_WINDOWS_MEASURE") != "true"
            or os.environ.get("GITHUB_EVENT_NAME") != "workflow_dispatch"
            or os.environ.get("EF_CI_WINDOWS_VS_CACHE") != "true"):
        raise ValueError("Visual Studio cache must be explicitly requested for this manual qualification job")
    return parallel


def install(root: Path) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    archive = root / ARCHIVE
    with urlopen(f"https://github.com/ccache/ccache/releases/download/v{VERSION}/{ARCHIVE}",
                 timeout=90) as remote, archive.open("wb") as local:
        shutil.copyfileobj(remote, local)
    if sha256(archive) != ARCHIVE_SHA256:
        raise RuntimeError("ccache release archive digest mismatch")
    launcher = root / "ccache.exe"
    with ZipFile(archive) as zipped:
        entries = [item for item in zipped.infolist() if Path(item.filename).name == launcher.name]
        if len(entries) != 1:
            raise RuntimeError("expected exactly one ccache executable in release archive")
        with zipped.open(entries[0]) as source, launcher.open("wb") as dest:
            shutil.copyfileobj(source, dest)
    if output([str(launcher), "--version"]).splitlines()[0] != f"ccache version {VERSION}":
        raise RuntimeError("unexpected ccache version")
    masquerade = root / "wrapper" / "cl.exe"
    masquerade.parent.mkdir(exist_ok=True)
    shutil.copyfile(launcher, masquerade)
    return launcher


def msbuild_args(launcher: Path) -> list[str]:
    # CLToolExe is not an MSBuild command-line override. Never shadow the real
    # compiler on PATH or install the wrapper in Visual Studio directories.
    path = launcher.resolve().parent / "wrapper"
    return [f"/p:CLToolPath={path}", "/p:UseMultiToolTask=true"]


def clean_environment(env: dict[str, str]) -> dict[str, str]:
    # Do not trust ambient remote cache, launcher or MSBuild property overrides.
    forbidden = {"CLTOOLPATH", "CLTOOLEXE", "USEMULTITOOLTASK", "TRACKFILEACCESS",
                 "SKBUILD_BUILD_TOOL_ARGS", "CMAKE_C_COMPILER_LAUNCHER",
                 "CMAKE_CXX_COMPILER_LAUNCHER"}
    return {key: value for key, value in env.items()
            if not key.upper().startswith(("CCACHE_", "SCCACHE_")) and key.upper() not in forbidden}


@contextmanager
def cache_env(launcher: Path, directory: Path, env: dict[str, str]):
    env = clean_environment(env)
    cl = compiler_path(env, "cl.exe")
    wrapper = launcher.parent / "wrapper" / "cl.exe"
    if wrapper.resolve() == cl or sha256(wrapper) != sha256(launcher):
        raise RuntimeError("masquerading compiler is not the verified ccache copy")
    directory.mkdir(parents=True, exist_ok=True)
    # Keep cache, temp and stats outside project/output trees. The upstream
    # MSBuild recipe relies on tracker treatment of temporary/AppData files.
    with TemporaryDirectory(prefix="session-", dir=directory.parent) as tmp:
        root = Path(tmp)
        config = strict_configuration(output([str(launcher), "--version"], env))
        config.update(compiler=str(cl), compiler_type="msvc", max_size="1G",
                      cache_dir=str(directory), temporary_dir=str(root / "tmp"),
                      stats_log=str(root / "requests.log"))
        path = root / "config"
        # ccache 4.14.4's ConfigReader consumes the following lines when a
        # value is empty. An explicit CONFIGPATH bypasses system and
        # directory-specific config, and clean_environment removed ambient
        # CCACHE_* settings, so the empty defaults can safely be omitted.
        # Still verify *every* expected value below, including empty ones.
        path.write_text("".join(f"{key} = {value}\n" for key, value in config.items() if value),
                        encoding="utf-8", newline="\n")
        env["CCACHE_CONFIGPATH"] = str(path)
        # Make the cache namespace explicit in the highest-priority inherited
        # settings; ccache may otherwise ignore cache_dir in its config file.
        env["CCACHE_DIR"] = str(directory)
        for key, value in config.items():
            actual = output([str(launcher), "--get-config", key], env)
            # ccache formats sizes in human-readable units and may normalize
            # path separators; equality of the configured paths remains strict.
            if key == "max_size":
                matches = actual in ("1G", "1 GB", "1.0 GB")
            elif key in {"compiler", "cache_dir", "temporary_dir", "stats_log"}:
                matches = Path(actual).resolve() == Path(value).resolve()
            else:
                matches = actual == value
            if not matches:
                raise RuntimeError(f"unexpected Visual Studio cache policy: {key}={actual}")
        yield env, root / "requests.log"


def parse_stats(document: str) -> dict[str, int]:
    result = {}
    for line in document.splitlines():
        key, sep, value = line.partition("\t")
        if not sep or not value.isdecimal() or key in result:
            raise ValueError(f"malformed ccache counter: {key}")
        result[key] = int(value)
    if not (set(CACHE_COUNTERS) | BYPASS | FAILURES) <= result.keys():
        raise ValueError("pinned ccache returned incomplete statistics")
    return result


def stats(launcher: Path, env: dict[str, str]) -> dict[str, int]:
    return parse_stats(output([str(launcher), "--print-stats"], env))


def require_counts(values: dict[str, int], *, hits: int | None = None,
                   misses: int | None = None, allow_bypass: bool = False) -> None:
    known = set(CACHE_COUNTERS) | BYPASS | FAILURES | NON_OUTCOMES
    invalid = {key: value for key, value in values.items() if value and
               (key in FAILURES or key not in known)}
    # Includes any unexpected remote storage activity; strict local config.
    invalid.update({key: values[key] for key in REMOTE_COUNTERS if values.get(key, 0)})
    if values["direct_cache_hit"] or values.get("direct_cache_miss", 0):
        invalid["direct_mode"] = 1
    if not allow_bypass:
        invalid.update({key: values[key] for key in BYPASS if values[key]})
    if (invalid or (hits is not None and values["preprocessed_cache_hit"] != hits)
            or (misses is not None and values["cache_miss"] != misses)):
        raise RuntimeError(f"unexpected Visual Studio compiler-cache statistics: {invalid or values}")


def reset(launcher: Path, env: dict[str, str]) -> None:
    subprocess.run([str(launcher), "--zero-stats"], env=env, check=True, stdout=sys.stderr)


def actual_compiler(build: Path, env: dict[str, str], generator: str | None = None) -> dict:
    identity = cmake_cache_identity(build)
    actual = identity["CMAKE_GENERATOR"]
    if not actual.startswith("Visual Studio ") or (generator and actual != generator):
        raise RuntimeError(f"expected the probed Visual Studio generator, found {actual}")
    if "Release" not in identity.get("CMAKE_CONFIGURATION_TYPES", "").split(";"):
        raise RuntimeError("expected Visual Studio Release configuration unavailable")
    # With a default x64 generator the platform may be empty; exact vcvars64
    # selected compiler path below disallows an x86/ARM substitution.
    if identity.get("CMAKE_GENERATOR_PLATFORM", "").casefold() not in ("", "x64"):
        raise RuntimeError("non-x64 Visual Studio generator platform")
    cl = compiler_path(env, "cl.exe")
    for lang in ("C", "CXX"):
        if identity.get(f"CMAKE_{lang}_COMPILER_LAUNCHER"):
            raise RuntimeError("unexpected CMake compiler launcher in Visual Studio build")
        # Visual Studio CMake can store compiler identity in generated language
        # files rather than the cache. Require one exact actual value.
        paths = list(build.glob(f"CMakeFiles/*/CMake{lang}Compiler.cmake"))
        if len(paths) != 1:
            raise RuntimeError(f"ambiguous configured {lang} compiler")
        match = re.search(r'^set\(CMAKE_' + lang + r'_COMPILER "([^"]+)"\)',
                          paths[0].read_text(encoding="utf-8"), re.MULTILINE)
        if not match or Path(match[1]).resolve() != cl:
            raise RuntimeError(f"configured {lang} compiler differs from probed real cl.exe")
    return {**identity, "real_cl_sha256": sha256(cl)}


def tracking_text(path: Path) -> str:
    data = path.read_bytes()
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16")
    if b"\0" in data:
        return data.decode("utf-16-le")
    return data.decode("utf-8-sig")


def tracking_records(text: str) -> dict[str, set[str]]:
    records: dict[str, set[str]] = {}
    source = ""
    for line in text.splitlines():
        line = line.strip().replace("\\", "/").casefold()
        if line.startswith("^"):
            source = line[1:]
            records.setdefault(source, set())
        elif line and source:
            records[source].add(line)
    return records


def tracker_files(build: Path, category: str, *, multi_tool_task: bool,
                  exclude_configure: bool = False) -> list[Path]:
    # Hosted VS 18 MultiToolTask uses the fully qualified CL task name for
    # read/write, while its command tracker retains the ordinary name.
    # Never substitute conventional read/write records for missing MTT ones.
    prefix = "microsoft.build.cpptasks.cl" if multi_tool_task and category != "command" else "cl"
    return sorted(path for path in build.rglob("*.tlog")
                  if path.name.casefold().startswith(f"{prefix}.{category}.")
                  and not (exclude_configure and any(
                      part.casefold() == "cmakefiles" for part in path.relative_to(build).parts)))


def fixture_tracking(build: Path, sources: tuple[str, ...], headers: tuple[str, ...],
                     *, multi_tool_task: bool = False) -> dict:
    # Read/write tracker logs must account for each distinct object and the
    # actual transitive header, not merely replay an include message on stdout.
    logs = {}
    for category in ("read", "write", "command"):
        files = tracker_files(build, category, multi_tool_task=multi_tool_task)
        if not files:
            raise RuntimeError(f"missing MSBuild CL {category} tracker logs")
        logs[category] = {}
        for path in files:
            for key, lines in tracking_records(tracking_text(path)).items():
                logs[category].setdefault(key, set()).update(lines)
    objects = set()
    for source in sources:
        for category in logs:
            matches = [lines for key, lines in logs[category].items()
                       if "|" not in key and key.endswith("/" + source)]
            if len(matches) != 1:
                raise RuntimeError(f"{source} lacks an individual CL {category} tracker record")
            if category == "read" and any(not any(line.endswith("/" + name) for line in matches[0]) for name in headers):
                raise RuntimeError(f"{source} tracker lost a required header dependency")
            if category == "write":
                candidates = {line for line in matches[0] if line.endswith(".obj")}
                if len(candidates) != 1 or candidates & objects:
                    raise RuntimeError(f"{source} lacks a distinct /Fo object")
                objects.update(candidates)
    return {"sources": len(sources), "distinct_objects": len(objects), "header_dependencies": list(headers),
            "tracker_family": "MultiToolTask" if multi_tool_task else "CL"}


def retain_tracking(build: Path, receipt: Path, stage: str) -> None:
    """Keep tracker files even when the CL evidence gate rejects them."""
    destination = receipt.parent / "vs-cache-tracking" / stage
    for path in sorted(build.rglob("*.tlog")):
        if path.is_file():
            target = destination / path.relative_to(build)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, target)


def fixture_workspace(env: dict[str, str]) -> Path:
    # MSBuild FileTracker deliberately discards dependencies under AppData
    # and system TEMP. Keep the cache itself there, but put the actual fixture
    # sources/builds in the ordinary checkout filesystem, like the Native
    # qualification. Never "fix" this by disabling tracking or ignoring headers.
    workspace = Path(os.environ["GITHUB_WORKSPACE"]).resolve()
    if workspace != Path.cwd().resolve() or not workspace.is_dir():
        raise RuntimeError("Visual Studio fixture requires the checked-out CI workspace")
    excluded = {"TEMP", "TMP", "LOCALAPPDATA", "APPDATA", "PROGRAMDATA", "ALLUSERSPROFILE"}
    for key, value in env.items():
        if key.upper() in excluded and value and workspace.is_relative_to(Path(value).resolve()):
            raise RuntimeError(f"Visual Studio fixture workspace is excluded from tracking: {key}")
    return workspace


def fixture(root: Path) -> None:
    write_fixture(root)
    (root / "middle.h").write_text('#include "value.h"\n', encoding="utf-8")
    (root / "fixture.c").write_text('#include "middle.h"\nint c_value(void) { return VALUE; }\n', encoding="utf-8")
    (root / "other.cpp").write_text('#include "middle.h"\nint other() { return VALUE; }\n', encoding="utf-8")
    (root / "main.cpp").write_text(
        '#include "middle.h"\n#include <cstdio>\nextern "C" int c_value(void);\nint other();\n'
        'int main() { std::printf("%d\\n", VALUE + c_value() + other()); }\n', encoding="utf-8")
    (root / "fence.h").write_text("#define FENCE 7\n", encoding="utf-8")
    (root / "fenced.cpp").write_text(
        '#include <cstdio>\n#ifndef FENCE\n#error forced include required\n#endif\n'
        'int main() { std::printf("%d\\n", FENCE); }\n', encoding="utf-8")
    with (root / "CMakeLists.txt").open("a", encoding="utf-8") as stream:
        stream.write(
            'target_sources(cache_probe PRIVATE other.cpp)\n'
            'set_source_files_properties(main.cpp PROPERTIES COMPILE_OPTIONS "/showIncludes")\n'
            'add_executable(fenced EXCLUDE_FROM_ALL fenced.cpp)\n'
            'target_compile_options(fenced PRIVATE "/FI${CMAKE_CURRENT_SOURCE_DIR}/fence.h")\n'
            'include(CheckCSourceCompiles)\n'
            'check_c_source_compiles("#error intentional negative probe\\nint main(void){return 0;}" EXPECTED_NEGATIVE)\n'
            'if(EXPECTED_NEGATIVE)\n message(FATAL_ERROR "negative configure probe succeeded")\nendif()\n'
        )


def response_file_probe(source: Path, launcher: Path, env: dict[str, str]) -> dict:
    """Exercise the same masquerade with real MSVC response-file quoting."""
    folder = source / "response file directory"
    folder.mkdir()
    unit = folder / "response.c"
    unit.write_text('#include "../middle.h"\nint main(void) {return VALUE == 17 ? 0 : 1;}\n', encoding="utf-8")
    obj = folder / "response.obj"
    exe = folder / "response.exe"
    response = folder / "compile.rsp"
    response.write_text(f'/nologo /c /showIncludes /Fo"{obj}" "{unit}"\n', encoding="utf-8")
    wrapper = launcher.parent / "wrapper" / "cl.exe"
    digest = None
    results = {}
    for stage, hits, misses in (("cold", 0, 1), ("warm", 1, 0)):
        reset(launcher, env)
        includes = output([str(wrapper), f"@{response}"], env)
        counters = stats(launcher, env)
        require_counts(counters, hits=hits, misses=misses)
        if not all(header in includes.casefold() for header in ("middle.h", "value.h")):
            raise RuntimeError("response-file /showIncludes output not replayed")
        if not obj.is_file() or (digest and sha256(obj) != digest):
            raise RuntimeError("response-file object not reproduced")
        digest = sha256(obj)
        subprocess.run([str(compiler_path(env, "cl.exe")), "/nologo", str(obj), f"/Fe{exe}"],
                       env=env, check=True, stdout=sys.stderr)
        subprocess.run([str(exe)], env=env, check=True)
        obj.unlink()
        exe.unlink()
        results[stage] = counters
    return results


def probe(launcher: Path, directory: Path, env: dict[str, str], receipt: Path, evidence: dict) -> None:
    proof = evidence["probe"] = {}
    with TemporaryDirectory(prefix=".ef-vs-cache-probe-", dir=fixture_workspace(env)) as temp:
        source, build = Path(temp) / "source", Path(temp) / "build"
        proof["fixture_source"] = str(source)
        source.mkdir()
        fixture(source)
        with cache_env(launcher, directory / "fixture-cache", env) as (active, _):
            def record(name: str, value: dict) -> None:
                proof[name] = value
                report(receipt, evidence)

            def diagnose_cold_tracking() -> None:
                # The cached cold build has already failed its tracker gate.
                # Collect the same fixture with the real compiler, both with
                # and without MultiToolTask, to separate a tracker format
                # assumption from a wrapper-induced loss. Never use these
                # diagnostic builds as a substitute for the failed proof.
                for name, args in (("real-compiler", []),
                                   ("real-compiler-mtt", ["--", "/p:UseMultiToolTask=true"])):
                    control = Path(temp) / name
                    diagnostic: dict = {}
                    try:
                        subprocess.run(["cmake", "-S", str(source), "-B", str(control),
                                        "-G", proof["generator"], "-A", "x64", "-DPROBE_OFFSET=0"],
                                       env=env, check=True, stdout=sys.stderr)
                        diagnostic["configured"] = actual_compiler(control, env, proof["generator"])
                        subprocess.run(["cmake", "--build", str(control), "--config", "Release",
                                        "--parallel", "2", "--target", "cache_probe", *args],
                                       env=env, check=True, stdout=sys.stderr)
                        diagnostic["tracking"] = fixture_tracking(
                            control, ("fixture.c", "main.cpp", "other.cpp"), ("middle.h", "value.h"),
                            multi_tool_task=bool(args))
                    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as exc:
                        diagnostic["error"] = str(exc)
                    finally:
                        retain_tracking(control, receipt, name)
                        record(name, diagnostic)

            def configure(name: str, offset: int) -> None:
                reset(launcher, active)
                # Real default Visual Studio generator, no CLToolPath until build.
                subprocess.run(["cmake", "-S", str(source), "-B", str(build), "-A", "x64",
                                f"-DPROBE_OFFSET={offset}"], env=active, check=True, stdout=sys.stderr)
                identity = actual_compiler(build, active, proof.get("generator"))
                proof["generator"] = identity["CMAKE_GENERATOR"]
                counters = stats(launcher, active)
                require_counts(counters, hits=0, misses=0)
                record(name, counters)

            def compile_stage(name: str, expected: str, *, fence: bool = False) -> None:
                reset(launcher, active)
                target = "fenced" if fence else "cache_probe"
                completed = subprocess.run(
                    ["cmake", "--build", str(build), "--config", "Release", "--parallel", "2",
                     "--target", target, "--", *msbuild_args(launcher)],
                    env=active, check=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                    text=True, errors="replace")
                print(completed.stdout, file=sys.stderr)
                counters = stats(launcher, active)
                record(name, counters)
                retain_tracking(build, receipt, name)
                if fence:
                    require_counts(counters, allow_bypass=True)
                    requests = sum(counters[key] for key in ("cache_miss", "preprocessed_cache_hit", *BYPASS))
                    if requests != 1 or (name != "fence_warm" and counters["preprocessed_cache_hit"]):
                        raise RuntimeError("forced-include fixture did not compile exactly one current TU")
                    tracking = fixture_tracking(build, ("fenced.cpp",), ("fence.h",), multi_tool_task=True)
                else:
                    hits, misses = EXPECTED_FIXTURE[name]
                    require_counts(counters, hits=hits, misses=misses)
                    if name in ("cold", "warm", "header_changed", "flags_changed"):
                        if not all(header in completed.stdout.casefold() for header in ("middle.h", "value.h")):
                            raise RuntimeError("MSVC /showIncludes output did not survive the launcher")
                    try:
                        tracking = fixture_tracking(build, ("fixture.c", "main.cpp", "other.cpp"),
                                                    ("middle.h", "value.h"), multi_tool_task=True)
                    except RuntimeError:
                        if name == "cold":
                            diagnose_cold_tracking()
                        raise
                if output([str(build / "Release" / f"{target}.exe")], active) != expected:
                    raise RuntimeError(f"{name} linked executable has stale behavior")
                record(name + "_tracking", tracking)

            record("response_file", response_file_probe(source, launcher, active))
            configure("cold_configure", 0)
            compile_stage("cold", "51")
            compile_stage("fence_cold", "7", fence=True)
            shutil.rmtree(build)
            configure("warm_configure", 0)
            compile_stage("warm", "51")
            compile_stage("fence_warm", "7", fence=True)
            compile_stage("unchanged", "51")
            (source / "fixture.c").write_text('#include "middle.h"\nint c_value(void) {return VALUE+1;}\n', encoding="utf-8")
            compile_stage("source_changed", "52")
            (source / "value.h").write_text("#define VALUE (31+OFFSET)\n", encoding="utf-8")
            compile_stage("header_changed", "94")
            configure("flags_configure", 2)
            compile_stage("flags_changed", "100")
            (source / "fence.h").write_text("#define FENCE 9\n", encoding="utf-8")
            compile_stage("fence_header_changed", "9", fence=True)
            # Some tracker/cache combinations have deleted cache entries on
            # MSBuild Clean. Demand a genuine Clean followed by cache replay,
            # not merely a deleted build directory from the earlier warm run.
            subprocess.run(["cmake", "--build", str(build), "--config", "Release",
                            "--target", "clean", "--", *msbuild_args(launcher)],
                           env=active, check=True, stdout=sys.stderr)
            reset(launcher, active)
            subprocess.run(["cmake", "--build", str(build), "--config", "Release",
                            "--target", "cache_probe", "--", *msbuild_args(launcher)],
                           env=active, check=True, stdout=sys.stderr)
            counts = stats(launcher, active)
            record("clean_warm", counts)
            retain_tracking(build, receipt, "clean_warm")
            require_counts(counts, hits=3, misses=0)
            if output([str(build / "Release/cache_probe.exe")], active) != "100":
                raise RuntimeError("MSBuild Clean/warm executable incorrect")
            record("clean_warm_tracking", fixture_tracking(build, ("fixture.c", "main.cpp", "other.cpp"),
                                                           ("middle.h", "value.h"), multi_tool_task=True))


def identity(kind: str, root: Path, env: dict[str, str]) -> dict:
    launcher = root / "ccache.exe"
    return {"profile": kind, "parallelism": requested(kind),
            "toolchain": toolchain_identity(env),
            "launcher_sha256": sha256(launcher), "archive_sha256": sha256(root / ARCHIVE),
            "wrapper_sha256": sha256(root / "wrapper" / "cl.exe"),
            "commit": output(["git", "rev-parse", "HEAD"]),
            "tree": output(["git", "rev-parse", "HEAD^{tree}"])}


def cache_directory(kind: str) -> Path:
    return Path(os.environ["LOCALAPPDATA"]) / "Temp" / "ef-ci-vs-cache-v1" / kind / "product-cache"


def prepare(kind: str, root: Path, receipt: Path) -> None:
    requested(kind)
    launcher = install(root)
    env = clean_environment(msvc_environment())
    evidence = identity(kind, root, env)
    if evidence["archive_sha256"] != ARCHIVE_SHA256 or evidence["wrapper_sha256"] != evidence["launcher_sha256"]:
        raise RuntimeError("unverified cache executable")
    directory = cache_directory(kind)
    directory.parent.mkdir(parents=True, exist_ok=True)
    # Fresh isolated fixture; never qualify against the product cache restore.
    with TemporaryDirectory(prefix="probe-", dir=directory.parent) as temp:
        probe(launcher, Path(temp), env, receipt, evidence)
    fingerprint = hashlib.sha256(json.dumps({
        "profile": kind, "toolchain": evidence["toolchain"], "launcher": evidence["launcher_sha256"],
        "generator": evidence["probe"]["generator"], "config": "Release",
        "strict": strict_configuration(f"ccache version {VERSION}"),
        "integration": "CLToolPath+UseMultiToolTask", "runner_implementation": sha256(Path(__file__)),
    }, sort_keys=True).encode()).hexdigest()
    evidence["fingerprint"] = fingerprint
    report(receipt, evidence)
    with Path(os.environ["GITHUB_OUTPUT"]).open("a", encoding="utf-8") as stream:
        stream.write(f"fingerprint={fingerprint}\ncache_dir={directory}\n")


def request_summary(document: str, counters: dict[str, int]) -> dict:
    """Correlate actual source-wise ccache outcomes with reset aggregate stats."""
    outcomes = {"cache_miss", "preprocessed_cache_hit", *BYPASS}
    observed = {key: 0 for key in outcomes}
    files = set()
    source = None
    reasons: list[str] = []

    def finish() -> None:
        if source is not None:
            if len(reasons) != 1 or not source:
                raise RuntimeError("ccache request has no unique accepted outcome")
            # CMake compiler checks must use the real tool, never the wrapper;
            # PEP 517 configure runs inside the measured pip command.
            path = source.replace("\\", "/").casefold()
            if any(name in path for name in ("/cmakescratch/", "/cmaketmp/", "compilerid", "cmtc_")):
                raise RuntimeError("CMake probe reached product compiler cache")
            files.add(path)
            observed[reasons[0]] += 1

    for line in document.splitlines():
        if line.startswith("# "):
            finish()
            source, reasons = line[2:].strip(), []
        elif line.strip() in outcomes:
            reasons.append(line.strip())
    finish()
    if observed != {key: counters[key] for key in outcomes}:
        raise RuntimeError("per-source ccache outcomes disagree with measured aggregate counters")
    total = sum(observed.values())
    if total <= 2:
        raise RuntimeError("insufficient real-product compiler requests")
    return {"total_requests": total, "distinct_sources": len(files),
            "results": observed,
            "cacheable_fraction": round((observed["cache_miss"] + observed["preprocessed_cache_hit"]) / total, 4),
            "hit_fraction": round(observed["preprocessed_cache_hit"] / total, 4)}


def product_tracking(build: Path) -> dict:
    counts = {}
    flags = {key: 0 for key in ("forced_include", "multiprocess", "separate_pdb", "embedded_debug")}
    for category in ("read", "write", "command"):
        files = tracker_files(build, category, multi_tool_task=True, exclude_configure=True)
        counts[category] = 0
        for path in files:
            records = tracking_records(tracking_text(path))
            counts[category] += len(records)
            if category == "command":
                for lines in records.values():
                    for label, flag in (("forced_include", "/fi"), ("multiprocess", "/mp"),
                                        ("separate_pdb", "/zi"), ("embedded_debug", "/z7")):
                        flags[label] += any(re.search(r"(?<!\S)" + flag, line) for line in lines)
    if not all(value > 2 for value in counts.values()):
        raise RuntimeError(f"product MSBuild tracker evidence missing: {counts}")
    return {"records": counts, "flags": flags, "tracker_family": "MultiToolTask"}


def run(kind: str, root: Path, receipt: Path, command: list[str]) -> int:
    parallel = requested(kind)
    env = clean_environment(msvc_environment())
    launcher = root / "ccache.exe"
    evidence = identity(kind, root, env)
    proof = json.loads(receipt.with_name("vs-cache-probe.json").read_text(encoding="utf-8"))
    if (any(proof.get(key) != value for key, value in evidence.items()) or
            evidence["archive_sha256"] != ARCHIVE_SHA256 or
            evidence["wrapper_sha256"] != evidence["launcher_sha256"]):
        raise RuntimeError("Visual Studio probe receipt does not match product candidate/toolchain")
    trial = proof["probe"]
    for stage, (hits, misses) in EXPECTED_FIXTURE.items():
        require_counts(trial[stage], hits=hits, misses=misses)
        if trial[stage + "_tracking"]["distinct_objects"] != 3:
            raise RuntimeError("incomplete probe object evidence")
    for stage in ("cold_configure", "warm_configure", "flags_configure"):
        require_counts(trial[stage], hits=0, misses=0)
    require_counts(trial["clean_warm"], hits=3, misses=0)
    if trial["clean_warm_tracking"]["distinct_objects"] != 3:
        raise RuntimeError("missing MSBuild Clean/warm tracker proof")
    require_counts(trial["response_file"]["cold"], hits=0, misses=1)
    require_counts(trial["response_file"]["warm"], hits=1, misses=0)
    for stage in ("fence_cold", "fence_warm", "fence_header_changed"):
        require_counts(trial[stage], allow_bypass=True)
        if trial[stage + "_tracking"]["distinct_objects"] != 1:
            raise RuntimeError("incomplete forced-include tracker evidence")
    generator = trial["generator"]
    if kind == "native":
        build = Path("build-windows-qualification")
        actual_compiler(build, env, generator)
        command = [*command, "--", *msbuild_args(launcher)]
    else:
        build = Path(os.environ["SKBUILD_BUILD_DIR"])
        # Explicit same Visual Studio generator; only PEP 517's actual build
        # step receives MSBuild flags, never CMake compiler/configure probes.
        env["CMAKE_GENERATOR"] = generator
        env["CMAKE_BUILD_PARALLEL_LEVEL"] = str(parallel)
        command = [*command, *(f"--config-settings=build.tool-args={arg}" for arg in msbuild_args(launcher))]
    with cache_env(launcher, cache_directory(kind), env) as (active, requests):
        reset(launcher, active)
        result = measure(command, active)
        evidence.update(result, fingerprint=proof["fingerprint"])
        report(receipt, evidence)
        counters = stats(launcher, active)
        evidence["cache_stats"] = counters
        evidence["bypassed"] = {key: counters[key] for key in sorted(BYPASS)}
        if requests.is_file():
            shutil.copyfile(requests, receipt.with_name("vs-cache-requests.log"))
        report(receipt, evidence)
        if result["returncode"]:
            return result["returncode"]
        evidence["configured_build"] = actual_compiler(build, active, generator)
        report(receipt, evidence)
        # Retain actual product tracker files (including alternative names)
        # before validating their family, counts and mandatory fence.
        retain_tracking(build, receipt, "product")
        evidence["product_tracking"] = product_tracking(build)
        report(receipt, evidence)
        if kind == "native" and not evidence["product_tracking"]["flags"]["forced_include"]:
            raise RuntimeError("native mandatory forced-include compiler fence evidence missing")
        require_counts(counters, allow_bypass=True)
        if counters["cache_miss"] + counters["preprocessed_cache_hit"] <= 2 or not requests.is_file():
            raise RuntimeError("real product did not demonstrate meaningful cacheable MSVC compilations")
        evidence["product_requests"] = request_summary(requests.read_text(encoding="utf-8"), counters)
        report(receipt, evidence)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("prepare", "build"):
        action = sub.add_parser(name)
        action.add_argument("kind", choices=MODES)
        action.add_argument("root", type=Path)
        action.add_argument("receipt", type=Path)
        if name == "build":
            action.add_argument("executable", choices=("cmake", "python"))
            action.add_argument("args", nargs=argparse.REMAINDER)
    args = parser.parse_args(argv)
    if args.command == "prepare":
        prepare(args.kind, args.root, args.receipt)
        return 0
    if args.executable != ("cmake" if args.kind == "native" else "python") or not args.args:
        parser.error("build requires the existing profile's build command")
    return run(args.kind, args.root, args.receipt, [args.executable, *args.args])


if __name__ == "__main__":
    raise SystemExit(main())
