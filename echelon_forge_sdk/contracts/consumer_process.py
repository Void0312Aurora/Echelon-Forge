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
from echelon_forge_sdk.contracts.consumer_host import ConsumerServiceSelection, LocalOwnerServiceSelection
from echelon_forge_sdk.contracts.consumer_evidence import (
    INPUT_LOCK_EVIDENCE_V2_SERVICE, InputLockArtifactBytes, InputLockEvidenceSelectionV2,
)
from echelon_forge_sdk.contracts.consumer_resources import (
    PRESENTATION_RESOURCE_READ,
    PresentationResourceReading,
    PresentationResourceSelection,
    read_selected_presentation_resource,
)

PIPE_PROTOCOL = "ef.consumer.selected_read.pipe.v1"
INPUT_LOCK_ARTIFACT_CODEC = "ef.consumer.input_lock_artifacts.base64.v1"
INPUT_LOCK_ARTIFACT_BULK_CODEC = "ef.consumer.input_lock_artifacts.binary_chunks.v1"
PRESENTATION_RESOURCE_CODEC = "ef.consumer.presentation_resource_read.base64.v1"
PRESENTATION_RESOURCE_BULK_CODEC = "ef.consumer.presentation_resource_read.binary_chunks.v1"
MAX_FRAME_BYTES = 8 * 1024 * 1024
MAX_BULK_BYTES = 64 * 1024 * 1024
MAX_SEQUENCE = 2**53 - 1


class PipeProtocolError(RuntimeError):
    """Protocol/transport failure; never an authoritative Owner outcome."""


@dataclass(frozen=True)
class SelectedPipeOffer:
    """Exact compatibility and per-frame byte limit, not an access grant."""

    service: ConsumerServiceSelection
    payload_profile: str
    max_frame_bytes: int
    max_payload_bytes: int | None = None

    def __post_init__(self) -> None:
        if type(self.service) is not ConsumerServiceSelection or (
            type(self.payload_profile) is not str or not self.payload_profile
        ):
            raise ValueError("exact service and payload profile required")
        if type(self.max_frame_bytes) is not int or not 512 <= self.max_frame_bytes <= MAX_FRAME_BYTES:
            raise ValueError("invalid bounded frame size")
        if self.payload_profile in (PRESENTATION_RESOURCE_BULK_CODEC, INPUT_LOCK_ARTIFACT_BULK_CODEC):
            if type(self.max_payload_bytes) is not int or not 0 < self.max_payload_bytes <= MAX_BULK_BYTES:
                raise ValueError("invalid aggregate bulk budget")
        elif self.max_payload_bytes is not None:
            raise ValueError("aggregate budget is only defined for the binary-chunk profile")

    def to_payload(self) -> dict:
        payload = {
            "family": self.service.family.value,
            "contract_ref": self.service.contract_ref,
            "contract_version": self.service.contract_version,
            "payload_profile": self.payload_profile,
            "max_frame_bytes": self.max_frame_bytes,
        }
        if self.max_payload_bytes is not None:
            payload["max_payload_bytes"] = self.max_payload_bytes
        return payload


def resource_pipe_offer(max_frame_bytes: int) -> SelectedPipeOffer:
    return SelectedPipeOffer(PRESENTATION_RESOURCE_READ, PRESENTATION_RESOURCE_CODEC, max_frame_bytes)


def resource_bulk_pipe_offer(max_frame_bytes: int, max_payload_bytes: int) -> SelectedPipeOffer:
    """Exact chunk limits and aggregate independent read byte budget."""
    return SelectedPipeOffer(PRESENTATION_RESOURCE_READ, PRESENTATION_RESOURCE_BULK_CODEC,
                             max_frame_bytes, max_payload_bytes)


def input_lock_pipe_offer(max_frame_bytes: int) -> SelectedPipeOffer:
    """Exactly one bounded, preselected InputLock artifact pair."""
    return SelectedPipeOffer(INPUT_LOCK_EVIDENCE_V2_SERVICE, INPUT_LOCK_ARTIFACT_CODEC, max_frame_bytes)


