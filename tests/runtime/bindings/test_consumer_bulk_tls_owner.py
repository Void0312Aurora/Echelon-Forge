"""Real Content Owner, exact binary profile and TLS admission integration."""
from dataclasses import replace
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import socket
import ssl
import struct
from concurrent.futures import ThreadPoolExecutor

import pytest

from echelon_forge_sdk.client.process_read import SelectedResourcePipeClient
from echelon_forge_sdk.client.process_tls import PinnedTLSPeer, SelectedResourceTLSClient
from echelon_forge_sdk.composition.declarations import ContentPin
from echelon_forge_sdk.contracts.consumer_bytes import PinnedByteSelection
from echelon_forge_sdk.contracts.consumer_host import ConsumerRefusal
from echelon_forge_sdk.contracts.consumer_process import (
    PipeProtocolError, frame, read_frame, resource_bulk_pipe_offer, resource_handshake,
    write_frame,
)
from echelon_forge_sdk.contracts.consumer_resources import PRESENTATION_RESOURCE_READ
from python.content.presentation_resource import create_presentation_resource, encode_presentation_resource
from python.simulation.consumer_process import serve_admitted_resource_pipe
from python.simulation.consumer_process_tls import serve_selected_resource_tls
from python.simulation.consumer_resources import PresentationResourceConsumerService
from tests.runtime.bindings.consumer_passive_owner_fixtures import selected_presentation_resource

_FIXTURES = Path(__file__).resolve().parents[2] / "fixtures" / "consumer_tls"


def _resource():
    source, _, _ = selected_presentation_resource()
    data = bytes(range(256)) * 48
    descriptor = encode_presentation_resource(create_presentation_resource(
        data, key=source.key, owner_ref=source.owner_ref, media_type=source.media_type,
        format_version=source.format_version, source_ref="static-source", license="CC0-1.0",
    ))
    def pin(raw):
        return PinnedByteSelection(ContentPin("raw-file-sha256.v1", sha256(raw).hexdigest()), len(raw))
    selection = replace(source, descriptor=pin(descriptor), content=pin(data))
    service = PresentationResourceConsumerService(
        selection, descriptor, data, contract_ref=PRESENTATION_RESOURCE_READ.contract_ref,
        contract_version=PRESENTATION_RESOURCE_READ.contract_version,
        max_descriptor_bytes=4096, max_content_bytes=len(data),
    )
    return selection, descriptor, data, service


def _exchange(selection, offer, service):
    stream = BytesIO()
    for message in (frame(0, "select", resource_handshake(offer, selection)),
                    frame(1, "read", {}), frame(2, "close", {})):
        write_frame(stream, message, offer.max_frame_bytes)
    stream.seek(0)
    output = BytesIO()
    serve_admitted_resource_pipe(stream, output, offer=offer, selection=selection, open_reader=lambda: service)
    assert service.closed
    return output.getvalue()


def test_exact_bulk_roundtrip_beyond_control_budget():
    selection, descriptor, data, service = _resource()
    offer = resource_bulk_pipe_offer(2048, len(descriptor) + len(data))
    raw = _exchange(selection, offer, service)
    client = SelectedResourcePipeClient(BytesIO(raw), BytesIO(), offer=offer, selection=selection)
    reading = client.read()
    assert reading.descriptor_bytes == descriptor and reading.data == data
    client.close()
    assert client.closed
    with pytest.raises((ValueError, PipeProtocolError)):
        resource_handshake(resource_bulk_pipe_offer(2048, len(data)), selection)


@pytest.mark.parametrize("damage", ["truncated", "wrong_chunk_size", "wrong_digest", "source_mismatch", "license_mismatch"])
def test_damaged_bulk_never_returns_partial_result(damage):
    selection, descriptor, data, service = _resource()
    offer = resource_bulk_pipe_offer(2048, len(descriptor) + len(data))
    raw = _exchange(selection, offer, service)
    stream = BytesIO(raw)
    assert read_frame(stream, 2048)["kind"] == "selected"
    control_offset = stream.tell()
    control = read_frame(stream, 2048)
    assert control["kind"] == "reading_binary"
    offset = stream.tell()
    if damage == "truncated":
        raw = raw[:offset + 8]
    elif damage == "wrong_chunk_size":
        raw = raw[:offset] + struct.pack(">I", 4096) + raw[offset+4:]
    elif damage in ("source_mismatch", "license_mismatch"):
        field = "declared_source_ref" if damage == "source_mismatch" else "declared_license"
        control["body"][field] = "syntactically-valid-but-not-descriptor"
        modified = BytesIO()
        write_frame(modified, control, 2048)
        raw = raw[:control_offset] + modified.getvalue() + raw[offset:]
    else:
        raw = raw[:offset+4] + bytes([raw[offset+4] ^ 1]) + raw[offset+5:]
    client = SelectedResourcePipeClient(BytesIO(raw), BytesIO(), offer=offer, selection=selection)
    with pytest.raises(PipeProtocolError):
        client.read()
    assert client.closed


