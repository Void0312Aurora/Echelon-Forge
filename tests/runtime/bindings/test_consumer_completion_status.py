"""Real selected Native completion status, exact source and lifetime."""
from __future__ import annotations

import pytest

from python.runtime_bootstrap import ensure_repo_imports

ensure_repo_imports()

from echelon_forge_sdk.contracts.consumer_completion import ROOM_COMPLETION_STATUS_SERVICE  # noqa: E402
from echelon_forge_sdk.contracts.consumer_host import (  # noqa: E402
    ConsumerRefusal, ConsumerRefusalReason, OperationAdmission, OperationProgress,
)
from python.simulation.consumer_completion import (  # noqa: E402
    RoomCompletionStatusService, create_room_completion_status_host,
)
from python.simulation.native_identity_projection import (  # noqa: E402
    project_native_entity_ref, project_native_request_ref, project_native_result_ref,
)
from python.simulation.room_temperature_observation import (  # noqa: E402
    RoomObservationRefusal, RoomTemperatureObservationOwner,
)
from tests.runtime.bindings.test_room_temperature_policy_observation import _worlds  # noqa: E402


def _selected():
    runtime, _, (ref,) = _worlds()
    initial = runtime.read_room_temperature(ref)
    room = runtime.runtime_entity_ref(initial)
    runtime.runtime_episode_ref(initial)
    # There is no public completion/admission at selection time.
    with pytest.raises(ValueError):
        runtime.runtime_result_ref(initial)
    runtime.step_batch()
    published = runtime.read_room_temperature(ref)
    result = runtime.runtime_result_ref(published)
    return runtime, ref, published, room, result


def _reader(host):
    route = ROOM_COMPLETION_STATUS_SERVICE
    return host.attach(route).service(route.family, contract_ref=route.contract_ref, contract_version=route.contract_version)


def _service(owner, *, version="1"):
    return RoomCompletionStatusService(
        owner, contract_ref=ROOM_COMPLETION_STATUS_SERVICE.contract_ref, contract_version=version,
    )


def _assert_unavailable(status, selected):
    assert status.selected == selected
    assert status.admission is OperationAdmission.UNKNOWN
    assert status.progress is OperationProgress.STATUS_UNAVAILABLE
    assert status.request_ref is None and status.terminal_outcome is None


def test_selected_status_actual_completion_not_local_attempt_and_retires_exactly():
    runtime, ref, published, room, result = _selected()
    owner = RoomTemperatureObservationOwner(runtime, room, expected_result=result)
    host = create_room_completion_status_host(owner)
    first, second = _reader(host), _reader(host)
    status = first.read()
    assert status.admission is OperationAdmission.ADMITTED
    assert status.progress is OperationProgress.TERMINAL
    assert status.request_ref.data == project_native_request_ref(result.request)[0]
    assert status.selected.entity_ref.data == project_native_entity_ref(room)[0]
    assert status.selected.result_ref.data == project_native_result_ref(result)[0]
    assert status.terminal_outcome.selected == status.selected
    assert status.terminal_outcome.publication_index == published.publication_index
    assert second.read() == status
    assert runtime.read_room_temperature(ref).publication_index == published.publication_index
    first.close()
    assert second.read() == status
    with pytest.raises(ConsumerRefusal) as closed:
        first.read()
    assert closed.value.reason is ConsumerRefusalReason.LOCAL_ACCESS_CLOSED
    assert runtime.runtime_result_ref_is_current(result)
    runtime.step_batch()
    assert runtime.runtime_entity_ref_is_current(room)
    assert not runtime.runtime_result_ref_is_current(result)
    _assert_unavailable(second.read(), status.selected)
    _assert_unavailable(second.read(), status.selected)
    assert status.admission is OperationAdmission.ADMITTED  # retained point-in-time fact
    with pytest.raises(ConsumerRefusal) as stale_attach:
        _reader(host)
    assert stale_attach.value.reason is ConsumerRefusalReason.OWNER_REFUSED
    new_readout = runtime.read_room_temperature(ref)
    new_result = runtime.runtime_result_ref(new_readout)
    replacement = _service(RoomTemperatureObservationOwner(runtime, room, expected_result=new_result))
    replacement_status = replacement.read()
    assert replacement_status.selected != status.selected
    runtime.resize(0)
    _assert_unavailable(second.read(), status.selected)
    _assert_unavailable(replacement.read(), replacement_status.selected)
    host.close()


def test_selected_completion_needs_actual_exact_same_owner_binding():
    runtime, _, _, room, result = _selected()
    foreign_runtime, _, _, foreign_room, foreign_result = _selected()
    with pytest.raises(RoomObservationRefusal):
        RoomTemperatureObservationOwner(runtime, room, expected_result=foreign_result)
    with pytest.raises(RoomObservationRefusal):
        RoomTemperatureObservationOwner(foreign_runtime, room, expected_result=result)
    with pytest.raises(RoomObservationRefusal):
        RoomTemperatureObservationOwner(runtime, foreign_room, expected_result=result)
    with pytest.raises(ConsumerRefusal) as no_result:
        _service(RoomTemperatureObservationOwner(runtime, room))
    assert no_result.value.reason is ConsumerRefusalReason.UNSUPPORTED_CONTRACT
    owner = RoomTemperatureObservationOwner(runtime, room, expected_result=result)
    with pytest.raises(ConsumerRefusal) as wrong_version:
        _service(owner, version="2")
    assert wrong_version.value.reason is ConsumerRefusalReason.UNSUPPORTED_CONTRACT


def test_selected_completion_unexpected_owner_failure_is_not_terminal_or_unavailable(monkeypatch):
    runtime, _, _, room, result = _selected()
    owner = RoomTemperatureObservationOwner(runtime, room, expected_result=result)
    consumer = _service(owner)

    def unexpected(_):
        raise RuntimeError("unexpected owner error")

    monkeypatch.setattr(RoomTemperatureObservationOwner, "read_selected", unexpected)
    with pytest.raises(RuntimeError, match="unexpected owner error"):
        consumer.read()



def test_reset_retires_held_completion_without_rewriting_history():
    runtime, _, _, room, result = _selected()
    host = create_room_completion_status_host(RoomTemperatureObservationOwner(runtime, room, expected_result=result))
    consumer = _reader(host)
    historical = consumer.read()
    runtime.reset_batch()
    assert not runtime.runtime_result_ref_is_current(result)
    _assert_unavailable(consumer.read(), historical.selected)
    assert historical.terminal_outcome is not None  # retained value, not currentness
    with pytest.raises(ConsumerRefusal) as stale:
        _reader(host)
    assert stale.value.reason is ConsumerRefusalReason.OWNER_REFUSED
    host.close()
