"""Actual admitted text-record and native World owner state transfer."""

import copy
from dataclasses import replace
import gc
import hashlib
import json
from pathlib import Path
import pickle

import pytest

from python.runtime_bootstrap import ensure_repo_imports

ensure_repo_imports()

import ef_py  # noqa: E402

from python.composition.declarations import ContentPin  # noqa: E402
from python.simulation.neutral_record_transfer import (  # noqa: E402
    NEUTRAL_TEXT_RECORD_ARTIFACT,
    NativeRecordWorldSelection,
    NeutralRecordCheckpoint,
    NeutralRecordEndpoint,
    NeutralRecordTransferError,
    NeutralTextRecordOwner,
    capture_world_record_checkpoint,
    record_world_text,
    restore_world_record_checkpoint,
    transfer_world_record,
)
from python.tasking_contracts.common.decision_runtime import (  # noqa: E402
    DecisionRuntimeAgent,
    DecisionRuntimeAgentSpec,
    DecisionRuntimeRoster,
)
from python.tasking_contracts.policy import (  # noqa: E402
    ActionContract,
    AgentBinding,
    ObservationContract,
    PolicyCheckpoint,
    PolicyDescriptor,
    PolicyRuntimeBinding,
    admit_policy,
)
from python.tasking_contracts.policy_checkpoint_resource import (  # noqa: E402
    RAW_FILE_PROFILE,
    verify_checkpoint_resource,
)

ROOT = Path(__file__).resolve().parents[3]
REFERENCE_PLAN = ROOT / "tests/fixtures/mechanisms/mechanism_reference_execution_plan.v1.json"
DIGEST = "a" * 64


def _pin(raw):
    return ContentPin(RAW_FILE_PROFILE, hashlib.sha256(raw).hexdigest())


def _selection(native, index=0):
    if isinstance(native, ef_py.RuntimeFacade):
        return NativeRecordWorldSelection(
            native, index, native.runtime_world_ref(index), native.native_snapshot_expectation(index),
        )
    return NativeRecordWorldSelection(
        native, None, native.runtime_world_ref(), native.snapshot_expectation(),
    )


def _loaded_record_agent(
    *, owner_ref="ordinary-record-owner", loader=NeutralTextRecordOwner,
    stateful=True, role_id="record-owner",
):
    payload = NEUTRAL_TEXT_RECORD_ARTIFACT
    artifact_pin = _pin(payload)
    checkpoint = PolicyCheckpoint(
        checkpoint_ref="artifact://laboratory/neutral-text-record",
        artifact_sha256=artifact_pin.digest,
        policy_id="neutral-record",
        policy_version="1",
        observation_view_ref="record-view",
        observation_major=1,
        observation_minor=0,
        action_interface_ref="record-unused-output",
        action_major=1,
        action_minor=0,
        owner_ref=owner_ref,
    )
    descriptor = json.dumps(checkpoint.as_dict(), sort_keys=True).encode("utf-8")
    descriptor_pin = _pin(descriptor)
    resource = verify_checkpoint_resource(
        descriptor, payload, expected_descriptor_pin=descriptor_pin,
        expected_metadata=checkpoint,
    )
    policy = PolicyDescriptor(
        "neutral-record", "1", ObservationContract("record-view", 1, 0),
        ActionContract("record-unused-output", 1, 0, 1, "record-local"),
        stateful=stateful, checkpoint=checkpoint,
    )
    owner_binding = AgentBinding(
        role_id, frozenset({"agent_observation"}),
        frozenset({"record-unused-output"}), frozenset({"record-local"}),
    )
    admission = admit_policy(
        policy, owner_binding, field_catalogue={}, observation_version=(1, 0),
        action_versions={"record-unused-output": (1, 0)},
        action_dimensions={"record-unused-output": 1}, checkpoint=checkpoint,
    )
    assert admission.admitted
    model_binding = PolicyRuntimeBinding.from_checkpoint_resource(
        policy, admission, resource, expected_descriptor_pin=descriptor_pin,
        expected_binding=owner_binding, owner_loader=loader, bounds=((0, 1),), timing="window",
    )
    agent = DecisionRuntimeAgent(
        DecisionRuntimeAgentSpec(
            "record", policy.policy_id, "neutral", owner_binding.role_id,
            authority_scope="record-local",
        ), model_binding,
    )
    return agent, descriptor_pin, artifact_pin


