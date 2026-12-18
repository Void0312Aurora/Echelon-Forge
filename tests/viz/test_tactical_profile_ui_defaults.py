from __future__ import annotations

import json
from pathlib import Path

from examples.viz.app.profile_loader import _normalize_ui_defaults, load_viz_profile


def test_viz_profile_loader_accepts_tactical_workspace_and_layer_defaults(tmp_path: Path) -> None:
  profile_path = tmp_path / "tracks_profile.json"
  profile_path.write_text(
    json.dumps(
      {
        "name": "Tracks Profile",
        "scenario": "scenarios/ground/ground_platoon_tasking_smoke_v1.json",
        "ui": {
          "presentation_mode": "map",
          "camera_mode": "free",
          "focus_unit": "Blue_Lead",
          "tactical_zoom": 1.4,
          "tactical_workspace": "tracks",
          "map_only": "true",
          "tactical_layers": {
            "environment": False,
            "route": False,
            "trails": True,
            "tracks": True,
            "sensor_rings": True,
            "datalinks": True,
            "weapons": False,
          },
        },
      }
    ),
    encoding="utf-8",
  )

  profile = load_viz_profile(str(profile_path), roots=[str(tmp_path)])

  assert profile["ui_defaults"] == {
    "presentation_mode": "MAP",
    "camera_mode": "FREE",
    "focus_unit": "Blue_Lead",
    "tactical_workspace": "tracks",
    "map_only": True,
    "tactical_layers": {
      "environment": False,
      "route": False,
      "trails": True,
      "tracks": True,
      "sensorRings": True,
      "datalinks": True,
      "weapons": False,
    },
    "tactical_zoom": 1.4,
  }
  assert profile["summary"]["ui_defaults"] == profile["ui_defaults"]


def test_viz_profile_loader_filters_unknown_tactical_ui_defaults() -> None:
  defaults = _normalize_ui_defaults(
    {
      "presentation_mode": "dashboard",
      "camera_mode": "orbit",
      "tactical_workspace": "not-a-workspace",
      "map_only": "disabled",
      "tactical_layers": {
        "sensor-rings": "on",
        "links": "0",
        "unknown_layer": True,
        "weapons": "definitely",
      },
    }
  )

  assert defaults == {
    "map_only": False,
    "tactical_layers": {
      "sensorRings": True,
      "datalinks": False,
    }
  }


def test_viz_profile_fixtures_expose_tactical_defaults_and_current_naval_action_mode() -> None:
  air_profile = load_viz_profile(
    "examples/viz/profiles/air_combat_1v1_stage0_forced_fire_debug.json"
  )
  naval_profile = load_viz_profile(
    "examples/viz/profiles/naval_ddg51_contact_report_debug.json"
  )
  closing_profile = load_viz_profile(
    "examples/viz/profiles/naval_ddg51_closing_contact_debug.json"
  )

  assert air_profile["ui_defaults"]["tactical_workspace"] == "cop"
  assert air_profile["ui_defaults"]["tactical_layers"]["sensorRings"] is True
  assert air_profile["ui_defaults"]["tactical_layers"]["weapons"] is True

  assert naval_profile["session_overrides"]["action_mode"] == "naval_station3"
  assert naval_profile["ui_defaults"]["tactical_workspace"] == "tracks"
  assert naval_profile["ui_defaults"]["tactical_layers"] == {
    "environment": False,
    "route": False,
    "trails": True,
    "tracks": True,
    "sensorRings": True,
    "datalinks": True,
    "weapons": False,
  }
  assert closing_profile["session_overrides"]["action_mode"] == "naval_station3"


def test_frozen_scene_profile_selects_owner_snapshot_and_retires_bundle_input(tmp_path: Path) -> None:
  import pytest

  from examples.viz.runtime.scene_geometry import load_scene_geometry_payload

  profile = load_viz_profile("examples/viz/profiles/ground_chicago_environment_debug.json")
  assert profile["scene_geometry_snapshot"] == "chicago_river"
  assert profile["summary"]["scene_geometry_snapshot"] == "chicago_river"
  assert "environment_bundle" not in profile
  assert load_scene_geometry_payload(profile["scene_geometry_snapshot"])["evidence"]["display_only"] is True

  legacy = tmp_path / "legacy.json"
  legacy.write_text(
    json.dumps({
      "scenario": "scenarios/ground/ground_platoon_tasking_smoke_v1.json",
      "environment_bundle": "old-path",
    }),
    encoding="utf-8",
  )
  with pytest.raises(ValueError, match="environment_bundle is retired"):
    load_viz_profile(str(legacy), roots=[str(tmp_path)])
