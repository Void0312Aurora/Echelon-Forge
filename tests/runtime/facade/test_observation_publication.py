"""Actual native observation owner publication, distinct from detached export."""

from __future__ import annotations

import pickle

import pytest

from python.runtime_bootstrap import ensure_repo_imports


ensure_repo_imports()

import ef_py  # noqa: E402


def _source(world_count=1):
    facade = ef_py.RuntimeFacade(world_count)
    setup = ef_py.BatchWorldSetupRequest()
    setup.seeds = [32 + index for index in range(world_count)]
    setup.time_steps = [0.05] * world_count
    spawns = []
    for index in range(world_count):
        spawn = ef_py.WorldSpawnRequest()
        spawn.world_index, spawn.type_name, spawn.entity_name = index, "Aircraft", "Pilot"
        spawn.side, spawn.z, spawn.vx, spawn.is_agent = ef_py.Side.Blue, 2000.0, 150.0, True
        spawns.append(spawn)
    setup.spawn_requests = spawns
    ids = facade.apply_world_setup(setup).entity_ids
    refs = []
    for index, entity_id in enumerate(ids):
        ref = ef_py.WorldEntityRef()
        ref.world_index, ref.entity_id = index, entity_id
        refs.append(ref)
    return facade, refs


def _request(refs, *, agents=True, instruments=True):
    request = ef_py.ObservationBatchRequest()
    request.refs = refs
    request.include_agent_observations = agents
    request.include_instrument_states = instruments
    return request


def test_observation_owner_publishes_at_same_time_without_inventing_native_steps():
    facade, refs = _source()
    before = facade.native_snapshot_facts()
    first = facade.publish_observation_packet(_request(refs))
    assert first.process_id == "observation_export.v1"
    assert first.implementation_id == "runtime.facade.observation_export.v1"
    assert first.source_step == 0
    assert len(first.configuration_sha256) == 64
    assert first.packet.barrier_id == "export"
    assert first.packet.agent_observations[0].id == refs[0].entity_id
    assert len(first.packet.instrument_states) == 1
    assert facade.observation_publication_is_current(first)
    second = facade.publish_observation_packet(_request(refs))
    assert second.publication_index == first.publication_index + 1
    assert second.packet.snapshot_version == second.publication_index
    assert second.source_step == first.source_step
    assert second.packet.source_time_s == first.packet.source_time_s == 0.0
    assert second.binding_generation == first.binding_generation
    assert second.configuration_sha256 == first.configuration_sha256
    assert not facade.observation_publication_is_current(first)
    assert facade.observation_publication_is_current(second)
    assert facade.native_snapshot_facts().state_digest == before.state_digest
    assert facade.native_snapshot_facts().step == before.step
    # Legacy exports remain detached compatibility values, not publications.
    facade.export_observation_packet(refs)
    assert facade.observation_publication_is_current(second)


def test_observation_owner_keeps_truth_and_packet_copies_separate():
    facade, refs = _source()
    first = facade.publish_observation_packet(_request(refs))
    detached = first.packet
    detached.snapshot_version += 100
    detached.agent_observations = []
    assert first.packet.snapshot_version == first.publication_index
    assert first.packet.agent_observations[0].x == 0.0
    assert facade.observation_publication_is_current(first)
    with pytest.raises((AttributeError, TypeError)):
        first.publication_index = 42
    with pytest.raises(TypeError):
        ef_py.RuntimeObservationPublication()
    with pytest.raises((TypeError, AttributeError)):
        pickle.dumps(first)
    # A real native action changes the source at the same simulation time.
    assignment = ef_py.WorldPilotActionAssignment()
    assignment.world_index, assignment.entity_id = 0, refs[0].entity_id
    action = ef_py.PilotAction()
    action.active, action.throttle = True, 0.8
    assignment.action = action
    facade.set_pilot_actions_batch([assignment])
    assert not facade.observation_publication_is_current(first)
    changed = facade.publish_observation_packet(_request(refs))
    assert changed.binding_generation == first.binding_generation
    assert changed.packet.source_time_s == first.packet.source_time_s
    assert facade.observation_publication_is_current(changed)
    facade.step_batch()
    assert not facade.observation_publication_is_current(changed)
    stepped = facade.publish_observation_packet(_request(refs))
    assert stepped.source_step == 1
    assert stepped.packet.source_time_s == pytest.approx(0.05)
    assert stepped.binding_generation == first.binding_generation


