"""Bounded durable local metadata for selected actual owner read attempts."""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path
import sqlite3
import subprocess
import sys
from uuid import UUID, uuid4

import pytest

from echelon_forge_sdk.client.transport import EmbeddedConsumerTransport
from echelon_forge_sdk.contracts.consumer_host import ConsumerRefusalReason
from echelon_forge_sdk.contracts.consumer_operations import (
    LocalReadAttemptMetadata, LocalReadAttemptRecoveryAccess, LocalReadAttemptRef,
    LocalReadAttemptState as State,
)
from python.simulation.consumer_host import EmbeddedReadHost
from python.simulation.consumer_read_journal import LocalReadAttemptJournal
from tests.runtime.bindings.test_consumer_read_operations import _count_reads, _reader
from tests.runtime.bindings.test_multi_service_consumer_host import _RECORD, _ROOM, _assert_refuses
from tests.runtime.bindings.test_multi_service_consumer_host import owner_assembly as owner_assembly

from python.simulation.neutral_record_transfer import record_world_text  # noqa: E402


_ROOT = Path(__file__).resolve().parents[3]


def _new(path, selection, limit=8):
    journal_id = uuid4()
    return LocalReadAttemptJournal.create(path, journal_id=journal_id, selection=selection, capacity=limit)


def _binding(assembly, journal, local_limit=8):
    name = "room_binding" if journal.selection == _ROOM else "record_binding"
    return replace(assembly[name], retained_read_limit=local_limit, attempt_journal=journal)


def _reopen(path, journal, limit=8):
    return LocalReadAttemptJournal.open(
        path, journal_id=journal.journal_id, selection=journal.selection, capacity=limit,
    )


def test_actual_dual_owner_history_survives_close_and_reopen_without_readouts_or_replay(owner_assembly, tmp_path, monkeypatch):
    room_path, record_path = tmp_path / "room.db", tmp_path / "record.db"
    room_journal, record_journal = _new(room_path, _ROOM), _new(record_path, _RECORD)
    room_recovery, record_recovery = room_journal.recovery_access(), record_journal.recovery_access()
    assert isinstance(room_recovery, LocalReadAttemptRecoveryAccess)
    assert room_recovery.selection == _ROOM and room_recovery.journal_id == room_journal.journal_id
    assert not hasattr(room_recovery, "create") and not hasattr(room_recovery, "execute_read")
    host = EmbeddedReadHost(bindings=(_binding(owner_assembly, room_journal), _binding(owner_assembly, record_journal)))
    connection = EmbeddedConsumerTransport().connect(host)
    try:
        room, record = _reader(connection.host, _ROOM), _reader(connection.host, _RECORD)
        calls = _count_reads(monkeypatch, owner_assembly["built_room"][0])
        prepared = room.prepare_read("key", correlation="first label")
        reference = prepared.reference
        assert reference.journal_id == room_journal.journal_id
        metadata = room_recovery.recover_read_metadata(reference)
        assert type(metadata) is LocalReadAttemptMetadata
        assert metadata.state is State.PREPARED and metadata.correlation == "first label"
        assert not hasattr(metadata, "reading") and not hasattr(metadata, "refusal_diagnostic")
        assert not calls
        returned = room.execute_read(reference)
        assert returned.reading.source_facts["publication_index"] == 0
        assert room.execute_read(reference) is returned
        assert len(calls) == 1
        assert room_recovery.recover_read_metadata(reference).state is State.READ_RETURNED
        owner_assembly["room_runtime"].step_batch()
        assert room_recovery.recover_read_metadata(reference).state is State.READ_RETURNED
        assert len(calls) == 1
        cancelled = room.prepare_read("cancel", correlation="cancel before read")
        assert room.cancel_read(cancelled.reference).state is State.CANCELLED_BEFORE_READ
        pending = room.prepare_read("reserved", correlation="no invocation")
        assert len(calls) == 1

        stale = record.prepare_read("key", correlation="same key independent")
        fresh = record_world_text(owner_assembly["endpoint"], owner_assembly["world"], "updated record")
        assert owner_assembly["record"].is_current(fresh)
        refused = record.execute_read(stale.reference)
        assert refused.state is State.READ_REFUSED and refused.refusal_reason is ConsumerRefusalReason.OWNER_REFUSED
        _assert_refuses(ConsumerRefusalReason.READ_ATTEMPT_SCOPE_MISMATCH,
                        lambda: room_recovery.recover_read_metadata(stale.reference))
        _assert_refuses(ConsumerRefusalReason.READ_ATTEMPT_SCOPE_MISMATCH,
                        lambda: room_recovery.recover_read_metadata(replace(reference, journal_id=record_journal.journal_id)))
        assert room_recovery.recover_read_metadata(replace(reference, idempotency_key="missing")).state is State.NOT_RETAINED
        connection.close()
        host.close()
        _assert_refuses(ConsumerRefusalReason.LOCAL_ACCESS_CLOSED, lambda: room.read_status(reference))
        # Route close never closes the trusted durable history owner.
        assert room_recovery.recover_read_metadata(reference).state is State.READ_RETURNED
        assert record_recovery.recover_read_metadata(stale.reference).state is State.READ_REFUSED
    finally:
        connection.close()
        host.close()
        room_journal.close()
        record_journal.close()

    _assert_refuses(ConsumerRefusalReason.LOCAL_ACCESS_CLOSED, lambda: room_recovery.recover_read_metadata(reference))
    restored_room, restored_record = _reopen(room_path, room_journal), _reopen(record_path, record_journal)
    renewed = EmbeddedReadHost(bindings=(_binding(owner_assembly, restored_room), _binding(owner_assembly, restored_record)))
    try:
        recovery = restored_room.recovery_access()
        assert recovery.recover_read_metadata(reference).state is State.READ_RETURNED
        assert recovery.recover_read_metadata(cancelled.reference).state is State.CANCELLED_BEFORE_READ
        assert recovery.recover_read_metadata(pending.reference).state is State.PREPARED
        # Historical metadata can be recovered independently of live source access.
        stale_recovery = restored_record.recovery_access()
        assert stale_recovery.recover_read_metadata(stale.reference).refusal_reason is ConsumerRefusalReason.OWNER_REFUSED
        _assert_refuses(ConsumerRefusalReason.OWNER_REFUSED, lambda: renewed.attach(_RECORD))
        new_room = _reader(renewed, _ROOM)
        fresh_calls = _count_reads(monkeypatch, owner_assembly["built_room"][-1])
        for prior in (reference, cancelled.reference, pending.reference):
            _assert_refuses(ConsumerRefusalReason.READ_ATTEMPT_SCOPE_MISMATCH, lambda: new_room.execute_read(prior))
        assert not fresh_calls
        new = new_room.prepare_read("key", correlation="explicit fresh session")
        assert new.reference != reference
        assert new_room.execute_read(new.reference).reading.source_facts["publication_index"] == 1
        assert len(fresh_calls) == 1
        recovery.close()
        assert recovery.closed and not restored_room.closed
        _assert_refuses(ConsumerRefusalReason.LOCAL_ACCESS_CLOSED, lambda: recovery.recover_read_metadata(reference))
        assert restored_room.recovery_access().recover_read_metadata(reference).state is State.READ_RETURNED
    finally:
        renewed.close()
        restored_room.close()
        restored_record.close()


