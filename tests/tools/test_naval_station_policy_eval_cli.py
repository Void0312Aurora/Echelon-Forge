"""Naval evaluation CLI admission and actual plain/enveloped report output."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]

NAVAL_SCENARIO = REPO_ROOT / "scenarios" / "naval" / "ddg51_take1_screen_threat_roe_v1.json"
NAVAL_TRAIN_CONFIG = (
    REPO_ROOT
    / "examples"
    / "config"
    / "training"
    / "active"
    / "naval"
    / "naval_screen_station_hold_threat_aware_smoke_v1.json"
)


def _run(argv: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, *argv],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )


@pytest.mark.parametrize("train_flag", ["--train_config", "--train-config"])
def test_parser_accepts_compatible_aliases_and_typed_values(train_flag: str) -> None:
    from tools.eval.naval_station_policy_eval import _build_parser

    args = _build_parser().parse_args(
        [
            "--scenario", "s.json", train_flag, "t.json",
            "--seed", "11", "--steps", "16", "--worker_threads", "2",
            "--station_radius_offset_m", "-3.5", "--mode", "offstation_probe",
            "--json_out", "first.json", "--json-out", "last.json",
        ]
    )
    assert (args.scenario, args.train_config) == ("s.json", "t.json")
    assert (args.seed, args.steps, args.worker_threads) == (11, 16, 2)
    assert args.station_radius_offset_m == -3.5
    assert args.mode == "offstation_probe"
    assert args.json_out == "last.json"


@pytest.mark.parametrize(
    "argv",
    [
        ["--scenario", "s.json"],
        ["--train_config", "t.json"],
        ["--scenario", "s.json", "--train_config", "t.json", "--train-config", "other.json"],
        ["--scenario", "s.json", "--train_config", "t.json", "--seed", "not-an-integer"],
        ["--scenario", "s.json", "--train_config", "t.json", "--mode", "unknown"],
    ],
)
def test_parser_rejects_missing_or_conflicting_inputs_and_invalid_values(argv: list[str]) -> None:
    from tools.eval.naval_station_policy_eval import _build_parser

    with pytest.raises(SystemExit) as exc_info:
        _build_parser().parse_args(argv)
    assert exc_info.value.code == 2


def test_plain_file_and_enveloped_outputs_preserve_the_evaluation_payload(tmp_path: Path) -> None:
    command = [
        "tools/eval/naval_station_policy_eval.py",
        "--scenario",
        str(NAVAL_SCENARIO),
        "--train_config",
        str(NAVAL_TRAIN_CONFIG),
        "--steps",
        "32",
        "--seed",
        "20260525",
    ]

    json_out = tmp_path / "report.json"
    plain = _run([*command, "--json_out", str(json_out)])
    enveloped = _run([*command, "--report-envelope"])
    assert plain.returncode == 0, plain.stdout + plain.stderr
    assert enveloped.returncode == 0, enveloped.stdout + enveloped.stderr
    payload = json.loads(plain.stdout)
    assert json.loads(json_out.read_text(encoding="utf-8")) == payload
    assert "envelope_schema_version" not in payload
    assert payload["passed"] is True
    assert payload["executed_steps"] == 32
    envelope = json.loads(enveloped.stdout)
    assert envelope["tool_id"] == "tools.eval.naval_station_policy_eval"
    assert envelope["envelope_schema_version"] == "1"
    assert envelope["payload"] == payload
