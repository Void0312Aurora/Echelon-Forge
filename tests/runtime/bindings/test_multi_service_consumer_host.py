"""Exact Host routing across two distinct actual, selected neutral owners."""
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
from python.simulation.consumer_host import EmbeddedReadBinding, EmbeddedReadHost  # noqa: E402
from python.simulation.consumer_record import NeutralTextRecordConsumerService  # noqa: E402
from python.simulation.consumer_room import RoomTemperatureConsumerService  # noqa: E402
from python.simulation.neutral_record_transfer import record_world_text  # noqa: E402
from python.simulation.room_temperature_observation import RoomTemperatureObservationOwner  # noqa: E402
from tests.runtime.bindings.test_neutral_record_transfer import _selection, _source  # noqa: E402
from tests.runtime.bindings.test_room_temperature_policy_observation import _worlds  # noqa: E402


_ROOM = ConsumerServiceSelection(
    ConsumerCapabilityFamily.WORLD_ENTITY_ACCESS, "runtime.ordinary_room_temperature", "1.0",
)
_RECORD = ConsumerServiceSelection(
    ConsumerCapabilityFamily.INFORMATION_VIEWS, "echelon_forge.neutral_text_record", "1",
)


def _route(session, selection):
    reader = session.service(
        selection.family, contract_ref=selection.contract_ref, contract_version=selection.contract_version,
    )
    assert isinstance(reader, SelectedReadService)
    assert reader.deployment_mode is ConsumerDeploymentMode.EMBEDDED
    assert selection.matches(
        reader.family, contract_ref=reader.contract_ref, contract_version=reader.contract_version,
    )
    return reader


def _assert_refuses(reason, call):
    with pytest.raises(ConsumerRefusal) as exc:
        call()
    assert exc.value.reason is reason


@pytest.fixture
def owner_assembly():
    # These are independently selected, actual owners, not mock providers or a
    # consumer-specified numerical scope. The Host is intentionally not their owner.
    room_runtime, setup, (room_ref,) = _worlds()
    room = RoomTemperatureObservationOwner(
        room_runtime, room_runtime.runtime_entity_ref(room_runtime.read_room_temperature(room_ref)),
    )
    world = _selection(ef_py.RuntimeFacade(1))
    endpoint, record = _source(world, "selected owner record")
    built_room = []
    built_record = []

    def open_room():
        reader = RoomTemperatureConsumerService(
            room, contract_ref=_ROOM.contract_ref, contract_version=_ROOM.contract_version,
        )
        built_room.append(reader)
        return reader

    def open_record():
        reader = NeutralTextRecordConsumerService(
            world, endpoint, contract_ref=_RECORD.contract_ref, contract_version=_RECORD.contract_version,
        )
        built_record.append(reader)
        return reader

    return {
        "room_runtime": room_runtime, "room_setup": setup, "room": room,
        "world": world, "endpoint": endpoint, "record": record,
        "room_binding": EmbeddedReadBinding(_ROOM, open_room),
        "record_binding": EmbeddedReadBinding(_RECORD, open_record),
        "built_room": built_room, "built_record": built_record,
    }


