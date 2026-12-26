"""Conservative smoke orchestration for an exact GitHub workflow candidate.

Only a small, owner-reviewed, human-facing documentation footprint is eligible
for reduced PR and integrated-main validation. This is not a source/test dependency catalogue.
"""

from __future__ import annotations

import json
import os
import posixpath
import re
import subprocess
import sys
from pathlib import Path
from urllib.error import URLError
from urllib.parse import unquote, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener


# These living navigation/reference/engineering pages are read by developers,
# not parsed by maintained build, runtime, or validation owners. The tracked
# sdist inventory still includes their bytes; prose selection qualifies no sdist.
PROSE_PATHS = frozenset({
    "docs/README.md",
    "docs/README.zh.md",
    "docs/architecture/overview.md",
    "docs/guides/engineering/testing_and_ci.md",
    "docs/reference/architecture/composition_migration.md",
    "docs/reference/architecture/composition_migration.zh.md",
})
MANUAL_SCOPES = {"all", "windows-qualification", "kernel-and-configured-tests", "linux-release"}


class CandidateError(ValueError):
    """The candidate or evidence cannot be established reliably."""


def git(repo: Path, *args: str) -> bytes:
    return subprocess.run(
        ["git", "-C", str(repo), *args], check=True, capture_output=True,
    ).stdout


def selected_jobs(scope: str) -> list[str]:
    if scope == "prose":
        return ["prose"]
    if scope not in MANUAL_SCOPES:
        raise CandidateError(f"unknown validation scope: {scope!r}")
    linux_jobs = ["build-and-test", "linux-native-release", "linux-wheel-release"]
    if scope == "linux-release":
        return linux_jobs + ["source-archive", "source-preflight"]
    # Source integrity is a prerequisite even for affected manual native scopes.
    jobs = ["source-archive", "source-preflight"]
    if scope != "windows-qualification":
        jobs += ["native-kernel", *linux_jobs]
    if scope != "kernel-and-configured-tests":
        jobs += ["windows-native-qualification", "windows-wheel-qualification", "windows-qualification"]
    if scope == "all":
        jobs.append("fast")
    return sorted(jobs)


