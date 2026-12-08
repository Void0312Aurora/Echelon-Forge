"""Real native setup faults through Python and the maintained facade."""

from __future__ import annotations

import os
from pathlib import Path
import subprocess
from types import SimpleNamespace

import pytest

from python.runtime_bootstrap import ensure_repo_imports

from python.tasking_contracts.failure_domains import (
    BatchResult,
    RecoveryAdmission,
    WorldState,
    project_host_fault,
    project_native_batch_fault,
)


@pytest.fixture(scope="module", autouse=True)
def native_bindings():
    global ef_py, RuntimeFacadeAdapter

    ensure_repo_imports()
    import ef_py
    from python.rl.runtime.world_batch.adapter import RuntimeFacadeAdapter


@pytest.mark.parametrize("world_count", [3, 4])
@pytest.mark.parametrize("worker_threads", [1, 2, 4])
def test_native_partial_setup_failure_is_fenced_and_projects_unknown(world_count, worker_threads):
    runtime = ef_py.WorldBatchRuntime(world_count)
    runtime.set_worker_threads(worker_threads)
    runtime.apply_world_setup_batch([11], [], [], [], [], [0.2])
    request = ef_py.WorldTerrainAssignment()
    request.world_index = 1
    request.terrain_type = "qualification.invalid_terrain"
    with pytest.raises(ValueError, match="Unknown terrain_type"):
        runtime.apply_world_setup_batch([23], [request], [], [], [], [0.1])
    assert not runtime.batch_healthy()
    assert not runtime.batch_requires_host_recreate()
    assert "Unknown terrain_type" in runtime.batch_failure_reason()
    # The affected world changed timestep before terrain selection failed.
    assert runtime.world_raw_quarantine(1).get_time_step() == 0.1
    with pytest.raises(RuntimeError, match="failed-closed"):
        runtime.step_batch()
    with pytest.raises(RuntimeError, match="failed-closed"):
        runtime.get_agent_observations_batch([])
    outcome = project_native_batch_fault(
        runtime=runtime,
        batch_generation_ref=str(runtime.batch_generation()),
        operation_ref="setup.1",
        operation="apply_world_setup_batch",
        expected_world_indices=frozenset(range(world_count)),
        error_code="native.setup.exception",
    )
    assert outcome.result is BatchResult.FAILED
    assert outcome.recovery_admission is RecoveryAdmission.REQUIRE_EXPLICIT_RESET_OR_RECREATE
    assert all(
        row.state is WorldState.UNKNOWN_AFTER_FAULT and row.step_committed is None
        for row in outcome.worlds
    )
    with pytest.raises(ValueError):
        runtime.reset_batch([11, 17])
    assert not runtime.batch_healthy()
    runtime.reset_batch([31])
    assert runtime.batch_healthy() and not runtime.batch_failure_reason()
    runtime.step_batch()


def test_facade_keeps_native_failure_fence_and_explicit_reset_recovery():
    facade = ef_py.RuntimeFacade(4)
    request = ef_py.RuntimeWorldLayoutRequest()
    request.world_index = 99
    with pytest.raises(IndexError):
        facade.apply_world_layout(request)
    facade.step_batch()  # Index preflight did not poison the generation.
    request.world_index = 1
    request.time_steps = [0.1]
    request.terrain_type = "qualification.invalid_terrain"
    with pytest.raises(ValueError, match="Unknown terrain_type"):
        facade.apply_world_layout(request)
    status = facade.batch_failure_status()
    assert not status.healthy
    assert status.generation == 1
    assert not status.requires_host_recreate
    assert "Unknown terrain_type" in status.failure_reason
    outcome = project_native_batch_fault(
        runtime=facade,
        batch_generation_ref=str(status.generation),
        operation_ref="layout.1",
        operation="apply_world_layout",
        expected_world_indices=frozenset(range(4)),
        error_code="native.layout.exception",
    )
    assert outcome.result is BatchResult.FAILED
    assert outcome.recovery_admission is RecoveryAdmission.REQUIRE_EXPLICIT_RESET_OR_RECREATE
    assert any(
        diagnostic.startswith("native.batch.failure_reason:Unknown terrain_type")
        for diagnostic in outcome.diagnostics
    )
    assert all(
        row.state is WorldState.UNKNOWN_AFTER_FAULT and row.step_committed is None
        for row in outcome.worlds
    )
    for operation in (facade.step_batch, facade.export_composition_evidence):
        with pytest.raises(RuntimeError, match="failed-closed"):
            operation()
    facade.reset_batch()
    recovered = facade.batch_failure_status()
    assert recovered.healthy
    assert recovered.generation == 2
    assert not recovered.failure_reason
    facade.step_batch()
    assert facade.export_composition_evidence().available


