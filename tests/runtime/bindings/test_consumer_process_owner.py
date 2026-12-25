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
