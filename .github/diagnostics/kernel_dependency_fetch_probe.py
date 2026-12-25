"""Isolated network acquisition experiment: not a CI qualification gate."""
import argparse
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
from time import monotonic


ROOT = Path(__file__).resolve().parents[2]
NAMES = ("nlohmann_json", "doctest")


def pins(root):
    # Diagnostic-only parsing of the two authoritative live declarations:
    # a declaration shape change is an explicit failure, never a stale pin.
    cmake = (root / "cmake/kernel_dependencies.cmake").read_text(encoding="utf-8")
    result = {}
    for name in NAMES:
        pattern = (
            rf"FetchContent_Declare\({name}\s+GIT_REPOSITORY\s+"
            r"(https://github\.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+\.git)"
            r'\s+GIT_TAG\s+"\$\{([A-Za-z_]+)\}"'
        )
        matches = re.findall(pattern, cmake)
        if len(matches) != 1:
            raise RuntimeError(f"cannot uniquely identify declaration: {name}")
        url, variable = matches[0]
        revisions = re.findall(rf"set\({re.escape(variable)}\s+([0-9a-f]{{40}})\)", cmake)
        if len(revisions) != 1:
            raise RuntimeError(f"cannot uniquely identify exact pin: {name}")
        result[name] = (url, revisions[0])
    return result


def execute(command, log, limit=60):
    start = monotonic()
    with log.open("w", encoding="utf-8") as out:
        process = subprocess.run(["timeout", "--kill-after=5s", f"{limit}s", *map(str, command)],
                                 stdout=out, stderr=subprocess.STDOUT, check=False)
    return {"returncode": process.returncode, "wall_seconds": monotonic() - start}


def probe(name, url, revision, mode, tree, output, root):
    output.mkdir(parents=True, exist_ok=False)
    dest = tree / f"{name}-{mode}"
    result = {"name": name, "url": url, "revision": revision, "mode": mode, "steps": {}}
    start = monotonic()
    commands = (
        [("acquire", ["git", "clone", "--no-checkout", "--origin", "origin", url, dest], 180)]
        if mode == "full" else [
            ("init", ["git", "init", "--quiet", dest], 30),
            ("origin", ["git", "-C", dest, "remote", "add", "origin", url], 30),
            ("acquire", ["git", "-C", dest, "fetch", "--no-tags", "--depth=1", "origin", revision], 180),
        ]
    )
    commands += [("checkout", ["git", "-C", dest, "checkout", "--detach", revision], 60)]
    for label, command, limit in commands:
        status = execute(command, output / f"{label}.log", limit)
        result["steps"][label] = status
        if status["returncode"] != 0:
            break
    else:
        # Neither header-only dependency may silently omit a submodule.
        listing = subprocess.check_output(["git", "-C", dest, "ls-tree", "-r", "HEAD"],
                                          text=True, timeout=30)
        if any(line.startswith("160000 ") for line in listing.splitlines()):
            raise RuntimeError(f"{name}: submodule handling is outside this two-dependency probe")
        verifier = output / "verify.cmake"
        verifier.write_text(
            'cmake_minimum_required(VERSION 3.20)\n'
            'include("${REPO}/cmake/kernel_dependencies.cmake")\n'
            '_ef_verify_kernel_dependency_source("${NAME}" "${SOURCE}" "${REVISION}")\n',
            encoding="utf-8",
        )
        result["steps"]["verify"] = execute(
            ["cmake", f"-DREPO={root}", f"-DNAME={name}", f"-DSOURCE={dest}",
             f"-DREVISION={revision}", "-P", verifier], output / "verify.log")
        if result["steps"]["verify"]["returncode"] == 0:
            result["head"] = subprocess.check_output(
                ["git", "-C", dest, "rev-parse", "HEAD"], text=True, timeout=30).strip()
            result["tree"] = subprocess.check_output(
                ["git", "-C", dest, "rev-parse", "HEAD^{tree}"], text=True, timeout=30).strip()
            result["shallow"] = subprocess.check_output(
                ["git", "-C", dest, "rev-parse", "--is-shallow-repository"], text=True, timeout=30).strip()
            result["git_objects_bytes"] = sum(
                p.stat().st_size for p in (dest / ".git/objects").rglob("*") if p.is_file())
    result["wall_seconds"] = monotonic() - start
    result["success"] = result.get("head") == revision
    (output / "result.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    if dest.exists():
        shutil.rmtree(dest)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=False)
    source = pins(ROOT)
    report = {"candidate": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT,
                                                    text=True).strip(), "pairs": []}
    with tempfile.TemporaryDirectory(prefix="ef-dependency-probe-") as temp:
        for index, (name, (url, revision)) in enumerate(source.items()):
            modes = ("full", "shallow") if index == 0 else ("shallow", "full")
            results = {mode: probe(name, url, revision, mode, Path(temp), out / f"{name}-{mode}", ROOT)
                       for mode in modes}
            full, shallow = results["full"], results["shallow"]
            report["pairs"].append({
                "name": name, "results": results,
                "exact_tree_match": full["success"] and shallow["success"] and full["tree"] == shallow["tree"],
            })
            (out / "comparison.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return 0 if all(pair["exact_tree_match"] for pair in report["pairs"]) else 1


if __name__ == "__main__":
    raise SystemExit(main())
