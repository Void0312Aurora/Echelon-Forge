"""Actual neutral record owner durable history, including failure boundaries."""
from __future__ import annotations

from dataclasses import replace
import sqlite3
from uuid import uuid4

import pytest

from python.runtime_bootstrap import ensure_repo_imports

ensure_repo_imports()
import ef_py  # noqa: E402

from echelon_forge_sdk.contracts.consumer_record_history import (  # noqa: E402
    NeutralRecordHistoryReader, RecordHistoryError, RecordHistoryRetirement,
)
from echelon_forge_sdk.contracts.consumer_record_journal import (  # noqa: E402
    NEUTRAL_RECORD_DELIVERY_SERVICE, NEUTRAL_RECORD_JOURNAL_CAPACITY, NeutralRecordCommit,
    NeutralRecordDeliveryAccess, RecordCommitKind, RecordDeliveryRefusal, RecordDeliveryRefusalCode,
    RecordJournalRefusal, RecordJournalRefusalCode, record_commit_size,
)
from echelon_forge_sdk.contracts.consumer_host import ConsumerRefusal, ConsumerRefusalReason  # noqa: E402
from python.simulation.consumer_record_journal import NeutralRecordDeliveryService  # noqa: E402
from python.simulation.native_identity_projection import project_native_world_ref  # noqa: E402
from python.simulation.neutral_record_history import _RecordHistoryWriter  # noqa: E402
from python.simulation.neutral_record_transfer import (  # noqa: E402
    NeutralRecordTransferError, SelectedNeutralRecordJournal, capture_world_record_checkpoint,
    enable_neutral_record_durable_history, record_world_text, restore_world_record_checkpoint, transfer_world_record,
)
from tests.runtime.bindings.consumer_neutral_owner_fixtures import _endpoint, _selection  # noqa: E402


def _enable(path, endpoint, *, max_retained_bytes=None):
    source = enable_neutral_record_durable_history(endpoint, path, max_retained_bytes=max_retained_bytes)
    return NeutralRecordHistoryReader(path, source=source)


def test_actual_bounded_commit_history_retirement_and_exact_generation(tmp_path):
    path = tmp_path / "history.db"
    endpoint, owner = _endpoint()
    world = _selection(ef_py.RuntimeFacade(1))
    live = SelectedNeutralRecordJournal(endpoint)
    reader = _enable(path, endpoint)
    initial = reader.recover()
    assert initial.snapshot == live.snapshot()
    assert initial.retirement is RecordHistoryRetirement.UNKNOWN
    with pytest.raises(NeutralRecordTransferError, match="requires_empty_generation"):
        enable_neutral_record_durable_history(endpoint, tmp_path / "duplicate.db")
    assert not (tmp_path / "duplicate.db").exists()
    for _ in range(NEUTRAL_RECORD_JOURNAL_CAPACITY + 2):
        endpoint = replace(endpoint, expected=record_world_text(endpoint, world, "identical Ω\n\ud800"))
    observed = reader.recover()
    assert observed.snapshot == live.snapshot()
    assert observed.snapshot.cursor.revision == NEUTRAL_RECORD_JOURNAL_CAPACITY + 2
    assert len(observed.commits) == NEUTRAL_RECORD_JOURNAL_CAPACITY
    with pytest.raises(RecordJournalRefusal) as exc:
        observed.read_events(after=initial.snapshot.cursor, limit=1)
    assert exc.value.code is RecordJournalRefusalCode.CURSOR_EXPIRED
    after = replace(initial.snapshot.cursor, revision=2)
    assert observed.read_events(after=after, limit=100) == live.read_events(after=after, limit=100)
    endpoint.roster.reset(episode_seed=2)
    retired = reader.recover()
    assert retired.retirement is RecordHistoryRetirement.RESET
    assert retired.snapshot == observed.snapshot and retired.commits == observed.commits
    fresh = replace(endpoint, member=endpoint.roster.capture_member("record"), expected=owner.capture())
    with pytest.raises(FileExistsError):
        enable_neutral_record_durable_history(fresh, path)
    assert owner.is_current(fresh.expected)
    other = _enable(tmp_path / "other.db", fresh)
    assert other.recover().snapshot.cursor.source != initial.snapshot.cursor.source
    with pytest.raises(RecordHistoryError):
        NeutralRecordHistoryReader(path, source=other.recover().snapshot.cursor.source)
    endpoint.roster.close()
    assert other.recover().retirement is RecordHistoryRetirement.CLOSED
    assert reader.recover() == retired
    reader.close()
    other.close()


