from __future__ import annotations

from python.scenario.identifiers import stable_ref_id
from python.scenario.mission_config import (
    post_transition_cfg,
    scenario_mission_cfg,
    scenario_task_order_cfg,
)
from python.scenario.normalization import (
    clone_scenario_value,
    normalized_text,
    normalized_unique_texts,
)


def test_shared_text_normalization_preserves_existing_ordering_contract() -> None:
    assert normalized_text("  alpha  ") == "alpha"
    assert normalized_unique_texts([" beta ", "alpha", "beta", "", None]) == ("alpha", "beta")


def test_scenario_clone_is_independent() -> None:
    original = {"nested": [1]}
    clone = clone_scenario_value(original)
    clone["nested"].append(2)
    assert original == {"nested": [1]}


def test_stable_ref_id_is_independent_of_mapping_insertion_order() -> None:
    assert stable_ref_id({"b": 2, "a": 1}) == stable_ref_id({"a": 1, "b": 2})


def test_mission_config_accessors_share_loader_fallback_semantics() -> None:
    class Loader:
        scenario_data = {
            "task_order": {"id": "task"},
            "mission_command": {"post_waypoint_transition": {"mode": "recover"}},
        }
        post_waypoint_transition = None

    loader = Loader()
    assert scenario_task_order_cfg(loader) == {"id": "task"}
    assert scenario_mission_cfg(loader)["post_waypoint_transition"] == {"mode": "recover"}
    assert post_transition_cfg(loader) == {"mode": "recover"}
