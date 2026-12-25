"""Exercise real Git candidate and selected-result behavior without native setup."""

from contextlib import redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from tools.runners.ci_impact import (
    CandidateError, candidate_identity, check_kernel_rows, check_prose, check_results,
    git, main, make_plan, read_current_pr_metadata, require_current_pr, selected_jobs, verify_plan_candidate,
)


PROSE = "docs/README.md"
STANDARD = "docs/architecture/standards/runtime_composition_baseline.md"
STANDARD_ZH = "docs/architecture/standards/runtime_composition_baseline.zh.md"
# The real standard's apparent history section includes a protected current
# acceptance condition. No section-heading/prose-token rule may exempt it.
STANDARD_TEXT = ("# Accepted standard\n\n## Current Verification And Historical Evidence\nHistorical status.\n"
                 "Changes to this baseline require the relevant owner, current producer-generated\n"
                 "composition evidence, Runtime producer/native vertical conformance, focused native/Python\n"
                 "tests, and documentation/link validation.\n\n## RFC\nRequired contract.\n")
STANDARD_ZH_TEXT = ("# 标准\n\n## 当前验证与历史证据\n历史记录。\n"
                    "修改本基线需要相关 owner、由当前生产者生成的 composition evidence、\n"
                    "Runtime producer/native vertical conformance、聚焦 native/Python test 与 documentation/link validation。\n")
REPOSITORY = "fixture/ci"


