"""Trusted local SQLite metadata retention for selected Consumer read attempts.

This is *not* an owner operation/result ledger or serializer of domain data.
The assembly independently chooses a file, exact journal/route identity and
bounded capacity. Only Host read-attempt transitions are recorded. Recovery
never invokes, resumes or constructs an owner and never returns read values.
"""
from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
import sqlite3
from typing import Iterator
from uuid import UUID

from echelon_forge_sdk.contracts.consumer_host import (
    ConsumerRefusal, ConsumerRefusalReason, ConsumerServiceSelection, local_refusal_for_legacy_profile,
)
from echelon_forge_sdk.contracts.consumer_operations import (
    LocalReadAttemptMetadata, LocalReadAttemptRecoveryAccess, LocalReadAttemptRef,
    LocalReadAttemptState, LocalReadAttemptStatus,
)
from echelon_forge_sdk.contracts.consumer_read_journal_files import (
    connect_read_journal, open_validated_read_journal, read_journal_header,
    read_journal_unavailable, recover_read_journal_metadata, require_read_journal_scope,
    require_read_recovery_reference,
)


_STATES = LocalReadAttemptState
_TRANSITIONS = {
    _STATES.PREPARED: frozenset((_STATES.INVOKING, _STATES.CANCELLED_BEFORE_READ)),
    _STATES.INVOKING: frozenset((_STATES.READ_RETURNED, _STATES.READ_REFUSED, _STATES.INDETERMINATE)),
}


