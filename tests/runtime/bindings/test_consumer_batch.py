"""Real selected multi-World observation and detached typed buffer semantics."""

from dataclasses import replace

import pytest

from python.runtime_bootstrap import ensure_repo_imports

ensure_repo_imports()

from echelon_forge_sdk.client.transport import EmbeddedConsumerTransport  # noqa: E402
from echelon_forge_sdk.contracts.consumer_batch import (  # noqa: E402
    ROOM_TEMPERATURE_BATCH_SERVICE,
    RoomTemperatureBatchReading,
)
from echelon_forge_sdk.contracts.consumer_host import (  # noqa: E402
    ConsumerRefusal, ConsumerRefusalReason, SelectedReadService,
)
from python.simulation.consumer_batch import create_room_temperature_batch_read_host  # noqa: E402
from python.simulation.room_temperature_observation import RoomTemperatureObservationOwner  # noqa: E402
from tests.runtime.bindings.consumer_neutral_owner_fixtures import _worlds  # noqa: E402


def _owner(runtime, ref):
    return RoomTemperatureObservationOwner(runtime, runtime.runtime_entity_ref(runtime.read_room_temperature(ref)))


def _reader(connection):
    selection = ROOM_TEMPERATURE_BATCH_SERVICE
    session = connection.host.attach(selection)
    return session.service(selection.family, contract_ref=selection.contract_ref,
                           contract_version=selection.contract_version)


def test_actual_ordered_batch_mixed_retired_sources_and_independent_sessions():
    runtime, _, refs = _worlds(3)
    ordered = (refs[2], refs[0], refs[1])
    owners = tuple(_owner(runtime, ref) for ref in ordered)
    host = create_room_temperature_batch_read_host(owners)
    first_connection = EmbeddedConsumerTransport().connect(host)
    second_connection = EmbeddedConsumerTransport().connect(host)
    first, second = _reader(first_connection), _reader(second_connection)
    assert isinstance(first, SelectedReadService)
    initial = first.read()
    assert initial.values.shape == (3, 2)
    assert initial.values.validity == b"\1\0" * 3
    assert initial == second.read()
    for index, ref in enumerate(ordered):
        actual = runtime.read_room_temperature(ref)
        assert initial.values.row_values(index) == (actual.source_temperature_kelvin, None)
        assert initial.members[index].publication.position.cursor.publication_index == actual.publication_index
    runtime.step_batch()
    later = second.read()
    assert later.values.validity == b"\1\1" * 3
    assert all(member.publication.position.cursor.publication_index == 1 for member in later.members)
    assert initial.values.validity == b"\1\0" * 3
    assert initial.members[0].publication.position.cursor.publication_index == 0

    runtime.resize(2)
    assert not runtime.runtime_entity_ref_is_current(owners[0].expected_room)
    assert all(runtime.runtime_entity_ref_is_current(owner.expected_room) for owner in owners[1:])
    mixed = second.read()
    assert mixed.values.validity == b"\0\0\1\1\1\1"
    assert mixed.values.row_values(0) == (None, None)
    assert mixed.members[0].refusal is ConsumerRefusalReason.OWNER_REFUSED
    assert mixed.members[0].source == initial.members[0].source
    for index, ref in enumerate(ordered[1:], start=1):
        actual = runtime.read_room_temperature(ref)
        assert mixed.values.row_values(index) == (
            actual.source_temperature_kelvin, actual.source_publication_interval_seconds,
        )
        assert mixed.members[index].source == initial.members[index].source
    # Consumer cannot reinterpret missing data as an apparently successful row.
    with pytest.raises(ValueError):
        RoomTemperatureBatchReading(mixed.members, later.values)
    first_connection.close()
    with pytest.raises(ConsumerRefusal) as refused:
        first.read()
    assert refused.value.reason is ConsumerRefusalReason.LOCAL_ACCESS_CLOSED
    assert second.read() == mixed
    runtime.resize(0)
    retired = second.read()
    assert all(member.refusal is ConsumerRefusalReason.OWNER_REFUSED for member in retired.members)
    assert retired.values.validity == b"\0" * 6
    assert mixed.values.row_values(1) is not None
    second_connection.close()
    host.close()


def test_trusted_assembly_refuses_duplicate_foreign_or_wrong_contract():
    runtime, _, (ref,) = _worlds()
    other_runtime, _, (other_ref,) = _worlds()
    owner, other = _owner(runtime, ref), _owner(other_runtime, other_ref)
    for wrong in ((), (owner, owner), (owner, other), [owner]):
        with pytest.raises(ValueError):
            create_room_temperature_batch_read_host(wrong)
    host = create_room_temperature_batch_read_host((owner,))
    connection = EmbeddedConsumerTransport().connect(host)
    with pytest.raises(ConsumerRefusal) as refused:
        connection.host.attach(replace(ROOM_TEMPERATURE_BATCH_SERVICE, contract_version="2"))
    assert refused.value.reason is ConsumerRefusalReason.UNSUPPORTED_CONTRACT
    connection.close()
    host.close()



def test_actual_batch_and_single_owner_hosts_share_all_selected_read_fences():
    from python.simulation.consumer_room import create_room_temperature_read_host

    runtime, _, refs = _worlds(count=2)
    owners = tuple(_owner(runtime, ref) for ref in refs)
    batch = create_room_temperature_batch_read_host(owners)
    selection = ROOM_TEMPERATURE_BATCH_SERVICE
    session = batch.attach(selection)
    reader = session.service(
        selection.family, contract_ref=selection.contract_ref, contract_version=selection.contract_version,
    )
    single = create_room_temperature_read_host(owners[0])
    selected, = single.available_selections()
    try:
        with owners[1].embedded_read_fence.enter():
            for call in (lambda: batch.attach(selection), reader.read, session.close, batch.close):
                with pytest.raises(ConsumerRefusal) as refusal:
                    call()
                assert refusal.value.reason is ConsumerRefusalReason.LOCAL_ACCESS_BUSY
            assert not session.closed and not batch.closed
            # Batch failed acquisition must not keep the first guard.
            independent = single.attach(selected)
            single_reader = independent.service(
                selected.family, contract_ref=selected.contract_ref, contract_version=selected.contract_version,
            )
            assert single_reader.read().source_facts["entity"] == owners[0].expected_room
        value = reader.read()
        assert len(value.members) == len(owners)
        assert all(member.publication is not None for member in value.members)
        assert all(runtime.runtime_entity_ref_is_current(owner.expected_room) for owner in owners)
    finally:
        batch.close()
        single.close()
