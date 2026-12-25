"""Qualify public Native owner identities on both maintained platforms.

Reuse the reference-physics facade setup; identity, selection, publication,
retirement and failure are adjudicated by the actual admitted Native owner.
"""

from __future__ import annotations

import pytest

from python.runtime_bootstrap import ensure_repo_imports

ensure_repo_imports()

import ef_py  # noqa: E402

from tests.runtime.bindings.test_reference_physics_facade_bindings import (  # noqa: E402
    PLAN_PATH,
    _ordinary_room_descriptor,
    _ordinary_room_setup,
    _request,
    _request_for_descriptor,
)


def test_public_runtime_room_identity_checks_actual_admitted_source() -> None:
    _, descriptor = _ordinary_room_descriptor()
    setup = _ordinary_room_setup(descriptor)
    plan = PLAN_PATH.read_text(encoding="utf-8")
    first = ef_py.RuntimeFacade(1, plan)
    second = ef_py.RuntimeFacade(1, plan)
    outcome, = first.apply_world_setup(setup).typed_platform_spawn_results
    other_outcome, = second.apply_world_setup(setup).typed_platform_spawn_results
    assert outcome.materialized and other_outcome.materialized
    ref = ef_py.WorldEntityRef()
    ref.entity_id = outcome.entity_id
    foreign_ref = ef_py.WorldEntityRef()
    foreign_ref.entity_id = other_outcome.entity_id
    readout = first.read_room_temperature(ref)
    other_readout = second.read_room_temperature(foreign_ref)
    entity = first.runtime_entity_ref(readout)
    assert entity.well_formed()
    assert entity.entity_id == outcome.entity_id
    assert entity.entity_generation > 0
    assert entity.world == first.runtime_world_ref(0)
    assert entity.world.incarnation.host == second.runtime_world_ref().incarnation.host
    assert entity.world.incarnation != second.runtime_world_ref().incarnation
    assert first.runtime_entity_ref_is_current(entity)
    assert not second.runtime_entity_ref_is_current(entity)
    # A successful owner-currentness check does not grant a raw access lease
    # or replace the actual owner-produced readout used for issuance.
    with pytest.raises(TypeError):
        first.read_room_temperature(entity)
    with pytest.raises(TypeError):
        first.runtime_entity_ref(entity)
    with pytest.raises(ValueError):
        first.runtime_entity_ref(other_readout)
    # Value projections are read-only copies, not caller-issued identities.
    with pytest.raises(AttributeError):
        entity.entity_generation = 0
    with pytest.raises(AttributeError):
        entity.world.world_generation = 0
    with pytest.raises(TypeError):
        ef_py.RuntimeEntityRef()
    first.step_batch()
    assert first.runtime_entity_ref_is_current(entity)
    assert not first.room_temperature_readout_is_current(readout)
    with pytest.raises(ValueError):
        first.runtime_entity_ref(readout)
    fresh = first.read_room_temperature(ref)
    assert first.runtime_entity_ref(fresh) == entity

    # Byte-identical materialized room is a new real world owner after reset.
    recreated, = first.apply_world_setup(setup).typed_platform_spawn_results
    assert recreated.materialized
    ref.entity_id = recreated.entity_id
    recreated_entity = first.runtime_entity_ref(first.read_room_temperature(ref))
    assert recreated_entity.world.incarnation == entity.world.incarnation
    assert recreated_entity.world.world_generation != entity.world.world_generation
    assert recreated_entity != entity
    assert not first.runtime_entity_ref_is_current(entity)
    assert first.runtime_entity_ref_is_current(recreated_entity)
    first.resize(0)
    assert not first.runtime_entity_ref_is_current(recreated_entity)


def _episode_room(runtime: object, setup: object) -> object:
    outcome, = runtime.apply_world_setup(setup).typed_platform_spawn_results
    assert outcome.materialized and outcome.admitted
    ref = ef_py.WorldEntityRef()
    ref.entity_id = outcome.entity_id
    return ref


