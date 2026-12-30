"""One neutral caller checks separately owned World/member/resource expectations.

The checks are point-in-time, not a shared authority, ownership, or a joint
snapshot. The existing default-compatibility native branch remains isolated;
the loaded ordinary record is not interpreted or transferred with the World.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from python.runtime_bootstrap import ensure_repo_imports

ensure_repo_imports()

import ef_py  # noqa: E402

from python.composition.declarations import ContentPin  # noqa: E402
from python.tasking_contracts.common.decision_runtime import (  # noqa: E402
    DecisionRuntimeAgent,
    DecisionRuntimeAgentSpec,
    DecisionRuntimeMemberReferenceError,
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


def _pin(raw: bytes) -> ContentPin:
    return ContentPin(RAW_FILE_PROFILE, hashlib.sha256(raw).hexdigest())


def test_checked_native_scope_and_live_record_member_keep_separate_owner_expectations():
    # Independent caller selections for the ordinary opaque record. This is
    # the existing resource reader and actual admitted binding/roster path,
    # not an invented authority or a detached metadata value claiming live state.
    payload = b"ordinary room record\n"
    artifact_pin = _pin(payload)
    checkpoint = PolicyCheckpoint(
        checkpoint_ref="artifact://laboratory/ordinary-room-record",
        artifact_sha256=artifact_pin.digest,
        policy_id="ordinary-record",
        policy_version="1",
        observation_view_ref="record-view",
        observation_major=1,
        observation_minor=0,
        action_interface_ref="record-interface",
        action_major=1,
        action_minor=0,
        owner_ref="laboratory-record-owner",
    )
    descriptor = json.dumps(checkpoint.as_dict(), sort_keys=True).encode("utf-8")
    descriptor_pin = _pin(descriptor)
    resource = verify_checkpoint_resource(
        descriptor, payload, expected_descriptor_pin=descriptor_pin,
        expected_metadata=checkpoint,
    )
    policy = PolicyDescriptor(
        "ordinary-record", "1", ObservationContract("record-view", 1, 0),
        ActionContract("record-interface", 1, 0, 1, "record-read"), checkpoint=checkpoint,
    )
    owner_binding = AgentBinding(
        "record-reader", frozenset({"agent_observation"}),
        frozenset({"record-interface"}), frozenset({"record-read"}),
    )
    admission = admit_policy(
        policy, owner_binding, field_catalogue={}, observation_version=(1, 0),
        action_versions={"record-interface": (1, 0)},
        action_dimensions={"record-interface": 1}, checkpoint=checkpoint,
    )
    assert admission.admitted
    events = []

    class RecordOwner:
        def reset(self, *, context):
            events.append("reset")

        def decide(self, *, observation, context, dt):
            pytest.fail("owner-identity qualification does not execute a policy")

        def close(self):
            events.append("close")

    def load(data):
        assert data == payload and type(data) is bytes
        events.append("load")
        return RecordOwner()

    binding = PolicyRuntimeBinding.from_checkpoint_resource(
        policy, admission, resource, expected_descriptor_pin=descriptor_pin,
        expected_binding=owner_binding, owner_loader=load, bounds=((0, 1),), timing="window",
    )
    agent = DecisionRuntimeAgent(
        DecisionRuntimeAgentSpec(
            "record", policy.policy_id, "neutral", owner_binding.role_id,
            authority_scope="record-read",
        ),
        binding,
    )
    roster = DecisionRuntimeRoster([agent])
    expected_pins = {
        "expected_checkpoint_descriptor_pin": descriptor_pin,
        "expected_checkpoint_artifact_pin": artifact_pin,
    }
    roster.reset(episode_seed=1)
    member = roster.capture_member("record")

    # Existing native branch owner, without adding a state-transfer profile.
    facade = ef_py.RuntimeFacade(1)
    expected = facade.native_snapshot_expectation(0)
    assert facade.validate_native_snapshot_expectation(0, expected).current()
    branch = facade.fork_native_branch(0, "a" * 64, 2)
    assert branch is not None
    branch_expected = branch.snapshot_expectation()
    status = ef_py.RuntimeNativeSnapshotCheckStatus
    assert facade.validate_native_snapshot_expectation(0, branch_expected).status == status.WrongOwner
    assert branch.validate_snapshot_expectation(expected).status == status.WrongOwner
    assert branch.validate_snapshot_expectation(branch_expected).current()
    assert roster.agent(member, **expected_pins) is agent
    wrong_pins = dict(expected_pins, expected_checkpoint_artifact_pin=_pin(b"other record"))
    with pytest.raises(DecisionRuntimeMemberReferenceError, match="member_resource_artifact_pin_mismatch"):
        roster.agent(member, **wrong_pins)

    # Actual state progression in one owner does not change the identity of
    # independently owned branch/member expectations. No common transaction.
    facade.step_batch()
    assert facade.validate_native_snapshot_expectation(0, expected).status == status.StaleState
    assert facade.validate_native_snapshot_expectation(0, facade.native_snapshot_expectation(0)).current()
    assert branch.validate_snapshot_expectation(branch_expected).current()
    assert roster.agent(member, **expected_pins) is agent
    assert events == ["load", "reset"]

    # The resource grants no cross-world or cross-profile expectation.
    reference = ef_py.RuntimeFacade(1, REFERENCE_PLAN.read_text(encoding="utf-8"))
    reference_expected = reference.native_snapshot_expectation(0)
    assert reference.validate_native_snapshot_expectation(0, branch_expected).status == status.WrongOwner
    assert branch.validate_snapshot_expectation(reference_expected).status == status.WrongOwner
    assert reference.validate_native_snapshot_expectation(0, reference_expected).current()
    assert roster.agent(member, **expected_pins) is agent

    # Direct model reset retires the old assignment; retain exact resource
    # identity but require a new reset/lookup through the actual member owner.
    binding.reset(context={})
    with pytest.raises(DecisionRuntimeMemberReferenceError, match="member_not_live"):
        roster.agent(member, **expected_pins)
    assert branch.validate_snapshot_expectation(branch_expected).current()
    roster.reset(episode_seed=1)
    fresh = roster.capture_member("record")
    assert roster.agent(fresh, **expected_pins) is agent
    binding.close()
    with pytest.raises(DecisionRuntimeMemberReferenceError, match="member_not_live"):
        roster.agent(fresh, **expected_pins)
    assert branch.validate_snapshot_expectation(branch_expected).current()
    assert events == ["load", "reset", "reset", "reset", "close"]
