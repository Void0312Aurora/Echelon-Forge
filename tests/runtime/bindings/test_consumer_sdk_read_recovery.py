"""Reopen actual v1 Host read-attempt metadata in an isolated SDK-only process."""
from __future__ import annotations

from dataclasses import replace
import json
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
from uuid import UUID, uuid4

import pytest

from python.runtime_bootstrap import ensure_repo_imports

ensure_repo_imports()

from echelon_forge_sdk.contracts.consumer_capabilities import ConsumerCapabilityFamily  # noqa: E402
from echelon_forge_sdk.contracts.consumer_host import (  # noqa: E402
    ConsumerRefusal, ConsumerRefusalReason, ConsumerServiceSelection,
)
from echelon_forge_sdk.contracts.consumer_operations import (  # noqa: E402
    LocalReadAttemptRecoveryAccess, LocalReadAttemptRef, LocalReadAttemptState as State,
)
from echelon_forge_sdk.contracts.consumer_read_journal_files import LocalReadAttemptRecoveryReader  # noqa: E402
from echelon_forge_sdk.contracts.local_sqlite import (  # noqa: E402
    LocalSQLiteJournalError, connect_existing_local_journal,
)
from python.simulation.consumer_host import EmbeddedReadBinding, EmbeddedReadHost  # noqa: E402
from python.simulation.consumer_read_journal import LocalReadAttemptJournal  # noqa: E402
from python.simulation.consumer_room import RoomTemperatureConsumerService  # noqa: E402
from python.simulation.room_temperature_observation import RoomTemperatureObservationOwner  # noqa: E402
from tests.runtime.bindings.consumer_neutral_owner_fixtures import _worlds  # noqa: E402


_ROOT = Path(__file__).resolve().parents[3]
_ROOM = ConsumerServiceSelection(
    ConsumerCapabilityFamily.WORLD_ENTITY_ACCESS, "runtime.ordinary_room_temperature", "1.0",
)


def _sdk_only_query(tmp_path, path, *, journal_id, selection, capacity, references):
    # The fresh interpreter sees only the SDK package and stdlib, not a
    # checkout or wheel of the CMO writer, actual owner or Native binding.
    only = tmp_path / "sdk-only"
    shutil.copytree(_ROOT / "echelon_forge_sdk", only / "echelon_forge_sdk")
    expected = {
        "journal": journal_id.hex, "capacity": capacity,
        "selection": [selection.family.value, selection.contract_ref, selection.contract_version],
        "references": [[ref.session_scope.hex, ref.idempotency_key] for ref in references],
    }
    script = r"""
import importlib.util, json, sys
from pathlib import Path
from uuid import UUID
sys.path.insert(0, sys.argv[1])
assert importlib.util.find_spec('ef_py') is None
assert importlib.util.find_spec('python') is None
from echelon_forge_sdk.contracts.consumer_capabilities import ConsumerCapabilityFamily
from echelon_forge_sdk.contracts.consumer_host import ConsumerServiceSelection
from echelon_forge_sdk.contracts.consumer_operations import LocalReadAttemptRef, LocalReadAttemptRecoveryAccess
from echelon_forge_sdk.contracts.consumer_read_journal_files import LocalReadAttemptRecoveryReader
p = json.loads(sys.argv[3])
family, contract_ref, version = p['selection']
selection = ConsumerServiceSelection(ConsumerCapabilityFamily(family), contract_ref, version)
journal = UUID(hex=p['journal'])
reader = LocalReadAttemptRecoveryReader(Path(sys.argv[2]), journal_id=journal, selection=selection, capacity=p['capacity'])
assert isinstance(reader, LocalReadAttemptRecoveryAccess)
assert not any(hasattr(reader, name) for name in ('create','execute_read','prepare_read','attach','recovery_access'))
try:
    results = []
    for scope, key in p['references']:
        ref = LocalReadAttemptRef(UUID(hex=scope), selection, key, journal)
        value = reader.recover_read_metadata(ref)
        assert value.reference == ref
        assert not hasattr(value,'reading') and not hasattr(value,'refusal_diagnostic')
        results.append([key, value.state.value, value.correlation,
                        None if value.refusal_reason is None else value.refusal_reason.value])
    print(json.dumps(results))
finally:
    reader.close()
assert reader.closed and 'ef_py' not in sys.modules and 'python.simulation' not in sys.modules
"""
    result = subprocess.run(
        [sys.executable, "-I", "-S", "-B", "-c", script, str(only), str(path), json.dumps(expected)],
        capture_output=True, text=True, check=True, timeout=30,
    )
    return json.loads(result.stdout)


