"""Selected passive EF evidence from actual maintained Experiment producers."""

from __future__ import annotations

from dataclasses import FrozenInstanceError, replace
import json
from pathlib import Path

import pytest

from echelon_forge_sdk.client.transport import EmbeddedConsumerTransport
from echelon_forge_sdk.composition.byte_facts import raw_sha256
from echelon_forge_sdk.contracts.consumer_evidence import (
    INPUT_LOCK_EVIDENCE_SERVICE,
    TRACE_MANIFEST_EVIDENCE_SERVICE,
    InputLockEvidenceSelection,
    RecordedTraceSelection,
)
from echelon_forge_sdk.contracts.consumer_host import ConsumerRefusal, ConsumerRefusalReason, SelectedReadService
from python.experiment import consumer_evidence
from python.experiment.consumer_evidence import InputLockEvidenceConsumerService, RecordedTraceEvidenceConsumerService
from python.experiment.contracts import FIXED_PROTOCOL_PROVENANCE, canonical_bytes
from python.experiment.definition import (
    ConfigComposition, EvaluationProtocol, Experiment, ExperimentRegistry, ScenarioRef, SeedSpec,
)
from python.experiment.input_lock_artifacts import write_resolved_input_lock_artifacts
from python.experiment.reference_session import ReferenceSession
from python.experiment.resolved_input_lock import build_resolved_input_lock, canonical_json_bytes
from python.simulation.consumer_host import EmbeddedReadBinding, EmbeddedReadHost


def _lock_pair(directory: Path, *, seed: int = 12, note: str = "source α", status: str = "static_candidate"):
    directory.mkdir(exist_ok=True)
    # Neutral static input fixture; the real registry, lock builder and writer
    # run, but no native execution or qualified production receipt is claimed.
    scenario = directory / "room.json"
    scenario.write_text('{"name":"room temperature sample"}', encoding="utf-8")
    registry = ExperimentRegistry()
    registry.register_config_base("lab", {"metadata": {"sample_count": 1, "name": "room"}})
    registry.register_evaluation_protocol(EvaluationProtocol("observe", "room sample"))
    experiment = Experiment("room", ScenarioRef("room.json"), ConfigComposition("lab"), SeedSpec((seed,)), "observe")
    lock = build_resolved_input_lock(experiment, registry, repo_root=directory, provenance={"note": note}, status=status)
    projection_path, native_path = directory / "projection.json", directory / "native.json"
    write_resolved_input_lock_artifacts(lock, projection_path=projection_path, native_input_lock_path=native_path)
    selection = InputLockEvidenceSelection("lab/input-lock", raw_sha256(projection_path.read_bytes()), lock.digest)
    return lock, selection, projection_path, native_path


def _lock_service(selection, projection_path, native_path, *, contract=INPUT_LOCK_EVIDENCE_SERVICE):
    return InputLockEvidenceConsumerService(
        selection, projection_path=projection_path, native_input_lock_path=native_path, contract=contract,
    )


def _trace(directory: Path):
    # Actual existing deterministic ReferenceSession, not synthetic terminal
    # evidence. Its producer explicitly labels the whole manifest "toy".
    session = ReferenceSession.open(
        session_id="reference", seed=12, agent_ids=("observer",), policy_ref="fixed:hold",
    )
    session.step(session.baseline, {"observer": "hold"}, observation_provenance=FIXED_PROTOCOL_PROVENANCE)
    child = session.fork(session.baseline, session.head(session.baseline), intervention={"observer": "hold"}, label="repeat")
    session.step(session.baseline, {"observer": "hold"}, observation_provenance=FIXED_PROTOCOL_PROVENANCE)
    manifest = session.manifest()
    raw = canonical_bytes(manifest.to_payload())
    path = directory / "trace.json"
    path.write_bytes(raw)
    selection = RecordedTraceSelection("reference/trace", raw_sha256(raw), manifest.digest, session.baseline.digest)
    return session, manifest, child, selection, path