def candidate_identity(repo: Path, event_name: str, event: dict, expected_sha: str) -> dict:
    commit = git(repo, "rev-parse", "HEAD").decode().strip()
    tree = git(repo, "rev-parse", "HEAD^{tree}").decode().strip()
    if not re.fullmatch(r"[0-9a-f]{40}", expected_sha) or commit != expected_sha:
        raise CandidateError("checkout does not match the event candidate SHA")
    identity = {"event": event_name, "commit": commit, "tree": tree, "kernel_exact_fetch": True}
    if event_name == "pull_request":
        pr = event["pull_request"]
        if pr["draft"]:
            raise CandidateError("draft PR cannot establish merge eligibility")
        base, head = pr["base"]["sha"], pr["head"]["sha"]
        if not all(re.fullmatch(r"[0-9a-f]{40}", sha) for sha in (base, head)):
            raise CandidateError("missing exact PR base/head identity")
        # Read actual commit headers, including when a downstream checkout is shallow.
        raw_headers = git(repo, "cat-file", "commit", commit).split(b"\n\n", 1)[0].splitlines()
        parents = [line[7:].decode() for line in raw_headers if line.startswith(b"parent ")]
        if parents != [base, head]:
            raise CandidateError("tested merge commit has different PR base/head parents")
        base_ref = "refs/heads/" + pr["base"]["ref"]
        git(repo, "check-ref-format", base_ref)
        number = event["number"]
        if type(number) is not int or number <= 0:
            raise CandidateError("invalid pull request number")
        repository = event["repository"]["full_name"]
        if (not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repository)
                or any(part in {".", ".."} for part in repository.split("/"))
                or pr["base"]["repo"]["full_name"].casefold() != repository.casefold()):
            raise CandidateError("invalid PR repository identity")
        identity.update(base=base, head=head, base_ref=base_ref, number=number, repository=repository)
    elif event_name == "push":
        # Compare the actual net integrated tree, not a PR result or the event's
        # bounded commit/file lists. An absent comparison permits only full work.
        before, after, ref = event.get("before"), event.get("after"), event.get("ref")
        valid_before = isinstance(before, str) and re.fullmatch(r"[0-9a-f]{40}", before) and before != "0" * 40
        if isinstance(after, str) and re.fullmatch(r"[0-9a-f]{40}", after) and after != commit:
            raise CandidateError("push after SHA differs from tested commit")
        normal_push = (after == commit and ref in {"refs/heads/main", "refs/heads/master"}
                       and all(event.get(flag) is False for flag in ("forced", "created", "deleted"))) if isinstance(ref, str) else False
        identity.update(base=before if valid_before else None,
                        ref=ref if isinstance(ref, str) and ref in {"refs/heads/main", "refs/heads/master"} else None,
                        normal_push=normal_push)
    elif event_name == "workflow_dispatch":
        inputs = event.get("inputs", {})
        scope = inputs.get("scope", "all")
        if scope not in MANUAL_SCOPES:
            raise CandidateError(f"unknown manual scope: {scope!r}")
        kernel_fetch = inputs.get("kernel_exact_fetch", True)
        if type(kernel_fetch) is not bool and kernel_fetch not in ("true", "false"):
            raise CandidateError("invalid exact kernel dependency acquisition input")
        kernel_fetch = kernel_fetch is True or kernel_fetch == "true"
        # Focused scopes without Fast or Kernel keep their existing build path.
        kernel_fetch = kernel_fetch and scope in {"all", "kernel-and-configured-tests"}
        cache = inputs.get("compiler_cache", False)
        if type(cache) is not bool and cache not in ("true", "false"):
            raise CandidateError("invalid compiler cache input")
        cache = cache is True or cache == "true"
        if cache and scope != "linux-release":
            raise CandidateError("compiler cache experiment requires the explicit linux-release scope")
        wheel_cache = inputs.get("wheel_compiler_cache", False)
        if type(wheel_cache) is not bool and wheel_cache not in ("true", "false"):
            raise CandidateError("invalid wheel compiler cache input")
        wheel_cache = wheel_cache is True or wheel_cache == "true"
        if wheel_cache and scope != "linux-release":
            raise CandidateError("wheel compiler cache experiment requires the explicit linux-release scope")
        parallelism = inputs.get("windows_build_parallelism", "2")
        if type(parallelism) is not str or parallelism not in {"2", "3", "4"}:
            raise CandidateError("invalid Windows build parallelism input")
        generator = inputs.get("windows_build_generator", "visual-studio")
        if generator not in ("visual-studio", "ninja"):
            raise CandidateError("invalid Windows build generator input")
        windows_cache = inputs.get("windows_compiler_cache", False)
        if type(windows_cache) is not bool and windows_cache not in ("true", "false"):
            raise CandidateError("invalid Windows compiler cache input")
        windows_cache = windows_cache is True or windows_cache == "true"
        vs_cache = {}
        for profile in ("native", "wheel"):
            key = f"windows_vs_{profile}_compiler_cache"
            value = inputs.get(key, False)
            if type(value) is not bool and value not in ("true", "false"):
                raise CandidateError(f"invalid Visual Studio {profile} compiler cache input")
            vs_cache[key] = value is True or value == "true"
        if (parallelism != "2" or generator != "visual-studio" or windows_cache
                or any(vs_cache.values())) and scope != "windows-qualification":
            raise CandidateError("Windows build experiment requires the explicit windows-qualification scope")
        if windows_cache and generator != "ninja":
            raise CandidateError("Windows compiler cache experiment requires Ninja")
        if any(vs_cache.values()) and (generator != "visual-studio" or windows_cache):
            raise CandidateError("Visual Studio cache experiment requires Visual Studio, not Ninja")
        identity.update(manual_scope=scope, compiler_cache=cache, wheel_compiler_cache=wheel_cache,
                        kernel_exact_fetch=kernel_fetch,
                        windows_build_parallelism=parallelism, windows_build_generator=generator,
                        windows_compiler_cache=windows_cache, **vs_cache)
    elif event_name != "schedule":
        raise CandidateError(f"unsupported event: {event_name!r}")
    return identity


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        # The short-lived workflow token belongs only to the exact GitHub API.
        return None


