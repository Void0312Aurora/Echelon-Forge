"""Detached selected checkpoint evidence, never transferable state or authority."""

from __future__ import annotations

from dataclasses import dataclass, field
import json

from echelon_forge_sdk.composition.byte_facts import raw_sha256
from echelon_forge_sdk.composition.declarations import ContentPin
from echelon_forge_sdk.composition.identity import canonical_v2_bytes
from echelon_forge_sdk.contracts.consumer_bytes import PinnedByteSelection
from echelon_forge_sdk.contracts.consumer_capabilities import ConsumerCapabilityFamily
from echelon_forge_sdk.contracts.consumer_host import ConsumerServiceSelection
from echelon_forge_sdk.contracts.runtime_identity_projection import (
    DIGEST_PROFILE,
    is_runtime_identity_sha256,
    read_runtime_identity,
)


NEUTRAL_RECORD_CHECKPOINT_EVIDENCE = ConsumerServiceSelection(
    ConsumerCapabilityFamily.STATE_TRANSFER,
    "ef.neutral_record.checkpoint_evidence", "1",
)
CHECKPOINT_EVIDENCE_SCHEMA = "ef.neutral_record.checkpoint_evidence.v1"


def _identity(data: bytes) -> None:
    if type(data) is not bytes:
        raise TypeError("expected detached native World identity bytes")
    # This is shape/canonicality validation only. Independent selection binds
    # the entire metadata below, not a pin inferred from supplied evidence.
    read_runtime_identity(data, expected_kind="runtime_world_ref", expected_sha256=raw_sha256(data))


@dataclass(frozen=True)
class NeutralRecordCheckpointMetadata:
    """Actual owner metadata of a captured clone of the selected record World.

    The source identity is historical provenance, not a current attachment.
    The distinct captured identity describes the private clone, not a locator
    or access to that clone. Snapshot facts retain the native owner's existing
    digest semantics, not a complete checkpoint/transfer identity. Resource
    pins describe the selected record schema, not its dynamic text contents.
    Constructing these detached values establishes neither owner admission
    nor artifact provenance.
    """

    historical_source_world: bytes = field(repr=False)
    captured_state_world: bytes = field(repr=False)
    step: int
    state_digest: str
    event_cursor: int
    rng_digest: str
    terminated: bool
    episode_seed: int
    descriptor_pin: ContentPin
    artifact_pin: ContentPin

    def __post_init__(self) -> None:
        _identity(self.historical_source_world)
        _identity(self.captured_state_world)
        if self.historical_source_world == self.captured_state_world:
            raise ValueError("expected distinct source and captured World identities")
        if any(type(value) is not int or not 0 <= value < 2**64 for value in (
            self.step, self.event_cursor, self.episode_seed,
        )):
            raise ValueError("expected native uint64 snapshot facts")
        if self.event_cursor != self.step or type(self.terminated) is not bool:
            raise ValueError("expected detached native snapshot cursor and termination facts")
        if not all(is_runtime_identity_sha256(value) for value in (self.state_digest, self.rng_digest)):
            raise ValueError("expected native snapshot digest facts")
        if any(
            type(pin) is not ContentPin or pin.profile != DIGEST_PROFILE or not is_runtime_identity_sha256(pin.digest)
            for pin in (self.descriptor_pin, self.artifact_pin)
        ):
            raise ValueError("expected exact raw record resource pins")

    def canonical_bytes(self) -> bytes:
        """Encode these metadata facts only; no opaque native state is emitted."""
        return canonical_v2_bytes({
            "schema_version": CHECKPOINT_EVIDENCE_SCHEMA,
            "historical_source_world": json.loads(self.historical_source_world),
            "captured_state_world": json.loads(self.captured_state_world),
            "snapshot_facts": {
                "step": str(self.step),
                "state_digest": self.state_digest,
                "event_cursor": str(self.event_cursor),
                "rng_digest": self.rng_digest,
                "terminated": self.terminated,
                "episode_seed": str(self.episode_seed),
            },
            "descriptor_pin": {"profile": self.descriptor_pin.profile, "digest": self.descriptor_pin.digest},
            "artifact_pin": {"profile": self.artifact_pin.profile, "digest": self.artifact_pin.digest},
        })


@dataclass(frozen=True)
class NeutralRecordCheckpointEvidence:
    """Immutable selected metadata, not a restore handle or a serialized checkpoint."""

    selection: PinnedByteSelection
    metadata: NeutralRecordCheckpointMetadata

    def __post_init__(self) -> None:
        if type(self.selection) is not PinnedByteSelection or type(self.metadata) is not NeutralRecordCheckpointMetadata:
            raise TypeError("expected a pinned metadata selection and detached checkpoint metadata")
        if not self.selection.matches(self.metadata.canonical_bytes()):
            raise ValueError("checkpoint metadata does not match independently selected bytes")
