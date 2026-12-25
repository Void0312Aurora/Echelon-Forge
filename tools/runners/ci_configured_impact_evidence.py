"""Summarize existing CMake/CTest configuration data for a manual impact audit.

This is observational evidence, not a scheduling decision or a dependency
registry. In particular, declared sources are not the compiler's include graph,
and one configured platform cannot prove another platform or wheel independence.
"""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def reply_file(reply: Path, name: str) -> dict:
    if Path(name).name != name:
        raise ValueError("invalid CMake reply filename")
    return read_json(reply / name)


def normalized_path(root: Path, path: str) -> Path:
    return (root / path).resolve()


def summarize(repo: Path, build: Path, tracked: set[str], ctest: dict) -> dict:
    repo, build = repo.resolve(), build.resolve()
    reply = build / ".cmake" / "api" / "v1" / "reply"
    indexes = list(reply.glob("index-*.json"))
    if len(indexes) != 1:
        raise ValueError("expected one current CMake File API reply index")
    index = read_json(indexes[0])
    model = reply_file(reply, index["reply"]["codemodel-v2"]["jsonFile"])
    if model["kind"] != "codemodel" or model["version"]["major"] != 2:
        raise ValueError("unexpected CMake codemodel format")
    if Path(model["paths"]["source"]).resolve() != repo or Path(model["paths"]["build"]).resolve() != build:
        raise ValueError("CMake reply is not for this source/build checkout")
    configurations = [config for config in model["configurations"] if config["name"] == "Release"]
    if len(configurations) != 1:
        raise ValueError("expected one explicitly configured Release model")
    targets = {}
    artifacts: dict[Path, list[str]] = {}
    for entry in configurations[0]["targets"]:
        target = reply_file(reply, entry["jsonFile"])
        if target["id"] != entry["id"] or target["name"] != entry["name"] or entry["id"] in targets:
            raise ValueError("inconsistent CMake target identity")
        sources = set()
        excluded = 0
        for source in target.get("sources", []):
            path = normalized_path(repo, source["path"])
            if source.get("isGenerated") or not path.is_relative_to(repo):
                excluded += 1
                continue
            relative = path.relative_to(repo).as_posix()
            if relative not in tracked:
                excluded += 1
                continue
            sources.add(relative)
        targets[entry["id"]] = {
            "name": target["name"], "type": target["type"],
            "tracked_declared_sources": sorted(sources),
            "generated_external_or_untracked_source_count": excluded,
            "build_dependencies": sorted({dep["id"] for dep in target.get("dependencies", [])}),
        }
        for artifact in target.get("artifacts", []):
            artifacts.setdefault(normalized_path(build, artifact["path"]), []).append(entry["id"])
    if ctest["kind"] != "ctestInfo" or ctest["version"]["major"] != 1:
        raise ValueError("unexpected CTest JSON inventory format")
    tests = []
    for test in ctest["tests"]:
        command = test.get("command", [])
        matches = artifacts.get(normalized_path(build, command[0]), []) if command else []
        labels = next((p["value"] for p in test.get("properties", []) if p["name"] == "LABELS"), [])
        tests.append({"name": test["name"], "labels": sorted(labels),
                      "direct_executable_target_ids": sorted(matches)})
    return {
        "platform": sys.platform,
        "configuration": configurations[0]["name"],
        "targets": targets,
        "ctest": sorted(tests, key=lambda test: test["name"]),
        "unresolved_build_dependency_ids": sorted({dep for target in targets.values()
                                                   for dep in target["build_dependencies"] if dep not in targets}),
        "limitations": [
            "Declared CMake sources are not complete preprocessor/include or generated-input closure.",
            "Build-order relationships are not proof of all runtime, package, or test consumers.",
            "Tests without a directly matched executable are unresolved, not unaffected.",
            "Only this configured Release model is represented; no other platform, CUDA, or wheel closure is established.",
            "This inventory cannot authorize reduced validation.",
        ],
    }


def main() -> None:
    repo = Path.cwd()
    build = Path(sys.argv[1]).resolve()
    tracked = {p.decode("utf-8") for p in subprocess.check_output(["git", "ls-files", "-z"]).split(b"\0") if p}
    ctest = json.loads(subprocess.check_output(["ctest", "--test-dir", str(build), "-C", "Release", "--show-only=json-v1"], text=True))
    evidence = summarize(repo, build, tracked, ctest)
    evidence["commit"], evidence["tree"] = subprocess.check_output(
        ["git", "rev-parse", "HEAD", "HEAD^{tree}"], text=True).splitlines()
    print(json.dumps(evidence, sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
