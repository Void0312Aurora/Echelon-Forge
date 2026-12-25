"""Exact SDK-only recovery of an optional local neutral record commit history.

The selected file is trusted local owner evidence, not a live owner or authority.
Only the actual admitted record owner writes; reading never replays a commit.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
import json
from pathlib import Path
import sqlite3
from uuid import UUID

from echelon_forge_sdk.composition.byte_facts import raw_sha256
from echelon_forge_sdk.contracts.consumer_record_journal import (
    NEUTRAL_RECORD_BYTE_JOURNAL_SERVICE, NEUTRAL_RECORD_JOURNAL_CAPACITY, NeutralRecordCommit, NeutralRecordDelivery, NeutralRecordJournalPage,
    NeutralRecordJournalSnapshot, RecordCommitKind, RecordJournalCursor,
    RecordJournalSource, RecordDeliveryReceipt,
    project_record_journal_page, record_commit_bytes, record_commit_size, valid_record_byte_limit,
)
from echelon_forge_sdk.contracts.runtime_identity_projection import is_runtime_identity_sha256
from echelon_forge_sdk.contracts.local_sqlite import (
    LocalSQLiteJournalError, connect_existing_local_journal, local_journal_table_matches,
)


class RecordHistoryError(RuntimeError):
    """Selected durable history unavailable; no current owner fact is inferred."""


class RecordHistoryRetirement(str, Enum):
    UNKNOWN = "unknown"
    RESET = "reset"
    CLOSED = "closed"


@dataclass(frozen=True)
class DurableNeutralRecordHistory:
    """One coherent bounded history of durable owner commits, not live state.

    UNKNOWN retirement also covers process loss and unacknowledged owner
    publication. A committed history never proves a live attachment.
    """

    snapshot: NeutralRecordJournalSnapshot
    retirement: RecordHistoryRetirement
    commits: tuple[NeutralRecordCommit, ...]

    def __post_init__(self) -> None:
        if type(self.snapshot) is not NeutralRecordJournalSnapshot or type(self.retirement) is not RecordHistoryRetirement:
            raise TypeError("exact durable record history facts required")
        if type(self.commits) is not tuple:
            raise TypeError("immutable record commit history required")
        head = self.snapshot.cursor
        if any(type(c) is not NeutralRecordCommit for c in self.commits):
            raise TypeError("exact durable record commits required")
        count = len(self.commits)
        count_bound = min(head.revision, NEUTRAL_RECORD_JOURNAL_CAPACITY)
        if head.source.max_retained_bytes is None:
            valid_count = count == count_bound
        else:
            valid_count = ((count == 0 if head.revision == 0 else 0 < count <= count_bound)
                           and self.retained_body_bytes <= head.source.max_retained_bytes)
        if not valid_count:
            raise ValueError("durable record retention length mismatch")
        oldest = head.revision - count + 1
        if any(c.revision != oldest + i for i, c in enumerate(self.commits)):
            raise ValueError("durable record revisions are not contiguous")
        if self.snapshot.value != (self.commits[-1] if self.commits else None):
            raise ValueError("durable record head mismatch")

    @property
    def retained_body_bytes(self) -> int:
        return sum(record_commit_size(commit) for commit in self.commits)

    def read_events(
        self, *, after: RecordJournalCursor, limit: int, max_bytes: int | None = None,
    ) -> NeutralRecordJournalPage:
        """Apply the same retained cursor semantics to this detached observation."""
        return project_record_journal_page(
            self.snapshot.cursor, self.commits, after=after, limit=limit, max_bytes=max_bytes,
        )


def _canonical(value: object) -> bytes:
    # ASCII JSON preserves exact Python str, including escaped lone surrogates.
    return json.dumps(value, ensure_ascii=True, separators=(",", ":"), allow_nan=False).encode("ascii")


def history_source_bytes(source: RecordJournalSource) -> bytes:
    if type(source) is not RecordJournalSource:
        raise TypeError("exact independent record source required")
    fields = [
        1 if source.max_retained_bytes is None else 2, source.selection.family.value, source.selection.contract_ref,
        source.selection.contract_version, source.generation.hex, source.agent_id,
        source.reset_index, source.descriptor_pin.profile, source.descriptor_pin.digest,
        source.artifact_pin.profile, source.artifact_pin.digest,
    ]
    if source.max_retained_bytes is not None:
        fields.append(source.max_retained_bytes)
    return _canonical(fields)


def history_commit_bytes(source_bytes: bytes, commit: NeutralRecordCommit) -> bytes:
    return record_commit_bytes(raw_sha256(source_bytes), commit)


def revision_bytes(revision: int) -> bytes:
    if type(revision) is not int or not 0 <= revision < (1 << 64):
        raise ValueError("invalid revision")
    return revision.to_bytes(8, "big")


def _read_revision(value: object) -> int:
    if type(value) is not bytes or len(value) != 8:
        raise ValueError("invalid stored revision")
    return int.from_bytes(value, "big")


_IDENTITY_COLUMNS = (
    (0, "source", "BLOB", 1, None, 0, 0),
    (1, "digest", "TEXT", 1, None, 0, 0),
)
_HEAD_COLUMNS = (
    (0, "revision", "BLOB", 1, None, 0, 0),
    (1, "retirement", "TEXT", 1, None, 0, 0),
)
_BYTE_BOUNDED_HEAD_COLUMNS = (*_HEAD_COLUMNS,
    (2, "oldest", "BLOB", 1, None, 0, 0),
    (3, "retained_bytes", "INTEGER", 1, None, 0, 0),
)
_COMMIT_COLUMNS = (
    (0, "revision", "BLOB", 1, None, 1, 0),
    (1, "body", "BLOB", 1, None, 0, 0),
    (2, "digest", "TEXT", 1, None, 0, 0),
)


def _require_history_schema(db: sqlite3.Connection, *, byte_bounded: bool) -> None:
    for table, columns in (
        ("identity", _IDENTITY_COLUMNS),
        ("head", _BYTE_BOUNDED_HEAD_COLUMNS if byte_bounded else _HEAD_COLUMNS),
        ("commits", _COMMIT_COLUMNS),
    ):
        if not local_journal_table_matches(db, table=table, columns=columns):
            raise RecordHistoryError("durable record schema mismatch")


def read_record_history(db: sqlite3.Connection, source: RecordJournalSource) -> DurableNeutralRecordHistory:
    source_bytes = history_source_bytes(source)
    byte_bounded = source.max_retained_bytes is not None
    _require_history_schema(db, byte_bounded=byte_bounded)
    rows = db.execute("SELECT source, digest FROM identity").fetchmany(2)
    if rows != [(source_bytes, raw_sha256(source_bytes))]:
        raise RecordHistoryError("durable record source mismatch")
    heads = db.execute(
        "SELECT revision, retirement, oldest, retained_bytes FROM head" if byte_bounded
        else "SELECT revision, retirement FROM head",
    ).fetchmany(2)
    if len(heads) != 1 or type(heads[0][1]) is not str:
        raise RecordHistoryError("durable record head unavailable")
    head = _read_revision(heads[0][0])
    retirement = RecordHistoryRetirement(heads[0][1])
    if byte_bounded:
        oldest = _read_revision(heads[0][2])
        retained_bytes = heads[0][3]
        if (type(retained_bytes) is not int or not 0 <= retained_bytes <= source.max_retained_bytes
                or (head == 0 and (oldest != 0 or retained_bytes != 0))
                or (head > 0 and not max(1, head - NEUTRAL_RECORD_JOURNAL_CAPACITY + 1) <= oldest <= head)):
            raise RecordHistoryError("durable record retention watermark mismatch")
        # Check sizes before fetching bodies. No quota is inferred from a file's
        # row lengths or metadata; the selected source pins the permitted cap.
        lengths = db.execute("SELECT revision, typeof(body), length(body) FROM commits ORDER BY revision LIMIT ?",
                             (NEUTRAL_RECORD_JOURNAL_CAPACITY + 1,)).fetchall()
        count = head - oldest + 1 if head else 0
        if (len(lengths) != count
                or any(_read_revision(revision) != oldest + i or kind != "blob"
                       or type(size) is not int or not 0 < size <= source.max_retained_bytes
                       for i, (revision, kind, size) in enumerate(lengths))
                or sum(size for _, _, size in lengths) != retained_bytes):
            raise RecordHistoryError("durable record retention rows mismatch")
    rows = db.execute("SELECT revision, body, digest FROM commits ORDER BY revision LIMIT ?",
                      (NEUTRAL_RECORD_JOURNAL_CAPACITY + 1,)).fetchall()
    commits = []
    for revision, body, digest in rows:
        if type(body) is not bytes or type(digest) is not str or raw_sha256(body) != digest:
            raise RecordHistoryError("durable record commit pin mismatch")
        fields = json.loads(body.decode("ascii"))
        if type(fields) is not list or len(fields) != 6 or fields[0] != raw_sha256(source_bytes):
            raise RecordHistoryError("durable record commit source mismatch")
        if type(fields[4]) is not str or (fields[5] is not None and type(fields[5]) is not str):
            raise ValueError("invalid stored World identity")
        commit = NeutralRecordCommit(fields[1], RecordCommitKind(fields[2]), fields[3], bytes.fromhex(fields[4]),
                                     None if fields[5] is None else bytes.fromhex(fields[5]))
        if commit.revision != _read_revision(revision) or history_commit_bytes(source_bytes, commit) != body:
            raise RecordHistoryError("durable record commit revision or canonical bytes mismatch")
        commits.append(commit)
    snapshot = NeutralRecordJournalSnapshot(RecordJournalCursor(source, head), commits[-1] if commits else None)
    result = DurableNeutralRecordHistory(snapshot, retirement, tuple(commits))
    if byte_bounded and result.retained_body_bytes != retained_bytes:
        raise RecordHistoryError("durable record retained body bytes mismatch")
    return result


# A separate opt-in delivery profile reserves one fixed-size checkpoint for
# each admitted subscription over the existing v2 owner file. No row is
# evicted or repurposed for another subscription, and the old writer is never
# reopened. Explicit live v3 resume uses the same still-live owner/writer.
MAX_RECORD_DELIVERY_CHECKPOINTS = 64
MAX_RECORD_DELIVERY_CHECKPOINT_BYTES = 1024
_DELIVERY_COLUMNS = (
    (0, "subscription", "BLOB", 1, None, 1, 0),
    (1, "body", "BLOB", 1, None, 0, 0),
    (2, "digest", "TEXT", 1, None, 0, 0),
)


@dataclass(frozen=True)
class RecordDeliveryCheckpointSelection:
    """Independent exact subscription selection; never a live owner locator."""

    subscription_id: UUID
    initial_cursor: RecordJournalCursor
    limit: int
    max_bytes: int

    def __post_init__(self) -> None:
        if type(self.subscription_id) is not UUID or type(self.initial_cursor) is not RecordJournalCursor:
            raise TypeError("exact selected subscription and starting cursor required")
        if self.initial_cursor.source.selection != NEUTRAL_RECORD_BYTE_JOURNAL_SERVICE:
            raise ValueError("durable delivery requires byte-bounded history")
        if type(self.limit) is not int or not 0 < self.limit <= NEUTRAL_RECORD_JOURNAL_CAPACITY:
            raise ValueError("invalid delivery checkpoint count limit")
        if not valid_record_byte_limit(self.max_bytes):
            raise ValueError("invalid delivery checkpoint byte limit")


@dataclass(frozen=True)
class RecordDeliveryCheckpoint:
    """Detached latest acknowledged delivery, or independently selected baseline.

    Only a successful actual owner storage transaction makes such a value
    durable. This DTO has no authority and does not prove consumer processing.
    """

    selection: RecordDeliveryCheckpointSelection
    receipt: RecordDeliveryReceipt | None = None
    delivered_body_bytes: int = 0
    delivered_digest: str | None = None

    def __post_init__(self) -> None:
        if type(self.selection) is not RecordDeliveryCheckpointSelection or type(self.delivered_body_bytes) is not int:
            raise TypeError("exact delivery checkpoint facts required")
        if self.receipt is None:
            if self.delivered_body_bytes != 0 or self.delivered_digest is not None:
                raise ValueError("baseline is not an acknowledged delivery")
            return
        selected = self.selection
        if (type(self.receipt) is not RecordDeliveryReceipt
                or self.receipt.subscription_id != selected.subscription_id
                or self.receipt.after.source != selected.initial_cursor.source
                or self.receipt.after.revision < selected.initial_cursor.revision
                or self.receipt.through.revision - self.receipt.after.revision > selected.limit
                or not 0 < self.delivered_body_bytes <= min(selected.max_bytes, selected.initial_cursor.source.max_retained_bytes)
                or type(self.delivered_digest) is not str or not is_runtime_identity_sha256(self.delivered_digest)):
            raise ValueError("delivery checkpoint receipt and bounds mismatch")

    @property
    def acknowledged_cursor(self) -> RecordJournalCursor:
        return self.selection.initial_cursor if self.receipt is None else self.receipt.through

    def project_next(self, delivery: NeutralRecordDelivery) -> RecordDeliveryCheckpoint:
        """Project the exact pending delivery into a next checkpoint value.

        This is shared canonical encoding, not the actual acknowledgment.
        The live selected service independently checks exact pending receipt
        and currentness before the private owner writer accepts this value.
        """
        if (type(delivery) is not NeutralRecordDelivery or delivery.receipt is None
                or delivery.page.after != self.acknowledged_cursor):
            raise ValueError("delivery checkpoint must advance the exact acknowledged cursor")
        return RecordDeliveryCheckpoint(
            self.selection, delivery.receipt, delivery.page.retained_body_bytes,
            _delivery_body_digest(delivery.page.after.source, delivery.page.commits),
        )


@dataclass(frozen=True)
class RecoveredRecordDeliveryCheckpoint:
    """One detached transaction's acknowledgment and actual history head/retirement."""

    checkpoint: RecordDeliveryCheckpoint
    head: RecordJournalCursor
    retirement: RecordHistoryRetirement

    def __post_init__(self) -> None:
        if (type(self.checkpoint) is not RecordDeliveryCheckpoint
                or type(self.head) is not RecordJournalCursor
                or type(self.retirement) is not RecordHistoryRetirement):
            raise TypeError("exact durable acknowledgment observation required")
        if (self.checkpoint.acknowledged_cursor.source != self.head.source
                or self.checkpoint.acknowledged_cursor.revision > self.head.revision):
            raise ValueError("acknowledgment ahead of selected history")


