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


def test_host_input_needs_no_script_checkpoint_and_uses_existing_contract_projection(monkeypatch):
    import numpy as np

    observations = []
    projected = []
    monkeypatch.setattr(owner, "build_pilot_action", lambda action, **kwargs: projected.append(action) or action)
    agent = owner.create_air_execution_input_agent(
        policy_id="operator-test", read_input=lambda observation, *_: observations.append(observation) or [0, 0, 0, 1],
        action_authorizer=lambda *_: True, instrument_state=lambda: None,
    )
    try:
        agent.reset()
        result = agent.step(observation={"instruments": [0] * 42, "mission": [0] * 4,
                                         "undeclared_truth": [99]}, clock_s=0)
        assert np.array_equal(result.action, [0, 0, 0, 1])
        assert len(observations) == len(projected) == 1
        assert set(observations[0]) == {"instruments", "mission"}
        assert agent.model.policy.checkpoint is None
        assert agent.model.checkpoint_resource_pin is None
    finally:
        agent.close()


@pytest.mark.parametrize("values", [
    [2, 0, 0, 1], [0, 0], [float("nan"), 0, 0, 1],
    [1 + 1e-10, 0, 0, 1], [0, 0, 0, 1 + 1e-10],
    [True, 0, 0, 1], [0.0, False, 0.0, 1.0], ["0", 0, 0, 1],
])
def test_host_input_invalid_action_never_reaches_projection(monkeypatch, values):
    monkeypatch.setattr(owner, "build_pilot_action", lambda *_args, **_kwargs: pytest.fail("invalid action projected"))
    agent = owner.create_air_execution_input_agent(
        policy_id="operator-test", read_input=lambda *_: values,
        action_authorizer=lambda *_: True, instrument_state=lambda: None,
    )
    try:
        agent.reset()
        with pytest.raises(ValueError):
            agent.step(observation={"instruments": [0] * 42, "mission": [0] * 4}, clock_s=0)
    finally:
        agent.close()


def test_installed_layout_consumes_same_exact_release_from_unrelated_cwd(tmp_path, monkeypatch):
    from pathlib import Path
    import shutil

    from python.tasking_contracts.policy_checkpoint_resource import verify_checkpoint_resource

    installed = tmp_path / "site-packages"
    source_root = Path(owner.__file__).resolve().parents[3]
    # Use the maintained install rules, not a test copy of the resource list.
    cmake = (source_root / "CMakeLists.txt").read_text(encoding="utf-8")
    for path in (owner.AIR_EXECUTION_ARTIFACT, owner.AIR_EXECUTION_DESCRIPTOR):
        relative = path.relative_to(source_root)
        assert f'"${{CMAKE_CURRENT_SOURCE_DIR}}/{relative.as_posix()}"' in cmake
        destination = installed / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, destination)
    monkeypatch.chdir(tmp_path)
    descriptor = installed / owner.AIR_EXECUTION_DESCRIPTOR.relative_to(source_root)
    artifact = installed / owner.AIR_EXECUTION_ARTIFACT.relative_to(source_root)
    resource = verify_checkpoint_resource(
        descriptor.read_bytes(), artifact.read_bytes(),
        expected_descriptor_pin=owner.AIR_EXECUTION_DESCRIPTOR_PIN,
        expected_metadata=owner.AIR_EXECUTION_CHECKPOINT,
    )
    assert resource is not None
    agent = owner.create_air_execution_policy_agent(**_kwargs(
        artifact=artifact.read_bytes(), descriptor=descriptor.read_bytes(),
    ))
    try:
        assert agent.model.checkpoint_resource_pin == owner.AIR_EXECUTION_DESCRIPTOR_PIN
    finally:
        agent.close()
