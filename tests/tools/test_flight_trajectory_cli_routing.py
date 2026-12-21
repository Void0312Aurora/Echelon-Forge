"""Behavioral routing tests for the Air flight-trajectory diagnostic CLI."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from python.tasking_contracts.air.execution.model import AIR_SCRIPTED_EXECUTION_MODEL_ID
from tools.diagnostics.flight_trajectory import takeoff_to_landing


def _air_obs(*, altitude_agl_m: float = 80.0, command_code: int = 1) -> dict[str, np.ndarray]:
    instruments = np.zeros((31,), dtype=np.float32)
    instruments[0] = 120.0
    instruments[2] = altitude_agl_m
    instruments[3] = altitude_agl_m
    instruments[9] = 90.0
    instruments[30] = 90.0
    return {
        "instruments": instruments,
        "mission": np.asarray([command_code, 90.0, 1000.0, 120.0], dtype=np.float32),
    }


def test_scripted_model_id_resolves_legacy_and_manifest_and_rejects_held(tmp_path: Path) -> None:
    legacy = tmp_path / "legacy.json"
    legacy.write_text(json.dumps({"scenario_name": "legacy_air"}), encoding="utf-8")
    assert takeoff_to_landing._scripted_model_id_for_scenario(str(legacy)) == (
        AIR_SCRIPTED_EXECUTION_MODEL_ID
    )

    declared = tmp_path / "declared.json"
    declared.write_text(
        json.dumps(
            {
                "scripted_capability": {
                    "version": "scripted_capability.v1",
                    "domain": "air",
                    "label": "playable",
                    "model_id": AIR_SCRIPTED_EXECUTION_MODEL_ID,
                    "role_id": "autopilot_controller",
                    "lifecycle": "reset_decide_close",
                    "evidence_refs": ["test:behavioral"],
                    "deferred_claims": [],
                }
            }
        ),
        encoding="utf-8",
    )
    assert takeoff_to_landing._scripted_model_id_for_scenario(str(declared)) == (
        AIR_SCRIPTED_EXECUTION_MODEL_ID
    )

    held = tmp_path / "held.json"
    held.write_text(
        json.dumps(
            {
                "scripted_capability": {
                    "version": "scripted_capability.v1",
                    "domain": "air",
                    "label": "held",
                    "model_id": AIR_SCRIPTED_EXECUTION_MODEL_ID,
                    "role_id": "autopilot_controller",
                    "lifecycle": "reset_decide_close",
                    "evidence_refs": ["test:behavioral"],
                    "deferred_claims": ["pending_gate"],
                }
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="held"):
        takeoff_to_landing._scripted_model_id_for_scenario(str(held))


def test_make_env_keeps_scripted_and_learned_wrapper_routes_separate(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    import python.rl.runtime.simulation_provider as sim_provider

    captured: list[dict] = []
    resolver_calls: list[dict] = []

    class _FakeEnv:
        def __init__(self) -> None:
            self.overrides = None

        def set_randomization_overrides(self, overrides: dict) -> None:
            self.overrides = overrides

    def _fake_create_runtime(**kwargs):
        captured.append(kwargs)
        return _FakeEnv()

    def _fake_resolve_wrapper(cfg):
        resolver_calls.append(dict(cfg))
        return ("SentinelWrapper", {"flag": True})

    monkeypatch.setattr(sim_provider, "create_single_execution_runtime", _fake_create_runtime)
    monkeypatch.setattr(sim_provider, "resolve_execution_wrapper_spec", _fake_resolve_wrapper)

    scenario = tmp_path / "s.json"
    scenario.write_text("{}", encoding="utf-8")

    takeoff_to_landing._make_env(
        scenario_path=str(scenario),
        train_config={"wrapper_class": "IgnoredForScripted"},
        scripted=True,
        zero_randomization=False,
    )
    assert len(resolver_calls) == 0
    assert captured[-1]["wrapper_class"] is None
    assert captured[-1]["wrapper_kwargs"] is None
    assert captured[-1]["env_settings"]["include_visual"] is False

    takeoff_to_landing._make_env(
        scenario_path=str(scenario),
        train_config={"wrapper_class": "LearnedWrapper"},
        scripted=False,
        zero_randomization=False,
    )
    assert len(resolver_calls) == 1
    assert captured[-1]["wrapper_class"] == "SentinelWrapper"
    assert captured[-1]["wrapper_kwargs"] == {"flag": True}


def test_collect_episode_scripted_routes_through_neutral_decision_runtime() -> None:
    obs = _air_obs()
    actions_seen: list[np.ndarray] = []

    class _FakeSim:
        def get_time_step(self) -> float:
            return 0.05

        def get_unit_position(self, _agent_id: str) -> list[float]:
            return [100.0 * len(actions_seen), 0.0, 80.0]

        def get_instrument_state(self, _agent_id: str):
            return SimpleNamespace(ias=120.0, ground_speed=120.0, alt_radar=80.0)

    class _FakeEnv:
        def __init__(self) -> None:
            self.action_space = SimpleNamespace(shape=(17,))
            self.unwrapped = SimpleNamespace(
                agent_id="Blue_F16",
                sim=_FakeSim(),
                loader=SimpleNamespace(
                    mission_phase_name="scramble",
                    ils_beacons=[],
                    waypoints=[],
                    waypoint_idx=0,
                    mission_cmd={"command_code": 1, "_waypoint_template_idx": 0},
                    world_yaw_deg=0.0,
                    scenario_name="unit_air_route",
                    scenario_data={},
                ),
            )

        def reset(self, *, seed: int):
            assert seed == 7
            return obs, {}

        def step(self, action):
            arr = np.asarray(action, dtype=np.float32)
            actions_seen.append(arr)
            return obs, 0.0, False, False, {}

    result = takeoff_to_landing._collect_episode(
        env=_FakeEnv(),
        model=None,
        scripted=True,
        seed=7,
        max_steps=2,
        zero_randomization=False,
        scenario_path="",
    )
    summary = result["summary"]
    assert summary.mode == "scripted"
    assert summary.steps == 2
    assert summary.scripted_runtime_decisions == 2
    assert summary.scripted_runtime_holds == 0
    assert summary.scripted_runtime_identity == (
        f"Blue_F16:{AIR_SCRIPTED_EXECUTION_MODEL_ID}:seed=7:reset=1"
    )
    assert len(actions_seen) == 2
    for action in actions_seen:
        assert action.shape == (17,)
        assert np.all(np.isfinite(action))
