"""Selected resource over an already-connected, mutually verified TLS stream.

Trusted assembly owns TLS context/trust provisioning and peer-to-route mapping.
There is no listener, discovery, downgrade, or general remote Host capability.
"""
from __future__ import annotations

from contextlib import ExitStack
import ssl
import socket

from functools import partial

from echelon_forge_sdk.client.process_read import SelectedInputLockPipeClient, SelectedResourcePipeClient
from echelon_forge_sdk.contracts.consumer_evidence import InputLockArtifactBytes, InputLockEvidenceSelectionV2
from echelon_forge_sdk.contracts.consumer_host import ConsumerRefusal, ConsumerRefusalReason
from echelon_forge_sdk.contracts.consumer_process import SelectedPipeOffer, ScopedResourceTLSSelection
from echelon_forge_sdk.contracts.consumer_tls import (
    PinnedTLSPeer as PinnedTLSPeer,
    TLSExchangeStream,
    open_selected_tls_socket,
    validate_tls_request_timeout,
)
from echelon_forge_sdk.contracts.consumer_resources import PresentationResourceSelection


class _SelectedTLSClient:
    """Shared verified socket, selected-client lifetime and exchange deadline."""

    def __init__(self, sock: socket.socket, *, context: ssl.SSLContext, server_hostname: str,
                 peer: PinnedTLSPeer, open_client, request_timeout_seconds: float | None = None) -> None:
        self._stack = ExitStack()
        self._closed = False
        try:
            # Construction takes ownership of the supplied raw socket after
            # validation of its transport type in open_selected_tls_socket.
            validate_tls_request_timeout(request_timeout_seconds)
            sock = self._stack.enter_context(open_selected_tls_socket(
                sock, context, peer, server_side=False, server_hostname=server_hostname,
            ))
            self._stream = TLSExchangeStream(sock, request_timeout_seconds=request_timeout_seconds)
            self._stream.begin()
            self._client = open_client(self._stream, self._stream)
            self._stream.check()
        except BaseException:
            self._stack.close()
            raise

    @property
    def closed(self) -> bool:
        return self._closed or self._client.closed

    def read(self):
        if self.closed:
            raise ConsumerRefusal(ConsumerRefusalReason.LOCAL_ACCESS_CLOSED)
        self._stream.begin()
        try:
            try:
                result = self._client.read()
            except ConsumerRefusal:
                # A previously received refusal does not override a missed
                # local deadline while decoding the reply.
                self._stream.check()
                raise
            self._stream.check()  # includes complete payload verification
            return result
        except ConsumerRefusal:
            raise
        except BaseException:
            self._closed = True
            raise
        finally:
            if self.closed:
                self._stack.close()

    def close(self) -> None:
        if self.closed:
            return
        self._stream.begin()
        try:
            self._client.close()
            self._stream.check()
        finally:
            self._closed = True
            self._stack.close()


class SelectedResourceTLSClient(_SelectedTLSClient):
    """Own one supplied TLS socket and one independently selected resource access."""

    def __init__(self, sock: socket.socket, *, context: ssl.SSLContext,
                 server_hostname: str, peer: PinnedTLSPeer, offer: SelectedPipeOffer, selection: PresentationResourceSelection,
                 scoped_selection: ScopedResourceTLSSelection | None = None,
                 request_timeout_seconds: float | None = None) -> None:
        super().__init__(sock, context=context, server_hostname=server_hostname, peer=peer,
                         open_client=partial(SelectedResourcePipeClient, offer=offer, selection=selection,
                                             scoped_selection=scoped_selection),
                         request_timeout_seconds=request_timeout_seconds)


class SelectedInputLockTLSClient(_SelectedTLSClient):
    """Read exact preselected artifacts over a mutually verified connection."""

    def __init__(self, sock: socket.socket, *, context: ssl.SSLContext, server_hostname: str,
                 peer: PinnedTLSPeer, offer: SelectedPipeOffer, selection: InputLockEvidenceSelectionV2,
                 request_timeout_seconds: float | None = None) -> None:
        super().__init__(sock, context=context, server_hostname=server_hostname, peer=peer,
                         open_client=partial(SelectedInputLockPipeClient, offer=offer, selection=selection),
                         request_timeout_seconds=request_timeout_seconds)

    def read(self) -> InputLockArtifactBytes:
        return super().read()