def _context(role):
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER if role == "server" else ssl.PROTOCOL_TLS_CLIENT)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_3
    ctx.verify_mode = ssl.CERT_REQUIRED
    ctx.load_verify_locations(cafile=str(_FIXTURES / "ca.pem"))
    ctx.load_cert_chain(_FIXTURES / f"{role}.pem", _FIXTURES / f"{role}-key.pem")
    return ctx


def _pin(role):
    return PinnedTLSPeer(sha256(ssl.PEM_cert_to_DER_cert((_FIXTURES / f"{role}.pem").read_text())).hexdigest())


@pytest.mark.parametrize("case", ["success", "wrong_client_pin", "wrong_server_pin", "wrong_offer", "wrong_hostname", "unverified_context"])
def test_real_mutual_tls_before_owner_acquisition(case):
    selection, descriptor, data, service = _resource()
    offer = resource_bulk_pipe_offer(2048, len(descriptor) + len(data))
    calls = []
    server_ctx, client_ctx = _context("server"), _context("client")
    a, b = socket.socketpair()
    a.settimeout(4)
    b.settimeout(4)
    def owner():
        calls.append(1)
        return service
    def serve():
        try:
            serve_selected_resource_tls(
                a, context=server_ctx, peer=_pin("client") if case != "wrong_client_pin" else PinnedTLSPeer("0"*64),
                offer=offer, selection=selection, open_reader=owner,
            )
        except (OSError, PipeProtocolError):
            if case not in ("wrong_client_pin", "wrong_server_pin", "wrong_hostname", "unverified_context"):
                raise
    with a, b, ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(serve)
        if case == "success":
            client = SelectedResourceTLSClient(b, context=client_ctx, server_hostname="localhost",
                                               peer=_pin("server"), offer=offer, selection=selection)
            reading = client.read()
            assert reading.data == data
            client.close()
        else:
            if case == "unverified_context":
                client_ctx.check_hostname = False
                client_ctx.verify_mode = ssl.CERT_NONE
            with pytest.raises((OSError, PipeProtocolError, ConsumerRefusal)):
                SelectedResourceTLSClient(
                    b, context=client_ctx, server_hostname="wrong.invalid" if case == "wrong_hostname" else "localhost",
                    peer=_pin("server") if case != "wrong_server_pin" else PinnedTLSPeer("0"*64),
                    offer=offer if case != "wrong_offer" else resource_bulk_pipe_offer(2048, offer.max_payload_bytes+1),
                    selection=selection,
                )
        future.result(timeout=5)
    assert calls == ([1] if case == "success" else [])
    assert service.closed == (case == "success")
    service.close()


def test_tls_rejects_pre_wrapped_socket_and_lower_minimum():
    from echelon_forge_sdk.client.process_tls import open_selected_tls_socket

    server_ctx = _context("server")
    a, b = socket.socketpair()
    with a, b:
        a.settimeout(2)
        with server_ctx.wrap_socket(a, server_side=True, do_handshake_on_connect=False) as prewrapped:
            with pytest.raises(TypeError, match="raw socket"):
                open_selected_tls_socket(prewrapped, server_ctx, _pin("client"), server_side=True)
    a, b = socket.socketpair()
    with a, b:
        a.settimeout(2)
        server_ctx.minimum_version = ssl.TLSVersion.TLSv1_2
        with pytest.raises(PipeProtocolError, match="minimum"):
            open_selected_tls_socket(a, server_ctx, _pin("client"), server_side=True)


def test_tls_read_deadline_covers_all_binary_chunks_and_closes_without_retry(monkeypatch):
    """Actual owner result, fault-injected slow wire; idle time never expires."""
    from time import sleep
    from unittest.mock import Mock

    import python.simulation.consumer_process as server_module
    from echelon_forge_sdk.contracts.consumer_tls import TLSRequestDeadlineExceeded

    selection, descriptor, data, service = _resource()
    offer = resource_bulk_pipe_offer(2048, len(descriptor) + len(data))
    service.read = Mock(wraps=service.read)
    original_write = server_module.write_bulk_resource_reading

    class SlowTransfer:
        def __init__(self, stream):
            self.stream = stream

        def write(self, raw):
            # Delays each prefix/body/chunk by less than the idle timeout, but
            # aggregate time exceeds the client's total read exchange budget.
            sleep(0.05)
            return self.stream.write(raw)

        def flush(self):
            self.stream.flush()

    def write_slow(stream, *args):
        return original_write(SlowTransfer(stream), *args)

    monkeypatch.setattr(server_module, "write_bulk_resource_reading", write_slow)
    a, b = socket.socketpair()
    with a, b, ThreadPoolExecutor(max_workers=1) as pool:
        a.settimeout(3); b.settimeout(3)
        future = pool.submit(
            serve_selected_resource_tls, a, context=_context("server"), peer=_pin("client"),
            offer=offer, selection=selection, open_reader=lambda: service,
        )
        client = SelectedResourceTLSClient(
            b, context=_context("client"), server_hostname="localhost", peer=_pin("server"),
            offer=offer, selection=selection, request_timeout_seconds=0.35,
        )
        with pytest.raises(TLSRequestDeadlineExceeded):
            client.read()
        assert client.closed
        # A timed-out detached read reveals neither result nor retry authority.
        with pytest.raises(ConsumerRefusal) as err:
            client.read()
        assert err.value.reason.value == "local_access_closed"
        client.close()
        with pytest.raises((OSError, PipeProtocolError)):
            future.result(timeout=4)
    assert service.read.call_count == 1 and service.closed


