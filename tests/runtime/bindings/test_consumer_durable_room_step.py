"""Actual Native owner durability, loss and SDK-only exact recovery."""
from __future__ import annotations

from dataclasses import replace
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
from uuid import UUID, uuid4

import pytest

from python.runtime_bootstrap import ensure_repo_imports

ensure_repo_imports()
import ef_py  # noqa: E402

from echelon_forge_sdk.composition.declarations import ContentPin  # noqa: E402
from echelon_forge_sdk.contracts.consumer_durable_steps import (  # noqa: E402
    DurableRoomStepPhase, RoomStepJournalSelection, DurableRoomStepRef,
    RoomStepJournalCapacityError, RoomStepJournalError,
)
from echelon_forge_sdk.contracts.consumer_durable_step_files import RoomStepRecoveryReader  # noqa: E402
from echelon_forge_sdk.contracts.consumer_completion import SelectedRuntimeStep, RoomStepRecordState  # noqa: E402
from echelon_forge_sdk.contracts.consumer_host import OperationAdmission, OperationProgress  # noqa: E402
from echelon_forge_sdk.contracts.runtime_identity_projection import (  # noqa: E402
    DIGEST_PROFILE, SCHEMA_VERSION, RuntimeIdentityArtifactSelection, read_verified_runtime_identity,
)
from python.simulation.consumer_durable_steps import DurableRoomStepOwner  # noqa: E402
from python.simulation.native_identity_projection import project_native_entity_ref  # noqa: E402
from tests.runtime.bindings.test_consumer_admitted_room_step import _selected  # noqa: E402
from tests.runtime.bindings.test_reference_physics_facade_bindings import (  # noqa: E402
    PLAN_PATH, _ordinary_room_descriptor, _ordinary_room_setup, _request,
)

_ROOT = Path(__file__).resolve().parents[3]


def _identity(kind, projection):
    data, digest = projection
    return read_verified_runtime_identity(data, selection=RuntimeIdentityArtifactSelection(
        kind, SCHEMA_VERSION, ContentPin(DIGEST_PROFILE, digest),
    ))


def _owner(path, *, capacity=2, fixture=None):
    runtime, ref, source, episode, initial = fixture or _selected()
    selection = RoomStepJournalSelection(uuid4(), _identity("runtime_entity_ref", project_native_entity_ref(source)), capacity)
    owner = DurableRoomStepOwner.create(path, selection=selection, runtime=runtime, source=source, episode=episode)
    return owner, selection, runtime, ref, initial


def _reference_payload(reference):
    # Test-only transport of independently received expectations, NEVER from journal.
    def identity(artifact):
        return [artifact.data.decode("utf-8"), artifact.selection.pin.digest]
    return {
        "journal": reference.journal.journal_id.hex,
        "capacity": reference.journal.capacity,
        "source": identity(reference.selected.entity_ref),
        "request": identity(reference.selected.request_ref),
        "before": reference.selected.before_publication_index,
    }


def _reference_from_payload(payload):
    def identity(kind, item):
        return _identity(kind, (item[0].encode("utf-8"), item[1]))
    source = identity("runtime_entity_ref", payload["source"])
    selection = RoomStepJournalSelection(UUID(hex=payload["journal"]), source, payload["capacity"])
    step = SelectedRuntimeStep(source, identity("runtime_request_ref", payload["request"]), payload["before"])
    return DurableRoomStepRef(selection, step)


def _recover(path, reference):
    reader = RoomStepRecoveryReader(path, selection=reference.journal)
    try:
        return reader.recover(reference)
    finally:
        reader.close()


