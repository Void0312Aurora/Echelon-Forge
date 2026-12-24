"""Inspect actual neutral checkpoint metadata, never the owner or restore capability."""

from __future__ import annotations

from dataclasses import FrozenInstanceError, replace

import pytest

from python.runtime_bootstrap import ensure_repo_imports

ensure_repo_imports()

from echelon_forge_sdk.composition.byte_facts import raw_sha256  # noqa: E402
from echelon_forge_sdk.composition.declarations import ContentPin  # noqa: E402
from echelon_forge_sdk.contracts.consumer_bytes import PinnedByteSelection  # noqa: E402
from echelon_forge_sdk.contracts.consumer_capabilities import ConsumerDeploymentMode  # noqa: E402
from echelon_forge_sdk.contracts.consumer_checkpoint import (  # noqa: E402
    NEUTRAL_RECORD_CHECKPOINT_EVIDENCE,
    NeutralRecordCheckpointEvidence,
)
from echelon_forge_sdk.contracts.consumer_host import (  # noqa: E402
    ConsumerRefusal,
    ConsumerRefusalReason,
    SelectedReadService,
)
from echelon_forge_sdk.contracts.runtime_identity_projection import DIGEST_PROFILE  # noqa: E402
from python.simulation.consumer_checkpoint import NeutralRecordCheckpointConsumerService  # noqa: E402
from python.simulation.consumer_host import EmbeddedReadHost  # noqa: E402
from python.simulation.native_identity_projection import project_native_world_ref  # noqa: E402
from python.simulation.neutral_record_transfer import (  # noqa: E402
    NeutralRecordTransferError,
    capture_world_record_checkpoint,
    describe_world_record_checkpoint,
    record_world_text,
    restore_world_record_checkpoint,
)
from tests.runtime.bindings.consumer_neutral_owner_fixtures import (  # noqa: E402
    _branch_record,
    _endpoint,
    _selection,
)

ROUTE = NEUTRAL_RECORD_CHECKPOINT_EVIDENCE


def _pin(data):
    return PinnedByteSelection(ContentPin(DIGEST_PROFILE, raw_sha256(data)), len(data))


def _service(checkpoint, selected, *, ref=ROUTE.contract_ref, version=ROUTE.contract_version):
    return NeutralRecordCheckpointConsumerService(checkpoint, selected, contract_ref=ref, contract_version=version)


def _assembly():
    # The trusted assembly independently observes the actual owner at capture,
    # and hands a fixed descriptor pin and exact length to the consumer.
    branch, source, owner = _branch_record()
    assert branch.step_pilot_actions([])
    world = _selection(branch)
    source = replace(source, expected=record_world_text(source, world, "laboratory captured Ω\n"))
    checkpoint = capture_world_record_checkpoint(world, source)
    metadata = describe_world_record_checkpoint(checkpoint)
    selected = _pin(metadata.canonical_bytes())
    return branch, world, source, owner, checkpoint, metadata, selected


def _refusal(service, diagnostic):
    with pytest.raises(ConsumerRefusal) as error:
        service.read()
    assert error.value.reason is ConsumerRefusalReason.OWNER_REFUSED
    assert diagnostic in error.value.diagnostic


