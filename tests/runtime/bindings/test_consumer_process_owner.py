"""Actual prebound Content Owner and independent-process source adoption."""
from __future__ import annotations

from io import BytesIO
from pathlib import Path
import shutil
import subprocess
import sys
from unittest.mock import Mock

import pytest

from echelon_forge_sdk.contracts.consumer_process import (
    PipeProtocolError, frame, read_frame, resource_handshake, resource_pipe_offer, write_frame,
)
from echelon_forge_sdk.contracts.consumer_resources import PRESENTATION_RESOURCE_READ
from python.simulation.consumer_process import serve_selected_resource_pipe
from python.simulation.consumer_resources import PresentationResourceConsumerService
from tests.runtime.bindings.consumer_passive_owner_fixtures import selected_presentation_resource


def _service(*, bad_content=False):
    selection, descriptor, data = selected_presentation_resource()
    offer = resource_pipe_offer(4096)
    service = PresentationResourceConsumerService(
        selection, descriptor, data if not bad_content else b"wrong",
        contract_ref=PRESENTATION_RESOURCE_READ.contract_ref, contract_version=PRESENTATION_RESOURCE_READ.contract_version,
        max_descriptor_bytes=4096, max_content_bytes=4096,
    )
    service.read = Mock(wraps=service.read)
    return selection, offer, service


def _requests(*requests):
    incoming = BytesIO()
    for request in requests:
        write_frame(incoming, request, 4096)
    incoming.seek(0)
    return incoming


@pytest.mark.parametrize("damage", ["version", "pin", "size_boolean", "equal_number_different_type", "limit", "unknown_field"])
def test_mismatched_selection_never_calls_actual_owner(damage):
    selection, offer, service = _service()
    handshake = resource_handshake(offer, selection)
    if damage == "version":
        handshake["offer"]["contract_version"] = "2"
    elif damage == "pin":
        handshake["selection"]["content"]["digest"] = "a" * 64
    elif damage == "size_boolean":
        handshake["selection"]["content"]["size_bytes"] = True
    elif damage == "equal_number_different_type":
        handshake["selection"]["content"]["size_bytes"] = float(selection.content.size_bytes)
    elif damage == "limit":
        handshake["offer"]["max_frame_bytes"] = 1024
    else:
        handshake["unknown"] = 1
    output = BytesIO()
    serve_selected_resource_pipe(_requests(frame(0, "select", handshake)), output,
                                 offer=offer, selection=selection, reader=service)
    assert service.closed and service.read.call_count == 0
    output.seek(0)
    assert read_frame(output, 4096) == frame(0, "refused", {"reason": "unsupported_contract"})
    assert output.read() == b""


@pytest.mark.parametrize("damage", ["sequence", "request_body", "kind", "eof"])
def test_after_selection_fault_closes_reader_without_call(damage):
    selection, offer, service = _service()
    handshake = frame(0, "select", resource_handshake(offer, selection))
    bad = {
        "sequence": frame(2, "read", {}),
        "request_body": frame(1, "read", {"selection": "other"}),
        "kind": frame(1, "attach", {}),
        "eof": None,
    }[damage]
    with pytest.raises(PipeProtocolError):
        serve_selected_resource_pipe(_requests(handshake, *([bad] if bad else [])), BytesIO(),
                                     offer=offer, selection=selection, reader=service)
    assert service.closed and service.read.call_count == 0


def test_actual_owner_refusal_has_no_private_diagnostic():
    selection, offer, service = _service(bad_content=True)
    incoming = _requests(frame(0, "select", resource_handshake(offer, selection)), frame(1, "read", {}), frame(2, "close", {}))
    output = BytesIO()
    serve_selected_resource_pipe(incoming, output, offer=offer, selection=selection, reader=service)
    assert service.closed and service.read.call_count == 1
    output.seek(0)
    assert read_frame(output, 4096)["kind"] == "selected"
    assert read_frame(output, 4096) == frame(1, "refused", {"reason": "owner_refused"})
    assert read_frame(output, 4096) == frame(2, "closed", {})
    assert output.read() == b""