def _sdk_only_recover(tmp_path, path, reference):
    only = tmp_path / "sdk-only"
    shutil.copytree(_ROOT / "echelon_forge_sdk", only / "echelon_forge_sdk")
    probe = r"""
import importlib.util, json, sys
from pathlib import Path
from uuid import UUID
sys.path.insert(0, sys.argv[1])
assert importlib.util.find_spec('ef_py') is None
assert importlib.util.find_spec('python') is None
from echelon_forge_sdk.composition.declarations import ContentPin
from echelon_forge_sdk.contracts.consumer_completion import SelectedRuntimeStep
from echelon_forge_sdk.contracts.consumer_durable_steps import DurableRoomStepRef, RoomStepJournalSelection
from echelon_forge_sdk.contracts.consumer_durable_step_files import RoomStepRecoveryReader
from echelon_forge_sdk.contracts.runtime_identity_projection import (
    DIGEST_PROFILE, SCHEMA_VERSION, RuntimeIdentityArtifactSelection, read_verified_runtime_identity,
)
p = json.loads(sys.argv[3])
def artifact(kind, pair):
    return read_verified_runtime_identity(pair[0].encode(), selection=RuntimeIdentityArtifactSelection(
        kind, SCHEMA_VERSION, ContentPin(DIGEST_PROFILE, pair[1])))
source = artifact('runtime_entity_ref', p['source'])
sel = RoomStepJournalSelection(UUID(hex=p['journal']), source, p['capacity'])
ref = DurableRoomStepRef(sel, SelectedRuntimeStep(source, artifact('runtime_request_ref', p['request']), p['before']))
reader = RoomStepRecoveryReader(Path(sys.argv[2]), selection=sel)
try:
    result = reader.recover(ref)
    print(json.dumps({'phase':result.phase.value, 'admission':result.admission.value,
                      'progress':result.progress.value, 'intent':result.execution_intent_recorded,
                      'terminal':None if result.terminal_status is None else result.terminal_status.state.value,
                      'result':None if result.terminal_result_ref is None else result.terminal_result_ref.selection.pin.digest}))
finally:
    reader.close()
assert 'ef_py' not in sys.modules and 'python.simulation' not in sys.modules
"""
    output = subprocess.run(
        [sys.executable, "-I", "-S", "-B", "-c", probe, str(only), str(path), json.dumps(_reference_payload(reference))],
        capture_output=True, text=True, check=True, timeout=30,
    )
    return json.loads(output.stdout)


def test_durable_admission_intent_terminal_and_exact_release(tmp_path):
    path = tmp_path / "steps.sqlite"
    owner, selection, runtime, local, initial = _owner(path)
    reference = owner.admit()
    actual_request = owner._request  # inspect actual retained Native slot for qualification
    assert runtime.read_room_temperature(local).publication_index == initial.publication_index
    admission = _recover(path, reference)
    assert admission.phase is DurableRoomStepPhase.ADMISSION_DURABLE
    assert admission.admission is OperationAdmission.ADMITTED
    assert admission.progress is OperationProgress.STATUS_UNAVAILABLE
    assert admission.execution_intent_recorded is False and admission.terminal_result_ref is None
    published = owner.execute(reference)
    assert runtime.read_room_temperature(local).publication_index == initial.publication_index + 1
    assert runtime.selected_room_step_status(actual_request) is None
    assert published.phase is DurableRoomStepPhase.TERMINAL_DURABLE
    assert published.execution_intent_recorded is True and published.progress is OperationProgress.TERMINAL
    assert published.terminal_status.state is RoomStepRecordState.PUBLISHED
    assert published == _recover(path, reference)
    with pytest.raises(RoomStepJournalError):
        owner.execute(reference)
    cancelled_ref = owner.admit()
    assert cancelled_ref.selected.request_ref != reference.selected.request_ref
    cancelled = owner.cancel_before_execution(cancelled_ref)
    assert cancelled.terminal_status.state is RoomStepRecordState.NOT_EXECUTED
    assert cancelled.execution_intent_recorded is False
    assert runtime.read_room_temperature(local).publication_index == initial.publication_index + 1
    with pytest.raises(RoomStepJournalCapacityError):
        owner.admit()
    assert not owner.faulted
    owner.close()
    runtime.reset_batch()
    assert _recover(path, reference) == published
    assert _recover(path, cancelled_ref) == cancelled
    assert _sdk_only_recover(tmp_path, path, reference) == {
        "phase": "terminal_durable", "admission": "admitted", "progress": "terminal", "intent": True,
        "terminal": "published", "result": published.terminal_result_ref.selection.pin.digest,
    }
    with pytest.raises(RoomStepJournalError):
        RoomStepRecoveryReader(path, selection=replace(selection, journal_id=uuid4()))
    wrong = replace(reference, selected=replace(reference.selected, before_publication_index=7))
    with pytest.raises(RoomStepJournalError):
        _recover(path, wrong)


