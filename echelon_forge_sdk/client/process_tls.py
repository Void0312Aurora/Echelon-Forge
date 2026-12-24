"""Selected resource over an already-connected, mutually verified TLS stream.

Trusted assembly owns TLS context/trust provisioning and peer-to-route mapping.
There is no listener, discovery, downgrade, or general remote Host capability.
"""
from __future__ import annotations

from contextlib import ExitStack
import ssl
import socket

from echelon_forge_sdk.client.process_read import SelectedResourcePipeClient
from echelon_forge_sdk.contracts.consumer_process import SelectedPipeOffer, ScopedResourceTLSSelection
from echelon_forge_sdk.contracts.consumer_tls import PinnedTLSPeer as PinnedTLSPeer, open_selected_tls_socket
from echelon_forge_sdk.contracts.consumer_resources import PresentationResourceSelection




class SelectedResourceTLSClient:
    """Own one supplied TLS socket and one independently selected resource access."""

    def __init__(self, sock: socket.socket, *, context: ssl.SSLContext,
                 server_hostname: str, peer: PinnedTLSPeer, offer: SelectedPipeOffer, selection: PresentationResourceSelection,
                 scoped_selection: ScopedResourceTLSSelection | None = None) -> None:
        self._stack = ExitStack()
        try:
            sock = self._stack.enter_context(open_selected_tls_socket(
                sock, context, peer, server_side=False, server_hostname=server_hostname,
            ))
            incoming = self._stack.enter_context(sock.makefile("rb"))
            outgoing = self._stack.enter_context(sock.makefile("wb"))
            self._client = SelectedResourcePipeClient(
                incoming, outgoing, offer=offer, selection=selection, scoped_selection=scoped_selection,
            )
        except BaseException:
            self._stack.close()
            raise

    @property
    def closed(self) -> bool:
        return self._client.closed

    def read(self):
        try:
            return self._client.read()
        finally:
            if self._client.closed:
                self._stack.close()

    def close(self) -> None:
        try:
            self._client.close()
        finally:
            self._stack.close()