def test_actual_private_checkpoint_metadata_remains_historical_without_owner_access():
    branch, world, source, owner, checkpoint, metadata, selected = _assembly()
    first: SelectedReadService[NeutralRecordCheckpointEvidence] = _service(checkpoint, selected)
    second = _service(checkpoint, selected)
    reading = first.read()
    assert reading.selection == selected and reading.metadata == metadata
    assert first.family is ROUTE.family and first.deployment_mode is ConsumerDeploymentMode.EMBEDDED
    assert first.contract_ref == ROUTE.contract_ref and first.contract_version == ROUTE.contract_version
    assert metadata.historical_source_world == project_native_world_ref(world.world_ref)[0]
    assert metadata.captured_state_world != metadata.historical_source_world
    # Independently restored native owners still have the captured state facts
    # but NOT the checkpoint private identity. Restoration stays owner-only.
    receiver, receiver_owner = _endpoint()
    restored = restore_world_record_checkpoint(checkpoint, receiver)
    assert receiver_owner.is_current(restored.record)
    assert metadata.captured_state_world != project_native_world_ref(restored.branch.runtime_world_ref())[0]
    facts = restored.branch.snapshot_facts()
    assert (
        metadata.step, metadata.state_digest, metadata.event_cursor,
        metadata.rng_digest, metadata.terminated, metadata.episode_seed,
    ) == (facts.step, facts.state_digest, facts.event_cursor, facts.rng_digest, facts.terminated, facts.episode_seed)
    assert metadata.descriptor_pin == source.descriptor_pin and metadata.artifact_pin == source.artifact_pin
    assert b"laboratory captured" not in metadata.canonical_bytes()
    assert not hasattr(reading, "checkpoint") and not hasattr(metadata, "restore")
    with pytest.raises(FrozenInstanceError):
        metadata.step = -1
    assert owner.is_current(source.expected)
    assert branch.validate_snapshot_expectation(world.expectation).current()

    # Original native branch and record advance, then retire independently.
    assert branch.step_pilot_actions([])
    newer = _selection(branch)
    rewritten = record_world_text(source, newer, "later unrelated content")
    assert owner.is_current(rewritten)
    source.roster.close()
    assert not owner.is_current(rewritten)
    assert not branch.validate_snapshot_expectation(world.expectation).current()
    assert checkpoint.valid()
    assert second.read() == reading

    first.close()
    first.close()
    assert first.closed and not second.closed and checkpoint.valid()
    with pytest.raises(ConsumerRefusal) as error:
        first.read()
    assert error.value.reason is ConsumerRefusalReason.LOCAL_ACCESS_CLOSED

    checkpoint.close()
    assert not checkpoint.valid()
    _refusal(second, "checkpoint_retired")
    assert reading.metadata == metadata
    assert selected.matches(reading.metadata.canonical_bytes())
    assert restored.branch.valid() and receiver_owner.is_current(restored.record)
    with pytest.raises(NeutralRecordTransferError, match="checkpoint_retired"):
        describe_world_record_checkpoint(checkpoint)


def test_no_other_checkpoint_can_be_substituted_even_with_same_source_and_native_facts():
    branch, world, source, owner, checkpoint, metadata, selected = _assembly()
    another = capture_world_record_checkpoint(world, source)
    another_metadata = describe_world_record_checkpoint(another)
    assert another_metadata.historical_source_world == metadata.historical_source_world
    assert another_metadata.state_digest == metadata.state_digest
    assert another_metadata.captured_state_world != metadata.captured_state_world
    _refusal(_service(another, selected), "checkpoint_metadata_mismatch")
    _refusal(_service(checkpoint, replace(selected, size_bytes=0)), "checkpoint_metadata_mismatch")
    _refusal(_service(checkpoint, replace(selected, pin=ContentPin(DIGEST_PROFILE, "0" * 64))),
             "checkpoint_metadata_mismatch")
    _refusal(_service(metadata, selected), "checkpoint_owner_unsupported")
    assert owner.is_current(source.expected) and checkpoint.valid() and another.valid()
    assert branch.validate_snapshot_expectation(world.expectation).current()


def test_owner_refuses_stale_private_checkpoint_expectation():
    _, _, _, _, checkpoint, metadata, selected = _assembly()
    # Test-only fault injection at the checkpoint owner boundary. No public
    # read exposes the private clone and no consumer can advance it.
    assert checkpoint._state.world.owner.step_pilot_actions([])
    assert not checkpoint.valid()
    _refusal(_service(checkpoint, selected), "world_state_not_current")
    with pytest.raises(NeutralRecordTransferError, match="world_state_not_current"):
        describe_world_record_checkpoint(checkpoint)
    assert selected.matches(metadata.canonical_bytes())


@pytest.mark.parametrize("ref,version", [("not-this-contract", "1"), (ROUTE.contract_ref, "2")])
def test_exact_contract_selection(ref, version):
    # Explicit wrong ref/version refuses before selecting an owner.
    # (The parameterized values are ordinary contract strings.)
    _, _, _, _, checkpoint, _, selected = _assembly()
    with pytest.raises(ConsumerRefusal) as error:
        _service(checkpoint, selected, ref=ref, version=version)
    assert error.value.reason is ConsumerRefusalReason.UNSUPPORTED_CONTRACT
    assert checkpoint.valid()


def test_existing_embedded_host_adopts_actual_selected_checkpoint_read():
    _, _, _, _, checkpoint, metadata, selected = _assembly()
    host = EmbeddedReadHost(ROUTE, lambda: _service(checkpoint, selected))
    session = host.attach(ROUTE)
    reader = session.service(ROUTE.family, contract_ref=ROUTE.contract_ref, contract_version=ROUTE.contract_version)
    assert reader.read() == NeutralRecordCheckpointEvidence(selected, metadata)
    host.close()
    assert checkpoint.valid()
    assert reader.closed
    with pytest.raises(ConsumerRefusal) as error:
        reader.read()
    assert error.value.reason is ConsumerRefusalReason.LOCAL_ACCESS_CLOSED