def input_lock_bulk_pipe_offer(max_frame_bytes: int, max_payload_bytes: int) -> SelectedPipeOffer:
    """Exact bounded binary chunks and aggregate preselected artifact bytes."""
    return SelectedPipeOffer(INPUT_LOCK_EVIDENCE_V2_SERVICE, INPUT_LOCK_ARTIFACT_BULK_CODEC,
                             max_frame_bytes, max_payload_bytes)


def _pin_payload(value) -> dict:
    return {"profile": value.pin.profile, "digest": value.pin.digest, "size_bytes": value.size_bytes}


def input_lock_handshake(offer: SelectedPipeOffer, selection: InputLockEvidenceSelectionV2) -> dict:
    """No path, publisher assertion or execution status is accepted on the wire."""
    if type(offer) is not SelectedPipeOffer:
        raise ValueError("exact InputLock artifact pipe offer required")
    if type(selection) is not InputLockEvidenceSelectionV2:
        raise TypeError("exact InputLock artifact selection required")
    sizes = (selection.projection.size_bytes, selection.native_input_lock.size_bytes)
    if offer.payload_profile == INPUT_LOCK_ARTIFACT_BULK_CODEC:
        if offer != input_lock_bulk_pipe_offer(offer.max_frame_bytes, offer.max_payload_bytes):
            raise ValueError("exact binary InputLock artifact pipe offer required")
        if sum(sizes) > offer.max_payload_bytes:
            raise ValueError("InputLock artifact sizes exceed aggregate bulk budget")
    else:
        if offer != input_lock_pipe_offer(offer.max_frame_bytes):
            raise ValueError("exact InputLock artifact pipe offer required")
        # Exact worst-case ASCII envelope size before any actual owner acquisition.
        data_size = sum(4 * ((size + 2) // 3) for size in sizes)
        empty = frame(MAX_SEQUENCE, "reading", {"projection_b64": "", "native_input_lock_b64": ""})
        if data_size + len(encode_ascii_finite_json_bytes(empty)) > offer.max_frame_bytes:
            raise ValueError("InputLock artifact sizes cannot fit selected frame budget")
    payload = {"offer": offer.to_payload(), "selection": {
        "source_ref": selection.source_ref,
        "projection": _pin_payload(selection.projection),
        "native_input_lock": _pin_payload(selection.native_input_lock),
    }}
    if max(len(encode_ascii_finite_json_bytes(frame(0, kind, payload))) for kind in ("select", "selected")) > offer.max_frame_bytes:
        raise ValueError("InputLock selection exceeds selected frame budget")
    return payload


def _verify_input_lock_artifacts(artifacts: InputLockArtifactBytes, selection: InputLockEvidenceSelectionV2) -> None:
    if type(artifacts) is not InputLockArtifactBytes or artifacts.selection != selection:
        raise PipeProtocolError("InputLock artifact result differs from independent selection")
    if not selection.projection.matches(artifacts.projection) or not selection.native_input_lock.matches(artifacts.native_input_lock):
        raise PipeProtocolError("InputLock artifact result differs from exact pins")


def encode_input_lock_artifacts(artifacts: InputLockArtifactBytes, selection: InputLockEvidenceSelectionV2) -> dict:
    _verify_input_lock_artifacts(artifacts, selection)
    return {"projection_b64": base64.b64encode(artifacts.projection).decode("ascii"),
            "native_input_lock_b64": base64.b64encode(artifacts.native_input_lock).decode("ascii")}


def decode_input_lock_artifacts(body: dict, selection: InputLockEvidenceSelectionV2) -> InputLockArtifactBytes:
    if type(body) is not dict or set(body) != {"projection_b64", "native_input_lock_b64"}:
        raise PipeProtocolError("invalid InputLock artifact reading shape")
    try:
        return InputLockArtifactBytes(
            selection, _decode_exact_base64(body["projection_b64"], selection.projection.size_bytes),
            _decode_exact_base64(body["native_input_lock_b64"], selection.native_input_lock.size_bytes),
        )
    except (TypeError, ValueError) as error:
        raise PipeProtocolError("InputLock artifact bytes differ from independent pins") from error


def resource_selection_payload(selection: PresentationResourceSelection) -> dict:
    if type(selection) is not PresentationResourceSelection:
        raise TypeError("exact resource selection required")
    return {
        "key": [selection.key.namespace, selection.key.local_id, selection.key.exact_version],
        "owner_ref": selection.owner_ref,
        "media_type": selection.media_type,
        "format_version": selection.format_version,
        "descriptor": _pin_payload(selection.descriptor),
        "content": _pin_payload(selection.content),
    }


def resource_handshake(offer: SelectedPipeOffer, selection: PresentationResourceSelection) -> dict:
    if type(offer) is not SelectedPipeOffer:
        raise ValueError("exact presentation resource pipe offer required")
    payload = resource_selection_payload(selection)
    sizes = (selection.descriptor.size_bytes, selection.content.size_bytes)
    if offer.payload_profile == PRESENTATION_RESOURCE_BULK_CODEC:
        if offer != resource_bulk_pipe_offer(offer.max_frame_bytes, offer.max_payload_bytes):
            raise ValueError("exact binary resource pipe offer required")
        if sum(sizes) > offer.max_payload_bytes:
            raise ValueError("resource sizes exceed aggregate bulk budget")
    else:
        if offer != resource_pipe_offer(offer.max_frame_bytes):
            raise ValueError("exact presentation resource pipe offer required")
        # Base64 overhead must fit even before the envelope and metadata.
        if sum(4 * ((n + 2) // 3) for n in sizes) >= offer.max_frame_bytes:
            raise ValueError("resource sizes cannot fit the selected frame budget")
    return {"offer": offer.to_payload(), "selection": payload}


MAX_SCOPED_HANDSHAKE_BYTES = 16 * 1024
SCOPED_RESOURCE_PROFILE = "ef.consumer.selected_resource.scope.v1"


@dataclass(frozen=True)
class ScopedResourceTLSSelection:
    """Independent exact Host scope, resource pins and transport offer.

    This detached selector is never a grant, and no host or resource lookup
    happens on the client. The server separately admits its verified peer.
    """

    scope: LocalOwnerServiceSelection
    resource: PresentationResourceSelection
    offer: SelectedPipeOffer

    def __post_init__(self) -> None:
        if (type(self.scope) is not LocalOwnerServiceSelection or type(self.offer) is not SelectedPipeOffer
                or type(self.resource) is not PresentationResourceSelection or self.scope.selection != self.offer.service):
            raise ValueError("scoped selector must match exact service offer")
        expected = self.to_payload()
        size = len(encode_ascii_finite_json_bytes(frame(0, "select_scoped", expected)))
        if size > min(self.offer.max_frame_bytes, MAX_SCOPED_HANDSHAKE_BYTES):
            raise ValueError("scope handshake exceeds selected budget")

    def to_payload(self) -> dict:
        return {
            "admission_profile": SCOPED_RESOURCE_PROFILE,
            "scope": {
                "host_incarnation": str(self.scope.scope.host_incarnation),
                "owner_scope_id": str(self.scope.scope.owner_scope_id),
            },
            **resource_handshake(self.offer, self.resource),
        }


def _valid_peer_text(value: object) -> bool:
    if type(value) is not str or not value or value.strip() != value or "\0" in value:
        return False
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


def _verified_wire_reading(
    reading: PresentationResourceReading, selection: PresentationResourceSelection,
) -> PresentationResourceReading:
    if (
        type(reading) is not PresentationResourceReading
        or type(selection) is not PresentationResourceSelection
        or reading.selection != selection
    ):
        raise PipeProtocolError("resource result differs from independent selection")
    try:
        verified = read_selected_presentation_resource(
            selection, reading.descriptor_bytes, reading.data,
            max_descriptor_bytes=selection.descriptor.size_bytes,
            max_content_bytes=selection.content.size_bytes,
        )
    except (TypeError, ValueError) as error:
        raise PipeProtocolError("resource bytes differ from independently selected Content contract") from error
    # The duplicate wire metadata is retained for compatibility, but it may
    # neither override nor contradict the actual pinned Content descriptor.
    if (
        type(reading.declared_source_ref) is not str or type(reading.declared_license) is not str
        or reading.declared_source_ref != verified.declared_source_ref
        or reading.declared_license != verified.declared_license
    ):
        raise PipeProtocolError("resource metadata differs from verified descriptor")
    return verified


def encode_resource_reading(reading: PresentationResourceReading, selection: PresentationResourceSelection) -> dict:
    reading = _verified_wire_reading(reading, selection)
    return {
        "descriptor_b64": base64.b64encode(reading.descriptor_bytes).decode("ascii"),
        "content_b64": base64.b64encode(reading.data).decode("ascii"),
        "declared_source_ref": reading.declared_source_ref,
        "declared_license": reading.declared_license,
    }


def _decode_exact_base64(value: object, size: int) -> bytes:
    if type(value) is not str or len(value) != 4 * ((size + 2) // 3):
        raise PipeProtocolError("resource transfer size mismatch")
    try:
        raw = base64.b64decode(value, validate=True)
    except (ValueError, binascii.Error) as error:
        raise PipeProtocolError("invalid base64 transfer") from error
    if len(raw) != size or base64.b64encode(raw).decode("ascii") != value:
        raise PipeProtocolError("non-exact resource transfer encoding")
    return raw



def decode_resource_reading(body: dict, selection: PresentationResourceSelection) -> PresentationResourceReading:
    fields = {"descriptor_b64", "content_b64", "declared_source_ref", "declared_license"}
    if type(body) is not dict or set(body) != fields or any(type(body[k]) is not str for k in fields):
        raise PipeProtocolError("invalid resource reading shape")

    reading = PresentationResourceReading(
        selection, _decode_exact_base64(body["descriptor_b64"], selection.descriptor.size_bytes),
        _decode_exact_base64(body["content_b64"], selection.content.size_bytes),
        body["declared_source_ref"], body["declared_license"],
    )
    return _verified_wire_reading(reading, selection)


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
        _write_all(stream, struct.pack(">I", len(raw)))
        _write_all(stream, raw)
        stream.flush()
    except (OSError, ValueError, TypeError, RecursionError, OverflowError) as error:
        raise PipeProtocolError("failed pipe frame") from error



def _write_all(stream: BinaryIO, raw: bytes | memoryview) -> None:
    view = memoryview(raw)
    while view:
        written = stream.write(view)
        if type(written) is not int or not 0 < written <= len(view):
            raise PipeProtocolError("incomplete pipe write")
        view = view[written:]


def _write_binary_segment(stream: BinaryIO, raw: bytes, limit: int) -> None:
    for offset in range(0, len(raw), limit):
        chunk = memoryview(raw)[offset:offset + limit]
        _write_all(stream, struct.pack(">I", len(chunk)))
        _write_all(stream, chunk)


def _read_binary_segment(stream: BinaryIO, size: int, limit: int) -> bytes:
    result = bytearray()
    while len(result) < size:
        expected = min(limit, size - len(result))
        actual, = struct.unpack(">I", _receive_exact(stream, 4))
        if actual != expected:
            raise PipeProtocolError("non-exact binary chunk length")
        result.extend(_receive_exact(stream, expected))
    return bytes(result)


def _write_binary_segments(stream: BinaryIO, chunks: tuple[bytes, ...], limit: int) -> None:
    try:
        for raw in chunks:
            _write_binary_segment(stream, raw, limit)
        stream.flush()
    except (OSError, ValueError, TypeError, OverflowError) as error:
        raise PipeProtocolError("failed binary transfer") from error


def _read_binary_segments(stream: BinaryIO, sizes: tuple[int, ...], limit: int) -> tuple[bytes, ...]:
    try:
        return tuple(_read_binary_segment(stream, size, limit) for size in sizes)
    except (OSError, ValueError, TypeError, OverflowError) as error:
        raise PipeProtocolError("invalid binary transfer") from error


def write_bulk_input_lock_artifacts(
    stream: BinaryIO, sequence: int, artifacts: InputLockArtifactBytes,
    selection: InputLockEvidenceSelectionV2, offer: SelectedPipeOffer,
) -> None:
    """No status/authority metadata; only independently pinned ordered segments."""
    input_lock_handshake(offer, selection)
    if offer.payload_profile != INPUT_LOCK_ARTIFACT_BULK_CODEC:
        raise ValueError("binary InputLock offer required")
    _verify_input_lock_artifacts(artifacts, selection)
    write_frame(stream, frame(sequence, "reading_binary", {}), offer.max_frame_bytes)
    _write_binary_segments(stream, (artifacts.projection, artifacts.native_input_lock), offer.max_frame_bytes)


def read_bulk_input_lock_artifacts(
    stream: BinaryIO, body: dict, selection: InputLockEvidenceSelectionV2, offer: SelectedPipeOffer,
) -> InputLockArtifactBytes:
    """Return nothing until all independently selected sizes and pins verify."""
    input_lock_handshake(offer, selection)
    if offer.payload_profile != INPUT_LOCK_ARTIFACT_BULK_CODEC:
        raise ValueError("binary InputLock offer required")
    if type(body) is not dict or body:
        raise PipeProtocolError("invalid binary InputLock reading shape")
    projection, native = _read_binary_segments(
        stream, (selection.projection.size_bytes, selection.native_input_lock.size_bytes), offer.max_frame_bytes,
    )
    try:
        return InputLockArtifactBytes(selection, projection, native)
    except (TypeError, ValueError) as error:
        raise PipeProtocolError("InputLock artifact bytes differ from independent pins") from error


def write_bulk_resource_reading(
    stream: BinaryIO, sequence: int, reading: PresentationResourceReading,
    selection: PresentationResourceSelection, offer: SelectedPipeOffer,
) -> None:
    """Emit one reading envelope then exact bounded descriptor/content chunks."""
    resource_handshake(offer, selection)
    if offer.payload_profile != PRESENTATION_RESOURCE_BULK_CODEC:
        raise ValueError("binary resource offer required")
    reading = _verified_wire_reading(reading, selection)
    limit = offer.max_frame_bytes
    # The correlated control message contains only metadata. Both byte counts
    # are drawn from the previously agreed independent selection, not the peer.
    write_frame(stream, frame(sequence, "reading_binary", {
        "declared_source_ref": reading.declared_source_ref,
        "declared_license": reading.declared_license,
    }), limit)
    _write_binary_segments(stream, (reading.descriptor_bytes, reading.data), limit)


def read_bulk_resource_reading(
    stream: BinaryIO, body: dict, selection: PresentationResourceSelection, offer: SelectedPipeOffer,
) -> PresentationResourceReading:
    """No partial reading is exposed: verify both pins after bounded receipt."""
    resource_handshake(offer, selection)
    if offer.payload_profile != PRESENTATION_RESOURCE_BULK_CODEC:
        raise ValueError("binary resource offer required")
    if (type(body) is not dict or set(body) != {"declared_source_ref", "declared_license"}
            or not all(_valid_peer_text(value) for value in body.values())):
        raise PipeProtocolError("invalid binary resource reading shape")
    descriptor, data = _read_binary_segments(
        stream, (selection.descriptor.size_bytes, selection.content.size_bytes), offer.max_frame_bytes,
    )
    reading = PresentationResourceReading(selection, descriptor, data,
                                          body["declared_source_ref"], body["declared_license"])
    return _verified_wire_reading(reading, selection)
