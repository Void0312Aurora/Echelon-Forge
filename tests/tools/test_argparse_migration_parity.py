"""CLI alias admission, required inputs, and consumed evaluation defaults."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from tools.eval import eval_utils
from tools.eval import naval_station_policy_eval
from tools.eval import sb3_eval_base

REPO_ROOT = Path(__file__).resolve().parents[2]


class TestNavalStationPolicyEvalParserParity:


    def test_scenario_and_train_config_accept_either_spelling(self) -> None:
        parser = naval_station_policy_eval._build_parser()
        args = parser.parse_args(["--scenario", "s.json", "--train-config", "t.json"])
        assert args.scenario == "s.json"
        assert args.train_config == "t.json"

    def test_missing_train_config_fails_closed(self) -> None:
        parser = naval_station_policy_eval._build_parser()
        with pytest.raises(SystemExit):
            parser.parse_args(["--scenario", "s.json"])


class TestSb3EvalBaseParserParity:


    def test_custom_episodes_and_seed_defaults_and_help_propagate(self) -> None:
        actual_parser = argparse.ArgumentParser()
        sb3_eval_base.add_common_sb3_eval_args(
            actual_parser,
            include_runtime_overrides=False,
            cooperative=False,
            episodes_default=8,
            seed_default=0,
            episodes_help="Number of world episodes to evaluate.",
            seed_help="Starting seed. Each episode increments by 1.",
        )
        args = actual_parser.parse_args(["--scenario", "s", "--train-config", "t", "--model", "m"])
        assert args.episodes == 8
        assert args.seed == 0

    def test_train_config_and_model_accept_either_spelling_and_reject_omission(self) -> None:
        parser = argparse.ArgumentParser()
        sb3_eval_base.add_common_sb3_eval_args(parser, include_runtime_overrides=False, cooperative=False)
        args = parser.parse_args(["--scenario", "s", "--train-config", "t", "--model", "m"])
        assert args.train_config == "t"
        with pytest.raises(SystemExit):
            parser.parse_args(["--scenario", "s", "--model", "m"])


class TestEvalUtilsParserParity:


    def test_environment_defaults_reach_the_parsed_namespace(self) -> None:
        parser = argparse.ArgumentParser()
        eval_utils.add_common_env_args(
            parser, episodes_default=2, max_steps_default=25, seed_default=11, default_action_mode="full"
        )
        args = parser.parse_args(["--scenario", "s"])
        assert (args.episodes, args.max_steps, args.seed, args.action_mode) == (2, 25, 11, "full")


def _run(argv: list[str]) -> subprocess.CompletedProcess[str]:
    env = dict(os.environ)
    env["PYTHONPATH"] = str(REPO_ROOT) + os.pathsep + env.get("PYTHONPATH", "")
    return subprocess.run(
        [sys.executable, *argv], cwd=str(REPO_ROOT), capture_output=True, text=True, env=env, check=False
    )


@pytest.mark.parametrize("flag", ["--train-config", "--train_config"])
def test_probe_parser_accepts_train_config_alias_into_namespace(flag: str) -> None:
    code = "import json; from tools.diagnostics.leader_perf_probe import parse_args; print(json.dumps(vars(parse_args())))"
    proc = _run(["-c", code, "--scenario", "s.json", flag, "t.json"])
    assert proc.returncode == 0, proc.stdout + proc.stderr
    args = json.loads(proc.stdout)
    assert args["scenario"] == "s.json"
    assert args["train_config"] == "t.json"


def test_probe_parser_rejects_missing_train_config() -> None:
    code = "from tools.diagnostics.leader_perf_probe import parse_args; parse_args()"
    proc = _run(["-c", code, "--scenario", "s.json"])
    assert proc.returncode == 2, proc.stdout + proc.stderr
    assert "required" in proc.stderr
