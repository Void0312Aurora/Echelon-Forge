"""Actual scoped synchronous SDK room read using the maintained native owner."""
from __future__ import annotations

import pytest

from python.runtime_bootstrap import ensure_repo_imports

ensure_repo_imports()

import ef_py  # noqa: E402

from echelon_forge_sdk.contracts.consumer_capabilities import (  # noqa: E402
    ConsumerCapabilityFamily,
    ConsumerDeploymentMode,
)
from echelon_forge_sdk.contracts.consumer_host import (  # noqa: E402
    ConsumerRefusal,
    ConsumerRefusalReason,
    SelectedReadService,
)
from python.simulation.consumer_room import (  # noqa: E402
    RoomTemperatureConsumerService,
    RoomTemperatureReading,
)
from python.simulation.room_temperature_observation import (  # noqa: E402
    ROOM_TEMPERATURE_OBSERVATION,
    RoomObservationRefusal,
    RoomTemperatureObservationOwner,
)
from tests.runtime.bindings.test_room_temperature_policy_observation import _worlds  # noqa: E402


def _service(owner: RoomTemperatureObservationOwner) -> SelectedReadService[RoomTemperatureReading]:
    # Independently selected consumer view and version, not inferred from owner
    # discovery or the returned result.
    return RoomTemperatureConsumerService(
        owner, contract_ref="runtime.ordinary_room_temperature", contract_version="1.0",
    )


def test_local_consumer_reads_actual_owner_and_close_preserves_shared_world():
    runtime, _, (ref,) = _worlds()
    initial = runtime.read_room_temperature(ref)
    room = runtime.runtime_entity_ref(initial)
    owner = RoomTemperatureObservationOwner(runtime, room)
    first = _service(owner)
    second = _service(owner)
    assert first.family is ConsumerCapabilityFamily.WORLD_ENTITY_ACCESS
    assert first.deployment_mode is ConsumerDeploymentMode.EMBEDDED
    assert first.contract_ref == ROOM_TEMPERATURE_OBSERVATION.view_ref
    assert first.contract_version == "1.0"
    old = first.read()
    assert old.contract_ref == first.contract_ref
    assert old.contract_version == first.contract_version
    assert old.values["temperature_kelvin"] == initial.source_temperature_kelvin
    assert old.source_facts["entity"] == room
    assert old.source_facts["binding_id"] == initial.binding_id
    assert old.source_facts["identity_digest"] == initial.identity_digest
    assert old.source_facts["graph_identity_digest"] == initial.graph_identity_digest
    assert old.source_facts["publication_index"] == initial.publication_index == 0
    assert old.source_facts["source_publication_interval_seconds"] is None
    assert "result" not in old.source_facts
    with pytest.raises(TypeError):
        old.values["temperature_kelvin"] = 0.0
    with pytest.raises(TypeError):
        old.source_facts["publication_index"] = 999
    with pytest.raises(AttributeError):
        old.source_facts["entity"].entity_generation = 0

    # Trusted assembly advances the actual owner; the consumer cannot advance
    # it and never treats an earlier returned reading as current.
    runtime.step_batch()
    fresh = second.read()
    assert fresh.source_facts["publication_index"] == 1
    assert fresh.source_facts["entity"] == room
    assert fresh.source_facts["source_publication_interval_seconds"] == 0.25
    assert fresh.values["temperature_kelvin"] == runtime.read_room_temperature(ref).source_temperature_kelvin
    assert old.source_facts["publication_index"] == 0
    first.close()
    first.close()
    with pytest.raises(ConsumerRefusal) as exc:
        first.read()
    assert exc.value.reason is ConsumerRefusalReason.LOCAL_ACCESS_CLOSED
    assert runtime.runtime_entity_ref_is_current(room)
    assert second.read().source_facts["publication_index"] == 1


