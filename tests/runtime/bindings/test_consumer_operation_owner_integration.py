"""Independent durable and time-control assemblies arbitrate one Native slot."""
from __future__ import annotations

import sqlite3
from uuid import uuid4

import pytest

from python.runtime_bootstrap import ensure_repo_imports

ensure_repo_imports()

from echelon_forge_sdk.composition.declarations import ContentPin  # noqa: E402
from echelon_forge_sdk.contracts.consumer_completion import RoomStepRecordState  # noqa: E402
from echelon_forge_sdk.contracts.consumer_durable_step_files import RoomStepRecoveryReader  # noqa: E402
from echelon_forge_sdk.contracts.consumer_durable_steps import (  # noqa: E402
    DurableRoomStepPhase, RoomStepJournalError, RoomStepJournalSelection,
)
from echelon_forge_sdk.contracts.consumer_time import ROOM_STEP_CONTROL_SERVICE, ROOM_TIME_FACTS_SERVICE  # noqa: E402
from echelon_forge_sdk.contracts.runtime_identity_projection import (  # noqa: E402
    DIGEST_PROFILE, SCHEMA_VERSION, RuntimeIdentityArtifactSelection, read_verified_runtime_identity,
)
from python.simulation.consumer_durable_steps import DurableRoomStepOwner  # noqa: E402
from python.simulation.consumer_time import RoomTimeFactsService, acquire_room_fixed_step_control  # noqa: E402
from python.simulation.native_identity_projection import project_native_entity_ref  # noqa: E402
from python.simulation.room_temperature_observation import RoomTemperatureObservationOwner  # noqa: E402
from tests.runtime.bindings.consumer_neutral_owner_fixtures import _worlds  # noqa: E402


def test_existing_time_grant_refuses_durable_admission_without_new_effect_or_slot(tmp_path):
    runtime, _, (local,) = _worlds()
    initial = runtime.read_room_temperature(local)
    source = runtime.runtime_entity_ref(initial)
    episode = runtime.runtime_episode_ref(initial)
    observation_owner = RoomTemperatureObservationOwner(runtime, source)
    data, digest = project_native_entity_ref(source)
    identity = read_verified_runtime_identity(
        data, selection=RuntimeIdentityArtifactSelection(
            "runtime_entity_ref", SCHEMA_VERSION, ContentPin(DIGEST_PROFILE, digest),
        ),
    )

    old_path = tmp_path / "conflicted.sqlite"
    old_journal = RoomStepJournalSelection(uuid4(), identity, 2)
    conflicted = DurableRoomStepOwner.create(
        old_path, selection=old_journal, runtime=runtime, source=source, episode=episode,
    )
    reader = RoomTimeFactsService(
        observation_owner, contract_ref=ROOM_TIME_FACTS_SERVICE.contract_ref,
        contract_version=ROOM_TIME_FACTS_SERVICE.contract_version,
    )
    replacement = None
    control = None
    try:
        before = reader.read()
        control = acquire_room_fixed_step_control(
            observation_owner, episode, expected=before, contract_ref=ROOM_STEP_CONTROL_SERVICE.contract_ref,
            contract_version=ROOM_STEP_CONTROL_SERVICE.contract_version,
        )
        pending = control.read_status()
        assert pending.state is RoomStepRecordState.ADMITTED
        # Reverse of the installed durable-first adoption: the actual time
        # controller already owns the only permitted Native admission slot.
        with pytest.raises(ValueError, match="slot occupied"):
            conflicted.admit()
        assert conflicted.faulted
        with sqlite3.connect(old_path) as db:
            assert db.execute("SELECT COUNT(*) FROM operations").fetchone() == (0,)
        assert reader.read() == before
        assert runtime.read_room_temperature(local).publication_index == initial.publication_index
        assert control.read_status() == pending

        # Releasing the exact original grant produces its own no-run terminal
        # identity, without a World advance or adopting any durable request.
        released = control.release()
        assert control.closed
        assert released.selected == pending.selected
        assert released.state is RoomStepRecordState.NOT_EXECUTED
        assert released.terminal_result_ref is not None
        assert reader.read() == before
        with pytest.raises(RoomStepJournalError, match="writer unavailable"):
            conflicted.admit()
        conflicted.close()

        # A separately assembled new journal/owner can now acquire a new
        # actual Native request. This is not retrying the faulted old writer.
        new_path = tmp_path / "independent.sqlite"
        journal = RoomStepJournalSelection(uuid4(), identity, 2)
        replacement = DurableRoomStepOwner.create(
            new_path, selection=journal, runtime=runtime, source=source, episode=episode,
        )
        reference = replacement.admit()
        assert reference.journal != old_journal
        assert reference.selected.request_ref != pending.selected.request_ref
        assert (reference.selected.request_ref.value["request_sequence"]
                > pending.selected.request_ref.value["request_sequence"])
        assert reader.read() == before
        recovery = RoomStepRecoveryReader(new_path, selection=journal)
        try:
            assert recovery.recover(reference).phase is DurableRoomStepPhase.ADMISSION_DURABLE
            published = replacement.execute(reference)
            assert published.phase is DurableRoomStepPhase.TERMINAL_DURABLE
            assert published.terminal_status.state is RoomStepRecordState.PUBLISHED
            assert recovery.recover(reference) == published
            assert reader.read().publication_cursor.publication_index == initial.publication_index + 1
        finally:
            recovery.close()
        with sqlite3.connect(old_path) as db:
            assert db.execute("SELECT COUNT(*) FROM operations").fetchone() == (0,)
    finally:
        if replacement is not None:
            replacement.close()
        if control is not None:
            control.close()
        reader.close()
        conflicted.close()
