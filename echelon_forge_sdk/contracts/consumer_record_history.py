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

from echelon_forge_sdk.composition.byte_facts import raw_sha256
from echelon_forge_sdk.contracts.consumer_record_journal import (
    NEUTRAL_RECORD_JOURNAL_CAPACITY, NeutralRecordCommit, NeutralRecordJournalPage,
    NeutralRecordJournalSnapshot, RecordCommitKind, RecordJournalCursor,
    RecordJournalSource,
    project_record_journal_page, record_commit_bytes, record_commit_size,
)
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

    def close(self) -> None:
        db, self._db = self._db, None
        if db is not None:
            db.close()
