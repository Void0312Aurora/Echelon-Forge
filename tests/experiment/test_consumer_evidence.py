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


from tests.runtime.bindings.consumer_passive_owner_fixtures import _lock_pair, _trace


def _lock_service(selection, projection_path, native_path, *, contract=INPUT_LOCK_EVIDENCE_SERVICE):
    return InputLockEvidenceConsumerService(
        selection, projection_path=projection_path, native_input_lock_path=native_path, contract=contract,
    )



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


def test_input_lock_malformed_deep_selected_object_refuses(tmp_path):
    import sys
    _, selection, projection, native = _lock_pair(tmp_path)
    depth = sys.getrecursionlimit() + 100
    raw = b'{"nested":' + b'[' * depth + b']' * depth + b'}'
    projection.write_bytes(raw)
    service = _lock_service(replace(selection, projection_sha256=raw_sha256(raw)), projection, native)
    _refused(service)


def _byte_pin(raw):
    from echelon_forge_sdk.composition.declarations import ContentPin
    from echelon_forge_sdk.contracts.consumer_bytes import PinnedByteSelection
    return PinnedByteSelection(ContentPin("raw-file-sha256.v1", raw_sha256(raw)), len(raw))


def _bounded_pair(tmp_path):
    from echelon_forge_sdk.contracts.consumer_evidence import InputLockEvidenceSelectionV2
    lock, selection, projection, native = _lock_pair(tmp_path)
    exact = InputLockEvidenceSelectionV2(
        selection.source_ref, _byte_pin(projection.read_bytes()), _byte_pin(native.read_bytes()),
    )
    assert exact.identity == selection
    return lock, exact, projection, native


def _bounded_trace(tmp_path):
    from echelon_forge_sdk.contracts.consumer_evidence import RecordedTraceSelectionV2
    _, manifest, child, selection, path = _trace(tmp_path)
    exact = RecordedTraceSelectionV2(
        selection.source_ref, _byte_pin(path.read_bytes()), selection.manifest_digest, selection.branch_digest,
    )
    assert exact.identity == selection
    return manifest, child, exact, path


def _v2_pair_service(selection, projection, native, **limits):
    from echelon_forge_sdk.contracts.consumer_evidence import INPUT_LOCK_EVIDENCE_V2_SERVICE
    from python.experiment.consumer_evidence import InputLockEvidenceConsumerServiceV2
    return InputLockEvidenceConsumerServiceV2(
        selection, projection_path=projection, native_input_lock_path=native,
        max_projection_bytes=limits.get("max_projection_bytes", selection.projection.size_bytes),
        max_native_bytes=limits.get("max_native_bytes", selection.native_input_lock.size_bytes),
        contract=INPUT_LOCK_EVIDENCE_V2_SERVICE,
    )


def _v2_trace_service(selection, path, **limits):
    from echelon_forge_sdk.contracts.consumer_evidence import TRACE_MANIFEST_EVIDENCE_V2_SERVICE
    from python.experiment.consumer_evidence import RecordedTraceEvidenceConsumerServiceV2
    return RecordedTraceEvidenceConsumerServiceV2(
        selection, manifest_path=path, max_manifest_bytes=limits.get("max_manifest_bytes", selection.manifest.size_bytes),
        contract=TRACE_MANIFEST_EVIDENCE_V2_SERVICE,
    )


def test_v2_exact_actual_owner_evidence_and_sdk_only_file_reader(tmp_path):
    from echelon_forge_sdk.contracts.consumer_evidence import (
        INPUT_LOCK_EVIDENCE_V2_SERVICE, TRACE_MANIFEST_EVIDENCE_V2_SERVICE,
    )
    from echelon_forge_sdk.contracts.consumer_evidence_files import (
        read_input_lock_artifact_bytes, read_recorded_trace_artifact_bytes,
    )
    lock, selection, projection, native = _bounded_pair(tmp_path)
    _, child, trace_selection, trace_path = _bounded_trace(tmp_path)
    host = EmbeddedReadHost(bindings=(
        EmbeddedReadBinding(INPUT_LOCK_EVIDENCE_V2_SERVICE, lambda: _v2_pair_service(selection, projection, native)),
        EmbeddedReadBinding(TRACE_MANIFEST_EVIDENCE_V2_SERVICE, lambda: _v2_trace_service(trace_selection, trace_path)),
    ))
    connection = EmbeddedConsumerTransport().connect(host)
    try:
        assert connection.available_selections() == (INPUT_LOCK_EVIDENCE_V2_SERVICE, TRACE_MANIFEST_EVIDENCE_V2_SERVICE)
        actuals = []
        for route in (INPUT_LOCK_EVIDENCE_V2_SERVICE, TRACE_MANIFEST_EVIDENCE_V2_SERVICE):
            attached = connection.host.attach(route)
            actuals.append(attached.service(route.family, contract_ref=route.contract_ref, contract_version=route.contract_version).read())
        actual, trace = actuals
        exact = read_input_lock_artifact_bytes(
            selection, projection_path=projection, native_input_lock_path=native,
            max_projection_bytes=selection.projection.size_bytes, max_native_bytes=selection.native_input_lock.size_bytes,
        )
        assert actual.artifacts == exact and actual.declared_status == lock.status
        assert not hasattr(exact, "declared_status")
        raw_trace = read_recorded_trace_artifact_bytes(
            trace_selection, manifest_path=trace_path, max_manifest_bytes=trace_selection.manifest.size_bytes,
        )
        assert trace.artifacts == raw_trace
        assert trace.evidence == _trace_service(trace_selection.identity, trace_path).read()
        assert not hasattr(raw_trace, "evidence_label")
        assert _v2_trace_service(replace(trace_selection, branch_digest=child.digest), trace_path).read().evidence.transition_count == 0
    finally:
        connection.close()
        host.close()