def test_real_sqlite_admission_failure_never_acknowledges_or_effects(tmp_path):
    path = tmp_path / "steps.sqlite"
    owner, _, runtime, local, initial = _owner(path)
    with sqlite3.connect(path) as db:
        db.execute("CREATE TRIGGER fail_admission BEFORE INSERT ON operations BEGIN SELECT RAISE(ABORT, 'fault'); END")
    with pytest.raises(RoomStepJournalError):
        owner.admit()
    assert owner.faulted and owner._request is not None
    assert runtime.selected_room_step_status(owner._request).state == ef_py.RuntimeSelectedRoomStepState.Admitted
    assert runtime.read_room_temperature(local).publication_index == initial.publication_index
    assert _recover(path, owner._reference).phase is DurableRoomStepPhase.NOT_RETAINED
    with pytest.raises(RoomStepJournalError):
        owner.execute(owner._reference)
    owner.close()


def test_real_sqlite_intent_lock_prevents_effect_and_no_retry(tmp_path):
    path = tmp_path / "steps.sqlite"
    owner, _, runtime, local, initial = _owner(path)
    reference = owner.admit()
    with sqlite3.connect(path) as blocker:
        blocker.execute("BEGIN EXCLUSIVE")
        with pytest.raises(RoomStepJournalError):
            owner.execute(reference)
    assert owner.faulted
    assert runtime.read_room_temperature(local).publication_index == initial.publication_index
    assert runtime.selected_room_step_status(owner._request).state == ef_py.RuntimeSelectedRoomStepState.Admitted
    assert _recover(path, reference).phase is DurableRoomStepPhase.ADMISSION_DURABLE
    with pytest.raises(RoomStepJournalError):
        owner.execute(reference)
    owner.close()


def test_real_sqlite_terminal_write_fault_retains_native_slot_and_unknown(tmp_path):
    path = tmp_path / "steps.sqlite"
    owner, _, runtime, local, initial = _owner(path)
    reference = owner.admit()
    actual_request = owner._request
    with sqlite3.connect(path) as db:
        db.execute("CREATE TRIGGER fail_terminal BEFORE UPDATE ON operations WHEN NEW.phase='terminal_durable' "
                   "BEGIN SELECT RAISE(ABORT, 'fault'); END")
    with pytest.raises(RoomStepJournalError):
        owner.execute(reference)
    assert owner.faulted
    assert runtime.read_room_temperature(local).publication_index == initial.publication_index + 1
    assert runtime.selected_room_step_status(actual_request).state == ef_py.RuntimeSelectedRoomStepState.Published
    unknown = _recover(path, reference)
    assert unknown.phase is DurableRoomStepPhase.EXECUTION_INTENT_DURABLE
    assert unknown.admission is OperationAdmission.ADMITTED and unknown.progress is OperationProgress.STATUS_UNAVAILABLE
    assert unknown.terminal_result_ref is None and unknown.terminal_status is None
    with pytest.raises(RoomStepJournalError):
        owner.execute(reference)
    owner.close()


def test_actual_native_failure_still_durably_retains_owner_terminal_identity(tmp_path):
    _, descriptor = _ordinary_room_descriptor()
    setup = _ordinary_room_setup(descriptor)
    bad = _request(0, 100.0)
    bad.side = ef_py.Side.Neutral
    setup.typed_platform_spawn_requests = [*setup.typed_platform_spawn_requests, bad]
    runtime = ef_py.RuntimeFacade(1, PLAN_PATH.read_text(encoding="utf-8"))
    room, failed = runtime.apply_world_setup(setup).typed_platform_spawn_results
    assert room.materialized and failed.materialized
    local = ef_py.WorldEntityRef()
    local.entity_id = room.entity_id
    initial = runtime.read_room_temperature(local)
    source, episode = runtime.runtime_entity_ref(initial), runtime.runtime_episode_ref(initial)
    path = tmp_path / "steps.sqlite"
    owner, _, _, _, _ = _owner(path, fixture=(runtime, local, source, episode, initial))
    reference = owner.admit()
    actual_request = owner._request
    with pytest.raises(RuntimeError, match="stability contract"):
        owner.execute(reference)
    assert not runtime.batch_failure_status().healthy
    assert runtime.selected_room_step_status(actual_request) is None  # only after durable terminal
    recovered = _recover(path, reference)
    assert recovered.phase is DurableRoomStepPhase.TERMINAL_DURABLE
    assert recovered.terminal_status.state is RoomStepRecordState.OUTCOME_UNAVAILABLE
    assert recovered.terminal_result_ref is not None and recovered.terminal_outcome is None
    assert recovered.progress is OperationProgress.STATUS_UNAVAILABLE
    owner.close()


