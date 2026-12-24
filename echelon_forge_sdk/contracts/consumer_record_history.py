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
    project_record_journal_page,
)
from echelon_forge_sdk.contracts.local_sqlite import LocalSQLiteJournalError, connect_existing_local_journal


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
        oldest = max(1, head.revision - NEUTRAL_RECORD_JOURNAL_CAPACITY + 1)
        if len(self.commits) != head.revision - oldest + 1:
            raise ValueError("durable record retention length mismatch")
        if any(type(c) is not NeutralRecordCommit or c.revision != oldest + i for i, c in enumerate(self.commits)):
            raise ValueError("durable record revisions are not contiguous")
        if self.snapshot.value != (self.commits[-1] if self.commits else None):
            raise ValueError("durable record head mismatch")

    def read_events(self, *, after: RecordJournalCursor, limit: int) -> NeutralRecordJournalPage:
        """Apply the same retained cursor semantics to this detached observation."""
        return project_record_journal_page(self.snapshot.cursor, self.commits, after=after, limit=limit)


def _canonical(value: object) -> bytes:
    # ASCII JSON preserves exact Python str, including escaped lone surrogates.
    return json.dumps(value, ensure_ascii=True, separators=(",", ":"), allow_nan=False).encode("ascii")


def history_source_bytes(source: RecordJournalSource) -> bytes:
    if type(source) is not RecordJournalSource:
        raise TypeError("exact independent record source required")
    return _canonical([
        1, source.selection.family.value, source.selection.contract_ref,
        source.selection.contract_version, source.generation.hex, source.agent_id,
        source.reset_index, source.descriptor_pin.profile, source.descriptor_pin.digest,
        source.artifact_pin.profile, source.artifact_pin.digest,
    ])


def history_commit_bytes(source_bytes: bytes, commit: NeutralRecordCommit) -> bytes:
    return _canonical([
        raw_sha256(source_bytes), commit.revision, commit.kind.value, commit.text,
        commit.world_identity.hex(), None if commit.copied_from is None else commit.copied_from.hex(),
    ])


def revision_bytes(revision: int) -> bytes:
    if type(revision) is not int or not 0 <= revision < (1 << 64):
        raise ValueError("invalid revision")
    return revision.to_bytes(8, "big")


def _read_revision(value: object) -> int:
    if type(value) is not bytes or len(value) != 8:
        raise ValueError("invalid stored revision")
    return int.from_bytes(value, "big")


def read_record_history(db: sqlite3.Connection, source: RecordJournalSource) -> DurableNeutralRecordHistory:
    source_bytes = history_source_bytes(source)
    rows = db.execute("SELECT source, digest FROM identity").fetchmany(2)
    if rows != [(source_bytes, raw_sha256(source_bytes))]:
        raise RecordHistoryError("durable record source mismatch")
    heads = db.execute("SELECT revision, retirement FROM head").fetchmany(2)
    if len(heads) != 1 or type(heads[0][1]) is not str:
        raise RecordHistoryError("durable record head unavailable")
    head = _read_revision(heads[0][0])
    retirement = RecordHistoryRetirement(heads[0][1])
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
    return DurableNeutralRecordHistory(snapshot, retirement, tuple(commits))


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