def read_current_pr_metadata(identity: dict) -> dict:
    """Read the live PR target using the job's scoped, ephemeral read token."""
    repo_name = identity["repository"]
    if repo_name.casefold() != os.environ.get("GITHUB_REPOSITORY", "").casefold():
        raise CandidateError("PR event repository does not match the workflow repository")
    token = os.environ.get("CI_PR_TOKEN")
    if not token:
        raise CandidateError("live PR metadata credential unavailable")
    url = f"https://api.github.com/repos/{repo_name}/pulls/{identity['number']}"
    request = Request(url, headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
                                   "User-Agent": "echelon-forge-ci-identity"})
    try:
        with build_opener(_NoRedirect).open(request, timeout=15) as response:
            metadata = json.load(response)
    except (URLError, OSError, ValueError):
        # Never expose authentication headers, response bodies or redirected paths.
        raise CandidateError("live PR metadata unavailable") from None
    if not isinstance(metadata, dict):
        raise CandidateError("live PR metadata invalid")
    return metadata


def require_current_pr(repo: Path, identity: dict) -> None:
    """Reject stale/retargeted/closed/draft PRs, even if old refs still match."""
    if identity["event"] != "pull_request":
        return
    try:
        current_pr = read_current_pr_metadata(identity)
        if (current_pr["number"] != identity["number"] or current_pr["state"] != "open"
                or current_pr["draft"] is not False
                or current_pr["base"]["repo"]["full_name"].casefold() != identity["repository"].casefold()
                or "refs/heads/" + current_pr["base"]["ref"] != identity["base_ref"]
                or current_pr["base"]["sha"] != identity["base"]
                or current_pr["head"]["sha"] != identity["head"]):
            raise CandidateError("live PR target or candidate has changed; validate the current merge candidate")
    except (KeyError, AttributeError, TypeError):
        raise CandidateError("live PR metadata incomplete") from None
    base_ref = identity["base_ref"]
    head_ref = f"refs/pull/{identity['number']}/head"
    merge_ref = f"refs/pull/{identity['number']}/merge"
    refs = git(repo, "ls-remote", "--exit-code", "--refs", "origin", base_ref, head_ref, merge_ref)
    current = dict(line.decode().split("\t")[::-1] for line in refs.splitlines())
    if current != {base_ref: identity["base"], head_ref: identity["head"], merge_ref: identity["commit"]}:
        raise CandidateError("PR base, head or merge ref has advanced; validate the current merge candidate")


def changed_entries(repo: Path, before: str, after: str) -> list[tuple[str, ...]]:
    # No rename detection: both old and new paths must be considered. A move
    # becomes a deletion/addition, neither of which qualifies for this first slice.
    raw = git(repo, "diff", "--raw", "-z", "--no-abbrev", "--no-renames", "--no-ext-diff",
              "--no-textconv", "--ignore-submodules=none", before, after, "--")
    if not raw:
        return []
    parts = raw.decode().split("\0")
    if parts.pop() != "" or len(parts) % 2:
        raise CandidateError("incomplete Git diff record")
    entries = []
    for metadata, path in zip(parts[::2], parts[1::2]):
        fields = metadata.removeprefix(":").split()
        if not metadata.startswith(":") or len(fields) != 5:
            raise CandidateError("unexpected Git diff record")
        entries.append((*fields, path))
    return entries