def _delivery_body_digest(source: RecordJournalSource, commits: tuple[NeutralRecordCommit, ...]) -> str:
    # SHA-256 of the canonical ordered list of each exact source-bound body
    # digest, including lengths/count through JSON framing; no ambiguous concat.
    source_bytes = history_source_bytes(source)
    return raw_sha256(_canonical([raw_sha256(history_commit_bytes(source_bytes, commit)) for commit in commits]))


def record_delivery_checkpoint_bytes(checkpoint: RecordDeliveryCheckpoint) -> bytes:
    if type(checkpoint) is not RecordDeliveryCheckpoint:
        raise TypeError("exact record delivery checkpoint required")
    selected = checkpoint.selection
    receipt = checkpoint.receipt
    return _canonical([
        1, raw_sha256(history_source_bytes(selected.initial_cursor.source)), selected.subscription_id.hex,
        selected.initial_cursor.revision, selected.limit, selected.max_bytes,
        None if receipt is None else [receipt.delivery_id.hex, receipt.after.revision, receipt.through.revision,
                                     checkpoint.delivered_body_bytes, checkpoint.delivered_digest],
    ])


def require_record_delivery_checkpoint_table(db: sqlite3.Connection) -> None:
    if not local_journal_table_matches(db, table="delivery_checkpoints", columns=_DELIVERY_COLUMNS):
        raise RecordHistoryError("durable delivery checkpoint schema unavailable")


