"""Passive checkpoint metadata contracts use exact existing Runtime identities."""

from __future__ import annotations

from dataclasses import FrozenInstanceError, replace
import json

import pytest

from echelon_forge_sdk.composition.byte_facts import raw_sha256
from echelon_forge_sdk.composition.declarations import ContentPin
from echelon_forge_sdk.contracts.consumer_bytes import PinnedByteSelection
from echelon_forge_sdk.contracts.consumer_capabilities import ConsumerCapabilityFamily
from echelon_forge_sdk.contracts.consumer_checkpoint import (
    CHECKPOINT_EVIDENCE_SCHEMA,
    NEUTRAL_RECORD_CHECKPOINT_EVIDENCE,
    NeutralRecordCheckpointEvidence,
    NeutralRecordCheckpointMetadata,
)
from echelon_forge_sdk.contracts.runtime_identity_projection import (
    DIGEST_PROFILE,
    RuntimeIdentityProjectionError,
    project_runtime_identity,
)


def _world(generation: int) -> bytes:
    return project_runtime_identity("runtime_world_ref", {
        "incarnation": {
            "host": {"host_id": {"high": 1, "low": 2**64 - 1}, "boot_id": {"high": 2, "low": 3}},
            "incarnation_epoch": 1,
        },
        "world_slot": 0,
        "world_generation": generation,
    })[0]


def _metadata() -> NeutralRecordCheckpointMetadata:
    return NeutralRecordCheckpointMetadata(
        historical_source_world=_world(1),
        captured_state_world=_world(2),
        step=2**64 - 1,
        state_digest="a" * 64,
        event_cursor=2**64 - 1,
        rng_digest="b" * 64,
        terminated=False,
        episode_seed=2**64 - 1,
        descriptor_pin=ContentPin(DIGEST_PROFILE, "c" * 64),
        artifact_pin=ContentPin(DIGEST_PROFILE, "d" * 64),
    )


def test_checkpoint_metadata_preserves_exact_full_width_facts_without_owner_or_payload():
    metadata = _metadata()
    data = metadata.canonical_bytes()
    document = json.loads(data)
    assert document["schema_version"] == CHECKPOINT_EVIDENCE_SCHEMA
    assert document["historical_source_world"] == json.loads(metadata.historical_source_world)
    assert document["captured_state_world"] == json.loads(metadata.captured_state_world)
    assert document["snapshot_facts"]["step"] == str(2**64 - 1)
    assert document["snapshot_facts"]["event_cursor"] == str(2**64 - 1)
    assert document["snapshot_facts"]["episode_seed"] == str(2**64 - 1)
    assert document["snapshot_facts"]["terminated"] is False
    assert document["descriptor_pin"]["digest"] == metadata.descriptor_pin.digest
    assert document["artifact_pin"]["digest"] == metadata.artifact_pin.digest
    selection = PinnedByteSelection(ContentPin(DIGEST_PROFILE, raw_sha256(data)), len(data))
    evidence = NeutralRecordCheckpointEvidence(selection, metadata)
    assert evidence.metadata is metadata
    assert NEUTRAL_RECORD_CHECKPOINT_EVIDENCE.family is ConsumerCapabilityFamily.STATE_TRANSFER
    for value in (metadata, evidence):
        for name in ("owner", "branch", "expectation", "restore", "payload", "text", "grant"):
            assert not hasattr(value, name)
    with pytest.raises(FrozenInstanceError):
        metadata.step = 0
    with pytest.raises(ValueError, match="independently selected"):
        replace(evidence, metadata=replace(metadata, state_digest="e" * 64))
    with pytest.raises(ValueError, match="independently selected"):
        replace(evidence, selection=replace(selection, size_bytes=0))


@pytest.mark.parametrize("changes,error", [
    ({"historical_source_world": _world(2)}, ValueError),
    ({"historical_source_world": _world(1) + b"\n"}, RuntimeIdentityProjectionError),
    ({"captured_state_world": b"{}"}, RuntimeIdentityProjectionError),
    ({"captured_state_world": bytearray(_world(2))}, TypeError),
    ({"step": -1}, ValueError),
    ({"event_cursor": 0}, ValueError),
    ({"episode_seed": 2**64}, ValueError),
    ({"episode_seed": True}, ValueError),
    ({"terminated": 1}, ValueError),
    ({"state_digest": "A" * 64}, ValueError),
    ({"rng_digest": None}, ValueError),
    ({"descriptor_pin": ContentPin("not-raw", "c" * 64)}, ValueError),
    ({"artifact_pin": ContentPin(DIGEST_PROFILE, "0" * 63)}, ValueError),
])
def test_checkpoint_metadata_rejects_malformed_detached_values(changes, error):
    with pytest.raises(error):
        replace(_metadata(), **changes)
