"""Focused world-batch typed-observation admission and parity tests.

The pilot's spec data source is the pure Python static declaration in
``python/rl/runtime/world_batch/typed_observation_view.py``
(``maintained_observation_view_spec``); the retired C++
``RuntimeFacade.describe_maintained_observation_view`` export only mirrored
those constants, so these gates now exercise the static declaration plus the
fail-closed admission seam directly.
"""

from __future__ import annotations

import dataclasses
import json
import tempfile
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from python.runtime_bootstrap import ensure_repo_imports


ensure_repo_imports()

from gym_envs import observation_view  # noqa: E402
import python.rl.runtime.world_batch.adapter as adapter_module  # noqa: E402
import python.rl.runtime.world_batch._vec_env_support as vec_env_support  # noqa: E402
import python.rl.runtime.world_batch.observation_batching as observation_batching  # noqa: E402
from python.rl.runtime.world_batch.adapter import RuntimeFacadeAdapter  # noqa: E402
from python.rl.runtime.world_batch.typed_observation_view import (  # noqa: E402
    maintained_observation_view_spec,
)
from tests.support._world_batch_vec_env_test_support import (  # noqa: E402
    _inline_vec_env_scenario,
)

try:  # The real parity test is optional when the RL environment extras are absent.
    from python.rl.runtime.world_batch.vec_env import WorldBatchVecEnv  # noqa: E402
except ModuleNotFoundError:  # pragma: no cover - exercised by minimal CI envs
    WorldBatchVecEnv = None

try:
    from python.rl.runtime.cooperative_world_batch_vec_env import CooperativeWorldBatchVecEnv  # noqa: E402
except ModuleNotFoundError:  # pragma: no cover - exercised by minimal CI envs
    CooperativeWorldBatchVecEnv = None


def _valid_spec():
    return maintained_observation_view_spec()


def test_default_off_leaves_spec_unset_and_has_no_post_construction_enable() -> None:
    adapter = RuntimeFacadeAdapter(1)

    assert adapter.typed_observation_view_spec is None
    assert not hasattr(adapter, "enable_typed_observation_view")


def test_opt_in_admits_the_static_declaration_exactly_once() -> None:
    adapter = RuntimeFacadeAdapter(1, use_typed_observation_view=True)

    spec = adapter.typed_observation_view_spec
    assert spec is not None
    assert spec == _valid_spec()
    assert adapter.typed_observation_view_spec is spec


