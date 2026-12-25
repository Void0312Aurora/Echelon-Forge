"""Linux release split contracts: exact candidate, both workers, complete evidence."""

import os
from pathlib import Path
import re
import shutil
import subprocess
from tempfile import TemporaryDirectory
from textwrap import dedent
import unittest

from tools.runners.ci_impact import CandidateError
from tools.runners.ci_release_evidence import NATIVE_REPORTS, WHEEL_REPORTS, cache_reports, combine


class LinuxReleaseEvidenceTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.plan = {
            "scope": "all",
            "candidate": {"commit": "a" * 40, "tree": "b" * 40, "event": "push"},
        }
        self.native = self.root / "native"
        self.wheel = self.root / "wheel"
        self.output = self.root / "combined"
        self.identity = "a" * 40 + "\n" + "b" * 40 + "\n"
        for path, required in ((self.native, NATIVE_REPORTS), (self.wheel, WHEEL_REPORTS)):
            path.mkdir()
            (path / "checkout.txt").write_text(self.identity)
            (path / "completed.txt").write_text(self.identity)
            for name in required:
                (path / name).write_text(name)

    def combine(self, *, checkout_cache=False, wheel_cache=False):
        combine(self.plan, self.native, self.wheel, self.output,
                checkout_cache=checkout_cache, wheel_cache=wheel_cache)

    def test_combined_artifact_preserves_every_report_and_identity(self):
        (self.wheel / "optional.json").write_text("extra evidence")
        self.combine()
        self.assertEqual({path.name for path in self.output.iterdir()},
                         NATIVE_REPORTS | WHEEL_REPORTS | {"checkout.txt", "optional.json"})
        self.assertEqual((self.output / "checkout.txt").read_text(), self.identity)
        for name in NATIVE_REPORTS | WHEEL_REPORTS:
            self.assertEqual((self.output / name).read_text(), name)
        self.assertEqual((self.output / "optional.json").read_text(), "extra evidence")

    def test_each_receipt_and_both_candidate_hashes_are_required(self):
        for directory in (self.native, self.wheel):
            for receipt in ("checkout.txt", "completed.txt"):
                path = directory / receipt
                for invalid in (None, "c" * 40 + "\n" + "b" * 40 + "\n",
                                "a" * 40 + "\n" + "d" * 40 + "\n"):
                    with self.subTest(directory=directory.name, receipt=receipt, invalid=invalid):
                        if invalid is None:
                            path.unlink()
                        else:
                            path.write_text(invalid)
                        with self.assertRaisesRegex(CandidateError, receipt):
                            self.combine()
                        self.assertFalse(self.output.exists())
                        path.write_text(self.identity)

    def test_all_mandatory_reports_are_nonempty_and_owned_by_expected_lane(self):
        for directory, sibling, required in ((self.native, self.wheel, NATIVE_REPORTS),
                                             (self.wheel, self.native, WHEEL_REPORTS)):
            for name in required:
                path = directory / name
                with self.subTest(directory=directory.name, report=name):
                    path.write_text("")
                    with self.assertRaisesRegex(CandidateError, "missing or empty"):
                        self.combine()
                    path.rename(sibling / name)
                    (sibling / name).write_text(name)
                    with self.assertRaisesRegex(CandidateError, "missing or empty"):
                        self.combine()
                    self.assertFalse(self.output.exists())
                    (sibling / name).rename(path)

    def test_no_collision_or_replacement_of_reports(self):
        name = next(iter(NATIVE_REPORTS))
        (self.wheel / name).write_text("wrong lane")
        with self.assertRaisesRegex(CandidateError, "collision"):
            self.combine()
        self.assertFalse(self.output.exists())

    def test_manual_graph_and_cache_evidence_remain_independent_obligations(self):
        self.plan["scope"] = "linux-release"
        self.plan["candidate"]["event"] = "workflow_dispatch"
        with self.assertRaisesRegex(CandidateError, "configured-impact-evidence"):
            self.combine()
        (self.native / "configured-impact-evidence.json").write_text("graph")
        with self.assertRaisesRegex(CandidateError, "compiler-cache"):
            self.combine(checkout_cache=True)
        for name in cache_reports("compiler-cache"):
            (self.native / name).write_text(name)
        with self.assertRaisesRegex(CandidateError, "wheel-compiler-cache"):
            self.combine(wheel_cache=True)
        for name in cache_reports("wheel-compiler-cache"):
            (self.wheel / name).write_text(name)
        self.combine(checkout_cache=True, wheel_cache=True)
        self.assertEqual({path.name for path in self.output.iterdir()},
                         NATIVE_REPORTS | WHEEL_REPORTS | {"checkout.txt", "configured-impact-evidence.json"}
                         | cache_reports("compiler-cache") | cache_reports("wheel-compiler-cache"))


