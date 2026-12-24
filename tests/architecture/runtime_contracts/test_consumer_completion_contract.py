"""Selected completion status is detached stdlib data, never authority."""
from __future__ import annotations

import subprocess
import sys
from dataclasses import FrozenInstanceError, replace
from pathlib import Path

import pytest

from echelon_forge_sdk.composition.declarations import ContentPin
from echelon_forge_sdk.contracts.consumer_completion import (
    PublishedRoomCompletion, SelectedRoomCompletionStatus, SelectedRuntimeCompletion,
)
from echelon_forge_sdk.contracts.consumer_host import OperationAdmission, OperationProgress
from echelon_forge_sdk.contracts.runtime_identity_projection import (
    DIGEST_PROFILE, SCHEMA_VERSION, RuntimeIdentityArtifactSelection, project_runtime_identity,
    read_verified_runtime_identity,
)


def _identity(kind, value):
    data, digest = project_runtime_identity(kind, value)
    return read_verified_runtime_identity(
        data, selection=RuntimeIdentityArtifactSelection(kind, SCHEMA_VERSION, ContentPin(DIGEST_PROFILE, digest)),
    )


def _selected(sequence=8, generation=2):
    world = {
        "incarnation": {
            "host": {"host_id": {"high": 1, "low": 2}, "boot_id": {"high": 3, "low": 4}},
            "incarnation_epoch": 7,
        },
        "world_slot": 0, "world_generation": generation,
    }
    entity = {"world": world, "entity_id": 3, "entity_generation": 1}
    request = {
        "episode": {"world": world, "episode_id": {"high": 7, "low": 2}, "episode_generation": 2},
        "request_sequence": sequence,
    }
    return SelectedRuntimeCompletion(
        _identity("runtime_entity_ref", entity),
        _identity("runtime_request_ref", request),
        _identity("runtime_result_ref", {"request": request}),
    )


def test_completion_status_value_consistency_only():
    selected = _selected()
    completion = PublishedRoomCompletion(selected, 1)
    terminal = SelectedRoomCompletionStatus(selected, completion)
    assert terminal.admission is OperationAdmission.ADMITTED
    assert terminal.progress is OperationProgress.TERMINAL
    assert terminal.request_ref == selected.request_ref
    assert terminal.terminal_outcome == completion
    unavailable = SelectedRoomCompletionStatus(selected)
    assert unavailable.selected == selected
    assert unavailable.admission is OperationAdmission.UNKNOWN
    assert unavailable.progress is OperationProgress.STATUS_UNAVAILABLE
    assert unavailable.request_ref is None
    assert unavailable.terminal_outcome is None
    with pytest.raises(FrozenInstanceError):
        terminal.selected = _selected(sequence=9)
    with pytest.raises(ValueError, match="exact selection"):
        replace(terminal, terminal_outcome=PublishedRoomCompletion(_selected(sequence=9), 1))
    with pytest.raises(ValueError, match="linkage"):
        replace(selected, result_ref=_selected(sequence=9).result_ref)
    with pytest.raises(ValueError, match="linkage"):
        replace(selected, entity_ref=_selected(generation=3).entity_ref)
    with pytest.raises(TypeError):
        replace(selected, request_ref=selected.entity_ref)
    for index in (True, -1, 1 << 64, 3.5):
        with pytest.raises(ValueError):
            PublishedRoomCompletion(selected, index)


def test_completion_detached_value_revalidates_bytes_and_freezes_mapping():
    selected = _selected()
    with pytest.raises(ValueError):
        replace(selected, result_ref=replace(selected.result_ref, data=selected.result_ref.data + b"\n"))
    # Forging the decoded value cannot override the validated canonical bytes.
    detached = replace(selected.result_ref, value={"request": "fake"})
    repaired = replace(selected, result_ref=detached)
    assert repaired == selected
    with pytest.raises(TypeError):
        repaired.result_ref.value["request"]["request_sequence"] = 99