def _endpoint(
    *, owner_ref="ordinary-record-owner", loader=NeutralTextRecordOwner,
    stateful=True, role_id="record-owner",
):
    agent, descriptor_pin, artifact_pin = _loaded_record_agent(
        owner_ref=owner_ref, loader=loader, stateful=stateful, role_id=role_id,
    )
    roster = DecisionRuntimeRoster([agent])
    roster.reset(episode_seed=4)
    model = agent.model.model
    expected = model.capture() if type(model) is NeutralTextRecordOwner else None
    return NeutralRecordEndpoint(
        roster, roster.capture_member("record"), descriptor_pin, artifact_pin, expected,
    ), model


def _facts(expected):
    facts = expected.facts
    return (
        facts.step, facts.state_digest, facts.event_cursor, facts.rng_digest,
        facts.terminated, facts.episode_seed,
    )


def _source(world, text="ordinary inert text record"):
    endpoint, owner = _endpoint()
    return replace(endpoint, expected=record_world_text(endpoint, world, text)), owner


def _transfer(world, source, destination, *, digest=DIGEST):
    return transfer_world_record(
        world, source, destination, intervention_digest=digest, horizon=1,
    )


def test_existing_guarded_native_fork_returns_move_owned_child_once():
    parent = ef_py.RuntimeFacade(1)
    expected = parent.native_snapshot_expectation(0)
    result = parent.fork_native_branch_if_current(0, expected, DIGEST, 1)
    assert result.status == ef_py.RuntimeNativeBranchForkStatus.Forked
    child = result.take_branch()
    assert child is not None and child.valid()
    assert result.take_branch() is None
    foreign = child.fork_native_branch_if_current(expected, DIGEST, 1)
    assert foreign.status == ef_py.RuntimeNativeBranchForkStatus.WrongOwner
    assert foreign.take_branch() is None
    child_expected = child.snapshot_expectation()
    nested = child.fork_native_branch_if_current(child_expected, DIGEST, 1)
    assert nested.status == ef_py.RuntimeNativeBranchForkStatus.Forked
    assert nested.take_branch().valid()
    assert parent.validate_native_snapshot_expectation(0, expected).current()


def test_transfer_copies_actual_record_and_world_with_new_destination_attachment():
    parent = ef_py.RuntimeFacade(1)
    world = _selection(parent)
    source, source_owner = _source(world, "first text record Ω\n")
    destination, destination_owner = _endpoint()
    original_record = source.expected.value
    result = _transfer(world, source, destination)

    # Real distinct native owners, complete existing canonical snapshot facts,
    # shared text value but independent record identity and lifecycle.
    assert result.branch is not None and result.branch.valid()
    child_world = _selection(result.branch)
    assert world.world_ref != child_world.world_ref
    assert _facts(world.expectation) == _facts(child_world.expectation)
    assert not parent.runtime_world_ref_is_current(child_world.world_ref)
    assert not result.branch.runtime_world_ref_is_current(world.world_ref)
    assert destination_owner.is_current(result.record)
    assert not destination_owner.is_current(destination.expected)
    assert result.record.value is not original_record
    assert result.record.value.text == original_record.text
    assert result.record.value.world_ref == child_world.world_ref
    assert result.record.value.copied_from == world.world_ref
    assert result.branch.validate_snapshot_expectation(result.record.value._world_expectation).current()
    assert source_owner.is_current(source.expected)
    assert source.expected.value is original_record
    assert original_record.copied_from is None
    assert parent.validate_native_snapshot_expectation(0, world.expectation).current()

    # Fresh child may itself source an explicitly selected independent owner.
    second_receiver, second_owner = _endpoint()
    next_result = _transfer(
        child_world, replace(destination, expected=result.record), second_receiver,
    )
    assert second_owner.is_current(next_result.record)
    assert next_result.record.value.text == original_record.text
    assert next_result.record.value.copied_from == child_world.world_ref
    assert next_result.record.value.world_ref == next_result.branch.runtime_world_ref()
    assert not next_result.branch.runtime_world_ref_is_current(child_world.world_ref)

    # Rewrite destination data, not source; no held output or policy execution.
    new_record = record_world_text(
        replace(destination, expected=result.record), child_world, "new receiver text",
    )
    assert destination_owner.is_current(new_record)
    assert not destination_owner.is_current(result.record)
    assert source_owner.is_current(source.expected)
    assert source.expected.value.text == "first text record Ω\n"
    assert second_owner.is_current(next_result.record)
    assert next_result.record.value.text == "first text record Ω\n"
    with pytest.raises(NeutralRecordTransferError, match="decision_unsupported"):
        destination_owner.decide(observation={}, context={}, dt=0)