class LinuxReleaseWorkflowTest(unittest.TestCase):
    def test_linux_workers_parallel_and_aggregate_fails_closed(self):
        repo = Path(__file__).resolve().parents[2]
        workflow = (repo / ".github/workflows/ci-smoke.yml").read_text(encoding="utf-8")

        def job_source(job: str) -> str:
            return re.split(r"\n  [a-z][a-z-]*:\n", workflow.split(f"\n  {job}:\n", 1)[1], maxsplit=1)[0]

        native = job_source("linux-native-release")
        wheel = job_source("linux-wheel-release")
        for worker, lane in ((native, "native"), (wheel, "wheel")):
            self.assertIn("needs: [impact, source-preflight, source-archive]", worker)
            self.assertIn(f"'linux-{lane}-release'", worker.split("    if:", 1)[1].splitlines()[0])
            self.assertNotIn("continue-on-error: true", worker)
            completion, upload = worker.split("> verification-results/completed.txt", 1)
            self.assertIn("checkout.txt", completion)
            self.assertIn("if: always()", upload)
            self.assertIn(f"name: linux-{lane}-release-results", upload)
            self.assertIn("overwrite: true", upload)
            self.assertNotIn("continue-on-error", upload)

        # Wheel never consumes the checkout build, and Native never builds a
        # packaged wheel. Both still compile the original selected inputs.
        self.assertIn("cmake --build build-workshop", native)
        self.assertNotIn("pip wheel", native)
        self.assertNotIn("build-workshop", wheel)
        self.assertIn('pip wheel "${CMO_SDIST_ROOT}"', wheel)
        self.assertIn("SKBUILD_BUILD_DIR", wheel)

        aggregate = job_source("build-and-test")
        self.assertIn("name: release / Linux facade and wheel", aggregate)
        self.assertIn("needs: [impact, linux-native-release, linux-wheel-release]", aggregate)
        self.assertIn("always()", aggregate.split("    if:", 1)[1].splitlines()[0])
        self.assertIn('test "$NATIVE_RESULT" = success && test "$WHEEL_RESULT" = success', aggregate)
        self.assertIn("tools.runners.ci_release_evidence", aggregate)
        self.assertIn("name: release-verification-results", aggregate)
        self.assertIn("if-no-files-found: error", aggregate)
        self.assertIn("overwrite: true", aggregate)
        self.assertNotIn("continue-on-error", aggregate)

        validation = job_source("validation")
        dependencies = validation.split("    needs: [", 1)[1].split("]", 1)[0].split(", ")
        self.assertTrue({"linux-native-release", "linux-wheel-release", "build-and-test"} <= set(dependencies))

    @unittest.skipUnless(shutil.which("bash"), "hosted Linux aggregate uses bash")
    def test_actual_aggregate_status_gate_rejects_non_success(self):
        repo = Path(__file__).resolve().parents[2]
        workflow = (repo / ".github/workflows/ci-smoke.yml").read_text(encoding="utf-8")
        script = workflow.split("      - name: Require both Linux qualifications\n", 1)[1]
        gate = dedent(script.split("        run: |\n", 1)[1].split("      - name:", 1)[0])
        for native in ("success", "failure", "skipped", "cancelled", ""):
            for wheel in ("success", "failure", "skipped", "cancelled", ""):
                with self.subTest(native=native, wheel=wheel):
                    result = subprocess.run(
                        ["bash", "-e", "-c", gate],
                        env={**os.environ, "NATIVE_RESULT": native, "WHEEL_RESULT": wheel},
                        capture_output=True, check=False,
                    )
                    self.assertEqual(result.returncode, int(native != "success" or wheel != "success"))


if __name__ == "__main__":
    unittest.main()