def test_local_consumer_requires_exact_selection_and_refuses_owner_replacement():
    runtime, setup, (ref,) = _worlds()
    foreign, _, (foreign_ref,) = _worlds()
    selected = runtime.runtime_entity_ref(runtime.read_room_temperature(ref))
    foreign_selected = foreign.runtime_entity_ref(foreign.read_room_temperature(foreign_ref))
    with pytest.raises(RoomObservationRefusal, match="selected_room_not_current"):
        RoomTemperatureObservationOwner(runtime, foreign_selected)
    owner = RoomTemperatureObservationOwner(runtime, selected)
    with pytest.raises(TypeError, match="actual selected observation owner"):
        RoomTemperatureConsumerService(
            selected, contract_ref="runtime.ordinary_room_temperature", contract_version="1.0",
        )
    for ref_name, version in (
        ("other", "1.0"), ("runtime.ordinary_room_temperature", "1.1"),
        ("runtime.ordinary_room_temperature", 1.0),
    ):
        with pytest.raises(ConsumerRefusal) as exc:
            RoomTemperatureConsumerService(owner, contract_ref=ref_name, contract_version=version)
        assert exc.value.reason is ConsumerRefusalReason.UNSUPPORTED_CONTRACT
    consumer = _service(owner)
    assert consumer.read().source_facts["entity"] == selected
    new_room, = runtime.apply_world_setup(setup).typed_platform_spawn_results
    assert new_room.admitted and new_room.materialized
    local = ef_py.WorldEntityRef()
    local.world_index = new_room.world_index
    local.entity_id = new_room.entity_id
    new_selected = runtime.runtime_entity_ref(runtime.read_room_temperature(local))
    assert new_selected != selected
    with pytest.raises(ConsumerRefusal) as exc:
        consumer.read()
    assert exc.value.reason is ConsumerRefusalReason.OWNER_REFUSED
    assert exc.value.diagnostic == "room_observation.selected_room_not_current"
    replacement = _service(RoomTemperatureObservationOwner(runtime, new_selected))
    assert replacement.read().source_facts["entity"] == new_selected
    runtime.resize(0)
    with pytest.raises(ConsumerRefusal) as exc:
        replacement.read()
    assert exc.value.reason is ConsumerRefusalReason.OWNER_REFUSED
    # A newly assembled stale owner refuses before it can become a service.
    with pytest.raises(RoomObservationRefusal, match="selected_room_not_current"):
        RoomTemperatureObservationOwner(runtime, new_selected)


def test_result_scoped_read_preserves_actual_owner_evidence_not_sdk_request_id():
    runtime, _, (ref,) = _worlds()
    initial = runtime.read_room_temperature(ref)
    room = runtime.runtime_entity_ref(initial)
    episode = runtime.runtime_episode_ref(initial)
    runtime.step_batch()
    published = runtime.read_room_temperature(ref)
    result = runtime.runtime_result_ref(published)
    owner = RoomTemperatureObservationOwner(runtime, room, expected_result=result)
    service = _service(owner)
    reading = service.read()
    facts = reading.source_facts
    assert facts["entity"] == room
    assert facts["episode"] == episode
    assert facts["request"] == result.request
    assert facts["result"] == result
    assert facts["publication_index"] == published.publication_index
    # The selected result is evidence of an earlier native operation, never
    # a new admission, cancellation or result correlation for this read.
    assert service.read().source_facts["result"] == result
    runtime.step_batch()
    assert runtime.runtime_entity_ref_is_current(room)
    with pytest.raises(ConsumerRefusal) as exc:
        service.read()
    assert exc.value.reason is ConsumerRefusalReason.OWNER_REFUSED
    assert exc.value.diagnostic == "room_observation.selected_result_mismatch"
    assert reading.source_facts["result"] == result


def test_adapter_preserves_unexpected_owner_errors(monkeypatch):
    runtime, _, (ref,) = _worlds()
    room = runtime.runtime_entity_ref(runtime.read_room_temperature(ref))
    service = _service(RoomTemperatureObservationOwner(runtime, room))

    def unexpected_failure(_):
        raise RuntimeError("unexpected implementation failure")

    monkeypatch.setattr(RoomTemperatureObservationOwner, "read_selected", unexpected_failure)
    with pytest.raises(RuntimeError, match="unexpected implementation failure") as exc:
        service.read()
    assert not isinstance(exc.value, ConsumerRefusal)
