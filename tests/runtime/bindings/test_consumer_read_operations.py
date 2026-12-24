"""Local read attempts over the same actual, independently selected native owners."""
from __future__ import annotations

from dataclasses import replace
from weakref import ref

import pytest

from echelon_forge_sdk.client.transport import EmbeddedConsumerTransport
from echelon_forge_sdk.contracts.consumer_host import (
    ConsumerHostSelectionAccess, ConsumerRefusal, ConsumerRefusalReason,
)
from echelon_forge_sdk.contracts.consumer_operations import (
    LocalReadAttemptState,
    SelectedReadOperationAccess,
)
from python.simulation.consumer_host import EmbeddedReadHost
from tests.runtime.bindings.test_multi_service_consumer_host import (
    _RECORD,
    _ROOM,
    _assert_refuses,
    _route,
)
from tests.runtime.bindings.test_multi_service_consumer_host import owner_assembly as owner_assembly

from python.simulation.neutral_record_transfer import record_world_text  # noqa: E402


def _tracked(assembly, limit=4):
    return EmbeddedReadHost(bindings=(
        replace(assembly["room_binding"], retained_read_limit=limit),
        replace(assembly["record_binding"], retained_read_limit=limit),
    ))


def _reader(host, selection):
    reader = _route(host.attach(selection), selection)
    assert isinstance(reader, SelectedReadOperationAccess)
    return reader


def _count_reads(monkeypatch, provider):
    calls = []
    original = provider.read

    def read():
        calls.append(True)
        return original()

    monkeypatch.setattr(provider, "read", read)
    return calls


def test_two_actual_readers_recover_exact_historical_values_without_reinvocation(owner_assembly, monkeypatch):
    host = _tracked(owner_assembly)
    connection = EmbeddedConsumerTransport().connect(host)
    try:
        room = _reader(connection.host, _ROOM)
        record = _reader(connection.host, _RECORD)
        room_calls = _count_reads(monkeypatch, owner_assembly["built_room"][0])
        record_calls = _count_reads(monkeypatch, owner_assembly["built_record"][0])
        prepared = room.prepare_read("key", correlation="original label")
        assert prepared.state is LocalReadAttemptState.PREPARED
        assert room.prepare_read("key", correlation="repeat label") is prepared
        assert room.read_status(prepared.reference) is prepared
        assert not room_calls  # prepare/status is not read or owner admission
        actual = room.execute_read(prepared.reference)
        assert actual.state is LocalReadAttemptState.READ_RETURNED
        assert actual.reading.source_facts["entity"] == owner_assembly["room"].expected_room
        assert actual.reading.source_facts["publication_index"] == 0
        assert actual.correlation == "original label"
        assert len(room_calls) == 1

        owner_assembly["room_runtime"].step_batch()
        assert room.execute_read(prepared.reference) is room.read_status(prepared.reference) is actual
        assert room.cancel_read(prepared.reference) is actual
        assert room.prepare_read("key", correlation="after publication") is actual
        assert actual.reading.source_facts["publication_index"] == 0
        assert len(room_calls) == 1
        assert room.read().source_facts["publication_index"] == 1
        fresh = room.prepare_read("new key", correlation="same label permitted")
        assert room.execute_read(fresh.reference).reading.source_facts["publication_index"] == 1
        assert len(room_calls) == 3

        # Same key/correlation label in another selected route is independent.
        other = record.prepare_read("key", correlation="original label")
        assert not record_calls
        assert other.reference != actual.reference
        result = record.execute_read(other.reference)
        assert result.reading.text == "selected owner record"
        assert result.reading.world_ref == owner_assembly["world"].world_ref
        assert record.execute_read(other.reference) is result
        assert len(record_calls) == 1
        for method in (record.execute_read, record.read_status, record.cancel_read):
            _assert_refuses(ConsumerRefusalReason.READ_ATTEMPT_SCOPE_MISMATCH, lambda: method(actual.reference))
        assert len(record_calls) == 1
    finally:
        connection.close()
        host.close()


def test_refusal_from_stale_owner_stays_historical_and_no_other_owner_is_called(owner_assembly, monkeypatch):
    host = _tracked(owner_assembly)
    try:
        room, record = _reader(host, _ROOM), _reader(host, _RECORD)
        room_calls = _count_reads(monkeypatch, owner_assembly["built_room"][0])
        record_calls = _count_reads(monkeypatch, owner_assembly["built_record"][0])
        before = record.prepare_read("before", correlation="old")
        historical = record.execute_read(before.reference)
        prepared = record.prepare_read("after", correlation="check actual owner")
        fresh = record_world_text(owner_assembly["endpoint"], owner_assembly["world"], "owner changed record")
        assert owner_assembly["record"].is_current(fresh)
        with pytest.raises(ConsumerRefusal) as direct:
            record.read()
        refused = record.execute_read(prepared.reference)
        assert refused.state is LocalReadAttemptState.READ_REFUSED
        assert refused.refusal_reason is direct.value.reason is ConsumerRefusalReason.OWNER_REFUSED
        assert refused.refusal_diagnostic == direct.value.diagnostic
        assert refused.reading is None
        assert record.read_status(prepared.reference) is record.execute_read(prepared.reference) is refused
        assert record.cancel_read(prepared.reference) is refused
        assert len(record_calls) == 3 and not room_calls
        assert historical.reading.text == "selected owner record"
        assert record.execute_read(before.reference) is historical
        assert len(record_calls) == 3
        assert room.read().source_facts["entity"] == owner_assembly["room"].expected_room
        assert len(room_calls) == 1
        # Opt-in did not bypass actual preflight for a subsequent attachment.
        _assert_refuses(ConsumerRefusalReason.OWNER_REFUSED, lambda: host.attach(_RECORD))
    finally:
        host.close()


