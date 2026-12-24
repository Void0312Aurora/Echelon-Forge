"""Candidate trusted private-pipe framing and exact selected-read contract.

This is not the Remote Host protocol, authentication or owner admission.
Only one explicitly selected service and payload profile can be negotiated.
"""
from __future__ import annotations

import base64
import binascii
import json
import struct
from dataclasses import dataclass
from typing import BinaryIO

from echelon_forge_sdk.composition.identity import (
    encode_ascii_finite_json_bytes,
    reject_duplicate_json_pairs,
)
from echelon_forge_sdk.contracts.consumer_host import ConsumerServiceSelection
from echelon_forge_sdk.contracts.consumer_resources import (
    PRESENTATION_RESOURCE_READ,
    PresentationResourceReading,
    PresentationResourceSelection,
)

PIPE_PROTOCOL = "ef.consumer.selected_read.pipe.v1"
PRESENTATION_RESOURCE_CODEC = "ef.consumer.presentation_resource_read.base64.v1"
MAX_FRAME_BYTES = 8 * 1024 * 1024
MAX_SEQUENCE = 2**53 - 1


class PipeProtocolError(RuntimeError):
    """Protocol/transport failure; never an authoritative Owner outcome."""


@dataclass(frozen=True)
class SelectedPipeOffer:
    """Exact compatibility and per-frame byte limit, not an access grant."""

    service: ConsumerServiceSelection
    payload_profile: str
    max_frame_bytes: int

    def __post_init__(self) -> None:
        if type(self.service) is not ConsumerServiceSelection or (
            type(self.payload_profile) is not str or not self.payload_profile
        ):
            raise ValueError("exact service and payload profile required")
        if type(self.max_frame_bytes) is not int or not 512 <= self.max_frame_bytes <= MAX_FRAME_BYTES:
            raise ValueError("invalid bounded frame size")

    def to_payload(self) -> dict:
        return {
            "family": self.service.family.value,
            "contract_ref": self.service.contract_ref,
            "contract_version": self.service.contract_version,
            "payload_profile": self.payload_profile,
            "max_frame_bytes": self.max_frame_bytes,
        }


def resource_pipe_offer(max_frame_bytes: int) -> SelectedPipeOffer:
    return SelectedPipeOffer(PRESENTATION_RESOURCE_READ, PRESENTATION_RESOURCE_CODEC, max_frame_bytes)


def resource_selection_payload(selection: PresentationResourceSelection) -> dict:
    if type(selection) is not PresentationResourceSelection:
        raise TypeError("exact resource selection required")
    def pin(value):
        return {"profile": value.pin.profile, "digest": value.pin.digest, "size_bytes": value.size_bytes}
    return {
        "key": [selection.key.namespace, selection.key.local_id, selection.key.exact_version],
        "owner_ref": selection.owner_ref,
        "media_type": selection.media_type,
        "format_version": selection.format_version,
        "descriptor": pin(selection.descriptor),
        "content": pin(selection.content),
    }


