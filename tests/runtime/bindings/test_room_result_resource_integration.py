"""Actual ordinary-room observation and independently selected resource ownership.

Use the existing Native room fixture, Policy receipt, loader and roster. The
loaded consumer records only the selected scalar; it has no action endpoint.
"""

from __future__ import annotations

import json
from dataclasses import replace

import pytest

from python.runtime_bootstrap import ensure_repo_imports

ensure_repo_imports()

import ef_py  # noqa: E402

from echelon_forge_sdk.composition.byte_facts import raw_sha256  # noqa: E402
from echelon_forge_sdk.composition.declarations import ContentPin  # noqa: E402
from python.simulation.neutral_record_transfer import (  # noqa: E402
    NEUTRAL_TEXT_RECORD_ARTIFACT,
    NeutralRecordEndpoint,
    NeutralRecordTransferError,
    NeutralTextRecordOwner,
    capture_world_record_checkpoint,
    restore_world_record_checkpoint,
)
from python.simulation.room_temperature_observation import (  # noqa: E402
    ROOM_TEMPERATURE_OBSERVATION,
    ROOM_TEMPERATURE_RECORD_OUTPUT,
    RoomTemperatureObservationOwner,
)
from python.tasking_contracts.common.decision_runtime import (  # noqa: E402
    DecisionRuntimeAgent,
    DecisionRuntimeAgentSpec,
    DecisionRuntimeMemberReferenceError,
    DecisionRuntimeRoster,
)
from python.tasking_contracts.policy import (  # noqa: E402
    AgentBinding,
    PolicyCheckpoint,
    PolicyDescriptor,
    PolicyRuntimeBinding,
    admit_policy,
)
from python.tasking_contracts.policy_checkpoint_resource import (  # noqa: E402
    RAW_FILE_PROFILE,
    verify_checkpoint_resource,
)
from tests.runtime.bindings.test_room_temperature_policy_observation import (  # noqa: E402
    _grant,
    _Recorder,
    _worlds,
)
from tests.runtime.bindings.test_neutral_record_transfer import (  # noqa: E402
    _branch_record,
    _facts,
    _selection,
)
from tests.runtime.bindings.test_reference_physics_facade_bindings import (  # noqa: E402
    PLAN_PATH,
    _ordinary_room_descriptor,
    _ordinary_room_setup,
    _request_for_descriptor,
)


def _pin(data):
    return ContentPin(RAW_FILE_PROFILE, raw_sha256(data))


def _selected_record_resource():
    artifact = b"ordinary room temperature record\n"
    artifact_pin = _pin(artifact)
    checkpoint = PolicyCheckpoint(
        checkpoint_ref="artifact://laboratory/room-temperature-record",
        artifact_sha256=artifact_pin.digest,
        policy_id="room-temperature-resource-record",
        policy_version="1",
        observation_view_ref=ROOM_TEMPERATURE_OBSERVATION.view_ref,
        observation_major=1,
        observation_minor=0,
        action_interface_ref=ROOM_TEMPERATURE_RECORD_OUTPUT.interface_ref,
        action_major=1,
        action_minor=0,
        owner_ref="laboratory-record-owner",
    )
    descriptor_bytes = json.dumps(checkpoint.as_dict(), sort_keys=True).encode("utf-8")
    descriptor_pin = _pin(descriptor_bytes)
    resource = verify_checkpoint_resource(
        descriptor_bytes, artifact, expected_descriptor_pin=descriptor_pin,
        expected_metadata=checkpoint,
    )
    policy = PolicyDescriptor(
        checkpoint.policy_id, checkpoint.policy_version,
        ROOM_TEMPERATURE_OBSERVATION, ROOM_TEMPERATURE_RECORD_OUTPUT,
        checkpoint=checkpoint,
    )
    return policy, checkpoint, resource, artifact, descriptor_pin, artifact_pin


def _load_record(owner, selected):
    policy, checkpoint, resource, artifact, descriptor_pin, artifact_pin = selected
    grant = _grant("world_truth")
    admitted = owner.admit(policy, grant, checkpoint=checkpoint)
    assert admitted.admitted, admitted.diagnostics
    recorder = _Recorder()
    loads = []

    def load(raw):
        assert type(raw) is bytes and raw == artifact
        loads.append(raw)
        return recorder

    binding = PolicyRuntimeBinding.from_checkpoint_resource(
        policy, admitted, resource, expected_descriptor_pin=descriptor_pin,
        expected_binding=grant, owner_loader=load, bounds=(), timing="window",
    )
    assert loads == [artifact]
    agent = DecisionRuntimeAgent(
        DecisionRuntimeAgentSpec(
            "room-record", policy.policy_id, "neutral", grant.role_id,
            authority_scope=ROOM_TEMPERATURE_RECORD_OUTPUT.authority_scope,
        ), binding,
    )
    pins = {
        "expected_checkpoint_descriptor_pin": descriptor_pin,
        "expected_checkpoint_artifact_pin": artifact_pin,
    }
    return agent, binding, recorder, pins