def test_stale_room_refusal_does_not_convert_old_readout_into_live_scope(owner_assembly, monkeypatch):
    host = _tracked(owner_assembly)
    try:
        room, record = _reader(host, _ROOM), _reader(host, _RECORD)
        room_calls = _count_reads(monkeypatch, owner_assembly["built_room"][0])
        record_calls = _count_reads(monkeypatch, owner_assembly["built_record"][0])
        before = room.prepare_read("before", correlation="old")
        old = room.execute_read(before.reference)
        pending = room.prepare_read("after", correlation="strict new owner check")
        created, = owner_assembly["room_runtime"].apply_world_setup(owner_assembly["room_setup"]).typed_platform_spawn_results
        assert created.admitted and created.materialized
        entity = old.reading.source_facts["entity"]
        assert not owner_assembly["room_runtime"].runtime_entity_ref_is_current(entity)
        result = room.execute_read(pending.reference)
        assert result.state is LocalReadAttemptState.READ_REFUSED
        assert result.refusal_reason is ConsumerRefusalReason.OWNER_REFUSED
        assert room.read_status(pending.reference) is room.execute_read(pending.reference) is result
        assert room.read_status(before.reference) is room.execute_read(before.reference) is old
        assert old.reading.source_facts["entity"] == entity
        assert len(room_calls) == 2 and not record_calls
        independent = record.prepare_read("after", correlation="strict independent owner")
        assert record.execute_read(independent.reference).reading.text == "selected owner record"
        assert len(room_calls) == 2 and len(record_calls) == 1
    finally:
        host.close()


def test_cancel_before_read_unknown_keys_capacity_and_exact_scoping(owner_assembly, monkeypatch):
    host = _tracked(owner_assembly, limit=2)
    try:
        room, other = _reader(host, _ROOM), _reader(host, _ROOM)
        calls = _count_reads(monkeypatch, owner_assembly["built_room"][0])
        for label in ("", "  ", "x" * 129, 12):
            with pytest.raises(ValueError, match="labels require nonblank"):
                room.prepare_read(label, correlation="valid")
            with pytest.raises(ValueError, match="labels require nonblank"):
                room.prepare_read("valid", correlation=label)
        prepared = room.prepare_read("one", correlation="first")
        cancelled = room.cancel_read(prepared.reference)
        assert cancelled.state is LocalReadAttemptState.CANCELLED_BEFORE_READ
        assert room.execute_read(prepared.reference) is room.cancel_read(prepared.reference) is cancelled
        assert room.prepare_read("one", correlation="try reuse") is cancelled
        unknown = replace(prepared.reference, idempotency_key="unknown")
        for method in (room.read_status, room.execute_read, room.cancel_read):
            assert method(unknown).state is LocalReadAttemptState.NOT_RETAINED
            _assert_refuses(ConsumerRefusalReason.READ_ATTEMPT_SCOPE_MISMATCH, lambda: method("one"))
            wrong = replace(prepared.reference, selection=_RECORD)
            _assert_refuses(ConsumerRefusalReason.READ_ATTEMPT_SCOPE_MISMATCH, lambda: method(wrong))
        _assert_refuses(ConsumerRefusalReason.READ_ATTEMPT_SCOPE_MISMATCH, lambda: other.execute_read(prepared.reference))
        assert not calls
        second = room.prepare_read("two", correlation="first")
        result = room.execute_read(second.reference)
        assert result.state is LocalReadAttemptState.READ_RETURNED
        _assert_refuses(
            ConsumerRefusalReason.READ_ATTEMPT_CAPACITY_REACHED,
            lambda: room.prepare_read("three", correlation="first"),
        )
        # Capacity does not evict a historical key, and the plain read remains available.
        assert room.prepare_read("one", correlation="same cancelled key") is cancelled
        assert room.execute_read(second.reference) is result
        assert len(calls) == 1
        room.read()
        assert len(calls) == 2
        assert other.prepare_read("three", correlation="new session").state is LocalReadAttemptState.PREPARED
    finally:
        host.close()