def audited_prose_paths(repo: Path, *comparisons: list[tuple[str, ...]]) -> tuple[list[str], str]:
    """Require positive, nonempty, audited in-place text edits in each comparison."""
    if not comparisons or any(not entries for entries in comparisons):
        return [], "empty change comparison"
    paths = set()
    for entries in comparisons:
        for old_mode, new_mode, old_blob, new_blob, status, path in entries:
            if (old_mode, new_mode, status) != ("100644", "100644", "M"):
                return [], "change is not an in-place regular-file edit"
            if path not in PROSE_PATHS:
                return [], "change outside the audited human-facing documentation footprint"
            old = git(repo, "cat-file", "blob", old_blob)
            new = git(repo, "cat-file", "blob", new_blob)
            if any("\0" in blob.decode("utf-8") for blob in (old, new)):
                return [], "non-text input in documentation footprint"
            paths.add(path)
    return sorted(paths), "only audited in-place human-facing documentation edits"


def prose_paths(repo: Path, identity: dict) -> tuple[list[str], str]:
    """Positive narrow proof from the exact candidate's real Git comparisons."""
    try:
        if identity["event"] == "push":
            base, commit = identity.get("base"), identity["commit"]
            if not identity["normal_push"] or not base:
                return [], "push is not a positively identified ordinary main update"
            if git(repo, "rev-parse", "--is-shallow-repository").strip() != b"false":
                return [], "push comparison requires complete history"
            # A valid non-forced update must descend from the exact prior commit.
            if git(repo, "rev-parse", "--verify", f"{base}^{{commit}}").decode().strip() != base:
                return [], "push base is not an exact commit"
            git(repo, "merge-base", "--is-ancestor", base, commit)
            return audited_prose_paths(repo, changed_entries(repo, base, commit))
        bases = git(repo, "merge-base", "--all", identity["base"], identity["head"]).decode().splitlines()
        if len(bases) != 1:
            return [], "no unique PR comparison base"
        proposed = changed_entries(repo, bases[0], identity["head"])
        integrated = changed_entries(repo, identity["base"], identity["commit"])
        return audited_prose_paths(repo, proposed, integrated)
    except (subprocess.CalledProcessError, UnicodeError, CandidateError):
        return [], "comparison unavailable or ambiguous; retain full smoke"


def make_plan(repo: Path, event_name: str, event: dict, expected_sha: str) -> dict:
    identity = candidate_identity(repo, event_name, event, expected_sha)
    paths = []
    scope = "all"
    reason = "scheduled full smoke"
    if event_name in {"pull_request", "push"}:
        paths, reason = prose_paths(repo, identity)
        if paths:
            scope = "prose"
    elif event_name == "workflow_dispatch":
        scope = identity["manual_scope"]
        reason = ("explicit Linux release compiler cache experiment" if identity["compiler_cache"] or identity["wheel_compiler_cache"]
                  else "explicit Windows MSVC/Ninja experiment (not Visual Studio qualification)"
                  if identity["windows_build_generator"] == "ninja"
                  else "explicit Windows Visual Studio compiler-cache experiment"
                  if identity["windows_vs_native_compiler_cache"] or identity["windows_vs_wheel_compiler_cache"]
                  else "explicit manual scope")
    return {
        "candidate": identity, "scope": scope, "reason": reason,
        "selected": selected_jobs(scope), "prose_paths": paths,
    }


FENCE = re.compile(r"^\s{0,3}(`{3,}|~{3,})(.*)$")
INLINE_LINK = re.compile(r"\]\(\s*(?:<([^>\n]+)>|([^\s()]+))(?:\s+[^)]*)?\s*\)")
REFERENCE_LINK = re.compile(r"^\s{0,3}\[[^\]\n]+\]:\s*(?:<([^>\n]+)>|([^\s]+))")


def markdown_targets(text: str) -> tuple[list[str], bool]:
    """Bounded inline/reference path check; not a general Markdown renderer."""
    fence = None
    targets = []
    for line in text.splitlines():
        match = FENCE.match(line)
        if fence:
            if match and match[1][0] == fence[0] and len(match[1]) >= len(fence) and not match[2].strip():
                fence = None
            continue
        if match:
            fence = match[1]
            continue
        for pattern in (INLINE_LINK, REFERENCE_LINK):
            targets.extend(m[1] or m[2] for m in pattern.finditer(line))
    return targets, fence is None