@pytest.mark.parametrize("quota", [None, 4096])
def test_actual_transfer_restore_and_refused_write_are_not_sampled(tmp_path, quota):
    world = _selection(ef_py.RuntimeFacade(1))
    source, _ = _endpoint()
    source_reader = _enable(tmp_path / "source.db", source, max_retained_bytes=quota)
    source = replace(source, expected=record_world_text(source, world, "actual neutral"))
    destination, _ = _endpoint()
    dest_reader = _enable(tmp_path / "destination.db", destination, max_retained_bytes=quota)
    result = transfer_world_record(world, source, destination, intervention_digest="a" * 64, horizon=3)
    current = replace(destination, expected=result.record)
    child = _selection(result.branch)
    assert source_reader.recover().snapshot.value.kind is RecordCommitKind.WRITE
    transfer = dest_reader.recover()
    assert transfer.snapshot == SelectedNeutralRecordJournal(current).snapshot()
    assert transfer.snapshot.value.kind is RecordCommitKind.TRANSFER
    with pytest.raises(NeutralRecordTransferError, match="record_stale"):
        record_world_text(destination, child, "stale")
    assert dest_reader.recover() == transfer
    checkpoint = capture_world_record_checkpoint(child, current)
    receiver, _ = _endpoint()
    receiver_reader = _enable(tmp_path / "receiver.db", receiver, max_retained_bytes=quota)
    restored = restore_world_record_checkpoint(checkpoint, receiver)
    actual = receiver_reader.recover()
    assert actual.snapshot == SelectedNeutralRecordJournal(replace(receiver, expected=restored.record)).snapshot()
    assert actual.snapshot.value.kind is RecordCommitKind.RESTORE
    assert actual.snapshot.value.copied_from == transfer.snapshot.value.world_identity
    assert dest_reader.recover() == transfer
    checkpoint.close()
    for selected, reader in ((source, source_reader), (destination, dest_reader), (receiver, receiver_reader)):
        selected.roster.close()
        assert reader.recover().retirement is RecordHistoryRetirement.CLOSED
        reader.close()


@pytest.mark.parametrize("after_commit", [False, True])
def test_storage_failure_quarantines_actual_record_owner_without_retry(tmp_path, monkeypatch, after_commit):
    path = tmp_path / "history.db"
    endpoint, owner = _endpoint()
    world = _selection(ef_py.RuntimeFacade(1))
    reader = _enable(path, endpoint)
    before = reader.recover()
    append = _RecordHistoryWriter.append

    def fail_after_commit(writer, revision, commits, commit):
        append(writer, revision, commits, commit)
        assert owner.is_current(endpoint.expected)  # owner has not published memory yet
        durable = reader.recover()
        assert durable.snapshot.value == commit
        raise OSError("fault after acknowledged durable commit")

    if after_commit:
        with monkeypatch.context() as patch:
            patch.setattr(_RecordHistoryWriter, "append", fail_after_commit)
            with pytest.raises(OSError, match="after acknowledged"):
                record_world_text(endpoint, world, "actual commit")
    else:
        with sqlite3.connect(path) as lock:
            lock.execute("BEGIN EXCLUSIVE")
            with pytest.raises(sqlite3.OperationalError):
                record_world_text(endpoint, world, "never committed")
    assert not owner.is_current(endpoint.expected)
    with pytest.raises(NeutralRecordTransferError, match="not_live"):
        owner.capture()
    with pytest.raises(NeutralRecordTransferError, match="record_stale"):
        record_world_text(endpoint, world, "no retry")
    with pytest.raises(NeutralRecordTransferError, match="history_faulted"):
        owner.reset(context=None)
    owner.close()
    recovered = reader.recover()
    assert recovered.retirement is RecordHistoryRetirement.UNKNOWN
    if after_commit:
        assert recovered.snapshot.value.text == "actual commit"
        assert recovered.snapshot.cursor.revision == 1
    else:
        assert recovered == before
    reader.close()


