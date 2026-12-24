"""Exact candidate pipe framing and passive SDK-only client boundaries."""
from dataclasses import replace
from io import BytesIO
import struct

import pytest

from echelon_forge_sdk.client.process_read import SelectedResourcePipeClient
from echelon_forge_sdk.composition.byte_facts import raw_sha256
from echelon_forge_sdk.composition.declarations import ContentPin, DeclarationKey
from echelon_forge_sdk.contracts.consumer_bytes import PinnedByteSelection
from echelon_forge_sdk.contracts.consumer_host import ConsumerRefusal, ConsumerRefusalReason
from echelon_forge_sdk.contracts.consumer_process import (
    MAX_FRAME_BYTES, PipeProtocolError, decode_resource_reading, encode_resource_reading, frame,
    read_frame, resource_handshake, resource_pipe_offer, write_frame,
)
from echelon_forge_sdk.contracts.consumer_resources import PresentationResourceReading, PresentationResourceSelection


def _selection():
    def pin(raw):
        return PinnedByteSelection(ContentPin("raw-file-sha256.v1", raw_sha256(raw)), len(raw))
    return PresentationResourceSelection(DeclarationKey("test.namespace", "value", "1"), "owner", "text/plain", "1",
                                         pin(b"exact descriptor"), pin(b"exact value"))


def _frame_bytes(*frames, limit=4096):
    stream = BytesIO()
    for value in frames:
        write_frame(stream, value, limit)
    stream.seek(0)
    return stream


def test_frame_exact_and_budgeted(monkeypatch):
    message = frame(0, "select", {"exact": "unicode Ω"})
    stream = _frame_bytes(message, limit=512)
    assert read_frame(stream, 512) == message and stream.read() == b""
    for invalid in (True, -1, 511, MAX_FRAME_BYTES+1):
        with pytest.raises(ValueError):
            resource_pipe_offer(invalid)
    with pytest.raises(PipeProtocolError):
        write_frame(BytesIO(), frame(1, "reading", {"data": "x" * 512}), 512)


@pytest.mark.parametrize("raw", [
    b'{"body":{},"kind":"read","protocol":"other","sequence":0}',
    b'{"body":{},"kind":"read","protocol":"ef.consumer.selected_read.pipe.v1","sequence":true}',
    b'{"body":{},"kind":"read","protocol":"ef.consumer.selected_read.pipe.v1","sequence":0,"extra":1}',
    b'{"body":{},"kind":"read","protocol":"ef.consumer.selected_read.pipe.v1","sequence":0,"sequence":0}',
    b'{"body":{"x":NaN},"kind":"read","protocol":"ef.consumer.selected_read.pipe.v1","sequence":0}',
    b' {"body":{},"kind":"read","protocol":"ef.consumer.selected_read.pipe.v1","sequence":0}',
    b'{"body":[],"kind":"read","protocol":"ef.consumer.selected_read.pipe.v1","sequence":0}',
    b'\xff',
])
def test_frame_rejects_nonexact_shape(raw):
    with pytest.raises(PipeProtocolError):
        read_frame(BytesIO(struct.pack(">I", len(raw)) + raw), 512)


def test_frame_truncation_and_oversize_do_not_read_body():
    stream = BytesIO(struct.pack(">I", 513) + b"untouched")
    with pytest.raises(PipeProtocolError):
        read_frame(stream, 512)
    assert stream.tell() == 4
    for raw in (b"", b"abc", struct.pack(">I", 0), struct.pack(">I", 12) + b"short"):
        with pytest.raises(PipeProtocolError):
            read_frame(BytesIO(raw), 512)


def test_partial_binary_reads_and_writes():
    class SmallReads(BytesIO):
        def read(self, n=-1):
            return super().read(min(2, n))
    class SmallWrites(BytesIO):
        def write(self, data):
            return super().write(data[:3])
    out = SmallWrites()
    value = frame(0, "select", {})
    write_frame(out, value, 512)
    assert read_frame(SmallReads(out.getvalue()), 512) == value


def test_pinned_payload_roundtrip_and_strict_resource_byte_checks():
    selection = _selection()
    reading = PresentationResourceReading(selection, b"exact descriptor", b"exact value", "source", "license")
    payload = encode_resource_reading(reading, selection)
    assert decode_resource_reading(payload, selection) == reading
    for changes in (
        {"content_b64": "Z" * len(payload["content_b64"])},
        {"content_b64": payload["content_b64"] + " "},
        {"descriptor_b64": "bad"},
        {"declared_source_ref": "\ud800"},
        {"declared_license": ""},
        {"extra": "bad"},
    ):
        with pytest.raises(PipeProtocolError):
            decode_resource_reading({**payload, **changes}, selection)
    with pytest.raises(PipeProtocolError):
        encode_resource_reading(replace(reading, data=b"bad"), selection)


def test_client_correlated_read_refusal_and_close_without_retry():
    selection = _selection()
    offer = resource_pipe_offer(4096)
    expected = resource_handshake(offer, selection)
    reading = PresentationResourceReading(selection, b"exact descriptor", b"exact value", "source", "license")
    incoming = _frame_bytes(frame(0, "selected", expected),
                            frame(1, "refused", {"reason": ConsumerRefusalReason.OWNER_REFUSED.value}),
                            frame(2, "reading", encode_resource_reading(reading, selection)), frame(3, "closed", {}))
    outgoing = BytesIO()
    client = SelectedResourcePipeClient(incoming, outgoing, offer=offer, selection=selection)
    with pytest.raises(ConsumerRefusal) as error:
        client.read()
    assert error.value.reason is ConsumerRefusalReason.OWNER_REFUSED and not error.value.diagnostic
    assert not client.closed and client.read() == reading
    client.close()
    client.close()
    outgoing.seek(0)
    assert [read_frame(outgoing, 4096)["kind"] for _ in range(4)] == ["select", "read", "read", "close"]
    assert outgoing.read() == b""


@pytest.mark.parametrize("bad", ["sequence", "kind", "pin", "refusal", "eof"])
def test_client_fault_closes_and_does_not_resubmit(bad):
    selection = _selection()
    offer = resource_pipe_offer(4096)
    reading = PresentationResourceReading(selection, b"exact descriptor", b"exact value", "source", "license")
    payload = encode_resource_reading(reading, selection)
    response = {
        "sequence": frame(2, "reading", payload),
        "kind": frame(1, "closed", {}),
        "pin": frame(1, "reading", {**payload, "content_b64": "Z" * len(payload["content_b64"])}),
        "refusal": frame(1, "refused", {"reason": "owner_refused", "diagnostic": "private"}),
        "eof": None,
    }[bad]
    incoming = _frame_bytes(frame(0, "selected", resource_handshake(offer, selection)),
                            *([response] if response else []))
    outgoing = BytesIO()
    client = SelectedResourcePipeClient(incoming, outgoing, offer=offer, selection=selection)
    with pytest.raises(PipeProtocolError):
        client.read()
    assert client.closed
    client.close()
    with pytest.raises(ConsumerRefusal) as error:
        client.read()
    assert error.value.reason is ConsumerRefusalReason.LOCAL_ACCESS_CLOSED
    outgoing.seek(0)
    assert [read_frame(outgoing, 4096)["kind"] for _ in range(2)] == ["select", "read"]
    assert outgoing.read() == b""
