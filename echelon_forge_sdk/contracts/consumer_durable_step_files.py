"""Shared exact v1 local SQLite room-step artifact format and recovery reader.

The file is a trusted assembly-selected local history, not a cryptographic
authority store. Only the owner writer may create transitions. Recovery uses
SQLite's own rollback-journal recovery, never reconstructs a Native owner,
mutates a logical record, retries execution or searches a path.
"""
from __future__ import annotations

from pathlib import Path
import sqlite3

from echelon_forge_sdk.composition.declarations import ContentPin
from echelon_forge_sdk.contracts.consumer_completion import (
    PublishedRoomCompletion, RetainedRoomStepStatus, RoomStepNotExecuted, RoomStepRecordState,
    SelectedRuntimeCompletion,
)
from echelon_forge_sdk.contracts.consumer_durable_steps import (
    DurableRoomStepPhase, DurableRoomStepRecovery, DurableRoomStepRef, RoomStepJournalError,
    RoomStepJournalSelection,
)
from echelon_forge_sdk.contracts.runtime_identity_projection import (
    DIGEST_PROFILE, SCHEMA_VERSION, RuntimeIdentityArtifactSelection, read_verified_runtime_identity,
)


SCHEMA_VERSION_NUMBER = 1
ROW_FIELDS = "request_bytes, before_index, phase, intent, owner_state, result_bytes, result_digest, publication_index"


def journal_header(selection: RoomStepJournalSelection) -> tuple:
    if type(selection) is not RoomStepJournalSelection:
        raise TypeError("exact independent room step journal selection required")
    return (
        SCHEMA_VERSION_NUMBER, selection.journal_id.hex, selection.capacity,
        selection.source.data, selection.source.selection.pin.digest,
    )


def connect_room_step_journal(path: Path) -> sqlite3.Connection:
    # Existing file only. rw is needed for SQLite hot-journal rollback after
    # interrupted owner writes. The recovery reader then uses query_only.
    db = sqlite3.connect(Path(path).resolve().as_uri() + "?mode=rw", uri=True, timeout=0)
    try:
        if db.execute("PRAGMA journal_mode").fetchone() != ("delete",):
            raise RoomStepJournalError("unsupported journal storage mode")
        db.execute("PRAGMA synchronous=EXTRA")
        if db.execute("PRAGMA synchronous").fetchone() != (3,):
            raise RoomStepJournalError("durable SQLite sync mode unavailable")
        db.execute("PRAGMA trusted_schema=OFF")
        return db
    except BaseException:
        db.close()
        raise


def require_room_step_header(db: sqlite3.Connection, selection: RoomStepJournalSelection) -> None:
    expected = journal_header(selection)
    rows = db.execute("SELECT * FROM identity").fetchmany(2)
    if rows != [expected] or tuple(type(value) for value in rows[0]) != tuple(type(value) for value in expected):
        raise RoomStepJournalError("room step journal selection mismatch")


def validate_room_step_journal(db: sqlite3.Connection, selection: RoomStepJournalSelection) -> None:
    require_room_step_header(db, selection)
    if db.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
        raise RoomStepJournalError("room step journal integrity check failed")
    if db.execute("SELECT COUNT(*) FROM operations").fetchone()[0] > selection.capacity:
        raise RoomStepJournalError("room step journal capacity violated")


def _uint64_text(value: object) -> int:
    if type(value) is not str or not value.isascii() or not value.isdigit() or len(value) > 20:
        raise ValueError("invalid stored uint64 text")
    number = int(value)
    if str(number) != value or not 0 <= number < (1 << 64):
        raise ValueError("invalid stored canonical uint64 text")
    return number