def test_durable_capacity_and_exact_identity_are_anchored_to_whole_journal(owner_assembly, tmp_path):
    path = tmp_path / "bounded.db"
    journal = _new(path, _ROOM, limit=2)
    host = EmbeddedReadHost(bindings=(_binding(owner_assembly, journal, local_limit=1),))
    try:
        with pytest.raises(ValueError, match="exact opted-in"):
            replace(owner_assembly["room_binding"], attempt_journal=journal)
        with pytest.raises(ValueError, match="exact opted-in"):
            replace(owner_assembly["record_binding"], retained_read_limit=1, attempt_journal=journal)
        first = _reader(host, _ROOM)
        with pytest.raises(ValueError, match="valid UTF-8"):
            first.prepare_read("surrogate-\ud800", correlation="unused")
        reservation = first.prepare_read("one", correlation="first")
        _assert_refuses(ConsumerRefusalReason.READ_ATTEMPT_CAPACITY_REACHED,
                        lambda: first.prepare_read("local bound", correlation="first"))
        first.close()
        second = _reader(host, _ROOM)
        second_reservation = second.prepare_read("two", correlation="second")
        second.cancel_read(second_reservation.reference)
        second.close()
        third = _reader(host, _ROOM)
        _assert_refuses(ConsumerRefusalReason.READ_ATTEMPT_CAPACITY_REACHED,
                        lambda: third.prepare_read("global bound", correlation="third"))
        assert third.read().source_facts["entity"] == owner_assembly["room"].expected_room
    finally:
        host.close()
        journal.close()
    for kwargs in ({"journal_id": uuid4()}, {"selection": _RECORD}, {"capacity": 3}):
        config = dict(journal_id=journal.journal_id, selection=_ROOM, capacity=2) | kwargs
        _assert_refuses(ConsumerRefusalReason.READ_ATTEMPT_SCOPE_MISMATCH,
                        lambda: LocalReadAttemptJournal.open(path, **config))
    with pytest.raises(FileExistsError):
        LocalReadAttemptJournal.create(path, journal_id=journal.journal_id, selection=_ROOM, capacity=2)
    reopened = _reopen(path, journal, limit=2)
    host = EmbeddedReadHost(bindings=(_binding(owner_assembly, reopened),))
    try:
        recovery = reopened.recovery_access()
        assert recovery.recover_read_metadata(reservation.reference).state is State.PREPARED
        assert recovery.recover_read_metadata(second_reservation.reference).state is State.CANCELLED_BEFORE_READ
        _assert_refuses(ConsumerRefusalReason.READ_ATTEMPT_CAPACITY_REACHED,
                        lambda: _reader(host, _ROOM).prepare_read("again", correlation="fresh process"))
    finally:
        host.close()
        reopened.close()
    missing = tmp_path / "missing.db"
    _assert_refuses(ConsumerRefusalReason.READ_ATTEMPT_JOURNAL_UNAVAILABLE,
                    lambda: LocalReadAttemptJournal.open(missing, journal_id=journal.journal_id, selection=_ROOM, capacity=2))
    assert not missing.exists()


