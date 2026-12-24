"""Actual pre-effect ordinary-room admission and bounded Native retention."""
from __future__ import annotations

import pytest

from python.runtime_bootstrap import ensure_repo_imports

ensure_repo_imports()
import ef_py  # noqa: E402

from echelon_forge_sdk.contracts.consumer_completion import (  # noqa: E402
    ROOM_STEP_STATUS_SERVICE, RoomStepRecordState,
)
from echelon_forge_sdk.contracts.consumer_host import (  # noqa: E402
    ConsumerRefusal, ConsumerRefusalReason, OperationAdmission, OperationProgress,
)
from python.simulation.consumer_completion import create_room_step_status_host  # noqa: E402
from python.simulation.native_identity_projection import project_native_request_ref, project_native_result_ref  # noqa: E402
from tests.runtime.bindings.test_room_temperature_policy_observation import _worlds  # noqa: E402
from tests.runtime.bindings.test_reference_physics_facade_bindings import (  # noqa: E402
    PLAN_PATH, _ordinary_room_descriptor, _ordinary_room_setup, _request,
)


def _selected():
    runtime, _, (ref,) = _worlds()
    initial = runtime.read_room_temperature(ref)
    source = runtime.runtime_entity_ref(initial)
    episode = runtime.runtime_episode_ref(initial)
    return runtime, ref, source, episode, initial


def _reader(host):
    route = ROOM_STEP_STATUS_SERVICE
    return host.attach(route).service(route.family, contract_ref=route.contract_ref, contract_version=route.contract_version)


def _state(reader, expected, progress, admission=OperationAdmission.ADMITTED):
    status = reader.read()
    assert status.state is expected
    assert status.progress is progress
    assert status.admission is admission
    return status


def test_actual_pre_effect_admission_and_retained_exact_success():
    runtime, ref, source, episode, initial = _selected()
    request = runtime.admit_selected_room_step(episode, source)
    assert request.episode == episode and request.request_sequence > 0
    assert not runtime.runtime_request_ref_is_current(request)  # only current completed request
    with pytest.raises(ValueError):
        runtime.runtime_request_ref(initial)
    assert runtime.read_room_temperature(ref).publication_index == initial.publication_index
    host = create_room_step_status_host(runtime, source, request)
    reader, independent = _reader(host), _reader(host)
    pending = _state(reader, RoomStepRecordState.ADMITTED, OperationProgress.PENDING)
    assert pending.request_ref.data == project_native_request_ref(request)[0]
    assert pending.terminal_outcome is None and pending.terminal_result_ref is None
    assert pending.selected.before_publication_index == initial.publication_index
    assert runtime.read_room_temperature(ref).publication_index == initial.publication_index
    with pytest.raises(ValueError, match="occupied"):
        runtime.admit_selected_room_step(episode, source)
    with pytest.raises(ValueError, match="nonpending"):
        runtime.release_selected_room_step_status(request)
    independent.close()

    runtime.execute_admitted_room_step(request)
    publication = runtime.read_room_temperature(ref)
    assert publication.publication_index == initial.publication_index + 1
    native_result = runtime.runtime_result_ref(publication)
    assert native_result.request == request
    assert runtime.runtime_request_ref_is_current(request)
    published = _state(reader, RoomStepRecordState.PUBLISHED, OperationProgress.TERMINAL)
    assert published.terminal_outcome.publication_index == publication.publication_index
    assert published.terminal_result_ref.data == project_native_result_ref(native_result)[0]
    assert published.terminal_outcome.selected.request_ref == pending.request_ref
    with pytest.raises(ValueError, match="pending"):
        runtime.execute_admitted_room_step(request)
    assert runtime.read_room_temperature(ref).publication_index == publication.publication_index

    # Legacy execution cannot replace historical status or reuse the sequence.
    runtime.step_batch()
    assert not runtime.runtime_result_ref_is_current(native_result)
    legacy_result = runtime.runtime_result_ref(runtime.read_room_temperature(ref))
    assert legacy_result.request.request_sequence > request.request_sequence
    assert reader.read() == published
    runtime.reset_batch()
    assert not runtime.runtime_episode_ref_is_current(episode)
    assert reader.read() == published
    reattached = _reader(host)
    assert reattached.read() == published
    runtime.release_selected_room_step_status(request)
    assert runtime.selected_room_step_status(request) is None
    unavailable = _state(reader, RoomStepRecordState.NOT_RETAINED, OperationProgress.STATUS_UNAVAILABLE,
                         OperationAdmission.UNKNOWN)
    assert unavailable.request_ref is None and unavailable.terminal_outcome is None and unavailable.terminal_result_ref is None
    assert reattached.read() == unavailable
    with pytest.raises(ConsumerRefusal) as absent:
        _reader(host)
    assert absent.value.reason is ConsumerRefusalReason.OWNER_REFUSED
    assert published.terminal_outcome is not None  # previous detached observation
    host.close()


