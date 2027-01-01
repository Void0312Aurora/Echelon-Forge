from __future__ import annotations

import pickle

import pytest

from python.runtime_bootstrap import ensure_repo_imports, resolve_repo_path


ensure_repo_imports()

import ef_py  # noqa: E402


def _facts_tuple(value: object) -> tuple[object, ...]:
    return (
        value.step,
        value.state_digest,
        value.event_cursor,
        value.rng_digest,
        value.terminated,
        value.episode_seed,
    )


def test_native_snapshot_expectation_is_owner_checked_and_not_transferable() -> None:
    facade = ef_py.RuntimeFacade(2)
    second = ef_py.RuntimeFacade(1)
    status = ef_py.RuntimeNativeSnapshotCheckStatus
    expected = facade.native_snapshot_expectation()
    facts = _facts_tuple(expected.facts)
    checked = facade.validate_native_snapshot_expectation(0, expected)
    assert checked.current()
    assert checked.status == status.Current
    assert checked.diagnostic == ""
    assert facade.validate_native_snapshot_expectation(1, expected).status == status.WrongOwner
    assert second.validate_native_snapshot_expectation(0, expected).status == status.WrongOwner
    assert facade.validate_native_snapshot_expectation(99, expected).status == status.InvalidRequest

    # Facts are detached by value. A caller cannot modify the expectation
    # by editing this DTO, forge one directly, or serialize it as a payload.
    detached = expected.facts
    detached.step += 1
    assert _facts_tuple(expected.facts) == facts
    with pytest.raises(TypeError):
        ef_py.RuntimeNativeSnapshotExpectation()
    with pytest.raises((TypeError, AttributeError)):
        pickle.dumps(expected)
    with pytest.raises((TypeError, AttributeError)):
        checked.status = status.WrongOwner
    assert facade.validate_native_snapshot_expectation(0, expected).current()

    child = facade.fork_native_branch(0, "a" * 64, 2)
    assert child is not None
    child_expected = child.snapshot_expectation()
    assert child.validate_snapshot_expectation(child_expected).current()
    assert child.validate_snapshot_expectation(expected).status == status.WrongOwner
    assert facade.validate_native_snapshot_expectation(0, child_expected).status == status.WrongOwner
    assert _facts_tuple(child_expected.facts) == facts

    facade.step_batch()
    stale = facade.validate_native_snapshot_expectation(0, expected)
    assert stale.status == status.StaleState
    assert not stale.current()
    assert stale.diagnostic
    assert child.validate_snapshot_expectation(child_expected).current()
    facade.reset_batch()
    assert facade.validate_native_snapshot_expectation(0, expected).status == status.RetiredExpectation
    assert child.validate_snapshot_expectation(child_expected).current()

    del child
    assert facade.validate_native_snapshot_expectation(0, child_expected).status == status.RetiredExpectation


def test_maintained_facade_exposes_native_identity_and_isolated_child_branch() -> None:
    facade = ef_py.RuntimeFacade(1)
    parent_before = facade.native_snapshot_facts()

    child = facade.fork_native_branch(0, "a" * 64, 2)
    assert child is not None
    assert child.valid()
    assert _facts_tuple(child.snapshot_facts()) == _facts_tuple(parent_before)

    assert facade.step_batch() is None
    assert facade.native_snapshot_facts().step == parent_before.step + 1
    assert child.snapshot_facts().step == parent_before.step

    assert child.step_pilot_actions([])
    assert child.snapshot_facts().step == parent_before.step + 1
    assert facade.native_snapshot_facts().step == parent_before.step + 1
    packet = child.read_observation_packet([])
    assert packet.snapshot_version == child.snapshot_facts().step + 1
    assert packet.barrier_id == "export"

    checkpoint = child.checkpoint()
    assert checkpoint is not None
    assert checkpoint.valid()
    assert _facts_tuple(checkpoint.snapshot_facts()) == _facts_tuple(child.snapshot_facts())
    assert checkpoint.fork_native_branch("b" * 64, 1).valid()


def test_station_identity_follows_the_same_source_set_across_local_allocation_orders() -> None:
    from tests.runtime.bindings.ship_motion_install_probe import exercise_station_history

    exercise_station_history()


