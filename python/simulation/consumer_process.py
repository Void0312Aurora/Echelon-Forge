"""Trusted owner side of the candidate selected-resource private pipe.

Assembly supplies one exact owner-backed read access and independent selection.
This module owns only that reader lifetime, not the Host/World/process.
"""
from __future__ import annotations

from typing import BinaryIO, Callable, Protocol

from echelon_forge_sdk.composition.identity import encode_ascii_finite_json_bytes

from echelon_forge_sdk.contracts.consumer_capabilities import ConsumerDeploymentMode
from echelon_forge_sdk.contracts.consumer_evidence import (
    InputLockEvidenceReadingV2, InputLockEvidenceSelectionV2,
)
from echelon_forge_sdk.contracts.consumer_host import (
    ConsumerRefusal, ConsumerRefusalReason, SelectedReadService, local_refusal_for_legacy_profile,
)
from echelon_forge_sdk.contracts.consumer_process import (
    MAX_SEQUENCE,
    INPUT_LOCK_ARTIFACT_BULK_CODEC,
    PRESENTATION_RESOURCE_BULK_CODEC,
    PipeProtocolError,
    SelectedPipeOffer,
    encode_resource_reading,
    encode_input_lock_artifacts,
    input_lock_handshake,
    frame,
    read_frame,
    resource_handshake,
    write_frame,
    write_bulk_resource_reading,
    write_bulk_input_lock_artifacts,
)
from echelon_forge_sdk.contracts.consumer_resources import (
    PRESENTATION_RESOURCE_READ,
    PresentationResourceReading,
    PresentationResourceSelection,
)


def _initial_selection(incoming, outgoing, offer, expected) -> dict | None:
    request = read_frame(incoming, offer.max_frame_bytes)
    if request["sequence"] != 0 or request["kind"] != "select":
        raise PipeProtocolError("initial exact selection required")
    if encode_ascii_finite_json_bytes(request["body"]) != encode_ascii_finite_json_bytes(expected):
        write_frame(outgoing, frame(0, "refused", {"reason": ConsumerRefusalReason.UNSUPPORTED_CONTRACT.value}),
                    offer.max_frame_bytes)
        return None
    return expected


class _ExchangeGuard(Protocol):
    """Local transport lifecycle; never an owner-effect authority."""

    def begin(self) -> None: ...
    def check(self) -> None: ...


def _wire_refusal(refusal: ConsumerRefusal) -> dict:
    # No new local lifecycle reason without version-negotiated wire support.
    reason = local_refusal_for_legacy_profile(refusal.reason)
    if reason is ConsumerRefusalReason.LOCAL_SESSION_CAPACITY_REACHED:
        reason = ConsumerRefusalReason.OWNER_REFUSED
    return {"reason": reason.value}


def _serve_selected_loop(incoming, outgoing, offer, reader, expected, *, write_reading, terminal_closed_refusal=False,
                         exchange_guard: _ExchangeGuard | None = None):
    if not isinstance(reader, SelectedReadService):
        raise TypeError("selected read access required")
    if (
        reader.deployment_mode is not ConsumerDeploymentMode.EMBEDDED
        or not offer.service.matches(
            reader.family, contract_ref=reader.contract_ref, contract_version=reader.contract_version,
        )
    ):
        raise ValueError("actual exact selected local service access required")
    limit = offer.max_frame_bytes
    write_frame(outgoing, frame(0, "selected", expected), limit)
    seq = 1
    while seq <= MAX_SEQUENCE:
        if exchange_guard is not None:
            exchange_guard.begin()
        request = read_frame(incoming, limit)
        if exchange_guard is not None:
            exchange_guard.check()
        if request["sequence"] != seq or request["body"] != {}:
            raise PipeProtocolError("invalid selected request sequence/body")
        kind = request["kind"]
        if kind == "close":
            reader.close()
            write_frame(outgoing, frame(seq, "closed", {}), limit)
            return
        if kind != "read":
            raise PipeProtocolError("unsupported selected request")
        try:
            reading = reader.read()
        except ConsumerRefusal as refusal:
            wire_refusal = _wire_refusal(refusal)
            write_frame(outgoing, frame(seq, "refused", wire_refusal), limit)
            if terminal_closed_refusal and wire_refusal["reason"] == ConsumerRefusalReason.LOCAL_ACCESS_CLOSED.value:
                return
        else:
            write_reading(outgoing, seq, reading)
        seq += 1
    raise PipeProtocolError("pipe sequence exhausted")


def _resource_writer(offer, selection):
    def write(outgoing, sequence, reading):
        if offer.payload_profile == PRESENTATION_RESOURCE_BULK_CODEC:
            write_bulk_resource_reading(outgoing, sequence, reading, selection, offer)
        else:
            write_frame(outgoing, frame(sequence, "reading", encode_resource_reading(reading, selection)),
                        offer.max_frame_bytes)
    return write


