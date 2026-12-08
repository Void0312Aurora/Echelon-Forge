"""Maintained CLI entrypoints render help without executing their workload."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]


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