def test_selected_room_resource_admission_and_actual_live_record_lookup():
    runtime, _, (local_ref,) = _worlds()
    readout = runtime.read_room_temperature(local_ref)
    source = RoomTemperatureObservationOwner(runtime, runtime.runtime_entity_ref(readout))
    selected = _selected_record_resource()
    policy, checkpoint, *_ = selected
    grant = _grant("world_truth")
    # Neither the declaration itself nor the separately available resource
    # substitutes for the caller's explicit checkpoint selection at admission.
    assert "policy.checkpoint_missing" in source.admit(policy, grant).diagnostics
    assert "policy.checkpoint_identity_mismatch" in source.admit(
        policy, grant, checkpoint=replace(checkpoint, owner_ref="different-owner"),
    ).diagnostics
    agent, _, recorder, pins = _load_record(source, selected)
    roster = DecisionRuntimeRoster([agent])
    roster.reset(episode_seed=42)
    member = roster.capture_member("room-record")
    admitted = roster.agent(member, **pins)
    assert admitted is agent
    with pytest.raises(RuntimeError, match="member_resource_artifact_pin_mismatch"):
        roster.agent(member, **dict(pins, expected_checkpoint_artifact_pin=_pin(b"other")))
    assert recorder.records == []
    report = admitted.step(
        observation=readout, clock_s=0.0, observation_version="1.0",
    )
    assert report.action == ()
    values, context = recorder.records[-1]
    assert values == (readout.source_temperature_kelvin,)
    assert context["observation_owner_source"]["entity"] == source.expected_room
    assert context["observation_owner_source"]["publication_index"] == readout.publication_index


def test_result_scoped_admission_refuses_another_live_room_in_same_world():
    _, descriptor = _ordinary_room_descriptor()
    setup = _ordinary_room_setup(descriptor)
    another = _request_for_descriptor(0, descriptor, "another-room")
    another.side = ef_py.Side.Neutral
    another.vx = another.z = 0.0
    setup.typed_platform_spawn_requests = [*setup.typed_platform_spawn_requests, another]
    runtime = ef_py.RuntimeFacade(1, PLAN_PATH.read_text(encoding="utf-8"))
    rooms = runtime.apply_world_setup(setup).typed_platform_spawn_results
    assert len(rooms) == 2 and all(room.materialized for room in rooms)
    refs = []
    for room in rooms:
        local = ef_py.WorldEntityRef()
        local.entity_id = room.entity_id
        refs.append(local)
    first, second = refs
    runtime.runtime_episode_ref(runtime.read_room_temperature(first))
    runtime.step_batch()
    result = runtime.runtime_result_ref(runtime.read_room_temperature(first))
    other_room = runtime.runtime_entity_ref(runtime.read_room_temperature(second))
    assert other_room.world == result.request.episode.world
    assert runtime.runtime_entity_ref_is_current(other_room)
    assert runtime.runtime_result_ref_is_current(result)
    # Both identities are valid, but they do not form one owner admission.
    with pytest.raises(ValueError, match="selected_result_room_mismatch"):
        RoomTemperatureObservationOwner(runtime, other_room, expected_result=result)


def test_result_scoped_resource_record_replacement_requires_new_native_and_roster_selection():
    runtime, _, (local_ref,) = _worlds()
    initial = runtime.read_room_temperature(local_ref)
    room = runtime.runtime_entity_ref(initial)
    episode = runtime.runtime_episode_ref(initial)
    runtime.step_batch()
    first_readout = runtime.read_room_temperature(local_ref)
    first_result = runtime.runtime_result_ref(first_readout)
    first_request = runtime.runtime_request_ref(first_readout)
    assert first_result.request == first_request and first_request.episode == episode
    first = RoomTemperatureObservationOwner(runtime, room, expected_result=first_result)
    selected = _selected_record_resource()
    agent, binding, recorder, pins = _load_record(first, selected)
    roster = DecisionRuntimeRoster([agent])
    roster.reset(episode_seed=42)
    member = roster.capture_member("room-record")
    checked = roster.agent(member, **pins)
    assert checked.step(observation=first_readout, clock_s=0.25).action == ()
    values, context = recorder.records[-1]
    assert values == (first_readout.source_temperature_kelvin,)
    provenance = context["observation_owner_source"]
    assert provenance["episode"] == episode
    assert provenance["request"] == first_request
    assert provenance["result"] == first_result

    # Same room and episode can still be live when their previous result is
    # retired. No scalar or current later readout silently rebinds this view.
    runtime.step_batch()
    second_readout = runtime.read_room_temperature(local_ref)
    second_result = runtime.runtime_result_ref(second_readout)
    assert second_result != first_result
    assert runtime.runtime_episode_ref_is_current(episode)
    assert runtime.runtime_entity_ref_is_current(room)
    assert not runtime.runtime_result_ref_is_current(first_result)
    with pytest.raises(ValueError, match="selected_result_mismatch"):
        checked.step(observation=second_readout, clock_s=0.50, force_decide=True)
    assert len(recorder.records) == 1
    with pytest.raises(ValueError, match="selected_result_not_current"):
        RoomTemperatureObservationOwner(runtime, room, expected_result=first_result)

    # Explicitly select the second actual result and independently admit a
    # resource-bound replacement. No transfer of old admission, member,
    # scheduler cache, record data, or Native owner lifecycle is involved.
    second = RoomTemperatureObservationOwner(runtime, room, expected_result=second_result)
    replacement, replacement_binding, replacement_recorder, new_pins = _load_record(second, selected)
    assert new_pins == pins
    roster.replace_member(member, replacement)
    assert binding.closed and not replacement_binding.closed
    assert replacement_recorder.records == []
    with pytest.raises(DecisionRuntimeMemberReferenceError):
        roster.agent(member, **pins)
    with pytest.raises(DecisionRuntimeMemberReferenceError):
        roster.capture_member("room-record")
    assert runtime.runtime_result_ref_is_current(second_result)
    roster.reset(episode_seed=42)
    fresh = roster.capture_member("room-record")
    assert roster.agent(fresh, **new_pins) is replacement
    assert replacement.step(observation=second_readout, clock_s=0.50).action == ()
    assert replacement_recorder.records[-1][1]["observation_owner_source"]["result"] == second_result
    assert len(recorder.records) == 1
    roster.retire_member(fresh)
    assert replacement_binding.closed
    assert runtime.runtime_result_ref_is_current(second_result)