def _serve_selected(incoming, outgoing, offer, selection, reader, expected, *, terminal_closed_refusal=False,
                    exchange_guard: _ExchangeGuard | None = None):
    """Resource route retained for existing scoped TLS authority."""
    resource_handshake(offer, selection)
    _serve_selected_loop(incoming, outgoing, offer, reader, expected,
                         write_reading=_resource_writer(offer, selection),
                         terminal_closed_refusal=terminal_closed_refusal, exchange_guard=exchange_guard)


def serve_selected_resource_pipe(
    incoming: BinaryIO, outgoing: BinaryIO, *,
    offer: SelectedPipeOffer, selection: PresentationResourceSelection,
    reader: SelectedReadService[PresentationResourceReading],
) -> None:
    """Serve one prebound route, retaining the original reader lifecycle."""
    if not isinstance(reader, SelectedReadService):
        raise TypeError("selected read access required")
    try:
        if (reader.deployment_mode is not ConsumerDeploymentMode.EMBEDDED
                or not PRESENTATION_RESOURCE_READ.matches(
                    reader.family, contract_ref=reader.contract_ref, contract_version=reader.contract_version,
                )):
            raise ValueError("actual exact selected local resource access required")
        expected = _initial_selection(incoming, outgoing, offer, resource_handshake(offer, selection))
        if expected is not None:
            _serve_selected(incoming, outgoing, offer, selection, reader, expected)
    finally:
        reader.close()


def serve_admitted_resource_pipe(
    incoming: BinaryIO, outgoing: BinaryIO, *,
    offer: SelectedPipeOffer, selection: PresentationResourceSelection,
    open_reader: Callable[[], SelectedReadService[PresentationResourceReading]],
) -> None:
    """Trusted assembly only: exact protocol selection before acquiring reader.

    This function does not authenticate the transport. The assembly must
    establish applicable peer admission before calling it. Factory/owner
    refusals remain typed, and failures never cause an automatic retry.
    """
    _serve_admitted_resource(incoming, outgoing, offer, selection, open_reader)


def _serve_admitted_resource(incoming, outgoing, offer, selection, open_reader, *,
                             exchange_guard: _ExchangeGuard | None = None):
    _serve_admitted(incoming, outgoing, offer, resource_handshake(offer, selection), open_reader,
                    write_reading=_resource_writer(offer, selection), exchange_guard=exchange_guard)


def _serve_admitted(incoming, outgoing, offer, expected, open_reader, *, write_reading,
                    exchange_guard: _ExchangeGuard | None = None):
    if not callable(open_reader):
        raise TypeError("explicit selected owner factory required")
    if exchange_guard is not None:
        exchange_guard.begin()
    expected = _initial_selection(incoming, outgoing, offer, expected)
    if expected is None:
        return
    if exchange_guard is not None:
        exchange_guard.check()
    try:
        reader = open_reader()
    except ConsumerRefusal as refusal:
        write_frame(outgoing, frame(0, "refused", _wire_refusal(refusal)), offer.max_frame_bytes)
        return
    if not isinstance(reader, SelectedReadService):
        raise TypeError("selected read access required")
    try:
        if exchange_guard is not None:
            exchange_guard.check()
        _serve_selected_loop(incoming, outgoing, offer, reader, expected,
                             write_reading=write_reading, exchange_guard=exchange_guard)
    finally:
        reader.close()


def _serve_admitted_input_lock(incoming, outgoing, offer, selection, open_reader, *,
                               exchange_guard: _ExchangeGuard | None = None):
    expected = input_lock_handshake(offer, selection)

    def write(stream, sequence, reading):
        # Do not transmit declared status as independent SDK/runtime authority.
        if type(reading) is not InputLockEvidenceReadingV2:
            raise PipeProtocolError("actual owner-admitted InputLock evidence required")
        if offer.payload_profile == INPUT_LOCK_ARTIFACT_BULK_CODEC:
            write_bulk_input_lock_artifacts(stream, sequence, reading.artifacts, selection, offer)
        else:
            write_frame(stream, frame(sequence, "reading", encode_input_lock_artifacts(reading.artifacts, selection)),
                        offer.max_frame_bytes)

    _serve_admitted(incoming, outgoing, offer, expected, open_reader,
                    write_reading=write, exchange_guard=exchange_guard)


def serve_admitted_input_lock_pipe(
    incoming: BinaryIO, outgoing: BinaryIO, *, offer: SelectedPipeOffer,
    selection: InputLockEvidenceSelectionV2, open_reader: Callable[[], SelectedReadService[InputLockEvidenceReadingV2]],
) -> None:
    """Trusted preselected assembly; acquire existing Experiment owner only after exact handshake."""
    _serve_admitted_input_lock(incoming, outgoing, offer, selection, open_reader)
