"""Maintained CLI entrypoints render help without executing their workload."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]


# These are deliberately small, user-facing slices of each maintained CLI's
# option vocabulary.  They are checked against rendered help rather than a
# parser object so a migration cannot silently remove a consumer-facing
# spelling while preserving a private builder or destination name.
PUBLIC_OPTION_TOKENS: dict[tuple[str, ...], tuple[str, ...]] = {
    ("evaluate.py",): ("--scenario", "--model", "--algo", "--episodes"),
    ("tools/eval/naval_station_policy_eval.py",): (
        "--scenario",
        "--train_config",
        "--mode",
        "--report-envelope",
    ),
    ("tools/diagnostics/diagnose_cooperative_trajectory.py",): (
        "--task",
        "--scenario",
        "--train_config",
        "--scripted",
    ),
    ("tools/diagnostics/leader_perf_probe.py",): (
        "--scenario",
        "--train_config",
        "--n_envs",
        "--vec_backend",
    ),
    ("tools/diagnostics/flight_trajectory/takeoff_to_landing.py",): (
        "--scenario",
        "--train_config",
        "--scripted",
        "--max_steps",
    ),
    ("tools/diagnostics/trace_training_nonfinite_source.py",): (
        "--scenario",
        "--train_config",
        "--resume_path",
        "--timesteps",
    ),
    ("tools/eval/policy_execution_eval.py", "--mode", "single"): (
        "--mode",
        "--scenario",
        "--train_config",
        "--model",
        "--max_steps",
    ),
    ("tools/eval/policy_execution_eval.py", "--mode", "cooperative"): (
        "--mode",
        "--scenario",
        "--train_config",
        "--model",
        "--max_world_steps",
    ),
    ("tools/eval/eval_task.py", "--task", "stable_flight", "--backend", "scripted"): (
        "--task",
        "--backend",
        "--scenario",
        "--warmup_steps",
    ),
    ("tools/eval/eval_task.py", "--task", "stable_flight", "--backend", "world_model"): (
        "--task",
        "--backend",
        "--scenario",
        "--checkpoint",
        "--warmup_steps",
    ),
    ("tools/eval/eval_task.py", "--task", "takeoff_roll", "--backend", "scripted"): (
        "--task",
        "--backend",
        "--scenario",
        "--wheel_off_alt_threshold",
    ),
    ("tools/eval/eval_task.py", "--task", "takeoff_roll", "--backend", "world_model"): (
        "--task",
        "--backend",
        "--checkpoint",
        "--liftoff_ias_threshold",
    ),
    ("tools/eval/eval_task.py", "--task", "centerline", "--backend", "scripted"): (
        "--task",
        "--backend",
        "--scenario",
        "--action_mode",
    ),
    ("tools/eval/eval_task.py", "--task", "waypoint_nav", "--backend", "world_model"): (
        "--task",
        "--backend",
        "--scenario",
        "--checkpoint",
    ),
    ("tools/diagnostics/calibration_admission_audit.py",): (
        "--manifest_json",
        "--json_out",
        "--report-envelope",
    ),
}


@pytest.mark.parametrize(
    "argv",
    [
        ["evaluate.py"],
        ["tools/eval/naval_station_policy_eval.py"],
        ["tools/diagnostics/diagnose_cooperative_trajectory.py"],
        ["tools/diagnostics/leader_perf_probe.py"],
        ["tools/diagnostics/flight_trajectory/takeoff_to_landing.py"],
        ["tools/diagnostics/trace_training_nonfinite_source.py"],
        ["tools/eval/policy_execution_eval.py", "--mode", "single"],
        ["tools/eval/policy_execution_eval.py", "--mode", "cooperative"],
        ["tools/eval/eval_task.py", "--task", "stable_flight", "--backend", "scripted"],
        ["tools/eval/eval_task.py", "--task", "stable_flight", "--backend", "world_model"],
        ["tools/eval/eval_task.py", "--task", "takeoff_roll", "--backend", "scripted"],
        ["tools/eval/eval_task.py", "--task", "takeoff_roll", "--backend", "world_model"],
        ["tools/eval/eval_task.py", "--task", "centerline", "--backend", "scripted"],
        ["tools/eval/eval_task.py", "--task", "waypoint_nav", "--backend", "world_model"],
        ["tools/diagnostics/calibration_admission_audit.py"],
    ],
)
def test_live_cli_help(argv: list[str]) -> None:
    env = dict(os.environ)
    env["PYTHONPATH"] = str(REPO_ROOT) + os.pathsep + env.get("PYTHONPATH", "")
    proc = subprocess.run(
        [sys.executable, *argv, "--help"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "usage:" in proc.stdout


def _help_contains_option(help_text: str, option: str) -> bool:
    return re.search(
        rf"(?<![A-Za-z0-9_-]){re.escape(option)}(?![A-Za-z0-9_-])",
        help_text,
    ) is not None


@pytest.mark.parametrize("argv,required_options", list(PUBLIC_OPTION_TOKENS.items()))
def test_live_cli_help_preserves_stable_public_option_tokens(
    argv: tuple[str, ...], required_options: tuple[str, ...]
) -> None:
    """Keep a compact public vocabulary without mirroring parser internals."""

    env = dict(os.environ)
    env["PYTHONPATH"] = str(REPO_ROOT) + os.pathsep + env.get("PYTHONPATH", "")
    proc = subprocess.run(
        [sys.executable, *argv, "--help"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert proc.stderr == ""
    assert "usage:" in proc.stdout
    for option in required_options:
        assert _help_contains_option(proc.stdout, option), (
            f"{argv!r} no longer advertises public option token {option}"
        )


@pytest.mark.parametrize(
    "argv",
    [
        ["evaluate.py", "--model", "model.zip"],
        ["tools/eval/naval_station_policy_eval.py", "--scenario", "scenario.json"],
        ["tools/diagnostics/diagnose_cooperative_trajectory.py", "--task", "takeoff"],
        ["tools/diagnostics/leader_perf_probe.py", "--scenario", "scenario.json"],
        ["tools/diagnostics/flight_trajectory/takeoff_to_landing.py", "--scripted"],
        ["tools/eval/policy_execution_eval.py", "--mode", "single"],
        ["tools/eval/eval_task.py", "--task", "stable_flight"],
        ["tools/diagnostics/calibration_admission_audit.py"],
    ],
)
def test_live_cli_rejects_missing_required_options_before_workload(argv: list[str]) -> None:
    """Required inputs remain enforced by the executable consumer surface."""

    env = dict(os.environ)
    env["PYTHONPATH"] = str(REPO_ROOT) + os.pathsep + env.get("PYTHONPATH", "")
    proc = subprocess.run(
        [sys.executable, *argv],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )
    assert proc.returncode == 2, proc.stdout + proc.stderr
    assert "required" in proc.stderr.lower(), proc.stdout + proc.stderr


def test_calibration_cli_consumes_default_report_surface_and_json_output(tmp_path: Path) -> None:
    """The report default is verified through emitted consumer output."""

    manifest = tmp_path / "manifest.json"
    report = tmp_path / "report.json"
    manifest.write_text(
        json.dumps(
            {
                "schema_version": "mlf10.calibration_evidence_manifest.v1",
                "non_claims": [
                    "real_world_pk",
                    "deterministic_fuze_reliability",
                    "reward_authority",
                    "entity_deletion_authority",
                    "out_of_scope_weapon_truth",
                    "out_of_scope_target_truth",
                ],
                "evidence_records": [],
            }
        ),
        encoding="utf-8",
    )
    env = dict(os.environ)
    env["PYTHONPATH"] = str(REPO_ROOT) + os.pathsep + env.get("PYTHONPATH", "")
    proc = subprocess.run(
        [
            sys.executable,
            "tools/diagnostics/calibration_admission_audit.py",
            "--manifest_json",
            str(manifest),
            "--json_out",
            str(report),
        ],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    payload = json.loads(report.read_text(encoding="utf-8"))
    assert payload["report_surface"] == "standalone_retained_diagnostics_artifact"


def test_task_cli_delivers_consumed_defaults_and_alias_to_real_dispatch_boundary(monkeypatch: pytest.MonkeyPatch) -> None:
    """The executable entrypoint passes defaults/aliases into its consumer."""

    from tools.eval import eval_task

    seen: dict[str, object] = {}

    def capture(*, task: str, backend: str, args: object) -> int:
        seen.update(task=task, backend=backend, args=args)
        return 0

    monkeypatch.setattr(eval_task, "run_task_eval", capture)
    assert (
        eval_task.main(
            [
                "--task",
                "stable_flight",
                "--backend",
                "scripted",
                "--scenario",
                "scenario.json",
                "--max-steps",
                "7",
            ]
        )
        == 0
    )

    args = seen["args"]
    assert seen["task"] == "stable_flight"
    assert seen["backend"] == "scripted"
    assert args.episodes == 20
    assert args.max_steps == 7
    assert args.seed == 0
    assert args.action_mode == "full"
    assert args.warmup_steps == 100
