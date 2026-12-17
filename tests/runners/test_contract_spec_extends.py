from __future__ import annotations

import json
from pathlib import Path

import pytest

from python.testing.contracts import common


def _write_json(path: Path, payload: dict[str, object]) -> None:
  path.parent.mkdir(parents=True, exist_ok=True)
  path.write_text(json.dumps(payload), encoding="utf-8")


def test_load_spec_prefers_spec_directory_then_falls_back_to_repo_root(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
  spec_dir = tmp_path / "specs"
  repo_root = tmp_path / "repo"
  spec_path = spec_dir / "child.json"
  local_base = spec_dir / "base.json"
  repo_base = repo_root / "base.json"
  _write_json(local_base, {"base_source": "local"})
  _write_json(repo_base, {"base_source": "repo"})
  _write_json(spec_path, {"extends": "base.json", "child_value": 1})
  monkeypatch.setattr(
    common, "resolve_repo_path", lambda *parts: str(repo_root.joinpath(*parts))
  )

  assert common._load_spec(str(spec_path)) == {
    "base_source": "local",
    "child_value": 1,
  }

  local_base.unlink()

  assert common._load_spec(str(spec_path)) == {
    "base_source": "repo",
    "child_value": 1,
  }


def test_load_spec_deep_merges_dicts_and_replaces_lists(tmp_path: Path) -> None:
  base_path = tmp_path / "base.json"
  spec_path = tmp_path / "child.json"
  _write_json(
    base_path,
    {
      "type": "unit_regression",
      "checks": {
        "shared": {"min": 1, "max": 5},
        "base_only": {"abs_max": 3},
      },
      "values": [1, 2],
    },
  )
  _write_json(
    spec_path,
    {
      "extends": "base.json",
      "checks": {
        "shared": {"max": 4},
        "child_only": {"min": 9},
      },
      "values": [7],
    },
  )

  assert common._load_spec(str(spec_path)) == {
    "type": "unit_regression",
    "checks": {
      "shared": {"min": 1, "max": 4},
      "base_only": {"abs_max": 3},
      "child_only": {"min": 9},
    },
    "values": [7],
  }


def test_load_spec_rejects_extends_cycles(tmp_path: Path) -> None:
  first = tmp_path / "first.json"
  second = tmp_path / "second.json"
  _write_json(first, {"extends": "second.json", "first": True})
  _write_json(second, {"extends": "first.json", "second": True})

  with pytest.raises(ValueError, match="extends cycle"):
    common._load_spec(str(first))


def test_load_spec_allows_four_extends_but_rejects_a_fifth(tmp_path: Path) -> None:
  for index in range(6):
    payload: dict[str, object] = {f"level_{index}": index}
    if index:
      payload["extends"] = f"spec_{index - 1}.json"
    _write_json(tmp_path / f"spec_{index}.json", payload)

  assert common._load_spec(str(tmp_path / "spec_4.json")) == {
    f"level_{index}": index for index in range(5)
  }

  with pytest.raises(ValueError, match="maximum extends depth"):
    common._load_spec(str(tmp_path / "spec_5.json"))


def test_materialize_scenario_patch_keeps_base_bytes_and_order(tmp_path: Path, monkeypatch) -> None:
  base = tmp_path / "scenario.json"
  _write_json(base, {"first": 1, "nested": {"x": True, "y": [1, 2]}, "tail": False})
  original = base.read_bytes()
  monkeypatch.setattr(common, "resolve_repo_path", lambda name: str(tmp_path / name))
  written = []
  monkeypatch.setattr(common, "_write_inline_scenario", lambda value: written.append(value) or "materialized.json")
  assert common._materialize_scenario_path({"scenario_base": "scenario.json", "scenario_patch": {"nested": {"x": 1.0, "y": [9]}, "new": None}}) == ("materialized.json", True)
  assert list(written[0]) == ["first", "nested", "tail", "new"]
  assert written[0] == {"first": 1, "nested": {"x": 1.0, "y": [9]}, "tail": False, "new": None}
  assert type(written[0]["nested"]["x"]) is float
  assert base.read_bytes() == original


def test_kernel_case_scan_uses_real_contract_overlay_before_dispatch(monkeypatch) -> None:
  from python.testing.contracts.unit import kernel

  dispatched = []
  monkeypatch.setattr(kernel, "_run_kernel_flight_contract", lambda case: dispatched.append(case) or (True, "done", {}))
  spec = {"check_kind": "kernel_flight_parameter_scan", "nested": {"keep": True, "replace": [1, 2]}, "tail": False,
          "cases": [{"name": "first", "spec": {"nested": {"replace": [9]}, "new": 1.0}},
                    {"name": "second", "overrides": {"nested": None}}]}
  assert kernel._check_kernel_flight_parameter_scan(spec) == (True, "kernel flight parameter scan passed for 2 case(s)")
  assert dispatched == [
    {"check_kind": "kernel_flight_regression", "nested": {"keep": True, "replace": [9]}, "tail": False, "new": 1.0},
    {"check_kind": "kernel_flight_regression", "nested": None, "tail": False},
  ]
  assert list(dispatched[0]) == ["check_kind", "nested", "tail", "new"]
  assert spec["nested"]["replace"] == [1, 2]
