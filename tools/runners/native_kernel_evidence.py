"""Collect bounded, sanitized configure evidence from the hosted kernel builds.

The existing generated boundary manifests and CMake File API are the sources;
this is an artifact projection, not an additional boundary verifier. Successful
build steps and the separate JUnit reports remain the execution evidence.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
from pathlib import Path


# Only these non-secret configure choices are published. Dependency directory
# values are used locally to read actual Git identities, never copied out.
_CACHE_FIELDS = (
    "CMAKE_GENERATOR", "CMAKE_GENERATOR_PLATFORM", "CMAKE_BUILD_TYPE",
    "BUILD_TESTING", "EF_KERNEL_BUILD_TESTS", "EF_KERNEL_WITH_JSON",
    "EF_ENABLE_PROJECT_WARNINGS", "EF_FETCHCONTENT_REVALIDATE_PINS",
    "FETCHCONTENT_FULLY_DISCONNECTED", "EF_KERNEL_SHALLOW_FETCH",
)
_PATH_FIELDS = {"sources", "includes", "interface_includes"}
_MANIFEST_FIELDS = {
    "type", "compile_features", "interface_compile_features", "links",
    "interface_links", "position_independent_code", "compile_options",
    "interface_compile_options",
}
_SHA = re.compile(r"[0-9a-f]{40}(?:[0-9a-f]{24})?\Z")
# Only fixed generated-record schema keys may appear in diagnostic receipts.
# A KeyError may instead contain an arbitrary target id or a private path.
_DIAGNOSTIC_KEYS = {
    "reply", "codemodel-v2", "toolchains-v1", "jsonFile", "configurations",
    "name", "toolchains", "paths", "source", "targets", "id", "type", "build",
    "EF_KERNEL_WITH_JSON", "language", "compiler", "version", "role", "fragment",
    "path", "toolchains.CXX", "toolchains.CXX.compiler.id",
    "toolchains.CXX.compiler.version",
}


def _safe_path(value: str, roots: dict[str, Path]) -> str:
    # CMake uses forward slashes on both platforms; generated link fragments
    # may instead contain native Windows separators. Keep only known roots or
    # simple relative paths, never the other absolute runner/toolchain paths.
    value = value.replace("\\", "/")
    for label, root in sorted(roots.items(), key=lambda item: -len(str(item[1]))):
        prefix = root.resolve().as_posix().rstrip("/")
        windows = re.match(r"^[A-Za-z]:/", prefix) is not None
        candidate, expected = (value.casefold(), prefix.casefold()) if windows else (value, prefix)
        if candidate == expected or candidate.startswith(expected + "/"):
            relative = value[len(prefix):].lstrip("/")
            if ".." not in relative.split("/") and re.fullmatch(r"[-A-Za-z0-9_./ ]*", relative):
                return label + ("/" + relative if relative else "")
            return "<omitted-path>"
    if ".." not in value.split("/") and re.fullmatch(r"[-A-Za-z0-9_.]+(?:/[-A-Za-z0-9_.]+)*", value):
        return value
    return "<external-or-omitted-path>"


def _manifest_text(path: Path, roots: dict[str, Path]) -> str:
    lines = []
    for line in path.read_text(encoding="utf-8").splitlines():
        key, sep, value = line.partition("=")
        if not sep or key not in _PATH_FIELDS | _MANIFEST_FIELDS:
            # Do not copy an unexpected generated property verbatim.
            lines.append("<omitted-property>")
            continue
        if key in _PATH_FIELDS:
            values = [_safe_path(item, roots) for item in value.split("|") if item]
        elif key.endswith("compile_options"):
            # These are project warning options, not a raw compiler environment.
            values = [item if re.fullmatch(r"-W[A-Za-z0-9_-]+|/W[0-4]|/utf-8", item)
                      else "<omitted-option>" for item in value.split("|") if item]
        else:
            values = [item if re.fullmatch(r"[A-Za-z0-9_:+-]+|\$<LINK_ONLY:[A-Za-z0-9_:+-]+>", item)
                      else "<omitted-value>" for item in value.split("|") if item]
        lines.append(key + "=" + "|".join(values))
    if not any("=" in line for line in lines):
        raise ValueError("generated manifest contains no recorded properties")
    return "\n".join(lines) + "\n"


def _read_json(directory: Path, name: str) -> dict:
    # Reply files must be the generated JSON files in this build's reply dir.
    if Path(name).name != name or not name.endswith(".json"):
        raise ValueError("invalid reply filename")
    path = directory / name
    if path.stat().st_size > 4_000_000:
        raise ValueError("unexpectedly large generated reply")
    return json.loads(path.read_text(encoding="utf-8"))


def _configuration(codemodel: dict, requested: str) -> dict:
    configurations = codemodel["configurations"]
    matching = [config for config in configurations if config["name"] == requested]
    if len(matching) == 1:
        return matching[0]
    # The minimal core on a single-config generator may have no build type.
    if len(configurations) == 1 and configurations[0]["name"] == "":
        return configurations[0]
    raise ValueError("requested configuration absent or ambiguous")


def _cache(build: Path) -> dict[str, str]:
    entries = {}
    for line in (build / "CMakeCache.txt").read_text(encoding="utf-8").splitlines():
        match = re.fullmatch(r"([A-Za-z0-9_]+):[^=]+=(.*)", line)
        if match:
            entries[match[1]] = match[2]
    return entries


def _pin(build: Path, cache: dict[str, str], name: str) -> str:
    override = cache.get("FETCHCONTENT_SOURCE_DIR_" + name.upper())
    source = Path(override) if override else Path(cache.get("FETCHCONTENT_BASE_DIR", build / "_deps")) / (name + "-src")
    # Configuration already verifies exact source root, clean checkout and pin.
    # Record the observed Git identity, not a second copy of declared revisions.
    identity = subprocess.check_output(["git", "-C", str(source), "rev-parse", "--verify", "HEAD^{commit}"],
                                       text=True, stderr=subprocess.DEVNULL).strip()
    if not _SHA.fullmatch(identity):
        raise ValueError("invalid dependency identity")
    return identity


def _libraries(target: dict, roots: dict[str, Path]) -> list[str]:
    # File API fragments describe the generated link invocation; omit arbitrary
    # flags and external paths rather than saving full command or environment.
    libraries = []
    for fragment in target.get("link", {}).get("commandFragments", []):
        if fragment["role"] != "libraries":
            continue
        for token in re.findall(r'"[^"\n]*"|[^\s]+', fragment["fragment"]):
            token = token.strip('"')
            if re.fullmatch(r"-l[A-Za-z0-9_.+-]+", token):
                libraries.append(token)
            elif re.search(r"\.(?:a|lib|dylib|so(?:\.[0-9.]+)?)$", token, re.IGNORECASE):
                libraries.append(_safe_path(token, roots))
            else:
                libraries.append("<omitted-library-fragment>")
    return libraries


def _safe_metadata(value: str) -> str:
    # The retained generator/options/compiler identifiers have no filesystem
    # paths or arbitrary command fragments in the supported hosted matrix.
    return value if re.fullmatch(r"[-A-Za-z0-9_.+ ]*", value) else "<omitted-value>"


def _toolchain_records(toolchains: list[dict]) -> list[dict]:
    records = []
    for item in toolchains:
        language = item["language"]
        compiler = item["compiler"]
        record = {"language": _safe_metadata(language)}
        # CMake File API toolchains-v1 compiler id and version are optional
        # members; in particular an auxiliary Windows resource compiler may
        # expose only a path. Preserve a real CXX identity for Kernel evidence
        # but explicitly record unavailable auxiliary metadata rather than
        # inventing an identity or publishing the raw path.
        for field in ("id", "version"):
            value = compiler.get(field)
            if value is None or value == "":
                if language == "CXX":
                    raise KeyError(f"toolchains.CXX.compiler.{field}")
                record[f"compiler_{field}"] = None
            elif not isinstance(value, str):
                raise ValueError("invalid compiler identity metadata")
            else:
                safe_value = _safe_metadata(value)
                if language == "CXX" and safe_value == "<omitted-value>":
                    raise ValueError("invalid CXX compiler identity metadata")
                record[f"compiler_{field}"] = safe_value
        records.append(record)
    if not any(record["language"] == "CXX" for record in records):
        raise KeyError("toolchains.CXX")
    return records


def _collect_build(build: Path, repo: Path, requested: str) -> dict:
    reply = build / ".cmake/api/v1/reply"
    indexes = sorted(reply.glob("index-*.json"))
    if not indexes:
        raise FileNotFoundError("CMake File API index missing")
    index = _read_json(reply, indexes[-1].name)["reply"]
    codemodel = _read_json(reply, index["codemodel-v2"]["jsonFile"])
    config = _configuration(codemodel, requested)
    toolchains = _read_json(reply, index["toolchains-v1"]["jsonFile"])["toolchains"]
    cache = _cache(build)
    roots = {"<source>": repo, "<build>": build,
             "<consumer-source>": Path(codemodel["paths"]["source"])}
    # When configured from the checkout, prefer the checkout label; the copied
    # consumer lives separately and gets its own public source-relative label.
    if roots["<consumer-source>"].resolve().is_relative_to(repo.resolve()):
        del roots["<consumer-source>"]
    targets = {}
    dependencies = {entry["id"]: entry["name"] for entry in config["targets"]}
    for entry in config["targets"]:
        name = entry["name"]
        if not name.startswith(("ef_kernel", "kernel_", "ef_composition_")):
            continue
        target = _read_json(reply, entry["jsonFile"])
        targets[name] = {
            "type": target["type"],
            "configured_dependencies": [dependencies[item["id"]] for item in target.get("dependencies", [])],
            "compile_groups": [{"language": group["language"],
                                "standard": group.get("languageStandard", {}).get("standard"),
                                "includes": [{"path": _safe_path(item["path"], roots),
                                              "system": item.get("isSystem", False)} for item in group.get("includes", [])]}
                               for group in target.get("compileGroups", [])],
            "generated_link_libraries": _libraries(target, roots),
        }
        if name not in ("ef_kernel", "ef_kernel_json"):
            continue
        kernel_build = (build / target["paths"]["build"]).resolve()
        if not kernel_build.is_relative_to(build.resolve()):
            raise ValueError("kernel generated path outside build")
        manifest = kernel_build / f"{name}_boundary_manifest.txt"
        option_files = sorted(kernel_build.glob(f"{name}_compile_options_{config['name']}_*.txt"))
        if not option_files:
            raise FileNotFoundError("evaluated compile options missing")
        targets[name]["generated_manifests"] = {
            path.name: _manifest_text(path, roots) for path in [manifest, *option_files]
        }
        install = (kernel_build / "cmake_install.cmake").read_text(encoding="utf-8")
        targets[name]["local_install_file_commands"] = len(re.findall(r"(?im)^\s*file\s*\(\s*INSTALL\b", install))
    if "ef_kernel" not in targets or (cache["EF_KERNEL_WITH_JSON"] == "ON" and "ef_kernel_json" not in targets):
        raise ValueError("expected kernel generated evidence missing")
    pins = {}
    for dependency, target in (("nlohmann_json", "ef_kernel_json"), ("doctest", "ef_kernel_test")):
        pins[dependency] = _pin(build, cache, dependency) if target in targets else "not requested"
    return {
        "configuration": config["name"],
        "configure": {key: _safe_metadata(cache[key]) for key in _CACHE_FIELDS if key in cache},
        "toolchains": _toolchain_records(toolchains),
        "observed_dependency_revisions": pins,
        "configured_targets": targets,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build", type=Path, action="append", required=True)
    parser.add_argument("--configuration", default="Release")
    parser.add_argument("--results", type=Path, required=True)
    parser.add_argument("--prior-status", choices=("success", "failure", "cancelled"), required=True)
    args = parser.parse_args()
    repo = Path.cwd()
    args.results.mkdir(parents=True, exist_ok=True)
    checkout = (args.results / "checkout.txt").read_text(encoding="utf-8-sig").splitlines()
    if len(checkout) != 2 or not all(_SHA.fullmatch(item) for item in checkout):
        raise ValueError("invalid checkout identity")
    summary = {"checkout": {"commit": checkout[0], "tree": checkout[1]},
               "prior_step_status": args.prior_status, "requested_configuration": args.configuration,
               "junit_reports": sorted(path.name for path in args.results.glob("*.xml")), "builds": {}}
    incomplete = False
    for build in args.build:
        try:
            data = _collect_build(build, repo, args.configuration)
        except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as error:
            # Partial/failed configurations are not reported as complete. Avoid
            # emitting exception messages that may include private runner paths.
            data = {"evidence": "unavailable", "reason": type(error).__name__}
            if isinstance(error, KeyError):
                key = error.args[0] if error.args else None
                data["missing_field"] = key if isinstance(key, str) and key in _DIAGNOSTIC_KEYS else "<unclassified-key>"
            incomplete = True
        summary["builds"][build.name] = data
    (args.results / "kernel-build-evidence.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    if incomplete:
        print("Kernel configure evidence incomplete; see kernel-build-evidence.json")
    return int(incomplete)


if __name__ == "__main__":
    raise SystemExit(main())