@pytest.mark.parametrize(("failed_state", "recovered", "owner_count"), [
    ("invoking", State.PREPARED, 0), ("read_returned", State.INDETERMINATE, 1),
])
def test_actual_sqlite_write_failure_never_replays_owner(owner_assembly, tmp_path, monkeypatch, failed_state, recovered, owner_count):
    path = tmp_path / "fault.db"
    journal = _new(path, _ROOM)
    host = EmbeddedReadHost(bindings=(_binding(owner_assembly, journal),))
    try:
        reader = _reader(host, _ROOM)
        calls = _count_reads(monkeypatch, owner_assembly["built_room"][0])
        prepared = reader.prepare_read("key", correlation="actual persistence fault")
        # Inject a real SQLite statement failure on one specific transition;
        # neither the domain owner nor Host operation machinery is mocked.
        db = sqlite3.connect(path)
        try:
            db.execute(f"CREATE TRIGGER reject_write BEFORE UPDATE ON attempts WHEN NEW.state='{failed_state}' BEGIN SELECT RAISE(ABORT, 'injected storage failure'); END")
            db.commit()
        finally:
            db.close()
        _assert_refuses(ConsumerRefusalReason.READ_ATTEMPT_JOURNAL_UNAVAILABLE,
                        lambda: reader.execute_read(prepared.reference))
        _assert_refuses(ConsumerRefusalReason.READ_ATTEMPT_JOURNAL_UNAVAILABLE,
                        lambda: reader.execute_read(prepared.reference))
        _assert_refuses(ConsumerRefusalReason.READ_ATTEMPT_JOURNAL_UNAVAILABLE,
                        lambda: reader.prepare_read("new key", correlation="refuse"))
        _assert_refuses(ConsumerRefusalReason.READ_ATTEMPT_JOURNAL_UNAVAILABLE, lambda: host.attach(_ROOM))
        assert len(calls) == owner_count
        # Plain explicitly untracked read is not claimed as a durable attempt.
        reader.read()
        assert len(calls) == owner_count + 1
    finally:
        host.close()
        journal.close()
    recovered_journal = _reopen(path, journal)
    try:
        assert recovered_journal.recovery_access().recover_read_metadata(prepared.reference).state is recovered
    finally:
        recovered_journal.close()


def test_unexpected_actual_owner_failure_records_indeterminate_without_retry(owner_assembly, tmp_path, monkeypatch):
    path = tmp_path / "owner-fault.db"
    journal = _new(path, _ROOM)
    host = EmbeddedReadHost(bindings=(_binding(owner_assembly, journal),))
    try:
        reader = _reader(host, _ROOM)
        provider = owner_assembly["built_room"][0]
        calls = []

        def fail():
            calls.append(True)
            raise RuntimeError("unexpected injected owner failure")

        monkeypatch.setattr(provider, "read", fail)
        prepared = reader.prepare_read("key", correlation="owner error")
        with pytest.raises(RuntimeError, match="owner failure"):
            reader.execute_read(prepared.reference)
        assert reader.execute_read(prepared.reference).state is State.INDETERMINATE
        assert len(calls) == 1
        assert journal.recovery_access().recover_read_metadata(prepared.reference).state is State.INDETERMINATE
    finally:
        host.close()
        journal.close()