def test_observation_configuration_rebinding_and_failed_preparation_are_atomic():
    facade, refs = _source(2)
    first = facade.publish_observation_packet(_request(refs[:1]))
    invalid_ref = ef_py.WorldEntityRef()
    invalid_ref.entity_id, invalid_ref.world_index = 999999999, 0
    for request in (
        _request([]), _request(refs[:1] * 2), _request(refs), _request([invalid_ref]),
        _request(refs[:1], agents=False, instruments=False),
    ):
        with pytest.raises((ValueError, RuntimeError, IndexError)):
            facade.publish_observation_packet(request)
        assert facade.observation_publication_is_current(first)
    only_instruments = facade.publish_observation_packet(
        _request(refs[:1], agents=False),
    )
    assert only_instruments.packet.agent_observations == []
    assert len(only_instruments.packet.instrument_states) == 1
    assert only_instruments.packet.source_time_s == 0.0
    assert only_instruments.configuration_sha256 != first.configuration_sha256
    assert only_instruments.binding_generation != first.binding_generation
    assert only_instruments.publication_index == first.publication_index + 1
    assert not facade.observation_publication_is_current(first)
    back = facade.publish_observation_packet(_request(refs[:1]))
    assert back.configuration_sha256 == first.configuration_sha256
    assert back.binding_generation != first.binding_generation
    assert not facade.observation_publication_is_current(only_instruments)


def test_observation_publication_has_independent_owner_world_and_reset_lifetime():
    facade, refs = _source()
    other, other_refs = _source()
    first = facade.publish_observation_packet(_request(refs))
    independent = other.publish_observation_packet(_request(other_refs))
    assert first.configuration_sha256 == independent.configuration_sha256
    assert first.binding_generation != independent.binding_generation
    assert not other.observation_publication_is_current(first)
    assert not facade.observation_publication_is_current(independent)
    facade.reset_batch()
    assert not facade.observation_publication_is_current(first)
    assert other.observation_publication_is_current(independent)
    del other
    # A retained publication remains readable, not a lease retaining its owner.
    assert independent.packet.agent_observations[0].z == 2000.0
    assert not facade.observation_publication_is_current(independent)


def test_experiment_bridge_consumes_selected_native_publications_with_distinct_provenance():
    from python.experiment.numeric_observation_adapter import read_agent_observation_packet
    from python.experiment.observation_replay import observation_replay_digest
    from python.experiment.runtime_facade_observation import RuntimeFacadeAgentObservationProvider

    facade, refs = _source()

    def request_factory(selected, **flags):
        return _request(
            selected, agents=flags["include_agent_observations"],
            instruments=flags["include_instrument_states"],
        )

    provider = RuntimeFacadeAgentObservationProvider(
        facade, lambda _handle, _agent: refs[0], ("pilot",),
        publication_request_factory=request_factory,
    )
    reader = provider.observation_packet_reader()

    legacy = facade.export_observation_packet(refs)
    expected = observation_replay_digest(legacy, refs[0], agent_id="pilot")
    for _ in range(2):
        packet = reader.read_observation_packet(refs)
        assert packet.provenance.observation_packet_ids[0].startswith("obs:binding:")
        assert observation_replay_digest(packet, refs[0], agent_id="pilot") == expected
    first = read_agent_observation_packet(reader, refs[0], agent_id="pilot", fields=("z", "speed"))
    second = read_agent_observation_packet(reader, refs[0], agent_id="pilot", fields=("z", "speed"))
    assert first.values.tolist() == second.values.tolist() == [2000.0, 150.0]
    assert first.packet_id != second.packet_id
    assert first.observation_version != second.observation_version
    assert first.observation_version.endswith(":native_step:0")
    assert second.observation_version.endswith(":native_step:0")
    facade.step_batch()
    third = read_agent_observation_packet(reader, refs[0], agent_id="pilot", fields=("z", "speed"))
    assert third.observation_version.endswith(":native_step:1")