def check_prose(repo: Path, plan: dict) -> list[str]:
    if plan["scope"] != "prose" or not plan["prose_paths"]:
        raise CandidateError("no selected prose verification scope")
    commit = plan["candidate"]["commit"]
    base = plan["candidate"]["base"]
    # Existing owner review still checks contract meaning and instructions.
    errors = []
    tree_paths = set(git(repo, "ls-tree", "-r", "-t", "--name-only", "-z", commit).decode().split("\0"))
    for path in plan["prose_paths"]:
        if path not in PROSE_PATHS:
            raise CandidateError("prose verification received an unaudited path")
        result = subprocess.run(["git", "-C", str(repo), "diff", "--check", base, commit, "--", path],
                                capture_output=True, text=True)
        if result.returncode:
            errors.append(f"{path}: git diff --check failed: {result.stdout.strip()}")
        blob = git(repo, "show", f"{commit}:{path}")
        targets, balanced = markdown_targets(blob.decode("utf-8"))
        if not balanced:
            errors.append(f"{path}: unclosed fenced code block")
        for target in targets:
            parsed = urlsplit(target)
            if parsed.scheme or parsed.netloc or not parsed.path:
                continue  # external URLs and fragment-only links are not resolved here
            raw = unquote(parsed.path)
            resolved = posixpath.normpath(posixpath.join(posixpath.dirname(path), raw))
            if raw.startswith("/") or resolved.startswith("../") or resolved not in tree_paths:
                errors.append(f"{path}: missing repository link target {target!r}")
    return errors


def check_results(plan: dict, needs: dict) -> list[str]:
    """Require exact selected results; no omitted, skipped, or cancelled pass."""
    selected = set(selected_jobs(plan["scope"]))
    if plan["selected"] != sorted(selected):
        raise CandidateError("invalid selected job plan")
    expected = set(selected_jobs("all")) | {"prose", "impact"}
    errors = []
    if set(needs) != expected:
        errors.append("result set does not exactly match smoke dependencies")
    for job in sorted(expected):
        expected_result = "success" if job in selected or job == "impact" else "skipped"
        result = needs.get(job, {}).get("result")
        if result != expected_result:
            errors.append(f"{job}: expected {expected_result}, got {result!r}")
    return errors



def check_kernel_rows(plan: dict, directory: Path) -> list[str]:
    """The aggregate needs-result is supplemented by every required matrix row."""
    if "native-kernel" not in plan["selected"]:
        return []
    expected = [plan["candidate"]["commit"], plan["candidate"]["tree"]]
    errors = []
    for os_name in ("ubuntu-latest", "windows-latest"):
        for json_mode in ("OFF", "ON"):
            row = directory / f"kernel-verification-{os_name}-json-{json_mode}" / "completed.txt"
            try:
                actual = row.read_text(encoding="utf-8-sig").splitlines()
            except (OSError, UnicodeError):
                actual = []
            label = f"kernel {os_name} / JSON {json_mode}"
            if actual != expected:
                errors.append(f"{label}: missing or mismatched completion receipt")
                continue
            # Bind the actual generated configuration to the selected acquisition
            # mode, in addition to the existing exact-candidate completion receipt.
            try:
                evidence = json.loads((row.parent / "kernel-build-evidence.json").read_text(encoding="utf-8"))
                builds = evidence["builds"]
                consumer = ("composition-json-path-consumer" if json_mode == "ON"
                            else "composition-contract-consumer")
                expected_builds = {"kernel-core", "kernel-tests", "kernel-consumer-build", consumer}
                mode = "ON" if plan["candidate"]["kernel_exact_fetch"] else "OFF"
                valid = (evidence["checkout"] == dict(zip(("commit", "tree"), expected))
                         and evidence["prior_step_status"] == "success"
                         and set(builds) == expected_builds
                         and all(build["configure"]["EF_KERNEL_SHALLOW_FETCH"] == mode
                                 for build in builds.values()))
            except (OSError, ValueError, KeyError, TypeError, AttributeError):
                valid = False
            if not valid:
                errors.append(f"{label}: missing or mismatched generated acquisition-mode evidence")
    return errors

