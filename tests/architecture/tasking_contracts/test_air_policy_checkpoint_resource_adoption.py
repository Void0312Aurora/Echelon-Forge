"""Real Air selection consumes independently release-pinned metadata and bytes."""

from __future__ import annotations

from dataclasses import replace

import pytest

from python.runtime_bootstrap import ensure_repo_imports

ensure_repo_imports()

from python.rl.runtime import air_policy as owner  # noqa: E402
from python.tasking_contracts.common.decision_runtime import DECISION_RUNTIME_STATUS_READY  # noqa: E402
from python.tasking_contracts.policy_checkpoint_resource import PolicyCheckpointLoadError  # noqa: E402


def _kwargs(**updates):
    values = {
        "policy_id": owner.AIR_EXECUTION_CHECKPOINT.policy_id,
        "artifact": owner.AIR_EXECUTION_ARTIFACT.read_bytes(),
        "descriptor": owner.AIR_EXECUTION_DESCRIPTOR.read_bytes(),
        "action_authorizer": lambda *_: True,
        "instrument_state": lambda: None,
    }
    values.update(updates)
    return values


def test_real_air_owner_consumes_both_release_pins_with_independent_private_owners():
    first = owner.create_air_execution_policy_agent(**_kwargs())
    second = owner.create_air_execution_policy_agent(**_kwargs())
    try:
        assert first.model is not second.model
        assert first.model.model is not second.model.model
        assert first.status == DECISION_RUNTIME_STATUS_READY
        assert first.model.checkpoint_resource_pin == owner.AIR_EXECUTION_DESCRIPTOR_PIN
        assert first.model._admitted_checkpoint_resource_pins() == (
            owner.AIR_EXECUTION_DESCRIPTOR_PIN,
            replace(
                owner.AIR_EXECUTION_DESCRIPTOR_PIN,
                digest=owner.AIR_EXECUTION_CHECKPOINT.artifact_sha256,
            ),
        )
    finally:
        first.close()
        second.close()


@pytest.mark.parametrize("change", ["descriptor", "spelling", "body", "owner", "coordinated"])
def test_resource_mismatch_rejected_before_real_factory_load(monkeypatch, change):
    import hashlib
    import json

    values = _kwargs()
    if change == "descriptor":
        values["descriptor"] = b"{}"
    elif change == "spelling":
        values["descriptor"] += b" "
    elif change in ("body", "coordinated"):
        values["artifact"] += b" "
        if change == "coordinated":
            fields = json.loads(values["descriptor"])
            fields["artifact_sha256"] = hashlib.sha256(values["artifact"]).hexdigest()
            values["descriptor"] = json.dumps(fields).encode("utf-8")
    else:
        values["checkpoint"] = replace(owner.AIR_EXECUTION_CHECKPOINT, owner_ref="other.owner")

    class FactoryWitness:
        def get(self, *args, **kwargs):
            return original.get(*args, **kwargs)

        def create_for(self, **kwargs):
            pytest.fail("rejected resource reached the real model factory")

    original = owner.AIR_SCRIPTED_MODEL_REGISTRY
    monkeypatch.setattr(owner, "AIR_SCRIPTED_MODEL_REGISTRY", FactoryWitness())
    with pytest.raises((ValueError, PolicyCheckpointLoadError)):
        owner.create_air_execution_policy_agent(**values)


def test_explicit_legacy_body_only_path_needs_no_descriptor_file(tmp_path, monkeypatch):
    values = _kwargs(legacy_body_only=True, descriptor=None)
    monkeypatch.setattr(owner, "AIR_EXECUTION_DESCRIPTOR", tmp_path / "missing-descriptor.json")
    agent = owner.create_air_execution_policy_agent(**values)
    try:
        assert agent.model.checkpoint_resource_pin is None
        assert agent.model._admitted_checkpoint_resource_pins() is None
    finally:
        agent.close()


def test_legacy_mode_cannot_be_combined_with_descriptor_selection():
    with pytest.raises(ValueError, match="legacy_descriptor_conflict"):
        owner.create_air_execution_policy_agent(**_kwargs(legacy_body_only=True))


def test_normal_path_fails_closed_on_missing_selected_descriptor(tmp_path, monkeypatch):
    values = _kwargs(descriptor=None)
    monkeypatch.setattr(owner, "AIR_EXECUTION_DESCRIPTOR", tmp_path / "missing-descriptor.json")
    with pytest.raises(FileNotFoundError):
        owner.create_air_execution_policy_agent(**values)