def test_real_independent_sdk_only_source_process_calls_actual_owner(tmp_path):
    root = Path(__file__).resolve().parents[3]
    helper = Path(__file__).with_name("consumer_process_probe.py").resolve()
    sdk_only = tmp_path / "sdk-only"
    shutil.copytree(root / "echelon_forge_sdk", sdk_only / "echelon_forge_sdk",
                    ignore=shutil.ignore_patterns("__pycache__"))
    server_code = """
import runpy, sys
sys.path.insert(0, sys.argv[1])
probe = runpy.run_path(sys.argv[2])
probe['serve_swatch'](sys.stdin.buffer, sys.stdout.buffer)
"""
    client_code = """
import importlib.util, pathlib, runpy, sys
sys.path.insert(0, sys.argv[1])
assert importlib.util.find_spec('python') is None and importlib.util.find_spec('ef_py') is None
probe = runpy.run_path(sys.argv[2])
result = probe['exercise_client'](sys.argv[3:], pathlib.Path.cwd())
assert result['actual_content_over_private_pipe'] == 'passed'
assert not any(name.split('.')[0] in ('python', 'ef_py') for name in sys.modules)
"""
    result = subprocess.run(
        [sys.executable, "-I", "-S", "-B", "-c", client_code, str(sdk_only), str(helper),
         sys.executable, "-I", "-S", "-B", "-c", server_code, str(root), str(helper)],
        cwd=tmp_path, capture_output=True, text=True, timeout=30, check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_selected_owner_response_overhead_exceeds_budget_without_partial_result():
    from dataclasses import replace
    from echelon_forge_sdk.composition.byte_facts import raw_sha256
    from echelon_forge_sdk.composition.declarations import ContentPin
    from echelon_forge_sdk.contracts.consumer_bytes import PinnedByteSelection
    from python.content.presentation_resource import create_presentation_resource, encode_presentation_resource

    source, _, _ = selected_presentation_resource()
    content = b"x" * 500
    descriptor = encode_presentation_resource(create_presentation_resource(
        content, key=source.key, owner_ref=source.owner_ref, media_type=source.media_type,
        format_version=source.format_version, source_ref="static-source", license="CC0-1.0",
    ))
    def pin(raw):
        return PinnedByteSelection(ContentPin("raw-file-sha256.v1", raw_sha256(raw)), len(raw))
    selection = replace(source, descriptor=pin(descriptor), content=pin(content))
    # Select a budget one byte above preflight base64 overhead, but less
    # than the actual result envelope. Handshake itself fits that budget.
    overhead = sum(4 * ((len(value) + 2) // 3) for value in (descriptor, content))
    offer = resource_pipe_offer(overhead + 1)
    service = PresentationResourceConsumerService(
        selection, descriptor, content, contract_ref=PRESENTATION_RESOURCE_READ.contract_ref,
        contract_version=PRESENTATION_RESOURCE_READ.contract_version,
        max_descriptor_bytes=4096, max_content_bytes=4096,
    )
    handshake = resource_handshake(offer, selection)
    output = BytesIO()
    with pytest.raises(PipeProtocolError, match="frame exceeds selected byte budget"):
        serve_selected_resource_pipe(_requests(frame(0, "select", handshake), frame(1, "read", {})), output,
                                     offer=offer, selection=selection, reader=service)
    assert service.closed
    output.seek(0)
    assert read_frame(output, offer.max_frame_bytes) == frame(0, "selected", handshake)
    assert output.read() == b""


def test_local_host_capacity_refusal_preserves_original_wire_reason():
    from python.simulation.consumer_host import EmbeddedReadHost, LocalReadHostLimits
    from python.simulation.consumer_process import serve_admitted_resource_pipe

    selection, offer, service = _service()
    factory_calls = []

    def factory():
        factory_calls.append(1)
        return service

    host = EmbeddedReadHost(PRESENTATION_RESOURCE_READ, factory, limits=LocalReadHostLimits(1))
    session = host.attach(PRESENTATION_RESOURCE_READ)
    try:
        def acquire():
            return host.attach(PRESENTATION_RESOURCE_READ).service(
                PRESENTATION_RESOURCE_READ.family,
                contract_ref=PRESENTATION_RESOURCE_READ.contract_ref,
                contract_version=PRESENTATION_RESOURCE_READ.contract_version,
            )

        output = BytesIO()
        serve_admitted_resource_pipe(
            _requests(frame(0, "select", resource_handshake(offer, selection))), output,
            offer=offer, selection=selection, open_reader=acquire,
        )
        output.seek(0)
        assert read_frame(output, 4096) == frame(0, "refused", {"reason": "owner_refused"})
        assert output.read() == b"" and factory_calls == [1] and not session.closed
    finally:
        host.close()


def test_local_expiry_refusal_keeps_existing_wire_vocabulary_without_late_owner_read(monkeypatch):
    from python.simulation import consumer_host
    from python.simulation.consumer_host import EmbeddedReadBinding, EmbeddedReadHost

    selection, offer, service = _service()
    clock = [42.0]
    monkeypatch.setattr(consumer_host, "monotonic", lambda: clock[0])
    host = EmbeddedReadHost(bindings=(
        EmbeddedReadBinding(PRESENTATION_RESOURCE_READ, lambda: service, session_lifetime_seconds=3.0),
    ))
    session = host.attach(PRESENTATION_RESOURCE_READ)
    try:
        reader = session.service(PRESENTATION_RESOURCE_READ.family,
                                 contract_ref=PRESENTATION_RESOURCE_READ.contract_ref,
                                 contract_version=PRESENTATION_RESOURCE_READ.contract_version)
        assert service.read.call_count == 1
        clock[0] += 3
        output = BytesIO()
        serve_selected_resource_pipe(
            _requests(frame(0, "select", resource_handshake(offer, selection)),
                      frame(1, "read", {}), frame(2, "close", {})),
            output, offer=offer, selection=selection, reader=reader,
        )
        output.seek(0)
        assert read_frame(output, 4096)["kind"] == "selected"
        assert read_frame(output, 4096) == frame(1, "refused", {"reason": "local_access_closed"})
        assert read_frame(output, 4096) == frame(2, "closed", {})
        assert output.read() == b""
        assert service.read.call_count == 1 and service.closed and session.closed
    finally:
        host.close()


def test_nested_pipe_admission_during_actual_preflight_uses_generic_busy_refusal():
    from python.simulation.consumer_host import EmbeddedReadHost
    from python.simulation.consumer_process import serve_admitted_resource_pipe

    selection, offer, service = _service()
    factory_calls = []
    original_read = service.read

    def factory():
        factory_calls.append(True)
        return service

    host = EmbeddedReadHost(PRESENTATION_RESOURCE_READ, factory)

    def read():
        output = BytesIO()
        serve_admitted_resource_pipe(
            _requests(frame(0, "select", resource_handshake(offer, selection))),
            output, offer=offer, selection=selection,
            open_reader=lambda: host.attach(PRESENTATION_RESOURCE_READ).service(
                PRESENTATION_RESOURCE_READ.family,
                contract_ref=PRESENTATION_RESOURCE_READ.contract_ref,
                contract_version=PRESENTATION_RESOURCE_READ.contract_version,
            ),
        )
        output.seek(0)
        assert read_frame(output, 4096) == frame(0, "refused", {"reason": "owner_refused"})
        assert output.read() == b""
        return original_read()

    service.read = read
    try:
        session = host.attach(PRESENTATION_RESOURCE_READ)
        assert factory_calls == [True] and original_read.call_count == 1
        assert not session.closed
    finally:
        host.close()


def _input_lock_route(tmp_path, *, note="source α"):
    from echelon_forge_sdk.contracts.consumer_evidence import INPUT_LOCK_EVIDENCE_V2_SERVICE, InputLockEvidenceSelectionV2
    from echelon_forge_sdk.contracts.consumer_process import input_lock_pipe_offer
    from python.experiment.consumer_evidence import InputLockEvidenceConsumerServiceV2
    from tests.runtime.bindings.consumer_passive_owner_fixtures import _lock_pair, _pin

    _, prior, projection, native = _lock_pair(tmp_path, note=note)
    selected = InputLockEvidenceSelectionV2(prior.source_ref, _pin(projection.read_bytes()), _pin(native.read_bytes()))
    created = []

    def acquire():
        reader = InputLockEvidenceConsumerServiceV2(
            selected, projection_path=projection, native_input_lock_path=native,
            max_projection_bytes=selected.projection.size_bytes, max_native_bytes=selected.native_input_lock.size_bytes,
            contract=INPUT_LOCK_EVIDENCE_V2_SERVICE,
        )
        created.append(reader)
        return reader

    return selected, projection, native, input_lock_pipe_offer(4096), acquire, created


def _input_lock_exchange(selected, offer, acquire, *requests):
    from echelon_forge_sdk.contracts.consumer_process import input_lock_handshake
    from python.simulation.consumer_process import serve_admitted_input_lock_pipe

    incoming, outgoing = BytesIO(), BytesIO()
    for request in (frame(0, "select", input_lock_handshake(offer, selected)), *requests):
        write_frame(incoming, request, offer.max_frame_bytes)
    incoming.seek(0)
    serve_admitted_input_lock_pipe(incoming, outgoing, offer=offer, selection=selected, open_reader=acquire)
    return outgoing.getvalue()


def test_input_lock_actual_owner_transport_exact_two_pins_and_close(tmp_path):
    from echelon_forge_sdk.client.process_read import SelectedInputLockPipeClient

    selected, projection, native, offer, acquire, created = _input_lock_route(tmp_path)
    raw = _input_lock_exchange(selected, offer, acquire, frame(1, "read", {}), frame(2, "close", {}))
    client = SelectedInputLockPipeClient(BytesIO(raw), BytesIO(), offer=offer, selection=selected)
    data = client.read()
    assert data.selection == selected and data.projection == projection.read_bytes()
    assert data.native_input_lock == native.read_bytes()
    assert not hasattr(data, "declared_status") and not hasattr(data, "receipt")
    client.close()
    assert client.closed and len(created) == 1 and created[0].closed


@pytest.mark.parametrize("field", ["source_ref", "pin", "size", "profile", "path"])
def test_input_lock_exact_mismatched_handshake_prevents_owner_acquisition(tmp_path, field):
    from echelon_forge_sdk.contracts.consumer_process import input_lock_handshake
    from python.simulation.consumer_process import serve_admitted_input_lock_pipe

    selected, _, _, offer, acquire, created = _input_lock_route(tmp_path)
    body = input_lock_handshake(offer, selected)
    if field == "source_ref":
        body["selection"]["source_ref"] = "different"
    elif field == "pin":
        body["selection"]["projection"]["digest"] = "0" * 64
    elif field == "size":
        body["selection"]["projection"]["size_bytes"] += 1
    elif field == "profile":
        body["offer"]["payload_profile"] = "unsupported"
    else:
        body["selection"]["path"] = "arbitrary"
    outgoing = BytesIO()
    serve_admitted_input_lock_pipe(_requests(frame(0, "select", body)), outgoing,
                                   offer=offer, selection=selected, open_reader=acquire)
    assert created == []
    outgoing.seek(0)
    assert read_frame(outgoing, offer.max_frame_bytes) == frame(0, "refused", {"reason": "unsupported_contract"})


def test_input_lock_response_budget_before_any_owner_or_wire_io(tmp_path):
    from dataclasses import replace
    from echelon_forge_sdk.client.process_read import SelectedInputLockPipeClient
    from python.simulation.consumer_process import serve_admitted_input_lock_pipe

    selected, _, _, offer, acquire, created = _input_lock_route(tmp_path)
    oversized = replace(selected, projection=replace(selected.projection, size_bytes=offer.max_frame_bytes))
    incoming, outgoing = BytesIO(), BytesIO()
    with pytest.raises(ValueError, match="sizes cannot fit"):
        serve_admitted_input_lock_pipe(incoming, outgoing, offer=offer, selection=oversized, open_reader=acquire)
    with pytest.raises(ValueError, match="sizes cannot fit"):
        SelectedInputLockPipeClient(incoming, outgoing, offer=offer, selection=oversized)
    assert created == [] and not outgoing.getvalue()


def test_input_lock_revalidates_actual_owner_on_every_read_and_refusal_is_typed(tmp_path):
    from echelon_forge_sdk.client.process_read import SelectedInputLockPipeClient
    from echelon_forge_sdk.contracts.consumer_host import ConsumerRefusal, ConsumerRefusalReason

    selected, projection, _, offer, acquire, created = _input_lock_route(tmp_path)
    def changed_owner():
        owner = acquire()
        original = owner.read
        def read():
            result = original()
            projection.write_bytes(b"changed")
            return result
        owner.read = read
        return owner

    raw = _input_lock_exchange(selected, offer, changed_owner, frame(1, "read", {}), frame(2, "read", {}), frame(3, "close", {}))
    client = SelectedInputLockPipeClient(BytesIO(raw), BytesIO(), offer=offer, selection=selected)
    assert selected.projection.matches(client.read().projection)
    with pytest.raises(ConsumerRefusal) as refused:
        client.read()
    assert refused.value.reason is ConsumerRefusalReason.OWNER_REFUSED
    assert not refused.value.diagnostic
    client.close()
    assert created[0].closed


@pytest.mark.parametrize("damage", ["pin", "extra_metadata", "invalid_encoding", "foreign_sequence"])
def test_input_lock_client_never_accepts_unverified_peer_bytes(tmp_path, damage):
    import base64
    from echelon_forge_sdk.client.process_read import SelectedInputLockPipeClient

    selected, _, _, offer, acquire, _ = _input_lock_route(tmp_path)
    raw = BytesIO(_input_lock_exchange(selected, offer, acquire, frame(1, "read", {}), frame(2, "close", {})))
    first, second = read_frame(raw, offer.max_frame_bytes), read_frame(raw, offer.max_frame_bytes)
    if damage == "pin":
        second["body"]["projection_b64"] = base64.b64encode(b"x" * selected.projection.size_bytes).decode("ascii")
    elif damage == "extra_metadata":
        second["body"]["declared_status"] = "completed"
    elif damage == "invalid_encoding":
        second["body"]["native_input_lock_b64"] = "*" * len(second["body"]["native_input_lock_b64"])
    else:
        second["sequence"] = 2
    client = SelectedInputLockPipeClient(_requests(first, second), BytesIO(), offer=offer, selection=selected)
    with pytest.raises(PipeProtocolError):
        client.read()
    assert client.closed


@pytest.mark.parametrize("case", ["success", "wrong_pin", "wrong_selection"])
def test_actual_input_lock_tls_route_reuses_verified_peer_admission(tmp_path, case):
    from concurrent.futures import ThreadPoolExecutor
    from dataclasses import replace
    import socket
    from echelon_forge_sdk.client.process_tls import SelectedInputLockTLSClient
    from echelon_forge_sdk.contracts.consumer_host import ConsumerRefusal
    from echelon_forge_sdk.contracts.consumer_tls import PinnedTLSPeer
    from python.simulation.consumer_process_tls import serve_selected_input_lock_tls
    from tests.runtime.bindings.consumer_process_probe import _tls_context, _tls_pin

    selected, projection, native, offer, acquire, created = _input_lock_route(tmp_path)
    a, b = socket.socketpair()
    with a, b, ThreadPoolExecutor(max_workers=1) as executor:
        a.settimeout(5); b.settimeout(5)
        future = executor.submit(serve_selected_input_lock_tls, a, context=_tls_context("server"),
                                 peer=_tls_pin("client") if case != "wrong_pin" else PinnedTLSPeer("0"*64),
                                 offer=offer, selection=selected, open_reader=acquire, request_timeout_seconds=5)
        def connect():
            return SelectedInputLockTLSClient(b, context=_tls_context("client"), server_hostname="localhost",
                                              peer=_tls_pin("server"), offer=offer,
                                              selection=selected if case != "wrong_selection" else replace(selected, source_ref="other"),
                                              request_timeout_seconds=5)
        if case == "success":
            client = connect()
            data = client.read()
            assert data.projection == projection.read_bytes() and data.native_input_lock == native.read_bytes()
            client.close()
            future.result(timeout=5)
            assert len(created) == 1 and created[0].closed
        else:
            with pytest.raises((OSError, PipeProtocolError, ConsumerRefusal)):
                connect()
            if case == "wrong_pin":
                with pytest.raises((OSError, PipeProtocolError)):
                    future.result(timeout=5)
            else:
                future.result(timeout=5)
            assert created == []


@pytest.mark.parametrize("profile", ["input-lock", "input-lock-binary"])
def test_real_independent_sdk_only_input_lock_process_and_actual_tls(tmp_path, profile):
    import json
    from tests.runtime.bindings.consumer_process_probe import exercise_input_lock_tls

    note = "source α" if profile == "input-lock" else "source α" * 1200
    selected, projection, native, _, _, _ = _input_lock_route(tmp_path, note=note)
    shutil.copyfile(projection, tmp_path / "selected-input-lock-projection.json")
    shutil.copyfile(native, tmp_path / "selected-input-lock-native.json")
    facts = {"lock_source": selected.source_ref,
             "projection": [selected.projection.pin.digest, selected.projection.size_bytes],
             "native": [selected.native_input_lock.pin.digest, selected.native_input_lock.size_bytes]}
    root = Path(__file__).resolve().parents[3]
    helper = Path(__file__).with_name("consumer_process_probe.py").resolve()
    sdk_only = tmp_path / "sdk-only"
    shutil.copytree(root / "echelon_forge_sdk", sdk_only / "echelon_forge_sdk",
                    ignore=shutil.ignore_patterns("__pycache__"))
    server = """
import json, runpy, pathlib, sys
sys.path.insert(0, sys.argv[1])
probe = runpy.run_path(sys.argv[2])
probe['serve_input_lock'](sys.stdin.buffer, sys.stdout.buffer, json.loads(sys.argv[3]), pathlib.Path.cwd(), sys.argv[4])
"""
    command = [sys.executable, "-I", "-S", "-c", server, str(root), str(helper), json.dumps(facts), profile]
    client = """
import importlib.util, json, pathlib, runpy, sys
sys.path.insert(0, sys.argv[1])
assert importlib.util.find_spec('python') is None and importlib.util.find_spec('ef_py') is None
probe = runpy.run_path(sys.argv[2])
result = probe['exercise_client'](sys.argv[5:], pathlib.Path.cwd(), sys.argv[4], input_lock_facts=json.loads(sys.argv[3]))
assert result['actual_input_lock_over_private_pipe'] == 'passed'
assert not any(name.split('.')[0] in ('python', 'ef_py') for name in sys.modules)
"""
    subprocess.run([sys.executable, "-I", "-S", "-c", client, str(sdk_only), str(helper), json.dumps(facts), profile, *command],
                   cwd=tmp_path, check=True, capture_output=True, timeout=30)
    flag = "actual_selected_input_lock_binary_tls_route" if profile == "input-lock-binary" else "actual_selected_input_lock_tls_route"
    assert exercise_input_lock_tls(facts, tmp_path, profile)[flag] == "passed"


def _bulk_input_lock_route(tmp_path):
    from echelon_forge_sdk.contracts.consumer_process import input_lock_bulk_pipe_offer
    selected, projection, native, _, acquire, created = _input_lock_route(tmp_path, note="neutral sample " * 500)
    assert selected.projection.size_bytes > 1024
    offer = input_lock_bulk_pipe_offer(1024, selected.projection.size_bytes + selected.native_input_lock.size_bytes)
    return selected, projection, native, offer, acquire, created


def test_bulk_artifacts_multiple_chunks_fit_independent_aggregate_budget(tmp_path):
    from echelon_forge_sdk.client.process_read import SelectedInputLockPipeClient
    from echelon_forge_sdk.contracts.consumer_process import input_lock_handshake, input_lock_pipe_offer

    selected, projection, native, offer, acquire, created = _bulk_input_lock_route(tmp_path)
    with pytest.raises(ValueError, match="sizes cannot fit"):
        input_lock_handshake(input_lock_pipe_offer(offer.max_frame_bytes), selected)
    raw = _input_lock_exchange(selected, offer, acquire, frame(1, "read", {}), frame(2, "read", {}), frame(3, "close", {}))
    client = SelectedInputLockPipeClient(BytesIO(raw), BytesIO(), offer=offer, selection=selected)
    first = client.read()
    assert first.projection == projection.read_bytes() and first.native_input_lock == native.read_bytes()
    assert not hasattr(first, "declared_status") and client.read() == first
    client.close()
    assert client.closed and len(created) == 1 and created[0].closed


def test_bulk_one_byte_less_and_profile_mismatch_before_acquisition(tmp_path):
    from dataclasses import replace
    from echelon_forge_sdk.client.process_read import SelectedInputLockPipeClient
    from echelon_forge_sdk.contracts.consumer_process import input_lock_handshake
    from python.simulation.consumer_process import serve_admitted_input_lock_pipe

    selected, _, _, offer, acquire, created = _bulk_input_lock_route(tmp_path)
    too_small = replace(offer, max_payload_bytes=offer.max_payload_bytes - 1)
    incoming, outgoing = BytesIO(), BytesIO()
    with pytest.raises(ValueError, match="aggregate bulk budget"):
        serve_admitted_input_lock_pipe(incoming, outgoing, offer=too_small, selection=selected, open_reader=acquire)
    with pytest.raises(ValueError, match="aggregate bulk budget"):
        SelectedInputLockPipeClient(incoming, outgoing, offer=too_small, selection=selected)
    assert created == [] and not outgoing.getvalue()

    mismatched = input_lock_handshake(offer, selected)
    mismatched["offer"]["payload_profile"] = "ef.consumer.input_lock_artifacts.base64.v1"
    serve_admitted_input_lock_pipe(_requests(frame(0, "select", mismatched)), outgoing,
                                   offer=offer, selection=selected, open_reader=acquire)
    assert created == []
    outgoing.seek(0)
    assert read_frame(outgoing, offer.max_frame_bytes) == frame(0, "refused", {"reason": "unsupported_contract"})


@pytest.mark.parametrize("damage", ["first_pin", "second_pin", "chunk_size", "eof", "metadata"])
def test_bulk_input_lock_rejects_incomplete_or_unverified_artifacts(tmp_path, damage):
    from echelon_forge_sdk.client.process_read import SelectedInputLockPipeClient

    selected, _, _, offer, acquire, _ = _bulk_input_lock_route(tmp_path)
    raw = BytesIO(_input_lock_exchange(selected, offer, acquire, frame(1, "read", {}), frame(2, "close", {})))
    first, second = read_frame(raw, offer.max_frame_bytes), read_frame(raw, offer.max_frame_bytes)
    assert second == frame(1, "reading_binary", {})
    chunks = bytearray(raw.read())
    frame_bytes = offer.max_frame_bytes
    first_size = selected.projection.size_bytes
    second_segment = first_size + 4 * ((first_size + frame_bytes - 1) // frame_bytes)
    if damage == "first_pin":
        chunks[4] ^= 1
    elif damage == "second_pin":
        chunks[second_segment + 4] ^= 1
    elif damage == "chunk_size":
        chunks[:4] = (frame_bytes + 1).to_bytes(4, "big")
    elif damage == "eof":
        chunks = chunks[:second_segment + 5]
    else:
        second["body"] = {"declared_status": "completed"}
    peer = _requests(first, second)
    peer.seek(0, 2)
    peer.write(chunks)
    peer.seek(0)
    client = SelectedInputLockPipeClient(peer, BytesIO(), offer=offer, selection=selected)
    with pytest.raises(PipeProtocolError):
        client.read()
    assert client.closed
