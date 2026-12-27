"""Smoke selection and result checks, run against a small real Git repository."""

import json
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from tools.runners.ci_impact import SCOPES, check_prose, check_results, make_plan, outdated, selected_jobs


REPO_ROOT = Path(__file__).resolve().parents[2]
PROSE = "docs/README.md"


class RepositoryTest(unittest.TestCase):
    """main has one commit; tests commit on topic and merge it the way GitHub does."""

    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.repo = Path(temp.name) / "work"
        self.origin = Path(temp.name) / "origin.git"
        subprocess.run(["git", "init", "-q", "--bare", str(self.origin)], check=True)
        subprocess.run(["git", "init", "-q", "-b", "main", str(self.repo)], check=True)
        for key, value in (("user.name", "fixture"), ("user.email", "fixture@example.invalid"),
                           ("commit.gpgsign", "false"), ("core.fileMode", "true")):
            self.git("config", key, value)
        self.git("remote", "add", "origin", str(self.origin))
        self.base = self.commit({PROSE: "# Navigation\n\n[code](../code.py)\n", "docs/other.md": "text\n",
                                 "code.py": "value = 1\n"})
        self.git("checkout", "-q", "-b", "topic")

    def git(self, *args):
        return subprocess.run(["git", "-C", str(self.repo), *args], check=True, capture_output=True,
                              text=True).stdout.strip()

    def commit(self, files):
        for path, text in files.items():
            (self.repo / path).parent.mkdir(parents=True, exist_ok=True)
            (self.repo / path).write_text(text, encoding="utf-8")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "change")
        return self.git("rev-parse", "HEAD")

    def pull_request(self):
        """Publish the branches, check out the merge commit and return the event."""
        head = self.git("rev-parse", "topic")
        self.git("push", "-q", "-f", "origin", "main", "topic:refs/pull/7/head")
        self.git("checkout", "-q", "--detach", "main")
        self.git("merge", "-q", "--no-ff", "-m", "merge", "topic")
        return {"number": 7, "pull_request": {"base": {"ref": "main"}, "head": {"sha": head}}}

    def scope(self):
        return make_plan(self.repo, "pull_request", self.pull_request())["scope"]

    def test_editing_a_listed_page_selects_only_the_link_check(self):
        self.commit({PROSE: "# Navigation\n\n[code](../code.py) and more\n"})
        plan = make_plan(self.repo, "pull_request", self.pull_request())
        self.assertEqual((plan["scope"], plan["selected"], plan["prose_paths"]), ("prose", ["prose"], [PROSE]))
        self.assertEqual(check_prose(self.repo, plan), [])

    def test_main_moving_ahead_does_not_widen_the_scope(self):
        self.commit({PROSE: "# Edited\n"})
        self.git("checkout", "-q", "main")
        self.commit({"code.py": "value = 2\n"})
        self.assertEqual(self.scope(), "prose")

    def test_any_other_change_runs_everything(self):
        cases = {
            "code beside the page": lambda: self.commit({PROSE: "# Edited\n", "code.py": "value = 2\n"}),
            "a page that is not listed": lambda: self.commit({"docs/other.md": "edited\n"}),
            "a deleted page": lambda: (self.repo / PROSE).unlink(),
            "a moved page": lambda: (self.repo / PROSE).rename(self.repo / "docs/moved.md"),
            "an executable page": lambda: (self.repo / PROSE).chmod(0o755),
            "a page replaced by a link": lambda: ((self.repo / PROSE).unlink(),
                                                  (self.repo / PROSE).symlink_to("other.md")),
        }
        for name, change in cases.items():
            with self.subTest(name):
                self.git("checkout", "-q", "-f", "-B", "topic", self.base)
                change()
                self.git("add", "-A")
                self.git("commit", "-q", "--allow-empty", "-m", name)
                self.assertEqual(self.scope(), "all")

    def test_push_compares_every_commit_since_the_previous_push(self):
        first = self.commit({"code.py": "value = 2\n"})
        self.commit({PROSE: "# Edited\n"})
        self.assertEqual(make_plan(self.repo, "push", {"before": self.base})["scope"], "all")
        self.assertEqual(make_plan(self.repo, "push", {"before": first})["scope"], "prose")
        for unknown in ("0" * 40, "1" * 40):
            self.assertEqual(make_plan(self.repo, "push", {"before": unknown})["scope"], "all")

    def test_scheduled_and_manual_runs(self):
        self.assertEqual(make_plan(self.repo, "schedule", {})["scope"], "all")
        for scope in SCOPES:
            plan = make_plan(self.repo, "workflow_dispatch", {"inputs": {"scope": scope}})
            self.assertEqual(plan["selected"], selected_jobs(scope))

    def test_run_is_outdated_once_main_or_the_pull_request_moves(self):
        self.commit({"code.py": "value = 2\n"})
        event = self.pull_request()
        self.assertEqual(outdated(self.repo, event), [])
        self.git("push", "-q", "-f", "origin", "topic:main")
        self.assertIn("refs/heads/main moved", outdated(self.repo, event)[0])
        self.git("push", "-q", "-f", "origin", "main", "main:refs/pull/7/head")
        self.assertIn("refs/pull/7/head moved", outdated(self.repo, event)[0])

    def test_broken_links_and_open_code_blocks_fail(self):
        for text, error in (("[gone](missing.md)\n", "broken link"), ("[up](../../outside.md)\n", "broken link"),
                            ("[gone]: missing.md\n", "broken link"), ("```sh\nls\n", "unclosed code block"),
                            ("trailing space \n", "trailing whitespace")):
            with self.subTest(text):
                self.git("checkout", "-q", "-B", "topic", self.base)
                self.commit({PROSE: text})
                plan = make_plan(self.repo, "pull_request", self.pull_request())
                self.assertIn(error, "\n".join(check_prose(self.repo, plan)))
        self.git("checkout", "-q", "-B", "topic", self.base)
        self.commit({PROSE: "```md\n[example](missing.md)\n```\n[web](https://example.invalid/x) [here](#top)\n"})
        plan = make_plan(self.repo, "pull_request", self.pull_request())
        self.assertEqual(check_prose(self.repo, plan), [])

    def test_command_line_from_plan_to_gate(self):
        self.commit({"code.py": "value = 2\n"})
        event = self.pull_request()
        files = {name: self.repo.parent / name for name in ("event", "output", "summary")}
        files["event"].write_text(json.dumps(event), encoding="utf-8")
        env = {**os.environ, "PYTHONPATH": str(REPO_ROOT), "GITHUB_EVENT_NAME": "pull_request",
               "GITHUB_EVENT_PATH": str(files["event"]), "GITHUB_OUTPUT": str(files["output"]),
               "GITHUB_STEP_SUMMARY": str(files["summary"])}

        def run(mode, **extra):
            return subprocess.run([sys.executable, "-B", "-m", "tools.runners.ci_impact", mode], cwd=self.repo,
                                  env={**env, **extra}, capture_output=True, text=True).returncode

        self.assertEqual(run("plan"), 0)
        output = dict(line.split("=", 1) for line in files["output"].read_text(encoding="utf-8").splitlines())
        self.assertEqual(output["coverage_required"], "true")
        needs = {job: {"result": "success"} for job in selected_jobs("all")}
        needs |= {"impact": {"result": "success", "outputs": {"plan": output["plan"]}}, "prose": {"result": "skipped"}}
        self.assertEqual(run("gate", SMOKE_RESULTS=json.dumps(needs)), 0)
        report = files["summary"].read_text(encoding="utf-8")
        self.assertIn(f"- tested commit: {self.git('rev-parse', 'HEAD').strip()}\n", report)
        self.assertIn("- fast: success\n- impact: success\n", report)
        self.assertIn("- prose: not selected, so not checked\n", report)
        needs["fast"]["result"] = "failure"
        self.assertEqual(run("gate", SMOKE_RESULTS=json.dumps(needs)), 1)
        needs["impact"] = {"result": "failure", "outputs": {}}
        self.assertEqual(run("gate", SMOKE_RESULTS=json.dumps(needs)), 1)


