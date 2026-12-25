"""Trusted assembly entry for a mutually verified selected resource route."""
from __future__ import annotations

import ssl
import socket
from typing import Callable

from echelon_forge_sdk.contracts.consumer_tls import (
    PinnedTLSPeer, TLSExchangeStream, open_selected_tls_socket, validate_tls_request_timeout,
)
from echelon_forge_sdk.contracts.consumer_host import SelectedReadService
from echelon_forge_sdk.contracts.consumer_evidence import InputLockEvidenceReadingV2, InputLockEvidenceSelectionV2
from echelon_forge_sdk.contracts.consumer_process import SelectedPipeOffer
from echelon_forge_sdk.contracts.consumer_resources import PresentationResourceReading, PresentationResourceSelection
from python.simulation.consumer_process import _serve_admitted_input_lock, _serve_admitted_resource


def serve_selected_resource_tls(
    sock: socket.socket, *, context: ssl.SSLContext, peer: PinnedTLSPeer, offer: SelectedPipeOffer,
    selection: PresentationResourceSelection,
    open_reader: Callable[[], SelectedReadService[PresentationResourceReading]],
    request_timeout_seconds: float | None = None,
) -> None:
    """Peer and exact selection must match before acquiring the actual reader.

    The trusted caller binds the expected certificate to the allowed resource
    and supplies a connected raw socket and trusted TLS context. This closes that socket, not
    the underlying Host or Content Owner.
    """
    validate_tls_request_timeout(request_timeout_seconds)
    with open_selected_tls_socket(sock, context, peer, server_side=True) as sock:
        stream = TLSExchangeStream(sock, request_timeout_seconds=request_timeout_seconds)
        _serve_admitted_resource(
            stream, stream, offer, selection, open_reader, exchange_guard=stream,
        )


def serve_selected_input_lock_tls(
    sock: socket.socket, *, context: ssl.SSLContext, peer: PinnedTLSPeer, offer: SelectedPipeOffer,
    selection: InputLockEvidenceSelectionV2,
    open_reader: Callable[[], SelectedReadService[InputLockEvidenceReadingV2]],
    request_timeout_seconds: float | None = None,
) -> None:
    """Actual prebound Experiment owner behind the same mutually verified connection."""
    validate_tls_request_timeout(request_timeout_seconds)
    with open_selected_tls_socket(sock, context, peer, server_side=True) as sock:
        stream = TLSExchangeStream(sock, request_timeout_seconds=request_timeout_seconds)
        _serve_admitted_input_lock(stream, stream, offer, selection, open_reader, exchange_guard=stream)