@pytest.mark.parametrize("seconds", [False, 0, -1, float("inf"), float("nan"), "1", 90000])
def test_invalid_tls_request_timeout_refused_before_connection_or_owner(seconds):
    from echelon_forge_sdk.contracts.consumer_tls import validate_tls_request_timeout
    with pytest.raises(ValueError, match="request timeout"):
        validate_tls_request_timeout(seconds)


@pytest.mark.parametrize("profile", ["base64", "binary"])
def test_deadline_budget_resets_per_completed_exchange(profile, monkeypatch):
    """Both existing wire profiles continue across independent request budgets."""
    from time import sleep
    from echelon_forge_sdk.contracts.consumer_process import resource_pipe_offer

    selection, descriptor, data, service = _resource()
    offer = (
        resource_bulk_pipe_offer(2048, len(descriptor) + len(data))
        if profile == "binary" else resource_pipe_offer(65536)
    )
    read = service.read

    def slower_read():
        sleep(0.55)
        return read()

    monkeypatch.setattr(service, "read", slower_read)
    a, b = socket.socketpair()
    with a, b, ThreadPoolExecutor(max_workers=1) as worker:
        a.settimeout(3); b.settimeout(3)
        future = worker.submit(
            serve_selected_resource_tls, a, context=_context("server"), peer=_pin("client"),
            offer=offer, selection=selection, open_reader=lambda: service, request_timeout_seconds=0.9,
        )
        client = SelectedResourceTLSClient(
            b, context=_context("client"), server_hostname="localhost", peer=_pin("server"),
            offer=offer, selection=selection, request_timeout_seconds=0.9,
        )
        # Total time exceeds either single exchange budget, proving reset.
        assert client.read().data == data and client.read().data == data
        client.close()
        future.result(timeout=3)
    assert client.closed and service.closed


@pytest.mark.parametrize("profile", ["base64", "binary"])
def test_verified_tls_peer_cannot_override_metadata_from_exact_pinned_descriptor(profile, monkeypatch):
    """Authenticated transport does not license contradictory resource metadata."""
    import echelon_forge_sdk.contracts.consumer_process as wire
    import python.simulation.consumer_process as server_module
    from echelon_forge_sdk.contracts.consumer_process import resource_pipe_offer

    selection, descriptor, data, service = _resource()
    offer = (
        resource_bulk_pipe_offer(2048, len(descriptor) + len(data))
        if profile == "binary" else resource_pipe_offer(65536)
    )

    if profile == "binary":
        original_write = wire.write_frame

        def alter_metadata(stream, value, limit):
            if value["kind"] == "reading_binary":
                value = {**value, "body": {**value["body"], "declared_source_ref": "different-valid-source"}}
            return original_write(stream, value, limit)

        monkeypatch.setattr(wire, "write_frame", alter_metadata)
    else:
        original_encode = server_module.encode_resource_reading

        def alter_metadata(reading, expected):
            return {**original_encode(reading, expected), "declared_license": "different-valid-license"}

        monkeypatch.setattr(server_module, "encode_resource_reading", alter_metadata)

    a, b = socket.socketpair()
    with a, b, ThreadPoolExecutor(max_workers=1) as pool:
        a.settimeout(3); b.settimeout(3)
        future = pool.submit(
            serve_selected_resource_tls, a, context=_context("server"), peer=_pin("client"),
            offer=offer, selection=selection, open_reader=lambda: service,
        )
        client = SelectedResourceTLSClient(
            b, context=_context("client"), server_hostname="localhost", peer=_pin("server"),
            offer=offer, selection=selection, request_timeout_seconds=2,
        )
        with pytest.raises(PipeProtocolError, match="metadata differs"):
            client.read()
        assert client.closed
        with pytest.raises((OSError, PipeProtocolError)):
            future.result(timeout=3)
    assert service.closed


def test_binary_writer_refuses_inconsistent_owner_metadata_before_any_reading_bytes():
    from echelon_forge_sdk.contracts.consumer_process import write_bulk_resource_reading

    selection, descriptor, data, service = _resource()
    try:
        reading = replace(service.read(), declared_license="different-valid-license")
        output = BytesIO()
        with pytest.raises(PipeProtocolError, match="metadata differs"):
            write_bulk_resource_reading(
                output, 1, reading, selection, resource_bulk_pipe_offer(2048, len(descriptor) + len(data)),
            )
        assert output.getvalue() == b""
    finally:
        service.close()
