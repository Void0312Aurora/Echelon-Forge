"""Choose which smoke jobs a change needs, and check that they all passed.

A change that only edits the documents in PROSE_PATHS gets a link check. Every
other change, and anything that cannot be compared, runs the full smoke.

    python -m tools.runners.ci_impact plan           # impact job
    python -m tools.runners.ci_impact prose          # focused documentation job
    python -m tools.runners.ci_impact gate           # final job
    python -m tools.runners.ci_impact coverage-plan  # coverage-baseline workflow
"""

from __future__ import annotations

import json
import os
import posixpath
import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import unquote, urlsplit


# Pages for human readers. Nothing in the build, the runtime or the tests reads
# them; check that before adding a page.
PROSE_PATHS = frozenset({
    "docs/README.md",
    "docs/README.zh.md",
    "docs/architecture/overview.md",
    "docs/guides/engineering/testing_and_ci.md",
    "docs/reference/architecture/composition_migration.md",
    "docs/reference/architecture/composition_migration.zh.md",
})

_SOURCE = {"source-archive", "source-preflight"}
_LINUX = {"build-and-test", "linux-native-release", "linux-wheel-release"}
_WINDOWS = {"windows-native-qualification", "windows-qualification", "windows-wheel-qualification"}
SCOPES = {
    "prose": {"prose"},
    "linux-release": _SOURCE | _LINUX,
    "windows-qualification": _SOURCE | _WINDOWS,
    "kernel-and-configured-tests": _SOURCE | _LINUX | {"native-kernel"},
    "all": _SOURCE | _LINUX | _WINDOWS | {"native-kernel", "fast"},
}

INLINE_LINK = re.compile(r"\]\(\s*(?:<([^>\n]+)>|([^\s()]+))(?:\s+[^)]*)?\s*\)")
REFERENCE_LINK = re.compile(r"^\s{0,3}\[[^\]\n]+\]:\s*(?:<([^>\n]+)>|([^\s]+))")
FENCE = re.compile(r"^\s{0,3}(`{3,}|~{3,})(.*)$")


def git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True,
                          encoding="utf-8").stdout


def selected_jobs(scope: str) -> list[str]:
    return sorted(SCOPES[scope])


def tested_base(repo: Path) -> str:
    """The main commit that GitHub merged the pull request into for this run."""
    return next(line[7:] for line in git(repo, "cat-file", "commit", "HEAD").splitlines()
                if line.startswith("parent "))


def prose_paths(repo: Path, base: str) -> list[str]:
    """The edited documents if the whole change only edits PROSE_PATHS, else []."""
    try:
        records = git(repo, "diff", "--raw", "-z", "--no-renames", base, "HEAD").split("\0")[:-1]
    except (subprocess.CalledProcessError, UnicodeDecodeError):
        return []  # new branch, or the old commit is gone
    paths = []
    for metadata, path in zip(records[::2], records[1::2]):
        fields = metadata.split()
        # Added, deleted and moved pages, links and mode changes can break other files.
        if path not in PROSE_PATHS or (fields[0], fields[1], fields[-1]) != (":100644", "100644", "M"):
            return []
        paths.append(path)
    return paths


def make_plan(repo: Path, event_name: str, event: dict) -> dict:
    scope, base, paths = "all", None, []
    if event_name == "pull_request":
        base = tested_base(repo)
    elif event_name == "push":
        base = event["before"]
    elif event_name == "workflow_dispatch":
        scope = (event.get("inputs") or {}).get("scope", "all")
    if base:
        paths = prose_paths(repo, base)
        scope = "prose" if paths else "all"
    return {"scope": scope, "selected": selected_jobs(scope), "base": base, "prose_paths": paths}


def outdated(repo: Path, event: dict) -> list[str]:
    """Say so if the target branch or the pull request moved on during this run."""
    pull = event["pull_request"]
    base_ref, head_ref = f"refs/heads/{pull['base']['ref']}", f"refs/pull/{event['number']}/head"
    current = dict(line.split("\t")[::-1] for line in
                   git(repo, "ls-remote", "origin", base_ref, head_ref).splitlines())
    expected = {base_ref: tested_base(repo), head_ref: pull["head"]["sha"]}
    return [f"{ref} moved from {sha[:9]} to {str(current.get(ref))[:9]}; update the pull request and run again"
            for ref, sha in expected.items() if current.get(ref) != sha]


