"""Private durable writer for the existing actual neutral record owner boundary."""
from __future__ import annotations

from pathlib import Path

from echelon_forge_sdk.composition.byte_facts import raw_sha256
from echelon_forge_sdk.contracts.consumer_record_history import (
    RecordHistoryError, RecordHistoryRetirement, history_commit_bytes, history_source_bytes,
    read_record_history, revision_bytes,
)
from echelon_forge_sdk.contracts.consumer_record_journal import (
    NEUTRAL_RECORD_JOURNAL_CAPACITY, NeutralRecordCommit, RecordJournalSource,
)
from echelon_forge_sdk.contracts.local_sqlite import connect_existing_local_journal


class _RecordHistoryWriter:
    """Owner-private only: never open an old history for mutation or replay."""

    def __init__(self, path: Path, source: RecordJournalSource) -> None:
        # Caller exclusively reserved the new selected file. Failure from
        # this point quarantines the selected actual record generation.
        self._source = source
        self._source_bytes = history_source_bytes(source)
        self._db = connect_existing_local_journal(path, synchronous="EXTRA")
        try:
            with self._db:
                self._db.execute("BEGIN IMMEDIATE")
                self._db.execute("CREATE TABLE identity (source BLOB NOT NULL, digest TEXT NOT NULL)")
                self._db.execute("CREATE TABLE head (revision BLOB NOT NULL, retirement TEXT NOT NULL)")
                self._db.execute("CREATE TABLE commits (revision BLOB PRIMARY KEY NOT NULL, body BLOB NOT NULL, digest TEXT NOT NULL)")
                self._db.execute("INSERT INTO identity VALUES (?, ?)", (self._source_bytes, raw_sha256(self._source_bytes)))
                self._db.execute("INSERT INTO head VALUES (?, ?)", (revision_bytes(0), RecordHistoryRetirement.UNKNOWN.value))
        except BaseException:
            self._db.close()
            raise

    @property
    def source(self) -> RecordJournalSource:
        return self._source

    def _require_previous(self, revision: int, commits: tuple[NeutralRecordCommit, ...]) -> None:
        observed = read_record_history(self._db, self._source)
        if (observed.snapshot.cursor.revision != revision or observed.commits != commits
                or observed.retirement is not RecordHistoryRetirement.UNKNOWN):
            raise RecordHistoryError("selected durable record history diverged")

    def append(self, previous: int, commits: tuple[NeutralRecordCommit, ...], commit: NeutralRecordCommit) -> None:
        if commit.revision != previous + 1:
            raise RecordHistoryError("noncontiguous actual record commit")
        body = history_commit_bytes(self._source_bytes, commit)
        with self._db:
            self._db.execute("BEGIN IMMEDIATE")
            self._require_previous(previous, commits)
            self._db.execute("INSERT INTO commits VALUES (?, ?, ?)", (revision_bytes(commit.revision), body, raw_sha256(body)))
            self._db.execute("UPDATE head SET revision=?", (revision_bytes(commit.revision),))
            if commit.revision > NEUTRAL_RECORD_JOURNAL_CAPACITY:
                self._db.execute("DELETE FROM commits WHERE revision <= ?",
                                 (revision_bytes(commit.revision - NEUTRAL_RECORD_JOURNAL_CAPACITY),))
        # Only after successful transaction acknowledgment may the actual
        # record owner publish its new in-memory state.

    def retire(self, revision: int, commits: tuple[NeutralRecordCommit, ...], reason: RecordHistoryRetirement) -> None:
        if reason not in (RecordHistoryRetirement.CLOSED, RecordHistoryRetirement.RESET):
            raise RecordHistoryError("explicit retirement required")
        with self._db:
            self._db.execute("BEGIN IMMEDIATE")
            self._require_previous(revision, commits)
            self._db.execute("UPDATE head SET retirement=?", (reason.value,))

    def close(self) -> None:
        self._db.close()