def test_selected_native_room_episode_request_result_exact_publication() -> None:
    _, descriptor = _ordinary_room_descriptor()
    setup = _ordinary_room_setup(descriptor)
    plan = PLAN_PATH.read_text(encoding="utf-8")
    first = ef_py.RuntimeFacade(1, plan)
    second = ef_py.RuntimeFacade(1, plan)
    ref = _episode_room(first, setup)
    foreign_ref = _episode_room(second, setup)
    old = first.read_room_temperature(ref)
    # Neither initial publication nor previous legacy step is a tracked result.
    with pytest.raises(ValueError, match="no selected runtime episode"):
        first.runtime_result_ref(old)
    first.step_batch()
    second.step_batch()
    selected = first.read_room_temperature(ref)
    other = second.read_room_temperature(foreign_ref)
    assert selected.publication_index == other.publication_index == 1
    with pytest.raises(ValueError):
        first.runtime_episode_ref(other)
    episode = first.runtime_episode_ref(selected)
    foreign_episode = second.runtime_episode_ref(other)
    assert episode.well_formed() and foreign_episode.well_formed()
    assert episode.world == first.runtime_world_ref()
    assert episode != foreign_episode and episode.episode_id.well_formed()
    assert episode.episode_generation > 0
    assert first.runtime_episode_ref_is_current(episode)
    assert not second.runtime_episode_ref_is_current(episode)
    assert first.runtime_episode_ref(selected) == episode
    with pytest.raises(ValueError, match="no current completed runtime result"):
        first.runtime_request_ref(selected)
    first.step_batch()
    second.step_batch()
    current = first.read_room_temperature(ref)
    other = second.read_room_temperature(foreign_ref)
    result = first.runtime_result_ref(current)
    request = first.runtime_request_ref(current)
    assert result.well_formed() and request.well_formed()
    assert result.request == request and request.episode == episode
    # Admission sequence is not fabricated from the room publication index.
    assert request.request_sequence == 1 and current.publication_index == 2
    assert first.runtime_result_ref(current.reproject("celsius")) == result
    assert first.runtime_episode_ref(current) == episode
    assert first.runtime_request_ref_is_current(request)
    assert first.runtime_result_ref_is_current(result)
    # A detached current result identifies the receipt; it is not source truth.
    with pytest.raises(TypeError):
        first.runtime_result_ref(result)
    assert not second.runtime_request_ref_is_current(request)
    assert not second.runtime_result_ref_is_current(result)
    assert second.runtime_result_ref(other) != result
    for readout in (selected, other):
        with pytest.raises(ValueError):
            first.runtime_result_ref(readout)
    with pytest.raises(AttributeError):
        request.request_sequence = 0
    with pytest.raises(AttributeError):
        result.request.episode.episode_generation = 0
    for shape in (ef_py.RuntimeEpisodeRef, ef_py.RuntimeRequestRef, ef_py.RuntimeResultRef):
        with pytest.raises(TypeError):
            shape()
    first.step_batch()
    next_readout = first.read_room_temperature(ref)
    next_result = first.runtime_result_ref(next_readout)
    assert next_result.request.episode == episode
    assert next_result.request.request_sequence == 2
    assert first.runtime_result_ref_is_current(next_result)
    assert not first.runtime_request_ref_is_current(request)
    assert not first.runtime_result_ref_is_current(result)
    assert first.runtime_episode_ref_is_current(episode)


