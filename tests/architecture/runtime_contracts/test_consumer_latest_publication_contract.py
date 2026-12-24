"""Stdlib-only passive cursor/position shape, distinct from live authority."""

from dataclasses import FrozenInstanceError, replace

import pytest

from echelon_forge_sdk.composition.declarations import ContentPin
from echelon_forge_sdk.contracts.consumer_capabilities import ConsumerCapabilityFamily
from echelon_forge_sdk.contracts.consumer_host import ConsumerServiceSelection
from echelon_forge_sdk.contracts.consumer_publication import (
    ROOM_TEMPERATURE_PUBLICATION_SERVICE,
    PublicationCursor,
    PublicationPosition,
    PublicationProgress,
    PublicationRefusal,
    PublicationRefusalCode,
    PublicationSource,
    RoomTemperaturePublication,
)
from echelon_forge_sdk.contracts.runtime_identity_projection import (
    DIGEST_PROFILE,
    SCHEMA_VERSION,
    RuntimeIdentityArtifactSelection,
    RuntimeIdentityProjectionError,
    project_runtime_identity,
)


def _source(*, entity_generation=1):
    identity = {
        "world": {
            "incarnation": {
                "host": {
                    "host_id": {"high": 1, "low": 2},
                    "boot_id": {"high": 3, "low": 4},
                },
                "incarnation_epoch": 5,
            },
            "world_slot": 0,
            "world_generation": 6,
        },
        "entity_id": 7,
        "entity_generation": entity_generation,
    }
    payload, digest = project_runtime_identity("runtime_entity_ref", identity)
    return PublicationSource(
        ROOM_TEMPERATURE_PUBLICATION_SERVICE,
        RuntimeIdentityArtifactSelection("runtime_entity_ref", SCHEMA_VERSION, ContentPin(DIGEST_PROFILE, digest)),
        payload,
    )


def test_publication_source_requires_exact_immutable_artifact_bytes():
    source = _source()
    with pytest.raises(FrozenInstanceError):
        source.identity = None
    for damaged in (source.identity_bytes[:-1], source.identity_bytes + b"\n", bytearray(source.identity_bytes)):
        with pytest.raises(RuntimeIdentityProjectionError):
            replace(source, identity_bytes=damaged)
    with pytest.raises(RuntimeIdentityProjectionError):
        replace(source, identity=replace(source.identity, schema_version="future"))
    with pytest.raises(TypeError):
        replace(source, selection=ConsumerServiceSelection(ConsumerCapabilityFamily.WORLD_ENTITY_ACCESS, "x", "1"))
    assert _source() == source
    assert _source(entity_generation=2) != source


def test_cursor_positions_use_uint64_and_explicit_comparison_only():
    source = _source()
    for invalid in (-1, True, 1.5, "1", 1 << 64):
        with pytest.raises(ValueError):
            PublicationCursor(source, invalid)
    first = PublicationCursor(source, 0)
    later = PublicationCursor(source, 3)
    maximum = PublicationCursor(source, (1 << 64) - 1)
    for prior, latest, progress, gap in (
        (None, later, PublicationProgress.BASELINE, None),
        (first, first, PublicationProgress.SAME_INDEX, 0),
        (first, PublicationCursor(source, 1), PublicationProgress.NEXT, 0),
        (first, later, PublicationProgress.GAP, 2),
        (first, maximum, PublicationProgress.GAP, (1 << 64) - 2),
    ):
        position = PublicationPosition(prior, latest)
        assert position.progress is progress
        assert position.skipped_publication_count == gap
    with pytest.raises(PublicationRefusal) as exc:
        PublicationPosition(later, first)
    assert exc.value.code is PublicationRefusalCode.CURSOR_AHEAD_OF_PUBLICATION
    with pytest.raises(PublicationRefusal) as exc:
        PublicationPosition(first, PublicationCursor(_source(entity_generation=2), 3))
    assert exc.value.code is PublicationRefusalCode.WRONG_CURSOR_SOURCE


def test_room_publication_detached_value_shape_cannot_claim_inconsistent_interval_or_scope():
    first = PublicationCursor(_source(), 0)
    initial = RoomTemperaturePublication(
        PublicationPosition(None, first), 285.15, None, "ordinary-room", "0" * 64, "1" * 64, "2" * 64,
    )
    for changes in (
        {"temperature_kelvin": True},
        {"temperature_kelvin": float("inf")},
        {"source_publication_interval_seconds": 0.25},
        {"binding_id": ""},
        {"identity_digest": "not-digest"},
        {"position": PublicationPosition(None, replace(first, publication_index=2))},
        {"position": PublicationPosition(None, replace(
            first, source=replace(first.source, selection=replace(first.source.selection, contract_version="2")),
        ))},
    ):
        with pytest.raises(ValueError):
            replace(initial, **changes)
    newer = replace(initial, position=PublicationPosition(first, replace(first, publication_index=1)),
                    source_publication_interval_seconds=0.25)
    assert newer.position.skipped_publication_count == 0
