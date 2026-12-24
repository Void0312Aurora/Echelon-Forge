from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
import pytest

from python.runtime_bootstrap import ensure_repo_imports

ensure_repo_imports()

from python.rl.ground import (
    GroundInfantryNativeEnv,
    GroundInfantryNativeProbe,
    GroundInfantryNativeProbeError,
)
from python.rl.ground.fixture_resources import read_fixture_snapshot
from python.scenario.environment_substrate import _eastern_plain_fixture_data as frozen


_REPO_ROOT = Path(__file__).resolve().parents[2]
_GROUND_FIXTURE = (
    _REPO_ROOT
    / "tests"
    / "scenario"
    / "fixtures"
    / "environment_substrate"
    / "arnis_bundle_v1"
    / "eastern_plain_infantry_phase1"
)


def _interior_landcover_point(code: int, *, radius: int = 2) -> tuple[float, float]:
    """Return a deterministic world point away from a raster-class edge."""

    snapshot = read_fixture_snapshot(_GROUND_FIXTURE, frozen.RASTER_FILES["landcover"][0])
    raster = np.frombuffer(snapshot.data, dtype="u1").reshape(frozen.SHAPE)
    origin_x, origin_y = frozen.ORIGIN_XY_M
    step_x, step_y = frozen.STEP_XY_M
    for row, column in np.argwhere(raster == code):
        row = int(row)
        column = int(column)
        window = raster[
            row - radius : row + radius + 1,
            column - radius : column + radius + 1,
        ]
        if window.shape == (2 * radius + 1, 2 * radius + 1) and np.all(window == code):
            return (
                float(origin_x + column * step_x),
                float(origin_y + row * step_y),
            )
    raise AssertionError(f"fixture has no interior landcover sample for code {code}")


def test_native_ground_gym_adapter_preserves_probe_authority_and_observation() -> None:
    env = GroundInfantryNativeEnv(GroundInfantryNativeProbe.from_fixture(max_steps=2))
    observation, info = env.reset(seed=42)

    assert info["authority"] == "native_probe_only"
    assert info["production_boundary"] == "not_world_batch"
    assert env.action_space.shape == (3,)
    assert tuple(env.action_space.low) == pytest.approx((-1.0, 0.0, 0.0))
    assert tuple(env.action_space.high) == pytest.approx((1.0, 1.0, 1.0))
    assert env.observation_space.contains(observation)

    next_observation, reward, terminated, truncated, step_info = env.step(
        [90.0, 0.5, 1.0, 0.0]
    )
    assert env.observation_space.contains(next_observation)
    assert isinstance(reward, float)
    assert isinstance(terminated, bool)
    assert isinstance(truncated, bool)
    assert step_info["authority"] == "native_probe_only"
    assert len(env.trace) == 2


def test_native_ground_gym_adapter_maps_normalized_action_to_probe_fields() -> None:
    env = GroundInfantryNativeEnv(
        GroundInfantryNativeProbe.from_fixture(max_steps=2)
    )
    env.reset(seed=42)
    _observation, _reward, _terminated, _truncated, info = env.step(
        [0.5, 0.5, 1.0]
    )

    assert info["trace"]["action"] == pytest.approx([90.0, 0.5, 2.0, 0.0])


def test_native_ground_gym_adapter_publishes_finite_observation_bounds() -> None:
    env = GroundInfantryNativeEnv(
        GroundInfantryNativeProbe.from_fixture(max_steps=4)
    )

    for space in env.observation_space.spaces.values():
        assert np.isfinite(space.low).all()
        assert np.isfinite(space.high).all()
    assert float(env.observation_space["terrain"].high[0]) > float(
        env.observation_space["terrain"].low[0]
    )


def test_native_ground_gym_bounds_fail_closed_on_missing_fixed_fixture(tmp_path: Path) -> None:
    probe = GroundInfantryNativeProbe.from_fixture(tmp_path)
    with pytest.raises(GroundInfantryNativeProbeError, match="fixture bounds unavailable"):
        GroundInfantryNativeEnv(probe)