@pytest.mark.parametrize("kind", ["projection", "native", "trace"])
def test_v2_budgets_refuse_before_opening_paths(tmp_path, monkeypatch, kind):
    from echelon_forge_sdk.contracts import consumer_evidence_files
    _, selection, projection, native = _bounded_pair(tmp_path)
    _, _, trace_selection, trace_path = _bounded_trace(tmp_path)

    def unexpected_read(*args, **kwargs):
        pytest.fail("exceeded budget must refuse before candidate read")

    monkeypatch.setattr(consumer_evidence_files, "read_regular_file_candidate", unexpected_read)
    if kind == "trace":
        service = _v2_trace_service(trace_selection, trace_path, max_manifest_bytes=1)
    else:
        option = "max_projection_bytes" if kind == "projection" else "max_native_bytes"
        service = _v2_pair_service(selection, projection, native, **{option: 1})
    assert "byte budget" in _refused(service)


@pytest.mark.parametrize("damage", ["different_same_size", "larger", "missing", "directory", "alias", "fifo", "owner_schema", "owner_native"])
def test_v2_pair_refuses_wrong_bytes_or_invalid_owner_even_with_exact_raw_pins(tmp_path, damage):
    import os
    _, selection, projection, native = _bounded_pair(tmp_path)
    if damage == "different_same_size":
        projection.write_bytes(b"x" * selection.projection.size_bytes)
    elif damage == "larger":
        with projection.open("ab") as stream:
            stream.write(b"x")
    elif damage == "missing":
        projection.unlink()
    elif damage == "directory":
        projection.unlink()
        projection.mkdir()
    elif damage == "alias":
        native.unlink()
        native.hardlink_to(projection)
    elif damage == "fifo":
        if not hasattr(os, "mkfifo"):
            pytest.skip("FIFO not available on platform")
        projection.unlink()
        os.mkfifo(projection)
    elif damage == "owner_schema":
        invalid = json.loads(projection.read_bytes())
        invalid["schema_version"] = "unknown"
        raw = canonical_json_bytes(invalid)
        projection.write_bytes(raw)
        selection = replace(selection, projection=_byte_pin(raw))
    elif damage == "owner_native":
        native.write_bytes(b"{}")
        selection = replace(selection, native_input_lock=_byte_pin(b"{}"))
    _refused(_v2_pair_service(selection, projection, native))


@pytest.mark.parametrize("damage", ["raw", "size", "manifest", "branch", "malformed", "noncanonical"])
def test_v2_trace_refuses_raw_size_or_actual_owner_semantics(tmp_path, damage):
    _, _, selection, path = _bounded_trace(tmp_path)
    if damage == "raw":
        path.write_bytes(b"x" * selection.manifest.size_bytes)
    elif damage == "size":
        selection = replace(selection, manifest=replace(selection.manifest, size_bytes=selection.manifest.size_bytes + 1))
    elif damage == "manifest":
        selection = replace(selection, manifest_digest="0" * 64)
    elif damage == "branch":
        selection = replace(selection, branch_digest="0" * 64)
    else:
        bad = b"{" if damage == "malformed" else path.read_bytes() + b"\n"
        path.write_bytes(bad)
        selection = replace(selection, manifest=_byte_pin(bad))
    _refused(_v2_trace_service(selection, path))


def test_v2_owner_decodes_the_same_captured_pair_and_never_reopens_post_validation(tmp_path, monkeypatch):
    _, selection, projection, native = _bounded_pair(tmp_path)
    expected = projection.read_bytes()
    service = _v2_pair_service(selection, projection, native)
    real = consumer_evidence.validate_resolved_input_lock_artifact_bytes

    def changed_after_capture(projection_bytes, native_bytes):
        assert projection_bytes == expected
        candidate = real(projection_bytes, native_bytes)
        projection.write_bytes(b"changed")
        return candidate

    monkeypatch.setattr(consumer_evidence, "validate_resolved_input_lock_artifact_bytes", changed_after_capture)
    assert service.read().artifacts.projection == expected
    _refused(service)


def test_exact_artifact_read_does_not_eagerly_allocate_unrealistic_selected_length(tmp_path):
    from echelon_forge_sdk.contracts.consumer_bytes import read_regular_file_candidate
    import sys
    path = tmp_path / "small"
    path.write_bytes(b"small")
    assert read_regular_file_candidate(path, size_bytes=sys.maxsize + 1, error=ValueError("not regular")) == b"small"
