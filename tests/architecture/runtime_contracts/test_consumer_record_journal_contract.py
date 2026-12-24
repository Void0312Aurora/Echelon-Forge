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