class LocalReadAttemptJournal:
    """Single trusted local history namespace; consumer receives only recovery view.

    SQLite transaction commit precedes actual callback entry, and terminal
    metadata is committed before a tracked read returns. No automatic history
    eviction, journal/owner reopening, cross-session execution or byte/value
    persistence. The caller serializes the journal and all owner operations.
    """

    @classmethod
    def create(
        cls, path: Path, *, journal_id: UUID, selection: ConsumerServiceSelection, capacity: int,
    ) -> LocalReadAttemptJournal:
        identity = read_journal_header(journal_id, selection, capacity)
        path = Path(path).absolute()
        # Exclusive creation is intentional. A failed initialization leaves
        # the file for trusted assembly diagnosis, never resets old history.
        with path.open("xb"):
            pass
        db = connect_read_journal(path)
        try:
            with db:
                db.execute("BEGIN IMMEDIATE")
                db.execute("CREATE TABLE identity (version INTEGER, journal_id TEXT, family TEXT, contract_ref TEXT, contract_version TEXT, capacity INTEGER)")
                db.execute("INSERT INTO identity VALUES (?, ?, ?, ?, ?, ?)", identity)
                db.execute("CREATE TABLE attempts (scope TEXT NOT NULL, key TEXT NOT NULL, correlation TEXT NOT NULL, state TEXT NOT NULL, refusal TEXT, PRIMARY KEY (scope, key))")
            return cls(db, journal_id, selection, capacity)
        except BaseException:
            db.close()
            raise

    @classmethod
    def open(
        cls, path: Path, *, journal_id: UUID, selection: ConsumerServiceSelection, capacity: int,
    ) -> LocalReadAttemptJournal:
        db = open_validated_read_journal(path, journal_id=journal_id, selection=selection, capacity=capacity)
        return cls(db, journal_id, selection, capacity)

    def __init__(
        self, db: sqlite3.Connection, journal_id: UUID, selection: ConsumerServiceSelection, capacity: int,
    ) -> None:
        # Internal connection handoff; trusted callers use create/open.
        self._db: sqlite3.Connection | None = db
        self._faulted = False
        self._journal_id = journal_id
        self._selection = selection
        self._capacity = capacity

    @property
    def journal_id(self) -> UUID:
        return self._journal_id

    @property
    def selection(self) -> ConsumerServiceSelection:
        return self._selection

    @property
    def closed(self) -> bool:
        return self._db is None

    def _require_db(self) -> sqlite3.Connection:
        if self._db is None or self._faulted:
            raise read_journal_unavailable()
        return self._db

    @contextmanager
    def _write(self) -> Iterator[sqlite3.Connection]:
        db = self._require_db()
        try:
            with db:
                db.execute("BEGIN IMMEDIATE")
                yield db
            # Exiting context successfully commits. No owner callback before
            # this point; ambiguous persistence failures poison all tracking.
        except ConsumerRefusal as error:
            if error.reason is not ConsumerRefusalReason.READ_ATTEMPT_CAPACITY_REACHED:
                self._faulted = True
            raise
        except BaseException as error:
            self._faulted = True
            if isinstance(error, sqlite3.Error):
                raise read_journal_unavailable() from error
            raise

    def _require_scope(self, reference: LocalReadAttemptRef) -> None:
        require_read_journal_scope(reference, journal_id=self.journal_id, selection=self.selection)

    def _reserve(self, prepared: LocalReadAttemptStatus) -> None:
        self._require_scope(prepared.reference)
        if prepared.state is not _STATES.PREPARED:
            raise RuntimeError("only a prepared read can reserve journal history")
        # The existing non-persisted contract permits arbitrary Python text;
        # SQLite is UTF-8. Validate before writing and never normalize labels.
        try:
            prepared.reference.idempotency_key.encode("utf-8")
            prepared.correlation.encode("utf-8")
        except UnicodeEncodeError as error:
            raise ValueError("journal attempt labels require valid UTF-8") from error
        with self._write() as db:
            if db.execute("SELECT COUNT(*) FROM attempts").fetchone()[0] >= self._capacity:
                raise ConsumerRefusal(ConsumerRefusalReason.READ_ATTEMPT_CAPACITY_REACHED)
            db.execute("INSERT INTO attempts VALUES (?, ?, ?, ?, NULL)", (
                prepared.reference.session_scope.hex, prepared.reference.idempotency_key,
                prepared.correlation, prepared.state.value,
            ))

    def _advance(self, previous: LocalReadAttemptStatus, current: LocalReadAttemptStatus) -> None:
        self._require_scope(previous.reference)
        if (
            previous.reference != current.reference or previous.correlation != current.correlation
            or current.state not in _TRANSITIONS.get(previous.state, ())
        ):
            raise RuntimeError("invalid local journal transition")
        # The v1 file retains compatible refusal vocabulary. In-memory
        # typed local status keeps its original reason.
        stored_refusal = (
            local_refusal_for_legacy_profile(current.refusal_reason).value
            if current.refusal_reason is not None else None
        )
        with self._write() as db:
            result = db.execute(
                "UPDATE attempts SET state=?, refusal=? WHERE scope=? AND key=? AND correlation=? AND state=?",
                (current.state.value, stored_refusal,
                 previous.reference.session_scope.hex, previous.reference.idempotency_key,
                 previous.correlation, previous.state.value),
            )
            if result.rowcount != 1:
                raise read_journal_unavailable()

    def recovery_access(self) -> LocalReadAttemptRecoveryAccess:
        """Explicitly delegate metadata-only access without handing out DB path or write methods."""
        self._require_db()
        return _RecoveryAccess(self)

    def _recover(self, reference: LocalReadAttemptRef) -> LocalReadAttemptMetadata:
        db = self._require_db()
        require_read_recovery_reference(reference, journal_id=self.journal_id, selection=self.selection)
        try:
            with db:
                db.execute("BEGIN")
                return recover_read_journal_metadata(
                    db, reference, journal_id=self.journal_id, selection=self.selection, capacity=self._capacity,
                )
        except (sqlite3.Error, ValueError, TypeError) as error:
            self._faulted = True
            raise read_journal_unavailable() from error
        except ConsumerRefusal:
            self._faulted = True
            raise

    def close(self) -> None:
        db, self._db = self._db, None
        if db is not None:
            db.close()


class _RecoveryAccess:
    def __init__(self, journal: LocalReadAttemptJournal) -> None:
        self._journal: LocalReadAttemptJournal | None = journal
        self._journal_id, self._selection = journal.journal_id, journal.selection

    @property
    def journal_id(self) -> UUID:
        return self._journal_id

    @property
    def selection(self) -> ConsumerServiceSelection:
        return self._selection

    @property
    def closed(self) -> bool:
        return self._journal is None or self._journal.closed

    def recover_read_metadata(self, reference: LocalReadAttemptRef) -> LocalReadAttemptMetadata:
        if self.closed:
            raise ConsumerRefusal(ConsumerRefusalReason.LOCAL_ACCESS_CLOSED)
        return self._journal._recover(reference)

    def close(self) -> None:
        self._journal = None
