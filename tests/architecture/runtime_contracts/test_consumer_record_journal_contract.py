"""Passive SDK record journal value validation without Native runtime."""

from dataclasses import FrozenInstanceError, replace
from uuid import uuid4

import pytest

from echelon_forge_sdk.contracts.consumer_record_journal import (
    NEUTRAL_RECORD_JOURNAL_SERVICE,
    NeutralRecordCommit,
    NeutralRecordJournalPage,
    NeutralRecordJournalSnapshot,
    RecordCommitKind,
    RecordJournalCursor,
    RecordJournalSource,
)
from tests.architecture.runtime_contracts.test_consumer_checkpoint_contract import _metadata


def _source():
    facts = _metadata()
    return RecordJournalSource(
        NEUTRAL_RECORD_JOURNAL_SERVICE, uuid4(), "record", 1, facts.descriptor_pin, facts.artifact_pin,
    )


def _commit(revision):
    return NeutralRecordCommit(revision, RecordCommitKind.WRITE, "", _metadata().historical_source_world, None)


def test_record_journal_exact_source_uint64_and_passive_snapshot_consistency():
    source = _source()
    zero = RecordJournalCursor(source, 0)
    one = replace(zero, revision=1)
    assert NeutralRecordJournalSnapshot(zero, None).value is None
    commit = _commit(1)
    state = NeutralRecordJournalSnapshot(one, commit)
    assert state.value == commit
    assert replace(one, source=replace(source, generation=uuid4())) != one
    with pytest.raises(FrozenInstanceError):
        state.value.text = "changed"
    for invalid in (True, -1, "1", 1 << 64):
        with pytest.raises(ValueError):
            replace(zero, revision=invalid)
    for cursor, value in ((zero, commit), (one, None), (one, _commit(2))):
        with pytest.raises(ValueError):
            NeutralRecordJournalSnapshot(cursor, value)


def test_record_commit_projection_and_copy_provenance_are_exact():
    facts = _metadata()
    row = _commit(1)
    for invalid in (None, bytearray(row.world_identity), b"{}", row.world_identity + b"\n"):
        with pytest.raises((ValueError, TypeError)):
            replace(row, world_identity=invalid)
    with pytest.raises(ValueError):
        replace(row, copied_from=facts.captured_state_world)
    with pytest.raises(ValueError):
        replace(row, kind=RecordCommitKind.TRANSFER, copied_from=row.world_identity)
    assert replace(row, kind=RecordCommitKind.RESTORE, copied_from=facts.captured_state_world).copied_from
    with pytest.raises(ValueError):
        replace(row, revision=0)


def test_retained_journal_page_refuses_hidden_gaps_and_discontinuous_records():
    zero = RecordJournalCursor(_source(), 0)
    two = replace(zero, revision=2)
    page = NeutralRecordJournalPage(zero, two, 1, (_commit(1),))
    assert page.has_more and page.next_cursor.revision == 1
    at_end = NeutralRecordJournalPage(two, two, 1, ())
    assert not at_end.has_more and at_end.next_cursor == two
    for changes in (
        {"commits": ()}, {"commits": (_commit(2),)}, {"commits": (_commit(1), _commit(1))},
        {"oldest_retained_revision": 2}, {"head": replace(two, source=_source())},
        {"after": two}, {"head": zero},
    ):
        with pytest.raises(ValueError):
            replace(page, **changes)
    with pytest.raises(TypeError):
        replace(page, commits=list(page.commits))


def test_versioned_byte_bound_and_explicit_page_budget_keep_v1_compatibility():
    from echelon_forge_sdk.contracts.consumer_record_journal import (
        MAX_RECORD_JOURNAL_BYTES,
        NEUTRAL_RECORD_BYTE_JOURNAL_SERVICE,
        RecordJournalRefusal,
        RecordJournalRefusalCode,
        project_record_journal_page,
        record_commit_size,
        retain_record_commits,
    )

    legacy = _source()
    commits = tuple(replace(_commit(i), text="line Ω\ud800") for i in range(1, 4))
    size = record_commit_size(commits[0])
    assert all(record_commit_size(commit) == size for commit in commits)
    with pytest.raises(ValueError):
        replace(legacy, max_retained_bytes=size)
    for invalid in (None, True, 0, -1, "1", MAX_RECORD_JOURNAL_BYTES + 1):
        with pytest.raises(ValueError):
            replace(legacy, selection=NEUTRAL_RECORD_BYTE_JOURNAL_SERVICE, max_retained_bytes=invalid)
    source = replace(legacy, selection=NEUTRAL_RECORD_BYTE_JOURNAL_SERVICE, max_retained_bytes=size * 2)
    assert retain_record_commits(commits, max_retained_bytes=None) == commits
    retained = retain_record_commits(commits, max_retained_bytes=source.max_retained_bytes)
    assert retained == commits[1:]
    with pytest.raises(RecordJournalRefusal) as error:
        retain_record_commits(commits, max_retained_bytes=size - 1)
    assert error.value.code is RecordJournalRefusalCode.BYTE_LIMIT_TOO_SMALL
    head = RecordJournalCursor(source, 3)
    after = replace(head, revision=1)
    bounded = project_record_journal_page(head, retained, after=after, limit=64, max_bytes=size)
    assert bounded.commits == commits[1:2]
    assert bounded.retained_body_bytes == size
    assert bounded.oldest_retained_revision == 2
    assert bounded.has_more
    assert bounded.next_cursor.revision == 2
    last = project_record_journal_page(head, retained, after=bounded.next_cursor, limit=1, max_bytes=size)
    assert last.commits == commits[2:]
    assert not last.has_more
    for cursor, budget, refusal in (
        (replace(after, revision=0), size, RecordJournalRefusalCode.CURSOR_EXPIRED),
        (replace(after, source=legacy), size, RecordJournalRefusalCode.WRONG_SOURCE),
        (after, size - 1, RecordJournalRefusalCode.BYTE_LIMIT_TOO_SMALL),
        (after, False, RecordJournalRefusalCode.INVALID_BYTE_LIMIT),
    ):
        with pytest.raises(RecordJournalRefusal) as error:
            project_record_journal_page(head, retained, after=cursor, limit=64, max_bytes=budget)
        assert error.value.code is refusal
    with pytest.raises(ValueError):
        replace(bounded, oldest_retained_revision=3)
    # Legacy sources still require the original count-based oldest cursor.
    with pytest.raises(ValueError):
        NeutralRecordJournalPage(replace(after, source=legacy), replace(head, source=legacy), 2, commits[1:])


