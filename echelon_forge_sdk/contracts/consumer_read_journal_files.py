"""Exact v1 local read-attempt journal metadata codec and SDK-only recovery.

This is the existing Host read metadata format, not the Native operation
journal. Writer creation and transitions remain with the actual Host owner.
A reader cannot restore a read value, resume, query a live owner or establish
an admitted operation outcome.
"""
from __future__ import annotations

from pathlib import Path
import sqlite3
from uuid import UUID

from echelon_forge_sdk.contracts.consumer_host import (
    ConsumerRefusal, ConsumerRefusalReason, ConsumerServiceSelection,
)
from echelon_forge_sdk.contracts.consumer_operations import (
    LocalReadAttemptMetadata, LocalReadAttemptRef, LocalReadAttemptState, LocalReadAttemptStatus,
)
from echelon_forge_sdk.contracts.local_sqlite import LocalSQLiteJournalError, connect_existing_local_journal


__all__ = ("LocalReadAttemptRecoveryReader",)


_SCHEMA = 1
_STATES = LocalReadAttemptState
_ATTEMPT_FIELDS = "scope, key, correlation, state, refusal"
# Actual Host v1 writer's required table shape. table_xinfo includes hidden
# and generated columns, unlike table_info. It reports cid, name, declared
# type, notnull, default, PK order, hidden. Extra unrelated tables/triggers
# are not a schema format change.
_IDENTITY_COLUMNS = (
    (0, "version", "INTEGER", 0, None, 0, 0),
    (1, "journal_id", "TEXT", 0, None, 0, 0),
    (2, "family", "TEXT", 0, None, 0, 0),
    (3, "contract_ref", "TEXT", 0, None, 0, 0),
    (4, "contract_version", "TEXT", 0, None, 0, 0),
    (5, "capacity", "INTEGER", 0, None, 0, 0),
)
_ATTEMPT_COLUMNS = (
    (0, "scope", "TEXT", 1, None, 1, 0),
    (1, "key", "TEXT", 1, None, 2, 0),
    (2, "correlation", "TEXT", 1, None, 0, 0),
    (3, "state", "TEXT", 1, None, 0, 0),
    (4, "refusal", "TEXT", 0, None, 0, 0),
)


def read_journal_unavailable() -> ConsumerRefusal:
    # No consumer-supplied path or private DB diagnostic in the refusal.
    return ConsumerRefusal(ConsumerRefusalReason.READ_ATTEMPT_JOURNAL_UNAVAILABLE)


def read_journal_header(journal_id: UUID, selection: ConsumerServiceSelection, capacity: int) -> tuple:
    if type(journal_id) is not UUID or type(selection) is not ConsumerServiceSelection:
        raise TypeError("journal requires exact independent identity and route selection")
    if type(capacity) is not int or not 0 < capacity <= 2**63 - 1:
        raise ValueError("journal requires a positive SQLite-range attempt capacity")
    for value in (selection.contract_ref, selection.contract_version):
        value.encode("utf-8")
    return (_SCHEMA, journal_id.hex, selection.family.value, selection.contract_ref, selection.contract_version, capacity)


def connect_read_journal(path: Path) -> sqlite3.Connection:
    try:
        return connect_existing_local_journal(path, synchronous="FULL")
    except LocalSQLiteJournalError as error:
        raise read_journal_unavailable() from error


def require_read_journal_scope(
    reference: LocalReadAttemptRef, *, journal_id: UUID, selection: ConsumerServiceSelection,
) -> None:
    if (type(reference) is not LocalReadAttemptRef or reference.journal_id != journal_id
            or reference.selection != selection):
        raise ConsumerRefusal(ConsumerRefusalReason.READ_ATTEMPT_SCOPE_MISMATCH)


def require_read_recovery_reference(
    reference: LocalReadAttemptRef, *, journal_id: UUID, selection: ConsumerServiceSelection,
) -> None:
    require_read_journal_scope(reference, journal_id=journal_id, selection=selection)
    try:
        reference.idempotency_key.encode("utf-8")
    except UnicodeEncodeError as error:
        raise ValueError("journal attempt labels require valid UTF-8") from error


def _require_v1_schema(db: sqlite3.Connection) -> None:
    for name, columns in (("identity", _IDENTITY_COLUMNS), ("attempts", _ATTEMPT_COLUMNS)):
        # Reject a view or virtual table even if its projected rows/columns
        # happen to match. A real persistent ordinary table has a root page.
        tables = db.execute(
            "SELECT type, rootpage FROM main.sqlite_master WHERE name=? AND type IN ('table','view')", (name,),
        ).fetchall()
        if (len(tables) != 1 or tables[0][0] != "table"
                or type(tables[0][1]) is not int or tables[0][1] <= 0):
            raise read_journal_unavailable()
        # All SQL identifiers come from these fixed literals, not the file.
        pragma = "PRAGMA main.table_xinfo(identity)" if name == "identity" else "PRAGMA main.table_xinfo(attempts)"
        if db.execute(pragma).fetchall() != list(columns):
            raise read_journal_unavailable()


def _require_header(db: sqlite3.Connection, identity: tuple) -> None:
    _require_v1_schema(db)
    rows = db.execute("SELECT * FROM identity").fetchmany(2)
    if rows != [identity] or tuple(type(item) for item in rows[0]) != tuple(type(item) for item in identity):
        raise ConsumerRefusal(ConsumerRefusalReason.READ_ATTEMPT_SCOPE_MISMATCH)