def test_sdk_only_exact_recovery_of_actual_native_host_v1_metadata(tmp_path):
    path = tmp_path / "old-format.db"
    journal_id = uuid4()
    runtime, _, (local,) = _worlds()
    source = runtime.runtime_entity_ref(runtime.read_room_temperature(local))
    owner = RoomTemperatureObservationOwner(runtime, source)
    journal = LocalReadAttemptJournal.create(path, journal_id=journal_id, selection=_ROOM, capacity=5)
    assert journal._db.execute("PRAGMA synchronous").fetchone() == (2,)  # original FULL
    host = EmbeddedReadHost(bindings=(EmbeddedReadBinding(
        _ROOM, lambda: RoomTemperatureConsumerService(
            owner, contract_ref=_ROOM.contract_ref, contract_version=_ROOM.contract_version,
        ), retained_read_limit=5, attempt_journal=journal,
    ),))
    try:
        access = host.attach(_ROOM).service(_ROOM.family, contract_ref=_ROOM.contract_ref,
                                              contract_version=_ROOM.contract_version)
        prepare = access.prepare_read("waiting", correlation="waiting")
        cancel = access.prepare_read("cancel", correlation="cancel")
        assert access.cancel_read(cancel.reference).state is State.CANCELLED_BEFORE_READ
        returned = access.prepare_read("returned", correlation="actual room")
        actual = access.execute_read(returned.reference)
        assert actual.state is State.READ_RETURNED and actual.reading.source_facts["publication_index"] == 0
        runtime.reset_batch()
        refused = access.prepare_read("refused", correlation="stale owner")
        actual_refusal = access.execute_read(refused.reference)
        assert actual_refusal.state is State.READ_REFUSED
        assert actual_refusal.refusal_reason is ConsumerRefusalReason.OWNER_REFUSED
    finally:
        host.close()
        journal.close()
    missing = replace(returned.reference, idempotency_key="missing")
    refs = [prepare.reference, cancel.reference, returned.reference, refused.reference, missing]
    assert _sdk_only_query(tmp_path, path, journal_id=journal_id, selection=_ROOM, capacity=5, references=refs) == [
        ["waiting", "prepared", "waiting", None],
        ["cancel", "cancelled_before_read", "cancel", None],
        ["returned", "read_returned", "actual room", None],
        ["refused", "read_refused", "stale owner", "owner_refused"],
        ["missing", "not_retained", None, None],
    ]
    reader = LocalReadAttemptRecoveryReader(path, journal_id=journal_id, selection=_ROOM, capacity=5)
    try:
        assert reader.recover_read_metadata(returned.reference).state is State.READ_RETURNED
        assert reader._db.execute("PRAGMA query_only").fetchone() == (1,)
        with pytest.raises(sqlite3.OperationalError):
            reader._db.execute("DELETE FROM attempts")  # logical writes prohibited even at connection level
        with pytest.raises(ConsumerRefusal) as wrong:
            reader.recover_read_metadata(replace(returned.reference, journal_id=uuid4()))
        assert wrong.value.reason is ConsumerRefusalReason.READ_ATTEMPT_SCOPE_MISMATCH
        assert not reader.closed
    finally:
        reader.close()
    with pytest.raises(ConsumerRefusal) as closed:
        reader.recover_read_metadata(returned.reference)
    assert closed.value.reason is ConsumerRefusalReason.LOCAL_ACCESS_CLOSED
    for kwargs in ({"journal_id": uuid4(), "selection": _ROOM, "capacity": 5},
                   {"journal_id": journal_id, "selection": _ROOM, "capacity": 4}):
        with pytest.raises(ConsumerRefusal) as wrong:
            LocalReadAttemptRecoveryReader(path, **kwargs)
        assert wrong.value.reason is ConsumerRefusalReason.READ_ATTEMPT_SCOPE_MISMATCH