def _trace_service(selection, path, *, contract=TRACE_MANIFEST_EVIDENCE_SERVICE):
    return RecordedTraceEvidenceConsumerService(selection, manifest_path=path, contract=contract)


def _refused(service, reason=ConsumerRefusalReason.OWNER_REFUSED):
    with pytest.raises(ConsumerRefusal) as exc:
        service.read()
    assert exc.value.reason is reason
    return exc.value.diagnostic


def test_actual_owner_input_lock_pair_read_preserves_exact_metadata_and_independent_native_identity(tmp_path):
    lock, selection, projection, native = _lock_pair(tmp_path)
    service = _lock_service(selection, projection, native)
    assert isinstance(service, SelectedReadService)
    reading = service.read()
    assert reading.projection_bytes == projection.read_bytes() == canonical_json_bytes(lock.as_dict())
    assert reading.native_input_lock_bytes == native.read_bytes() == canonical_json_bytes(lock.as_dict()["input_lock"])
    assert reading.selection == selection
    assert reading.declared_status == "static_candidate" == lock.status
    assert reading.selection.projection_sha256 != reading.selection.native_input_lock_sha256
    assert reading.selection.native_input_lock_sha256 == lock.digest
    assert not hasattr(reading, "completed") and not hasattr(reading, "receipt")
    with pytest.raises(FrozenInstanceError):
        reading.declared_status = "completed"
    service.close()
    service.close()
    _refused(service, ConsumerRefusalReason.LOCAL_ACCESS_CLOSED)
    assert _lock_service(selection, projection, native).read() == reading


@pytest.mark.parametrize("damage", ["projection_pin", "native_pin", "metadata", "other_pair", "owner_schema", "missing", "alias"])
def test_input_lock_wrong_pin_changed_source_and_owner_refusals(tmp_path, damage):
    _, selection, projection, native = _lock_pair(tmp_path)
    service = _lock_service(selection, projection, native)
    old = service.read()
    if damage == "projection_pin":
        service = _lock_service(replace(selection, projection_sha256="0" * 64), projection, native)
    elif damage == "native_pin":
        service = _lock_service(replace(selection, native_input_lock_sha256="0" * 64), projection, native)
    elif damage == "metadata":
        # Same input identity, different independent projection pin.
        _, changed, _, _ = _lock_pair(tmp_path, note="different note")
        assert changed.native_input_lock_sha256 == selection.native_input_lock_sha256
    elif damage == "other_pair":
        _lock_pair(tmp_path, seed=13)
    elif damage == "owner_schema":
        invalid = json.loads(old.projection_bytes)
        invalid["schema_version"] = "unrecognized"
        raw = canonical_json_bytes(invalid)
        projection.write_bytes(raw)
        service = _lock_service(replace(selection, projection_sha256=raw_sha256(raw)), projection, native)
    elif damage == "missing":
        projection.unlink()
    elif damage == "alias":
        native.unlink()
        native.hardlink_to(projection)
    diagnostic = _refused(service)
    if damage == "owner_schema":
        assert "document_schema_invalid" in diagnostic
    if damage == "alias":
        assert "artifact_paths_must_differ" in diagnostic
    assert old.selection == selection
    assert raw_sha256(old.projection_bytes) == selection.projection_sha256


def test_input_lock_reopening_cannot_return_bytes_not_admitted_by_owner(tmp_path, monkeypatch):
    _, selection, projection, native = _lock_pair(tmp_path)
    real_loader = consumer_evidence.load_resolved_input_lock_artifacts

    def change_after_owner_validation(**paths):
        candidate = real_loader(**paths)
        _lock_pair(tmp_path, note="changed after owner validation")
        return candidate

    monkeypatch.setattr(consumer_evidence, "load_resolved_input_lock_artifacts", change_after_owner_validation)
    assert "selection mismatch" in _refused(_lock_service(selection, projection, native))


def test_declared_unjoined_completed_status_does_not_attest_completion(tmp_path):
    _, selection, projection, native = _lock_pair(tmp_path, status="completed")
    reading = _lock_service(selection, projection, native).read()
    assert reading.declared_status == "completed"
    assert not hasattr(reading, "receipt") and not hasattr(reading, "terminal_state")
    assert "completion_evidence" not in json.loads(reading.projection_bytes)


