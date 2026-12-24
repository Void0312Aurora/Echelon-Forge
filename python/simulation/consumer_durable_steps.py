"""Trusted selected Native owner orchestration with durable operation records.

The existing Native owner admits and executes the actual operation. SQLite
acknowledges admission before the caller receives its exact reference, then
acknowledges execution intent before the effect boundary is entered. The
actual terminal owner record must be committed before its slot is released.
A persistence failure quarantines this writer; nothing retries or resumes.
"""
from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
import sqlite3
from typing import Iterator

import ef_py

from echelon_forge_sdk.contracts.consumer_completion import ROOM_STEP_STATUS_SERVICE, RoomStepRecordState
from echelon_forge_sdk.contracts.consumer_durable_step_files import (
    connect_room_step_journal, journal_header, read_room_step_record, require_room_step_header, validate_room_step_journal,
)
from echelon_forge_sdk.contracts.consumer_durable_steps import (
    DurableRoomStepPhase, DurableRoomStepRecovery, DurableRoomStepRef,
    RoomStepJournalCapacityError, RoomStepJournalError, RoomStepJournalSelection,
)
from python.simulation.consumer_completion import RoomStepStatusService
from python.simulation.native_identity_projection import project_native_entity_ref


class DurableRoomStepOwner:
    """One dedicated trusted owner, one journal, one actual Native pending slot.

    Assembly serializes all operations over the Native facade and journal, and
    must not bypass this wrapper with direct admission/execution/release while
    a managed request exists. No newly constructed owner may adopt old history.
    """

    @classmethod
    def create(
        cls, path: Path, *, selection: RoomStepJournalSelection, runtime: ef_py.RuntimeFacade,
        source: ef_py.RuntimeEntityRef, episode: ef_py.RuntimeEpisodeRef,
    ) -> DurableRoomStepOwner:
        header = journal_header(selection)
        if (type(runtime) is not ef_py.RuntimeFacade or type(source) is not ef_py.RuntimeEntityRef
                or type(episode) is not ef_py.RuntimeEpisodeRef):
            raise TypeError("actual selected Native owner and source/episode required")
        data, digest = project_native_entity_ref(source)
        if data != selection.source.data or digest != selection.source.selection.pin.digest:
            raise RoomStepJournalError("exact independent Native source selection mismatch")
        if not runtime.runtime_episode_ref_is_current(episode) or not runtime.runtime_entity_ref_is_current(source):
            raise RoomStepJournalError("current selected Native room and episode required")
        local = ef_py.WorldEntityRef()
        local.world_index = source.world.world_slot
        local.entity_id = source.entity_id
        readout = runtime.read_room_temperature(local)
        if runtime.runtime_entity_ref(readout) != source or runtime.runtime_episode_ref(readout) != episode:
            raise RoomStepJournalError("exact selected Native source and episode required")

        path = Path(path).absolute()
        # Never silently truncate, overwrite or reopen an old owner history.
        try:
            with path.open("xb"):
                pass
        except OSError as error:
            raise RoomStepJournalError("exclusive room step journal creation unavailable") from error
        try:
            db = connect_room_step_journal(path)
            try:
                with db:
                    db.execute("BEGIN IMMEDIATE")
                    db.execute("CREATE TABLE identity (schema INTEGER NOT NULL, journal_id TEXT NOT NULL, "
                               "capacity INTEGER NOT NULL, source_bytes BLOB NOT NULL, source_digest TEXT NOT NULL)")
                    db.execute("INSERT INTO identity VALUES (?, ?, ?, ?, ?)", header)
                    db.execute(
                        "CREATE TABLE operations (request_digest TEXT PRIMARY KEY NOT NULL, request_bytes BLOB NOT NULL, "
                        "before_index TEXT NOT NULL, phase TEXT NOT NULL, intent INTEGER NOT NULL CHECK(intent IN (0, 1)), "
                        "owner_state TEXT, result_bytes BLOB, result_digest TEXT, publication_index TEXT)"
                    )
                validate_room_step_journal(db, selection)
            except BaseException:
                db.close()
                raise
        except sqlite3.Error as error:
            raise RoomStepJournalError("room step journal creation unavailable") from error
        return cls(db, selection, runtime, source, episode)

    def __init__(
        self, db: sqlite3.Connection, selection: RoomStepJournalSelection, runtime: ef_py.RuntimeFacade,
        source: ef_py.RuntimeEntityRef, episode: ef_py.RuntimeEpisodeRef,
    ) -> None:
        self._db: sqlite3.Connection | None = db
        self._selection = selection
        self._runtime = runtime
        self._source = source
        self._episode = episode
        self._request: ef_py.RuntimeRequestRef | None = None
        self._status: RoomStepStatusService | None = None
        self._reference: DurableRoomStepRef | None = None
        self._faulted = False

    @property
    def closed(self) -> bool:
        return self._db is None

    @property
    def faulted(self) -> bool:
        return self._faulted

    def _require_db(self) -> sqlite3.Connection:
        if self._db is None or self._faulted:
            raise RoomStepJournalError("room step journal writer unavailable")
        return self._db

    @contextmanager
    def _write(self) -> Iterator[sqlite3.Connection]:
        db = self._require_db()
        try:
            with db:
                db.execute("BEGIN IMMEDIATE")
                require_room_step_header(db, self._selection)
                yield db
            # Context exit is the acknowledged durable commit boundary.
        except RoomStepJournalCapacityError:
            raise
        except BaseException as error:
            self._faulted = True
            if isinstance(error, sqlite3.Error):
                raise RoomStepJournalError("durable room step transaction unavailable") from error
            raise

    def admit(self) -> DurableRoomStepRef:
        """Return owner-issued exact admission only after durable commit."""
        self._require_db()
        if self._request is not None:
            raise RoomStepJournalError("selected Native request already managed")
        with self._write() as db:
            if db.execute("SELECT COUNT(*) FROM operations").fetchone()[0] >= self._selection.capacity:
                raise RoomStepJournalCapacityError("room step journal capacity reached")
            # Native reserves the actual request but does not enter effects.
            self._request = self._runtime.admit_selected_room_step(self._episode, self._source)
            route = ROOM_STEP_STATUS_SERVICE
            self._status = RoomStepStatusService(
                self._runtime, self._source, self._request,
                contract_ref=route.contract_ref, contract_version=route.contract_version,
            )
            status = self._status.read()
            if status.state is not RoomStepRecordState.ADMITTED:
                raise RoomStepJournalError("actual pending owner admission required")
            reference = DurableRoomStepRef(self._selection, status.selected)
            self._reference = reference
            db.execute(
                "INSERT INTO operations VALUES (?, ?, ?, ?, ?, NULL, NULL, NULL, NULL)",
                (status.selected.request_ref.selection.pin.digest, status.selected.request_ref.data,
                 str(status.selected.before_publication_index), DurableRoomStepPhase.ADMISSION_DURABLE.value, 0),
            )
            if read_room_step_record(db, reference) != DurableRoomStepRecovery(
                reference, DurableRoomStepPhase.ADMISSION_DURABLE, False,
            ):
                raise RoomStepJournalError("durable admission record does not match actual owner")
        return reference

    def _require_active(self, reference: DurableRoomStepRef) -> None:
        self._require_db()
        if (type(reference) is not DurableRoomStepRef or reference != self._reference
                or self._request is None or self._status is None):
            raise RoomStepJournalError("exact locally managed admitted room step required")

    def _persist_intent(self, reference: DurableRoomStepRef) -> None:
        with self._write() as db:
            if read_room_step_record(db, reference) != DurableRoomStepRecovery(
                reference, DurableRoomStepPhase.ADMISSION_DURABLE, False,
            ):
                raise RoomStepJournalError("unexecuted durable admission required")
            updated = db.execute(
                "UPDATE operations SET phase=?, intent=1 WHERE request_digest=? AND phase=? AND intent=0",
                (DurableRoomStepPhase.EXECUTION_INTENT_DURABLE.value,
                 reference.selected.request_ref.selection.pin.digest, DurableRoomStepPhase.ADMISSION_DURABLE.value),
            )
            if updated.rowcount != 1 or read_room_step_record(db, reference) != DurableRoomStepRecovery(
                reference, DurableRoomStepPhase.EXECUTION_INTENT_DURABLE, True,
            ):
                raise RoomStepJournalError("durable execution intent differs from exact admission")

    def _persist_terminal(self, reference: DurableRoomStepRef, *, intent: bool) -> DurableRoomStepRecovery:
        # This is an actual read of the retained Native owner result; there is
        # no synthetic result from a Python exception or a client timeout.
        if self._status is None:
            raise RoomStepJournalError("actual retained Native step status unavailable")
        status = self._status.read()
        receipt = DurableRoomStepRecovery(reference, DurableRoomStepPhase.TERMINAL_DURABLE, intent, status)
        result = status.terminal_result_ref
        if result is None:
            raise RoomStepJournalError("actual retained Native terminal identity unavailable")
        publication = (
            str(status.terminal_outcome.publication_index) if status.state is RoomStepRecordState.PUBLISHED else None
        )
        previous = (
            DurableRoomStepPhase.EXECUTION_INTENT_DURABLE if intent else DurableRoomStepPhase.ADMISSION_DURABLE
        )
        with self._write() as db:
            if read_room_step_record(db, reference) != DurableRoomStepRecovery(reference, previous, intent):
                raise RoomStepJournalError("exact prior durable phase required")
            updated = db.execute(
                "UPDATE operations SET phase=?, owner_state=?, result_bytes=?, result_digest=?, publication_index=? "
                "WHERE request_digest=? AND phase=? AND intent=?",
                (DurableRoomStepPhase.TERMINAL_DURABLE.value, status.state.value,
                 result.data, result.selection.pin.digest, publication,
                 reference.selected.request_ref.selection.pin.digest, previous.value, int(intent)),
            )
            if updated.rowcount != 1 or read_room_step_record(db, reference) != receipt:
                raise RoomStepJournalError("durable terminal differs from actual owner status")
        return receipt

    def _settle(self, reference: DurableRoomStepRef, *, intent: bool) -> DurableRoomStepRecovery:
        try:
            receipt = self._persist_terminal(reference, intent=intent)
            # Only an acknowledged durable terminal may release the Native
            # slot. Even an ambiguous commit failure retains it and faults us.
            if self._request is None or self._status is None:
                raise RoomStepJournalError("actual Native admission slot unavailable")
            self._runtime.release_selected_room_step_status(self._request)
            self._status.close()
            self._status = None
            self._request = None
            self._reference = None
            return receipt
        except BaseException:
            self._faulted = True
            raise

    def execute(self, reference: DurableRoomStepRef) -> DurableRoomStepRecovery:
        """One exact owner execution, only after durable intent; never retry."""
        self._require_active(reference)
        self._persist_intent(reference)
        try:
            self._runtime.execute_admitted_room_step(self._request)
        except BaseException as failure:
            # A real Native failure normally has an actual retained terminal
            # result identity with effects unavailable. Preserve the exception.
            try:
                self._settle(reference, intent=True)
            except BaseException as persistence_failure:
                raise failure from persistence_failure
            raise
        return self._settle(reference, intent=True)

    def cancel_before_execution(self, reference: DurableRoomStepRef) -> DurableRoomStepRecovery:
        """Owner-only exact no-run outcome; never a general cancel protocol."""
        self._require_active(reference)
        # Validate the preceding durable phase before calling the actual
        # owner cancellation. Cancellation never enters execution effects.
        with self._write() as db:
            if read_room_step_record(db, reference) != DurableRoomStepRecovery(
                reference, DurableRoomStepPhase.ADMISSION_DURABLE, False,
            ):
                raise RoomStepJournalError("exact unexecuted durable admission required")
        try:
            self._runtime.cancel_admitted_room_step_before_execution(self._request)
        except BaseException as failure:
            try:
                self._settle(reference, intent=False)
            except BaseException as persistence_failure:
                raise failure from persistence_failure
            raise
        return self._settle(reference, intent=False)

    def close(self) -> None:
        # Never abandon/release a Native slot without acknowledged owner
        # terminal durability. Closing a faulted writer leaves it quarantined.
        if self._status is not None:
            self._status.close()
        db, self._db = self._db, None
        if db is not None:
            db.close()
