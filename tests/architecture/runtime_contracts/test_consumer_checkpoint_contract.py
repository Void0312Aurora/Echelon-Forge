"""Passive checkpoint metadata contracts use exact existing Runtime identities."""

from __future__ import annotations

from dataclasses import FrozenInstanceError, replace
import json

import pytest

from echelon_forge_sdk.composition.byte_facts import raw_sha256
from echelon_forge_sdk.composition.declarations import ContentPin
from echelon_forge_sdk.composition.identity import canonical_v2_bytes
from echelon_forge_sdk.contracts.consumer_bytes import PinnedByteSelection
from echelon_forge_sdk.contracts.consumer_capabilities import ConsumerCapabilityFamily
from echelon_forge_sdk.contracts.consumer_checkpoint import (
    CHECKPOINT_EVIDENCE_SCHEMA,
    NEUTRAL_RECORD_CHECKPOINT_EVIDENCE,
    NeutralRecordCheckpointEvidence,
    NeutralRecordCheckpointMetadata,
)
from echelon_forge_sdk.contracts.consumer_checkpoint_artifacts import (
    MAX_CHECKPOINT_METADATA_BYTES,
    CheckpointMetadataArtifactError,
    CheckpointTextStateArtifactError,
    MAX_CHECKPOINT_TEXT_STATE_BYTES,
    NeutralRecordCheckpointTextState,
    read_checkpoint_metadata_bytes,
    read_checkpoint_metadata_file,
    read_checkpoint_text_state_bytes,
    read_checkpoint_text_state_file,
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


def _pin(data: bytes) -> PinnedByteSelection:
    return PinnedByteSelection(ContentPin(DIGEST_PROFILE, raw_sha256(data)), len(data))


def test_detached_checkpoint_artifact_read_preserves_canonical_bytes(tmp_path):
    metadata = _metadata()
    data = metadata.canonical_bytes()
    selection = _pin(data)
    assert read_checkpoint_metadata_bytes(data, selection=selection) == NeutralRecordCheckpointEvidence(
        selection, metadata,
    )
    path = tmp_path / "captured.json"
    path.write_bytes(data)
    reading = read_checkpoint_metadata_file(path, selection=selection)
    assert reading.metadata.canonical_bytes() == data
    for altered in (data[:-1], data + b" ", data.replace(b'"terminated":false', b'"terminated":true')):
        path.write_bytes(altered)
        with pytest.raises(CheckpointMetadataArtifactError, match="independently selected"):
            read_checkpoint_metadata_file(path, selection=selection)
    path.unlink()
    with pytest.raises(FileNotFoundError):
        read_checkpoint_metadata_file(path, selection=selection)
    with pytest.raises(CheckpointMetadataArtifactError, match="bounds"):
        read_checkpoint_metadata_file(path, selection=replace(selection, size_bytes=MAX_CHECKPOINT_METADATA_BYTES + 1))
    with pytest.raises(CheckpointMetadataArtifactError, match="bounds"):
        read_checkpoint_metadata_bytes(b"", selection=_pin(b""))
    with pytest.raises(CheckpointMetadataArtifactError, match="independently pinned"):
        read_checkpoint_metadata_bytes(data, selection=None)
    with pytest.raises(CheckpointMetadataArtifactError, match="independently selected"):
        read_checkpoint_metadata_bytes(bytearray(data), selection=selection)


@pytest.mark.parametrize("field,value", [
    ("step", "01"), ("step", 1), ("step", True), ("step", "-1"), ("step", "١"),
    ("step", "18446744073709551616"),
    ("event_cursor", "0"), ("episode_seed", "1e+2"),
    ("terminated", "false"), ("terminated", 0),
    ("state_digest", "A" * 64), ("rng_digest", "0" * 63),
    ("extra", None),
])
def test_repinning_invalid_snapshot_shape_does_not_admit_artifact(field, value):
    document = json.loads(_metadata().canonical_bytes())
    document["snapshot_facts"][field] = value
    data = canonical_v2_bytes(document)
    with pytest.raises(CheckpointMetadataArtifactError):
        read_checkpoint_metadata_bytes(data, selection=_pin(data))


def test_repinning_malformed_document_cannot_bypass_contract():
    data = _metadata().canonical_bytes()
    document = json.loads(data)
    wrong_schema = {**document, "schema_version": "ef.neutral_record.checkpoint_evidence.v2"}
    same_world = {**document, "captured_state_world": document["historical_source_world"]}
    wrong_world = {**document, "historical_source_world": {"unexpected": True}}
    wrong_profile = {**document, "artifact_pin": {**document["artifact_pin"], "profile": "other"}}
    extra_pin = {**document, "artifact_pin": {**document["artifact_pin"], "extra": False}}
    missing_field = {name: value for name, value in document.items() if name != "captured_state_world"}
    for altered in [
        b" " + data, b"\xef\xbb\xbf" + data,
        json.dumps(document, ensure_ascii=False).encode("utf-16"),
        b'{"schema_version":null,' + data[1:],
        data.replace(b'"terminated":false', b'"terminated":false,"terminated":false'),
        b'\xff', b'[]', b'[' * 2000 + b']' * 2000,
        *(canonical_v2_bytes(item) for item in [
            wrong_schema, same_world, wrong_world, wrong_profile, extra_pin, missing_field,
        ]),
    ]:
        with pytest.raises(CheckpointMetadataArtifactError):
            read_checkpoint_metadata_bytes(altered, selection=_pin(altered))


def test_checkpoint_file_reader_refuses_nonregular_without_waiting(tmp_path):
    import os

    from echelon_forge_sdk.contracts.consumer_checkpoint_artifacts import read_checkpoint_metadata_file

    if not hasattr(os, "mkfifo"):
        pytest.skip("FIFO fixture requires POSIX")
    pipe = tmp_path / "metadata.fifo"
    os.mkfifo(pipe)
    data = _metadata().canonical_bytes()
    with pytest.raises(CheckpointMetadataArtifactError, match="regular"):
        read_checkpoint_metadata_file(pipe, selection=_pin(data))


def test_checkpoint_text_state_is_explicit_separate_exact_bounded_format(tmp_path):
    state = NeutralRecordCheckpointTextState(_metadata(), "neutral Ω\n e\u0301 \x00")
    data = state.canonical_bytes()
    selected = _pin(data)
    path = tmp_path / "text-state.json"
    path.write_bytes(data)
    evidence = read_checkpoint_text_state_file(path, selection=selected)
    assert evidence.state == state
    assert evidence.state.text == state.text
    assert evidence.state.canonical_bytes() == data
    assert state.text not in repr(state) and "neutral" not in repr(evidence)
    with pytest.raises(CheckpointMetadataArtifactError):
        read_checkpoint_metadata_bytes(data, selection=selected)
    with pytest.raises(CheckpointTextStateArtifactError):
        read_checkpoint_text_state_bytes(state.metadata.canonical_bytes(), selection=_pin(state.metadata.canonical_bytes()))
    with pytest.raises(CheckpointTextStateArtifactError, match="independently selected"):
        read_checkpoint_text_state_bytes(data + b" ", selection=selected)
    with pytest.raises(CheckpointTextStateArtifactError, match="bounds"):
        read_checkpoint_text_state_file(path, selection=replace(selected, size_bytes=MAX_CHECKPOINT_TEXT_STATE_BYTES+1))
    with pytest.raises(ValueError):
        NeutralRecordCheckpointTextState(_metadata(), "\ud800")
    with pytest.raises(CheckpointTextStateArtifactError, match="bounds"):
        NeutralRecordCheckpointTextState(_metadata(), "x" * (MAX_CHECKPOINT_TEXT_STATE_BYTES + 1))
    with pytest.raises(CheckpointTextStateArtifactError, match="bounds"):
        NeutralRecordCheckpointTextState(_metadata(), "\x00" * MAX_CHECKPOINT_TEXT_STATE_BYTES).canonical_bytes()
    path.write_bytes(data + b" ")
    with pytest.raises(CheckpointTextStateArtifactError, match="independently selected"):
        read_checkpoint_text_state_file(path, selection=selected)


def test_checkpoint_text_state_rejects_malformed_repinned_document():
    state = NeutralRecordCheckpointTextState(_metadata(), "real text")
    data = state.canonical_bytes()
    document = json.loads(data)
    nested = document["checkpoint_metadata"]
    wrong_facts = {**nested, "snapshot_facts": {**nested["snapshot_facts"], "event_cursor": "0"}}
    for malformed in (
        data + b" ",
        data.replace(b'"record_text":"real text"', b'"record_text":"real text","record_text":"replacement"'),
        data.replace(b'"terminated":false', b'"terminated":false,"terminated":false'),
        data.replace(b'"real text"', b'"\\ud800"'),
        *(canonical_v2_bytes(value) for value in (
            {**document, "record_text": []}, {**document, "unknown": None},
            {**document, "checkpoint_metadata": wrong_facts},
            {**document, "checkpoint_metadata": []}, {**document, "schema_version": "future"},
        )),
    ):
        with pytest.raises(CheckpointTextStateArtifactError):
            read_checkpoint_text_state_bytes(malformed, selection=_pin(malformed))