def test_completion_contract_import_isolated_stdlib():
    result = subprocess.run(
        [sys.executable, "-I", "-S", "-B", "-c", """
import sys
sys.path.insert(0, sys.argv[1])
from echelon_forge_sdk.contracts.consumer_completion import SelectedRoomCompletionStatus, ROOM_COMPLETION_STATUS_SERVICE
assert ROOM_COMPLETION_STATUS_SERVICE.family.value == 'session_lifecycle'
assert not any(x in sys.modules for x in ('ef_py', 'numpy', 'python.simulation'))
""", str(Path(__file__).resolve().parents[3])],
        capture_output=True, text=True, check=False,
    )
    assert result.returncode == 0, result.stderr


def test_retained_step_status_separates_pending_terminal_unknown_and_eviction():
    from echelon_forge_sdk.contracts.consumer_completion import (
        RetainedRoomStepStatus, RoomStepNotExecuted, RoomStepRecordState, SelectedRuntimeStep,
    )
    selected = _selected()
    step = SelectedRuntimeStep(selected.entity_ref, selected.request_ref, 0)
    pending = RetainedRoomStepStatus(step, RoomStepRecordState.ADMITTED)
    assert pending.admission is OperationAdmission.ADMITTED
    assert pending.progress is OperationProgress.PENDING
    assert pending.request_ref == step.request_ref
    published = RetainedRoomStepStatus(step, RoomStepRecordState.PUBLISHED, PublishedRoomCompletion(selected, 1), selected.result_ref)
    assert published.progress is OperationProgress.TERMINAL
    assert published.terminal_result_ref == selected.result_ref
    not_executed = RetainedRoomStepStatus(step, RoomStepRecordState.NOT_EXECUTED, RoomStepNotExecuted(step), selected.result_ref)
    assert not_executed.admission is OperationAdmission.ADMITTED
    assert not_executed.progress is OperationProgress.TERMINAL
    unavailable = RetainedRoomStepStatus(step, RoomStepRecordState.OUTCOME_UNAVAILABLE, terminal_result_ref=selected.result_ref)
    assert unavailable.admission is OperationAdmission.ADMITTED
    assert unavailable.progress is OperationProgress.STATUS_UNAVAILABLE
    assert unavailable.terminal_outcome is None and unavailable.request_ref == step.request_ref
    assert unavailable.terminal_result_ref == selected.result_ref
    evicted = RetainedRoomStepStatus(step, RoomStepRecordState.NOT_RETAINED)
    assert evicted.admission is OperationAdmission.UNKNOWN
    assert evicted.progress is OperationProgress.STATUS_UNAVAILABLE
    assert evicted.terminal_outcome is None and evicted.request_ref is None
    with pytest.raises(ValueError, match="pre-effect selection"):
        RetainedRoomStepStatus(step, RoomStepRecordState.PUBLISHED, PublishedRoomCompletion(selected, 2), selected.result_ref)
    with pytest.raises(ValueError, match="pre-effect selection"):
        RetainedRoomStepStatus(step, RoomStepRecordState.PUBLISHED, PublishedRoomCompletion(_selected(sequence=9), 1), selected.result_ref)
    with pytest.raises(ValueError, match="no authoritative"):
        RetainedRoomStepStatus(step, RoomStepRecordState.OUTCOME_UNAVAILABLE, PublishedRoomCompletion(selected, 1), selected.result_ref)
    with pytest.raises(TypeError):
        RetainedRoomStepStatus(step, RoomStepRecordState.OUTCOME_UNAVAILABLE)
    with pytest.raises(ValueError, match="terminal result identity"):
        RetainedRoomStepStatus(step, RoomStepRecordState.OUTCOME_UNAVAILABLE, terminal_result_ref=_selected(sequence=9).result_ref)
    with pytest.raises(ValueError, match="nonterminal or unretained"):
        RetainedRoomStepStatus(step, RoomStepRecordState.ADMITTED, terminal_result_ref=selected.result_ref)
    for index in (True, -1, 1 << 64, (1 << 64) - 1, 3.5):
        with pytest.raises(ValueError):
            SelectedRuntimeStep(selected.entity_ref, selected.request_ref, index)
