"""Durable owner admission evidence is not live execution or read-attempt history."""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path
import subprocess
import sys
from uuid import UUID, uuid4

import pytest

from echelon_forge_sdk.contracts.consumer_completion import (
    PublishedRoomCompletion, RetainedRoomStepStatus, RoomStepNotExecuted, RoomStepRecordState, SelectedRuntimeStep,
)
from echelon_forge_sdk.contracts.consumer_durable_steps import (
    DurableRoomStepPhase, DurableRoomStepRecovery, DurableRoomStepRef, MAX_ROOM_STEP_RECORDS, RoomStepJournalSelection,
)
from echelon_forge_sdk.contracts.consumer_host import OperationAdmission, OperationProgress
from tests.architecture.runtime_contracts.test_consumer_completion_contract import _selected


def _ref():
    completion = _selected()
    journal = RoomStepJournalSelection(uuid4(), completion.entity_ref, 4)
    step = SelectedRuntimeStep(completion.entity_ref, completion.request_ref, 0)
    return DurableRoomStepRef(journal, step), completion


def test_durable_owner_contract_distinguishes_fact_of_intent_from_effects():
    ref, completion = _ref()
    admitted = DurableRoomStepRecovery(ref, DurableRoomStepPhase.ADMISSION_DURABLE, False)
    invoking = DurableRoomStepRecovery(ref, DurableRoomStepPhase.EXECUTION_INTENT_DURABLE, True)
    for value in (admitted, invoking):
        assert value.admission is OperationAdmission.ADMITTED
        assert value.progress is OperationProgress.STATUS_UNAVAILABLE
        assert value.request_ref == ref.selected.request_ref
        assert value.terminal_outcome is None and value.terminal_result_ref is None
    actual = RetainedRoomStepStatus(
        ref.selected, RoomStepRecordState.PUBLISHED, PublishedRoomCompletion(completion, 1), completion.result_ref,
    )
    terminal = DurableRoomStepRecovery(ref, DurableRoomStepPhase.TERMINAL_DURABLE, True, actual)
    assert terminal.progress is OperationProgress.TERMINAL
    assert terminal.terminal_result_ref == completion.result_ref
    assert terminal.terminal_outcome == actual.terminal_outcome
    unavailable = RetainedRoomStepStatus(
        ref.selected, RoomStepRecordState.OUTCOME_UNAVAILABLE, terminal_result_ref=completion.result_ref,
    )
    unknown_effect = DurableRoomStepRecovery(ref, DurableRoomStepPhase.TERMINAL_DURABLE, True, unavailable)
    assert unknown_effect.progress is OperationProgress.STATUS_UNAVAILABLE
    assert unknown_effect.terminal_result_ref == completion.result_ref and unknown_effect.terminal_outcome is None
    no_run = RetainedRoomStepStatus(
        ref.selected, RoomStepRecordState.NOT_EXECUTED, RoomStepNotExecuted(ref.selected), completion.result_ref,
    )
    assert DurableRoomStepRecovery(ref, DurableRoomStepPhase.TERMINAL_DURABLE, False, no_run).progress is OperationProgress.TERMINAL
    absent = DurableRoomStepRecovery(ref, DurableRoomStepPhase.NOT_RETAINED, None)
    assert absent.admission is OperationAdmission.UNKNOWN
    assert absent.request_ref is None and absent.progress is OperationProgress.STATUS_UNAVAILABLE
    for arguments in (
        (DurableRoomStepPhase.ADMISSION_DURABLE, True, None),
        (DurableRoomStepPhase.EXECUTION_INTENT_DURABLE, False, None),
        (DurableRoomStepPhase.EXECUTION_INTENT_DURABLE, True, actual),
        (DurableRoomStepPhase.TERMINAL_DURABLE, False, actual),
        (DurableRoomStepPhase.NOT_RETAINED, False, None),
    ):
        with pytest.raises(ValueError):
            DurableRoomStepRecovery(ref, *arguments)


def test_durable_journal_exact_selection_and_capacity():
    ref, completion = _ref()
    for capacity in (False, -1, 0, MAX_ROOM_STEP_RECORDS + 1):
        with pytest.raises(ValueError):
            replace(ref.journal, capacity=capacity)
    with pytest.raises(ValueError):
        replace(ref.journal, journal_id=UUID(int=0))
    with pytest.raises(TypeError):
        replace(ref.journal, source=completion.request_ref)
    with pytest.raises(ValueError):
        DurableRoomStepRef(replace(ref.journal, source=_selected(generation=3).entity_ref), ref.selected)


def test_recovery_reader_imports_only_sdk_and_stdlib():
    result = subprocess.run(
        [sys.executable, "-I", "-S", "-B", "-c", """
import sys
sys.path.insert(0, sys.argv[1])
from echelon_forge_sdk.contracts.consumer_durable_steps import ROOM_STEP_RECOVERY_SERVICE
from echelon_forge_sdk.contracts.consumer_durable_step_files import RoomStepRecoveryReader
assert ROOM_STEP_RECOVERY_SERVICE.family.value == 'session_lifecycle'
assert not any(name in sys.modules for name in ('ef_py','numpy','python.simulation'))
""", str(Path(__file__).resolve().parents[3])],
        capture_output=True, text=True, check=False,
    )
    assert result.returncode == 0, result.stderr