def test_sdk_only_exact_recovery_and_reject_repin_from_different_generation(tmp_path):
    import subprocess
    import sys
    from pathlib import Path

    world = _selection(ef_py.RuntimeFacade(1))
    first, _ = _endpoint()
    first_path = tmp_path / "first.db"
    first_reader = _enable(first_path, first)
    first = replace(first, expected=record_world_text(first, world, "actual first"))
    first.roster.close()
    history = first_reader.recover()
    source = history.snapshot.cursor.source
    independent = subprocess.run([
        sys.executable, "-I", "-B", "-c", '''
import sys
from uuid import UUID
sys.path.insert(0, sys.argv[1])
from echelon_forge_sdk.composition.declarations import ContentPin
from echelon_forge_sdk.contracts.consumer_record_journal import RecordJournalSource, NEUTRAL_RECORD_JOURNAL_SERVICE
from echelon_forge_sdk.contracts.consumer_record_history import NeutralRecordHistoryReader, RecordHistoryRetirement
from pathlib import Path
source = RecordJournalSource(NEUTRAL_RECORD_JOURNAL_SERVICE, UUID(sys.argv[3]), sys.argv[4], int(sys.argv[5]), ContentPin(sys.argv[6], sys.argv[7]), ContentPin(sys.argv[8], sys.argv[9]))
reader = NeutralRecordHistoryReader(Path(sys.argv[2]), source=source)
result = reader.recover()
assert result.snapshot.value.text == 'actual first'
assert result.snapshot.cursor.revision == 1 and result.retirement is RecordHistoryRetirement.CLOSED
assert 'ef_py' not in sys.modules and 'python.simulation.neutral_record_transfer' not in sys.modules
reader.close()
''', str(Path(__file__).resolve().parents[3]), str(first_path), source.generation.hex, source.agent_id,
        str(source.reset_index), source.descriptor_pin.profile, source.descriptor_pin.digest,
        source.artifact_pin.profile, source.artifact_pin.digest,
    ], capture_output=True, text=True, timeout=30)
    assert independent.returncode == 0, independent.stdout + independent.stderr

    second, _ = _endpoint()
    second_path = tmp_path / "second.db"
    second_reader = _enable(second_path, second)
    second = replace(second, expected=record_world_text(second, world, "actual second"))
    second.roster.close()
    second_history = second_reader.recover()
    with sqlite3.connect(second_path) as db:
        body, digest = db.execute("SELECT body, digest FROM commits").fetchone()
    with sqlite3.connect(first_path) as db:
        db.execute("UPDATE commits SET body=?, digest=?", (body, digest))
    with pytest.raises(RecordHistoryError):
        first_reader.recover()
    assert first_reader.closed and second_reader.recover() == second_history
    second_reader.close()


