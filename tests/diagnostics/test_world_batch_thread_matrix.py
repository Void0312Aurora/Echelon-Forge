"""Exercise matrix action parity through the real CLI and case runner."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
from types import ModuleType, SimpleNamespace

import numpy as np
import pytest

from tools.diagnostics.benchmarks import world_batch_thread_matrix as matrix
from python.experiment.report_envelope import git_revision


def test_shared_head_operation_preserves_each_callers_policy(monkeypatch: pytest.MonkeyPatch) -> None:
    commands = []

    def run(args, **kwargs):
        commands.append((args, kwargs))
        return subprocess.CompletedProcess(args, 0, stdout="  \n", stderr="")

    monkeypatch.setattr(subprocess, "run", run)
    assert git_revision(matrix.REPO_ROOT) is None
    assert matrix._git_revision() == ""
    assert [command for command, _ in commands] == [["git", "rev-parse", "HEAD"]] * 2
    assert [kwargs["timeout"] for _, kwargs in commands] == [5.0, None]
    assert all(kwargs["check"] is False and kwargs["text"] is True and kwargs["capture_output"] is True
               for _, kwargs in commands)

    def unavailable(*args, **kwargs):
        raise OSError("no git")

    monkeypatch.setattr(subprocess, "run", unavailable)
    assert git_revision(matrix.REPO_ROOT) is None
    assert matrix._git_revision() == "unknown"

    def unexpected(*args, **kwargs):
        raise RuntimeError("unexpected subprocess failure")

    monkeypatch.setattr(subprocess, "run", unexpected)
    assert git_revision(matrix.REPO_ROOT) is None
    with pytest.raises(RuntimeError, match="unexpected"):
        matrix._git_revision()


@pytest.mark.parametrize("action_dim", [3, 4])
def test_main_shares_action_seed_and_stream_across_worker_counts(
    action_dim: int, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    instances = []

    class RecordingVecEnv:
        def __init__(self, *, n_envs: int, worker_threads: int, **kwargs: object) -> None:
            self.cell = (n_envs, worker_threads)
            self.action_space = SimpleNamespace(shape=(action_dim,))
            self.runtime_facade = SimpleNamespace(effective_worker_threads=lambda: worker_threads)
            self.episodes: list[list[np.ndarray]] = []
            self.closed = False
            instances.append(self)

        def reset(self) -> None:
            self.episodes.append([])

        def step(self, action: np.ndarray) -> None:
            self.episodes[-1].append(action.copy())

        def close(self) -> None:
            self.closed = True

    # Only replace the native-facing environment: main, seed/action helpers,
    # repeat/warmup loops, and report serialization all remain production code.
    vec_env_module = ModuleType("python.rl.runtime.world_batch.vec_env")
    vec_env_module.WorldBatchVecEnv = RecordingVecEnv
    monkeypatch.setitem(sys.modules, vec_env_module.__name__, vec_env_module)
    monkeypatch.setattr(matrix, "configure_sim_log_level", lambda level: None)
    monkeypatch.setattr(matrix, "_git_revision", lambda: "test-revision")
    n_envs_values = (2, 8)
    worker_counts = (1, 2, 4, 8, 0)
    experiment_seed, steps, repeats, warmup_steps = 123, 3, 2, 1
    report_path = tmp_path / "matrix.json"
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "world_batch_thread_matrix.py",
            "--n-envs", ",".join(map(str, n_envs_values)),
            "--worker-threads", ",".join(map(str, worker_counts)),
            "--seed", str(experiment_seed),
            "--steps", str(steps),
            "--repeats", str(repeats),
            "--warmup-steps", str(warmup_steps),
            "--json-out", str(report_path),
        ],
    )

    assert matrix.main() == 0

    cases = json.loads(report_path.read_text(encoding="utf-8"))["cases"]
    assert [env.cell for env in instances] == [
        (n_envs, workers) for n_envs in n_envs_values for workers in worker_counts
    ]
    assert len(cases) == len(instances)
    for env, case in zip(instances, cases, strict=True):
        n_envs, workers = env.cell
        seed = matrix._effective_action_seed(experiment_seed=experiment_seed, n_envs=n_envs)
        stream = matrix._build_actions(
            steps=steps, n_envs=n_envs, action_dim=action_dim, seed=seed
        )
        assert (case["n_envs"], case["configured_worker_threads"]) == (n_envs, workers)
        assert case["effective_action_seed"] == seed
        assert env.closed
        expected_episodes = [[stream[0]]] * warmup_steps + [stream] * repeats
        assert len(env.episodes) == len(expected_episodes)
        for actual, expected in zip(env.episodes, expected_episodes, strict=True):
            assert len(actual) == len(expected)
            for action, reference in zip(actual, expected, strict=True):
                np.testing.assert_array_equal(action, reference)
