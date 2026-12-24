"""Client connection/transport shapes are held, not a usable remote SDK."""

import pytest

from python.consumer_sdk.transport import ConsumerConnection, ConsumerTransport


@pytest.mark.parametrize("boundary", (ConsumerConnection, ConsumerTransport))
def test_held_connected_client_boundary_cannot_be_instantiated(boundary):
    with pytest.raises(TypeError):
        boundary()