@pytest.mark.parametrize("fault_point", ["after_commit_ack", "before_sqlite_commit"])
@pytest.mark.parametrize("byte_bounded", [False, True])
def test_actual_hard_process_loss_preserves_only_durable_record_history(tmp_path, fault_point, byte_bounded):
    import subprocess
    import sys
    from pathlib import Path

    root = str(Path(__file__).resolve().parents[3])
    path = tmp_path / "history.db"
    selection_path = tmp_path / "independent-source.json"
    process = subprocess.run([
        sys.executable, "-I", "-B", "-c", '''
import json
import os
import sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from python.runtime_bootstrap import ensure_repo_imports
ensure_repo_imports()
import ef_py
from dataclasses import replace
from tests.runtime.bindings.consumer_neutral_owner_fixtures import _endpoint, _selection
from python.simulation.neutral_record_transfer import enable_neutral_record_durable_history, record_world_text
from python.simulation.neutral_record_history import _RecordHistoryWriter
from echelon_forge_sdk.contracts.consumer_record_history import NeutralRecordHistoryReader
from echelon_forge_sdk.contracts.consumer_record_journal import NeutralRecordCommit, RecordCommitKind, record_commit_size
from python.simulation.native_identity_projection import project_native_world_ref
path, selection_path = Path(sys.argv[2]), Path(sys.argv[3])
endpoint, owner = _endpoint()
world = _selection(ef_py.RuntimeFacade(1))
identity, _ = project_native_world_ref(world.world_ref)
quota = None
if sys.argv[5] == 'True':
    # Exactly one of the two actual commit bodies can be retained; the second
    # must evict the first atomically with its head and byte watermark.
    quota = max(
        record_commit_size(NeutralRecordCommit(i, RecordCommitKind.WRITE, text, identity, None))
        for i, text in enumerate(('already durable', 'possibly durable'), 1)
    )
source = enable_neutral_record_durable_history(endpoint, path, max_retained_bytes=quota)
# Assembly independently retains the actual owner-issued exact source before
# either requested owner mutation; never derive it from the journal file.
selection_path.write_text(json.dumps([source.generation.hex, source.agent_id, source.reset_index,
    source.descriptor_pin.profile, source.descriptor_pin.digest,
    source.artifact_pin.profile, source.artifact_pin.digest, source.selection.contract_version,
    source.max_retained_bytes]))
endpoint = replace(endpoint, expected=record_world_text(endpoint, world, 'already durable'))
append = _RecordHistoryWriter.append

def exit_hard():
    print('ACTUAL OWNER BEFORE IN-MEMORY PUBLICATION', flush=True)
    os._exit(86)

if sys.argv[4] == 'after_commit_ack':
    def lost_ack(writer, revision, commits, commit):
        append(writer, revision, commits, commit)
        assert owner.is_current(endpoint.expected)
        reader = NeutralRecordHistoryReader(path, source=source)
        assert reader.recover().snapshot.value == commit
        reader.close()
        exit_hard()
    _RecordHistoryWriter.append = lost_ack
else:
    # SQLite has actually written the transaction's changes; terminate at
    # the real COMMIT trace before it executes, leaving a rollback journal.
    def trace(sql):
        if sql == 'COMMIT':
            assert Path(str(path) + '-journal').exists()
            assert owner.is_current(endpoint.expected)
            exit_hard()
    owner._history._db.set_trace_callback(trace)
record_world_text(endpoint, world, 'possibly durable')
raise AssertionError('expected hard process loss')
''', root, str(path), str(selection_path), fault_point, str(byte_bounded),
    ], capture_output=True, text=True, timeout=30)
    assert process.returncode == 86, process.stdout + process.stderr
    assert "ACTUAL OWNER BEFORE IN-MEMORY PUBLICATION" in process.stdout
    # A new isolated SDK-only process uses the separately retained selection.
    # Recovery is a detached historical read, not a revived owner, execution
    # replay, proof of a returned live World attachment or reset completion.
    recovered = subprocess.run([
        sys.executable, "-I", "-B", "-c", '''
import json
import sys
from pathlib import Path
from uuid import UUID
sys.path.insert(0, sys.argv[1])
from echelon_forge_sdk.composition.declarations import ContentPin
from echelon_forge_sdk.contracts.consumer_record_journal import (
    RecordJournalSource, NEUTRAL_RECORD_JOURNAL_SERVICE, NEUTRAL_RECORD_BYTE_JOURNAL_SERVICE,
)
from echelon_forge_sdk.contracts.consumer_record_history import NeutralRecordHistoryReader, RecordHistoryRetirement
values = json.loads(Path(sys.argv[3]).read_text())
route = NEUTRAL_RECORD_BYTE_JOURNAL_SERVICE if values[7] == "2" else NEUTRAL_RECORD_JOURNAL_SERVICE
source = RecordJournalSource(route, UUID(values[0]), values[1], values[2],
    ContentPin(values[3], values[4]), ContentPin(values[5], values[6]), values[8])
reader = NeutralRecordHistoryReader(Path(sys.argv[2]), source=source)
result = reader.recover()
assert result.retirement is RecordHistoryRetirement.UNKNOWN
assert result.snapshot.cursor.source == source
if sys.argv[4] == 'after_commit_ack':
    assert result.snapshot.cursor.revision == 2
    expected = ['already durable', 'possibly durable'] if values[8] is None else ['possibly durable']
    assert [c.text for c in result.commits] == expected
    if values[8] is not None:
        assert result.retained_body_bytes <= values[8]
else:
    assert result.snapshot.cursor.revision == 1
    assert [c.text for c in result.commits] == ['already durable']
assert 'ef_py' not in sys.modules and 'python.simulation.neutral_record_transfer' not in sys.modules
reader.close()
''', root, str(path), str(selection_path), fault_point,
    ], capture_output=True, text=True, timeout=30)
    assert recovered.returncode == 0, recovered.stdout + recovered.stderr