def link_targets(text: str) -> tuple[list[str], bool]:
    """Links outside fenced code, and whether a fence was left open."""
    fence, targets = None, []
    for line in text.splitlines():
        match = FENCE.match(line)
        if fence:
            if match and match[1].startswith(fence) and not match[2].strip():
                fence = None
        elif match:
            fence = match[1]
        else:
            for pattern in (INLINE_LINK, REFERENCE_LINK):
                targets.extend(m[1] or m[2] for m in pattern.finditer(line))
    return targets, fence is not None


def check_prose(repo: Path, plan: dict) -> list[str]:
    errors = []
    tree = set(git(repo, "ls-tree", "-r", "-t", "--name-only", "-z", "HEAD").split("\0"))
    for path in plan["prose_paths"]:
        whitespace = subprocess.run(["git", "-C", str(repo), "diff", "--check", plan["base"], "HEAD", "--", path],
                                    capture_output=True, text=True)
        if whitespace.returncode:
            errors.append(whitespace.stdout.strip())
        targets, open_fence = link_targets(git(repo, "show", f"HEAD:{path}"))
        if open_fence:
            errors.append(f"{path}: unclosed code block")
        for target in targets:
            url = urlsplit(target)
            if url.scheme or url.netloc or not url.path:
                continue
            resolved = posixpath.normpath(posixpath.join(posixpath.dirname(path), unquote(url.path)))
            if resolved not in tree:
                errors.append(f"{path}: broken link {target!r}")
    return errors


def check_results(selected: list[str], needs: dict) -> list[str]:
    """Selected jobs must pass; the others must not have run."""
    errors = [f"{job}: missing" for job in selected if job not in needs]
    for job, entry in sorted(needs.items()):
        wanted = "success" if job in selected or job == "impact" else "skipped"
        if entry["result"] != wanted:
            errors.append(f"{job}: expected {wanted}, got {entry['result']}")
    return errors


def summary(title: str, lines: list[str]) -> None:
    text = "\n".join([f"### {title}", *(f"- {line}" for line in lines)]) + "\n"
    print(text, end="")
    if path := os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(path, "a", encoding="utf-8") as stream:
            stream.write(text)


def main(mode: str) -> int:
    repo = Path.cwd()
    event_name = os.environ["GITHUB_EVENT_NAME"]
    event = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text(encoding="utf-8"))
    if mode in ("plan", "coverage-plan"):
        plan = make_plan(repo, event_name, event)
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as stream:
            stream.write(f"plan={json.dumps(plan)}\ncoverage_required={str(plan['scope'] != 'prose').lower()}\n")
        errors = outdated(repo, event) if event_name == "pull_request" else []
        summary(f"Scope: {plan['scope']}", errors or plan["prose_paths"] or plan["selected"])
        return int(bool(errors))
    if mode == "prose":
        errors = check_prose(repo, json.loads(os.environ["SMOKE_PLAN"]))
        summary("Documentation check", errors or ["passed"])
        return int(bool(errors))
    needs = json.loads(os.environ["SMOKE_RESULTS"])
    if needs["impact"]["result"] != "success":
        selected, errors = [], ["impact: no scope was selected"]
    else:
        selected = json.loads(needs["impact"]["outputs"]["plan"])["selected"]
        errors = check_results(selected, needs)
    if event_name == "pull_request":
        errors += outdated(repo, event)
    summary("Smoke result", errors or ["all selected jobs passed"])
    summary("What this run checked", [f"tested commit: {git(repo, 'rev-parse', 'HEAD').strip()}"] + [
        f"{job}: {entry['result'] if job in selected or job == 'impact' else 'not selected, so not checked'}"
        for job, entry in sorted(needs.items())])
    return int(bool(errors))


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1]))
