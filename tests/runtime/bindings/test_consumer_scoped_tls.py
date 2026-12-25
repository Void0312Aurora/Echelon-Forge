"""Real verified principals, actual scoped Content Host and revocation."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import replace
import socket
import ssl
from uuid import uuid4

import pytest

from echelon_forge_sdk.client.process_tls import SelectedResourceTLSClient
from echelon_forge_sdk.contracts.consumer_host import ConsumerRefusal, ConsumerRefusalReason
from echelon_forge_sdk.contracts.consumer_process import ScopedResourceTLSSelection, resource_bulk_pipe_offer
from echelon_forge_sdk.contracts.consumer_resources import PRESENTATION_RESOURCE_READ
from python.simulation.consumer_host import EmbeddedReadBinding, EmbeddedReadHost
from python.simulation.consumer_scoped_tls import ScopedResourceGrant, ScopedResourceTLSAuthority
from tests.runtime.bindings.test_consumer_bulk_tls_owner import _FIXTURES, _context, _pin, _resource


def _assembly():
    selection, descriptor, data, _ = _resource()
    created = [[], []]
    def factory(i):
        _, _, _, service = _resource()
        created[i].append(service)
        return service
    host = EmbeddedReadHost(bindings=tuple(
        EmbeddedReadBinding(PRESENTATION_RESOURCE_READ, lambda i=i: factory(i), owner_scope_id=uuid4())
        for i in range(2)
    ))
    offer = resource_bulk_pipe_offer(2048, len(descriptor) + len(data))
    routes = tuple(ScopedResourceTLSSelection(scope, selection, offer) for scope in host.available_scoped_selections())
    return host, routes, created, data


def _grant(route, role="client", attempts=10, lifetime=60):
    return ScopedResourceGrant(uuid4(), uuid4(), _pin(role), route, attempts, lifetime)


@contextmanager
def _connection(authority, route, role="client"):
    server_ctx = _context("server")
    server_ctx.load_verify_locations(cafile=str(_FIXTURES / "alternate-ca.pem"))
    client_ctx = _context("client")
    if role == "alternate-client":
        client_ctx.load_cert_chain(_FIXTURES / "alternate-client.pem", _FIXTURES / "alternate-client-key.pem")
    a, b = socket.socketpair()
    with a, b, ThreadPoolExecutor(max_workers=1) as worker:
        a.settimeout(3); b.settimeout(3)
        future = worker.submit(authority.serve, a, context=server_ctx)
        client = None
        try:
            client = SelectedResourceTLSClient(
                b, context=client_ctx, server_hostname="localhost", peer=_pin("server"),
                offer=route.offer, selection=route.resource, scoped_selection=route,
            )
            yield client
        finally:
            if client is not None:
                client.close()
            future.result(timeout=5)


def _denied(authority, route, role="client"):
    with pytest.raises(ConsumerRefusal) as error, _connection(authority, route, role):
        pytest.fail("ungranted route acquired")
    assert error.value.reason is ConsumerRefusalReason.OWNER_REFUSED


def test_two_verified_principals_cannot_cross_same_contract_owner_scopes():
    host, routes, created, data = _assembly()
    grants = (_grant(routes[0]), _grant(routes[1], "alternate-client"))
    authority = ScopedResourceTLSAuthority(host, grants=grants)
    try:
        _denied(authority, routes[1])
        _denied(authority, routes[0], "alternate-client")
        assert created == [[], []]
        with _connection(authority, routes[0]) as first:
            assert first.read().data == data
            with _connection(authority, routes[1], "alternate-client") as second:
                assert second.read().data == data
                authority.revoke(grants[0].grant_id)
                with pytest.raises(ConsumerRefusal) as e:
                    first.read()
                assert e.value.reason is ConsumerRefusalReason.LOCAL_ACCESS_CLOSED
                assert first.closed and second.read().data == data
        _denied(authority, routes[0])
        assert all(len(group) == 1 and group[0].closed for group in created)
    finally:
        authority.close()
        assert not host.closed
        host.close()


def test_budget_cumulative_and_one_live_access_per_grant():
    host, routes, created, data = _assembly()
    grant = _grant(routes[0], attempts=2)
    authority = ScopedResourceTLSAuthority(host, grants=(grant,))
    try:
        with _connection(authority, routes[0]) as client:
            assert client.read().data == data
            _denied(authority, routes[0])
        with _connection(authority, routes[0]) as client:
            assert client.read().data == data
            with pytest.raises(ConsumerRefusal) as err:
                client.read()
            assert err.value.reason is ConsumerRefusalReason.LOCAL_ACCESS_CLOSED
            assert client.closed
        _denied(authority, routes[0])
        assert len(created[0]) == 2 and all(x.closed for x in created[0])
    finally:
        authority.close()
        host.close()


def test_expiry_and_exact_offer_and_foreign_incarnation(monkeypatch):
    import python.simulation.consumer_scoped_tls as module
    host, routes, created, data = _assembly()
    clock = [100.]
    monkeypatch.setattr(module, "monotonic", lambda: clock[0])
    grant = _grant(routes[0], lifetime=1)
    authority = ScopedResourceTLSAuthority(host, grants=(grant,))
    other_host, other_routes, _, _ = _assembly()
    try:
        _denied(authority, routes[0], "alternate-client")  # valid CA, no grant
        _denied(authority, other_routes[0])
        _denied(authority, replace(routes[0], offer=replace(routes[0].offer, max_payload_bytes=routes[0].offer.max_payload_bytes+1)))
        assert created == [[], []]
        with _connection(authority, routes[0]) as client:
            assert client.read().data == data
            clock[0] += 1
            with pytest.raises(ConsumerRefusal) as err:
                client.read()
            assert err.value.reason is ConsumerRefusalReason.LOCAL_ACCESS_CLOSED
        _denied(authority, routes[0])
        assert len(created[0]) == 1 and created[0][0].closed
    finally:
        authority.close()
        host.close()
        other_host.close()


def test_configuration_rejects_ambiguous_principal_or_scope():
    host, routes, _, _ = _assembly()
    other, other_routes, _, _ = _assembly()
    g = _grant(routes[0])
    try:
        with pytest.raises(ValueError, match="certificate-principal"):
            ScopedResourceTLSAuthority(host, grants=(g, _grant(routes[1])))
        with pytest.raises(ValueError, match="duplicate exact peer route"):
            ScopedResourceTLSAuthority(host, grants=(g, replace(g, grant_id=uuid4())))
        with pytest.raises(ValueError, match="existing exact local owner"):
            ScopedResourceTLSAuthority(host, grants=(_grant(other_routes[0]),))
        with pytest.raises(ValueError, match="budget"):
            replace(g, max_read_attempts=True)
        with pytest.raises(ValueError, match="lifetime"):
            replace(g, lifetime_seconds=float("inf"))
        with pytest.raises((ValueError, TypeError)):
            replace(routes[0], offer=replace(routes[0].offer, max_frame_bytes=512))
    finally:
        host.close()
        other.close()


def test_tls_13_enforced_in_scoped_policy():
    ctx = _context("server")
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    host, routes, created, _ = _assembly()
    auth = ScopedResourceTLSAuthority(host, grants=(_grant(routes[0]),))
    try:
        a, b = socket.socketpair()
        with a, b:
            a.settimeout(1)
            with pytest.raises(RuntimeError, match="minimum"):
                auth.serve(a, context=ctx)
        assert created == [[], []]
    finally:
        auth.close()
        host.close()


def test_actual_owner_refusal_consumes_budget_and_does_not_expose_diagnostic():
    host, routes, created, _ = _assembly()
    authority = ScopedResourceTLSAuthority(host, grants=(_grant(routes[0], attempts=1),))
    try:
        with _connection(authority, routes[0]) as client:
            # Test-only injected local Content byte budget failure.
            created[0][0]._max_content_bytes = 1
            with pytest.raises(ConsumerRefusal) as error:
                client.read()
            assert error.value.reason is ConsumerRefusalReason.OWNER_REFUSED
            assert not error.value.diagnostic and not client.closed
            created[0][0]._max_content_bytes = routes[0].resource.content.size_bytes
            with pytest.raises(ConsumerRefusal) as error:
                client.read()
            assert error.value.reason is ConsumerRefusalReason.LOCAL_ACCESS_CLOSED
            assert client.closed
        _denied(authority, routes[0])
    finally:
        authority.close()
        host.close()


def test_expiry_during_actual_owner_read_withholds_result(monkeypatch):
    import python.simulation.consumer_scoped_tls as module

    host, routes, created, _ = _assembly()
    clock = [10.]
    monkeypatch.setattr(module, "monotonic", lambda: clock[0])
    authority = ScopedResourceTLSAuthority(host, grants=(_grant(routes[0], lifetime=1),))
    try:
        with _connection(authority, routes[0]) as client:
            read = created[0][0].read

            def expire_after_read():
                result = read()
                clock[0] += 1
                return result

            monkeypatch.setattr(created[0][0], "read", expire_after_read)
            with pytest.raises(ConsumerRefusal) as error:
                client.read()
            assert error.value.reason is ConsumerRefusalReason.LOCAL_ACCESS_CLOSED
            assert client.closed and created[0][0].closed
        _denied(authority, routes[0])
    finally:
        authority.close()
        host.close()


def test_scoped_server_deadline_rejects_dribbled_selection_before_owner_acquisition():
    """Verified peer sends a partial frame slowly enough to evade idle timeout."""
    from io import BytesIO
    from time import sleep

    from echelon_forge_sdk.contracts.consumer_process import frame, write_frame
    from echelon_forge_sdk.contracts.consumer_tls import (
        TLSRequestDeadlineExceeded, open_selected_tls_socket,
    )

    host, routes, created, _ = _assembly()
    route = routes[0]
    authority = ScopedResourceTLSAuthority(host, grants=(_grant(route),))
    raw = BytesIO()
    write_frame(raw, frame(0, "select_scoped", route.to_payload()), route.offer.max_frame_bytes)

    try:
        a, b = socket.socketpair()
        with a, b, ThreadPoolExecutor(max_workers=1) as worker:
            a.settimeout(3); b.settimeout(3)
            future = worker.submit(
                authority.serve, a, context=_context("server"), request_timeout_seconds=0.25,
            )
            with open_selected_tls_socket(
                b, _context("client"), _pin("server"), server_side=False, server_hostname="localhost",
            ) as wrapped:
                for byte in raw.getvalue()[:20]:
                    if future.done():
                        break
                    try:
                        wrapped.sendall(bytes([byte]))
                    except OSError:
                        break
                    sleep(0.045)
                with pytest.raises(TLSRequestDeadlineExceeded):
                    future.result(timeout=3)
        assert created == [[], []]
        assert not host.closed
    finally:
        authority.close()
        host.close()


def test_scoped_server_deadline_withholds_late_actual_read_and_reconnect_consumes_remaining_budget(monkeypatch):
    from time import sleep

    from echelon_forge_sdk.contracts.consumer_process import PipeProtocolError
    from echelon_forge_sdk.contracts.consumer_tls import TLSRequestDeadlineExceeded

    host, routes, created, data = _assembly()
    route = routes[0]
    # Only two actual reads may be attempted across routes/reattachment.
    authority = ScopedResourceTLSAuthority(host, grants=(_grant(route, attempts=2),))
    actual_calls = []

    try:
        a, b = socket.socketpair()
        with a, b, ThreadPoolExecutor(max_workers=1) as worker:
            a.settimeout(3); b.settimeout(3)
            future = worker.submit(
                authority.serve, a, context=_context("server"), request_timeout_seconds=0.35,
            )
            client = SelectedResourceTLSClient(
                b, context=_context("client"), server_hostname="localhost", peer=_pin("server"),
                offer=route.offer, selection=route.resource, scoped_selection=route,
            )
            read = created[0][0].read

            def late_read():
                result = read()
                actual_calls.append(result.data)
                sleep(0.5)
                return result

            monkeypatch.setattr(created[0][0], "read", late_read)
            with pytest.raises(PipeProtocolError):
                client.read()
            assert client.closed
            with pytest.raises(TLSRequestDeadlineExceeded):
                future.result(timeout=3)
        assert actual_calls == [data]
        assert created[0][0].closed and not host.closed
        # Reattachment requires the same verified exact scope; no replay of
        # the old connection. It may separately perform its remaining read.
        with _connection(authority, route) as next_client:
            assert next_client.read().data == data
            with pytest.raises(ConsumerRefusal) as err:
                next_client.read()
            assert err.value.reason is ConsumerRefusalReason.LOCAL_ACCESS_CLOSED
        _denied(authority, route)
        assert len(created[0]) == 2 and all(reader.closed for reader in created[0])
    finally:
        authority.close()
        host.close()


def test_scoped_deadline_while_waiting_for_owner_lock_never_invokes_late_read(monkeypatch):
    """Another authorized scope may block; a queued read must not run late."""
    from threading import Event
    from time import sleep
    from unittest.mock import Mock

    import python.simulation.consumer_scoped_tls as module
    from echelon_forge_sdk.contracts.consumer_process import PipeProtocolError
    from echelon_forge_sdk.contracts.consumer_tls import TLSRequestDeadlineExceeded

    host, routes, created, data = _assembly()
    first_entered, release_first, second_waiting = Event(), Event(), Event()
    authority = ScopedResourceTLSAuthority(host, grants=(
        _grant(routes[0]), _grant(routes[1], "alternate-client", attempts=1),
    ))
    wrapped_read = module._AdmittedResourceRead.read

    def observe_queue(access):
        if access._state.policy.route == routes[1]:
            second_waiting.set()
        return wrapped_read(access)

    monkeypatch.setattr(module._AdmittedResourceRead, "read", observe_queue)
    try:
        # First scope owns a blocking actual owner call, second scope is
        # independently admitted under a different verified principal.
        with _connection(authority, routes[0]) as first:
            a, b = socket.socketpair()
            with a, b, ThreadPoolExecutor(max_workers=3) as worker:
                a.settimeout(4); b.settimeout(4)
                server_ctx = _context("server")
                server_ctx.load_verify_locations(cafile=str(_FIXTURES / "alternate-ca.pem"))
                server = worker.submit(authority.serve, a, context=server_ctx, request_timeout_seconds=0.6)
                client_ctx = _context("client")
                client_ctx.load_cert_chain(_FIXTURES / "alternate-client.pem", _FIXTURES / "alternate-client-key.pem")
                second = SelectedResourceTLSClient(
                    b, context=client_ctx, server_hostname="localhost", peer=_pin("server"),
                    offer=routes[1].offer, selection=routes[1].resource, scoped_selection=routes[1],
                )
                actual_first_read = created[0][0].read
                actual_second_read = Mock(wraps=created[1][0].read)
                monkeypatch.setattr(created[1][0], "read", actual_second_read)

                def block_first():
                    result = actual_first_read()
                    first_entered.set()
                    assert release_first.wait(timeout=3)
                    return result

                monkeypatch.setattr(created[0][0], "read", block_first)
                running_first = worker.submit(first.read)
                try:
                    assert first_entered.wait(timeout=2)
                    running_second = worker.submit(second.read)
                    assert second_waiting.wait(timeout=2)
                    sleep(0.8)  # server's queued read budget cannot survive lock contention
                finally:
                    release_first.set()
                assert running_first.result(timeout=2).data == data
                with pytest.raises(PipeProtocolError):
                    running_second.result(timeout=2)
                with pytest.raises(TLSRequestDeadlineExceeded):
                    server.result(timeout=2)
                assert actual_second_read.call_count == 0
                assert second.closed and created[1][0].closed
            # No actual owner invocation: the second grant's sole read budget
            # remains available on an explicitly re-admitted new attachment.
            with _connection(authority, routes[1], "alternate-client") as retry_client:
                assert retry_client.read().data == data
            _denied(authority, routes[1], "alternate-client")
        assert not host.closed
    finally:
        authority.close()
        host.close()