@pytest.mark.parametrize("fault_point", ["before_terminal_transaction", "before_terminal_commit"])
def test_actual_process_loss_after_native_publication_before_durable_terminal(tmp_path, fault_point):
    path = tmp_path / "steps.sqlite"
    expected = tmp_path / "expected.json"
    # Real independent process, actual Native owner, hard exit (no Python
    # finalizers/rollback code), after observing Native publication succeeded.
    script = r"""
import json, os, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from tests.runtime.bindings.test_consumer_durable_room_step import _owner, _reference_payload
from python.simulation.consumer_durable_steps import DurableRoomStepOwner
from ef_py import RuntimeSelectedRoomStepState
owner, selection, runtime, local, initial = _owner(Path(sys.argv[2]))
reference = owner.admit()
Path(sys.argv[3]).write_text(json.dumps(_reference_payload(reference)))
def hard_loss():
    assert runtime.read_room_temperature(local).publication_index == initial.publication_index + 1
    assert runtime.selected_room_step_status(owner._request).state == RuntimeSelectedRoomStepState.Published
    print('ACTUAL NATIVE PUBLICATION BEFORE HARD LOSS', flush=True)
    os._exit(86)
if sys.argv[4] == 'before_terminal_transaction':
    def lost(self, ref, *, intent):
        assert intent is True
        hard_loss()
    DurableRoomStepOwner._persist_terminal = lost
else:
    # Actual SQLite UPDATE happened; exit on its COMMIT trace before the
    # commit executes. This leaves a rollback journal for real recovery.
    count = 0
    def trace(sql):
        global count
        if sql == 'COMMIT':
            count += 1
            if count == 2:
                assert Path(sys.argv[2] + '-journal').exists()
                hard_loss()
    owner._db.set_trace_callback(trace)
owner.execute(reference)
raise AssertionError('expected hard process loss')
"""
    result = subprocess.run(
        [sys.executable, "-I", "-B", "-c", script, str(_ROOT), str(path), str(expected), fault_point],
        capture_output=True, text=True, env=os.environ.copy(), timeout=30,
    )
    assert result.returncode == 86, result.stdout + result.stderr
    assert "ACTUAL NATIVE PUBLICATION BEFORE HARD LOSS" in result.stdout
    reference = _reference_from_payload(json.loads(expected.read_text()))
    assert _sdk_only_recover(tmp_path, path, reference) == {
        "phase": "execution_intent_durable", "admission": "admitted", "progress": "status_unavailable",
        "intent": True, "terminal": None, "result": None,
    }

    unknown = _recover(path, reference)
    assert unknown.phase is DurableRoomStepPhase.EXECUTION_INTENT_DURABLE
    assert unknown.terminal_result_ref is None and unknown.terminal_status is None


def test_recovery_corruption_refuses_without_inventing_owner_outcome(tmp_path):
    path = tmp_path / "steps.sqlite"
    owner, selection, _, _, _ = _owner(path)
    ref = owner.admit()
    terminal = owner.execute(ref)
    owner.close()
    with sqlite3.connect(path) as db:
        db.execute("UPDATE operations SET result_digest=?", ("0" * 64,))
    reader = RoomStepRecoveryReader(path, selection=selection)
    with pytest.raises(RoomStepJournalError):
        reader.recover(ref)
    assert reader.closed
    assert terminal.terminal_result_ref is not None
    missing = tmp_path / "missing.sqlite"
    with pytest.raises(RoomStepJournalError):
        RoomStepRecoveryReader(missing, selection=selection)
    assert not missing.exists()