def test_actual_reference_trace_selected_branch_facts_not_snapshot_payload_or_execution(tmp_path):
    session, manifest, child, selection, path = _trace(tmp_path)
    service = _trace_service(selection, path)
    assert isinstance(service, SelectedReadService)
    reading = service.read()
    assert reading.selection == selection
    assert reading.manifest_bytes == path.read_bytes() == canonical_bytes(manifest.to_payload())
    assert reading.evidence_label == "toy"
    assert reading.session_digest == session.spec.digest
    assert reading.origin_snapshot_digest == session.baseline.origin_snapshot_digest
    assert reading.final_recorded_snapshot_digest == session.head(session.baseline).digest
    assert reading.transition_count == 2
    empty = _trace_service(replace(selection, branch_digest=child.digest), path).read()
    assert empty.transition_count == 0
    assert empty.final_recorded_snapshot_digest == empty.origin_snapshot_digest == child.origin_snapshot_digest
    assert not hasattr(reading, "snapshot") and not hasattr(reading, "playback") and not hasattr(service, "step")
    with pytest.raises(FrozenInstanceError):
        reading.transition_count = 1
    service.close()
    service.close()
    _refused(service, ConsumerRefusalReason.LOCAL_ACCESS_CLOSED)
    assert _trace_service(selection, path).read() == reading


@pytest.mark.parametrize("damage", ["raw_pin", "manifest_pin", "branch_pin", "changed_source", "malformed", "malformed_utf8", "overdeep", "owner_invalid_chain", "noncanonical", "duplicated_field", "missing"])
def test_recorded_trace_refuses_wrong_identity_source_and_owner_chain_failure(tmp_path, damage):
    _, manifest, _, selection, path = _trace(tmp_path)
    reading = _trace_service(selection, path).read()
    service = _trace_service(selection, path)
    if damage == "raw_pin":
        service = _trace_service(replace(selection, manifest_sha256="0" * 64), path)
    elif damage == "manifest_pin":
        service = _trace_service(replace(selection, manifest_digest="0" * 64), path)
    elif damage == "branch_pin":
        service = _trace_service(replace(selection, branch_digest="0" * 64), path)
    elif damage == "changed_source":
        different = replace(manifest, policy_ref="fixed:other")
        path.write_bytes(canonical_bytes(different.to_payload()))
    elif damage == "malformed":
        raw = b"{"
        path.write_bytes(raw)
        service = _trace_service(replace(selection, manifest_sha256=raw_sha256(raw)), path)
    elif damage == "malformed_utf8":
        raw = b"\xff"
        path.write_bytes(raw)
        service = _trace_service(replace(selection, manifest_sha256=raw_sha256(raw)), path)
    elif damage == "overdeep":
        import sys
        raw = b"[" * (sys.getrecursionlimit() + 1) + b"]" * (sys.getrecursionlimit() + 1)
        path.write_bytes(raw)
        service = _trace_service(replace(selection, manifest_sha256=raw_sha256(raw)), path)
    elif damage == "owner_invalid_chain":
        payload = manifest.to_payload()
        payload["branches"][0]["transitions"][1]["step"] += 1
        raw = canonical_bytes(payload)
        path.write_bytes(raw)
        service = _trace_service(replace(selection, manifest_sha256=raw_sha256(raw)), path)
    elif damage == "noncanonical":
        raw = path.read_bytes() + b"\n"
        path.write_bytes(raw)
        service = _trace_service(replace(selection, manifest_sha256=raw_sha256(raw)), path)
    elif damage == "duplicated_field":
        raw = b'{"policy_ref":"fixed:hold",' + path.read_bytes()[1:]
        path.write_bytes(raw)
        service = _trace_service(replace(selection, manifest_sha256=raw_sha256(raw)), path)
    elif damage == "missing":
        path.unlink()
    diagnostic = _refused(service)
    if damage == "owner_invalid_chain":
        assert "step breaks the chain" in diagnostic
    if damage in {"noncanonical", "duplicated_field"}:
        assert "not canonical" in diagnostic
    assert reading.evidence_label == "toy"
    assert raw_sha256(reading.manifest_bytes) == selection.manifest_sha256