def summary(lines: list[str]) -> None:
    text = "\n".join(lines) + "\n"
    print(text, end="")
    if path := os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(path, "a", encoding="utf-8") as stream:
            stream.write(text)


def verify_plan_candidate(repo: Path, plan: dict, event_name: str, event: dict, sha: str) -> None:
    actual = candidate_identity(repo, event_name, event, sha)
    if plan["candidate"] != actual:
        raise CandidateError("plan identity does not match this checkout/event")
    if event_name == "workflow_dispatch" and plan["scope"] != actual["manual_scope"]:
        raise CandidateError("plan scope does not match this manual request")


def main() -> int:
    mode, = sys.argv[1:]
    repo = Path.cwd()
    event_name = os.environ["GITHUB_EVENT_NAME"]
    event = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text(encoding="utf-8"))
    sha = os.environ["GITHUB_SHA"]
    if mode in {"plan", "coverage-plan"}:
        if mode == "coverage-plan" and event_name != "push":
            raise CandidateError("coverage impact selection is for ordinary pushes only")
        plan = make_plan(repo, event_name, event, sha)
        require_current_pr(repo, plan["candidate"])
        summary(["### Smoke selection", f"`{json.dumps(plan, sort_keys=True)}`"])
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as stream:
            stream.write(f"plan={json.dumps(plan)}\n")
            if mode == "coverage-plan":
                required = plan["scope"] != "prose"
                stream.write(f"coverage_required={str(required).lower()}\n")
                summary(["Coverage baseline: selected (full)" if required
                         else "Coverage baseline: not selected / not evaluated (audited prose-only push)"])
        return 0
    if mode == "prose":
        plan = json.loads(os.environ["SMOKE_PLAN"])
        verify_plan_candidate(repo, plan, event_name, event, sha)
        errors = check_prose(repo, plan)
        summary(["### Focused documentation check", *[f"- `{path}`" for path in plan["prose_paths"]],
                 "Repository-local path links, UTF-8, fences and diff whitespace; non-local links and anchors are not evaluated.",
                 "Embedded instructions/contract meaning require owner review. No build, package or runtime validation performed.",
                 *(errors or ["Focused checks passed."])])
        return int(bool(errors))
    if mode == "gate":
        needs = json.loads(os.environ["SMOKE_RESULTS"])
        if needs.get("impact", {}).get("result") != "success":
            summary(["### Smoke result — no trustworthy selection", *[f"- `{job}`: `{entry['result']}`"
                      for job, entry in sorted(needs.items())]])
            return 1
        plan = json.loads(needs["impact"]["outputs"]["plan"])
        verify_plan_candidate(repo, plan, event_name, event, sha)
        require_current_pr(repo, plan["candidate"])
        errors = check_results(plan, needs)
        kernel_errors = check_kernel_rows(plan, Path(os.environ["KERNEL_ROW_EVIDENCE"]))
        errors.extend(kernel_errors)
        selected = set(plan["selected"]) | {"impact"}
        kernel_summary = []
        if "native-kernel" in selected:
            kernel_summary.append(f"- Kernel exact-candidate completion receipts: {4 - len(kernel_errors)}/4")
        summary(["### Smoke result", f"Candidate: `{json.dumps(plan['candidate'], sort_keys=True)}`",
                 f"Scope: **{plan['scope']}** — {plan['reason']}",
                 *[f"- `{job}`: {'selected' if job in selected else 'not selected / not evaluated'}; result `{value['result']}`"
                   for job, value in sorted(needs.items())],
                 *kernel_summary,
                 "Coverage and CUDA have independent workflow scopes; this result does not qualify their unexecuted work.",
                 *(errors or ["All selected smoke jobs succeeded; unselected scope is not qualified."])])
        return int(bool(errors))
    raise CandidateError(f"unknown mode: {mode!r}")


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (CandidateError, subprocess.CalledProcessError, KeyError, ValueError, OSError) as exc:
        summary([f"Cannot establish smoke validation: {exc}"])
        raise SystemExit(1) from exc
