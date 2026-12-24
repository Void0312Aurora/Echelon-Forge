"""Pure client access contracts; owner integration is tested separately."""

from uuid import uuid4

import pytest

from echelon_forge_sdk.client.transport import (
    ConsumerConnection,
    ConsumerTransport,
    EmbeddedConsumerTransport,
)
from echelon_forge_sdk.contracts.consumer_capabilities import ConsumerCapabilityFamily, ConsumerDeploymentMode
from echelon_forge_sdk.contracts.consumer_host import (
    ConsumerHostSelectionAccess, ConsumerRefusal, ConsumerRefusalReason, ConsumerServiceSelection,
    LocalOwnerScopeRef, LocalOwnerScopeSelectionAccess, LocalOwnerServiceSelection,
)


@pytest.mark.parametrize("boundary", (ConsumerConnection, ConsumerTransport))
def test_held_connected_client_boundary_cannot_be_instantiated(boundary):
    with pytest.raises(TypeError):
        boundary()


class _ProbeSession:
    """Test double for client cleanup only, never evidence of owner admission."""

    def __init__(self, *, fail_close=False):
        self.closed = False
        self.close_attempts = 0
        self.fail_close = fail_close

    def close(self):
        self.close_attempts += 1
        self.closed = True
        if self.fail_close:
            raise RuntimeError("unexpected session cleanup failure")


class _ProbeEndpoint:
    deployment_mode = ConsumerDeploymentMode.EMBEDDED

    def __init__(self):
        self.selections = []
        self.sessions = []

    def attach(self, selection):
        self.selections.append(selection)
        if selection == "refused":
            raise ConsumerRefusal(ConsumerRefusalReason.OWNER_REFUSED)
        session = _ProbeSession(fail_close=selection == "fail-close")
        self.sessions.append(session)
        return session

    def close(self):
        pytest.fail("a consumer connection must not terminate its endpoint")


def test_embedded_connection_scopes_attachment_and_preserves_owner_refusals():
    endpoint = _ProbeEndpoint()
    transport = EmbeddedConsumerTransport()
    first = transport.connect(endpoint)
    second = transport.connect(endpoint)
    access = first.host
    assert first.host.deployment_mode is ConsumerDeploymentMode.EMBEDDED
    assert first.host is not endpoint
    assert not hasattr(access, "close")
    a = access.attach("first")
    a.close()
    b = first.host.attach("second")
    c = second.host.attach("independent")
    with pytest.raises(ConsumerRefusal) as exc:
        access.attach("refused")
    assert exc.value.reason is ConsumerRefusalReason.OWNER_REFUSED
    first.close()
    first.close()
    assert a.close_attempts == 1  # an earlier closed session was pruned
    assert b.closed and not c.closed
    with pytest.raises(ConsumerRefusal) as exc:
        access.attach("unexpected")
    assert exc.value.reason is ConsumerRefusalReason.LOCAL_ACCESS_CLOSED
    assert endpoint.selections == ["first", "second", "independent", "refused"]
    second.close()
    assert c.closed


@pytest.mark.parametrize("mode", (ConsumerDeploymentMode.REMOTE, ConsumerDeploymentMode.OFFLINE))
def test_embedded_transport_refuses_other_modes_without_fallback(mode):
    endpoint = _ProbeEndpoint()
    endpoint.deployment_mode = mode
    with pytest.raises(ConsumerRefusal) as exc:
        EmbeddedConsumerTransport().connect(endpoint)
    assert exc.value.reason is ConsumerRefusalReason.UNSUPPORTED_CONTRACT
    assert endpoint.selections == []


def test_connection_cleanup_attempts_all_sessions_even_on_unexpected_failure():
    endpoint = _ProbeEndpoint()
    connection = EmbeddedConsumerTransport().connect(endpoint)
    access = connection.host
    first = access.attach("first")
    failing = access.attach("fail-close")
    last = access.attach("last")
    with pytest.raises(RuntimeError, match="unexpected session cleanup failure"):
        connection.close()
    assert all(session.closed for session in (first, failing, last))
    with pytest.raises(ConsumerRefusal) as exc:
        access.attach("again")
    assert exc.value.reason is ConsumerRefusalReason.LOCAL_ACCESS_CLOSED
    connection.close()  # already disconnected; never claims owner effect rollback


