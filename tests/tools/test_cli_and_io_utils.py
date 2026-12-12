"""Unit tests for shared CLI argument and JSON/CSV I/O helpers under tools/."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from tools.cli_args import (
    add_dual_option,
    add_json_out_arg,
    add_model_load_args,
    add_probe_run_args,
    build_mode_dispatch_parser,
    dispatch_mode_module,
    extract_mode,
    strip_mode_args,
)
from tools.io_utils import load_json_config, write_csv_rows, write_json_output


def test_dual_option_supports_underscore_and_hyphen_and_required_exclusivity() -> None:
    parser = argparse.ArgumentParser()
    add_dual_option(parser, "max_steps", type=int, required=True)
    add_json_out_arg(parser)

    assert parser.parse_args(["--max_steps", "12"]).max_steps == 12
    assert parser.parse_args(["--max-steps", "34", "--json-out", "out.json"]).max_steps == 34
    assert parser.parse_args(["--max-steps", "34", "--json-out", "out.json"]).json_out == "out.json"
    with pytest.raises(SystemExit):
        parser.parse_args([])
    with pytest.raises(SystemExit):
        parser.parse_args(["--max_steps", "1", "--max-steps", "2"])


def test_probe_run_and_model_load_arg_groups_reject_unknown_names() -> None:
    parser = argparse.ArgumentParser()
    add_probe_run_args(
        parser,
        include=("scenario", "episodes", "seed", "max_steps"),
        defaults={"episodes": 3, "seed": 7, "max_steps": 50},
        required={"scenario": True},
    )
    add_model_load_args(
        parser,
        include=("train_config", "model", "algo", "device"),
        defaults={"algo": "auto", "device": "cpu"},
        choices={"algo": ("auto", "PPO")},
    )
    args = parser.parse_args(["--scenario", "s.json", "--train-config", "cfg.json", "--algo", "PPO"])
    assert args.scenario == "s.json"
    assert args.train_config == "cfg.json"
    assert args.episodes == 3
    assert args.seed == 7
    assert args.max_steps == 50
    assert args.algo == "PPO"
    assert args.device == "cpu"

    with pytest.raises(ValueError, match="unknown argument"):
        add_probe_run_args(parser, include=("bogus",))


def test_mode_extraction_stripping_and_dispatch() -> None:
    modes = ("single", "cooperative")
    assert extract_mode(["--mode", "COOPERATIVE"], valid_modes=modes, case_insensitive=True) == "cooperative"
    assert extract_mode(["--mode=single", "--foo", "1"], valid_modes=modes) == "single"
    assert extract_mode(["--mode", "unknown"], valid_modes=modes, default="single") == "single"
    assert extract_mode(["--foo", "1"], valid_modes=modes, default=None) is None
    assert strip_mode_args(["--mode", "single", "--a", "1", "--mode=x", "--b"]) == ["--a", "1", "--b"]

    parser = build_mode_dispatch_parser(
        description="demo",
        valid_modes=modes,
        default="single",
        epilog="epilog",
    )
    assert parser.parse_args([]).mode == "single"

    seen: list[str] = []

    def fake_main() -> int:
        seen.extend(sys.argv[1:])
        return 7

    rc = dispatch_mode_module(
        ["--mode", "cooperative", "--steps", "5"],
        modules={"single": SimpleNamespace(main=lambda: 0), "cooperative": SimpleNamespace(main=fake_main)},
        default="single",
    )
    assert rc == 7
    assert seen == ["--steps", "5"]


def test_io_utils_json_and_csv_contracts(tmp_path: Path) -> None:
    cfg_path = tmp_path / "cfg.json"
    cfg_path.write_text('{"a": 1}\n', encoding="utf-8")
    assert load_json_config(cfg_path) == {"a": 1}

    list_path = tmp_path / "list.json"
    list_path.write_text("[1, 2]\n", encoding="utf-8")
    with pytest.raises(TypeError, match="expected dict JSON"):
        load_json_config(list_path)

    write_json_output("", {"ignored": True})
    out_json = tmp_path / "nested" / "report.json"
    write_json_output(out_json, {"b": 2, "a": 1}, sort_keys=True)
    assert json.loads(out_json.read_text(encoding="utf-8")) == {"a": 1, "b": 2}

    empty_csv = tmp_path / "empty.csv"
    write_csv_rows(empty_csv, [])
    assert not empty_csv.exists()

    out_csv = tmp_path / "nested" / "rows.csv"
    write_csv_rows(out_csv, [{"first": 1, "second": "x"}, {"second": "y", "third": 3}])
    lines = out_csv.read_text(encoding="utf-8").splitlines()
    assert lines == ["first,second,third", "1,x,", ",y,3"]