def test_real_evidence_multi_service_host_connection_exact_route_and_revocation(tmp_path):
    _, lock, projection, native = _lock_pair(tmp_path)
    _, _, _, trace, manifest_path = _trace(tmp_path)
    host = EmbeddedReadHost(bindings=(
        EmbeddedReadBinding(INPUT_LOCK_EVIDENCE_SERVICE, lambda: _lock_service(lock, projection, native)),
        EmbeddedReadBinding(TRACE_MANIFEST_EVIDENCE_SERVICE, lambda: _trace_service(trace, manifest_path)),
    ))
    connection = EmbeddedConsumerTransport().connect(host)
    lock_session = connection.host.attach(INPUT_LOCK_EVIDENCE_SERVICE)
    trace_session = connection.host.attach(TRACE_MANIFEST_EVIDENCE_SERVICE)
    first = lock_session.service(
        INPUT_LOCK_EVIDENCE_SERVICE.family, contract_ref=INPUT_LOCK_EVIDENCE_SERVICE.contract_ref,
        contract_version=INPUT_LOCK_EVIDENCE_SERVICE.contract_version,
    )
    second = trace_session.service(
        TRACE_MANIFEST_EVIDENCE_SERVICE.family, contract_ref=TRACE_MANIFEST_EVIDENCE_SERVICE.contract_ref,
        contract_version=TRACE_MANIFEST_EVIDENCE_SERVICE.contract_version,
    )
    assert first.read().selection == lock
    detached = second.read()
    assert detached.selection == trace
    wrong = replace(TRACE_MANIFEST_EVIDENCE_SERVICE, contract_version="2")
    with pytest.raises(ConsumerRefusal) as exc:
        connection.host.attach(wrong)
    assert exc.value.reason is ConsumerRefusalReason.UNSUPPORTED_CONTRACT
    with pytest.raises(ConsumerRefusal):
        _trace_service(trace, manifest_path, contract=wrong)
    with pytest.raises(ConsumerRefusal):
        _lock_service(lock, projection, native, contract=TRACE_MANIFEST_EVIDENCE_SERVICE)
    manifest_path.write_bytes(b"tamper")
    _refused(second)
    with pytest.raises(ConsumerRefusal) as exc:
        connection.host.attach(TRACE_MANIFEST_EVIDENCE_SERVICE)
    assert exc.value.reason is ConsumerRefusalReason.OWNER_REFUSED
    assert first.read().selection == lock
    assert raw_sha256(detached.manifest_bytes) == trace.manifest_sha256
    connection.close()
    connection.close()
    _refused(first, ConsumerRefusalReason.LOCAL_ACCESS_CLOSED)
    _refused(second, ConsumerRefusalReason.LOCAL_ACCESS_CLOSED)
    assert not host.closed
    assert host.attach(INPUT_LOCK_EVIDENCE_SERVICE).closed is False
    host.close()


@pytest.mark.parametrize("bad", ["", "A" * 64, "０" * 64, True])
def test_selection_requires_exact_digest_spelling(bad):
    with pytest.raises(ValueError):
        InputLockEvidenceSelection("source", bad, "0" * 64)
    with pytest.raises(ValueError):
        RecordedTraceSelection("source", "0" * 64, bad, "0" * 64)


def test_unexpected_owner_failure_is_not_an_authoritative_refusal(tmp_path, monkeypatch):
    _, _, _, selection, path = _trace(tmp_path)

    def broken_owner(_payload):
        raise RuntimeError("unexpected owner bug")

    monkeypatch.setattr(consumer_evidence, "manifest_from_payload", broken_owner)
    with pytest.raises(RuntimeError, match="unexpected owner bug"):
        _trace_service(selection, path).read()
