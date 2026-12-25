"""Qualification of the static raw-resource byte ingress only."""

from __future__ import annotations

import hashlib
import json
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


def test_static_declaration_round_trip_preserves_exact_persisted_fields() -> None:
    original = _descriptor()
    exported = json.loads(json.dumps(original.as_dict()))
    assert tuple(exported) == (
        "schema_version", "checkpoint_ref", "artifact_sha256", "policy_id",
        "policy_version", "observation_view_ref", "observation_major", "observation_minor",
        "action_interface_ref", "action_major", "action_minor", "owner_ref",
    )
    restored = PolicyCheckpoint.from_dict(exported)
    assert restored == original and restored is not original
    assert restored.as_dict() == exported
    assert list(restored.as_dict()) == list(exported)
    exported["owner_ref"] = "different-laboratory-record-owner"
    exported["checkpoint_ref"] = "artifact://laboratory/other-record"
    exported["policy_version"] = "2"
    replacement = PolicyCheckpoint.from_dict(exported)
    assert original == restored and restored != replacement
    assert replacement.as_dict() == exported


@pytest.mark.parametrize("missing", ["schema_version", "owner_ref", "artifact_sha256"])
def test_static_metadata_reader_rejects_missing_required_field(missing: str) -> None:
    metadata = _descriptor().as_dict()
    del metadata[missing]
    with pytest.raises(ValueError) as error:
        PolicyCheckpoint.from_dict(metadata)
    assert str(error.value) == (
        f"policy.checkpoint_metadata_fields_invalid:missing=['{missing}'],unexpected=[]"
    )


def test_static_metadata_reader_rejects_unknown_fields() -> None:
    metadata = _descriptor().as_dict()
    metadata["unknown_metadata"] = "ordinary additional data"
    with pytest.raises(ValueError) as error:
        PolicyCheckpoint.from_dict(metadata)
    assert str(error.value) == (
        "policy.checkpoint_metadata_fields_invalid:missing=[],unexpected=['unknown_metadata']"
    )


@pytest.mark.parametrize(
    ("metadata", "diagnostic"),
    [([], "object_invalid"), ({1: "ordinary record"}, "key_invalid")],
)
def test_static_metadata_reader_rejects_invalid_mapping_shape(
    metadata: Any, diagnostic: str
) -> None:
    with pytest.raises(ValueError, match=rf"^policy\.checkpoint_metadata_{diagnostic}$"):
        PolicyCheckpoint.from_dict(metadata)


@pytest.mark.parametrize(
    ("field", "value", "diagnostic"),
    [
        (
            "schema_version", "ordinary.unsupported.v2",
            "unsupported policy checkpoint schema version",
        ),
        ("owner_ref", "", "owner_ref must be a non-empty string"),
        ("action_minor", True, "action_minor must be a non-negative integer"),
        ("observation_major", -1, "observation_major must be a non-negative integer"),
        (
            "artifact_sha256", "invalid-digest",
            "artifact_sha256 must be a 64-character hexadecimal digest",
        ),
    ],
)
def test_static_metadata_reader_reuses_existing_field_validation(
    field: str, value: object, diagnostic: str
) -> None:
    metadata = _descriptor().as_dict()
    metadata[field] = value
    with pytest.raises(ValueError, match=rf"^{diagnostic}$"):
        PolicyCheckpoint.from_dict(metadata)


def test_static_metadata_and_bytes_can_be_read_without_a_consumer_callback() -> None:
    checkpoint = PolicyCheckpoint.from_dict(_descriptor().as_dict())
    raw = bytearray(_RESOURCE)
    verified = checkpoint.verified_artifact_bytes(memoryview(raw))
    assert type(verified) is bytes and verified == _RESOURCE
    raw[0] = ord("X")
    assert verified == _RESOURCE
    with pytest.raises(
        PolicyCheckpointLoadError, match=r"^policy\.checkpoint_artifact_digest_mismatch:"
    ):
        checkpoint.verified_artifact_bytes(raw)


def test_static_bytes_reader_rejects_non_bytes_without_a_consumer_callback() -> None:
    checkpoint = _descriptor()
    with pytest.raises(
        PolicyCheckpointLoadError, match=r"^policy\.checkpoint_artifact_bytes_invalid$"
    ):
        checkpoint.verified_artifact_bytes(object())
