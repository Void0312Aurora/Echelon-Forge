"""Private durable writer for the existing actual neutral record owner boundary."""
from __future__ import annotations

from pathlib import Path
from threading import Lock
from uuid import UUID

from echelon_forge_sdk.composition.byte_facts import raw_sha256
from echelon_forge_sdk.contracts.consumer_record_history import (
    DurableNeutralRecordHistory, MAX_RECORD_DELIVERY_CHECKPOINTS, RecordDeliveryCheckpoint,
    RecordHistoryError, RecordHistoryRetirement, history_commit_bytes, history_source_bytes,
    read_record_delivery_checkpoint, read_record_history, record_delivery_checkpoint_bytes,
    record_delivery_checkpoint_ids, revision_bytes,
)
from echelon_forge_sdk.contracts.consumer_record_journal import (
    NeutralRecordCommit, RecordDeliveryRefusal, RecordDeliveryRefusalCode,
    RecordJournalSource, record_commit_size, retain_record_commits,
)
from echelon_forge_sdk.contracts.local_sqlite import connect_existing_local_journal


class _RecordHistoryWriter:
    """Owner-private only: never open an old history for mutation or replay."""

    def __init__(self, path: Path, source: RecordJournalSource) -> None:
        # Caller exclusively reserved the new selected file. Failure from
        # this point quarantines the selected actual record generation.
        self._source = source
        # One in-process access per durable subscription, for this actual
        # writer only. The existing caller serialization and SQLite thread
        # affinity still apply to all history operations.
        self._delivery_leases: dict[UUID, object] = {}
        self._delivery_lease_lock = Lock()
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
    ) -> DurableNeutralRecordHistory:
        observed = read_record_history(self._db, self._source)
        if (observed.snapshot.cursor.revision != revision or observed.commits != commits
                or observed.retirement is not retirement):
            raise RecordHistoryError("selected durable record history diverged")
        return observed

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

    def claim_delivery_access(self, subscription: UUID, *, resume: bool) -> object:
        with self._delivery_lease_lock:
            if subscription in self._delivery_leases:
                raise RecordDeliveryRefusal(
                    RecordDeliveryRefusalCode.CHECKPOINT_IN_USE if resume
                    else RecordDeliveryRefusalCode.CHECKPOINT_ALREADY_EXISTS,
                )
            if len(self._delivery_leases) >= MAX_RECORD_DELIVERY_CHECKPOINTS:
                raise RecordDeliveryRefusal(RecordDeliveryRefusalCode.CHECKPOINT_CAPACITY_EXHAUSTED)
            lease = object()
            self._delivery_leases[subscription] = lease
            return lease

    def require_delivery_access(self, subscription: UUID, lease: object) -> None:
        with self._delivery_lease_lock:
            if self._delivery_leases.get(subscription) is not lease:
                raise RecordHistoryError("selected live delivery access retired")

    def release_delivery_access(self, subscription: UUID, lease: object) -> None:
        with self._delivery_lease_lock:
            if self._delivery_leases.get(subscription) is lease:
                del self._delivery_leases[subscription]

    def register_delivery_checkpoint(
        self, revision: int, commits: tuple[NeutralRecordCommit, ...], checkpoint: RecordDeliveryCheckpoint,
    ) -> None:
        """Reserve one immutable subscription identity within this owner file."""
        if checkpoint.receipt is not None or checkpoint.selection.initial_cursor.source != self.source:
            raise RecordHistoryError("exact baseline delivery checkpoint required")
        key = checkpoint.selection.subscription_id.bytes
        with self._db:
            self._db.execute("BEGIN IMMEDIATE")
            self._require_state(revision, commits)
            self._db.execute("CREATE TABLE IF NOT EXISTS delivery_checkpoints ("
                             "subscription BLOB PRIMARY KEY NOT NULL, body BLOB NOT NULL, digest TEXT NOT NULL)")
            ids = record_delivery_checkpoint_ids(self._db)
            if key in ids:
                raise RecordDeliveryRefusal(RecordDeliveryRefusalCode.CHECKPOINT_ALREADY_EXISTS)
            if len(ids) >= MAX_RECORD_DELIVERY_CHECKPOINTS:
                raise RecordDeliveryRefusal(RecordDeliveryRefusalCode.CHECKPOINT_CAPACITY_EXHAUSTED)
            body = record_delivery_checkpoint_bytes(checkpoint)
            self._db.execute("INSERT INTO delivery_checkpoints VALUES (?, ?, ?)", (key, body, raw_sha256(body)))
            self._require_delivery_checkpoint(checkpoint, self._require_state(revision, commits))

    def _require_delivery_checkpoint(
        self, checkpoint: RecordDeliveryCheckpoint, history: DurableNeutralRecordHistory,
    ) -> None:
        if read_record_delivery_checkpoint(self._db, checkpoint.selection, history).checkpoint != checkpoint:
            raise RecordHistoryError("selected durable delivery checkpoint diverged")

    def require_delivery_checkpoint(
        self, revision: int, commits: tuple[NeutralRecordCommit, ...], checkpoint: RecordDeliveryCheckpoint,
    ) -> None:
        with self._db:
            self._db.execute("BEGIN")
            history = self._require_state(revision, commits)
            self._require_delivery_checkpoint(checkpoint, history)

    def acknowledge_delivery_checkpoint(
        self, revision: int, commits: tuple[NeutralRecordCommit, ...], previous: RecordDeliveryCheckpoint,
        next_checkpoint: RecordDeliveryCheckpoint,
    ) -> None:
        if (next_checkpoint.selection != previous.selection or next_checkpoint.receipt is None
                or next_checkpoint.receipt.after != previous.acknowledged_cursor):
            raise RecordHistoryError("noncontiguous delivery acknowledgment")
        key = previous.selection.subscription_id.bytes
        body = record_delivery_checkpoint_bytes(next_checkpoint)
        with self._db:
            self._db.execute("BEGIN IMMEDIATE")
            history = self._require_state(revision, commits)
            self._require_delivery_checkpoint(previous, history)
            self._db.execute("UPDATE delivery_checkpoints SET body=?, digest=? WHERE subscription=?",
                             (body, raw_sha256(body), key))
            self._require_delivery_checkpoint(next_checkpoint, self._require_state(revision, commits))
        # Only successful SQLite acknowledgment allows the selected live
        # subscription to advance. The actual record state is unchanged.

    def close(self) -> None:
        with self._delivery_lease_lock:
            self._delivery_leases.clear()
        self._db.close()