def test_owner_explicit_pre_execution_cancel_and_legacy_no_adoption():
    runtime, ref, source, episode, initial = _selected()
    first = runtime.admit_selected_room_step(episode, source)
    host = create_room_step_status_host(runtime, source, first)
    reader = _reader(host)
    runtime.cancel_admitted_room_step_before_execution(first)
    cancelled = _state(reader, RoomStepRecordState.NOT_EXECUTED, OperationProgress.TERMINAL)
    assert cancelled.terminal_outcome.selected == cancelled.selected
    cancelled_native = runtime.selected_room_step_status(first).result
    assert cancelled_native.request == first and not runtime.runtime_result_ref_is_current(cancelled_native)
    assert cancelled.terminal_result_ref.data == project_native_result_ref(cancelled_native)[0]
    assert runtime.read_room_temperature(ref).publication_index == initial.publication_index
    with pytest.raises(ValueError, match="pending"):
        runtime.execute_admitted_room_step(first)
    runtime.release_selected_room_step_status(first)
    second = runtime.admit_selected_room_step(episode, source)
    assert second.request_sequence > first.request_sequence
    second_host = create_room_step_status_host(runtime, source, second)
    second_reader = _reader(second_host)
    runtime.step_batch()
    legacy = runtime.runtime_result_ref(runtime.read_room_temperature(ref))
    assert legacy.request != second and legacy.request.request_sequence > second.request_sequence
    _state(second_reader, RoomStepRecordState.NOT_EXECUTED, OperationProgress.TERMINAL)
    with pytest.raises(ValueError, match="pending"):
        runtime.execute_admitted_room_step(second)
    runtime.release_selected_room_step_status(second)
    third = runtime.admit_selected_room_step(episode, source)
    assert third.request_sequence > legacy.request.request_sequence
    third_host = create_room_step_status_host(runtime, source, third)
    third_reader = _reader(third_host)
    runtime.reset_batch()
    _state(third_reader, RoomStepRecordState.NOT_EXECUTED, OperationProgress.TERMINAL)
    with pytest.raises(ValueError, match="pending"):
        runtime.execute_admitted_room_step(third)
    runtime.release_selected_room_step_status(third)
    host.close()
    second_host.close()
    third_host.close()


def test_foreign_and_wrong_exact_identity_neither_acquire_nor_execute():
    runtime, ref, source, episode, initial = _selected()
    foreign, foreign_ref, foreign_source, foreign_episode, foreign_initial = _selected()
    request = runtime.admit_selected_room_step(episode, source)
    with pytest.raises(ValueError, match="exact current"):
        foreign.admit_selected_room_step(episode, source)
    with pytest.raises(ValueError, match="exact current"):
        runtime.admit_selected_room_step(episode, foreign_source)
    with pytest.raises(ValueError, match="pending"):
        foreign.execute_admitted_room_step(request)
    assert foreign.selected_room_step_status(request) is None
    foreign_request = foreign.admit_selected_room_step(foreign_episode, foreign_source)
    assert runtime.selected_room_step_status(foreign_request) is None
    with pytest.raises(ConsumerRefusal) as wrong:
        _reader(create_room_step_status_host(runtime, foreign_source, request))
    assert wrong.value.reason is ConsumerRefusalReason.OWNER_REFUSED
    with pytest.raises(ConsumerRefusal) as wrong:
        _reader(create_room_step_status_host(foreign, source, request))
    assert wrong.value.reason is ConsumerRefusalReason.OWNER_REFUSED
    assert runtime.read_room_temperature(ref).publication_index == initial.publication_index
    assert foreign.read_room_temperature(foreign_ref).publication_index == foreign_initial.publication_index


def test_actual_native_failed_advance_retains_admission_not_fabricated_terminal_effect():
    _, descriptor = _ordinary_room_descriptor()
    setup = _ordinary_room_setup(descriptor)
    # Existing actual neutral reference-physics stability refusal.
    bad = _request(0, 100.0)
    bad.side = ef_py.Side.Neutral
    setup.typed_platform_spawn_requests = [*setup.typed_platform_spawn_requests, bad]
    runtime = ef_py.RuntimeFacade(1, PLAN_PATH.read_text(encoding="utf-8"))
    room, failed_model = runtime.apply_world_setup(setup).typed_platform_spawn_results
    assert room.materialized and failed_model.materialized
    ref = ef_py.WorldEntityRef()
    ref.entity_id = room.entity_id
    initial = runtime.read_room_temperature(ref)
    source = runtime.runtime_entity_ref(initial)
    episode = runtime.runtime_episode_ref(initial)
    request = runtime.admit_selected_room_step(episode, source)
    host = create_room_step_status_host(runtime, source, request)
    reader = _reader(host)
    _state(reader, RoomStepRecordState.ADMITTED, OperationProgress.PENDING)
    with pytest.raises(RuntimeError, match="stability contract"):
        runtime.execute_admitted_room_step(request)
    assert not runtime.batch_failure_status().healthy
    assert not runtime.runtime_request_ref_is_current(request)
    status = _state(reader, RoomStepRecordState.OUTCOME_UNAVAILABLE, OperationProgress.STATUS_UNAVAILABLE)
    assert status.request_ref is not None and status.terminal_outcome is None
    failed_native = runtime.selected_room_step_status(request).result
    assert failed_native.request == request and not runtime.runtime_result_ref_is_current(failed_native)
    assert status.terminal_result_ref.data == project_native_result_ref(failed_native)[0]
    with pytest.raises(ValueError, match="pending"):
        runtime.execute_admitted_room_step(request)
    runtime.reset_batch()
    assert reader.read() == status
    runtime.release_selected_room_step_status(request)
    _state(reader, RoomStepRecordState.NOT_RETAINED, OperationProgress.STATUS_UNAVAILABLE, OperationAdmission.UNKNOWN)
    host.close()