def test_fresh_sdk_only_query_of_actual_interrupted_host_marker(tmp_path):
    path, expectation = tmp_path / "interrupted.db", tmp_path / "scope.txt"
    journal_id = uuid4()
    # Actual Host enters its owner read, then hard exits before its metadata
    # terminal write. The independent selection is saved before execution.
    worker = r"""
import os, sys
from pathlib import Path
from uuid import UUID
from echelon_forge_sdk.contracts.consumer_resources import PRESENTATION_RESOURCE_READ as route
from python.simulation.consumer_resources import PresentationResourceConsumerService
from python.simulation.consumer_host import EmbeddedReadBinding, EmbeddedReadHost
from python.simulation.consumer_read_journal import LocalReadAttemptJournal
from tests.runtime.bindings.consumer_passive_owner_fixtures import selected_presentation_resource
selection, descriptor, data = selected_presentation_resource()
provider = PresentationResourceConsumerService(
    selection, descriptor, data, contract_ref=route.contract_ref, contract_version=route.contract_version,
    max_descriptor_bytes=4096, max_content_bytes=4096)
journal = LocalReadAttemptJournal.create(Path(sys.argv[1]),journal_id=UUID(sys.argv[2]),selection=route,capacity=2)
host = EmbeddedReadHost(bindings=(EmbeddedReadBinding(route,lambda:provider,2,journal),))
reader = host.attach(route).service(route.family,contract_ref=route.contract_ref,contract_version=route.contract_version)
attempt = reader.prepare_read('interruption',correlation='actual owner returned')
Path(sys.argv[3]).write_text(attempt.reference.session_scope.hex,encoding='ascii')
read = provider.read
def lose():
    assert read().data == data
    os._exit(74)
provider.read = lose
reader.execute_read(attempt.reference)
"""
    result = subprocess.run(
        [sys.executable, "-B", "-c", worker, str(path), str(journal_id), str(expectation)], cwd=_ROOT,
        capture_output=True, text=True, timeout=30,
    )
    assert result.returncode == 74, result.stderr
    from echelon_forge_sdk.contracts.consumer_resources import PRESENTATION_RESOURCE_READ
    reference = LocalReadAttemptRef(
        UUID(hex=expectation.read_text(encoding="ascii")), PRESENTATION_RESOURCE_READ, "interruption", journal_id,
    )
    assert _sdk_only_query(
        tmp_path, path, journal_id=journal_id, selection=PRESENTATION_RESOURCE_READ, capacity=2, references=[reference],
    ) == [["interruption", "indeterminate", "actual owner returned", None]]


def test_shared_sqlite_connection_preserves_full_extra_and_no_creation(tmp_path):
    path = tmp_path / "existing.sqlite"
    assert not path.exists()
    with pytest.raises(sqlite3.OperationalError):
        connect_existing_local_journal(path, synchronous="FULL")
    assert not path.exists()
    path.touch()
    for mode, expected in (("FULL", 2), ("EXTRA", 3)):
        db = connect_existing_local_journal(path, synchronous=mode)
        try:
            assert db.execute("PRAGMA journal_mode").fetchone() == ("delete",)
            assert db.execute("PRAGMA synchronous").fetchone() == (expected,)
        finally:
            db.close()
    db = sqlite3.connect(path)
    try:
        assert db.execute("PRAGMA journal_mode=WAL").fetchone() == ("wal",)
    finally:
        db.close()
    with pytest.raises(LocalSQLiteJournalError):
        connect_existing_local_journal(path, synchronous="FULL")