@pytest.mark.parametrize(
    ("field", "value", "needle"),
    [
        ("view_id", "gym_envs.other_view", "view_id"),
        ("schema_version", "2.0", "schema_version"),
        ("schema_version", "1", "schema_version"),
        ("information_layer_produced", ("Decision Belief",), "information_layer_produced"),
        ("information_layer_consumed", ("World Truth",), "information_layer_consumed"),
        ("semantic_stage", ("P2 TaskingIntent",), "semantic_stage"),
    ],
)
def test_opt_in_structural_admission_fails_closed(
    field: str,
    value: object,
    needle: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tampered = dataclasses.replace(_valid_spec(), **{field: value})
    monkeypatch.setattr(
        adapter_module, "maintained_observation_view_spec", lambda: tampered
    )
    with pytest.raises(RuntimeError, match=needle):
        RuntimeFacadeAdapter(1, use_typed_observation_view=True)


@pytest.mark.parametrize("field", ["required_fields", "optional_fields"])
def test_nonempty_field_catalogue_is_not_a_wildcard_and_fails_closed(
    field: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tampered = dataclasses.replace(_valid_spec(), **{field: ("own_ship.x",)})
    monkeypatch.setattr(
        adapter_module, "maintained_observation_view_spec", lambda: tampered
    )
    with pytest.raises(RuntimeError, match=f"{field}.*structural-only"):
        RuntimeFacadeAdapter(1, use_typed_observation_view=True)


def test_c3_and_c20_pass_opaque_truth_to_compiled_kernels_and_use_reader() -> None:
    truth = object()
    inst = SimpleNamespace(alt_baro=100.0)
    reader_calls: list[tuple[object, str]] = []

    def read_field(value: object, field: str) -> float:
        reader_calls.append((value, field))
        return 12.5 if field == "x" else -3.25

    class _Loader:
        def _build_mission_observation_runtime_inputs(self, _mode, *, truth, inst):
            return {"truth": truth, "inst": inst}

        def get_ils_observation(self, x, y, altitude):
            assert (x, y, altitude) == (12.5, -3.25, 100.0)
            return np.zeros((4,), dtype=np.float32)

    state = SimpleNamespace(loader=_Loader(), last_truth=truth, last_inst=inst)
    captured: dict[str, object] = {}

    def fake_batch_kernel(inst_batch, truth_batch, *_args):
        captured["batch_truth"] = truth_batch[0]
        return (
            np.ones((1, 2), dtype=np.float32),
            np.ones((1, 2), dtype=np.float32),
            np.ones((1, 2), dtype=np.float32),
            np.ones((1, 2), dtype=np.float32),
        )

    original_batch_kernel = observation_batching.ef_py.compute_execution_observation_batch_numpy
    observation_batching.ef_py.compute_execution_observation_batch_numpy = fake_batch_kernel
    try:
        result = observation_batching.compute_execution_observation_batch(
            states=[state],
            mission_obs_mode="basic",
            max_contacts=2,
            max_rwr=2,
            backend="compiled",
            observation_view_spec=_valid_spec(),
            own_ship_field_reader=read_field,
        )
    finally:
        observation_batching.ef_py.compute_execution_observation_batch_numpy = original_batch_kernel

    assert reader_calls == [(truth, "x"), (truth, "y")]
    assert captured["batch_truth"] is truth
    assert result.truth_batch[0] is truth

    captured_runtime: dict[str, object] = {}

    def fake_runtime_kernel(_inst, runtime_truth, *_args):
        captured_runtime["truth"] = runtime_truth
        return np.ones((2,), dtype=np.float32), [], []

    original_runtime_kernel = vec_env_support.ef_py.compute_execution_observation_runtime_numpy
    vec_env_support.ef_py.compute_execution_observation_runtime_numpy = fake_runtime_kernel
    try:
        vector = vec_env_support._execution_instrument_vector(
            _Loader(),
            truth,
            inst,
            max_contacts=2,
            max_rwr=2,
            observation_view_spec=_valid_spec(),
            own_ship_field_reader=read_field,
        )
    finally:
        vec_env_support.ef_py.compute_execution_observation_runtime_numpy = original_runtime_kernel

    assert captured_runtime["truth"] is truth
    assert vector.dtype == np.float32
    assert reader_calls[-2:] == [(truth, "x"), (truth, "y")]


@pytest.mark.parametrize(
    "env_type", [WorldBatchVecEnv, CooperativeWorldBatchVecEnv],
    ids=["world_batch", "cooperative"],
)
def test_cached_builders_resolve_the_live_declared_view_owner(
    env_type, monkeypatch: pytest.MonkeyPatch,
) -> None:
    if env_type is None:
        pytest.skip("optional RL VecEnv dependencies are unavailable")
    truth = object()  # Any direct x/y attribute read must fail.
    inst = SimpleNamespace(alt_baro=100.0)
    owner_calls: list[tuple[object, str]] = []
    ils_sentinel = np.asarray([13.5, -5.25, 10.0, 15.75], dtype=np.float32)

    class _Loader:
        mission_cmd = {"tasking_profile": "air"}

        def _python_owned_mission_observation_mode(self, _mode):
            return False

        def _build_mission_observation_runtime_inputs(self, _mode, *, truth, inst):
            return {"truth": truth, "inst": inst}

        def get_ils_observation(self, x, y, altitude):
            assert (x, y, altitude) == (12.5, -3.25, 100.0)
            return [x + 1.0, y - 2.0, altitude / 10.0, x - y]

    state = SimpleNamespace(
        loader=_Loader(), last_truth=truth, last_inst=inst, last_action=None,
    )
    # Run the real production cached builders, without native world setup.
    env = object.__new__(env_type)
    env.__dict__.update(
        num_envs=1, num_slots=1, _handles=[state], _slots=[state],
        include_visual=False, include_proprio=False, include_ew_state=False,
        temporal_history_len=1, batch_observation_backend="compiled",
        mission_obs_mode="basic", max_contacts=1, max_rwr=1,
        execution_step_batch_prepare=False, _policy_torch_bridge_enabled=False,
        _runtime_adapter=SimpleNamespace(typed_observation_view_spec=_valid_spec()),
        action_space=SimpleNamespace(shape=(17,)),
    )
    provider = (
        WorldBatchVecEnv._observation_own_ship_field_reader
        if env_type is WorldBatchVecEnv
        else CooperativeWorldBatchVecEnv._observation_own_ship_field_reader
    )
    assert env._observation_own_ship_field_reader is provider

    def checked_batch(**kwargs):
        assert kwargs["own_ship_field_reader"] is provider
        return observation_batching.compute_execution_observation_batch(**kwargs)

    monkeypatch.setattr(
        f"{env_type._build_observations_from_cached_state.__module__}.compute_execution_observation_batch",
        checked_batch,
    )

    def patched_owner(value, field):
        owner_calls.append((value, field))
        return {"x": 12.5, "y": -3.25}[field]

    # Patch after capturing the actual provider: import-time leaf binding must fail.
    monkeypatch.setattr(observation_view, "own_ship_attr", patched_owner)
    kernel_truth: list[object] = []

    def fake_kernel(inst_batch, truth_batch, _inputs, ils_batch, *_args):
        assert inst_batch[0] is inst
        kernel_truth.extend(truth_batch)
        np.testing.assert_array_equal(ils_batch, ils_sentinel[None, :])
        return (
            np.ones((1, 2), dtype=np.float32),
            np.zeros((1, 1, 5), dtype=np.float32),
            np.zeros((1, 1, 4), dtype=np.float32),
            ils_batch.copy(),
        )

    monkeypatch.setattr(
        observation_batching.ef_py, "compute_execution_observation_batch_numpy", fake_kernel,
    )
    result = env._build_observations_from_cached_state([0])

    assert owner_calls == [(truth, "x"), (truth, "y")]
    assert len(kernel_truth) == 1 and kernel_truth[0] is truth
    assert len(result) == 1
    np.testing.assert_array_equal(result[0]["mission"], ils_sentinel)


def test_c20_post_launch_assessment_forwards_the_live_declared_view_reader(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    if WorldBatchVecEnv is None:
        pytest.skip("optional RL VecEnv dependencies are unavailable")
    truth = object()  # Any direct x/y attribute read must fail.
    inst = SimpleNamespace(alt_baro=100.0)
    owner_calls: list[tuple[object, str]] = []
    reward_calls: list[float] = []
    ils_sentinel = (13.5, -5.25, 10.0, 15.75)

    class _Loader:
        scenario_data = {"environment": {"time_step": 0.05}}

        def get_ils_observation(self, x, y, altitude):
            assert (x, y, altitude) == (12.5, -3.25, 100.0)
            return [x + 1.0, y - 2.0, altitude / 10.0, x - y]

        def update_behaviors(self, *_args, **_kwargs):
            pass

    handle = SimpleNamespace(
        loader=_Loader(), agent_id=1, steps=0, max_steps=10,
        last_truth=None, last_inst=inst,
    )
    # Keep the assessment loop, action/limit logic and C20 helper real; omit world setup.
    env = object.__new__(WorldBatchVecEnv)
    env.__dict__.update(
        _handles=[handle], action_mode="air_combat_hybrid_v1",
        action_space=SimpleNamespace(shape=(12,), low=-1.0, high=1.0),
        air_combat_post_launch_assessment_max_steps=1,
        air_combat_post_launch_assessment_timeout_s=0.0,
        air_combat_post_launch_assessment_blue_throttle=0.65,
        air_combat_post_launch_assessment_gamma=0.5, max_contacts=2, max_rwr=3,
        _runtime_adapter=SimpleNamespace(
            typed_observation_view_spec=_valid_spec(),
            set_pilot_actions_batch=lambda _assignments: None,
            step_worlds=lambda _indices: None, get_time_step=lambda _idx: 0.05,
        ),
        _read_truth_and_inst_batch=lambda _indices: ([0], [truth], [inst]),
        _sync_command_chain_batch=lambda _indices: None,
        _build_observation_from_cached_state=lambda _idx: {},
    )
    provider = WorldBatchVecEnv._observation_own_ship_field_reader
    assert env._observation_own_ship_field_reader is provider
    assessment_module = env._run_air_combat_post_launch_assessment.__module__

    def checked_vector(*args, **kwargs):
        assert kwargs.get("own_ship_field_reader") is provider
        assert kwargs["observation_view_spec"] is env._runtime_adapter.typed_observation_view_spec
        return vec_env_support._execution_instrument_vector(*args, **kwargs)

    monkeypatch.setattr(f"{assessment_module}._execution_instrument_vector", checked_vector)

    def patched_owner(value, field):
        owner_calls.append((value, field))
        return {"x": 12.5, "y": -3.25}[field]

    # Capture the production provider before patching its declared owner, as in C3.
    monkeypatch.setattr(observation_view, "own_ship_attr", patched_owner)

    def fake_kernel(inst_value, truth_value, *args):
        assert inst_value is inst and truth_value is truth
        assert args == (*ils_sentinel, 2, 3)
        return np.asarray(args[:4], dtype=np.float64) * 2.0 + 1.0, [], []

    monkeypatch.setattr(
        vec_env_support.ef_py, "compute_execution_observation_runtime_numpy", fake_kernel,
    )

    def checked_reward(loader, *, obs, truth, inst_state, **_kwargs):
        assert truth is handle.last_truth and inst_state is inst
        vector = obs["instruments"]
        assert vector.dtype == np.float32
        np.testing.assert_array_equal(vector, [28.0, -9.5, 21.0, 32.5])
        reward_calls.append(float(vector[0]))
        loader.last_reward_breakdown = {"air_combat_target_hit": float(vector[0])}
        return 0.0, True, False, "assessed"

    monkeypatch.setattr(f"{assessment_module}._compute_loader_step_outcome", checked_reward)
    _obs, reward, terminated, truncated, status, info = env._run_air_combat_post_launch_assessment(
        0, obs={}, reward=1.0, terminated=False, truncated=False, mission_status=None,
    )

    assert owner_calls == [(truth, "x"), (truth, "y")]
    assert reward_calls == [28.0]
    assert reward == 15.0  # Original reward plus gamma * the kernel-derived consequence.
    assert terminated and not truncated and status == "assessed"
    assert handle.steps == info["post_launch_assessment_steps"] == 1


def test_c3_opt_in_and_default_off_observations_are_exactly_equal() -> None:
    if WorldBatchVecEnv is None:
        pytest.skip("optional RL VecEnv dependencies are unavailable")
    with tempfile.TemporaryDirectory() as tmpdir:
        scenario_path = Path(tmpdir) / "inline_scenario.json"
        scenario_path.write_text(json.dumps(_inline_vec_env_scenario()), encoding="utf-8")
        default_env = WorldBatchVecEnv(
            scenario_path=str(scenario_path),
            n_envs=1,
            include_visual=False,
            include_proprio=False,
            use_typed_observation_view=False,
        )
        typed_env = WorldBatchVecEnv(
            scenario_path=str(scenario_path),
            n_envs=1,
            include_visual=False,
            include_proprio=False,
            use_typed_observation_view=True,
        )
        try:
            default_env.seed(123)
            typed_env.seed(123)
            default_obs = default_env.reset()
            typed_obs = typed_env.reset()
            for key in default_obs:
                assert np.array_equal(default_obs[key], typed_obs[key]), key

            action = np.zeros((1, 17), dtype=np.float32)
            default_obs, default_reward, default_done, _ = default_env.step(action)
            typed_obs, typed_reward, typed_done, _ = typed_env.step(action)
            for key in default_obs:
                assert np.array_equal(default_obs[key], typed_obs[key]), key
            assert np.array_equal(default_reward, typed_reward)
            assert np.array_equal(default_done, typed_done)
        finally:
            default_env.close()
            typed_env.close()