def test_new_sdk_reads_original_v1_history_bytes_without_migration(tmp_path):
    """An independently encoded original v1 layout must remain readable."""
    import json
    import sqlite3

    from echelon_forge_sdk.composition.byte_facts import raw_sha256
    from echelon_forge_sdk.contracts.consumer_record_history import (
        NeutralRecordHistoryReader, RecordHistoryError, RecordHistoryRetirement,
    )

    source = _source()
    # Deliberately use v1's actual old schema and canonical bytes directly,
    # not the new writer/serializer (which could share a changed assumption).
    encode = lambda data: json.dumps(data, ensure_ascii=True, separators=(",", ":"), allow_nan=False).encode("ascii")
    source_body = encode([
        1, source.selection.family.value, source.selection.contract_ref, "1", source.generation.hex,
        source.agent_id, source.reset_index, source.descriptor_pin.profile, source.descriptor_pin.digest,
        source.artifact_pin.profile, source.artifact_pin.digest,
    ])
    commit = replace(_commit(1), text="original Ω\ud800")
    commit_body = encode([
        raw_sha256(source_body), commit.revision, "write", commit.text, commit.world_identity.hex(), None,
    ])
    revision = b"\0" * 7 + b"\1"
    path = tmp_path / "v1.db"
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE identity (source BLOB NOT NULL, digest TEXT NOT NULL)")
        db.execute("CREATE TABLE head (revision BLOB NOT NULL, retirement TEXT NOT NULL)")
        db.execute("CREATE TABLE commits (revision BLOB PRIMARY KEY NOT NULL, body BLOB NOT NULL, digest TEXT NOT NULL)")
        db.execute("INSERT INTO identity VALUES (?,?)", (source_body, raw_sha256(source_body)))
        db.execute("INSERT INTO head VALUES (?,?)", (revision, "closed"))
        db.execute("INSERT INTO commits VALUES (?,?,?)", (revision, commit_body, raw_sha256(commit_body)))
    reader = NeutralRecordHistoryReader(path, source=source)
    recovered = reader.recover()
    assert recovered.retirement is RecordHistoryRetirement.CLOSED
    assert recovered.commits == (commit,)
    assert recovered.snapshot.cursor == RecordJournalCursor(source, 1)
    with sqlite3.connect(path) as db:
        db.execute("ALTER TABLE head RENAME TO old_head")
        db.execute("CREATE VIEW head AS SELECT * FROM old_head")
    with pytest.raises(RecordHistoryError):
        reader.recover()
    assert reader.closed

def test_record_delivery_receipt_requires_exact_nonempty_byte_bounded_page():
    from echelon_forge_sdk.contracts.consumer_record_journal import (
        NEUTRAL_RECORD_BYTE_JOURNAL_SERVICE,
        NeutralRecordDelivery,
        RecordDeliveryReceipt,
    )

    source = replace(_source(), selection=NEUTRAL_RECORD_BYTE_JOURNAL_SERVICE, max_retained_bytes=4096)
    zero, one, two = (RecordJournalCursor(source, rev) for rev in range(3))
    page = NeutralRecordJournalPage(zero, two, 1, (_commit(1),))
    receipt = RecordDeliveryReceipt(uuid4(), uuid4(), zero, one)
    delivered = NeutralRecordDelivery(page, receipt)
    assert delivered.receipt.through == page.next_cursor
    with pytest.raises(FrozenInstanceError):
        delivered.receipt.delivery_id = uuid4()
    with pytest.raises(ValueError):
        NeutralRecordDelivery(page, None)
    with pytest.raises(ValueError):
        NeutralRecordDelivery(page, replace(receipt, through=two))
    with pytest.raises(ValueError):
        replace(receipt, through=zero)
    with pytest.raises(ValueError):
        replace(receipt, through=replace(one, source=replace(source, generation=uuid4())))
    legacy = _source()
    legacy_zero = RecordJournalCursor(legacy, 0)
    with pytest.raises(ValueError):
        RecordDeliveryReceipt(uuid4(), uuid4(), legacy_zero, replace(legacy_zero, revision=1))
    empty = NeutralRecordJournalPage(two, two, 1, ())
    assert NeutralRecordDelivery(empty, None).receipt is None
    with pytest.raises(ValueError):
        NeutralRecordDelivery(empty, receipt)