def test_failure_after_terminal_commit_before_release_preserves_actual_durable_result(tmp_path, monkeypatch):
    path = tmp_path / "steps.sqlite"
    owner, _, runtime, local, initial = _owner(path)
    reference = owner.admit()
    native_request = owner._request  # inspect the actual Native slot for qualification
    actual_persist = DurableRoomStepOwner._persist_terminal
    persisted = []

    def fail_after_ack(writer, exact_reference, *, intent):
        terminal = actual_persist(writer, exact_reference, intent=intent)
        # Observe acknowledged commit through a separate actual recovery
        # connection before Native release is permitted.
        assert terminal.phase is DurableRoomStepPhase.TERMINAL_DURABLE
        assert _recover(path, reference) == terminal
        assert runtime.selected_room_step_status(native_request).state == ef_py.RuntimeSelectedRoomStepState.Published
        persisted.append(terminal)
        # Fault-injection only at the already committed terminal boundary,
        # before the existing Native release. No synthetic owner result.
        raise OSError("injected failure after terminal commit before release")

    with monkeypatch.context() as patch:
        patch.setattr(DurableRoomStepOwner, "_persist_terminal", fail_after_ack)
        with pytest.raises(OSError, match="after terminal commit before release"):
            owner.execute(reference)
    terminal, = persisted
    assert owner.faulted
    assert runtime.selected_room_step_status(native_request).state == ef_py.RuntimeSelectedRoomStepState.Published
    assert runtime.read_room_temperature(local).publication_index == initial.publication_index + 1
    assert terminal.terminal_status.state is RoomStepRecordState.PUBLISHED
    with pytest.raises(RoomStepJournalError):
        owner.execute(reference)
    with pytest.raises(RoomStepJournalError):
        owner.admit()
    owner.close()
    # Faulted close releases no quarantined Native slot or retries anything.
    assert runtime.selected_room_step_status(native_request).state == ef_py.RuntimeSelectedRoomStepState.Published
    assert _recover(path, reference) == terminal
    assert _sdk_only_recover(tmp_path, path, reference) == {
        "phase": "terminal_durable", "admission": "admitted", "progress": "terminal", "intent": True,
        "terminal": "published", "result": terminal.terminal_result_ref.selection.pin.digest,
    }


def test_valid_owner_result_from_different_request_cannot_be_substituted(tmp_path):
    path = tmp_path / "steps.sqlite"
    owner, selection, _, _, _ = _owner(path)
    first_ref = owner.admit()
    first = owner.execute(first_ref)
    second_ref = owner.admit()
    second = owner.cancel_before_execution(second_ref)
    owner.close()
    assert first_ref.selected.entity_ref == second_ref.selected.entity_ref
    assert first_ref.selected.request_ref != second_ref.selected.request_ref
    other_result = second.terminal_result_ref
    assert first.terminal_result_ref != other_result
    # Intentional file fault: use another actual owner-issued result and its
    # matching raw digest, not merely invalid bytes or a bogus digest.
    with sqlite3.connect(path) as db:
        db.execute(
            "UPDATE operations SET result_bytes=?, result_digest=? WHERE request_digest=?",
            (other_result.data, other_result.selection.pin.digest, first_ref.selected.request_ref.selection.pin.digest),
        )
    reader = RoomStepRecoveryReader(path, selection=selection)
    with pytest.raises(RoomStepJournalError):
        reader.recover(first_ref)
    assert reader.closed
    assert _recover(path, second_ref) == second

    # This local journal is not a tamper-proof store. If a previously
    # acknowledged logical row is deleted, absence is conservative unknown,
    # not a synthesized rejection, terminal outcome or permission to retry.
    with sqlite3.connect(path) as db:
        db.execute("DELETE FROM operations WHERE request_digest=?", (first_ref.selected.request_ref.selection.pin.digest,))
    missing = _recover(path, first_ref)
    assert missing.phase is DurableRoomStepPhase.NOT_RETAINED
    assert missing.admission is OperationAdmission.UNKNOWN and missing.progress is OperationProgress.STATUS_UNAVAILABLE
    assert missing.terminal_result_ref is None and missing.terminal_status is None