def test_facade_adapter_projects_native_failure_and_recovers_through_owned_reset():
    adapter = RuntimeFacadeAdapter(4)
    layout = SimpleNamespace(
        scenario_data={},
        seed=23,
        rotate_mission_heading_with_world=False,
        world_yaw_deg=0.0,
        world_yaw_origin_x=0.0,
        world_yaw_origin_y=0.0,
        time_step_s=0.1,
        terrain_type="qualification.invalid_terrain",
        terrain_type_source="qualification",
        wind_speed_mps=0.0,
        wind_dir_from_deg=0.0,
        wind_shear_mps_per_km=0.0,
        sun_azimuth_deg=0.0,
        sun_elevation_deg=45.0,
        maritime_configured=False,
        sea_state=0.0,
        wave_heading_deg=0.0,
        wave_period_s=8.0,
        zones=[],
        spawns=[],
        geodetic_anchor=(0.0, 0.0, 0.0),
    )
    with pytest.raises(ValueError, match="Unknown terrain_type"):
        adapter.apply_world_layout(1, layout)

    status = adapter.batch_failure_status()
    assert not status.healthy
    assert status.generation == 1
    outcome = project_native_batch_fault(
        runtime=adapter,
        batch_generation_ref=str(status.generation),
        operation_ref="adapter.layout.1",
        operation="RuntimeFacadeAdapter.apply_world_layout",
        expected_world_indices=frozenset(range(4)),
        error_code="native.adapter.setup.exception",
    )
    assert outcome.result is BatchResult.FAILED
    assert outcome.recovery_admission is RecoveryAdmission.REQUIRE_EXPLICIT_RESET_OR_RECREATE
    with pytest.raises(RuntimeError, match="failed-closed"):
        adapter.step_batch()

    adapter.reset_batch()
    recovered = adapter.batch_failure_status()
    assert recovered.healthy
    assert recovered.generation == 2
    adapter.step_batch()


@pytest.fixture(scope="module")
def native_system_fault_probe():
    root = Path(__file__).resolve().parents[3]
    configured = os.environ.get("CMO_BUILD_DIR", "build")
    build = Path(configured)
    if not build.is_absolute():
        build = root / build
    suffix = ".exe" if os.name == "nt" else ""
    name = f"ef_native_system_fault_probe{suffix}"
    candidates = (build / name, build / "Release" / name, build / "Debug" / name)
    binary = next((path for path in candidates if path.is_file()), None)
    if binary is None and "CMO_BUILD_DIR" in os.environ:
        pytest.fail("configured build is missing ef_native_system_fault_probe")
    if binary is None:
        pytest.skip("build ef_native_system_fault_probe to run native callback fault gates")
    return binary


