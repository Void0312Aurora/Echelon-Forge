"""Shared neutral owner fixtures; no pytest dependency or checkout bootstrapping.

This test-only assembly is reused by checkout tests and the installed-wheel
consumer. Callers choose the actual maintained closed-plan input explicitly.
No fixture path is added to the package import path.
"""
from __future__ import annotations

from dataclasses import replace
import hashlib
import json
from pathlib import Path

import ef_py

from echelon_forge_sdk.composition.declarations import ContentPin
from python.mechanisms.ports import MechanismBindingReference
from python.mechanisms.reference_physics import room_temperature_graph
from python.simulation.neutral_record_transfer import (
    NEUTRAL_TEXT_RECORD_ARTIFACT,
    NativeRecordWorldSelection,
    NeutralRecordEndpoint,
    NeutralTextRecordOwner,
    record_world_text,
    transfer_world_record,
)
from python.tasking_contracts.common.decision_runtime import (
    DecisionRuntimeAgent,
    DecisionRuntimeAgentSpec,
    DecisionRuntimeRoster,
)
from python.tasking_contracts.policy import (
    ActionContract,
    AgentBinding,
    ObservationContract,
    PolicyCheckpoint,
    PolicyDescriptor,
    PolicyRuntimeBinding,
    admit_policy,
)
from python.tasking_contracts.policy_checkpoint_resource import (
    RAW_FILE_PROFILE,
    verify_checkpoint_resource,
)

PLAN_PATH = Path(__file__).resolve().parents[3] / "tests/fixtures/mechanisms/mechanism_reference_execution_plan.v1.json"


def _request_for_descriptor(world: int, descriptor: object, label: str) -> object:
    capability = ef_py.PlatformCapability()
    capability.capability_id = "python.reference.health"
    capability.family = "survivability"
    capability.capability_type = "health_and_damage_model"
    capability.implementation_ref = "platform.definition.referencephysicsbody"
    capability.required = True
    capability.supported = True
    capability.evidence_refs = ["fixture.python.reference.health"]

    bundle = ef_py.CapabilityBundle()
    bundle.bundle_id = "python.reference.body"
    bundle.source_type_name = "ReferencePhysicsBody"
    bundle.capabilities = [capability]
    bundle.template_evidence_ref = "fixture.python.reference.template"
    bundle.evidence_refs = ["fixture.python.reference.bundle"]
    bundle.type_name_projection_preserved = False

    plan = ef_py.ResolvedPlatformSpawnPlan()
    plan.plan_id = f"python.reference.{label}"
    plan.source_request_kind = "typed_platform_request"
    plan.source_type_name = "ReferencePhysicsBody"
    plan.capability_bundle_id = bundle.bundle_id
    plan.resolved_platform_definition_ref = capability.implementation_ref
    plan.materialization_strategy = "resolved_spawn_plan_bridge"
    plan.template_evidence_ref = bundle.template_evidence_ref
    plan.resolution_evidence_ref = "fixture.python.reference.resolution"
    plan.materialization_evidence_ref = "fixture.python.reference.materialization"
    plan.evidence_refs = ["fixture.python.reference.plan"]
    plan.resolved_capabilities = [capability]
    plan.mechanism_bindings = [descriptor]
    plan.type_name_projection_preserved = False
    plan.admitted = True

    request = ef_py.TypedPlatformSpawnRequest()
    request.world_index = world
    request.side = ef_py.Side.Blue
    request.request_id = f"python.reference.{label}"
    request.source_type_name = "ReferencePhysicsBody"
    request.vx = 10.0
    request.z = 100.0
    request.capability_bundle = bundle
    request.resolved_spawn_plan = plan
    request.type_name_projection_preserved = False
    request.facade_evidence_refs = ["fixture.python.reference.facade"]
    return request


def _ordinary_room_descriptor() -> tuple[MechanismBindingReference, object]:
    authored = MechanismBindingReference.from_graph("ordinary-room", room_temperature_graph(), {})
    descriptor = ef_py.MechanismBindingDescriptor()
    for key, value in authored.as_dict().items():
        setattr(descriptor, key, value)
    return authored, descriptor


def _ordinary_room_setup(descriptor: object) -> object:
    request = _request_for_descriptor(0, descriptor, "ordinary-room")
    request.side = ef_py.Side.Neutral
    request.vx = 0.0
    request.z = 0.0
    setup = ef_py.BatchWorldSetupRequest()
    setup.seeds = [42]
    setup.time_steps = [0.25]
    setup.typed_platform_spawn_requests = [request]
    return setup


def _worlds(count=1, *, plan_path=PLAN_PATH):
    _, descriptor = _ordinary_room_descriptor()
    setup = _ordinary_room_setup(descriptor)
    setup.seeds = [42] * count
    setup.time_steps = [0.25] * count
    requests = []
    for index in range(count):
        request, = _ordinary_room_setup(descriptor).typed_platform_spawn_requests
        request.world_index = index
        requests.append(request)
    setup.typed_platform_spawn_requests = requests
    runtime = ef_py.RuntimeFacade(count, plan_path.read_text(encoding="utf-8"))
    results = runtime.apply_world_setup(setup).typed_platform_spawn_results
    assert len(results) == count
    refs = []
    for result in results:
        assert result.admitted and result.materialized
        ref = ef_py.WorldEntityRef()
        ref.world_index = result.world_index
        ref.entity_id = result.entity_id
        refs.append(ref)
    return runtime, setup, refs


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


def _endpoint(
    *, owner_ref="ordinary-record-owner", loader=NeutralTextRecordOwner,
    stateful=True, role_id="record-owner", observation=None, field_catalogue=None,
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
        "neutral-record", "1", observation if observation is not None else ObservationContract("record-view", 1, 0),
        ActionContract("record-unused-output", 1, 0, 1, "record-local"),
        stateful=stateful, checkpoint=checkpoint,
    )
    owner_binding = AgentBinding(
        role_id, frozenset({"agent_observation"}),
        frozenset({"record-unused-output"}), frozenset({"record-local"}),
    )
    admission = admit_policy(
        policy, owner_binding, field_catalogue={} if field_catalogue is None else field_catalogue,
        observation_version=(1, 0),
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
    roster = DecisionRuntimeRoster([agent])
    roster.reset(episode_seed=4)
    model = model_binding.model
    expected = model.capture() if type(model) is NeutralTextRecordOwner else None
    return NeutralRecordEndpoint(
        roster, roster.capture_member("record"), descriptor_pin, artifact_pin, expected,
    ), model


def _source(world, text="ordinary inert text record"):
    endpoint, owner = _endpoint()
    return replace(endpoint, expected=record_world_text(endpoint, world, text)), owner


def _branch_record(*, horizon=3):
    # Shared actual neutral owner transfer for checkout and installed probes.
    parent = ef_py.RuntimeFacade(1)
    world = _selection(parent)
    source, _ = _source(world, "record at capture Ω\n")
    receiver, owner = _endpoint()
    result = transfer_world_record(world, source, receiver, intervention_digest="a" * 64, horizon=horizon)
    return result.branch, replace(receiver, expected=result.record), owner