def resource_handshake(offer: SelectedPipeOffer, selection: PresentationResourceSelection) -> dict:
    if type(offer) is not SelectedPipeOffer or offer != resource_pipe_offer(offer.max_frame_bytes):
        raise ValueError("exact presentation resource pipe offer required")
    payload = resource_selection_payload(selection)
    # No decompression and no allocation based on peer-supplied byte counts.
    # Base64 overhead for the independently expected bytes must fit even
    # before counting the envelope and declared metadata.
    minimum = sum(4 * ((n + 2) // 3) for n in (selection.descriptor.size_bytes, selection.content.size_bytes))
    if minimum >= offer.max_frame_bytes:
        raise ValueError("resource sizes cannot fit the selected frame budget")
    return {"offer": offer.to_payload(), "selection": payload}


def _valid_peer_text(value: object) -> bool:
    if type(value) is not str or not value or value.strip() != value or "\0" in value:
        return False
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


def _resource_reading_matches(reading: PresentationResourceReading, selection: PresentationResourceSelection) -> bool:
    return (
        type(reading) is PresentationResourceReading and reading.selection == selection
        and selection.descriptor.matches(reading.descriptor_bytes) and selection.content.matches(reading.data)
        and _valid_peer_text(reading.declared_source_ref) and _valid_peer_text(reading.declared_license)
    )


def encode_resource_reading(reading: PresentationResourceReading, selection: PresentationResourceSelection) -> dict:
    if not _resource_reading_matches(reading, selection):
        raise PipeProtocolError("owner result differs from independent resource selection")
    return {
        "descriptor_b64": base64.b64encode(reading.descriptor_bytes).decode("ascii"),
        "content_b64": base64.b64encode(reading.data).decode("ascii"),
        "declared_source_ref": reading.declared_source_ref,
        "declared_license": reading.declared_license,
    }


def decode_resource_reading(body: dict, selection: PresentationResourceSelection) -> PresentationResourceReading:
    fields = {"descriptor_b64", "content_b64", "declared_source_ref", "declared_license"}
    if type(body) is not dict or set(body) != fields or any(type(body[k]) is not str for k in fields):
        raise PipeProtocolError("invalid resource reading shape")

    def decode(value: str, size: int) -> bytes:
        if len(value) != 4 * ((size + 2) // 3):
            raise PipeProtocolError("resource transfer size mismatch")
        try:
            raw = base64.b64decode(value, validate=True)
        except (ValueError, binascii.Error) as error:
            raise PipeProtocolError("invalid base64 transfer") from error
        if len(raw) != size or base64.b64encode(raw).decode("ascii") != value:
            raise PipeProtocolError("non-exact resource transfer encoding")
        return raw

    reading = PresentationResourceReading(
        selection, decode(body["descriptor_b64"], selection.descriptor.size_bytes),
        decode(body["content_b64"], selection.content.size_bytes),
        body["declared_source_ref"], body["declared_license"],
    )
    if not _resource_reading_matches(reading, selection):
        raise PipeProtocolError("received resource bytes differ from independent pins")
    return reading


def frame(sequence: int, kind: str, body: dict) -> dict:
    if type(sequence) is not int or not 0 <= sequence <= MAX_SEQUENCE:
        raise PipeProtocolError("invalid sequence")
    if type(kind) is not str or not kind or type(body) is not dict:
        raise PipeProtocolError("invalid envelope")
    return {"protocol": PIPE_PROTOCOL, "sequence": sequence, "kind": kind, "body": body}


def _checked_limit(limit: int) -> None:
    if type(limit) is not int or not 512 <= limit <= MAX_FRAME_BYTES:
        raise ValueError("invalid frame budget")


def _validate_frame(value: object) -> dict:
    if type(value) is not dict or set(value) != {"protocol", "sequence", "kind", "body"}:
        raise PipeProtocolError("unexpected envelope fields")
    if value["protocol"] != PIPE_PROTOCOL:
        raise PipeProtocolError("incompatible pipe generation")
    return frame(value["sequence"], value["kind"], value["body"])


def _receive_exact(stream: BinaryIO, size: int) -> bytes:
    data = bytearray()
    while len(data) < size:
        block = stream.read(size - len(data))
        if type(block) is not bytes or not block:
            raise PipeProtocolError("unexpected pipe EOF")
        if len(block) > size - len(data):
            raise PipeProtocolError("invalid pipe read length")
        data.extend(block)
    return bytes(data)


def read_frame(stream: BinaryIO, limit: int) -> dict:
    """Read one bounded length-prefixed canonical ASCII JSON envelope."""
    _checked_limit(limit)
    try:
        size, = struct.unpack(">I", _receive_exact(stream, 4))
        if not 0 < size <= limit:
            raise PipeProtocolError("frame exceeds selected byte budget")
        raw = _receive_exact(stream, size)
        value = _validate_frame(json.loads(raw.decode("ascii"), object_pairs_hook=reject_duplicate_json_pairs))
        if encode_ascii_finite_json_bytes(value) != raw:
            raise PipeProtocolError("non-exact frame encoding")
        return value
    except (OSError, ValueError, TypeError, RecursionError, OverflowError) as error:
        raise PipeProtocolError("invalid pipe frame") from error


def write_frame(stream: BinaryIO, value: dict, limit: int) -> None:
    """Write one complete frame; do not retry or replay an owner call."""
    _checked_limit(limit)
    try:
        raw = encode_ascii_finite_json_bytes(_validate_frame(value))
        if not 0 < len(raw) <= limit:
            raise PipeProtocolError("frame exceeds selected byte budget")
        data = struct.pack(">I", len(raw)) + raw
        view = memoryview(data)
        while view:
            written = stream.write(view)
            if type(written) is not int or not 0 < written <= len(view):
                raise PipeProtocolError("incomplete pipe write")
            view = view[written:]
        stream.flush()
    except (OSError, ValueError, TypeError, RecursionError, OverflowError) as error:
        raise PipeProtocolError("failed pipe frame") from error