def test_one_host_routes_two_exact_actual_services_through_one_client(owner_assembly):
    assembly = owner_assembly
    supplied = [assembly["room_binding"], assembly["record_binding"]]
    host = EmbeddedReadHost(bindings=supplied)
    supplied.clear()  # Assembly inventory is a copied immutable route set.
    transport = EmbeddedConsumerTransport()
    connection = transport.connect(host)
    other_connection = transport.connect(host)
    for wrong in (
        replace(_ROOM, contract_version="1.1"),
        replace(_RECORD, family=_ROOM.family),
        replace(_ROOM, contract_ref=_RECORD.contract_ref),
        assembly["room"].expected_room,
    ):
        _assert_refuses(ConsumerRefusalReason.UNSUPPORTED_CONTRACT, lambda: connection.host.attach(wrong))
    assert assembly["built_room"] == assembly["built_record"] == []

    room_session = connection.host.attach(_ROOM)
    record_session = connection.host.attach(_RECORD)
    assert len(assembly["built_room"]) == len(assembly["built_record"]) == 1
    room_reader, record_reader = _route(room_session, _ROOM), _route(record_session, _RECORD)
    assert room_reader.read().source_facts["entity"] == assembly["room"].expected_room
    assert record_reader.read().text == "selected owner record"
    assert record_reader.read().world_ref == assembly["world"].world_ref
    _assert_refuses(ConsumerRefusalReason.UNSUPPORTED_CONTRACT, lambda: _route(room_session, _RECORD))
    _assert_refuses(ConsumerRefusalReason.UNSUPPORTED_CONTRACT, lambda: _route(record_session, _ROOM))
    other_record_session = other_connection.host.attach(_RECORD)
    other_reader = _route(other_record_session, _RECORD)
    assert other_reader is not record_reader and other_reader.read() == record_reader.read()

    # Closing one local session cannot terminate an unrelated service/session.
    room_reader.close()
    assert room_session.closed and not record_session.closed
    assert record_reader.read().text == "selected owner record"
    replacement_room = connection.host.attach(_ROOM)
    replacement_reader = _route(replacement_room, _ROOM)
    connection.close()
    assert replacement_room.closed and replacement_reader.closed
    assert record_session.closed and not other_record_session.closed
    assert other_reader.read().text == "selected owner record"
    assert not host.closed
    fresh_room_session = other_connection.host.attach(_ROOM)
    assert _route(fresh_room_session, _ROOM).read().source_facts["publication_index"] == 0
    host.close()
    assert host.closed and fresh_room_session.closed and other_record_session.closed
    _assert_refuses(ConsumerRefusalReason.LOCAL_ACCESS_CLOSED, other_reader.read)
    for selection in (_ROOM, _RECORD):
        _assert_refuses(ConsumerRefusalReason.LOCAL_ACCESS_CLOSED, lambda: host.attach(selection))
    assert assembly["room_runtime"].runtime_entity_ref_is_current(assembly["room"].expected_room)
    assert assembly["record"].is_current(assembly["endpoint"].expected)
    other_connection.close()


def test_stale_selected_record_never_falls_back_or_disturbs_room(owner_assembly):
    assembly = owner_assembly
    host = EmbeddedReadHost(bindings=(assembly["room_binding"], assembly["record_binding"]))
    room_session, record_session = host.attach(_ROOM), host.attach(_RECORD)
    room_reader, record_reader = _route(room_session, _ROOM), _route(record_session, _RECORD)
    historical_record = record_reader.read()
    fresh = record_world_text(assembly["endpoint"], assembly["world"], "owner changed record")
    assert assembly["record"].is_current(fresh)
    _assert_refuses(ConsumerRefusalReason.OWNER_REFUSED, record_reader.read)
    _assert_refuses(ConsumerRefusalReason.OWNER_REFUSED, lambda: host.attach(_RECORD))
    assert len(assembly["built_record"]) == 2 and assembly["built_record"][1].closed
    assert len(assembly["built_room"]) == 1, "failed record route must not invoke room fallback"
    assert historical_record.text == "selected owner record"
    assert room_reader.read().source_facts["entity"] == assembly["room"].expected_room
    another_room = host.attach(_ROOM)
    assert _route(another_room, _ROOM).read() == room_reader.read()
    assert not room_session.closed and not record_session.closed and not host.closed
    host.close()
    assert room_session.closed and record_session.closed and another_room.closed
    assert assembly["record"].is_current(fresh)


def test_stale_room_never_falls_back_or_disturbs_record(owner_assembly):
    assembly = owner_assembly
    host = EmbeddedReadHost(bindings=(assembly["record_binding"], assembly["room_binding"]))
    room_session, record_session = host.attach(_ROOM), host.attach(_RECORD)
    room_reader, record_reader = _route(room_session, _ROOM), _route(record_session, _RECORD)
    old = room_reader.read()
    created, = assembly["room_runtime"].apply_world_setup(assembly["room_setup"]).typed_platform_spawn_results
    assert created.admitted and created.materialized
    assert not assembly["room_runtime"].runtime_entity_ref_is_current(old.source_facts["entity"])
    _assert_refuses(ConsumerRefusalReason.OWNER_REFUSED, room_reader.read)
    _assert_refuses(ConsumerRefusalReason.OWNER_REFUSED, lambda: host.attach(_ROOM))
    assert len(assembly["built_room"]) == 2 and assembly["built_room"][1].closed
    assert len(assembly["built_record"]) == 1
    another_record = host.attach(_RECORD)
    assert _route(another_record, _RECORD).read() == record_reader.read()
    host.close()
    assert room_session.closed and record_session.closed and another_record.closed
    assert assembly["record"].is_current(assembly["endpoint"].expected)