def test_distinct_current_world_even_same_state_cannot_claim_source_record():
    parent = ef_py.RuntimeFacade(2)
    world = _selection(parent, 0)
    sibling = _selection(parent, 1)
    source, source_owner = _source(world)
    destination, receiver = _endpoint()
    with pytest.raises(NeutralRecordTransferError, match="world_attachment_mismatch"):
        _transfer(sibling, source, destination)
    # Separately selected ref to another current slot is still wrong.
    with pytest.raises(NeutralRecordTransferError, match="world_ref_not_current"):
        _transfer(replace(world, world_ref=sibling.world_ref), source, destination)
    foreign = _selection(ef_py.RuntimeFacade(1))
    assert _facts(world.expectation) == _facts(foreign.expectation)
    with pytest.raises(NeutralRecordTransferError, match="world_attachment_mismatch"):
        _transfer(foreign, source, destination)
    assert receiver.is_current(destination.expected) and destination.expected.value is None
    assert source_owner.is_current(source.expected)


def test_stale_world_or_record_data_rejects_without_receiver_mutation():
    parent = ef_py.RuntimeFacade(1)
    world = _selection(parent)
    source, owner = _source(world)
    destination, receiver = _endpoint()
    new_owner_snapshot = record_world_text(source, world, "updated text")
    with pytest.raises(NeutralRecordTransferError, match="record_stale"):
        _transfer(world, source, destination)
    current_source = replace(source, expected=new_owner_snapshot)
    parent.step_batch()  # empty default-compatible native World
    with pytest.raises(NeutralRecordTransferError, match="world_state_not_current"):
        _transfer(world, current_source, destination)
    current_world = _selection(parent)
    assert current_world.world_ref == world.world_ref  # owner valid, data attachment stale
    with pytest.raises(NeutralRecordTransferError, match="world_attachment_stale"):
        _transfer(current_world, current_source, destination)
    assert receiver.is_current(destination.expected) and destination.expected.value is None
    assert owner.is_current(new_owner_snapshot)


def test_retired_world_owner_returns_precise_refusal_without_receiver_mutation():
    parent = ef_py.RuntimeFacade(1)
    world = _selection(parent)
    source, source_owner = _source(world)
    destination, receiver = _endpoint()

    parent.reset_batch()
    assert not parent.runtime_world_ref_is_current(world.world_ref)
    with pytest.raises(NeutralRecordTransferError) as exc:
        _transfer(world, source, destination)
    assert exc.value.code == "neutral_record.world_ref_not_current"
    assert source_owner.is_current(source.expected)
    assert receiver.is_current(destination.expected)
    parent.resize(0)
    with pytest.raises(NeutralRecordTransferError) as exc:
        _transfer(world, source, destination)
    assert exc.value.code == "neutral_record.world_index_invalid"
    assert receiver.is_current(destination.expected)


