from __future__ import annotations

from examples.viz.runtime.viz_session import (
  CRUISE_NAV_REFRESH_DISTANCE_M,
  NAVAL_TASKING_PROFILE_ALIASES,
  _is_ground_tasking_profile,
  _maybe_refresh_cruise_nav_data,
  _scenario_tasking_profile,
)


def test_ground_tasking_profiles_suppress_cruise_marker_fallback_aliases() -> None:
  for alias in ("ground", "land", "army"):
    assert _is_ground_tasking_profile(alias)

  assert not _is_ground_tasking_profile("air")
  assert not _is_ground_tasking_profile("naval")
  assert NAVAL_TASKING_PROFILE_ALIASES == {"naval", "navy", "maritime"}


def test_scenario_tasking_profile_resolution_prefers_explicit_top_level_profile() -> None:
  scenario_data = {
    "tasking_profile": "ground",
    "mission_command": {"tasking_profile": "air"},
    "task_order": {"tasking_profile": "naval"},
  }

  assert _scenario_tasking_profile(scenario_data) == "ground"


def test_scenario_tasking_profile_resolution_falls_back_to_nested_profiles() -> None:
  assert _scenario_tasking_profile({"mission_command": {"tasking_profile": "land"}}) == "land"
  assert _scenario_tasking_profile({"task_order": {"tasking_profile": "army"}}) == "army"


def test_cruise_nav_markers_suppress_redundant_emits_and_refresh_after_movement() -> None:
  nav0, origin0 = _maybe_refresh_cruise_nav_data(
    None,
    None,
    pos=(0.0, 0.0, 5000.0),
    cmd_code=2,
    target_heading=90.0,
    target_altitude=5000.0,
    target_speed=220.0,
    action_mode="full",
  )
  assert nav0 is not None
  assert origin0 == (0.0, 0.0)
  assert [m["name"] for m in nav0["markers"]] == [f"CRUISE_{i}" for i in range(1, 6)]
  assert round(nav0["markers"][0]["x"], 3) == 2000.0
  assert round(nav0["markers"][4]["x"], 3) == 10000.0

  # Small displacement below threshold with unchanged cruise command suppresses redundant emit.
  nav_small, origin_small = _maybe_refresh_cruise_nav_data(
    nav0,
    origin0,
    pos=(CRUISE_NAV_REFRESH_DISTANCE_M * 0.25, 0.0, 5000.0),
    cmd_code=2,
    target_heading=90.0,
    target_altitude=5000.0,
    target_speed=220.0,
    action_mode="full",
  )
  assert nav_small is None
  assert origin_small == (0.0, 0.0)

  # Advancing past the movement threshold under the unchanged cruise command advances markers.
  advance_m = CRUISE_NAV_REFRESH_DISTANCE_M + 100.0
  nav_moved, origin_moved = _maybe_refresh_cruise_nav_data(
    nav0,
    origin_small,
    pos=(advance_m, 0.0, 5000.0),
    cmd_code=2,
    target_heading=90.0,
    target_altitude=5000.0,
    target_speed=220.0,
    action_mode="full",
  )
  assert nav_moved is not None
  assert origin_moved == (advance_m, 0.0)
  assert round(nav_moved["markers"][0]["x"], 3) == round(advance_m + 2000.0, 3)
  assert round(nav_moved["markers"][4]["x"], 3) == round(advance_m + 10000.0, 3)

  # Command change refreshes immediately even at zero displacement.
  nav_turned, origin_turned = _maybe_refresh_cruise_nav_data(
    nav_moved,
    origin_moved,
    pos=(advance_m, 0.0, 5000.0),
    cmd_code=2,
    target_heading=0.0,
    target_altitude=5000.0,
    target_speed=220.0,
    action_mode="full",
  )
  assert nav_turned is not None
  assert origin_turned == (advance_m, 0.0)
  assert round(nav_turned["markers"][0]["x"], 3) == round(advance_m, 3)
  assert round(nav_turned["markers"][0]["y"], 3) == 2000.0