@pytest.mark.parametrize("world_count", [3, 4])
@pytest.mark.parametrize("worker_threads", [1, 2, 4])
def test_running_native_system_exception_is_fenced_and_requires_process_recreate(
    native_system_fault_probe, world_count, worker_threads
):
    result = subprocess.run(
        [str(native_system_fault_probe), "throw", str(world_count), str(worker_threads)],
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    for phase in ("FAULT_CALLBACK_ENTERED", "FAULT_FENCED", "PROCESS_RECREATE_REQUIRED"):
        assert phase in result.stdout
    _assert_replacement_process(native_system_fault_probe, world_count)


@pytest.mark.parametrize("mode", ["fatal", "hang"])
@pytest.mark.parametrize("world_count", [3, 4])
def test_native_host_fault_is_bounded_and_terminates_generation(
    native_system_fault_probe, mode, world_count
):
    with subprocess.Popen(
        [str(native_system_fault_probe), mode, str(world_count), str(world_count)],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    ) as child:
        try:
            stdout, stderr = child.communicate(timeout=3 if mode == "hang" else 20)
            assert mode == "fatal", "nonterminating callback unexpectedly returned"
            assert child.returncode != 0, stdout + stderr
        except subprocess.TimeoutExpired:
            child.kill()
            stdout, stderr = child.communicate(timeout=5)
            assert mode == "hang", "fatal callback did not terminate within its bound"
        finally:
            if child.poll() is None:
                child.kill()
                child.communicate(timeout=5)
        assert "FAULT_CALLBACK_ENTERED" in stdout, stdout + stderr
        assert "FAULT_FENCED" not in stdout
        assert child.poll() is not None
        outcome = project_host_fault(
            batch_generation_ref=f"probe.{child.pid}",
            operation_ref="step.1",
            operation="step_batch",
            expected_world_indices=frozenset(range(world_count)),
            error_code=f"host.{mode}",
            process_survived=child.poll() is None,
        )
    assert outcome.result is BatchResult.FAILED
    assert outcome.recovery_admission is RecoveryAdmission.TERMINATE_GENERATION
    assert "host.process_survived:false" in outcome.diagnostics
    assert all(
        row.state is WorldState.UNKNOWN_AFTER_FAULT and row.step_committed is None
        for row in outcome.worlds
    )
    _assert_replacement_process(native_system_fault_probe, world_count)


def _assert_replacement_process(binary, world_count):
    replacement = subprocess.run(
        [str(binary), "healthy", str(world_count), str(world_count)],
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )
    assert replacement.returncode == 0, replacement.stdout + replacement.stderr
    assert "REPLACEMENT_PROCESS_HEALTHY" in replacement.stdout


def test_cooperative_vec_env_failure_fencing_and_explicit_reset_recovery(
    tmp_path, monkeypatch
) -> None:
    import json
    import numpy as np
    from python.rl.runtime.cooperative_world_batch_vec_env import CooperativeWorldBatchVecEnv
    from tests.support.multi_agent_scenarios import _cooperative_cruise_scenario

    scenario_path = tmp_path / "cooperative_failure_contract.json"
    scenario_path.write_text(json.dumps(_cooperative_cruise_scenario(), ensure_ascii=True), encoding="utf-8")
    vec_env = CooperativeWorldBatchVecEnv(
        scenario_path=str(scenario_path),
        n_envs=2,
        worker_threads=2,
        include_visual=False,
        include_proprio=False,
    )
    try:
        vec_env.seed(123)
        vec_env.reset()
        before = vec_env.batch_failure_status()
        assert before.healthy
        assert not vec_env.projection_requires_reset

        original_step_worlds = vec_env._runtime_adapter.step_worlds

        def _fail_after_native_step(world_indices):
            original_step_worlds(world_indices)
            request = ef_py.RuntimeWorldLayoutRequest()
            request.world_index = 1
            request.terrain_type = "qualification.invalid_terrain"
            request.time_steps = [0.1]
            vec_env.runtime_facade.apply_world_layout(request)

        monkeypatch.setattr(vec_env._runtime_adapter, "step_worlds", _fail_after_native_step)
        actions = np.zeros((vec_env.num_envs, int(vec_env.action_space.shape[0])), dtype=np.float32)
        vec_env.step_async(actions)
        with pytest.raises(ValueError, match="Unknown terrain_type"):
            vec_env.step_wait()
        assert vec_env._actions is None
        assert vec_env.projection_requires_reset
        with pytest.raises(RuntimeError, match="requires reset"):
            vec_env.step_async(actions)
        with pytest.raises(RuntimeError, match="requires reset"):
            vec_env.step_wait()
        monkeypatch.setattr(vec_env._runtime_adapter, "step_worlds", original_step_worlds)

        failed = vec_env.batch_failure_status()
        assert not failed.healthy
        assert failed.generation == before.generation
        assert not failed.requires_host_recreate
        outcome = project_native_batch_fault(
            runtime=vec_env,
            batch_generation_ref=str(failed.generation),
            operation_ref="coop.step.1",
            operation="CooperativeWorldBatchVecEnv.step_wait",
            expected_world_indices=frozenset(range(vec_env.world_count)),
            error_code="native.cooperative.step.exception",
        )
        assert outcome.result is BatchResult.FAILED
        assert outcome.recovery_admission is RecoveryAdmission.REQUIRE_EXPLICIT_RESET_OR_RECREATE
        assert all(
            row.state is WorldState.UNKNOWN_AFTER_FAULT and row.step_committed is None
            for row in outcome.worlds
        )
        with pytest.raises(RuntimeError, match="failed-closed"):
            vec_env.runtime_facade.export_composition_evidence()

        vec_env.reset()
        recovered = vec_env.batch_failure_status()
        assert recovered.healthy
        assert recovered.generation == failed.generation + 1
        assert not vec_env.projection_requires_reset
        _obs, rewards, _dones, _infos = vec_env.step(actions)
        assert np.isfinite(rewards).all()

        # Python-side publication failure after a healthy native step still fences
        # subsequent steps until explicit reset without inventing a native failure.
        original_eval = vec_env._step_wait_evaluate_world_slots
        monkeypatch.setattr(
            vec_env,
            "_step_wait_evaluate_world_slots",
            lambda *_args, **_kwargs: (_ for _ in ()).throw(RuntimeError("coop publication fault")),
        )
        vec_env.step_async(actions)
        with pytest.raises(RuntimeError, match="coop publication fault"):
            vec_env.step_wait()
        assert vec_env._actions is None
        assert vec_env.projection_requires_reset
        assert vec_env.batch_failure_status().healthy
        assert vec_env.batch_failure_status().generation == recovered.generation
        with pytest.raises(RuntimeError, match="requires reset"):
            vec_env.step_async(actions)
        monkeypatch.setattr(vec_env, "_step_wait_evaluate_world_slots", original_eval)
        vec_env.reset()
        assert not vec_env.projection_requires_reset
        assert vec_env.batch_failure_status().generation == recovered.generation

        # Terminal host-recreate fence must never invoke in-process reset_batch.
        terminal_status = SimpleNamespace(
            healthy=False,
            generation=9,
            requires_host_recreate=True,
            failure_reason="unfinished native pipeline",
        )
        monkeypatch.setattr(vec_env._runtime_adapter, "batch_failure_status", lambda: terminal_status)
        reset_called = False

        def _unexpected_reset(_seeds=None):
            nonlocal reset_called
            reset_called = True
            raise AssertionError("terminal cooperative native failure must not reset in-process")

        monkeypatch.setattr(vec_env._runtime_adapter, "reset_batch", _unexpected_reset)
        terminal_outcome = project_native_batch_fault(
            runtime=vec_env,
            batch_generation_ref="9",
            operation_ref="coop.step.terminal",
            operation="CooperativeWorldBatchVecEnv.step_wait",
            expected_world_indices=frozenset(range(vec_env.world_count)),
        )
        assert terminal_outcome.recovery_admission is RecoveryAdmission.TERMINATE_GENERATION
        with pytest.raises(RuntimeError, match="requires host recreation"):
            vec_env.reset()
        assert not reset_called
        assert vec_env.projection_requires_reset
    finally:
        vec_env.close()


def test_facade_batch_backend_failure_fencing_and_explicit_reset_recovery(monkeypatch) -> None:
    from python.runtime_bootstrap import resolve_repo_path
    from python.simulation.facade_batch import FacadeBatchBackend

    database = resolve_repo_path("examples", "config", "database")

    def _setup_three_worlds(seeds: tuple[int, ...]) -> ef_py.BatchWorldSetupRequest:
        request = ef_py.BatchWorldSetupRequest()
        request.seeds = list(seeds)
        request.time_steps = [0.05] * len(seeds)
        spawns = []
        for world_index in range(len(seeds)):
            spawn = ef_py.WorldSpawnRequest()
            spawn.world_index = world_index
            spawn.side = ef_py.Side.Blue
            spawn.type_name = "F-16C_Block50"
            spawn.entity_name = f"Blue_{world_index}"
            spawn.x = 0.0
            spawn.y = 0.0
            spawn.z = 1500.0
            spawn.heading = 90.0
            spawn.vx = 180.0
            spawns.append(spawn)
        request.spawn_requests = spawns
        return request

    backend = FacadeBatchBackend(
        database_path=database,
        setup_factory=_setup_three_worlds,
        world_count=3,
        worker_threads=2,
    )
    try:
        backend.seed(31)
        initial = backend.reset()
        before = backend.batch_failure_status()
        assert before.healthy
        action = ef_py.PilotAction()
        action.active = True
        action.throttle = 0.8
        full_actions = {key: action for key in initial.entity_keys}

        # Preflight key mismatch must not poison the native generation or readiness.
        with pytest.raises(KeyError, match="requires actions"):
            backend.step({initial.entity_keys[0]: action})
        assert backend.batch_failure_status().healthy
        assert backend.batch_failure_status().generation == before.generation
        stepped = backend.step(full_actions)
        assert len(stepped.observations) == 3

        # Trigger a real native failure during mutating step and verify fail-closed fence.
        original_snapshot = backend.snapshot

        def _poison_after_step():
            request = ef_py.RuntimeWorldLayoutRequest()
            request.world_index = 1
            request.terrain_type = "qualification.invalid_terrain"
            request.time_steps = [0.1]
            backend.facade.apply_world_layout(request)
            return original_snapshot()

        monkeypatch.setattr(backend, "snapshot", _poison_after_step)
        with pytest.raises(ValueError, match="Unknown terrain_type"):
            backend.step(full_actions)
        monkeypatch.setattr(backend, "snapshot", original_snapshot)

        failed = backend.batch_failure_status()
        assert not failed.healthy
        assert failed.generation == before.generation
        assert not failed.requires_host_recreate
        outcome = project_native_batch_fault(
            runtime=backend,
            batch_generation_ref=str(failed.generation),
            operation_ref="facade_batch.step.1",
            operation="FacadeBatchBackend.step",
            expected_world_indices=frozenset(range(3)),
            error_code="native.facade_batch.exception",
        )
        assert outcome.result is BatchResult.FAILED
        assert outcome.recovery_admission is RecoveryAdmission.REQUIRE_EXPLICIT_RESET_OR_RECREATE
        assert all(
            row.state is WorldState.UNKNOWN_AFTER_FAULT and row.step_committed is None
            for row in outcome.worlds
        )
        with pytest.raises(RuntimeError, match="must be reset"):
            backend.step(full_actions)
        with pytest.raises(RuntimeError, match="must be reset"):
            backend.snapshot()
        with pytest.raises(RuntimeError, match="failed-closed"):
            backend.facade.export_composition_evidence()

        # Explicit reset recovers via native reset_batch and increments generation.
        recovered_snapshot = backend.reset()
        recovered = backend.batch_failure_status()
        assert recovered.healthy
        assert recovered.generation == failed.generation + 1
        assert len(recovered_snapshot.observations) == 3
        next_actions = {key: action for key in recovered_snapshot.entity_keys}
        after = backend.step(next_actions)
        assert len(after.observations) == 3

        # Terminal host-recreate fence rejects in-process reset.
        terminal_status = SimpleNamespace(
            healthy=False,
            generation=11,
            requires_host_recreate=True,
            failure_reason="unfinished native pipeline",
        )
        reset_called = False

        class _TerminalFacadeProxy:
            def __init__(self, wrapped):
                self._wrapped = wrapped

            def batch_failure_status(self):
                return terminal_status

            def reset_batch(self, *_args, **_kwargs):
                nonlocal reset_called
                reset_called = True
                raise AssertionError("terminal facade batch failure must not reset in-process")

            def __getattr__(self, name):
                return getattr(self._wrapped, name)

        monkeypatch.setattr(backend, "facade", _TerminalFacadeProxy(backend.facade))
        terminal_outcome = project_native_batch_fault(
            runtime=backend,
            batch_generation_ref="11",
            operation_ref="facade_batch.step.terminal",
            operation="FacadeBatchBackend.step",
            expected_world_indices=frozenset(range(3)),
        )
        assert terminal_outcome.recovery_admission is RecoveryAdmission.TERMINATE_GENERATION
        with pytest.raises(RuntimeError, match="requires host recreation"):
            backend.reset()
        assert not reset_called
    finally:
        backend.close()


def test_single_world_batch_runtime_failure_status_and_explicit_reset_recovery(
    tmp_path, monkeypatch
) -> None:
    import json
    import numpy as np
    from python.rl.runtime.single_world_batch_runtime import build_single_world_batch_execution_runtime
    from tests.support._world_batch_vec_env_test_support import _inline_vec_env_scenario

    scenario_path = tmp_path / "single_world_failure_contract.json"
    scenario_path.write_text(json.dumps(_inline_vec_env_scenario(), ensure_ascii=True), encoding="utf-8")
    runtime = build_single_world_batch_execution_runtime(
        scenario_path=str(scenario_path),
        env_settings={
            "include_visual": False,
            "include_proprio": False,
            "action_mode": "full",
        },
        worker_threads=1,
    )
    try:
        runtime.reset(seed=17)
        before = runtime.batch_failure_status()
        assert before.healthy

        request = ef_py.RuntimeWorldLayoutRequest()
        request.world_index = 0
        request.terrain_type = "qualification.invalid_terrain"
        request.time_steps = [0.1]
        with pytest.raises(ValueError, match="Unknown terrain_type"):
            runtime.world_vec.runtime_facade.apply_world_layout(request)

        failed = runtime.batch_failure_status()
        assert not failed.healthy
        assert failed.generation == before.generation
        outcome = project_native_batch_fault(
            runtime=runtime,
            batch_generation_ref=str(failed.generation),
            operation_ref="single_world.layout.1",
            operation="SingleWorldBatchExecutionRuntimeHandle.reset",
            expected_world_indices=frozenset({0}),
        )
        assert outcome.result is BatchResult.FAILED
        assert outcome.recovery_admission is RecoveryAdmission.REQUIRE_EXPLICIT_RESET_OR_RECREATE
        with pytest.raises(RuntimeError, match="failed-closed"):
            runtime.step(np.zeros((17,), dtype=np.float32))

        obs, _info = runtime.reset(seed=99)
        assert "instruments" in obs
        recovered = runtime.batch_failure_status()
        assert recovered.healthy
        assert recovered.generation == failed.generation + 1
        _obs, reward, _term, _trunc, _info = runtime.step(np.zeros((17,), dtype=np.float32))
        assert np.isfinite(float(reward))

        terminal_status = SimpleNamespace(
            healthy=False,
            generation=13,
            requires_host_recreate=True,
            failure_reason="unfinished native pipeline",
        )
        monkeypatch.setattr(runtime.world_vec._runtime_adapter, "batch_failure_status", lambda: terminal_status)
        with pytest.raises(RuntimeError, match="requires host recreation"):
            runtime.reset(seed=101)
    finally:
        runtime.close()