def test_duplicate_exact_selection_is_ambiguous_before_opening_any_owner(owner_assembly):
    assembly = owner_assembly
    another_runtime, _, (another_ref,) = _worlds()
    another_owner = RoomTemperatureObservationOwner(
        another_runtime, another_runtime.runtime_entity_ref(another_runtime.read_room_temperature(another_ref)),
    )
    assert another_owner.expected_room != assembly["room"].expected_room
    other_built = []

    def other_room_reader():
        reader = RoomTemperatureConsumerService(
            another_owner, contract_ref=_ROOM.contract_ref, contract_version=_ROOM.contract_version,
        )
        other_built.append(reader)
        return reader

    # Both owners actually support the same contract, but choosing between
    # their distinct scopes by family/ref/version alone is ambiguous.
    duplicate = EmbeddedReadBinding(replace(_ROOM), other_room_reader)
    with pytest.raises(ValueError, match="duplicate embedded read service selection"):
        EmbeddedReadHost(bindings=(assembly["room_binding"], assembly["record_binding"], duplicate))
    assert not other_built
    with pytest.raises(ValueError, match="at least one owner binding"):
        EmbeddedReadHost(bindings=())
    with pytest.raises(TypeError, match="one embedded read Host assembly form"):
        EmbeddedReadHost(_ROOM, assembly["room_binding"].open_service, bindings=(assembly["record_binding"],))
    with pytest.raises(TypeError, match="explicit owner bindings"):
        EmbeddedReadHost(bindings=((_ROOM, assembly["room_binding"].open_service),))
    assert assembly["built_room"] == assembly["built_record"] == []
    # The original single-binding constructor still routes precisely one service.
    host = EmbeddedReadHost(_ROOM, assembly["room_binding"].open_service)
    _assert_refuses(ConsumerRefusalReason.UNSUPPORTED_CONTRACT, lambda: host.attach(_RECORD))
    assert _route(host.attach(_ROOM), _ROOM).read().source_facts["entity"] == assembly["room"].expected_room
    host.close()


def test_broken_cross_service_factory_cannot_steal_another_active_reader(owner_assembly):
    assembly = owner_assembly
    host = EmbeddedReadHost(bindings=(
        assembly["room_binding"],
        EmbeddedReadBinding(_RECORD, lambda: assembly["built_room"][0]),
    ))
    room_session = host.attach(_ROOM)
    room_reader = _route(room_session, _ROOM)
    with pytest.raises(RuntimeError, match="reused an active reader"):
        host.attach(_RECORD)
    assert not assembly["built_room"][0].closed
    assert room_reader.read().source_facts["entity"] == assembly["room"].expected_room
    host.close()
    assert room_session.closed and room_reader.closed


def test_host_close_drains_other_service_after_unexpected_provider_failure(owner_assembly, monkeypatch):
    assembly = owner_assembly
    host = EmbeddedReadHost(bindings=(assembly["room_binding"], assembly["record_binding"]))
    room_session, record_session = host.attach(_ROOM), host.attach(_RECORD)
    room_reader, record_reader = _route(room_session, _ROOM), _route(record_session, _RECORD)

    def broken_close():
        raise RuntimeError("unexpected room cleanup failure")

    monkeypatch.setattr(assembly["built_room"][0], "close", broken_close)
    with pytest.raises(RuntimeError, match="unexpected room cleanup failure"):
        host.close()
    assert host.closed and room_session.closed and record_session.closed
    assert assembly["built_record"][0].closed
    for reader in (room_reader, record_reader):
        _assert_refuses(ConsumerRefusalReason.LOCAL_ACCESS_CLOSED, reader.read)
    assert assembly["room_runtime"].runtime_entity_ref_is_current(assembly["room"].expected_room)
    assert assembly["record"].is_current(assembly["endpoint"].expected)


def test_incompatible_fresh_provider_does_not_close_existing_other_service(owner_assembly):
    assembly = owner_assembly
    host = EmbeddedReadHost(bindings=(
        assembly["record_binding"],
        EmbeddedReadBinding(_ROOM, assembly["record_binding"].open_service),
    ))
    record_session = host.attach(_RECORD)
    record_reader = _route(record_session, _RECORD)
    with pytest.raises(RuntimeError, match="incompatible reader"):
        host.attach(_ROOM)
    assert len(assembly["built_record"]) == 2
    assert assembly["built_record"][1].closed and not assembly["built_record"][0].closed
    assert record_reader.read().text == "selected owner record"
    host.close()
    assert record_session.closed