@pytest.mark.parametrize("phase", ("before", "after"))
def test_actual_read_callback_process_interruption_recovers_only_indeterminate_marker(tmp_path, phase):
    # The subprocess uses the maintained Content owner fixture, commits the
    # actual Host INVOKING marker, then exits without cleanup either before or
    # after its actual read. Neither path may imply a result or resume later.
    path, ref_path = tmp_path / "interrupted.db", tmp_path / "reference.txt"
    journal_id = uuid4()
    script = '''
import os
from pathlib import Path
import sys
from uuid import UUID
from echelon_forge_sdk.contracts.consumer_resources import PRESENTATION_RESOURCE_READ as selection
from python.simulation.consumer_resources import PresentationResourceConsumerService
from python.simulation.consumer_host import EmbeddedReadBinding, EmbeddedReadHost
from python.simulation.consumer_read_journal import LocalReadAttemptJournal
from tests.runtime.bindings.consumer_passive_owner_fixtures import selected_presentation_resource
expected, descriptor, data = selected_presentation_resource()
provider = PresentationResourceConsumerService(expected, descriptor, data, contract_ref=selection.contract_ref,
    contract_version=selection.contract_version, max_descriptor_bytes=4096, max_content_bytes=4096)
journal = LocalReadAttemptJournal.create(Path(sys.argv[1]), journal_id=UUID(sys.argv[2]), selection=selection, capacity=2)
host = EmbeddedReadHost(bindings=(EmbeddedReadBinding(selection, lambda: provider, 2, journal),))
reader = host.attach(selection).service(selection.family, contract_ref=selection.contract_ref, contract_version=selection.contract_version)
prepared = reader.prepare_read('crash-key', correlation='interrupt process')
Path(sys.argv[3]).write_text(prepared.reference.session_scope.hex, encoding='ascii')
read = provider.read
def interrupted():
    if sys.argv[4] == 'after':
        assert read().data == data
    os._exit(73)
provider.read = interrupted
reader.execute_read(prepared.reference)
raise AssertionError('process should have exited')
'''
    result = subprocess.run([sys.executable, "-B", "-c", script, str(path), str(journal_id), str(ref_path), phase],
                            cwd=_ROOT, capture_output=True, text=True, timeout=30, check=False)
    assert result.returncode == 73, result.stderr
    from echelon_forge_sdk.contracts.consumer_resources import PRESENTATION_RESOURCE_READ
    journal = LocalReadAttemptJournal.open(path, journal_id=journal_id, selection=PRESENTATION_RESOURCE_READ, capacity=2)
    try:
        reference = LocalReadAttemptRef(UUID(hex=ref_path.read_text(encoding="ascii")), PRESENTATION_RESOURCE_READ, "crash-key", journal_id)
        metadata = journal.recovery_access().recover_read_metadata(reference)
        assert metadata.state is State.INDETERMINATE and metadata.correlation == "interrupt process"
        assert not hasattr(metadata, "reading")
    finally:
        journal.close()


def test_malformed_persistent_metadata_fails_closed(tmp_path):
    path = tmp_path / "malformed.db"
    journal = _new(path, _ROOM)
    journal.close()
    with sqlite3.connect(path) as db:
        db.execute("INSERT INTO attempts VALUES (?, ?, ?, ?, NULL)", (uuid4().hex, "key", "label", "unrecognized"))
    _assert_refuses(ConsumerRefusalReason.READ_ATTEMPT_JOURNAL_UNAVAILABLE, lambda: _reopen(path, journal))


def test_journal_close_revokes_only_durable_tracking_and_new_binding_attach(owner_assembly, tmp_path, monkeypatch):
    path = tmp_path / "revoked-journal.db"
    journal = _new(path, _ROOM)
    host = EmbeddedReadHost(bindings=(_binding(owner_assembly, journal),))
    reader = _reader(host, _ROOM)
    calls = _count_reads(monkeypatch, owner_assembly["built_room"][0])
    reserved = reader.prepare_read("key", correlation="close history")
    access = journal.recovery_access()
    journal.close()
    assert access.closed and not reader.closed
    try:
        _assert_refuses(ConsumerRefusalReason.LOCAL_ACCESS_CLOSED,
                        lambda: access.recover_read_metadata(reserved.reference))
        for method in (reader.execute_read, reader.cancel_read, reader.read_status):
            _assert_refuses(ConsumerRefusalReason.READ_ATTEMPT_JOURNAL_UNAVAILABLE, lambda: method(reserved.reference))
        _assert_refuses(ConsumerRefusalReason.READ_ATTEMPT_JOURNAL_UNAVAILABLE, lambda: host.attach(_ROOM))
        assert not calls
        assert reader.read().source_facts["publication_index"] == 0
        assert len(calls) == 1
        revived_history = _reopen(path, journal)
        try:
            assert revived_history.recovery_access().recover_read_metadata(reserved.reference).state is State.PREPARED
            # The old live wrapper cannot use the newly opened metadata owner.
            _assert_refuses(ConsumerRefusalReason.READ_ATTEMPT_JOURNAL_UNAVAILABLE,
                            lambda: reader.execute_read(reserved.reference))
        finally:
            revived_history.close()
    finally:
        host.close()