class ResultsTest(unittest.TestCase):
    def test_only_a_complete_pass_is_accepted(self):
        for scope in SCOPES:
            selected = selected_jobs(scope)
            needs = {job: {"result": "success" if job in selected else "skipped"}
                     for job in SCOPES["all"] | SCOPES["prose"]}
            needs["impact"] = {"result": "success"}
            self.assertEqual(check_results(selected, needs), [])
            for job in [*selected, "impact"]:
                for result in ("failure", "cancelled", "skipped"):
                    self.assertTrue(check_results(selected, {**needs, job: {"result": result}}), (scope, job, result))
            for job in selected:
                self.assertTrue(check_results(selected, {k: v for k, v in needs.items() if k != job}), (scope, job))


class WorkflowTest(unittest.TestCase):
    def setUp(self):
        self.workflow = (REPO_ROOT / ".github/workflows/ci-smoke.yml").read_text(encoding="utf-8")

    def job(self, name):
        source = self.workflow.split(f"\n  {name}:\n", 1)[1]
        return re.split(r"\n  [a-z][a-z-]*:\n", source, maxsplit=1)[0]

    def needs(self, name):
        return set(self.job(name).split("    needs: [", 1)[1].split("]", 1)[0].split(", "))

    def test_final_check_waits_for_every_job(self):
        jobs = set(re.findall(r"^  ([a-z][a-z-]*):$", self.workflow.split("\njobs:\n", 1)[1], re.MULTILINE))
        self.assertEqual(jobs, SCOPES["all"] | {"prose", "impact", "validation"})
        self.assertEqual(self.needs("validation"), jobs - {"validation"})
        self.assertIn("if: always()", self.job("validation"))
        self.assertIn("tools.runners.ci_impact gate", self.job("validation"))

    def test_builds_wait_for_the_source_preflight(self):
        for name in SCOPES["all"] - {"source-archive", "source-preflight", "build-and-test", "windows-qualification"}:
            self.assertIn("source-preflight", self.needs(name), name)
            self.assertIn("needs.source-preflight.result == 'success'", self.job(name), name)
            self.assertIn(f"'{name}'", self.job(name))


if __name__ == "__main__":
    unittest.main()
