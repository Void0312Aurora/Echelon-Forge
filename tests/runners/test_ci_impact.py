"""Smoke selection and result checks, run against a small real Git repository."""

import json
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from tools.runners.ci_impact import SCOPES, check_results, make_plan, outdated, selected_jobs


REPO_ROOT = Path(__file__).resolve().parents[2]
PAGE = "docs/README.md"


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
        self.base = self.commit({PAGE: "# Navigation\n\n[code](../code.py)\n", "docs/named.md": "text\n",
                                 "code.py": "page = 'docs/named.md'\n"})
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

    def pull_request(self, base_ref="main", integrated_base=None, number=7):
        """Publish the branches, check out the merge commit and return the event."""
        base = self.git("rev-parse", base_ref)
        head = self.git("rev-parse", "topic")
        self.git("push", "-q", "-f", "origin", base_ref, f"topic:refs/pull/{number}/head")
        self.git("checkout", "-q", "--detach", integrated_base or base_ref)
        self.git("merge", "-q", "--no-ff", "-m", "merge", "topic")
        self.git("push", "-q", "-f", "origin", f"HEAD:refs/pull/{number}/merge")
        return {"number": number, "pull_request": {"base": {"ref": base_ref, "sha": base},
                                                   "head": {"sha": head}}}

    def stacked_pull_request(self, files, depth=2):
        """Build upstream PRs and their synthetic merges, then a downstream PR."""
        self.git("checkout", "-q", "main")
        self.commit({"main.py": "value = 1\n"})
        self.git("checkout", "-q", "topic")
        base_ref, integrated_base = "main", "main"
        for number in range(7 - depth, 7):
            self.commit({f"upstream{number}.py": "value = 2\n"})
            branch = f"upstream-{number}"
            self.git("branch", branch, "topic")
            self.pull_request(base_ref, integrated_base, number)
            base_ref, integrated_base = branch, self.git("rev-parse", "HEAD")
            self.git("checkout", "-q", "topic")
        self.commit(files)
        return self.pull_request(base_ref, integrated_base)

    def scope(self):
        return make_plan(self.repo, "pull_request", self.pull_request())["scope"]

    def scope_after(self, name, change):
        self.git("checkout", "-q", "-f", "-B", "topic", self.base)
        change()
        self.git("add", "-A")
        self.git("commit", "-q", "--allow-empty", "-m", name)
        return self.scope()

    def test_changing_only_documents_selects_the_source_checks(self):
        cases = {
            "edited": lambda: self.commit({PAGE: "# Edited\n"}),
            "added": lambda: self.commit({"docs/new/page.md": "text\n"}),
            "deleted": lambda: (self.repo / PAGE).unlink(),
            "moved": lambda: (self.repo / PAGE).rename(self.repo / "docs/moved.md"),
            "top level": lambda: self.commit({"CHANGELOG.md": "text\n"}),
        }
        for name, change in cases.items():
            with self.subTest(name):
                self.assertEqual(self.scope_after(name, change), "documents")
        self.assertEqual(selected_jobs("documents"), ["source-preflight"])

    def test_main_moving_ahead_does_not_widen_the_scope(self):
        self.commit({PAGE: "# Edited\n"})
        self.git("checkout", "-q", "main")
        self.commit({"code.py": "value = 2\n"})
        self.assertEqual(self.scope(), "documents")

    def test_any_other_change_runs_everything(self):
        cases = {
            "nothing": lambda: None,
            "code beside the page": lambda: self.commit({PAGE: "# Edited\n", "code.py": "value = 2\n"}),
            "data in docs": lambda: self.commit({"docs/data.json": "{}\n"}),
            "a page of a package": lambda: self.commit({"src/README.md": "text\n"}),
            "a deleted page that code names": lambda: (self.repo / "docs/named.md").unlink(),
            "an executable page": lambda: (self.repo / PAGE).chmod(0o755),
            "a page replaced by a link": lambda: ((self.repo / PAGE).unlink(),
                                                  (self.repo / PAGE).symlink_to("named.md")),
        }
        for name, change in cases.items():
            with self.subTest(name):
                self.assertEqual(self.scope_after(name, change), "all")

    def test_push_compares_every_commit_since_the_previous_push(self):
        first = self.commit({"code.py": "value = 2\n"})
        self.commit({PAGE: "# Edited\n"})
        self.assertEqual(make_plan(self.repo, "push", {"before": self.base})["scope"], "all")
        self.assertEqual(make_plan(self.repo, "push", {"before": first})["scope"], "documents")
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

    def test_stacked_document_scope_uses_the_integrated_parent(self):
        event = self.stacked_pull_request({PAGE: "# Edited\n"})
        base = event["pull_request"]["base"]["sha"]
        self.assertNotEqual(self.git("rev-parse", "HEAD^1"), base)
        self.assertEqual(self.git("rev-parse", "HEAD^1^2"), base)
        self.assertEqual(make_plan(self.repo, "pull_request", event)["scope"], "documents")
        self.assertEqual(outdated(self.repo, event), [])

    def test_stacked_run_rejects_branch_tip_changes(self):
        event = self.stacked_pull_request({"topic.py": "value = 3\n"})
        self.assertEqual(outdated(self.repo, event), [])
        base = event["pull_request"]["base"]["ref"]
        self.git("push", "-q", "-f", "origin", f"topic:refs/heads/{base}")
        self.assertIn(f"refs/heads/{base} moved", outdated(self.repo, event)[0])
        self.git("push", "-q", "-f", "origin", base, f"{base}:refs/pull/7/head")
        self.assertIn("refs/pull/7/head moved", outdated(self.repo, event)[0])

    def test_stacked_run_rejects_a_replaced_or_missing_merge_ref(self):
        event = self.stacked_pull_request({"topic.py": "value = 3\n"})
        candidate = self.git("rev-parse", "HEAD")
        regenerated = self.git("commit-tree", "HEAD^{tree}", "-p", "HEAD^1", "-p", "HEAD^2",
                               "-m", "regenerated candidate")
        self.assertNotEqual(candidate, regenerated)
        self.git("push", "-q", "-f", "origin", f"{regenerated}:refs/pull/7/merge")
        self.assertIn("refs/pull/7/merge moved", outdated(self.repo, event)[0])
        self.git("push", "-q", "origin", ":refs/pull/7/merge")
        self.assertIn("refs/pull/7/merge moved", outdated(self.repo, event)[0])

    def test_matching_remote_refs_are_not_enough_if_candidate_has_wrong_parents(self):
        event = self.stacked_pull_request({"topic.py": "value = 3\n"})
        pull = event["pull_request"]
        for role, ref in (("base", f"refs/heads/{pull['base']['ref']}"), ("head", "refs/pull/7/head")):
            with self.subTest(role=role):
                original = pull[role]["sha"]
                pull[role]["sha"] = self.git("rev-parse", "main")
                self.git("push", "-q", "-f", "origin", f"main:{ref}")
                self.assertIn(f"event {role}", outdated(self.repo, event)[0])
                self.git("push", "-q", "-f", "origin", f"{original}:{ref}")
                pull[role]["sha"] = original
        self.assertEqual(outdated(self.repo, event), [])

    def test_stacked_run_can_check_parents_in_validation_shallow_checkout(self):
        event = self.stacked_pull_request({"topic.py": "value = 3\n"})
        checkout = self.repo.parent / "shallow"
        subprocess.run(["git", "init", "-q", str(checkout)], check=True)
        for args in (("remote", "add", "origin", self.origin.as_uri()),
                     ("fetch", "-q", "--depth=2", "origin", "refs/pull/7/merge"),
                     ("checkout", "-q", "--detach", "FETCH_HEAD")):
            subprocess.run(["git", "-C", str(checkout), *args], check=True)
        self.assertTrue((checkout / ".git/shallow").is_file())
        self.assertEqual(outdated(checkout, event), [])

    def test_command_line_from_plan_to_gate(self):
        self.commit({"code.py": "value = 2\n"})
        self.assert_plan_to_gate(self.pull_request())

    def test_command_line_from_stacked_plan_to_gate(self):
        self.assert_plan_to_gate(self.stacked_pull_request({"topic.py": "value = 3\n"}))

    def assert_plan_to_gate(self, event):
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
        needs |= {"impact": {"result": "success", "outputs": {"plan": output["plan"]}}}
        self.assertEqual(run("gate", SMOKE_RESULTS=json.dumps(needs)), 0)
        report = files["summary"].read_text(encoding="utf-8")
        self.assertIn(f"- tested commit: {self.git('rev-parse', 'HEAD').strip()}\n", report)
        self.assertIn("- fast: success\n- impact: success\n", report)
        documents = {**needs, **{job: {"result": "skipped"} for job in SCOPES["all"] - SCOPES["documents"]},
                     "impact": {"result": "success", "outputs": {"plan": json.dumps(
                         {"scope": "documents", "selected": selected_jobs("documents")})}}}
        self.assertEqual(run("gate", SMOKE_RESULTS=json.dumps(documents)), 0)
        self.assertIn("- fast: not selected, so not checked\n", files["summary"].read_text(encoding="utf-8"))
        self.git("push", "-q", "-f", "origin", "HEAD^1:refs/pull/7/merge")
        self.assertEqual(run("plan"), 1)
        self.assertEqual(run("gate", SMOKE_RESULTS=json.dumps(needs)), 1)
        self.git("push", "-q", "-f", "origin", "HEAD:refs/pull/7/merge")
        needs["fast"]["result"] = "failure"
        self.assertEqual(run("gate", SMOKE_RESULTS=json.dumps(needs)), 1)
        needs["impact"] = {"result": "failure", "outputs": {}}
        self.assertEqual(run("gate", SMOKE_RESULTS=json.dumps(needs)), 1)


class ResultsTest(unittest.TestCase):
    def test_only_a_complete_pass_is_accepted(self):
        for scope in SCOPES:
            selected = selected_jobs(scope)
            needs = {job: {"result": "success" if job in selected else "skipped"} for job in SCOPES["all"]}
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
        self.assertEqual(jobs, SCOPES["all"] | {"impact", "validation"})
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
