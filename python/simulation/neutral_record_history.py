"""Private durable writer for the existing actual neutral record owner boundary."""
from __future__ import annotations

from pathlib import Path

from echelon_forge_sdk.composition.byte_facts import raw_sha256
from echelon_forge_sdk.contracts.consumer_record_history import (
    RecordHistoryError, RecordHistoryRetirement, history_commit_bytes, history_source_bytes,
    read_record_history, revision_bytes,
)
from echelon_forge_sdk.contracts.consumer_record_journal import (
    NeutralRecordCommit, RecordJournalSource, record_commit_size, retain_record_commits,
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
                if source.max_retained_bytes is None:
                    self._db.execute("CREATE TABLE head (revision BLOB NOT NULL, retirement TEXT NOT NULL)")
                else:
                    self._db.execute("CREATE TABLE head (revision BLOB NOT NULL, retirement TEXT NOT NULL, "
                                     "oldest BLOB NOT NULL, retained_bytes INTEGER NOT NULL)")
                self._db.execute("CREATE TABLE commits (revision BLOB PRIMARY KEY NOT NULL, body BLOB NOT NULL, digest TEXT NOT NULL)")
                self._db.execute("INSERT INTO identity VALUES (?, ?)", (self._source_bytes, raw_sha256(self._source_bytes)))
                initial = (revision_bytes(0), RecordHistoryRetirement.UNKNOWN.value)
                if source.max_retained_bytes is None:
                    self._db.execute("INSERT INTO head VALUES (?, ?)", initial)
                else:
                    self._db.execute("INSERT INTO head VALUES (?, ?, ?, ?)", (*initial, revision_bytes(0), 0))
        except BaseException:
            self._db.close()
            raise

    @property
    def source(self) -> RecordJournalSource:
        return self._source

    def _require_state(
        self, revision: int, commits: tuple[NeutralRecordCommit, ...],
        retirement: RecordHistoryRetirement = RecordHistoryRetirement.UNKNOWN,
    ) -> None:
        observed = read_record_history(self._db, self._source)
        if (observed.snapshot.cursor.revision != revision or observed.commits != commits
                or observed.retirement is not retirement):
            raise RecordHistoryError("selected durable record history diverged")

    def append(self, previous: int, commits: tuple[NeutralRecordCommit, ...], commit: NeutralRecordCommit) -> None:
        if commit.revision != previous + 1:
            raise RecordHistoryError("noncontiguous actual record commit")
        body = history_commit_bytes(self._source_bytes, commit)
        retained = retain_record_commits((*commits, commit), max_retained_bytes=self.source.max_retained_bytes)
        oldest = retained[0].revision
        with self._db:
            self._db.execute("BEGIN IMMEDIATE")
            self._require_state(previous, commits)
            self._db.execute("INSERT INTO commits VALUES (?, ?, ?)", (revision_bytes(commit.revision), body, raw_sha256(body)))
            if self.source.max_retained_bytes is None:
                self._db.execute("UPDATE head SET revision=?", (revision_bytes(commit.revision),))
            else:
                self._db.execute("UPDATE head SET revision=?, oldest=?, retained_bytes=?",
                                 (revision_bytes(commit.revision), revision_bytes(oldest),
                                  sum(record_commit_size(row) for row in retained)))
            self._db.execute("DELETE FROM commits WHERE revision < ?", (revision_bytes(oldest),))
            self._require_state(commit.revision, retained)
        # Only after successful transaction acknowledgment may the actual
        # record owner publish its new in-memory state.

    def retire(self, revision: int, commits: tuple[NeutralRecordCommit, ...], reason: RecordHistoryRetirement) -> None:
        if reason not in (RecordHistoryRetirement.CLOSED, RecordHistoryRetirement.RESET):
            raise RecordHistoryError("explicit retirement required")
        with self._db:
            self._db.execute("BEGIN IMMEDIATE")
            self._require_state(revision, commits)
            self._db.execute("UPDATE head SET retirement=?", (reason.value,))
            self._require_state(revision, commits, reason)

    def close(self) -> None:
        self._db.close()