def test_actual_byte_bounded_history_coherent_retention_pages_and_quota_refusal(tmp_path):
    from echelon_forge_sdk.contracts.consumer_host import ConsumerRefusal, ConsumerRefusalReason
    from echelon_forge_sdk.contracts.consumer_record_journal import (
        MAX_RECORD_JOURNAL_BYTES, NEUTRAL_RECORD_BYTE_JOURNAL_SERVICE, NeutralRecordCommit, RecordJournalCursor,
        record_commit_size,
    )
    from python.simulation.consumer_record_journal import NeutralRecordJournalService
    from python.simulation.native_identity_projection import project_native_world_ref

    path = tmp_path / "v2.db"
    endpoint, owner = _endpoint()
    world = _selection(ef_py.RuntimeFacade(1))
    old = SelectedNeutralRecordJournal(endpoint)
    for invalid in (True, 0, -1, MAX_RECORD_JOURNAL_BYTES + 1):
        with pytest.raises(NeutralRecordTransferError, match="byte_limit_invalid"):
            enable_neutral_record_durable_history(endpoint, path, max_retained_bytes=invalid)
        assert not path.exists() and owner.is_current(endpoint.expected)

    identity, _ = project_native_world_ref(world.world_ref)
    text = "actual Ω\ud800"
    size = record_commit_size(NeutralRecordCommit(1, RecordCommitKind.WRITE, text, identity, None))
    maximum = size * 2
    source = enable_neutral_record_durable_history(endpoint, path, max_retained_bytes=maximum)
    assert source.selection == NEUTRAL_RECORD_BYTE_JOURNAL_SERVICE
    assert source.max_retained_bytes == maximum
    with pytest.raises(NeutralRecordTransferError, match="retention_profile_changed"):
        old.snapshot()
    with pytest.raises(ConsumerRefusal) as error:
        NeutralRecordJournalService(endpoint, contract_ref=source.selection.contract_ref, contract_version="1")
    assert error.value.reason is ConsumerRefusalReason.UNSUPPORTED_CONTRACT
    live = NeutralRecordJournalService(endpoint, contract_ref=source.selection.contract_ref, contract_version="2")
    reader = NeutralRecordHistoryReader(path, source=source)
    initial = live.snapshot()
    assert reader.recover().snapshot == initial
    with pytest.raises(RecordHistoryError):
        NeutralRecordHistoryReader(path, source=replace(source, max_retained_bytes=maximum - 1))

    for revision in (1, 2, 3):
        endpoint = replace(endpoint, expected=record_world_text(endpoint, world, text))
        observed = reader.recover()
        assert observed.snapshot == live.snapshot()
        assert observed.snapshot.cursor.revision == revision
        assert observed.retained_body_bytes == min(revision, 2) * size
    assert [commit.revision for commit in observed.commits] == [2, 3]
    for access in (live, observed):
        with pytest.raises(RecordJournalRefusal) as error:
            access.read_events(after=initial.cursor, limit=64)
        assert error.value.code is RecordJournalRefusalCode.CURSOR_EXPIRED
        after = RecordJournalCursor(source, 1)
        with pytest.raises(RecordJournalRefusal) as error:
            access.read_events(after=after, limit=64, max_bytes=size - 1)
        assert error.value.code is RecordJournalRefusalCode.BYTE_LIMIT_TOO_SMALL
        page = access.read_events(after=after, limit=64, max_bytes=size)
        assert page.oldest_retained_revision == 2 and page.has_more
        assert page.retained_body_bytes == size
        assert page.commits == observed.commits[:1] and page.next_cursor.revision == 2
        final = access.read_events(after=page.next_cursor, limit=64, max_bytes=size)
        assert final.commits == observed.commits[1:] and not final.has_more

    # Byte quota refusal is before any storage/memory mutation. It does not
    # quarantine the generation or lose a retained predecessor.
    with pytest.raises(NeutralRecordTransferError, match="record_byte_quota_exceeded"):
        record_world_text(endpoint, world, "x" * maximum)
    assert owner.is_current(endpoint.expected)
    assert reader.recover() == observed and live.snapshot() == observed.snapshot
    endpoint = replace(endpoint, expected=record_world_text(endpoint, world, "small"))
    assert reader.recover().snapshot == live.snapshot()
    assert live.snapshot().cursor.revision == 4
    endpoint.roster.reset(episode_seed=11)
    retired = reader.recover()
    assert retired.retirement is RecordHistoryRetirement.RESET
    assert retired.snapshot.cursor.source == source and retired.snapshot.cursor.revision == 4
    with pytest.raises(ConsumerRefusal):
        live.snapshot()
    fresh = replace(endpoint, member=endpoint.roster.capture_member("record"), expected=owner.capture())
    assert SelectedNeutralRecordJournal(fresh).snapshot().cursor.source.max_retained_bytes is None
    endpoint.roster.close()
    reader.close()
    live.close()


@pytest.mark.parametrize("mutation", [
    "DELETE FROM commits WHERE revision=(SELECT MIN(revision) FROM commits)",
    "UPDATE head SET oldest=x'0000000000000002'",
    "UPDATE head SET retained_bytes=99999999",
    "UPDATE commits SET body=zeroblob(10000000)",
    "ALTER TABLE head ADD COLUMN extra INTEGER",
    "ALTER TABLE commits RENAME TO old_commits; CREATE VIEW commits AS SELECT * FROM old_commits",
])
def test_byte_bounded_reader_refuses_missing_prefix_wrong_watermark_oversize_and_schema(tmp_path, mutation):
    path = tmp_path / "v2.db"
    endpoint, _ = _endpoint()
    world = _selection(ef_py.RuntimeFacade(1))
    source = enable_neutral_record_durable_history(endpoint, path, max_retained_bytes=4096)
    reader = NeutralRecordHistoryReader(path, source=source)
    for text in ("actual first", "actual second"):
        endpoint = replace(endpoint, expected=record_world_text(endpoint, world, text))
    assert len(reader.recover().commits) == 2
    endpoint.roster.close()
    with sqlite3.connect(path) as db:
        db.executescript(mutation)
    with pytest.raises(RecordHistoryError):
        reader.recover()
    assert reader.closed