def test_single_world_preserves_in_flight_builtin_aircraft_command_without_reissuing() -> None:
    source = ef_py.RuntimeFacade(1)
    setup = ef_py.BatchWorldSetupRequest()
    setup.seeds, setup.time_steps = [23], [0.05]
    spawn = ef_py.WorldSpawnRequest()
    spawn.type_name, spawn.entity_name, spawn.z, spawn.vy = "Aircraft", "Delayed", 1200, 220
    spawn.side, spawn.is_agent = ef_py.Side.Blue, True
    setup.spawn_requests = [spawn]
    entity, = source.apply_world_setup(setup).entity_ids
    command = ef_py.MissionCommand()
    command.active, command.command_code, command.authorization_to_fire = True, 2, False
    command.cmd_heading_deg, command.cmd_altitude_m, command.cmd_speed_mps = 75, 1350, 180
    assignment = ef_py.WorldMissionCommandMaintainedAssignment()
    assignment.world_index, assignment.entity_id = 0, entity
    assignment.mission_command = ef_py.mission_command_maintained_batch_contract(command)
    source.set_mission_commands_maintained_batch([assignment])

    def capture(owner, local_id):
        return owner.capture_single_world(owner.native_snapshot_expectation(0), [local_id])

    def read(owner, local_id):
        ref = ef_py.WorldEntityRef()
        ref.world_index, ref.entity_id = 0, local_id
        core = owner.get_mission_commands_maintained_batch([ref])[0].shared_core
        clock = owner.get_agent_observations_batch([ref])[0].sim_time
        return clock, (core.active, core.command_code, core.cmd_heading_deg,
                       core.cmd_altitude_m, core.cmd_speed_mps, core.authorization_to_fire)

    # The built-in 0.2 s link already exists even when is_agent is set. Capture
    # after one step so resetting the delay at restore would miss the deadline.
    source.step_batch()
    child, (local_id,) = ef_py.RuntimeFacade.restore_single_world(capture(source, entity))
    phases = []
    for step in range(1, 6):
        if step > 1:
            source.step_batch()
            child.step_batch()
        clock, fields = read(source, entity)
        assert read(child, local_id) == (clock, fields)
        assert capture(source, entity).same_state_as(capture(child, local_id))
        if clock < 0.2:
            assert fields[:2] == (False, 0)
        else:
            assert fields == (True, 2, 75, 1350, 180, False)
        phases.append(fields[0])
    assert phases == [False, False, False, True, True]


def test_batch_checkpoint_restores_interleaved_refs_and_independent_owners() -> None:
    source = ef_py.RuntimeFacade(2)
    setup = ef_py.BatchWorldSetupRequest()
    setup.seeds = [23, 42]
    spawns = []
    for index, world in enumerate((0, 1, 0)):
        spawn = ef_py.WorldSpawnRequest()
        spawn.type_name, spawn.world_index = "Aircraft", world
        spawn.x, spawn.z, spawn.vy = 100.0 * (index + 1), 1200, 150
        spawns.append(spawn)
    setup.spawn_requests = spawns
    ids = source.apply_world_setup(setup).entity_ids
    roster = []
    for index in (2, 1, 0):
        ref = ef_py.WorldEntityRef()
        ref.world_index, ref.entity_id = spawns[index].world_index, ids[index]
        roster.append(ref)
    expected = [source.native_snapshot_expectation(i) for i in range(2)]
    saved = source.capture_world_batch(expected, roster)
    assert saved.world_count == 2
    source.reset_batch()
    child, mapped = ef_py.RuntimeFacade.restore_world_batch(saved)
    assert [ref.world_index for ref in mapped] == [0, 1, 0]
    assert [obs.x for obs in child.get_agent_observations_batch(mapped)] == [300.0, 200.0, 100.0]
    current = [child.native_snapshot_expectation(i) for i in range(2)]
    assert saved.same_state_as(child.capture_world_batch(current, mapped))
    with pytest.raises(ValueError):
        child.capture_world_batch(expected, mapped)