def test_discovery_is_exact_connection_scoped_and_optional():
    selection = ConsumerServiceSelection(ConsumerCapabilityFamily.WORLD_ENTITY_ACCESS, "example.read", "1")

    class _SelectionEndpoint(_ProbeEndpoint):
        def available_selections(self):
            return (selection,)

    endpoint = _SelectionEndpoint()
    first = EmbeddedConsumerTransport().connect(endpoint)
    second = EmbeddedConsumerTransport().connect(endpoint)
    access = first.host
    assert isinstance(access, ConsumerHostSelectionAccess)
    assert access.available_selections() == first.available_selections() == (selection,)
    assert endpoint.selections == []  # discovery never attaches
    first.close()
    with pytest.raises(ConsumerRefusal) as exc:
        access.available_selections()
    assert exc.value.reason is ConsumerRefusalReason.LOCAL_ACCESS_CLOSED
    assert second.available_selections() == (selection,)
    second.close()
    legacy = EmbeddedConsumerTransport().connect(_ProbeEndpoint())
    with pytest.raises(ConsumerRefusal) as exc:
        legacy.available_selections()
    assert exc.value.reason is ConsumerRefusalReason.UNIMPLEMENTED


@pytest.mark.parametrize("offers", ([], ("not a selection",)))
def test_discovery_rejects_malformed_endpoint_offers(offers):
    class _SelectionEndpoint(_ProbeEndpoint):
        def available_selections(self):
            return offers

    connection = EmbeddedConsumerTransport().connect(_SelectionEndpoint())
    with pytest.raises(ConsumerRefusal) as exc:
        connection.available_selections()
    assert exc.value.reason is ConsumerRefusalReason.UNSUPPORTED_CONTRACT


def test_scoped_discovery_does_not_infer_unscoped_selector_and_preserves_connection_lifetime():
    selection = ConsumerServiceSelection(ConsumerCapabilityFamily.WORLD_ENTITY_ACCESS, "example.read", "1")
    incarnation = uuid4()
    first_scope = LocalOwnerServiceSelection(LocalOwnerScopeRef(incarnation, uuid4()), selection)
    second_scope = LocalOwnerServiceSelection(LocalOwnerScopeRef(incarnation, uuid4()), selection)

    class _ScopedEndpoint(_ProbeEndpoint):
        def available_scoped_selections(self):
            return first_scope, second_scope

    endpoint = _ScopedEndpoint()
    first = EmbeddedConsumerTransport().connect(endpoint)
    second = EmbeddedConsumerTransport().connect(endpoint)
    assert isinstance(first.host, LocalOwnerScopeSelectionAccess)
    assert first.available_scoped_selections() == second.host.available_scoped_selections() == (first_scope, second_scope)
    with pytest.raises(ConsumerRefusal) as exc:
        first.available_selections()
    assert exc.value.reason is ConsumerRefusalReason.UNIMPLEMENTED
    assert not endpoint.selections
    preserved = first.host
    first.close()
    with pytest.raises(ConsumerRefusal) as exc:
        preserved.available_scoped_selections()
    assert exc.value.reason is ConsumerRefusalReason.LOCAL_ACCESS_CLOSED
    assert second.available_scoped_selections() == (first_scope, second_scope)
    second.close()
    legacy = EmbeddedConsumerTransport().connect(_ProbeEndpoint())
    with pytest.raises(ConsumerRefusal) as exc:
        legacy.available_scoped_selections()
    assert exc.value.reason is ConsumerRefusalReason.UNIMPLEMENTED


@pytest.mark.parametrize("variant", ("list", "bare", "duplicate", "different_host"))
def test_scoped_discovery_refuses_malformed_or_mixed_host_offers(variant):
    selection = ConsumerServiceSelection(ConsumerCapabilityFamily.WORLD_ENTITY_ACCESS, "example.read", "1")
    scoped = LocalOwnerServiceSelection(LocalOwnerScopeRef(uuid4(), uuid4()), selection)
    offers = {
        "list": [scoped],
        "bare": (selection,),
        "duplicate": (scoped, scoped),
        "different_host": (scoped, LocalOwnerServiceSelection(LocalOwnerScopeRef(uuid4(), uuid4()), selection)),
    }[variant]

    class _ScopedEndpoint(_ProbeEndpoint):
        def available_scoped_selections(self):
            return offers

    connection = EmbeddedConsumerTransport().connect(_ScopedEndpoint())
    with pytest.raises(ConsumerRefusal) as exc:
        connection.available_scoped_selections()
    assert exc.value.reason is ConsumerRefusalReason.UNSUPPORTED_CONTRACT