def test_byte_bounded_owner_rejects_storage_trigger_divergence_before_publication(tmp_path):
    path = tmp_path / "v2.db"
    endpoint, owner = _endpoint()
    world = _selection(ef_py.RuntimeFacade(1))
    source = enable_neutral_record_durable_history(endpoint, path, max_retained_bytes=4096)
    reader = NeutralRecordHistoryReader(path, source=source)
    before = reader.recover()
    # Simulate lost storage effect despite SQL succeeding. The owner checks the
    # exact transactional publication before acknowledgment.
    with sqlite3.connect(path) as db:
        db.execute("CREATE TRIGGER lose_commit AFTER INSERT ON commits BEGIN DELETE FROM commits; END")
    with pytest.raises(RecordHistoryError):
        record_world_text(endpoint, world, "not published")
    assert not owner.is_current(endpoint.expected)
    assert reader.recover() == before
    endpoint.roster.close()
    reader.close()


def test_actual_copy_and_restore_quota_refusals_leave_destination_and_source_unchanged(tmp_path):
    world = _selection(ef_py.RuntimeFacade(1))
    source, source_owner = _endpoint()
    source = replace(source, expected=record_world_text(source, world, "actual transfer text"))
    source_before = SelectedNeutralRecordJournal(source).snapshot()

    tiny, tiny_owner = _endpoint()
    tiny_reader = _enable(tmp_path / "tiny.db", tiny, max_retained_bytes=1)
    before = tiny_reader.recover()
    with pytest.raises(NeutralRecordTransferError, match="byte_quota_exceeded"):
        transfer_world_record(world, source, tiny, intervention_digest="a" * 64, horizon=3)
    assert source_owner.is_current(source.expected)
    assert SelectedNeutralRecordJournal(source).snapshot() == source_before
    assert tiny_owner.is_current(tiny.expected) and tiny_reader.recover() == before

    receiver, _ = _endpoint()
    transfer = transfer_world_record(world, source, receiver, intervention_digest="a" * 64, horizon=3)
    receiver = replace(receiver, expected=transfer.record)
    child = _selection(transfer.branch)
    checkpoint = capture_world_record_checkpoint(child, receiver)
    with pytest.raises(NeutralRecordTransferError, match="byte_quota_exceeded"):
        restore_world_record_checkpoint(checkpoint, tiny)
    assert checkpoint.valid()
    assert tiny_owner.is_current(tiny.expected) and tiny_reader.recover() == before
    checkpoint.close()
    for endpoint in (source, tiny, receiver):
        endpoint.roster.close()
    tiny_reader.close()

def _delivery(endpoint, after, *, limit=2, max_bytes=4096, version="1"):
    return NeutralRecordDeliveryService(
        endpoint, contract_ref=NEUTRAL_RECORD_DELIVERY_SERVICE.contract_ref,
        contract_version=version, after=after, limit=limit, max_bytes=max_bytes,
    )