@pytest.mark.parametrize(
    "case, error",
    [
        ("same", "destination_not_distinct"),
        ("nonempty", "destination_not_empty"),
        ("foreign", "record_stale"),
        ("receiver_stale", "record_stale"),
        ("closed", "member_rejected"),
        ("reset", "member_rejected"),
        ("incompatible", "destination_incompatible"),
        ("role", "destination_incompatible"),
        ("descriptor", "member_resource_descriptor_pin_mismatch"),
        ("artifact", "endpoint_unsupported"),
        ("native_request", "native_fork_refused"),
        ("stateless", "owner_unsupported"),
        ("opaque", "owner_unsupported"),
    ],
)
def test_refused_destinations_keep_actual_source_and_receiver_state(case, error):
    parent = ef_py.RuntimeFacade(1)
    world = _selection(parent)
    source, source_owner = _source(world)
    destination, receiver = _endpoint()
    if case == "same":
        destination, receiver = source, source_owner
    elif case == "nonempty":
        destination = replace(destination, expected=record_world_text(destination, world, "occupied"))
    elif case == "foreign":
        destination = replace(destination, expected=_endpoint()[0].expected)
    elif case == "receiver_stale":
        record_world_text(destination, world, "new independently written receiver text")
    elif case == "closed":
        destination.roster.close()
    elif case == "reset":
        destination.roster.reset(episode_seed=4)
    elif case == "incompatible":
        destination, receiver = _endpoint(owner_ref="another-record-owner")
    elif case == "role":
        destination, receiver = _endpoint(role_id="another-record-role")
    elif case == "descriptor":
        destination = replace(destination, descriptor_pin=_pin(b"wrong descriptor"))
    elif case == "artifact":
        destination = replace(destination, artifact_pin=_pin(b"unselected record type"))
    elif case == "stateless":
        destination, receiver = _endpoint(stateful=False)
    elif case == "opaque":
        class OpaqueModel:
            def __init__(self, data):
                pass

            def reset(self, *, context):
                pass

            def close(self):
                pass

            def decide(self, **kwargs):
                pytest.fail("unsupported opaque model must not execute")
        destination, receiver = _endpoint(loader=OpaqueModel)
    before = receiver.capture() if case not in {"closed", "opaque"} else None
    with pytest.raises(NeutralRecordTransferError, match=error):
        _transfer(
            world, source, destination, digest="invalid" if case == "native_request" else DIGEST,
        )
    assert parent.validate_native_snapshot_expectation(0, world.expectation).current()
    assert source_owner.is_current(source.expected)
    if before is not None:
        assert receiver.is_current(before)
    elif case == "closed":
        with pytest.raises(NeutralRecordTransferError, match="not_live"):
            receiver.capture()


def test_reference_profile_requires_its_own_current_record_and_world_selection():
    parent = ef_py.RuntimeFacade(1)
    world = _selection(parent)
    source, owner = _source(world)
    destination, receiver = _endpoint()
    reference = ef_py.RuntimeFacade(1, REFERENCE_PLAN.read_text(encoding="utf-8"))
    selected = _selection(reference)
    # A real reference World still cannot borrow an ordinary World's expectation.
    refused = NativeRecordWorldSelection(
        reference, 0, reference.runtime_world_ref(0), world.expectation,
    )
    with pytest.raises(NeutralRecordTransferError, match="world_state_not_current"):
        _transfer(refused, source, destination)
    assert owner.is_current(source.expected)
    assert receiver.is_current(destination.expected)

    attached, reference_owner = _source(selected)
    transferred = _transfer(selected, attached, destination)
    assert receiver.is_current(transferred.record)
    assert reference_owner.is_current(attached.expected)
    assert transferred.record.value.copied_from == selected.world_ref
    assert transferred.record.value.world_ref != selected.world_ref
    assert transferred.branch.step_pilot_actions([])
    assert reference.validate_native_snapshot_expectation(0, selected.expectation).current()
    reference.step_batch()
    assert _facts(_selection(transferred.branch).expectation) == _facts(_selection(reference).expectation)


def test_resource_schema_is_explicit_and_owner_expectations_not_serializable():
    with pytest.raises(NeutralRecordTransferError, match="artifact_unsupported"):
        NeutralTextRecordOwner(b"opaque model checkpoint")
    endpoint, owner = _endpoint()
    for value in (endpoint.expected, owner):
        with pytest.raises(TypeError, match="not_transferable"):
            pickle.dumps(value)


def _branch_record(*, horizon=3):
    # Use the independently admitted actual parent/receiver route, not fixture
    # DTOs or a constructed checkpoint. No domain operation is required.
    parent = ef_py.RuntimeFacade(1)
    world = _selection(parent)
    source, _ = _source(world, "record at capture Ω\n")
    receiver, owner = _endpoint()
    result = transfer_world_record(
        world, source, receiver, intervention_digest=DIGEST, horizon=horizon,
    )
    return result.branch, replace(receiver, expected=result.record), owner