@pytest.mark.parametrize("height_m", [0.0, 317.25, -42.5, 33554432.0, -33554432.0])
def test_native_ground_gym_position_height_uses_source_bounds_through_reset_and_step(
    monkeypatch: pytest.MonkeyPatch, height_m: float
) -> None:
    import ef_py

    from echelon_forge_sdk.composition.byte_facts import RawFileSnapshot
    from python.rl.ground import native_env

    # A constant-height source keeps the native slope/movement behavior fixed.
    # The large signed values expose float32 rounding of the existing 1 m margin.
    elevation = np.full((32, 32), height_m, dtype="<f4")
    landcover = np.full(elevation.shape, 40, dtype="u1")
    snapshot = RawFileSnapshot(_GROUND_FIXTURE / "synthetic-elevation-for-test", elevation.tobytes())

    class ConstantHeightProbe(GroundInfantryNativeProbe):
        def _load_terrain(self, sim) -> None:
            assert ef_py._replace_ground_terrain_for_testing(
                sim, 32, 32, (0.0, 0.0), (1.0, 1.0), snapshot.data, landcover.tobytes()
            )

    # Bounds still use the actual independent extrema calculation. Only the
    # private selected snapshot and literal grid facts are test-owned here.
    monkeypatch.setattr(native_env, "read_fixture_snapshot", lambda _root, _label: snapshot)
    monkeypatch.setattr(native_env.frozen, "SHAPE", elevation.shape)
    monkeypatch.setattr(native_env.frozen, "ORIGIN_XY_M", (0.0, 0.0))
    monkeypatch.setattr(native_env.frozen, "STEP_XY_M", (1.0, 1.0))
    probe = ConstantHeightProbe(
        database_dir=_REPO_ROOT / "examples" / "config" / "database",
        fixture_root=_GROUND_FIXTURE,
        include_field_overlay=False,
        start_xy_m=(10.0, 10.0),
        goal_xy_m=(20.0, 10.0),
        goal_radius_m=1.0,
        max_steps=3,
    )
    env = GroundInfantryNativeEnv(probe)
    position_space = env.observation_space["position_local_enu_m"]
    expected_low = min(height_m, 0.0) - 1.0
    expected_high = max(height_m, 0.0) + 1.0
    actual_low = float(position_space.low[2])
    actual_high = float(position_space.high[2])
    assert math.isfinite(actual_low) and math.isfinite(actual_high)
    assert actual_low <= expected_low
    assert actual_high >= expected_high
    # Tight source-derived bounds rule out a silent fallback to an arbitrary
    # large range. Any widening is at most one representable float32 step.
    assert expected_low - actual_low <= abs(float(np.spacing(np.float32(expected_low))))
    assert actual_high - expected_high <= abs(float(np.spacing(np.float32(expected_high))))

    observation, _info = env.reset(seed=42)
    assert float(observation["position_local_enu_m"][2]) == 0.0
    assert env.observation_space.contains(observation)
    for _ in range(2):
        observation, _reward, _terminated, _truncated, _info = env.step([0.5, 0.5, 0.0])
        assert float(observation["position_local_enu_m"][2]) == pytest.approx(height_m)
        assert float(observation["velocity_local_enu_mps"][2]) == 0.0
        assert env.observation_space.contains(observation)


def test_native_ground_gym_adapter_passes_gymnasium_checker() -> None:
    from gymnasium.utils.env_checker import check_env

    env = GroundInfantryNativeEnv(
        GroundInfantryNativeProbe.from_fixture(max_steps=2)
    )
    check_env(env, skip_render_check=True)


def test_native_ground_probe_map_matrix_exposes_vegetation_cost() -> None:
    cropland = _interior_landcover_point(40)
    tree_cover = _interior_landcover_point(10)

    def rollout(start_xy_m: tuple[float, float], seed: int):
        probe = GroundInfantryNativeProbe.from_fixture(
            start_xy_m=start_xy_m,
            goal_xy_m=(start_xy_m[0] + 1.0, start_xy_m[1]),
            max_speed_mps=1.0,
            time_step_s=1.0,
            max_steps=2,
        )
        observation, _info = probe.reset(seed=seed)
        transition = probe.step([90.0, 1.0, 0.0, 0.0])
        return observation, transition

    crop_observation, crop_transition = rollout(cropland, seed=23)
    tree_observation, tree_transition = rollout(tree_cover, seed=23)

    assert int(crop_observation["terrain"][1]) == 3  # SoftDirt
    assert int(tree_observation["terrain"][1]) == 3  # SoftDirt
    assert tree_observation["terrain"][4] > crop_observation["terrain"][4]
    assert tree_observation["movement_effects"][2] > crop_observation["movement_effects"][2]
    assert tree_observation["movement_effects"][5] < crop_observation["movement_effects"][5]
    assert tree_observation["movement_effects"][7] < crop_observation["movement_effects"][7]
    assert crop_transition.blocked is False
    assert tree_transition.blocked is False
    assert 0.0 < tree_transition.trace["moved_distance_m"] < crop_transition.trace[
        "moved_distance_m"
    ]