def test_actual_selected_delivery_independent_ack_retry_and_explicit_live_reattach(tmp_path):
    path = tmp_path / "history.db"
    endpoint, owner = _endpoint()
    world = _selection(ef_py.RuntimeFacade(1))
    reader = _enable(path, endpoint, max_retained_bytes=4096)
    zero = reader.recover().snapshot.cursor
    first, second = _delivery(endpoint, zero), _delivery(endpoint, zero, limit=1)
    assert isinstance(first, NeutralRecordDeliveryAccess)
    assert first.contract_ref == NEUTRAL_RECORD_DELIVERY_SERVICE.contract_ref
    assert first.contract_version == NEUTRAL_RECORD_DELIVERY_SERVICE.contract_version
    assert first.poll().receipt is None
    assert first.acknowledged_cursor == zero

    for text in ("same", "same", "last"):
        endpoint = replace(endpoint, expected=record_world_text(endpoint, world, text))
    one = first.poll()
    other = second.poll()
    assert one.page == reader.recover().read_events(after=zero, limit=2, max_bytes=4096)
    assert [row.text for row in one.page.commits] == ["same", "same"]
    assert one.receipt.through.revision == 2 and other.receipt.through.revision == 1
    assert first.acknowledged_cursor == second.acknowledged_cursor == zero
    assert first.poll() == one
    for receipt, refusal in (
        (other.receipt, RecordDeliveryRefusalCode.WRONG_SUBSCRIPTION),
        (None, RecordDeliveryRefusalCode.INVALID_ACK),
        (replace(one.receipt, delivery_id=uuid4()), RecordDeliveryRefusalCode.ACK_NOT_PENDING),
        (replace(one.receipt, through=other.receipt.through), RecordDeliveryRefusalCode.ACK_NOT_PENDING),
    ):
        with pytest.raises(RecordDeliveryRefusal) as error:
            first.acknowledge(receipt)
        assert error.value.code is refusal
    assert first.poll() == one and first.acknowledged_cursor == zero
    cursor = first.acknowledge(one.receipt)
    assert cursor == one.page.next_cursor and second.acknowledged_cursor == zero
    last = first.poll()
    assert last.page.commits[0].text == "last"
    assert first.acknowledge(one.receipt) == cursor
    assert first.poll() == last and first.acknowledged_cursor == cursor
    first.close()
    first.close()
    assert first.closed and not second.closed
    assert first.acknowledged_cursor == cursor
    for call in (first.poll, lambda: first.acknowledge(last.receipt)):
        with pytest.raises(ConsumerRefusal) as error:
            call()
        assert error.value.reason is ConsumerRefusalReason.LOCAL_ACCESS_CLOSED
    # Recover real committed history separately; the durable reader has no
    # knowledge of local acknowledgment. Reattaching uses the independent
    # saved cursor and a newly selected actual live endpoint.
    recovered = reader.recover()
    assert recovered.snapshot.cursor.revision == 3
    assert recovered.read_events(after=cursor, limit=2) == last.page
    resumed = _delivery(endpoint, cursor)
    retried = resumed.poll()
    assert retried.page == last.page and retried.receipt != last.receipt
    with pytest.raises(RecordDeliveryRefusal) as error:
        resumed.acknowledge(last.receipt)
    assert error.value.code is RecordDeliveryRefusalCode.WRONG_SUBSCRIPTION
    assert resumed.acknowledge(retried.receipt) == recovered.snapshot.cursor
    empty = resumed.poll()
    assert empty.receipt is None and not empty.page.commits
    with pytest.raises(RecordDeliveryRefusal) as error:
        resumed.acknowledge(one.receipt)
    assert error.value.code is RecordDeliveryRefusalCode.WRONG_SUBSCRIPTION
    assert owner.is_current(endpoint.expected)
    assert second.poll() == other
    second.acknowledge(other.receipt)
    next_second = second.poll()
    assert next_second.page.commits[0].revision == 2
    second.acknowledge(next_second.receipt)
    with pytest.raises(RecordDeliveryRefusal) as error:
        second.acknowledge(other.receipt)
    assert error.value.code is RecordDeliveryRefusalCode.ACK_NOT_PENDING
    assert second.acknowledged_cursor == next_second.page.next_cursor
    resumed.close()
    second.close()
    endpoint.roster.close()
    reader.close()


def test_actual_slow_delivery_retains_only_pending_page_and_reports_post_ack_gap(tmp_path):
    endpoint, _ = _endpoint()
    world = _selection(ef_py.RuntimeFacade(1))
    identity = project_native_world_ref(world.world_ref)[0]
    size = record_commit_size(NeutralRecordCommit(1, RecordCommitKind.WRITE, "x", identity, None))
    reader = _enable(tmp_path / "history.db", endpoint, max_retained_bytes=size * 2)
    zero = reader.recover().snapshot.cursor
    slow = _delivery(endpoint, zero, limit=2, max_bytes=size)
    for _ in range(2):
        endpoint = replace(endpoint, expected=record_world_text(endpoint, world, "x"))
    pending = slow.poll()
    assert len(pending.page.commits) == 1 and pending.page.retained_body_bytes == size
    assert pending.page.has_more and pending.page.head.revision == 2
    for _ in range(3):
        endpoint = replace(endpoint, expected=record_world_text(endpoint, world, "x"))
    retained = reader.recover()
    assert [row.revision for row in retained.commits] == [4, 5]
    assert slow.poll() == pending
    cursor = slow.acknowledge(pending.receipt)
    assert cursor.revision == 1
    for call in (slow.poll, lambda: _delivery(endpoint, cursor, max_bytes=size)):
        with pytest.raises(RecordJournalRefusal) as error:
            call()
        assert error.value.code is RecordJournalRefusalCode.CURSOR_EXPIRED
    assert slow.acknowledged_cursor == cursor
    # Explicit fresh starting snapshot reattachment does not recover lost
    # commits or implicitly move the old subscriber.
    snapshot = SelectedNeutralRecordJournal(endpoint).snapshot()
    fresh = _delivery(endpoint, snapshot.cursor, max_bytes=size)
    assert fresh.poll().receipt is None
    assert slow.acknowledged_cursor.revision == 1
    fresh.close()
    slow.close()
    endpoint.roster.close()
    reader.close()