def read_room_step_record(db: sqlite3.Connection, reference: DurableRoomStepRef) -> DurableRoomStepRecovery:
    if type(reference) is not DurableRoomStepRef:
        raise TypeError("exact durable room step reference required")
    rows = db.execute(
        f"SELECT {ROW_FIELDS} FROM operations WHERE request_digest=? LIMIT 2",
        (reference.selected.request_ref.selection.pin.digest,),
    ).fetchall()
    if not rows:
        return DurableRoomStepRecovery(reference, DurableRoomStepPhase.NOT_RETAINED, None)
    if len(rows) != 1:
        raise RoomStepJournalError("duplicate durable step records")
    request, before, phase, intent, owner_state, result, result_digest, publication = rows[0]
    if (type(request) is not bytes or request != reference.selected.request_ref.data
            or _uint64_text(before) != reference.selected.before_publication_index
            or type(phase) is not str or type(intent) is not int or intent not in (0, 1)):
        raise RoomStepJournalError("durable room step record differs from exact selection")
    phase = DurableRoomStepPhase(phase)
    if phase is DurableRoomStepPhase.NOT_RETAINED:
        raise RoomStepJournalError("unretained phase cannot occupy durable row")
    if phase is not DurableRoomStepPhase.TERMINAL_DURABLE:
        if any(value is not None for value in (owner_state, result, result_digest, publication)):
            raise RoomStepJournalError("nonterminal row contains terminal owner fields")
        return DurableRoomStepRecovery(reference, phase, bool(intent))
    if type(owner_state) is not str or type(result_digest) is not str:
        raise RoomStepJournalError("durable terminal row lacks exact owner fields")
    state = RoomStepRecordState(owner_state)
    result_ref = read_verified_runtime_identity(
        result, selection=RuntimeIdentityArtifactSelection(
            "runtime_result_ref", SCHEMA_VERSION, ContentPin(DIGEST_PROFILE, result_digest),
        ),
    )
    selected = reference.selected
    outcome = None
    if state is RoomStepRecordState.PUBLISHED:
        outcome = PublishedRoomCompletion(
            SelectedRuntimeCompletion(selected.entity_ref, selected.request_ref, result_ref),
            _uint64_text(publication),
        )
    elif publication is not None:
        raise RoomStepJournalError("unpublished terminal row contains publication")
    elif state is RoomStepRecordState.NOT_EXECUTED:
        outcome = RoomStepNotExecuted(selected)
    status = RetainedRoomStepStatus(selected, state, outcome, result_ref)
    return DurableRoomStepRecovery(reference, phase, bool(intent), status)


class RoomStepRecoveryReader:
    """SDK-only exact recovery query against a trusted selected existing file."""

    def __init__(self, path: Path, *, selection: RoomStepJournalSelection) -> None:
        journal_header(selection)  # refuse invalid independent selection before opening the file
        self._selection = selection
        self._db: sqlite3.Connection | None = None
        try:
            db = connect_room_step_journal(path)
            try:
                validate_room_step_journal(db, selection)
                db.execute("PRAGMA query_only=ON")
            except BaseException:
                db.close()
                raise
            self._db = db
        except (sqlite3.Error, ValueError, TypeError) as error:
            raise RoomStepJournalError("room step journal unavailable") from error

    @property
    def closed(self) -> bool:
        return self._db is None

    def recover(self, reference: DurableRoomStepRef) -> DurableRoomStepRecovery:
        if self._db is None:
            raise RoomStepJournalError("room step recovery access closed")
        if type(reference) is not DurableRoomStepRef or reference.journal != self._selection:
            raise RoomStepJournalError("exact room step journal reference required")
        try:
            # A trusted file may be read across writer commits. The explicit
            # transaction gives one coherent header/record observation.
            with self._db:
                self._db.execute("BEGIN")
                require_room_step_header(self._db, self._selection)
                return read_room_step_record(self._db, reference)
        except (sqlite3.Error, ValueError, TypeError) as error:
            self.close()
            raise RoomStepJournalError("room step recovery unavailable") from error
        except RoomStepJournalError:
            self.close()
            raise

    def close(self) -> None:
        db, self._db = self._db, None
        if db is not None:
            db.close()