def _decode_read_attempt(
    row: tuple, *, journal_id: UUID, selection: ConsumerServiceSelection,
) -> LocalReadAttemptStatus[None]:
    scope, key, correlation, state, refusal = row
    if type(scope) is not str or type(state) is not str or (refusal is not None and type(refusal) is not str):
        raise ValueError("wrong persisted local metadata shape")
    scope_id = UUID(hex=scope)
    if scope != scope_id.hex:
        raise ValueError("wrong persisted local scope spelling")
    reference = LocalReadAttemptRef(scope_id, selection, key, journal_id)
    status = LocalReadAttemptStatus(
        reference, _STATES(state), correlation,
        refusal_reason=ConsumerRefusalReason(refusal) if refusal is not None else None,
    )
    if status.state is _STATES.NOT_RETAINED:
        raise ValueError("unretained state cannot occupy a journal row")
    return status


def validate_read_journal(
    db: sqlite3.Connection, *, journal_id: UUID, selection: ConsumerServiceSelection, capacity: int,
) -> None:
    _require_header(db, read_journal_header(journal_id, selection, capacity))
    if db.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
        raise read_journal_unavailable()
    if db.execute("SELECT COUNT(*) FROM attempts").fetchone()[0] > capacity:
        raise read_journal_unavailable()
    for row in db.execute(f"SELECT {_ATTEMPT_FIELDS} FROM attempts"):
        _decode_read_attempt(row, journal_id=journal_id, selection=selection)


def open_validated_read_journal(
    path: Path, *, journal_id: UUID, selection: ConsumerServiceSelection, capacity: int,
) -> sqlite3.Connection:
    # Validate independent expectations before opening a caller-selected path.
    read_journal_header(journal_id, selection, capacity)
    try:
        db = connect_read_journal(path)
    except sqlite3.Error as error:
        raise read_journal_unavailable() from error
    try:
        with db:
            db.execute("BEGIN")
            validate_read_journal(db, journal_id=journal_id, selection=selection, capacity=capacity)
        return db
    except (sqlite3.Error, ValueError, TypeError) as error:
        db.close()
        raise read_journal_unavailable() from error
    except BaseException:
        db.close()
        raise


def recover_read_journal_metadata(
    db: sqlite3.Connection, reference: LocalReadAttemptRef, *,
    journal_id: UUID, selection: ConsumerServiceSelection, capacity: int,
) -> LocalReadAttemptMetadata:
    """One exact metadata query, with the existing v1 interruption transform."""
    require_read_recovery_reference(reference, journal_id=journal_id, selection=selection)
    _require_header(db, read_journal_header(journal_id, selection, capacity))
    rows = db.execute(
        f"SELECT {_ATTEMPT_FIELDS} FROM attempts WHERE scope=? AND key=? LIMIT 2",
        (reference.session_scope.hex, reference.idempotency_key),
    ).fetchall()
    if not rows:
        return LocalReadAttemptMetadata(reference, _STATES.NOT_RETAINED, None)
    if len(rows) != 1:
        raise ValueError("duplicate persisted local read attempt")
    observed = _decode_read_attempt(rows[0], journal_id=journal_id, selection=selection)
    if observed.reference != reference:
        raise ValueError("persisted local read attempt differs from exact selection")
    # The old live session cannot be reattached. INVOKING is only a marker:
    # it proves neither owner callback entry nor a terminal observation.
    state = _STATES.INDETERMINATE if observed.state is _STATES.INVOKING else observed.state
    return LocalReadAttemptMetadata(reference, state, observed.correlation, observed.refusal_reason)


class LocalReadAttemptRecoveryReader:
    """Independently selected SDK-only query of an existing Host journal.

    No writer, Host, runtime or owner binding is constructed. The connection
    permits SQLite's hot rollback recovery, then forbids logical writes.
    """

    def __init__(
        self, path: Path, *, journal_id: UUID, selection: ConsumerServiceSelection, capacity: int,
    ) -> None:
        db = open_validated_read_journal(path, journal_id=journal_id, selection=selection, capacity=capacity)
        try:
            db.execute("PRAGMA query_only=ON")
            if db.execute("PRAGMA query_only").fetchone() != (1,):
                raise read_journal_unavailable()
        except sqlite3.Error as error:
            db.close()
            raise read_journal_unavailable() from error
        except BaseException:
            db.close()
            raise
        self._db: sqlite3.Connection | None = db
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

    def recover_read_metadata(self, reference: LocalReadAttemptRef) -> LocalReadAttemptMetadata:
        db = self._db
        if db is None:
            raise ConsumerRefusal(ConsumerRefusalReason.LOCAL_ACCESS_CLOSED)
        require_read_recovery_reference(reference, journal_id=self.journal_id, selection=self.selection)
        try:
            # One coherent header+row observation, even if a selected live
            # writer commits later. Never enter its actual callback path.
            with db:
                db.execute("BEGIN")
                return recover_read_journal_metadata(
                    db, reference, journal_id=self.journal_id, selection=self.selection, capacity=self._capacity,
                )
        except (sqlite3.Error, ValueError, TypeError) as error:
            self.close()
            raise read_journal_unavailable() from error
        except ConsumerRefusal:
            self.close()
            raise

    def close(self) -> None:
        db, self._db = self._db, None
        if db is not None:
            db.close()