def test_native_ground_gym_adapter_reaches_fixed_waypoint() -> None:
    env = GroundInfantryNativeEnv(
        GroundInfantryNativeProbe.from_fixture(
            start_xy_m=(400.0, 100.0),
            goal_xy_m=(410.0, 100.0),
            max_speed_mps=10.0,
            time_step_s=1.0,
            max_steps=4,
        )
    )
    env.reset(seed=7)
    observation, _reward, terminated, truncated, info = env.step([90.0, 1.0, 0.0, 0.0])

    assert terminated is True
    assert truncated is False
    assert info["blocked"] is False
    assert float(observation["mission_state"][2]) <= 5.0
    assert info["termination_reason"] == "waypoint_reached"


def test_native_ground_gym_adapter_advances_fixed_direct_waypoint_sequence() -> None:
    env = GroundInfantryNativeEnv(
        GroundInfantryNativeProbe.from_fixture(
            start_xy_m=(400.0, 100.0),
            waypoints_xy_m=((406.0, 100.0), (412.0, 100.0)),
            max_speed_mps=10.0,
            time_step_s=1.0,
            max_steps=4,
        )
    )
    observation, info = env.reset(seed=7)

    assert info["waypoint_index"] == 0
    assert info["waypoint_count"] == 2
    assert tuple(observation["waypoint_state"]) == pytest.approx((0.0, 2.0))

    observation, _reward, terminated, truncated, info = env.step(
        [90.0, 1.0, 0.0, 0.0]
    )
    assert terminated is False
    assert truncated is False
    assert info["trace"]["waypoint_advanced"] is True
    assert info["trace"]["waypoint_index_before"] == 0
    assert info["trace"]["waypoint_index_after"] == 1
    assert float(observation["waypoint_state"][0]) == pytest.approx(1.0)

    observation, _reward, terminated, truncated, info = env.step(
        [90.0, 1.0, 0.0, 0.0]
    )
    assert terminated is True
    assert truncated is False
    assert info["termination_reason"] == "waypoint_reached"
    assert info["trace"]["waypoint_advanced"] is False
    assert float(observation["waypoint_state"][0]) == pytest.approx(1.0)


def test_native_ground_gym_adapter_accepts_sb3_cpu_smoke_rollout() -> None:
    pytest.importorskip("stable_baselines3")
    from stable_baselines3 import PPO

    env = GroundInfantryNativeEnv(
        GroundInfantryNativeProbe.from_fixture(max_steps=4)
    )
    model = PPO(
        "MultiInputPolicy",
        env,
        n_steps=4,
        batch_size=4,
        learning_rate=1.0e-3,
        seed=42,
        device="cpu",
        verbose=0,
    )
    model.learn(total_timesteps=4)

    assert int(model.num_timesteps) == 4


def test_native_ground_gym_adapter_replay_is_seed_stable() -> None:
    actions = ([90.0, 0.5, 0.0, 0.0], [-90.0, 0.75, 2.0, 0.0])

    def run() -> str:
        env = GroundInfantryNativeEnv(
            GroundInfantryNativeProbe.from_fixture(max_steps=4)
        )
        observation, info = env.reset(seed=11)
        records: list[dict[str, object]] = [
            {
                "observation": {key: value.tolist() for key, value in observation.items()},
                "trace": info["trace"],
            }
        ]
        for action in actions:
            observation, reward, terminated, truncated, info = env.step(action)
            records.append(
                {
                    "observation": {
                        key: value.tolist() for key, value in observation.items()
                    },
                    "reward": reward,
                    "terminated": terminated,
                    "truncated": truncated,
                    "trace": info["trace"],
                }
            )
        return json.dumps(records, sort_keys=True)

    assert run() == run()