def test_actual_checkpoint_history_restores_only_into_explicitly_replaced_and_reset_member():
    # The separate default-compatible native branch supports checkpointing;
    # the ordinary-room reference profile above does not acquire transfer
    # admission from this independent integration path.
    branch, source, source_owner = _branch_record()
    world = _selection(branch)
    checkpoint = capture_world_record_checkpoint(world, source)
    source_ref = world.world_ref
    source_facts = _facts(world.expectation)
    source_text = source.expected.value.text
    old = source.roster.agent(
        source.member, expected_checkpoint_descriptor_pin=source.descriptor_pin,
        expected_checkpoint_artifact_pin=source.artifact_pin,
    )
    policy = old.model.policy
    # Independently load matching immutable resource declarations again,
    # obtaining a fresh actual admission rather than copying a receipt.
    metadata = policy.checkpoint
    descriptor = json.dumps(metadata.as_dict(), sort_keys=True).encode("utf-8")
    resource = verify_checkpoint_resource(
        descriptor, NEUTRAL_TEXT_RECORD_ARTIFACT,
        expected_descriptor_pin=source.descriptor_pin, expected_metadata=metadata,
    )
    grant = AgentBinding(
        old.spec.role_id, frozenset({"agent_observation"}),
        frozenset({policy.action.interface_ref}), frozenset({old.spec.authority_scope}),
    )
    admission = admit_policy(
        policy, grant, field_catalogue={}, observation_version=(1, 0),
        action_versions={policy.action.interface_ref: (1, 0)},
        action_dimensions={policy.action.interface_ref: 1}, checkpoint=metadata,
    )
    assert admission.admitted
    target_binding = PolicyRuntimeBinding.from_checkpoint_resource(
        policy, admission, resource, expected_descriptor_pin=source.descriptor_pin,
        expected_binding=grant, owner_loader=NeutralTextRecordOwner,
        bounds=((0, 1),), timing="window",
    )
    target = DecisionRuntimeAgent(old.spec, target_binding)
    source.roster.replace_member(source.member, target)
    assert old.model.closed and not target_binding.closed
    assert not source_owner.is_current(source.expected)
    assert checkpoint.valid()
    with pytest.raises(DecisionRuntimeMemberReferenceError):
        source.roster.capture_member("record")
    with pytest.raises(NeutralRecordTransferError, match="member_rejected"):
        restore_world_record_checkpoint(checkpoint, source)
    # The historical owner is distinct from the source and from the staged
    # replacement: its private capture survives retirement of the source.
    source.roster.reset(episode_seed=4)
    fresh = source.roster.capture_member("record")
    assert source.roster.agent(fresh) is target
    destination_owner = target_binding.model
    destination = NeutralRecordEndpoint(
        source.roster, fresh, source.descriptor_pin, source.artifact_pin,
        destination_owner.capture(),
    )
    result = restore_world_record_checkpoint(checkpoint, destination)
    assert result.record.value.text == source_text
    assert result.record.value.copied_from == source_ref
    restored = _selection(result.branch)
    assert restored.world_ref != source_ref
    assert _facts(restored.expectation) == source_facts
    assert destination_owner.is_current(result.record)
    source.roster.retire_member(fresh)
    assert target_binding.closed and not destination_owner.is_current(result.record)
    checkpoint.close()
    assert not checkpoint.valid()
    assert result.branch.validate_snapshot_expectation(restored.expectation).current()
