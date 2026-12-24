"""Trusted owner side of the candidate selected-resource private pipe.

Assembly supplies one exact owner-backed read access and independent selection.
This module owns only that reader lifetime, not the Host/World/process.
"""
from __future__ import annotations

from typing import BinaryIO

from echelon_forge_sdk.composition.identity import encode_ascii_finite_json_bytes

from echelon_forge_sdk.contracts.consumer_capabilities import ConsumerDeploymentMode
from echelon_forge_sdk.contracts.consumer_host import ConsumerRefusal, ConsumerRefusalReason, SelectedReadService
from echelon_forge_sdk.contracts.consumer_process import (
    MAX_SEQUENCE,
    PipeProtocolError,
    SelectedPipeOffer,
    encode_resource_reading,
    frame,
    read_frame,
    resource_handshake,
    write_frame,
)
from echelon_forge_sdk.contracts.consumer_resources import (
    PRESENTATION_RESOURCE_READ,
    PresentationResourceReading,
    PresentationResourceSelection,
)


def serve_selected_resource_pipe(
    incoming: BinaryIO, outgoing: BinaryIO, *,
    offer: SelectedPipeOffer, selection: PresentationResourceSelection,
    reader: SelectedReadService[PresentationResourceReading],
) -> None:
    """Serve one prebound route; no remote authority or arbitrary dispatch.

    Unexpected faults propagate after revoking local access; only actual
    typed owner refusals serialize, without local diagnostics.
    """
    if not isinstance(reader, SelectedReadService):
        raise TypeError("selected read access required")
    try:
        expected = resource_handshake(offer, selection)
        if (
            reader.deployment_mode is not ConsumerDeploymentMode.EMBEDDED
            or not PRESENTATION_RESOURCE_READ.matches(
                reader.family, contract_ref=reader.contract_ref, contract_version=reader.contract_version,
            )
        ):
            raise ValueError("actual exact selected local resource access required")
        limit = offer.max_frame_bytes
        request = read_frame(incoming, limit)
        if request["sequence"] != 0 or request["kind"] != "select":
            raise PipeProtocolError("initial exact selection required")
        if encode_ascii_finite_json_bytes(request["body"]) != encode_ascii_finite_json_bytes(expected):
            write_frame(outgoing, frame(0, "refused", {"reason": ConsumerRefusalReason.UNSUPPORTED_CONTRACT.value}), limit)
            return
        write_frame(outgoing, frame(0, "selected", expected), limit)
        seq = 1
        while seq <= MAX_SEQUENCE:
            request = read_frame(incoming, limit)
            if request["sequence"] != seq or request["body"] != {}:
                raise PipeProtocolError("invalid selected request sequence/body")
            kind = request["kind"]
            if kind == "close":
                # Revoke before acknowledging close, not after the reply.
                reader.close()
                write_frame(outgoing, frame(seq, "closed", {}), limit)
                return
            if kind != "read":
                raise PipeProtocolError("unsupported selected request")
            try:
                reading = reader.read()
            except ConsumerRefusal as refusal:
                write_frame(outgoing, frame(seq, "refused", {"reason": refusal.reason.value}), limit)
            else:
                write_frame(outgoing, frame(seq, "reading", encode_resource_reading(reading, selection)), limit)
            seq += 1
        raise PipeProtocolError("pipe sequence exhausted")
    finally:
        # Selected local readers have idempotent close.
        reader.close()
