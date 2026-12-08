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
