"""Qualification of the static raw-resource byte ingress only."""

from __future__ import annotations

import hashlib
from typing import Any

import pytest

from python.tasking_contracts.policy import (
    PolicyCheckpoint,
    PolicyCheckpointLoadError,
    load_policy_checkpoint,
)


_RESOURCE = b"neutral static artifact"


def _descriptor() -> PolicyCheckpoint:
    return PolicyCheckpoint(
        checkpoint_ref="artifact://laboratory/neutral-record",
        artifact_sha256=hashlib.sha256(_RESOURCE).hexdigest(),
        policy_id="neutral-record",
        policy_version="1",
        observation_view_ref="neutral-record-view",
        observation_major=1,
        observation_minor=0,
        action_interface_ref="neutral-record-interface",
        action_major=1,
        action_minor=0,
        owner_ref="laboratory-record-owner",
    )


class _InertReceipt:
    """Protocol-only test stand-in: no behavior may execute."""

    def reset(self, **kwargs: Any) -> None:
        pytest.fail("static resource qualification must not execute reset")

    def decide(self, **kwargs: Any) -> None:
        pytest.fail("static resource qualification must not execute decide")

    def close(self) -> None:
        pytest.fail("static resource qualification must not execute close")


@pytest.mark.parametrize(
    "artifact",
    [0, True, [65, 66], (65, 66), "neutral artifact text", object()],
    ids=["integer", "boolean", "list", "tuple", "text", "object"],
)
def test_static_resource_rejects_unsupported_artifact_type_before_digest(artifact: Any) -> None:
    """Reject values outside the declared byte input contract without coercion."""

    def unexpected_owner_loader(value: bytes) -> Any:
        pytest.fail("invalid input must not cross the static resource boundary")

    with pytest.raises(
        PolicyCheckpointLoadError, match=r"^policy\.checkpoint_artifact_bytes_invalid$"
    ):
        load_policy_checkpoint(
            _descriptor(), artifact, owner_loader=unexpected_owner_loader
        )


@pytest.mark.parametrize("input_type", [bytes, bytearray, memoryview])
def test_static_resource_preserves_exact_verified_immutable_bytes(input_type: type) -> None:
    artifact = input_type(_RESOURCE)
    receipt = _InertReceipt()
    accepted: list[bytes] = []

    def inert_owner_loader(value: bytes) -> _InertReceipt:
        accepted.append(value)
        return receipt

    loaded = load_policy_checkpoint(_descriptor(), artifact, owner_loader=inert_owner_loader)
    assert loaded is receipt
    assert len(accepted) == 1
    assert type(accepted[0]) is bytes
    assert accepted[0] == _RESOURCE
    if isinstance(artifact, bytearray):
        artifact[0] = ord("X")
        assert accepted[0] == _RESOURCE


def test_static_resource_reread_of_released_view_has_existing_bytes_invalid_diagnostic() -> None:
    artifact = memoryview(_RESOURCE)
    artifact.release()

    def unexpected_owner_loader(value: bytes) -> Any:
        pytest.fail("invalid view must not cross the static resource boundary")

    with pytest.raises(
        PolicyCheckpointLoadError, match=r"^policy\.checkpoint_artifact_bytes_invalid$"
    ):
        load_policy_checkpoint(
            _descriptor(), artifact, owner_loader=unexpected_owner_loader
        )