def test_native_branch_preserves_agent_handles_across_restore_and_nested_fork() -> None:
    facade = ef_py.RuntimeFacade(1)
    setup = ef_py.BatchWorldSetupRequest()
    setup.seeds = [42]
    setup.time_steps = [1.0]
    spawn = ef_py.WorldSpawnRequest()
    spawn.type_name = "Aircraft"
    spawn.entity_name = "controlled_aircraft"
    spawn.is_agent = True
    spawn.z = 3000.0
    spawn.vx = 150.0
    setup.spawn_requests = [spawn]
    entity_id = facade.apply_world_setup(setup).entity_ids[0]
    ref = ef_py.WorldEntityRef()
    ref.entity_id = entity_id

    child = facade.fork_native_branch(0, "a" * 64, 2)
    assert child is not None
    initial_packet = child.read_observation_packet([ref])
    initial = initial_packet.agent_observations[0]
    assert len(initial_packet.instrument_states) == len(initial_packet.refs) == 1
    parent_instruments = facade.get_instrument_states_batch([ref])[0]
    assert initial_packet.instrument_states[0].alt_baro == parent_instruments.alt_baro
    assert initial_packet.instrument_states[0].ias == parent_instruments.ias
    assert initial.id == entity_id
    assert initial.speed == 150.0

    action = ef_py.PilotAction()
    action.active = True
    action.throttle = 0.0
    assignment = ef_py.WorldPilotActionAssignment()
    assignment.entity_id = entity_id
    assignment.action = action
    invalid = ef_py.WorldPilotActionAssignment()
    invalid.entity_id = entity_id + 1
    invalid.action = action
    before_rejection = child.snapshot_facts()
    assert not child.step_pilot_actions([assignment, invalid])
    assert _facts_tuple(child.snapshot_facts()) == _facts_tuple(before_rejection)
    assert child.step_pilot_actions([assignment])
    child_observation = child.read_observation_packet([ref]).agent_observations[0]
    parent_observation = facade.get_agent_observations_batch([ref])[0]
    assert child_observation.id == entity_id
    assert child_observation.speed < initial.speed
    assert parent_observation.speed == initial.speed

    grandchild = child.fork_native_branch("b" * 64, 1)
    assert grandchild is not None
    assert grandchild.read_observation_packet([ref]).agent_observations[0].id == entity_id


def test_maintained_facade_rejects_invalid_native_branch_admission() -> None:
    facade = ef_py.RuntimeFacade(1)

    assert facade.fork_native_branch(0, "A" * 64, 1) is None
    assert facade.fork_native_branch(0, "a" * 63, 1) is None
    assert facade.fork_native_branch(0, "a" * 64, 0) is None


def test_native_branch_of_a_non_default_seed_steps_like_its_parent() -> None:
    # The review found children kept a fresh kernel's seed 42 identity and a
    # float-rounded clock. Seed 7, dt = 1/60 and a fork after step 3 expose both.
    facade = ef_py.RuntimeFacade(1)
    setup = ef_py.BatchWorldSetupRequest()
    setup.seeds = [7]
    setup.time_steps = [1.0 / 60.0]
    spawn = ef_py.WorldSpawnRequest()
    spawn.type_name = "Aircraft"
    spawn.entity_name = "controlled_aircraft"
    spawn.is_agent = True
    spawn.z = 3000.0
    spawn.vx = 150.0
    setup.spawn_requests = [spawn]
    facade.apply_world_setup(setup)
    for _ in range(3):
        facade.step_batch()

    child = facade.fork_native_branch(0, "a" * 64, 5)
    assert child is not None
    assert _facts_tuple(child.snapshot_facts()) == _facts_tuple(facade.native_snapshot_facts())
    for _ in range(5):
        facade.step_batch()
        assert child.step_pilot_actions([])
        assert _facts_tuple(child.snapshot_facts()) == _facts_tuple(
            facade.native_snapshot_facts()
        )


def test_native_branch_rejects_untransferred_loaded_unit_definitions() -> None:
    facade = ef_py.RuntimeFacade(1)
    assert facade.fork_native_branch(0, "a" * 64, 1) is not None
    definition = resolve_repo_path(
        "examples", "config", "database", "ground", "units", "ground_infantry_soldier_mvp.json"
    )
    assert facade.load_unit_definitions(str(definition))
    before = _facts_tuple(facade.native_snapshot_facts())
    assert facade.fork_native_branch(0, "b" * 64, 1) is None
    assert _facts_tuple(facade.native_snapshot_facts()) == before


@pytest.mark.parametrize("seed", [0, 7, 2**32 - 1])
def test_native_episode_seed_is_an_owner_fact_preserved_by_forks(seed: int) -> None:
    facade = ef_py.RuntimeFacade(1)
    request = ef_py.BatchResetRequest()
    request.seeds = [seed]
    facade.reset_batch(request)
    initial = facade.native_snapshot_facts()
    assert initial.episode_seed == seed
    with pytest.raises(AttributeError):
        initial.episode_seed = seed + 1
    child = facade.fork_native_branch(0, "a" * 64, 2)
    assert child is not None
    assert child.snapshot_facts().episode_seed == seed
    assert child.step_pilot_actions([])
    checkpoint = child.checkpoint()
    assert checkpoint is not None
    assert checkpoint.snapshot_facts().episode_seed == seed
    nested = checkpoint.fork_native_branch("b" * 64, 1)
    assert nested is not None
    assert nested.snapshot_facts().episode_seed == seed


