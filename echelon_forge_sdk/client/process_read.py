"""Blocking selected-resource client on an explicitly supplied private pipe.

No process launch, discovery, network, authentication, retry, general Host
session or local fallback. The trusted caller owns the connected streams.
"""
from __future__ import annotations

from typing import BinaryIO

from echelon_forge_sdk.composition.identity import encode_ascii_finite_json_bytes

from echelon_forge_sdk.contracts.consumer_host import ConsumerRefusal, ConsumerRefusalReason
from echelon_forge_sdk.contracts.consumer_process import (
    MAX_SEQUENCE,
    PRESENTATION_RESOURCE_BULK_CODEC,
    PipeProtocolError,
    SelectedPipeOffer,
    ScopedResourceTLSSelection,
    decode_resource_reading,
    frame,
    read_frame,
    read_bulk_resource_reading,
    resource_handshake,
    write_frame,
)
from echelon_forge_sdk.contracts.consumer_resources import (
    PresentationResourceReading,
    PresentationResourceSelection,
)


class SelectedResourcePipeClient:
    """One serialized request/reply and one independently selected resource."""

    def __init__(
        self, incoming: BinaryIO, outgoing: BinaryIO, *,
        offer: SelectedPipeOffer, selection: PresentationResourceSelection,
        scoped_selection: ScopedResourceTLSSelection | None = None,
    ) -> None:
        if scoped_selection is not None and (
            type(scoped_selection) is not ScopedResourceTLSSelection
            or scoped_selection.offer != offer or scoped_selection.resource != selection
        ):
            raise ValueError("exact matching scoped selection required")
        self._scoped = scoped_selection is not None
        expected = scoped_selection.to_payload() if self._scoped else resource_handshake(offer, selection)
        self._incoming = incoming
        self._outgoing = outgoing
        self._offer = offer
        self._selection = selection
        self._sequence = 0
        self._closed = False
        try:
            reply = self._exchange("select_scoped" if self._scoped else "select", expected, "selected")
            if encode_ascii_finite_json_bytes(reply) != encode_ascii_finite_json_bytes(expected):
                raise PipeProtocolError("peer selection differs from independent expectation")
        except BaseException:
            self._closed = True
            raise

    @property
    def closed(self) -> bool:
        return self._closed

    def _exchange(self, kind: str, body: dict, expected_kind: str) -> dict:
        if self._closed:
            raise ConsumerRefusal(ConsumerRefusalReason.LOCAL_ACCESS_CLOSED)
        try:
            seq = self._sequence
            if seq > MAX_SEQUENCE:
                raise PipeProtocolError("pipe sequence exhausted")
            write_frame(self._outgoing, frame(seq, kind, body), self._offer.max_frame_bytes)
            result = read_frame(self._incoming, self._offer.max_frame_bytes)
            if result["sequence"] != seq:
                raise PipeProtocolError("unexpected response sequence")
            self._sequence += 1
            if result["kind"] == "refused":
                refusal = result["body"]
                if set(refusal) != {"reason"} or type(refusal["reason"]) is not str:
                    raise PipeProtocolError("invalid refusal shape")
                try:
                    reason = ConsumerRefusalReason(refusal["reason"])
                except ValueError as error:
                    raise PipeProtocolError("unknown refusal reason") from error
                if self._scoped and reason is ConsumerRefusalReason.LOCAL_ACCESS_CLOSED:
                    self._closed = True
                raise ConsumerRefusal(reason)
            if result["kind"] != expected_kind:
                raise PipeProtocolError("unexpected response kind")
            return result["body"]
        except ConsumerRefusal:
            # A correctly correlated typed refusal says only that this read
            # was refused. It is never a grant or effect/operation status.
            raise
        except BaseException:
            self._closed = True
            raise

    def read(self) -> PresentationResourceReading:
        bulk = self._offer.payload_profile == PRESENTATION_RESOURCE_BULK_CODEC
        body = self._exchange("read", {}, "reading_binary" if bulk else "reading")
        try:
            if bulk:
                return read_bulk_resource_reading(self._incoming, body, self._selection, self._offer)
            return decode_resource_reading(body, self._selection)
        except BaseException:
            self._closed = True
            raise

    def close(self) -> None:
        if self._closed:
            return
        try:
            if self._exchange("close", {}, "closed") != {}:
                raise PipeProtocolError("unexpected close response")
        finally:
            self._closed = True