def test_native_ground_gym_adapter_reports_max_step_truncation() -> None:
    env = GroundInfantryNativeEnv(
        GroundInfantryNativeProbe.from_fixture(max_steps=1)
    )
    env.reset(seed=13)
    _observation, _reward, terminated, truncated, info = env.step(
        [90.0, 0.0, 0.0, 0.0]
    )

    assert terminated is False
    assert truncated is True
    assert info["termination_reason"] is None
    assert info["truncation_reason"] == "max_steps"
    assert info["trace"]["truncation_reason"] == "max_steps"


def test_native_ground_gym_adapter_reports_blocked_step_truncation() -> None:
    env = GroundInfantryNativeEnv(
        GroundInfantryNativeProbe.from_fixture(
            start_xy_m=(0.0, 100.0),
            goal_xy_m=(100.0, 100.0),
            blocked_step_limit=1,
            max_steps=8,
        )
    )
    env.reset(seed=17)
    _observation, _reward, terminated, truncated, info = env.step(
        [90.0, 1.0, 0.0, 0.0]
    )

    assert terminated is False
    assert truncated is True
    assert info["blocked_reason"] == "water_transition_blocked"
    assert info["truncation_reason"] == "blocked_step_limit"


def test_native_ground_probe_reset_and_step_use_compiled_observation_surfaces() -> None:
    probe = GroundInfantryNativeProbe.from_fixture(max_steps=4)
    observation, info = probe.reset(seed=42)

    assert info["authority"] == "native_probe_only"
    assert info["production_boundary"] == "not_world_batch"
    assert set(observation) == {
        "position_local_enu_m",
        "velocity_local_enu_mps",
        "terrain",
        "terrain_effects",
        "movement_effects",
        "field_semantics",
        "weapon_state",
        "health_state",
        "command_state",
        "mission_state",
        "waypoint_state",
        "state",
    }
    assert len(observation["terrain"]) == 5
    assert len(observation["terrain_effects"]) == 1
    assert math.isfinite(observation["terrain_effects"][0])
    assert observation["terrain_effects"][0] >= 0.0
    assert len(observation["movement_effects"]) == 8
    assert observation["movement_effects"][0] == pytest.approx(observation["terrain"][1])
    assert observation["movement_effects"][3] >= 0.0
    assert observation["movement_effects"][7] >= 0.0
    assert len(observation["field_semantics"]) == 7
    assert len(observation["weapon_state"]) == 8
    assert tuple(observation["health_state"]) == (100.0, 100.0)
    assert len(observation["command_state"]) == 7
    assert observation["command_state"][0] == pytest.approx(0.0)
    assert len(observation["mission_state"]) == 3
    assert observation["mission_state"][2] > 0.0
    assert len(observation["waypoint_state"]) == 2
    assert tuple(observation["waypoint_state"]) == pytest.approx((0.0, 1.0))

    transition = probe.step([90.0, 0.5, 1.0, 0.0])
    assert transition.trace["authority"] == "native_probe_only"
    assert len(transition.trace["transition_observation"]) == 7
    assert transition.trace["transition_observation"][0] == pytest.approx(1.0)
    assert len(transition.trace["transition_effects"]) == 10
    assert transition.trace["transition_effects"][1] == pytest.approx(1.0)
    assert transition.trace["transition_effects"][7] <= transition.trace["transition_effects"][8]
    assert transition.trace["transition_effects"][9] >= 1.0
    assert transition.observation["state"][1] == pytest.approx(1.0)
    assert transition.observation["movement_effects"][6] == pytest.approx(0.65)
    assert transition.observation["position_local_enu_m"] != observation[
        "position_local_enu_m"
    ]