@pytest.mark.parametrize(
    ("domain_profile", "phase_policy", "expected_domain", "expected_policy"),
    [
        ("core,air,ew", "legacy", "core,air,ew", "legacy_registration_order"),
        ("core,ground", "semantic", "core,ground", "semantic_causal_phases"),
        ("all", "legacy", "all", "legacy_registration_order"),
    ],
)
def test_native_branch_preserves_admitted_composition_across_fork_checkpoint_and_nested_fork(
    domain_profile: str,
    phase_policy: str,
    expected_domain: str,
    expected_policy: str,
) -> None:
    facade = ef_py.RuntimeFacade.create_development_composition(
        1,
        domain_profile=domain_profile,
        pipeline_phase_policy=phase_policy,
    )
    assert facade.domain_profile() == expected_domain
    assert facade.pipeline_phase_policy() == expected_policy
    assert facade.composition_certification_status() == "uncertified_development"

    evidence = facade.export_composition_evidence()
    assert not evidence.available
    assert evidence.error_code == "composition_evidence.uncertified_development_composition"

    setup = ef_py.BatchWorldSetupRequest()
    setup.seeds = [19]
    setup.time_steps = [1.0 / 60.0]
    spawn = ef_py.WorldSpawnRequest()
    spawn.type_name = "Aircraft"
    spawn.entity_name = "controlled_aircraft"
    spawn.is_agent = True
    spawn.z = 3000.0
    spawn.vx = 150.0
    setup.spawn_requests = [spawn]
    entity_id = facade.apply_world_setup(setup).entity_ids[0]
    for _ in range(3):
        facade.step_batch()

    child = facade.fork_native_branch(0, "a" * 64, 4)
    assert child is not None
    assert child.domain_profile() == expected_domain
    assert child.pipeline_phase_policy() == expected_policy
    assert child.composition_certification_status() == "uncertified_development"
    assert _facts_tuple(child.snapshot_facts()) == _facts_tuple(facade.native_snapshot_facts())

    checkpoint = child.checkpoint()
    assert checkpoint is not None
    assert checkpoint.domain_profile() == expected_domain
    assert checkpoint.pipeline_phase_policy() == expected_policy
    assert checkpoint.composition_certification_status() == "uncertified_development"
    assert _facts_tuple(checkpoint.snapshot_facts()) == _facts_tuple(child.snapshot_facts())

    nested = checkpoint.fork_native_branch("b" * 64, 3)
    assert nested is not None
    assert nested.domain_profile() == expected_domain
    assert nested.pipeline_phase_policy() == expected_policy
    assert nested.composition_certification_status() == "uncertified_development"
    assert _facts_tuple(nested.snapshot_facts()) == _facts_tuple(checkpoint.snapshot_facts())

    for _ in range(3):
        facade.step_batch()
        assert child.step_pilot_actions([])
        assert checkpoint.step_pilot_actions([])
        assert nested.step_pilot_actions([])
        parent_facts = _facts_tuple(facade.native_snapshot_facts())
        assert _facts_tuple(child.snapshot_facts()) == parent_facts
        assert _facts_tuple(checkpoint.snapshot_facts()) == parent_facts
        assert _facts_tuple(nested.snapshot_facts()) == parent_facts

    # Intervention on the child diverges only the child, leaving parent and
    # checkpoint isolated while keeping composition unchanged.
    ref = ef_py.WorldEntityRef()
    ref.entity_id = entity_id
    action = ef_py.PilotAction()
    action.active = True
    action.throttle = 0.0
    assignment = ef_py.WorldPilotActionAssignment()
    assignment.entity_id = entity_id
    assignment.action = action
    assert child.step_pilot_actions([assignment])
    assert child.domain_profile() == expected_domain
    assert child.pipeline_phase_policy() == expected_policy
    child_obs = child.read_observation_packet([ref]).agent_observations
    assert len(child_obs) == 1
    assert child_obs[0].id == entity_id
    assert _facts_tuple(child.snapshot_facts()) != _facts_tuple(checkpoint.snapshot_facts())
    assert _facts_tuple(checkpoint.snapshot_facts()) == _facts_tuple(facade.native_snapshot_facts())
