"""Inspect actual neutral checkpoint metadata, never the owner or restore capability."""

from __future__ import annotations

from dataclasses import FrozenInstanceError, replace
from pathlib import Path
import shutil
import subprocess
import sys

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
from echelon_forge_sdk.contracts.consumer_checkpoint_artifacts import (  # noqa: E402
    CheckpointMetadataArtifactError,
    CheckpointTextStateArtifactError,
    read_checkpoint_metadata_file,
    read_checkpoint_text_state_file,
)
from echelon_forge_sdk.contracts.consumer_host import (  # noqa: E402
    ConsumerRefusal,
    ConsumerRefusalReason,
    SelectedReadService,
)
from echelon_forge_sdk.contracts.runtime_identity_projection import DIGEST_PROFILE  # noqa: E402
from python.simulation.consumer_checkpoint import (  # noqa: E402
    NeutralRecordCheckpointConsumerService,
    publish_neutral_record_checkpoint_metadata,
    publish_neutral_record_checkpoint_text_state,
)
from python.simulation.consumer_host import EmbeddedReadHost  # noqa: E402
from python.simulation.native_identity_projection import project_native_world_ref  # noqa: E402
from python.simulation.neutral_record_transfer import (  # noqa: E402
    NeutralRecordTransferError,
    capture_world_record_checkpoint,
    describe_world_record_checkpoint,
    describe_world_record_checkpoint_text_state,
    import_world_record_checkpoint_text_state,
    read_world_record,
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


def test_owner_refuses_stale_private_checkpoint_expectation(tmp_path):
    _, _, _, _, checkpoint, metadata, selected = _assembly()
    # Test-only fault injection at the checkpoint owner boundary. No public
    # read exposes the private clone and no consumer can advance it.
    assert checkpoint._state.world.owner.step_pilot_actions([])
    assert not checkpoint.valid()
    _refusal(_service(checkpoint, selected), "world_state_not_current")
    with pytest.raises(NeutralRecordTransferError, match="world_state_not_current"):
        describe_world_record_checkpoint(checkpoint)
    assert selected.matches(metadata.canonical_bytes())
    path = tmp_path / "stale.json"
    with pytest.raises(ConsumerRefusal, match="world_state_not_current"):
        publish_neutral_record_checkpoint_metadata(checkpoint, path, selection=selected)
    assert not path.exists()
    assert list(tmp_path.iterdir()) == []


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


def test_actual_checkpoint_produces_portable_metadata_after_owner_retirement(tmp_path):
    branch, world, source, owner, checkpoint, metadata, selected = _assembly()
    path = tmp_path / "metadata.json"
    assert publish_neutral_record_checkpoint_metadata(checkpoint, path, selection=selected) == (
        NeutralRecordCheckpointEvidence(selected, metadata)
    )
    assert path.read_bytes() == metadata.canonical_bytes()
    assert b"laboratory captured" not in path.read_bytes()
    assert {p.name for p in tmp_path.iterdir()} == {path.name}

    # Reopening exact historical metadata does not need the actual owner.
    checkpoint.close()
    source.roster.close()
    assert not checkpoint.valid() and not owner.is_current(source.expected)
    assert read_checkpoint_metadata_file(path, selection=selected).metadata == metadata
    with pytest.raises(ConsumerRefusal, match="checkpoint_retired"):
        publish_neutral_record_checkpoint_metadata(checkpoint, tmp_path / "retired.json", selection=selected)
    assert not (tmp_path / "retired.json").exists()

    # Reopen in an isolated process with only an SDK copy, no runtime package,
    # native library, checkout path, or parent process's opaque checkpoint.
    sdk_only = tmp_path / "sdk-only"
    root = Path(__file__).resolve().parents[3]
    shutil.copytree(root / "echelon_forge_sdk", sdk_only / "echelon_forge_sdk",
                    ignore=shutil.ignore_patterns("__pycache__"))
    result = subprocess.run([
        sys.executable, "-I", "-S", "-B", "-c", """
import importlib.util
from pathlib import Path
import sys
sys.path.insert(0, sys.argv[1])
assert importlib.util.find_spec('python') is None and importlib.util.find_spec('ef_py') is None
from echelon_forge_sdk.composition.declarations import ContentPin
from echelon_forge_sdk.contracts.consumer_bytes import PinnedByteSelection
from echelon_forge_sdk.contracts.consumer_checkpoint_artifacts import read_checkpoint_metadata_file
selection = PinnedByteSelection(ContentPin('raw-file-sha256.v1', sys.argv[3]), int(sys.argv[4]))
path = Path(sys.argv[2])
evidence = read_checkpoint_metadata_file(path, selection=selection)
assert evidence.metadata.canonical_bytes() == path.read_bytes()
assert not hasattr(evidence, 'checkpoint') and not hasattr(evidence.metadata, 'restore')
print(evidence.metadata.state_digest)
""", str(sdk_only), str(path), selected.pin.digest, str(selected.size_bytes),
    ], cwd=tmp_path, capture_output=True, text=True, check=True)
    assert result.stdout.strip() == metadata.state_digest

    path.write_bytes(path.read_bytes() + b" ")
    with pytest.raises(CheckpointMetadataArtifactError, match="independently selected"):
        read_checkpoint_metadata_file(path, selection=selected)


def test_checkpoint_publication_refuses_substitution_and_existing_paths(tmp_path):
    _, world, source, _, checkpoint, metadata, selected = _assembly()
    another = capture_world_record_checkpoint(world, source)
    path = tmp_path / "metadata.json"
    with pytest.raises(ConsumerRefusal, match="checkpoint_metadata_mismatch"):
        publish_neutral_record_checkpoint_metadata(another, path, selection=selected)
    with pytest.raises(ConsumerRefusal, match="checkpoint_metadata_mismatch"):
        publish_neutral_record_checkpoint_metadata(
            checkpoint, path, selection=replace(selected, pin=ContentPin(DIGEST_PROFILE, "0" * 64)),
        )
    assert not path.exists()
    assert list(tmp_path.iterdir()) == []

    path.write_bytes(b"previous selected artifact")
    with pytest.raises(FileExistsError):
        publish_neutral_record_checkpoint_metadata(checkpoint, path, selection=selected)
    assert path.read_bytes() == b"previous selected artifact"
    assert {p.name for p in tmp_path.iterdir()} == {path.name}

    # No overwrite even when preexisting content is the exact selected bytes.
    path.write_bytes(metadata.canonical_bytes())
    with pytest.raises(FileExistsError):
        publish_neutral_record_checkpoint_metadata(checkpoint, path, selection=selected)
    assert path.read_bytes() == metadata.canonical_bytes()

    assert checkpoint.valid() and another.valid()
    another.close()
    checkpoint.close()


@pytest.mark.parametrize("operation", ["fsync", "link"])
def test_checkpoint_publication_failure_never_publishes_partial_bytes(tmp_path, monkeypatch, operation):
    _, _, _, _, checkpoint, _, selected = _assembly()
    path = tmp_path / "metadata.json"

    def fail_operation(*args):
        raise OSError("injected publication failure")

    monkeypatch.setattr(f"python.simulation.consumer_checkpoint.os.{operation}", fail_operation)
    with pytest.raises(OSError, match="injected publication failure"):
        publish_neutral_record_checkpoint_metadata(checkpoint, path, selection=selected)
    assert not path.exists()
    assert list(tmp_path.iterdir()) == []
    assert checkpoint.valid()
    checkpoint.close()


def test_checkpoint_publication_refuses_existing_symlink(tmp_path):
    _, _, _, _, checkpoint, _, selected = _assembly()
    path = tmp_path / "metadata.json"
    target = tmp_path / "absent-target.json"
    try:
        path.symlink_to(target)
    except (OSError, NotImplementedError):
        checkpoint.close()
        pytest.skip("symlink creation is unavailable in this environment")
    with pytest.raises(FileExistsError):
        publish_neutral_record_checkpoint_metadata(checkpoint, path, selection=selected)
    assert path.is_symlink() and path.readlink() == target and not target.exists()
    assert {p.name for p in tmp_path.iterdir()} == {path.name}
    checkpoint.close()


def test_actual_text_state_publication_and_new_process_owner_import(tmp_path):
    branch, world, source, owner, checkpoint, metadata, _ = _assembly()
    state = describe_world_record_checkpoint_text_state(checkpoint)
    data = state.canonical_bytes()
    selected = _pin(data)
    path = tmp_path / "neutral-record.json"
    assert state.metadata == metadata
    assert state.text == "laboratory captured Ω\n"
    assert state.text.encode()[:-1] in data
    assert b"laboratory captured" not in metadata.canonical_bytes()
    assert publish_neutral_record_checkpoint_text_state(checkpoint, path, selection=selected).state == state
    assert path.read_bytes() == data
    checkpoint.close()
    source.roster.close()
    assert not checkpoint.valid() and not owner.is_current(source.expected)
    assert read_checkpoint_text_state_file(path, selection=selected).state == state
    with pytest.raises(ConsumerRefusal, match="checkpoint_retired"):
        publish_neutral_record_checkpoint_text_state(checkpoint, tmp_path / "retired.json", selection=selected)

    # SDK-only artifact inspection needs no native package or live World.
    sdk_only = tmp_path / "sdk-only-text"
    root = Path(__file__).resolve().parents[3]
    shutil.copytree(root / "echelon_forge_sdk", sdk_only / "echelon_forge_sdk",
                    ignore=shutil.ignore_patterns("__pycache__"))
    inspected = subprocess.run([
        sys.executable, "-I", "-S", "-B", "-c", """
import importlib.util
from pathlib import Path
import sys
sys.path.insert(0, sys.argv[1])
assert importlib.util.find_spec('python') is None and importlib.util.find_spec('ef_py') is None
from echelon_forge_sdk.composition.declarations import ContentPin
from echelon_forge_sdk.contracts.consumer_bytes import PinnedByteSelection
from echelon_forge_sdk.contracts.consumer_checkpoint_artifacts import read_checkpoint_text_state_file
selection = PinnedByteSelection(ContentPin('raw-file-sha256.v1', sys.argv[3]), int(sys.argv[4]))
path = Path(sys.argv[2])
evidence = read_checkpoint_text_state_file(path, selection=selection)
assert evidence.state.canonical_bytes() == path.read_bytes()
assert not hasattr(evidence, 'checkpoint') and not hasattr(evidence.state, 'restore')
print("isolated selected text state")
""", str(sdk_only), str(path), selected.pin.digest, str(selected.size_bytes),
    ], cwd=tmp_path, capture_output=True, text=True, check=True)
    assert inspected.stdout.strip() == "isolated selected text state"

    # Actual independent destination execution/record owner in a new process.
    # Only the artifact, independent selection and ordinary new setup cross
    # the process boundary. No source checkpoint or live Native handle exists.
    result = subprocess.run([
        sys.executable, "-B", "-c", """
from dataclasses import replace
from pathlib import Path
import sys
from python.runtime_bootstrap import ensure_repo_imports
ensure_repo_imports()
from echelon_forge_sdk.composition.declarations import ContentPin
from echelon_forge_sdk.contracts.consumer_bytes import PinnedByteSelection
from echelon_forge_sdk.contracts.consumer_checkpoint_artifacts import read_checkpoint_text_state_file
from python.simulation.native_identity_projection import project_native_world_ref
from python.simulation.neutral_record_transfer import import_world_record_checkpoint_text_state, read_world_record
from tests.runtime.bindings.consumer_neutral_owner_fixtures import _branch_record, _endpoint, _selection
selection = PinnedByteSelection(ContentPin("raw-file-sha256.v1", sys.argv[2]), int(sys.argv[3]))
path = Path(sys.argv[1])
artifact = read_checkpoint_text_state_file(path, selection=selection)
branch, _, _ = _branch_record()
assert branch.step_pilot_actions([])
world = _selection(branch)
assert project_native_world_ref(world.world_ref)[0] not in {
    artifact.state.metadata.historical_source_world, artifact.state.metadata.captured_state_world,
}
destination, owner = _endpoint()
expected = import_world_record_checkpoint_text_state(
    artifact.state.canonical_bytes(), world, destination, selection=selection,
)
assert owner.is_current(expected)
reading = read_world_record(world, replace(destination, expected=expected))
assert reading.text == artifact.state.text
assert reading.world_ref == world.world_ref and reading.copied_from is None
assert branch.validate_snapshot_expectation(world.expectation).current()
assert not owner.is_current(destination.expected)
print("independent record imported")
""", str(path), selected.pin.digest, str(selected.size_bytes),
    ], cwd=Path(__file__).resolve().parents[3], capture_output=True, text=True, check=True)
    assert "independent record imported" in result.stdout


def test_text_state_import_refuses_wrong_pin_resource_world_and_nonempty_destination(tmp_path):
    branch, world, source, owner, checkpoint, _, _ = _assembly()
    state = describe_world_record_checkpoint_text_state(checkpoint)
    data, selected = state.canonical_bytes(), _pin(state.canonical_bytes())
    path = tmp_path / "record.json"
    wrong = replace(selected, pin=ContentPin(DIGEST_PROFILE, "0" * 64))
    with pytest.raises(ConsumerRefusal, match="checkpoint_text_state_mismatch"):
        publish_neutral_record_checkpoint_text_state(checkpoint, path, selection=wrong)
    assert not path.exists()
    another = capture_world_record_checkpoint(world, source)
    with pytest.raises(ConsumerRefusal, match="checkpoint_text_state_mismatch"):
        publish_neutral_record_checkpoint_text_state(another, path, selection=selected)
    another.close()
    publish_neutral_record_checkpoint_text_state(checkpoint, path, selection=selected)
    with pytest.raises(FileExistsError):
        publish_neutral_record_checkpoint_text_state(checkpoint, path, selection=selected)
    assert path.read_bytes() == data

    # Import never implicitly changes admission/resource or current live
    # snapshots. Wrong step refuses even if underlying state digest matches.
    receiver, receiver_owner = _endpoint()
    independent, _, _ = _branch_record()
    initial = _selection(independent)
    with pytest.raises(CheckpointTextStateArtifactError):
        import_world_record_checkpoint_text_state(data, initial, receiver, selection=wrong)
    with pytest.raises(NeutralRecordTransferError, match="destination_snapshot_facts_mismatch"):
        import_world_record_checkpoint_text_state(data, initial, receiver, selection=selected)
    assert receiver.expected.value is None and receiver_owner.is_current(receiver.expected)
    assert independent.step_pilot_actions([])
    live = _selection(independent)
    with pytest.raises(NeutralRecordTransferError, match="world_state_not_current"):
        import_world_record_checkpoint_text_state(data, initial, receiver, selection=selected)
    wrong_receiver, wrong_owner = _endpoint(owner_ref="different admitted resource")
    with pytest.raises(NeutralRecordTransferError, match="destination_incompatible"):
        import_world_record_checkpoint_text_state(data, live, wrong_receiver, selection=selected)
    assert wrong_owner.is_current(wrong_receiver.expected) and wrong_receiver.expected.value is None
    assert receiver_owner.is_current(receiver.expected)

    preexisting = record_world_text(receiver, live, "already committed record")
    with pytest.raises(NeutralRecordTransferError, match="destination_not_empty"):
        import_world_record_checkpoint_text_state(
            data, live, replace(receiver, expected=preexisting), selection=selected,
        )
    with pytest.raises(NeutralRecordTransferError, match="record_stale"):
        import_world_record_checkpoint_text_state(data, live, receiver, selection=selected)
    assert receiver_owner.is_current(preexisting) and preexisting.value.text == "already committed record"
    assert independent.validate_snapshot_expectation(live.expectation).current()
    assert owner.is_current(source.expected) and branch.validate_snapshot_expectation(world.expectation).current()
    checkpoint.close()
