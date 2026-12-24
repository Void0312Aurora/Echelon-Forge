"""Independent client transport over two real, different selected owner services."""
from __future__ import annotations

from dataclasses import replace

import pytest

from python.runtime_bootstrap import ensure_repo_imports

ensure_repo_imports()

import ef_py  # noqa: E402

from echelon_forge_sdk.client.transport import EmbeddedConsumerTransport  # noqa: E402
from echelon_forge_sdk.contracts.consumer_capabilities import (  # noqa: E402
    ConsumerCapabilityFamily,
    ConsumerDeploymentMode,
)
from echelon_forge_sdk.contracts.consumer_host import (  # noqa: E402
    ConsumerRefusal,
    ConsumerRefusalReason,
    ConsumerServiceSelection,
    SelectedReadService,
)
from python.simulation.consumer_host import EmbeddedReadHost  # noqa: E402
from python.simulation.consumer_record import NeutralTextRecordConsumerService  # noqa: E402
from python.simulation.consumer_room import create_room_temperature_read_host  # noqa: E402
from python.simulation.neutral_record_transfer import record_world_text  # noqa: E402
from python.simulation.room_temperature_observation import RoomTemperatureObservationOwner  # noqa: E402
from tests.runtime.bindings.test_neutral_record_transfer import _selection, _source  # noqa: E402
from tests.runtime.bindings.test_room_temperature_policy_observation import _worlds  # noqa: E402


def _attach_read(connection, selection):
    session = connection.host.attach(selection)
    reader = session.service(
        selection.family, contract_ref=selection.contract_ref,
        contract_version=selection.contract_version,
    )
    assert isinstance(reader, SelectedReadService)
    assert reader.deployment_mode is ConsumerDeploymentMode.EMBEDDED
    assert selection.matches(
        reader.family, contract_ref=reader.contract_ref,
        contract_version=reader.contract_version,
    )
    return session, reader


def _room_host(runtime, ref):
    room = runtime.runtime_entity_ref(runtime.read_room_temperature(ref))
    return create_room_temperature_read_host(RoomTemperatureObservationOwner(runtime, room))


def _refused(call, reason):
    with pytest.raises(ConsumerRefusal) as exc:
        call()
    assert exc.value.reason is reason


def test_actual_client_sessions_are_independent_across_connections_and_selected_worlds():
    runtime, _, refs = _worlds(2)
    selection = ConsumerServiceSelection(
        ConsumerCapabilityFamily.WORLD_ENTITY_ACCESS, "runtime.ordinary_room_temperature", "1.0",
    )
    first_host = _room_host(runtime, refs[0])
    second_host = _room_host(runtime, refs[1])
    transport = EmbeddedConsumerTransport()
    connection = transport.connect(first_host)
    shared = transport.connect(first_host)
    independent = transport.connect(second_host)
    own, first = _attach_read(connection, selection)
    another, another_reader = _attach_read(connection, selection)
    elsewhere, shared_reader = _attach_read(shared, selection)
    other_world, independent_reader = _attach_read(independent, selection)
    first_result = first.read()
    independent_result = independent_reader.read()
    assert first_result.source_facts["entity"] != independent_result.source_facts["entity"]
    assert shared_reader.read() == first_result

    # This native advancement belongs to the trusted assembly, not the SDK.
    runtime.step_batch()
    assert shared_reader.read().source_facts["publication_index"] == 1
    assert first_result.source_facts["publication_index"] == 0
    saved_access = connection.host
    connection.close()
    assert own.closed and another.closed and first.closed and another_reader.closed
    _refused(first.read, ConsumerRefusalReason.LOCAL_ACCESS_CLOSED)
    _refused(lambda: saved_access.attach(selection), ConsumerRefusalReason.LOCAL_ACCESS_CLOSED)
    assert not elsewhere.closed and not other_world.closed
    assert not first_host.closed and not second_host.closed
    assert shared_reader.read().source_facts["publication_index"] == 1
    assert independent_reader.read().source_facts["publication_index"] == 1
    assert runtime.runtime_entity_ref_is_current(first_result.source_facts["entity"])

    # A fresh client attaches through the same still-open owner-bound endpoint.
    reconnected = transport.connect(first_host)
    fresh, fresh_reader = _attach_read(reconnected, selection)
    assert fresh_reader.read().source_facts["publication_index"] == 1
    first_host.close()
    assert fresh.closed and elsewhere.closed, "owner Host close revokes its own local access"
    assert not other_world.closed
    _refused(lambda: reconnected.host.attach(selection), ConsumerRefusalReason.LOCAL_ACCESS_CLOSED)
    assert runtime.runtime_entity_ref_is_current(first_result.source_facts["entity"])
    assert independent_reader.read().source_facts["publication_index"] == 1
    for client in (shared, independent, reconnected):
        client.close()
    second_host.close()


def test_same_client_protocol_reads_different_actual_owner_and_does_not_refresh_revision():
    world = _selection(ef_py.RuntimeFacade(1))
    endpoint, record_owner = _source(world, "selected independent record")
    selection = ConsumerServiceSelection(
        ConsumerCapabilityFamily.INFORMATION_VIEWS, "echelon_forge.neutral_text_record", "1",
    )
    host = EmbeddedReadHost(
        selection,
        lambda: NeutralTextRecordConsumerService(
            world, endpoint, contract_ref=selection.contract_ref,
            contract_version=selection.contract_version,
        ),
    )
    connection = EmbeddedConsumerTransport().connect(host)
    _refused(
        lambda: connection.host.attach(replace(selection, contract_version="2")),
        ConsumerRefusalReason.UNSUPPORTED_CONTRACT,
    )
    _refused(
        lambda: connection.host.attach(replace(selection, family=ConsumerCapabilityFamily.WORLD_ENTITY_ACCESS)),
        ConsumerRefusalReason.UNSUPPORTED_CONTRACT,
    )
    session, reader = _attach_read(connection, selection)
    historical = reader.read()
    assert historical.text == "selected independent record"
    assert historical.world_ref == world.world_ref
    assert record_owner.is_current(endpoint.expected)

    # An independently authorized owner change invalidates the original fixed
    # record revision. Neither the client nor a new attach guesses the latest.
    fresh = record_world_text(endpoint, world, "new owner record")
    assert record_owner.is_current(fresh)
    _refused(reader.read, ConsumerRefusalReason.OWNER_REFUSED)
    _refused(lambda: connection.host.attach(selection), ConsumerRefusalReason.OWNER_REFUSED)
    assert historical.text == "selected independent record"
    connection.close()
    assert session.closed and reader.closed and record_owner.is_current(fresh)
    assert world.owner.validate_native_snapshot_expectation(0, world.expectation).current()
    host.close()
