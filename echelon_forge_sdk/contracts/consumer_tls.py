"""Shared selected TLS transport admission, without client or Owner dependencies."""
from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
from hmac import compare_digest
from math import isfinite
from time import monotonic
import re
import socket
import ssl

from echelon_forge_sdk.contracts.consumer_process import PipeProtocolError


class TLSRequestDeadlineExceeded(PipeProtocolError):
    """The local exchange budget elapsed; neither a grant nor an owner outcome."""


def validate_tls_request_timeout(seconds: float | None) -> None:
    """An optional, explicit local per-exchange budget, independent of the wire."""
    if seconds is not None and (
        type(seconds) not in (int, float)
        or not 0 < seconds <= 86400
        or not isfinite(seconds)
    ):
        raise ValueError("positive finite TLS request timeout of at most one day required")


class TLSExchangeStream:
    """A serialized binary stream with an absolute monotonic exchange deadline.

    Socket inactivity timeout still applies. No buffered makefile operation
    may silently wait for many separate socket receives under one deadline.
    Both header/body and all binary chunks use the same clock budget; begin()
    belongs to the caller at actual request/response boundaries, not IO calls.
    """

    def __init__(self, sock: ssl.SSLSocket, *, request_timeout_seconds: float | None) -> None:
        validate_tls_request_timeout(request_timeout_seconds)
        self._sock = sock
        self._idle_timeout = sock.gettimeout()
        if self._idle_timeout is None or not 0 < self._idle_timeout < float("inf"):
            raise ValueError("finite positive TLS socket timeout required")
        self._budget = request_timeout_seconds
        self._expires_at: float | None = None

    def begin(self) -> None:
        self._expires_at = None if self._budget is None else monotonic() + self._budget

    def check(self) -> None:
        if self._expires_at is not None and monotonic() >= self._expires_at:
            raise TLSRequestDeadlineExceeded("TLS exchange deadline exceeded")

    def _prepare(self) -> bool:
        if self._expires_at is None:
            return False
        remaining = self._expires_at - monotonic()
        if remaining <= 0:
            raise TLSRequestDeadlineExceeded("TLS exchange deadline exceeded")
        self._sock.settimeout(min(self._idle_timeout, remaining))
        return remaining <= self._idle_timeout

    def read(self, size: int) -> bytes:
        deadline_limited = self._prepare()
        try:
            result = self._sock.recv(size)
        except TimeoutError as error:
            if deadline_limited:
                raise TLSRequestDeadlineExceeded("TLS exchange deadline exceeded") from error
            self.check()
            raise
        self.check()
        return result

    def write(self, data: bytes | memoryview) -> int:
        deadline_limited = self._prepare()
        try:
            written = self._sock.send(data)
        except TimeoutError as error:
            if deadline_limited:
                raise TLSRequestDeadlineExceeded("TLS exchange deadline exceeded") from error
            self.check()
            raise
        self.check()
        return written

    def flush(self) -> None:
        self.check()


@dataclass(frozen=True)
class PinnedTLSPeer:
    """Independent SHA-256 fingerprint of the expected DER leaf certificate."""

    certificate_sha256: str

    def __post_init__(self) -> None:
        if type(self.certificate_sha256) is not str or not re.fullmatch(
            r"[0-9a-f]{64}", self.certificate_sha256
        ):
            raise ValueError("exact lowercase certificate SHA-256 required")


def _open_verified_tls_socket(
    sock: socket.socket, context: ssl.SSLContext, *,
    server_side: bool, server_hostname: str | None = None,
) -> tuple[ssl.SSLSocket, PinnedTLSPeer]:
    """Own and wrap a connected raw socket; return the verified leaf pin.

    Context and its trust provision are controlled exclusively by trusted
    caller assembly; concurrent mutation/callback reconfiguration is unsupported.
    No previously handshaken socket or post-hoc verification flags are accepted.
    """
    if not isinstance(sock, socket.socket) or isinstance(sock, ssl.SSLSocket):
        raise TypeError("connected raw socket required")
    try:
        if not isinstance(context, ssl.SSLContext):
            raise TypeError("TLS context required")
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
            if not cert:
                raise PipeProtocolError("verified TLS peer certificate bytes required")
            return wrapped, PinnedTLSPeer(sha256(cert).hexdigest())
        except BaseException:
            wrapped.close()
            raise
    except BaseException:
        sock.close()
        raise


def open_selected_tls_socket(
    sock: socket.socket, context: ssl.SSLContext, peer: PinnedTLSPeer, *,
    server_side: bool, server_hostname: str | None = None,
) -> ssl.SSLSocket:
    """Own and wrap a raw socket with proved exact independently selected peer."""
    if not isinstance(sock, socket.socket) or isinstance(sock, ssl.SSLSocket):
        raise TypeError("connected raw socket required")
    if type(peer) is not PinnedTLSPeer:
        sock.close()
        raise TypeError("independent peer pin required")
    wrapped, actual = _open_verified_tls_socket(
        sock, context, server_side=server_side, server_hostname=server_hostname,
    )
    if not compare_digest(actual.certificate_sha256, peer.certificate_sha256):
        wrapped.close()
        raise PipeProtocolError("connected TLS peer differs from independent pin")
    return wrapped


def open_verified_tls_server_socket(
    sock: socket.socket, context: ssl.SSLContext,
) -> tuple[ssl.SSLSocket, PinnedTLSPeer]:
    """Prove the TLS leaf identity, but not any admission to an Owner."""
    return _open_verified_tls_socket(sock, context, server_side=True)