@pytest.mark.parametrize("alteration", ("missing_pk", "view", "wrong_type", "reverse_pk", "identity_view", "nullable"))
def test_actual_v1_schema_is_required_not_only_matching_rows(tmp_path, alteration):
    path = tmp_path / "malformed-shape.db"
    journal_id, scope = uuid4(), uuid4()
    selection = dict(journal_id=journal_id, selection=_ROOM, capacity=5)
    journal = LocalReadAttemptJournal.create(path, **selection)
    journal.close()
    # The underlying valid metadata and independent selector are not enough
    # if the actual writer schema has been replaced by a lookalike.
    with sqlite3.connect(path) as db:
        db.execute("INSERT INTO attempts VALUES (?, ?, ?, ?, NULL)", (scope.hex, "k", "valid", "read_returned"))
        if alteration == "identity_view":
            db.execute("ALTER TABLE identity RENAME TO original_identity")
            db.execute("CREATE VIEW identity AS SELECT * FROM original_identity")
        else:
            db.execute("ALTER TABLE attempts RENAME TO original_attempts")
            if alteration == "view":
                db.execute("CREATE VIEW attempts AS SELECT * FROM original_attempts")
            else:
                fields = "scope TEXT NOT NULL, key TEXT NOT NULL, correlation TEXT NOT NULL, state TEXT NOT NULL, refusal TEXT"
                if alteration == "wrong_type":
                    fields = fields.replace("correlation TEXT", "correlation BLOB")
                if alteration == "nullable":
                    fields = fields.replace("correlation TEXT NOT NULL", "correlation TEXT")
                if alteration != "missing_pk":
                    fields += ", PRIMARY KEY (key, scope)" if alteration == "reverse_pk" else ", PRIMARY KEY (scope, key)"
                db.execute(f"CREATE TABLE attempts ({fields})")
                db.execute("INSERT INTO attempts SELECT * FROM original_attempts")
                if alteration == "missing_pk":
                    # Contradictory duplicate on a different exact key; an
                    # unrelated unique row must not validate this malformed store.
                    other = uuid4().hex
                    db.executemany("INSERT INTO attempts VALUES (?, ?, ?, ?, NULL)", [
                        (other, "duplicate", "one", "prepared"),
                        (other, "duplicate", "two", "read_returned"),
                    ])
    for opener in (LocalReadAttemptRecoveryReader, LocalReadAttemptJournal.open):
        with pytest.raises(ConsumerRefusal) as unavailable:
            opener(path, **selection)
        assert unavailable.value.reason is ConsumerRefusalReason.READ_ATTEMPT_JOURNAL_UNAVAILABLE


def test_recovery_refuses_schema_replacement_after_validation(tmp_path):
    path = tmp_path / "changed-shape.db"
    journal_id, scope = uuid4(), uuid4()
    selection = dict(journal_id=journal_id, selection=_ROOM, capacity=5)
    writer = LocalReadAttemptJournal.create(path, **selection)
    writer.close()
    with sqlite3.connect(path) as db:
        db.execute("INSERT INTO attempts VALUES (?, ?, ?, ?, NULL)", (scope.hex, "k", "valid", "read_returned"))
    reference = LocalReadAttemptRef(scope, _ROOM, "k", journal_id)
    reader = LocalReadAttemptRecoveryReader(path, **selection)
    try:
        assert reader.recover_read_metadata(reference).state is State.READ_RETURNED
        with sqlite3.connect(path) as db:
            db.execute("ALTER TABLE attempts RENAME TO original_attempts")
            db.execute("CREATE VIEW attempts AS SELECT * FROM original_attempts")
        with pytest.raises(ConsumerRefusal) as unavailable:
            reader.recover_read_metadata(reference)
        assert unavailable.value.reason is ConsumerRefusalReason.READ_ATTEMPT_JOURNAL_UNAVAILABLE
        assert reader.closed
    finally:
        reader.close()


def test_path_resolution_failure_has_typed_refusal_without_selected_path(tmp_path):
    import traceback

    path = tmp_path / "private-cycle.db"
    try:
        path.symlink_to(path)
    except (NotImplementedError, OSError):
        pytest.skip("symlink creation unsupported on this platform")
    selection = dict(journal_id=uuid4(), selection=_ROOM, capacity=2)
    for opener in (LocalReadAttemptRecoveryReader, LocalReadAttemptJournal.open):
        with pytest.raises(ConsumerRefusal) as unavailable:
            opener(path, **selection)
        assert unavailable.value.reason is ConsumerRefusalReason.READ_ATTEMPT_JOURNAL_UNAVAILABLE
        assert str(path) not in "".join(traceback.format_exception(unavailable.value))
    assert path.is_symlink()


def test_shared_path_resolution_error_is_independent_of_sync_level(tmp_path):
    import traceback

    from echelon_forge_sdk.contracts.consumer_durable_step_files import connect_room_step_journal
    from echelon_forge_sdk.contracts.consumer_durable_steps import RoomStepJournalError

    # Invalid path before any SQLite access. This must not silently select a
    # truncated path, leak the private path or alter FULL/EXTRA distinctions.
    path = tmp_path / "private-path\x00suffix"
    for mode in ("FULL", "EXTRA"):
        with pytest.raises(LocalSQLiteJournalError) as unavailable:
            connect_existing_local_journal(path, synchronous=mode)
        assert "private-path" not in "".join(traceback.format_exception(unavailable.value))
    with pytest.raises(RoomStepJournalError) as unavailable:
        connect_room_step_journal(path)
    assert "private-path" not in "".join(traceback.format_exception(unavailable.value))