@pytest.mark.parametrize("alias_kind", ["roster", "binding", "model"])
@pytest.mark.parametrize("operation", ["write", "copy_source", "copy_receiver", "capture", "restore"])
def test_record_operations_refuse_known_third_party_owner_aliases(alias_kind, operation):
    branch, source, source_owner = _branch_record()
    world = _selection(branch)
    destination, destination_owner = _endpoint()
    checkpoint = capture_world_record_checkpoint(world, source)
    before = _facts(world.expectation)
    selected, selected_owner = (
        (destination, destination_owner)
        if operation in {"copy_receiver", "restore"}
        else (source, source_owner)
    )
    # The caller can independently select exact bytes and a valid admission,
    # but a second runtime wrapper around an existing object is not a new
    # owner. Keep the unrelated wrapper alive without resetting either model.
    actual = selected.roster.agent(selected.member)
    if alias_kind == "roster":
        alias_agent = actual
    elif alias_kind == "binding":
        alias_agent = DecisionRuntimeAgent(actual.spec, actual.model)
    else:
        alias_agent, _, _ = _loaded_record_agent(loader=lambda _: selected_owner)
        assert alias_agent.model is not actual.model
        assert alias_agent.model.model is selected_owner
    alias = DecisionRuntimeRoster([alias_agent])
    assert alias.agent("record") is alias_agent
    assert selected.roster.agent(
        selected.member, expected_checkpoint_descriptor_pin=selected.descriptor_pin,
        expected_checkpoint_artifact_pin=selected.artifact_pin,
    ) is actual

    with pytest.raises(NeutralRecordTransferError) as exc:
        if operation == "write":
            record_world_text(source, world, "must not replace shared record")
        elif operation.startswith("copy"):
            _transfer(world, source, destination)
        elif operation == "capture":
            capture_world_record_checkpoint(world, source)
        else:
            restore_world_record_checkpoint(checkpoint, destination)
    assert exc.value.code == "neutral_record.member_rejected"
    assert exc.value.diagnostic == "decision_runtime.member_transition_shared_owner"
    assert source_owner.is_current(source.expected)
    assert destination_owner.is_current(destination.expected)
    assert branch.validate_snapshot_expectation(world.expectation).current()
    assert _facts(world.expectation) == before
    assert checkpoint.valid()
    assert alias.agent("record") is alias_agent


@pytest.mark.parametrize("operation", ["copy", "restore"])
def test_separate_live_admissions_cannot_adopt_one_shared_record_model(operation):
    branch, source, source_owner = _branch_record()
    world = _selection(branch)
    checkpoint = capture_world_record_checkpoint(world, source)
    destination, owner = _endpoint()
    # A second real loader is allowed to return the existing model under the
    # ordinary Policy construction contract. Its successful reset retires the
    # record revision, but the first independent binding's epoch remains live.
    alias, alias_owner = _endpoint(loader=lambda _: owner)
    assert alias_owner is owner
    assert not owner.is_current(destination.expected)
    destination = replace(destination, expected=owner.capture())
    assert destination.roster.agent(destination.member) is not alias.roster.agent(alias.member)
    assert owner.is_current(alias.expected) and owner.is_current(destination.expected)

    with pytest.raises(NeutralRecordTransferError, match="member_transition_shared_owner"):
        if operation == "copy":
            _transfer(world, source, destination)
        else:
            restore_world_record_checkpoint(checkpoint, destination)
    assert owner.is_current(destination.expected) and owner.is_current(alias.expected)
    assert owner.capture().value is None
    assert source_owner.is_current(source.expected)
    assert checkpoint.valid()
    assert branch.validate_snapshot_expectation(world.expectation).current()