def record_delivery_checkpoint_ids(db: sqlite3.Connection) -> tuple[bytes, ...]:
    require_record_delivery_checkpoint_table(db)
    # Avoid extracting a malformed oversized key from a damaged file.
    rows = db.execute("SELECT CASE WHEN typeof(subscription)='blob' AND length(subscription)=16 "
                      "THEN subscription ELSE NULL END FROM delivery_checkpoints LIMIT ?",
                      (MAX_RECORD_DELIVERY_CHECKPOINTS + 1,)).fetchall()
    if len(rows) > MAX_RECORD_DELIVERY_CHECKPOINTS or any(type(row[0]) is not bytes or len(row[0]) != 16 for row in rows):
        raise RecordHistoryError("durable delivery checkpoint capacity or identity mismatch")
    return tuple(row[0] for row in rows)


def read_record_delivery_checkpoint(
    db: sqlite3.Connection, selection: RecordDeliveryCheckpointSelection, history: DurableNeutralRecordHistory,
) -> RecoveredRecordDeliveryCheckpoint:
    if type(selection) is not RecordDeliveryCheckpointSelection:
        raise TypeError("exact independent delivery checkpoint selection required")
    if selection.initial_cursor.source != history.snapshot.cursor.source:
        raise RecordHistoryError("durable delivery checkpoint source mismatch")
    ids = record_delivery_checkpoint_ids(db)
    key = selection.subscription_id.bytes
    if key not in ids:
        raise RecordHistoryError("durable delivery checkpoint not found")
    lengths = db.execute(
        "SELECT typeof(body), length(body), typeof(digest), length(digest) FROM delivery_checkpoints WHERE subscription=?", (key,),
    ).fetchall()
    if (len(lengths) != 1 or lengths[0][0] != "blob" or type(lengths[0][1]) is not int
            or not 0 < lengths[0][1] <= MAX_RECORD_DELIVERY_CHECKPOINT_BYTES or lengths[0][2:] != ("text", 64)):
        raise RecordHistoryError("durable delivery checkpoint body bounds mismatch")
    body, digest = db.execute("SELECT body, digest FROM delivery_checkpoints WHERE subscription=?", (key,)).fetchone()
    if type(body) is not bytes or type(digest) is not str or raw_sha256(body) != digest:
        raise RecordHistoryError("durable delivery checkpoint pin mismatch")
    fields = json.loads(body.decode("ascii"))
    baseline = RecordDeliveryCheckpoint(selection)
    expected = json.loads(record_delivery_checkpoint_bytes(baseline))
    if type(fields) is not list or len(fields) != len(expected) or fields[:-1] != expected[:-1]:
        raise RecordHistoryError("durable delivery checkpoint selection mismatch")
    raw_ack = fields[-1]
    if raw_ack is None:
        checkpoint = baseline
    elif type(raw_ack) is list and len(raw_ack) == 5 and type(raw_ack[0]) is str:
        source = selection.initial_cursor.source
        receipt = RecordDeliveryReceipt(selection.subscription_id, UUID(raw_ack[0]),
                                        RecordJournalCursor(source, raw_ack[1]), RecordJournalCursor(source, raw_ack[2]))
        checkpoint = RecordDeliveryCheckpoint(selection, receipt, raw_ack[3], raw_ack[4])
        # Recheck the actual page fingerprint whenever the whole range is
        # still retained. Eviction does not erase a historical acknowledged
        # cursor, nor make missing records recoverable from this checkpoint.
        if history.commits and history.commits[0].revision <= receipt.after.revision + 1:
            rows = tuple(row for row in history.commits if receipt.after.revision < row.revision <= receipt.through.revision)
            if (len(rows) != receipt.through.revision - receipt.after.revision
                    or sum(record_commit_size(row) for row in rows) != checkpoint.delivered_body_bytes
                    or _delivery_body_digest(source, rows) != checkpoint.delivered_digest):
                raise RecordHistoryError("durable delivery checkpoint retained page mismatch")
    else:
        raise RecordHistoryError("durable delivery checkpoint ack shape mismatch")
    if record_delivery_checkpoint_bytes(checkpoint) != body:
        raise RecordHistoryError("durable delivery checkpoint canonical bytes mismatch")
    return RecoveredRecordDeliveryCheckpoint(checkpoint, history.snapshot.cursor, history.retirement)