def test_selected_native_room_episode_refuses_other_sources_and_retired_scope() -> None:
    _, descriptor = _ordinary_room_descriptor()
    setup = _ordinary_room_setup(descriptor)
    another = _request_for_descriptor(0, descriptor, "another-room")
    another.side = ef_py.Side.Neutral
    another.vx = another.z = 0.0
    setup.typed_platform_spawn_requests = [*setup.typed_platform_spawn_requests, another]
    runtime = ef_py.RuntimeFacade(1, PLAN_PATH.read_text(encoding="utf-8"))
    rooms = runtime.apply_world_setup(setup).typed_platform_spawn_results
    assert len(rooms) == 2 and all(value.materialized for value in rooms)
    refs = []
    for room in rooms:
        local = ef_py.WorldEntityRef()
        local.entity_id = room.entity_id
        refs.append(local)
    first, second = refs
    episode = runtime.runtime_episode_ref(runtime.read_room_temperature(first))
    with pytest.raises(ValueError, match="selection changed"):
        runtime.runtime_episode_ref(runtime.read_room_temperature(second))
    runtime.step_batch()
    result = runtime.runtime_result_ref(runtime.read_room_temperature(first))
    # Both rooms publish, but only the explicitly selected one has a tracked result.
    with pytest.raises(ValueError):
        runtime.runtime_result_ref(runtime.read_room_temperature(second))
    runtime.resize(2)
    assert runtime.runtime_world_ref_is_current(episode.world)
    assert not runtime.runtime_episode_ref_is_current(episode)
    assert not runtime.runtime_result_ref_is_current(result)
    with pytest.raises(ValueError, match="one selected"):
        runtime.runtime_episode_ref(runtime.read_room_temperature(first))
    runtime.resize(1)
    # The old world survives, but crossing unsupported batch scope cannot
    # resurrect a previous selected episode or result (composition epoch fence).
    assert runtime.runtime_world_ref_is_current(episode.world)
    assert not runtime.runtime_episode_ref_is_current(episode)
    with pytest.raises(ValueError, match="selection changed"):
        runtime.runtime_episode_ref(runtime.read_room_temperature(first))
    _, descriptor = _ordinary_room_descriptor()
    new_ref = _episode_room(runtime, _ordinary_room_setup(descriptor))
    new_readout = runtime.read_room_temperature(new_ref)
    new_episode = runtime.runtime_episode_ref(new_readout)
    assert new_episode != episode and new_episode.world != episode.world
    with pytest.raises(ValueError):
        runtime.runtime_result_ref(new_readout)
    runtime.step_batch()
    new_result = runtime.runtime_result_ref(runtime.read_room_temperature(new_ref))
    assert new_result.request.episode == new_episode
    assert new_result.request.request_sequence == 1
    runtime.resize(0)
    assert not runtime.runtime_episode_ref_is_current(new_episode)
    assert not runtime.runtime_result_ref_is_current(new_result)


def test_selected_native_room_episode_failed_step_cannot_publish_result() -> None:
    _, descriptor = _ordinary_room_descriptor()
    setup = _ordinary_room_setup(descriptor)
    # Existing finite neutral reference-physics stability refusal; no fake
    # step, injected callback, or replacement runtime owner.
    bad = _request(0, 100.0)
    bad.side = ef_py.Side.Neutral
    setup.typed_platform_spawn_requests = [*setup.typed_platform_spawn_requests, bad]
    runtime = ef_py.RuntimeFacade(1, PLAN_PATH.read_text(encoding="utf-8"))
    room, failed_model = runtime.apply_world_setup(setup).typed_platform_spawn_results
    assert room.materialized and failed_model.materialized
    ref = ef_py.WorldEntityRef()
    ref.entity_id = room.entity_id
    initial = runtime.read_room_temperature(ref)
    episode = runtime.runtime_episode_ref(initial)
    assert runtime.runtime_episode_ref_is_current(episode)
    with pytest.raises(RuntimeError, match="stability contract"):
        runtime.step_batch()
    assert not runtime.batch_failure_status().healthy
    assert not runtime.runtime_episode_ref_is_current(episode)
    with pytest.raises(ValueError):
        runtime.runtime_result_ref(initial)
    runtime.reset_batch()
    _, descriptor = _ordinary_room_descriptor()
    ref = _episode_room(runtime, _ordinary_room_setup(descriptor))
    fresh = runtime.read_room_temperature(ref)
    fresh_episode = runtime.runtime_episode_ref(fresh)
    assert fresh_episode != episode
    assert not runtime.runtime_episode_ref_is_current(episode)
    assert runtime.runtime_episode_ref_is_current(fresh_episode)
    runtime.step_batch()
    result = runtime.runtime_result_ref(runtime.read_room_temperature(ref))
    assert result.request.episode == fresh_episode and result.request.request_sequence == 1