@pytest.mark.parametrize("dispatch", ["agent", "roster"])
def test_record_write_refuses_during_actual_member_dispatch(dispatch):
    branch, source, owner = _branch_record()
    world = _selection(branch)
    checkpoint = capture_world_record_checkpoint(world, source)

    class Clock:
        def __float__(self):
            with pytest.raises(NeutralRecordTransferError) as exc:
                record_world_text(source, world, "must not publish during dispatch")
            assert exc.value.code == "neutral_record.member_rejected"
            assert exc.value.diagnostic == "decision_runtime.member_transition_in_progress"
            return 0.0

    # The actual scheduler call enters caller conversion, but the concrete
    # record model has no decision support. The nested write must refuse first.
    with pytest.raises(NeutralRecordTransferError, match="decision_unsupported"):
        if dispatch == "agent":
            source.roster.agent(source.member).step(observation={}, clock_s=Clock())
        else:
            source.roster.step(observations={"record": {}}, clock_s=Clock())
    assert owner.is_current(source.expected)
    assert checkpoint.valid()
    assert branch.validate_snapshot_expectation(world.expectation).current()


def test_checkpoint_restores_historical_branch_and_record_after_original_retirement():
    branch, source, source_owner = _branch_record()
    assert branch.step_pilot_actions([])  # empty World; one continuation step used
    world = _selection(branch)
    source = replace(source, expected=record_world_text(source, world, "captured Ω\n"))
    old_facts = _facts(world.expectation)
    original_ref = world.world_ref
    checkpoint = capture_world_record_checkpoint(world, source)
    assert checkpoint.valid()
    assert source_owner.is_current(source.expected)
    assert branch.validate_snapshot_expectation(world.expectation).current()

    # The actual original owner advances and independently rewrites/retire its
    # record; restoration must select the privately captured old World instead.
    assert branch.step_pilot_actions([])
    advanced = _selection(branch)
    rewritten = record_world_text(source, advanced, "source newer text")
    assert source_owner.is_current(rewritten)
    assert not branch.validate_snapshot_expectation(world.expectation).current()
    source.roster.close()
    assert not source_owner.is_current(rewritten)
    # The capture retains no live source selection. Drop the actual native
    # branch references as well as retiring its separately owned record.
    del branch, world, advanced
    gc.collect()

    receiver, receiver_owner = _endpoint()
    result = restore_world_record_checkpoint(checkpoint, receiver)
    restored_world = _selection(result.branch)
    assert _facts(restored_world.expectation) == old_facts
    assert result.record.value.text == "captured Ω\n"
    assert result.record.value.world_ref == restored_world.world_ref
    assert result.record.value.world_ref != original_ref
    assert result.record.value.copied_from == original_ref
    assert result.branch.validate_snapshot_expectation(result.record.value._world_expectation).current()
    assert receiver_owner.is_current(result.record)
    assert not receiver_owner.is_current(receiver.expected)

    # Native checkpoint preserves remaining continuation capacity; it is not
    # a new fork with an arbitrary fresh horizon. Repeated restored owners do
    # not change each other or the checkpoint.
    assert result.branch.step_pilot_actions([])
    assert result.branch.step_pilot_actions([])
    assert not result.branch.step_pilot_actions([])
    assert checkpoint.valid()
    other_endpoint, other_owner = _endpoint()
    other = restore_world_record_checkpoint(checkpoint, other_endpoint)
    assert _facts(other.branch.snapshot_expectation()) == old_facts
    assert other.branch.runtime_world_ref() != restored_world.world_ref
    assert other.record.value.text == "captured Ω\n"
    assert other_owner.is_current(other.record)
    checkpoint.close()
    assert not checkpoint.valid()
    assert other.branch.validate_snapshot_expectation(other.record.value._world_expectation).current()


def test_checkpoint_can_restore_into_explicitly_reset_original_record_owner():
    branch, source, owner = _branch_record()
    world = _selection(branch)
    checkpoint = capture_world_record_checkpoint(world, source)
    # Still-live nonempty owner must not be silently overwritten.
    with pytest.raises(NeutralRecordTransferError, match="destination_not_empty"):
        restore_world_record_checkpoint(checkpoint, source)
    assert owner.is_current(source.expected)

    source.roster.reset(episode_seed=4)
    reset_record = owner.capture()
    assert reset_record.value is None and not owner.is_current(source.expected)
    with pytest.raises(NeutralRecordTransferError, match="member_rejected"):
        restore_world_record_checkpoint(checkpoint, source)
    current = replace(
        source, member=source.roster.capture_member("record"), expected=reset_record,
    )
    restored = restore_world_record_checkpoint(checkpoint, current)
    assert owner.is_current(restored.record)
    assert restored.record.value.text == source.expected.value.text
    assert restored.record.value.copied_from == world.world_ref
    assert restored.record.value.world_ref != world.world_ref
    assert checkpoint.valid()