@pytest.mark.parametrize("retire", ["reset", "close", "fault"])
def test_actual_delivery_never_replays_or_acks_pending_after_generation_retired(tmp_path, monkeypatch, retire):
    endpoint, _ = _endpoint()
    world = _selection(ef_py.RuntimeFacade(1))
    reader = _enable(tmp_path / "history.db", endpoint, max_retained_bytes=4096)
    zero = reader.recover().snapshot.cursor
    polling, acknowledging = _delivery(endpoint, zero), _delivery(endpoint, zero)
    endpoint = replace(endpoint, expected=record_world_text(endpoint, world, "current commit"))
    first, second = polling.poll(), acknowledging.poll()
    if retire == "reset":
        endpoint.roster.reset(episode_seed=3)
        expected = RecordHistoryRetirement.RESET
    elif retire == "close":
        endpoint.roster.close()
        expected = RecordHistoryRetirement.CLOSED
    else:
        # Actual durable writer failure, not synthetic adapter refusal.
        append = _RecordHistoryWriter.append
        def fail_after_commit(writer, previous, commits, commit):
            append(writer, previous, commits, commit)
            raise sqlite3.OperationalError("injected lost publication acknowledgment")
        with monkeypatch.context() as patch:
            patch.setattr(_RecordHistoryWriter, "append", fail_after_commit)
            with pytest.raises(sqlite3.OperationalError):
                record_world_text(endpoint, world, "durable append before fault")
        expected = RecordHistoryRetirement.UNKNOWN
    for access, call in ((polling, polling.poll), (acknowledging, lambda: acknowledging.acknowledge(second.receipt))):
        with pytest.raises(ConsumerRefusal) as error:
            call()
        assert error.value.reason is ConsumerRefusalReason.OWNER_REFUSED
        assert access.closed and access.acknowledged_cursor == zero
        with pytest.raises(ConsumerRefusal) as error:
            access.acknowledge(first.receipt)
        assert error.value.reason is ConsumerRefusalReason.LOCAL_ACCESS_CLOSED
    recovered = reader.recover()
    assert recovered.retirement is expected
    assert recovered.snapshot.cursor.revision == (2 if retire == "fault" else 1)
    reader.close()


def test_actual_delivery_refuses_invalid_policy_cursor_or_contract_before_acquisition(tmp_path):
    endpoint, _ = _endpoint()
    legacy = SelectedNeutralRecordJournal(endpoint).snapshot().cursor
    with pytest.raises(ConsumerRefusal) as error:
        _delivery(endpoint, legacy)
    assert error.value.reason is ConsumerRefusalReason.UNSUPPORTED_CONTRACT

    reader = _enable(tmp_path / "history.db", endpoint, max_retained_bytes=4096)
    zero = reader.recover().snapshot.cursor
    with pytest.raises(ConsumerRefusal) as error:
        _delivery(endpoint, zero, version="2")
    assert error.value.reason is ConsumerRefusalReason.UNSUPPORTED_CONTRACT
    for cursor, options, refusal in (
        (zero, {"limit": True}, RecordJournalRefusalCode.INVALID_LIMIT),
        (zero, {"limit": 65}, RecordJournalRefusalCode.INVALID_LIMIT),
        (zero, {"max_bytes": 0}, RecordJournalRefusalCode.INVALID_BYTE_LIMIT),
        (legacy, {}, RecordJournalRefusalCode.WRONG_SOURCE),
        (None, {}, RecordJournalRefusalCode.INVALID_CURSOR),
        (replace(zero, revision=1), {}, RecordJournalRefusalCode.CURSOR_AHEAD),
    ):
        with pytest.raises(RecordJournalRefusal) as error:
            _delivery(endpoint, cursor, **options)
        assert error.value.code is refusal
    assert reader.recover().snapshot.cursor == zero
    world = _selection(ef_py.RuntimeFacade(1))
    endpoint = replace(endpoint, expected=record_world_text(endpoint, world, "some commit"))
    with pytest.raises(RecordJournalRefusal) as error:
        _delivery(endpoint, zero, max_bytes=1)
    assert error.value.code is RecordJournalRefusalCode.BYTE_LIMIT_TOO_SMALL
    reader.close()
    endpoint.roster.close()