def test_unexpected_owner_failure_propagates_and_attempt_never_reexecutes(owner_assembly, monkeypatch):
    host = _tracked(owner_assembly)
    try:
        room = _reader(host, _ROOM)
        provider = owner_assembly["built_room"][0]
        call_count = []
        original = provider.read

        def broken_read():
            call_count.append(True)
            raise RuntimeError("injected unexpected failure")

        monkeypatch.setattr(provider, "read", broken_read)
        prepared = room.prepare_read("uncertain", correlation="fault injection")
        with pytest.raises(RuntimeError, match="injected unexpected failure"):
            room.execute_read(prepared.reference)
        uncertain = room.read_status(prepared.reference)
        assert uncertain.state is LocalReadAttemptState.INDETERMINATE
        assert uncertain.reading is uncertain.refusal_reason is None
        assert room.execute_read(prepared.reference) is room.cancel_read(prepared.reference) is uncertain
        assert len(call_count) == 1
        monkeypatch.setattr(provider, "read", original)
        assert room.execute_read(prepared.reference) is uncertain
        new = room.prepare_read("explicit new read", correlation="fault injection")
        assert room.execute_read(new.reference).state is LocalReadAttemptState.READ_RETURNED
    finally:
        host.close()


def test_close_releases_retention_even_when_provider_cleanup_fails(owner_assembly, monkeypatch):
    host = _tracked(owner_assembly)
    connection = EmbeddedConsumerTransport().connect(host)
    room = _reader(connection.host, _ROOM)
    record = _reader(connection.host, _RECORD)
    prepared = room.prepare_read("completed", correlation="retain")
    # No caller keeps the detached value; allow inspection of retention release.
    reading_weak = ref(room.execute_read(prepared.reference).reading)
    assert reading_weak() is not None
    record_prepared = record.prepare_read("pending", correlation="close all")

    def broken_close():
        raise RuntimeError("injected cleanup failure")

    monkeypatch.setattr(owner_assembly["built_room"][0], "close", broken_close)
    try:
        with pytest.raises(RuntimeError, match="injected cleanup failure"):
            connection.close()
        assert room.closed and record.closed
        assert reading_weak() is None
        for route, reference in ((room, prepared.reference), (record, record_prepared.reference)):
            for method in (route.read_status, route.execute_read, route.cancel_read):
                _assert_refuses(ConsumerRefusalReason.LOCAL_ACCESS_CLOSED, lambda: method(reference))
            _assert_refuses(ConsumerRefusalReason.LOCAL_ACCESS_CLOSED, lambda: route.prepare_read("new", correlation="new"))
        # A fresh attachment is not recovery of an old session's key.
        newer = _reader(host, _ROOM)
        _assert_refuses(ConsumerRefusalReason.READ_ATTEMPT_SCOPE_MISMATCH, lambda: newer.read_status(prepared.reference))
        new_attempt = newer.prepare_read("completed", correlation="explicit fresh attempt")
        assert new_attempt.reference != prepared.reference
        assert newer.execute_read(new_attempt.reference).state is LocalReadAttemptState.READ_RETURNED
    finally:
        host.close()


def test_tracking_disabled_by_default_and_owned_by_assembly(owner_assembly):
    for invalid in (True, -1, 2.0, None):
        with pytest.raises(ValueError, match="nonnegative attempt count"):
            replace(owner_assembly["room_binding"], retained_read_limit=invalid)
    host = EmbeddedReadHost(bindings=(
        owner_assembly["room_binding"],
        replace(owner_assembly["record_binding"], retained_read_limit=1),
    ))
    try:
        room = _route(host.attach(_ROOM), _ROOM)
        assert not isinstance(room, SelectedReadOperationAccess)
        assert room.read().source_facts["publication_index"] == 0
        record = _reader(host, _RECORD)
        prepared = record.prepare_read("one", correlation="record enabled only")
        assert record.execute_read(prepared.reference).reading.text == "selected owner record"
    finally:
        host.close()


def test_exact_local_selection_inventory_does_not_open_or_refresh_any_owner(owner_assembly, monkeypatch):
    bindings = [owner_assembly["record_binding"], owner_assembly["room_binding"]]
    host = EmbeddedReadHost(bindings=bindings)
    assert isinstance(host, ConsumerHostSelectionAccess)
    bindings.reverse()
    try:
        available = host.available_selections()
        assert type(available) is tuple and available == (_RECORD, _ROOM)
        assert not owner_assembly["built_room"] and not owner_assembly["built_record"]
        record = _route(host.attach(_RECORD), _RECORD)
        calls = _count_reads(monkeypatch, owner_assembly["built_record"][0])
        record_world_text(owner_assembly["endpoint"], owner_assembly["world"], "changed")
        # Inventory describes static assembly, not successful owner admission or liveliness.
        assert host.available_selections() == available
        assert not calls and not owner_assembly["built_room"]
        _assert_refuses(ConsumerRefusalReason.OWNER_REFUSED, record.read)
        _assert_refuses(ConsumerRefusalReason.OWNER_REFUSED, lambda: host.attach(_RECORD))
        assert host.available_selections() == available
        assert len(calls) == 1 and not owner_assembly["built_room"]
    finally:
        host.close()
    _assert_refuses(ConsumerRefusalReason.LOCAL_ACCESS_CLOSED, host.available_selections)
