"""Reassemble the Linux release evidence for the exact selected candidate.

The native and canonical-source wheel jobs are independent. Their completion
receipts are not interchangeable with earlier artifacts or native build output.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import sys

from tools.runners.ci_impact import CandidateError, verify_plan_candidate


NATIVE_REPORTS = frozenset({
    "native-release.xml",
    "native-aggregate.xml",
    "composition-behavior.xml",
    "facade-evidence-behavior.xml",
    "configured-static-checks.xml",
    "registry-lifecycle.xml",
    "smoke-behavior.xml",
    "authoring-qualification.xml",
})
WHEEL_REPORTS = frozenset({
    "repository-only-sdist-scope.json",
    "sdist-source-only-composition.json",
    "sdist-kernel-consumer.xml",
    "matrix-air_combat.json",
    "matrix-cooperative_flight.json",
    "wheel-archive-integrity.json",
    "wheel-installed-common-composition.json",
    "installed-authoring-qualification.json",
})


def cache_reports(prefix: str) -> set[str]:
    return {f"{prefix}-{suffix}" for suffix in ("probe.json", "restore.json", "stats.tsv", "build.json")}


def combine(
    plan: dict,
    native: Path,
    wheel: Path,
    output: Path,
    *,
    checkout_cache: bool,
    wheel_cache: bool,
) -> None:
    """Require both receipts and all mandatory reports before publishing a union.

    Preserve the historical flat report paths, including optional reports.
    Never overwrite one worker's evidence with another worker's files.
    """
    identity = f"{plan['candidate']['commit']}\n{plan['candidate']['tree']}\n"
    native_required = set(NATIVE_REPORTS)
    wheel_required = set(WHEEL_REPORTS)
    if plan["candidate"]["event"] == "workflow_dispatch" and plan["scope"] == "linux-release":
        native_required.add("configured-impact-evidence.json")
    if checkout_cache:
        native_required.update(cache_reports("compiler-cache"))
    if wheel_cache:
        wheel_required.update(cache_reports("wheel-compiler-cache"))

    combined: dict[Path, Path] = {}
    for lane, directory, required in (
        ("native", native, native_required),
        ("wheel", wheel, wheel_required),
    ):
        for receipt in ("checkout.txt", "completed.txt"):
            path = directory / receipt
            try:
                actual = path.read_text(encoding="utf-8")
            except (OSError, UnicodeError) as exc:
                raise CandidateError(f"Linux {lane}: missing or unreadable {receipt}") from exc
            if actual != identity:
                raise CandidateError(f"Linux {lane}: mismatched {receipt}")

        for report in sorted(required):
            path = directory / report
            if not path.is_file() or path.stat().st_size == 0:
                raise CandidateError(f"Linux {lane}: missing or empty report {report}")

        for path in directory.rglob("*"):
            if path.is_symlink() or (not path.is_file() and not path.is_dir()):
                raise CandidateError(f"Linux {lane}: unexpected evidence type {path.name}")
            if not path.is_file():
                continue
            relative = path.relative_to(directory)
            if relative in (Path("checkout.txt"), Path("completed.txt")):
                continue
            if relative in combined:
                raise CandidateError(f"Linux release evidence collision: {relative}")
            combined[relative] = path

    output.mkdir(parents=True, exist_ok=False)
    (output / "checkout.txt").write_text(identity, encoding="utf-8")
    for relative, source in sorted(combined.items()):
        target = output / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)


def main() -> None:
    native, wheel, output = map(Path, sys.argv[1:])
    plan = json.loads(os.environ["SMOKE_PLAN"])
    event_name = os.environ["GITHUB_EVENT_NAME"]
    event = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text(encoding="utf-8"))
    verify_plan_candidate(Path.cwd(), plan, event_name, event, os.environ["GITHUB_SHA"])
    candidate = plan["candidate"]
    checkout_cache = (candidate["compiler_cache"] if event_name == "workflow_dispatch"
                      else os.environ.get("EF_LINUX_CHECKOUT_COMPILER_CACHE", "").lower() == "true")
    wheel_cache = (candidate["wheel_compiler_cache"] if event_name == "workflow_dispatch"
                   else os.environ.get("EF_LINUX_WHEEL_COMPILER_CACHE", "").lower() == "true")
    combine(plan, native, wheel, output, checkout_cache=checkout_cache, wheel_cache=wheel_cache)
    print("Both Linux release evidence sets match the selected candidate.")


if __name__ == "__main__":
    main()
