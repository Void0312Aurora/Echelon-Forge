"""Selected resource over an already-connected, mutually verified TLS stream.

Trusted assembly owns TLS context/trust provisioning and peer-to-route mapping.
There is no listener, discovery, downgrade, or general remote Host capability.
"""
from __future__ import annotations

from contextlib import ExitStack
from dataclasses import dataclass
from hashlib import sha256
from hmac import compare_digest
from math import isfinite
import re
import ssl
import socket

from echelon_forge_sdk.client.process_read import SelectedResourcePipeClient
from echelon_forge_sdk.contracts.consumer_process import PipeProtocolError, SelectedPipeOffer
from echelon_forge_sdk.contracts.consumer_resources import PresentationResourceSelection


@dataclass(frozen=True)
class PinnedTLSPeer:
    """Independent SHA-256 fingerprint of the expected DER leaf certificate."""

    certificate_sha256: str

    def __post_init__(self) -> None:
        if type(self.certificate_sha256) is not str or not re.fullmatch(
            r"[0-9a-f]{64}", self.certificate_sha256
        ):
            raise ValueError("exact lowercase certificate SHA-256 required")


def open_selected_tls_socket(
    sock: socket.socket, context: ssl.SSLContext, peer: PinnedTLSPeer, *,
    server_side: bool, server_hostname: str | None = None,
) -> ssl.SSLSocket:
    """Own and wrap a connected raw socket, verifying the handshake itself.

    Context and its trust provision are controlled exclusively by trusted
    caller assembly; concurrent mutation/callback reconfiguration is unsupported.
    No previously handshaken socket or post-hoc verification flags are accepted.
    """
    if not isinstance(sock, socket.socket) or isinstance(sock, ssl.SSLSocket):
        raise TypeError("connected raw socket required")
    try:
        if not isinstance(context, ssl.SSLContext) or type(peer) is not PinnedTLSPeer:
            raise TypeError("TLS context and independent peer pin required")
        if context.minimum_version < ssl.TLSVersion.TLSv1_3:
            raise PipeProtocolError("TLS 1.3 minimum version required")
        if context.verify_mode != ssl.CERT_REQUIRED or (
            not server_side and (not context.check_hostname or not server_hostname)
        ):
            raise PipeProtocolError("mutual certificate verification and client hostname verification required")
        if server_side and server_hostname is not None:
            raise ValueError("server hostname is client-side only")
        timeout = sock.gettimeout()
        if timeout is None or timeout <= 0 or not isfinite(timeout):
            raise PipeProtocolError("finite positive socket timeout required")
        sock.getpeername()
        wrapped = context.wrap_socket(
            sock, server_side=server_side, server_hostname=server_hostname,
            do_handshake_on_connect=True,
        )
        try:
            if wrapped.version() != "TLSv1.3" or not wrapped.getpeercert():
                raise PipeProtocolError("verified TLS 1.3 peer required")
            cert = wrapped.getpeercert(binary_form=True)
            if not cert or not compare_digest(sha256(cert).hexdigest(), peer.certificate_sha256):
                raise PipeProtocolError("connected TLS peer differs from independent pin")
            return wrapped
        except BaseException:
            wrapped.close()
            raise
    except BaseException:
        sock.close()
        raise


class SelectedResourceTLSClient:
    """Own one supplied TLS socket and one independently selected resource access."""

    def __init__(self, sock: socket.socket, *, context: ssl.SSLContext,
                 server_hostname: str, peer: PinnedTLSPeer, offer: SelectedPipeOffer, selection: PresentationResourceSelection) -> None:
        self._stack = ExitStack()
        try:
            sock = self._stack.enter_context(open_selected_tls_socket(
                sock, context, peer, server_side=False, server_hostname=server_hostname,
            ))
            incoming = self._stack.enter_context(sock.makefile("rb"))
            outgoing = self._stack.enter_context(sock.makefile("wb"))
            self._client = SelectedResourcePipeClient(incoming, outgoing, offer=offer, selection=selection)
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
