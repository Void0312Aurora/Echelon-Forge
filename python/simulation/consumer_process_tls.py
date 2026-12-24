"""Trusted assembly entry for a mutually verified selected resource route."""
from __future__ import annotations

import ssl
from typing import Callable

from echelon_forge_sdk.client.process_tls import PinnedTLSPeer, require_selected_tls_peer
from echelon_forge_sdk.contracts.consumer_host import SelectedReadService
from echelon_forge_sdk.contracts.consumer_process import SelectedPipeOffer
from echelon_forge_sdk.contracts.consumer_resources import PresentationResourceReading, PresentationResourceSelection
from python.simulation.consumer_process import serve_admitted_resource_pipe


def serve_selected_resource_tls(
    sock: ssl.SSLSocket, *, peer: PinnedTLSPeer, offer: SelectedPipeOffer,
    selection: PresentationResourceSelection,
    open_reader: Callable[[], SelectedReadService[PresentationResourceReading]],
) -> None:
    """Peer and exact selection must match before acquiring the actual reader.

    The trusted caller binds the expected certificate to the allowed resource
    and supplies the verified connected socket. This closes that socket, not
    the underlying Host or Content Owner.
    """
    with sock:
        require_selected_tls_peer(sock, peer, server_side=True)
        with sock.makefile("rb") as incoming, sock.makefile("wb") as outgoing:
            serve_admitted_resource_pipe(
                incoming, outgoing, offer=offer, selection=selection, open_reader=open_reader,
            )
