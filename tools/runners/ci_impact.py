"""Choose which smoke jobs a change needs, and check that they all passed.

A change to nothing but documents (.md files in docs/ or at the top level) runs
only the source checks. Every other change, and anything that cannot be compared,
runs the full smoke. tests/conftest.py keeps the other tests from reading documents.

    python -m tools.runners.ci_impact plan           # impact job
    python -m tools.runners.ci_impact gate           # final job
    python -m tools.runners.ci_impact coverage-plan  # coverage-baseline workflow
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path


_SOURCE = {"source-archive", "source-preflight"}
_LINUX = {"build-and-test", "linux-native-release", "linux-wheel-release"}
_WINDOWS = {"windows-native-qualification", "windows-qualification", "windows-wheel-qualification"}
SCOPES = {
    "documents": {"source-preflight"},
    "linux-release": _SOURCE | _LINUX,
    "windows-qualification": _SOURCE | _WINDOWS,
    "kernel-and-configured-tests": _SOURCE | _LINUX | {"native-kernel"},
    "all": _SOURCE | _LINUX | _WINDOWS | {"native-kernel", "fast"},
}


def git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True,
                          encoding="utf-8").stdout


def selected_jobs(scope: str) -> list[str]:
    return sorted(SCOPES[scope])


def commit_parents(repo: Path, revision: str) -> list[str]:
    headers = git(repo, "cat-file", "commit", revision).split("\n\n", 1)[0]
    return [line[7:] for line in headers.splitlines() if line.startswith("parent ")]


def tested_base(repo: Path) -> str:
    """The integrated comparison base, possibly an upstream PR's merge commit."""
    return commit_parents(repo, "HEAD")[0]


def documents_only(repo: Path, base: str) -> bool:
    try:
        records = git(repo, "diff", "--raw", "-z", "--no-renames", base, "HEAD").split("\0")[:-1]
    except (subprocess.CalledProcessError, UnicodeDecodeError):
        return False  # new branch, or the old commit is gone
    for metadata, path in zip(records[::2], records[1::2]):
        old_mode, new_mode, *_, status = metadata.split()
        if not path.endswith(".md") or not (path.startswith("docs/") or "/" not in path):
            return False
        if not {old_mode[1:], new_mode} <= {"100644", "000000"}:
            return False  # a link or an executable
        # Some scenarios name a page that has to exist.
        if status == "D" and subprocess.run(["git", "-C", str(repo), "grep", "-qF", "-e", path.split("/")[-1],
                                             "HEAD", "--", ":!*.md"]).returncode != 1:
            return False
    return bool(records)


def make_plan(repo: Path, event_name: str, event: dict) -> dict:
    scope, base = "all", None
    if event_name == "pull_request":
        base = tested_base(repo)
    elif event_name == "push":
        base = event["before"]
    elif event_name == "workflow_dispatch":
        scope = (event.get("inputs") or {}).get("scope", "all")
    if base and documents_only(repo, base):
        scope = "documents"
    return {"scope": scope, "selected": selected_jobs(scope)}


def outdated(repo: Path, event: dict) -> list[str]:
    """Require the event's branch tips and its exact integrated merge candidate."""
    pull = event["pull_request"]
    base_ref, pull_ref = f"refs/heads/{pull['base']['ref']}", f"refs/pull/{event['number']}"
    base, head = pull["base"]["sha"], pull["head"]["sha"]
    candidate = git(repo, "rev-parse", "HEAD").strip()
    expected = {base_ref: base, f"{pull_ref}/head": head, f"{pull_ref}/merge": candidate}
    current = dict(line.split("\t")[::-1] for line in
                   git(repo, "ls-remote", "origin", *expected).splitlines())
    errors = [f"{ref} moved from {sha[:9]} to {str(current.get(ref))[:9]}; update the pull request and run again"
              for ref, sha in expected.items() if current.get(ref) != sha]
    if errors:
        return errors

    parents = commit_parents(repo, candidate)
    if len(parents) != 2 or parents[1] != head:
        return [f"candidate {candidate[:9]} does not merge event head {head[:9]}; "
                "update the pull request and run again"]
    # GitHub may integrate a stacked PR on its target PR's synthetic merge,
    # whose second parent is the actual target branch tip from the event.
    if parents[0] != base:
        upstream = commit_parents(repo, parents[0])
        if len(upstream) != 2 or upstream[1] != base:
            return [f"candidate {candidate[:9]} does not integrate event base {base[:9]}; "
                    "update the pull request and run again"]
    return []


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
            stream.write(f"plan={json.dumps(plan)}\ncoverage_required={str(plan['scope'] != 'documents').lower()}\n")
        errors = outdated(repo, event) if event_name == "pull_request" else []
        summary(f"Scope: {plan['scope']}", errors or plan["selected"])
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