class ImpactTest(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.repo = Path(self.temp.name)
        git(self.repo, "init", "-b", "main")
        git(self.repo, "config", "user.email", "fixture@example.invalid")
        git(self.repo, "config", "user.name", "fixture")
        git(self.repo, "config", "core.fileMode", "true")
        self.write(PROSE, "# Navigation\n\n[target](../code.py)\n")
        self.write(STANDARD, STANDARD_TEXT)
        self.write(STANDARD_ZH, STANDARD_ZH_TEXT)
        self.write("docs/frozen/README.md", "Pinned fixture evidence\n")
        self.write("code.py", "value = 1\n")
        self.commit("base")
        self.base = self.sha()
        git(self.repo, "checkout", "-b", "topic")

    def write(self, path, text):
        target = self.repo / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")

    def commit(self, message):
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-m", message)

    def sha(self):
        return git(self.repo, "rev-parse", "HEAD").decode().strip()

    def merge(self, *, advance_base=False, staged=False):
        if staged:
            git(self.repo, "commit", "-m", "change")
        else:
            self.commit("change")
        head = self.sha()
        git(self.repo, "checkout", "-f", "main")
        if advance_base:
            self.write("independent.py", "value = 2\n")
            self.commit("advance base independently")
            self.base = self.sha()
        # Separate branch ref models the live remote base of a PR; main local
        # checks out a synthetic merge commit without changing that remote ref.
        git(self.repo, "update-ref", "refs/heads/base", self.base)
        git(self.repo, "update-ref", "refs/pull/42/head", head)
        git(self.repo, "remote", "add", "origin", str(self.repo))
        git(self.repo, "merge", "--no-ff", "--no-edit", "topic")
        git(self.repo, "update-ref", "refs/pull/42/merge", self.sha())
        return {"number": 42, "repository": {"full_name": REPOSITORY},
                "pull_request": {"number": 42, "state": "open", "draft": False,
                                 "base": {"sha": self.base, "ref": "base", "repo": {"full_name": REPOSITORY}},
                                 "head": {"sha": head}}}

    def plan(self, event):
        return make_plan(self.repo, "pull_request", event, self.sha())

    def test_navigation_update_on_advanced_base(self):
        self.write(PROSE, "# New navigation\n\n[target](../code.py)\n")
        event = self.merge(advance_base=True)
        plan = self.plan(event)
        self.assertEqual(plan["selected"], ["prose"])
        self.assertEqual(plan["prose_paths"], [PROSE])
        self.assertEqual(check_prose(self.repo, plan), [])
        with patch("tools.runners.ci_impact.read_current_pr_metadata", return_value=event["pull_request"]):
            require_current_pr(self.repo, plan["candidate"])
            git(self.repo, "update-ref", "refs/heads/base", self.sha())
            with self.assertRaisesRegex(CandidateError, "advanced"):
                require_current_pr(self.repo, plan["candidate"])

    def test_retargeted_base_fails_even_when_all_original_refs_still_match(self):
        self.write(PROSE, "# Edited navigation\n")
        event = self.merge()
        plan = self.plan(event)
        git(self.repo, "update-ref", "refs/heads/alternate", self.base)
        # Retarget metadata, not old base/head/merge refs (which still match).
        metadata = json.loads(json.dumps(event["pull_request"]))
        metadata["base"]["ref"] = "alternate"
        with patch("tools.runners.ci_impact.read_current_pr_metadata", return_value=metadata):
            with self.assertRaisesRegex(CandidateError, "target or candidate has changed"):
                require_current_pr(self.repo, plan["candidate"])

    def test_stale_merge_ref_fails_even_when_base_and_head_match(self):
        self.write(PROSE, "# Edited navigation\n")
        event = self.merge()
        plan = self.plan(event)
        git(self.repo, "update-ref", "refs/pull/42/merge", self.base)
        with patch("tools.runners.ci_impact.read_current_pr_metadata", return_value=event["pull_request"]):
            with self.assertRaisesRegex(CandidateError, "advanced"):
                require_current_pr(self.repo, plan["candidate"])

    def test_live_pr_metadata_unavailable_or_closed_cannot_pass(self):
        self.write(PROSE, "# Edited navigation\n")
        event = self.merge()
        plan = self.plan(event)
        metadata = event["pull_request"]
        with patch("tools.runners.ci_impact.read_current_pr_metadata", side_effect=CandidateError("unavailable")):
            with self.assertRaisesRegex(CandidateError, "unavailable"):
                require_current_pr(self.repo, plan["candidate"])
        metadata["state"] = "closed"
        with patch("tools.runners.ci_impact.read_current_pr_metadata", return_value=metadata):
            with self.assertRaisesRegex(CandidateError, "target or candidate has changed"):
                require_current_pr(self.repo, plan["candidate"])

    def test_mixed_change_is_full(self):
        self.write(PROSE, "# Edited navigation\n")
        self.write("code.py", "value = 2\n")
        self.assertEqual(self.plan(self.merge())["scope"], "all")

    def test_unknown_markdown_or_pinned_input_is_full(self):
        self.write("docs/frozen/README.md", "Different fixture evidence\n")
        self.assertEqual(self.plan(self.merge())["scope"], "all")

    def test_normative_change_is_full(self):
        self.write(STANDARD, STANDARD_TEXT.replace("Required contract.", "Different contract."))
        self.assertEqual(self.plan(self.merge())["scope"], "all")

    def test_current_acceptance_inside_apparent_historical_section_is_full(self):
        self.write(STANDARD, STANDARD_TEXT.replace("composition evidence, Runtime producer/native vertical conformance, focused native/Python\n"
                                                   "tests, and documentation/link validation.", "documentation/link validation only."))
        self.assertEqual(self.plan(self.merge())["scope"], "all")

    def test_chinese_standard_historical_section_is_full(self):
        self.write(STANDARD_ZH, STANDARD_ZH_TEXT.replace("Runtime producer/native vertical conformance、聚焦 native/Python test 与 documentation/link validation。",
                                                         "仅 documentation/link validation。"))
        self.assertEqual(self.plan(self.merge())["scope"], "all")

    def test_history_only_edit_in_normative_document_is_also_full(self):
        self.write(STANDARD, STANDARD_TEXT.replace("Historical status.", "Updated evidence."))
        self.assertEqual(self.plan(self.merge())["scope"], "all")

    def test_renamed_path_is_full(self):
        (self.repo / PROSE).rename(self.repo / "docs/README.zh.md")
        self.assertEqual(self.plan(self.merge())["scope"], "all")

    def test_added_path_is_full(self):
        self.write("docs/README.zh.md", "# Navigation\n")
        self.assertEqual(self.plan(self.merge())["scope"], "all")

    def test_non_text_document_is_full(self):
        (self.repo / PROSE).write_bytes(b"\xff\x00")
        self.assertEqual(self.plan(self.merge())["scope"], "all")

    def test_deleted_path_is_full(self):
        (self.repo / PROSE).unlink()
        self.assertEqual(self.plan(self.merge())["scope"], "all")

    def test_executable_mode_change_is_full(self):
        git(self.repo, "update-index", "--chmod=+x", PROSE)
        self.assertEqual(self.plan(self.merge(staged=True))["scope"], "all")

    def test_symlink_change_is_full(self):
        # Commit a Git symlink entry without requiring host symlink privileges.
        blob = subprocess.run(["git", "-C", str(self.repo), "hash-object", "-w", "--stdin"],
                              input=b"../code.py", check=True, capture_output=True).stdout.decode().strip()
        git(self.repo, "update-index", "--cacheinfo", f"120000,{blob},{PROSE}")
        self.assertEqual(self.plan(self.merge(staged=True))["scope"], "all")

    def test_gitlink_change_is_full(self):
        git(self.repo, "update-index", "--cacheinfo", f"160000,{self.base},{PROSE}")
        self.assertEqual(self.plan(self.merge(staged=True))["scope"], "all")

    def test_workflow_change_is_full(self):
        self.write(".github/workflows/ci-smoke.yml", "name: changed\n")
        self.assertEqual(self.plan(self.merge())["scope"], "all")

    def test_incomplete_history_retains_full(self):
        self.write(PROSE, "# Edited navigation\n")
        event = self.merge()
        with TemporaryDirectory() as temp:
            shallow = Path(temp) / "clone"
            git(self.repo, "clone", "--depth=1", self.repo.as_uri(), str(shallow))
            self.assertEqual(make_plan(shallow, "pull_request", event, self.sha())["scope"], "all")

    def test_mismatched_checkout_and_merge_parents_never_select(self):
        self.write(PROSE, "# Edited navigation\n")
        event = self.merge()
        with self.assertRaisesRegex(CandidateError, "candidate SHA"):
            candidate_identity(self.repo, "pull_request", event, self.base)
        event["pull_request"]["head"]["sha"] = self.base
        with self.assertRaisesRegex(CandidateError, "parents"):
            self.plan(event)

    def test_stale_head_and_draft_fail(self):
        self.write(PROSE, "# Edited navigation\n")
        event = self.merge()
        plan = self.plan(event)
        git(self.repo, "update-ref", "refs/pull/42/head", self.sha())
        with patch("tools.runners.ci_impact.read_current_pr_metadata", return_value=event["pull_request"]):
            with self.assertRaisesRegex(CandidateError, "advanced"):
                require_current_pr(self.repo, plan["candidate"])
        event["pull_request"]["draft"] = True
        with self.assertRaisesRegex(CandidateError, "draft"):
            self.plan(event)

    def test_broken_navigation_and_unbalanced_fence_fail(self):
        self.write(PROSE, "# Broken\n\n[missing](../missing.py)\n```bash\n")
        errors = check_prose(self.repo, self.plan(self.merge()))
        self.assertEqual(len(errors), 2)
        self.assertIn("unclosed fenced code block", errors[0])
        self.assertIn("missing repository link target", errors[1])

    def test_link_inside_code_fence_is_not_navigation(self):
        self.write(PROSE, "# Navigation\n```markdown\n[example](nonexistent.md)\n```\n[actual](<../code.py>)\n")
        self.assertEqual(check_prose(self.repo, self.plan(self.merge())), [])

    def test_cli_plan_prose_gate_roundtrip_and_negative_control(self):
        self.write(PROSE, "# Edited navigation\n\n[target](../code.py)\n")
        event = self.merge()
        event_file = self.repo / "event.json"
        output_file = self.repo / "outputs"
        summary_file = self.repo / "summary"
        event_file.write_text(json.dumps(event), encoding="utf-8")
        environment = dict(os.environ, GITHUB_EVENT_NAME="pull_request", GITHUB_SHA=self.sha(),
                           GITHUB_EVENT_PATH=str(event_file), GITHUB_OUTPUT=str(output_file),
                           GITHUB_STEP_SUMMARY=str(summary_file),
                           PYTHONPATH=str(Path(__file__).resolve().parents[2]))

        def cli(mode):
            # Execute the real CLI entry point and real Git fixture; replace only
            # the hosted metadata transport so no token/network is needed locally.
            before = Path.cwd()
            stdout = StringIO()
            try:
                os.chdir(self.repo)
                with patch.dict(os.environ, environment, clear=True), patch.object(sys, "argv", ["ci_impact", mode]), \
                     patch("tools.runners.ci_impact.read_current_pr_metadata", return_value=event["pull_request"]), redirect_stdout(stdout):
                    return main(), stdout.getvalue()
            finally:
                os.chdir(before)

        status, output = cli("plan")
        self.assertEqual(status, 0, output)
        serialized = output_file.read_text(encoding="utf-8").removeprefix("plan=").strip()
        plan = json.loads(serialized)
        self.assertEqual(plan["selected"], ["prose"])
        environment["SMOKE_PLAN"] = serialized
        status, output = cli("prose")
        self.assertEqual(status, 0, output)
        needs = {job: {"result": "success" if job in {"impact", "prose"} else "skipped"}
                 for job in selected_jobs("all") + ["impact", "prose"]}
        needs["impact"]["outputs"] = {"plan": serialized}
        environment["SMOKE_RESULTS"] = json.dumps(needs)
        environment["KERNEL_ROW_EVIDENCE"] = str(self.repo / "no-kernel-evidence")
        status, output = cli("gate")
        self.assertEqual(status, 0, output)
        self.assertIn("not selected / not evaluated", output)
        needs["prose"]["result"] = "skipped"
        environment["SMOKE_RESULTS"] = json.dumps(needs)
        self.assertNotEqual(cli("gate")[0], 0)

    def push_event(self, **overrides):
        return {"before": self.base, "after": self.sha(), "ref": "refs/heads/main",
                "forced": False, "created": False, "deleted": False, **overrides}

    def test_integrated_prose_merge_and_multicommit_push(self):
        self.write(PROSE, "# Updated navigation\n\n[target](../code.py)\n")
        self.commit("first prose edit")
        self.write(PROSE, "# Second navigation edit\n\n[target](../code.py)\n")
        self.merge()
        plan = make_plan(self.repo, "push", self.push_event(), self.sha())
        self.assertEqual(plan["scope"], "prose")
        self.assertEqual(plan["candidate"]["base"], self.base)
        self.assertEqual(plan["prose_paths"], [PROSE])
        self.assertEqual(check_prose(self.repo, plan), [])

    def test_integrated_push_cli_gate_roundtrip_with_shallow_checkout(self):
        self.write(PROSE, "# First navigation edit\n\n[target](../code.py)\n")
        self.commit("first prose edit")
        intermediate = self.sha()
        self.write(PROSE, "# Final navigation edit\n\n[target](../code.py)\n")
        self.merge()
        event = self.push_event()
        with TemporaryDirectory() as tmp:
            scratch = Path(tmp)
            shallow = scratch / "gate-checkout"
            git(self.repo, "clone", "--branch", "main", "--depth", "1", self.repo.as_uri(), str(shallow))
            self.assertEqual(git(shallow, "rev-parse", "--is-shallow-repository").strip(), b"true")
            event_file = scratch / "event.json"
            output_file = scratch / "outputs"
            event_file.write_text(json.dumps(event), encoding="utf-8")
            environment = dict(os.environ, GITHUB_EVENT_NAME="push", GITHUB_SHA=self.sha(),
                               GITHUB_EVENT_PATH=str(event_file), GITHUB_OUTPUT=str(output_file),
                               GITHUB_STEP_SUMMARY=str(scratch / "summary.md"),
                               PYTHONPATH=str(Path(__file__).resolve().parents[2]),
                               KERNEL_ROW_EVIDENCE=str(scratch / "no-kernel-evidence"))

            def cli(mode, checkout):
                return subprocess.run([sys.executable, "-B", "-m", "tools.runners.ci_impact", mode],
                                      cwd=checkout, env=environment, text=True, capture_output=True)

            result = cli("plan", self.repo)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            serialized = output_file.read_text(encoding="utf-8").removeprefix("plan=").strip()
            plan = json.loads(serialized)
            self.assertEqual(plan["selected"], ["prose"])
            self.assertEqual(plan["candidate"]["base"], self.base)
            environment["SMOKE_PLAN"] = serialized
            result = cli("prose", self.repo)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            needs = {job: {"result": "success" if job in {"impact", "prose"} else "skipped"}
                     for job in selected_jobs("all") + ["impact", "prose"]}
            needs["impact"]["outputs"] = {"plan": serialized}
            environment["SMOKE_RESULTS"] = json.dumps(needs)
            result = cli("gate", shallow)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn("not selected / not evaluated", result.stdout)

            # Same HEAD/tree but a different push comparison base is not the
            # candidate that produced this plan. Reject without reclassifying.
            event_file.write_text(json.dumps({**event, "before": intermediate}), encoding="utf-8")
            result = cli("gate", shallow)
            self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn("plan identity does not match", result.stdout)
            event_file.write_text(json.dumps(event), encoding="utf-8")

            # Selected work must succeed: both skipped and absent results fail.
            needs["prose"]["result"] = "skipped"
            environment["SMOKE_RESULTS"] = json.dumps(needs)
            result = cli("gate", shallow)
            self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn("prose: expected success, got 'skipped'", result.stdout)
            del needs["prose"]
            environment["SMOKE_RESULTS"] = json.dumps(needs)
            result = cli("gate", shallow)
            self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn("result set does not exactly match smoke dependencies", result.stdout)
            self.assertIn("prose: expected success, got None", result.stdout)

    def test_integrated_push_includes_earlier_nonprose_commit(self):
        self.write("code.py", "value = 2\n")
        self.commit("earlier code change")
        self.write(PROSE, "# Final prose edit\n")
        self.commit("last commit is prose")
        self.assertEqual(make_plan(self.repo, "push", self.push_event(), self.sha())["scope"], "all")
        # A net pure prose update from the intermediate revision can be selected,
        # but a multi-commit push must compare the original before SHA.
        intermediate = git(self.repo, "rev-parse", "HEAD^1").decode().strip()
        self.assertEqual(make_plan(self.repo, "push", self.push_event(before=intermediate), self.sha())["scope"], "prose")

    def test_integrated_push_unknown_or_nonnormal_events_are_full(self):
        self.write(PROSE, "# Edited navigation\n")
        self.commit("prose")
        variants = [{"before": "0" * 40}, {"before": "a" * 40}, {"before": None},
                    {"forced": True}, {"created": True}, {"deleted": True},
                    {"forced": None}, {"ref": "refs/heads/topic"}, {"after": None},
                    {"before": self.sha()}]
        for override in variants:
            with self.subTest(override=override):
                self.assertEqual(make_plan(self.repo, "push", self.push_event(**override), self.sha())["scope"], "all")
        with self.assertRaises(CandidateError):
            make_plan(self.repo, "push", self.push_event(after=self.base), self.sha())

    def test_integrated_push_nonancestor_and_shallow_are_full(self):
        self.write(PROSE, "# New navigation\n")
        self.commit("prose")
        head = self.sha()
        git(self.repo, "checkout", "-b", "other", self.base)
        self.write(PROSE, "# Other navigation\n")
        self.commit("unrelated sibling")
        unrelated = self.sha()
        git(self.repo, "checkout", "topic")
        self.assertEqual(make_plan(self.repo, "push", self.push_event(before=unrelated), head)["scope"], "all")
        with TemporaryDirectory() as tmp:
            shallow = Path(tmp) / "shallow"
            git(self.repo, "clone", "--branch", "topic", "--depth", "1", self.repo.as_uri(), str(shallow))
            self.assertEqual(make_plan(shallow, "push", self.push_event(), head)["scope"], "all")

    def test_integrated_push_rename_delete_mode_and_normative_changes_are_full(self):
        for changes in ("rename", "delete", "mode", "standard", "binary"):
            with self.subTest(changes=changes):
                git(self.repo, "reset", "--hard", self.base)
                if changes == "rename":
                    git(self.repo, "mv", PROSE, "docs/README.zh.md")
                elif changes == "delete":
                    git(self.repo, "rm", PROSE)
                elif changes == "mode":
                    git(self.repo, "update-index", "--chmod=+x", PROSE)
                    git(self.repo, "commit", "-m", "mode")
                elif changes == "standard":
                    self.write(STANDARD, STANDARD_TEXT + "New normative sentence.\n")
                else:
                    (self.repo / PROSE).write_bytes(b"binary\x00")
                if changes != "mode":
                    self.commit(changes)
                self.assertEqual(make_plan(self.repo, "push", self.push_event(), self.sha())["scope"], "all")

    def test_coverage_push_cli_reuses_smoke_plan_and_scheduled_full(self):
        self.write(PROSE, "# New navigation\n")
        self.commit("prose")
        event_file = self.repo / "event.json"
        output_file = self.repo / "output.txt"
        before = Path.cwd()
        try:
            os.chdir(self.repo)
            for override, required in (({}, "false"), ({"forced": True}, "true")):
                event = self.push_event(**override)
                event_file.write_text(json.dumps(event), encoding="utf-8")
                output_file.write_text("", encoding="utf-8")
                environment = dict(os.environ, GITHUB_EVENT_NAME="push", GITHUB_SHA=self.sha(),
                                   GITHUB_EVENT_PATH=str(event_file), GITHUB_OUTPUT=str(output_file),
                                   GITHUB_STEP_SUMMARY=str(self.repo / "summary.md"))
                with patch.dict(os.environ, environment, clear=True), patch.object(sys, "argv", ["ci_impact", "coverage-plan"]), redirect_stdout(StringIO()):
                    self.assertEqual(main(), 0)
                outputs = dict(line.split("=", 1) for line in output_file.read_text().splitlines())
                self.assertEqual(outputs["coverage_required"], required)
                self.assertEqual(json.loads(outputs["plan"]), make_plan(self.repo, "push", event, self.sha()))
        finally:
            os.chdir(before)
        self.assertEqual(make_plan(self.repo, "schedule", {"schedule": "37 4 * * 0"}, self.sha())["scope"], "all")

    def test_push_and_existing_manual_scopes(self):
        sha = self.sha()
        self.assertEqual(make_plan(self.repo, "push", {}, sha)["scope"], "all")
        for scope in ("all", "windows-qualification", "kernel-and-configured-tests", "linux-release"):
            plan = make_plan(self.repo, "workflow_dispatch", {"inputs": {"scope": scope}}, sha)
            self.assertEqual(plan["scope"], scope)
            self.assertEqual(plan["selected"], selected_jobs(scope))
            self.assertIn("source-archive", plan["selected"])
            self.assertIn("source-preflight", plan["selected"])
        with self.assertRaises(CandidateError):
            make_plan(self.repo, "workflow_dispatch", {"inputs": {"scope": "prose"}}, sha)

    def test_explicit_linux_release_scope_does_not_change_routine_selection(self):
        self.write("code.py", "value = 2\n")
        self.merge()
        manual = make_plan(self.repo, "workflow_dispatch", {"inputs": {"scope": "linux-release"}}, self.sha())
        self.assertEqual(manual["selected"], ["build-and-test", "linux-native-release", "linux-wheel-release",
                                              "source-archive", "source-preflight"])
        full = ["build-and-test", "fast", "linux-native-release", "linux-wheel-release",
                "native-kernel", "source-archive", "source-preflight",
                "windows-native-qualification", "windows-qualification", "windows-wheel-qualification"]
        self.assertEqual(make_plan(self.repo, "push", self.push_event(), self.sha())["selected"], full)
        self.assertEqual(make_plan(self.repo, "schedule", {}, self.sha())["selected"], full)
        self.assertEqual(make_plan(self.repo, "workflow_dispatch", {}, self.sha())["selected"], full)

    def test_kernel_exact_fetch_keeps_full_scope_and_binds_candidate(self):
        sha = self.sha()
        event = {"inputs": {"scope": "all", "kernel_exact_fetch": "true"}}
        plan = make_plan(self.repo, "workflow_dispatch", event, sha)
        self.assertTrue(plan["candidate"]["kernel_exact_fetch"])
        self.assertEqual(plan["selected"], selected_jobs("all"))
        verify_plan_candidate(self.repo, plan, "workflow_dispatch", event, sha)
        with self.assertRaisesRegex(CandidateError, "plan identity does not match"):
            verify_plan_candidate(self.repo, plan, "workflow_dispatch", {"inputs": {"scope": "all", "kernel_exact_fetch": False}}, sha)
        for value in (1, None, "yes"):
            with self.assertRaises(CandidateError):
                make_plan(self.repo, "workflow_dispatch", {"inputs": {"scope": "all", "kernel_exact_fetch": value}}, sha)
        for event_name, payload in (("push", self.push_event()), ("schedule", {}), ("workflow_dispatch", {})):
            self.assertTrue(make_plan(self.repo, event_name, payload, sha)["candidate"]["kernel_exact_fetch"])
        for scope in ("all", "kernel-and-configured-tests", "windows-qualification", "linux-release"):
            plan = make_plan(self.repo, "workflow_dispatch", {"inputs": {"scope": scope}}, sha)
            self.assertEqual(plan["selected"], selected_jobs(scope))
            self.assertEqual(plan["candidate"]["kernel_exact_fetch"], scope in {"all", "kernel-and-configured-tests"})
            control = make_plan(self.repo, "workflow_dispatch", {"inputs": {"scope": scope, "kernel_exact_fetch": False}}, sha)
            self.assertFalse(control["candidate"]["kernel_exact_fetch"])
            self.assertEqual(control["selected"], plan["selected"])

    def test_pr_default_uses_exact_fetch_without_changing_selection(self):
        self.write("code.py", "value = 2\n")
        event = self.merge()
        plan = self.plan(event)
        self.assertTrue(plan["candidate"]["kernel_exact_fetch"])
        self.assertEqual(plan["selected"], selected_jobs("all"))

    def test_manual_cache_experiment_is_scoped_and_bound_to_event(self):
        sha = self.sha()
        request = {"inputs": {"scope": "linux-release", "compiler_cache": "true"}}
        plan = make_plan(self.repo, "workflow_dispatch", request, sha)
        self.assertTrue(plan["candidate"]["compiler_cache"])
        verify_plan_candidate(self.repo, plan, "workflow_dispatch", request, sha)
        for changed in ({"inputs": {"scope": "linux-release", "compiler_cache": "false"}},
                        {"inputs": {"scope": "all"}}):
            with self.assertRaisesRegex(CandidateError, "plan identity does not match"):
                verify_plan_candidate(self.repo, plan, "workflow_dispatch", changed, sha)
        with self.assertRaisesRegex(CandidateError, "plan scope does not match"):
            verify_plan_candidate(self.repo, dict(plan, scope="all"), "workflow_dispatch", request, sha)
        with self.assertRaisesRegex(CandidateError, "requires the explicit linux-release scope"):
            make_plan(self.repo, "workflow_dispatch", {"inputs": {"scope": "all", "compiler_cache": "true"}}, sha)
        for invalid in (1, 0, "yes", None):
            with self.subTest(invalid=invalid), self.assertRaisesRegex(CandidateError, "invalid compiler cache input"):
                make_plan(self.repo, "workflow_dispatch", {"inputs": {"scope": "linux-release", "compiler_cache": invalid}}, sha)

    def test_wheel_cache_experiment_is_independent_scoped_and_bound_to_event(self):
        sha = self.sha()
        request = {"inputs": {"scope": "linux-release", "wheel_compiler_cache": "true"}}
        plan = make_plan(self.repo, "workflow_dispatch", request, sha)
        self.assertTrue(plan["candidate"]["wheel_compiler_cache"])
        self.assertFalse(plan["candidate"]["compiler_cache"])
        self.assertEqual(plan["selected"], ["build-and-test", "linux-native-release", "linux-wheel-release",
                                            "source-archive", "source-preflight"])
        verify_plan_candidate(self.repo, plan, "workflow_dispatch", request, sha)
        for changed in ({"inputs": {"scope": "linux-release", "wheel_compiler_cache": "false"}},
                        {"inputs": {"scope": "linux-release", "compiler_cache": "true"}}):
            with self.assertRaisesRegex(CandidateError, "plan identity does not match"):
                verify_plan_candidate(self.repo, plan, "workflow_dispatch", changed, sha)
        with self.assertRaisesRegex(CandidateError, "requires the explicit linux-release scope"):
            make_plan(self.repo, "workflow_dispatch", {"inputs": {"scope": "all", "wheel_compiler_cache": True}}, sha)
        for invalid in (1, 0, "yes", None):
            with self.subTest(invalid=invalid), self.assertRaisesRegex(CandidateError, "invalid wheel compiler cache input"):
                make_plan(self.repo, "workflow_dispatch", {"inputs": {"scope": "linux-release", "wheel_compiler_cache": invalid}}, sha)


    def test_windows_build_experiment_is_scoped_and_bound_to_event(self):
        sha = self.sha()
        request = {"inputs": {"scope": "windows-qualification",
                              "windows_build_parallelism": "4",
                              "windows_build_generator": "ninja",
                              "windows_compiler_cache": "true"}}
        plan = make_plan(self.repo, "workflow_dispatch", request, sha)
        self.assertEqual(plan["selected"], selected_jobs("windows-qualification"))
        self.assertEqual(plan["candidate"]["windows_build_parallelism"], "4")
        self.assertEqual(plan["candidate"]["windows_build_generator"], "ninja")
        self.assertTrue(plan["candidate"]["windows_compiler_cache"])
        self.assertIn("not Visual Studio qualification", plan["reason"])
        verify_plan_candidate(self.repo, plan, "workflow_dispatch", request, sha)
        for change in ({"windows_build_parallelism": "3"},
                       {"windows_compiler_cache": "false"}):
            changed = {"inputs": {**request["inputs"], **change}}
            with self.assertRaisesRegex(CandidateError, "plan identity does not match"):
                verify_plan_candidate(self.repo, plan, "workflow_dispatch", changed, sha)
        for change in ({"scope": "all"}, {"windows_build_generator": "visual-studio"},
                       {"windows_build_parallelism": "10"}, {"windows_build_parallelism": True},
                       {"windows_build_generator": "other"}, {"windows_compiler_cache": "yes"}):
            with self.subTest(change=change), self.assertRaises(CandidateError):
                make_plan(self.repo, "workflow_dispatch", {"inputs": {**request["inputs"], **change}}, sha)
        default = make_plan(self.repo, "workflow_dispatch", {}, sha)
        self.assertEqual(default["candidate"]["windows_build_parallelism"], "2")
        self.assertEqual(default["candidate"]["windows_build_generator"], "visual-studio")
        self.assertFalse(default["candidate"]["windows_compiler_cache"])
        self.assertEqual(default["selected"], selected_jobs("all"))


    def test_visual_studio_cache_profiles_are_independent_manual_experiments(self):
        sha = self.sha()
        native_key = "windows_vs_native_compiler_cache"
        wheel_key = "windows_vs_wheel_compiler_cache"
        for opts in ({native_key: True}, {wheel_key: "true"}, {native_key: True, wheel_key: True}, {}):
            event = {"inputs": {"scope": "windows-qualification", **opts}}
            plan = make_plan(self.repo, "workflow_dispatch", event, sha)
            self.assertEqual(plan["selected"], selected_jobs("windows-qualification"))
            self.assertEqual(plan["candidate"]["windows_build_generator"], "visual-studio")
            self.assertFalse(plan["candidate"]["windows_compiler_cache"])
            for key in (native_key, wheel_key):
                self.assertEqual(plan["candidate"][key], key in opts)
            verify_plan_candidate(self.repo, plan, "workflow_dispatch", event, sha)
            changed = {"inputs": {**event["inputs"], native_key: native_key not in opts}}
            with self.assertRaisesRegex(CandidateError, "plan identity does not match"):
                verify_plan_candidate(self.repo, plan, "workflow_dispatch", changed, sha)
        for key in (native_key, wheel_key):
            for opts in ({"scope": "all"}, {"scope": "linux-release"},
                         {"windows_build_generator": "ninja"}, {"windows_compiler_cache": "true"},
                         {key: 1}, {key: 0}, {key: None}, {key: "yes"}):
                event = {"inputs": {"scope": "windows-qualification", key: True, **opts}}
                with self.subTest(event=event), self.assertRaises(CandidateError):
                    make_plan(self.repo, "workflow_dispatch", event, sha)
        default = make_plan(self.repo, "workflow_dispatch", {}, sha)
        self.assertFalse(default["candidate"][native_key])
        self.assertFalse(default["candidate"][wheel_key])



class MetadataTest(unittest.TestCase):
    def test_missing_credential_or_mismatched_repository_fails_without_network(self):
        candidate = {"repository": REPOSITORY, "number": 42}
        with patch.dict(os.environ, {"GITHUB_REPOSITORY": REPOSITORY}, clear=True):
            with self.assertRaisesRegex(CandidateError, "credential unavailable"):
                read_current_pr_metadata(candidate)
        with patch.dict(os.environ, {"GITHUB_REPOSITORY": "different/repo", "CI_PR_TOKEN": "fixture"}, clear=True):
            with self.assertRaisesRegex(CandidateError, "does not match"):
                read_current_pr_metadata(candidate)

    def test_metadata_transport_is_exact_and_read_only(self):
        from urllib.error import HTTPError
        candidate = {"repository": REPOSITORY, "number": 42}
        with patch.dict(os.environ, {"GITHUB_REPOSITORY": REPOSITORY, "CI_PR_TOKEN": "fixture"}, clear=True), \
             patch("tools.runners.ci_impact.build_opener") as opener:
            opened = opener.return_value.open
            opened.return_value.__enter__.return_value.read.return_value = b'{"number": 42}'
            self.assertEqual(read_current_pr_metadata(candidate), {"number": 42})
            request = opened.call_args.args[0]
            self.assertEqual(request.get_full_url(), "https://api.github.com/repos/fixture/ci/pulls/42")
            self.assertEqual(request.get_method(), "GET")
            self.assertEqual(request.headers["Authorization"], "Bearer fixture")
            handler = opener.call_args.args[0]()
            self.assertIsNone(handler.redirect_request(request, None, 302, "", {}, "https://invalid.example/"))
            opened.side_effect = HTTPError(request.get_full_url(), 403, "Forbidden", {}, None)
            with self.assertRaisesRegex(CandidateError, "metadata unavailable"):
                read_current_pr_metadata(candidate)


class ResultsTest(unittest.TestCase):
    def results(self, scope):
        plan = {"scope": scope, "selected": selected_jobs(scope)}
        needs = {job: {"result": "success" if job in plan["selected"] or job == "impact" else "skipped"}
                 for job in selected_jobs("all") + ["prose", "impact"]}
        return plan, needs

    def test_all_valid_scopes(self):
        for scope in ("prose", "all", "windows-qualification", "kernel-and-configured-tests", "linux-release"):
            plan, needs = self.results(scope)
            self.assertEqual(check_results(plan, needs), [])

    def test_selected_failure_cancel_skip_absence_never_passes(self):
        for scope in ("prose", "all", "windows-qualification", "kernel-and-configured-tests", "linux-release"):
            for job in selected_jobs(scope) + ["impact"]:
                for result in ("failure", "cancelled", "skipped", None):
                    plan, needs = self.results(scope)
                    if result is None:
                        needs.pop(job)
                    else:
                        needs[job]["result"] = result
                    self.assertTrue(check_results(plan, needs), (scope, job, result))

    def test_every_native_scope_requires_preflight_and_preserves_existing_jobs(self):
        expected = {
            "all": {"build-and-test", "fast", "native-kernel", "source-archive",
                    "windows-native-qualification", "windows-qualification", "windows-wheel-qualification"},
            "windows-qualification": {"source-archive", "windows-native-qualification",
                                      "windows-qualification", "windows-wheel-qualification"},
            "kernel-and-configured-tests": {"build-and-test", "native-kernel", "source-archive"},
            "linux-release": {"build-and-test", "source-archive"},
        }
        for scope, original_jobs in expected.items():
            with self.subTest(scope=scope):
                workers = {"linux-native-release", "linux-wheel-release"} if "build-and-test" in original_jobs else set()
                self.assertEqual(set(selected_jobs(scope)), original_jobs | {"source-preflight"} | workers)
        self.assertEqual(selected_jobs("prose"), ["prose"])

    def test_failed_preflight_and_blocked_native_jobs_fail_aggregate(self):
        for scope in ("all", "windows-qualification", "kernel-and-configured-tests", "linux-release"):
            plan, needs = self.results(scope)
            needs["source-preflight"]["result"] = "failure"
            for job in set(plan["selected"]) - {"source-preflight", "source-archive"}:
                needs[job]["result"] = "failure" if job in {"windows-qualification", "build-and-test"} else "skipped"
            errors = check_results(plan, needs)
            self.assertIn("source-preflight: expected success, got 'failure'", errors)
            self.assertTrue(errors)
        # A prose plan cannot silently turn source preflight into a passing
        # (but unselected) code gate.
        plan, needs = self.results("prose")
        needs["source-preflight"]["result"] = "success"
        self.assertTrue(check_results(plan, needs))

    def test_unexpected_execution_and_tampered_plan_fail(self):
        plan, needs = self.results("prose")
        needs["native-kernel"]["result"] = "success"
        self.assertTrue(check_results(plan, needs))
        plan["selected"] = []
        with self.assertRaises(CandidateError):
            check_results(plan, needs)

    def test_each_matrix_completion_must_match_candidate(self):
        plan, _ = self.results("all")
        plan["candidate"] = {"commit": "a" * 40, "tree": "b" * 40, "kernel_exact_fetch": True}
        with TemporaryDirectory() as temp:
            root = Path(temp)
            self.assertEqual(len(check_kernel_rows(plan, root)), 4)
            for os_name in ("ubuntu-latest", "windows-latest"):
                for json_mode in ("OFF", "ON"):
                    path = root / f"kernel-verification-{os_name}-json-{json_mode}" / "completed.txt"
                    path.parent.mkdir()
                    path.write_text("a" * 40 + "\n" + "b" * 40 + "\n")
                    consumer = ("composition-json-path-consumer" if json_mode == "ON"
                                else "composition-contract-consumer")
                    evidence = {"checkout": {"commit": "a" * 40, "tree": "b" * 40},
                                "prior_step_status": "success", "builds": {
                                    name: {"configure": {"EF_KERNEL_SHALLOW_FETCH": "ON"}}
                                    for name in ("kernel-core", "kernel-tests", "kernel-consumer-build", consumer)}}
                    evidence_path = path.parent / "kernel-build-evidence.json"
                    evidence_path.write_text(json.dumps(evidence))
            self.assertEqual(check_kernel_rows(plan, root), [])
            evidence_text = evidence_path.read_text()
            evidence["builds"]["kernel-tests"]["configure"]["EF_KERNEL_SHALLOW_FETCH"] = "OFF"
            evidence_path.write_text(json.dumps(evidence))
            self.assertEqual(len(check_kernel_rows(plan, root)), 1)
            evidence_path.unlink()
            self.assertEqual(len(check_kernel_rows(plan, root)), 1)
            evidence_path.write_text(evidence_text)
            path.write_text("c" * 40 + "\n" + "b" * 40 + "\n")
            self.assertEqual(len(check_kernel_rows(plan, root)), 1)


class WorkflowTest(unittest.TestCase):
    def test_source_preflight_blocks_selected_native_workers_but_not_result_gate(self):
        repo_root = Path(__file__).resolve().parents[2]
        workflow = (repo_root / ".github/workflows/ci-smoke.yml").read_text(encoding="utf-8")

        def job_source(job: str) -> str:
            source = workflow.split(f"\n  {job}:\n", 1)[1]
            # Job-level headers are unquoted and have precisely two spaces.
            return re.split(r"\n  [a-z][a-z-]*:\n", source, maxsplit=1)[0]

        # The actual workflow must use the selector's prerequisite, not merely
        # report an early check which compilers are free to run past.
        for job in ("native-kernel", "fast", "windows-native-qualification",
                    "windows-wheel-qualification", "linux-native-release", "linux-wheel-release"):
            source = job_source(job)
            dependencies = source.split("    needs: [", 1)[1].split("]", 1)[0]
            self.assertIn("source-preflight", {item.strip() for item in dependencies.split(",")})
            condition = source.split("    if:", 1)[1].splitlines()[0]
            self.assertIn("needs.source-preflight.result == 'success'", condition)
            self.assertIn(f"'{job}'", condition)

        preflight = job_source("source-preflight")
        self.assertIn("fetch-depth: 0", preflight)
        self.assertIn("missing-native-build-for-static-checks", preflight)
        self.assertIn("--ignore=tests/architecture/build_system/test_ctest_lane_labels.py", preflight)
        self.assertIn("--junitxml=verification-results/static-checks.xml", preflight)
        self.assertIn("actions/upload-artifact@v4", preflight)
        self.assertIn("name: source-preflight-results", preflight)
        self.assertNotIn("cmake --build", preflight)

        linux = job_source("linux-native-release")
        self.assertIn("tests/architecture/build_system/test_ctest_lane_labels.py", linux)
        self.assertIn("configured-static-checks.xml", linux)
        self.assertNotIn("Run source-only static checks", linux)
        self.assertNotIn("Run lint gates", linux)
        self.assertIn("checkout.txt", linux)

        validation = job_source("validation")
        self.assertIn("source-preflight", validation.split("    needs: [", 1)[1].split("]", 1)[0])
        self.assertIn("always()", validation.split("    if:", 1)[1].splitlines()[0])


if __name__ == "__main__":
    unittest.main()