class NeutralRecordHistoryReader:
    """SDK-only read of an existing independently selected local history file."""

    def __init__(self, path: Path, *, source: RecordJournalSource) -> None:
        history_source_bytes(source)
        self._source = source
        self._db: sqlite3.Connection | None = None
        try:
            self._db = connect_existing_local_journal(path, synchronous="EXTRA")
            self._db.execute("PRAGMA query_only=ON")
            if self._db.execute("PRAGMA query_only").fetchone() != (1,):
                raise RecordHistoryError("durable record read-only query mode unavailable")
            if self._db.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
                raise RecordHistoryError("durable record integrity check failed")
            self.recover()
        except (sqlite3.Error, ValueError, TypeError, RecursionError, LocalSQLiteJournalError, RecordHistoryError) as error:
            self.close()
            raise RecordHistoryError("durable record history unavailable") from error

    @property
    def closed(self) -> bool:
        return self._db is None

    def recover(self) -> DurableNeutralRecordHistory:
        if self._db is None:
            raise RecordHistoryError("durable record history reader closed")
        try:
            with self._db:
                self._db.execute("BEGIN")
                return read_record_history(self._db, self._source)
        except (sqlite3.Error, ValueError, TypeError, RecursionError, RecordHistoryError) as error:
            self.close()
            raise RecordHistoryError("durable record history unavailable") from error

    def recover_delivery_checkpoint(
        self, selection: RecordDeliveryCheckpointSelection,
    ) -> RecoveredRecordDeliveryCheckpoint:
        """Read independently selected acknowledgment and owner history atomically."""
        if self._db is None:
            raise RecordHistoryError("durable record history reader closed")
        try:
            with self._db:
                self._db.execute("BEGIN")
                history = read_record_history(self._db, self._source)
                return read_record_delivery_checkpoint(self._db, selection, history)
        except (sqlite3.Error, ValueError, TypeError, RecursionError, RecordHistoryError) as error:
            self.close()
            raise RecordHistoryError("durable delivery checkpoint unavailable") from error

    def close(self) -> None:
        db, self._db = self._db, None
        if db is not None:
            db.close()