def test_checkpoint_capture_refuses_facade_stale_source_empty_and_foreign_attachment():
    parent = ef_py.RuntimeFacade(1)
    facade_world = _selection(parent)
    facade_record, facade_owner = _source(facade_world)
    with pytest.raises(NeutralRecordTransferError, match="checkpoint_source_not_branch"):
        capture_world_record_checkpoint(facade_world, facade_record)
    assert facade_owner.is_current(facade_record.expected)
    branch, source, owner = _branch_record()
    world = _selection(branch)
    empty, empty_owner = _endpoint()
    with pytest.raises(NeutralRecordTransferError, match="source_empty"):
        capture_world_record_checkpoint(world, empty)
    with pytest.raises(NeutralRecordTransferError, match="world_attachment_mismatch"):
        capture_world_record_checkpoint(world, facade_record)
    new_record = record_world_text(source, world, "new branch record")
    with pytest.raises(NeutralRecordTransferError, match="record_stale"):
        capture_world_record_checkpoint(world, source)
    current = replace(source, expected=new_record)
    assert branch.step_pilot_actions([])
    with pytest.raises(NeutralRecordTransferError, match="world_state_not_current"):
        capture_world_record_checkpoint(world, current)
    with pytest.raises(NeutralRecordTransferError, match="world_attachment_stale"):
        capture_world_record_checkpoint(_selection(branch), current)
    assert owner.is_current(new_record)
    assert empty_owner.is_current(empty.expected)


@pytest.mark.parametrize("case,error", [
    ("pin", "member_resource_descriptor_pin_mismatch"),
    ("descriptor", "destination_incompatible"),
    ("role", "destination_incompatible"),
    ("foreign", "record_stale"),
    ("reset", "member_rejected"),
    ("closed", "member_rejected"),
    ("occupied", "destination_not_empty"),
    ("retired", "checkpoint_retired"),
    ("detached", "checkpoint_owner_unsupported"),
])
def test_checkpoint_restore_refusals_preserve_receiver_and_history(case, error):
    branch, source, source_owner = _branch_record()
    world = _selection(branch)
    checkpoint = capture_world_record_checkpoint(world, source)
    receiver, owner = _endpoint()
    selection = checkpoint
    if case == "pin":
        receiver = replace(receiver, descriptor_pin=_pin(b"wrong descriptor"))
    elif case == "descriptor":
        receiver, owner = _endpoint(owner_ref="distinct-resource-owner")
    elif case == "role":
        receiver, owner = _endpoint(role_id="distinct-record-role")
    elif case == "foreign":
        receiver = replace(receiver, expected=_endpoint()[0].expected)
    elif case == "reset":
        receiver.roster.reset(episode_seed=4)
    elif case == "closed":
        receiver.roster.close()
    elif case == "occupied":
        receiver = replace(receiver, expected=record_world_text(receiver, world, "receiver text"))
    elif case == "retired":
        checkpoint.close()
        checkpoint.close()
    elif case == "detached":
        selection = source.expected.value
    before = owner.capture() if case != "closed" else None
    with pytest.raises(NeutralRecordTransferError, match=error):
        restore_world_record_checkpoint(selection, receiver)
    if before is not None:
        assert owner.is_current(before)
    else:
        with pytest.raises(NeutralRecordTransferError, match="not_live"):
            owner.capture()
    assert source_owner.is_current(source.expected)
    assert branch.validate_snapshot_expectation(world.expectation).current()
    assert checkpoint.valid() == (case != "retired")


def test_checkpoint_owner_is_local_not_constructible_or_copyable():
    with pytest.raises(TypeError, match="checkpoint_owner_issued"):
        NeutralRecordCheckpoint()
    branch, source, _ = _branch_record()
    checkpoint = capture_world_record_checkpoint(_selection(branch), source)
    for operation in (pickle.dumps, copy.copy, copy.deepcopy):
        with pytest.raises(TypeError, match="checkpoint_not_transferable"):
            operation(checkpoint)
    assert checkpoint.valid()
