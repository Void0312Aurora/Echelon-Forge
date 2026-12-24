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


def require_selected_tls_peer(sock: ssl.SSLSocket, peer: PinnedTLSPeer, *, server_side: bool) -> None:
    """Verify a live TLS 1.3 peer and the exact independently selected identity."""
    if not isinstance(sock, ssl.SSLSocket) or type(peer) is not PinnedTLSPeer:
        raise TypeError("connected TLS socket and independent peer pin required")
    if sock.server_side is not server_side or sock.version() != "TLSv1.3":
        raise PipeProtocolError("established TLS 1.3 with exact endpoint role required")
    if sock.context.verify_mode != ssl.CERT_REQUIRED or (
        not server_side and not sock.context.check_hostname
    ):
        raise PipeProtocolError("mutual certificate verification and client hostname verification required")
    timeout = sock.gettimeout()
    if timeout is None or timeout <= 0 or not isfinite(timeout):
        raise PipeProtocolError("finite positive socket timeout required")
    cert = sock.getpeercert(binary_form=True)
    if not cert or not compare_digest(sha256(cert).hexdigest(), peer.certificate_sha256):
        raise PipeProtocolError("connected TLS peer differs from independent pin")


class SelectedResourceTLSClient:
    """Own one supplied TLS socket and one independently selected resource access."""

    def __init__(self, sock: ssl.SSLSocket, *, peer: PinnedTLSPeer,
                 offer: SelectedPipeOffer, selection: PresentationResourceSelection) -> None:
        self._stack = ExitStack()
        try:
            self._stack.enter_context(sock)
            require_selected_tls_peer(sock, peer, server_side=False)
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