def test_cancellation_write_failure_never_claims_cancelled_or_executes(owner_assembly, tmp_path, monkeypatch):
    path = tmp_path / "cancel-fault.db"
    journal = _new(path, _ROOM)
    host = EmbeddedReadHost(bindings=(_binding(owner_assembly, journal),))
    try:
        reader = _reader(host, _ROOM)
        calls = _count_reads(monkeypatch, owner_assembly["built_room"][0])
        prepared = reader.prepare_read("cancel", correlation="storage fail")
        with sqlite3.connect(path) as db:
            db.execute("CREATE TRIGGER reject_cancel BEFORE UPDATE ON attempts WHEN NEW.state='cancelled_before_read' BEGIN SELECT RAISE(ABORT, 'injected cancellation failure'); END")
        _assert_refuses(ConsumerRefusalReason.READ_ATTEMPT_JOURNAL_UNAVAILABLE,
                        lambda: reader.cancel_read(prepared.reference))
        _assert_refuses(ConsumerRefusalReason.READ_ATTEMPT_JOURNAL_UNAVAILABLE,
                        lambda: reader.execute_read(prepared.reference))
        assert not calls
    finally:
        host.close()
        journal.close()
    history = _reopen(path, journal)
    try:
        assert history.recovery_access().recover_read_metadata(prepared.reference).state is State.PREPARED
    finally:
        history.close()


@pytest.mark.parametrize("owner_entered", [False, True])
def test_expiry_during_tracked_read_keeps_actual_v1_journal_fact_without_late_delivery(
    owner_assembly, tmp_path, monkeypatch, owner_entered,
):
    from python.simulation import consumer_host

    clock = [10.0]
    monkeypatch.setattr(consumer_host, "monotonic", lambda: clock[0])
    journal = _new(tmp_path / "record.db", _RECORD)
    recovery = journal.recovery_access()
    host = EmbeddedReadHost(bindings=(
        replace(_binding(owner_assembly, journal), session_lifetime_seconds=2.0),
    ))
    try:
        reader = _reader(host, _RECORD)
        provider = owner_assembly["built_record"][0]
        provider_read = provider.read
        original_advance = journal._advance
        calls = []

        def read():
            result = provider_read()
            calls.append(True)
            if owner_entered:
                clock[0] += 2  # successful actual read returned too late
            return result

        def advance(previous, current):
            original_advance(previous, current)
            if not owner_entered and current.state is State.INVOKING:
                # The durable intent has just committed but actual owner
                # entry is not allowed after the local lifetime deadline.
                clock[0] += 2

        monkeypatch.setattr(provider, "read", read)
        monkeypatch.setattr(journal, "_advance", advance)
        prepared = reader.prepare_read("key", correlation="actual attempt")
        _assert_refuses(ConsumerRefusalReason.LOCAL_SESSION_EXPIRED, lambda: reader.execute_read(prepared.reference))
        assert reader.closed and provider.closed
        metadata = recovery.recover_read_metadata(prepared.reference)
        if owner_entered:
            assert calls == [True] and metadata.state is State.READ_RETURNED
        else:
            assert not calls and metadata.state is State.READ_REFUSED
            # Existing v1 journal readers understand closed local access,
            # without requiring the new local-only expiry enum.
            assert metadata.refusal_reason is ConsumerRefusalReason.LOCAL_ACCESS_CLOSED
        fresh = _reader(host, _RECORD)
        _assert_refuses(ConsumerRefusalReason.READ_ATTEMPT_SCOPE_MISMATCH, lambda: fresh.read_status(prepared.reference))
        newer = fresh.prepare_read("key", correlation="independent new session")
        assert newer.reference != prepared.reference
        assert owner_assembly["record"].is_current(owner_assembly["endpoint"].expected)
    finally:
        host.close()
        journal.close()