def test_native_ground_probe_fires_once_through_authorized_fixed_contact() -> None:
    probe = GroundInfantryNativeProbe.from_fixture(
        start_xy_m=(400.0, 100.0),
        goal_xy_m=(410.0, 100.0),
        target_xy_m=(450.0, 100.0),
    )
    _observation, _info = probe.reset(seed=29)

    result = probe.fire_from_mission_command()

    assert result.success is True
    assert result.target_entity_id > 0
    assert result.target_damage_after[0] < result.target_damage_before[0]
    assert result.trace["authority"] == "native_probe_only"
    assert result.trace["event"] == "fire_from_mission_command"
    assert result.trace["weapon_after"][2] == pytest.approx(
        result.trace["weapon_before"][2] - 1.0
    )
    assert result.trace["requires"] == ["terrain_line_of_sight"]
    assert "line_of_sight" not in result.trace["does_not_claim"]
    assert "cover" in result.trace["does_not_claim"]

    rejected = probe.fire_from_mission_command()
    assert rejected.success is False
    assert rejected.target_damage_after == result.target_damage_after


def test_native_ground_probe_replay_is_seed_stable() -> None:
    actions = ([90.0, 0.5, 0.0, 0.0], [-90.0, 0.75, 2.0, 0.0])

    def run() -> tuple[dict, ...]:
        probe = GroundInfantryNativeProbe.from_fixture(max_steps=4)
        return probe.replay(actions, seed=7)

    assert json.dumps(run(), sort_keys=True) == json.dumps(run(), sort_keys=True)


def test_native_ground_probe_replay_stops_at_terminal_transition() -> None:
    probe = GroundInfantryNativeProbe.from_fixture(
        start_xy_m=(400.0, 100.0),
        goal_xy_m=(410.0, 100.0),
        max_speed_mps=10.0,
        time_step_s=1.0,
        max_steps=8,
    )

    records = probe.replay(
        ([90.0, 1.0, 0.0, 0.0], [90.0, 1.0, 0.0, 0.0]),
        seed=31,
    )

    assert records[-1]["terminated"] is True
    assert records[-1]["termination_reason"] == "waypoint_reached"
    assert len(records) == 2  # reset plus the first terminal step


def test_native_ground_probe_rejects_held_route_intent() -> None:
    probe = GroundInfantryNativeProbe.from_fixture()
    probe.reset(seed=1)
    with pytest.raises(GroundInfantryNativeProbeError, match="cannot represent route_intent"):
        probe.step([90.0, 1.0, 0.0, 3.0])


def test_native_ground_probe_reports_water_block_from_native_transition() -> None:
    probe = GroundInfantryNativeProbe.from_fixture(
        start_xy_m=(0.0, 100.0),
        goal_xy_m=(100.0, 100.0),
        max_steps=2,
    )
    probe.reset(seed=3)
    transition = probe.step([90.0, 1.0, 0.0, 0.0])

    assert transition.blocked is True
    assert transition.blocked_reason == "water_transition_blocked"
    assert transition.trace["transition_observation"][3] == pytest.approx(1.0)


def test_native_ground_probe_preflights_direct_sequence_and_reports_water_segment() -> None:
    probe = GroundInfantryNativeProbe.from_fixture(
        start_xy_m=(-200.0, 100.0),
        goal_xy_m=(200.0, 100.0),
    )
    _observation, info = probe.reset(seed=19)

    validation = info["route_validation"]
    assert validation["authority"] == "native_probe_only"
    assert validation["route_boundary"] == "fixed_direct_sequence_validation"
    assert validation["passable"] is False
    assert validation["segment_count"] == 1
    assert validation["blocked_segment_index"] == 0
    assert validation["blocked_reason"] == "water_transition_blocked"
    assert validation["total_distance_m"] == pytest.approx(400.0)
    assert validation["segment_observations"][0][3] == pytest.approx(1.0)
    assert len(validation["segment_movement_observations"]) == 1
    assert validation["segment_movement_observations"][0][3] == pytest.approx(1.0)

    replayed = probe.validate_waypoint_sequence().as_dict()
    assert replayed == validation


def test_native_ground_probe_preflights_declared_bridge_sequence_as_passable() -> None:
    probe = GroundInfantryNativeProbe.from_fixture(
        start_xy_m=(-200.0, 0.0),
        goal_xy_m=(200.0, 0.0),
    )
    _observation, info = probe.reset(seed=19)

    validation = info["route_validation"]
    assert validation["passable"] is True
    assert validation["segment_count"] == 1
    assert validation["blocked_segment_index"] is None
    assert validation["blocked_reason"] is None
    assert validation["segment_observations"][0][5] == pytest.approx(1.0)
    assert validation["segment_movement_observations"][0][5] == pytest.approx(1.0)
