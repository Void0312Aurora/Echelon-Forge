from __future__ import annotations

from dataclasses import replace
import hashlib
import math
import pytest

from python.tasking_contracts.policy import (
    ActionContract,
    AgentBinding,
    FieldSpec,
    ObservationContract,
    PolicyCheckpoint,
    PolicyCheckpointLoadError,
    PolicyAdmission,
    PolicyDescriptor,
    PolicyRuntimeBinding,
    admit_policy,
    load_policy_checkpoint,
    select_policy,
    validate_policy_action,
    validate_policy_admission,
    project_policy_observation,
)
from python.tasking_contracts import policy as policy_contract
from python.tasking_contracts.common.decision_registry import (
    PolicyRegistration,
    PolicyRegistry,
)
from python.tasking_contracts.common.decision_runtime import (
    DecisionRuntimeAgent,
    DecisionRuntimeAgentSpec,
)


def maintained_observation_view_spec():
    # Only the maintained-view integration cases require the native adapter.
    from python.runtime_bootstrap import ensure_repo_imports

    ensure_repo_imports()
    from python.rl.runtime.world_batch.typed_observation_view import (
        maintained_observation_view_spec as owner_spec,
    )
    return owner_spec()


class _BoundModel:

    def __init__(self, action=(0.0, 0.5, 0.0, -0.5)):
        self.action = action
        self.observations = []
        self.closed = False

    def reset(self, *, context):
        self.reset_context = context

    def decide(self, *, observation, context, dt):
        self.observations.append((observation, context, dt))
        return self.action

    def close(self):
        self.closed = True


def _policy(
    *, major: int = 1, field: str = "ownship.velocity"
) -> PolicyDescriptor:
    return PolicyDescriptor(
        "community.air.policy",
        "1.0.0",
        ObservationContract(
            "air_observation",
            major,
            1,
            required=(FieldSpec(field, "Vector3", (3,), "meter_per_second", "agent_observation"),),
        ),
        ActionContract("PilotActionAssignment", 1, 0, 4, "platform_control"),
    )


def _binding() -> AgentBinding:
    return AgentBinding(
        "autopilot",
        frozenset({"agent_observation", "belief"}),
        frozenset({"PilotActionAssignment"}),
        frozenset({"platform_control"}),
    )


def _catalogue() -> dict[str, FieldSpec]:
    return {"ownship.velocity": FieldSpec("ownship.velocity", "Vector3", (3,), "meter_per_second")}


def _checkpoint(policy: PolicyDescriptor) -> PolicyCheckpoint:
    return PolicyCheckpoint(
        checkpoint_ref="artifact://air/policy-v1",
        artifact_sha256="a" * 64,
        policy_id=policy.policy_id,
        policy_version=policy.version,
        observation_view_ref=policy.observation.view_ref,
        observation_major=policy.observation.major,
        observation_minor=policy.observation.minor,
        action_interface_ref=policy.action.interface_ref,
        action_major=policy.action.major,
        action_minor=policy.action.minor,
        owner_ref="owner://policy-registry",
    )


def _admit(policy: PolicyDescriptor, binding: AgentBinding | None = None, **overrides):
    evidence = dict(
        field_catalogue=_catalogue(), observation_version=(1, 1),
        action_versions={"PilotActionAssignment": (1, 0)},
        action_dimensions={"PilotActionAssignment": 4}, checkpoint=policy.checkpoint,
    )
    evidence.update(overrides)
    return admit_policy(policy, _binding() if binding is None else binding, **evidence)


def test_policy_metadata_is_opaque_to_contract_admission() -> None:
    kwargs = dict(
        binding=_binding(),
        field_catalogue=_catalogue(),
        observation_version=(1, 2),
        action_versions={"PilotActionAssignment": (1, 0)},
        action_dimensions={"PilotActionAssignment": 4},
    )
    scripted = replace(_policy(), metadata={"algorithm": "scripted"})
    learned = replace(_policy(), metadata={"algorithm": "learned", "framework": "custom"})
    assert admit_policy(scripted, **kwargs).admitted
    assert admit_policy(learned, **kwargs).admitted


def test_selected_maintained_observation_view_is_admitted_and_recorded() -> None:
    policy = PolicyDescriptor(
        "community.air.policy",
        "1.0.0",
        ObservationContract("gym_envs.observation_view", 1, 0, required=()),
        ActionContract("PilotActionAssignment", 1, 0, 4, "platform_control"),
    )
    result = admit_policy(
        policy,
        _binding(),
        field_catalogue={},
        observation_version=(1, 0),
        action_versions={"PilotActionAssignment": (1, 0)},
        action_dimensions={"PilotActionAssignment": 4},
        observation_view=maintained_observation_view_spec(),
    )
    assert result.admitted
    assert result.observation_view_ref == "gym_envs.observation_view"
    assert result.observation_view_schema_version == "1.0"
    assert result.as_dict()["observation_view_ref"] == "gym_envs.observation_view"


def test_selected_observation_view_provenance_reaches_existing_model_context() -> None:
    policy = PolicyDescriptor(
        "community.air.policy",
        "1.0.0",
        ObservationContract("gym_envs.observation_view", 1, 0, required=()),
        ActionContract("PilotActionAssignment", 1, 0, 4, "platform_control"),
    )
    admission = admit_policy(
        policy,
        _binding(),
        field_catalogue={},
        observation_version=(1, 0),
        action_versions={"PilotActionAssignment": (1, 0)},
        action_dimensions={"PilotActionAssignment": 4},
        observation_view=maintained_observation_view_spec(),
    )
    model = _BoundModel()
    runtime_binding = PolicyRuntimeBinding(
        policy,
        admission,
        model,
        bounds=((-1, 1),) * 4,
        timing="window",
    )
    runtime_binding.decide(observation={}, context={}, dt=0.0)
    assert model.observations[0][1]["policy_observation_view_ref"] == (
        "gym_envs.observation_view"
    )
    assert model.observations[0][1]["policy_observation_view_schema_version"] == "1.0"


def test_selected_observation_view_mismatch_fails_before_policy_admission() -> None:
    result = admit_policy(
        _policy(),
        _binding(),
        field_catalogue=_catalogue(),
        observation_version=(1, 0),
        action_versions={"PilotActionAssignment": (1, 0)},
        action_dimensions={"PilotActionAssignment": 4},
        observation_view=maintained_observation_view_spec(),
    )
    assert not result.admitted
    assert (
        "policy.observation_view_ref_mismatch:air_observation!=gym_envs.observation_view"
        in result.diagnostics
    )


def test_invalid_selected_observation_view_is_rejected_before_field_consumption() -> None:
    view = replace(maintained_observation_view_spec(), schema_version="2.0")
    result = admit_policy(
        PolicyDescriptor(
            "community.air.policy",
            "1.0.0",
                ObservationContract("gym_envs.observation_view", 1, 0, required=()),
            ActionContract("PilotActionAssignment", 1, 0, 4, "platform_control"),
        ),
        _binding(),
        field_catalogue={},
        observation_version=(1, 0),
        action_versions={"PilotActionAssignment": (1, 0)},
        action_dimensions={"PilotActionAssignment": 4},
        observation_view=view,
    )
    assert not result.admitted
    assert any(item.startswith("policy.observation_view_invalid:") for item in result.diagnostics)


def test_external_checkpoint_requires_owner_identity_and_contract_match() -> None:
    base = _policy()
    checkpoint = _checkpoint(base)
    policy = replace(base, checkpoint=checkpoint)
    kwargs = dict(
        binding=_binding(),
        field_catalogue=_catalogue(),
        observation_version=(1, 2),
        action_versions={"PilotActionAssignment": (1, 0)},
        action_dimensions={"PilotActionAssignment": 4},
    )
    missing = admit_policy(policy, **kwargs)
    assert not missing.admitted
    assert missing.diagnostics[0] == "policy.checkpoint_missing"

    admitted = admit_policy(policy, checkpoint=checkpoint, **kwargs)
    assert admitted.admitted and admitted.checkpoint == checkpoint
    assert admitted.as_dict()["checkpoint"]["artifact_sha256"] == "a" * 64

    changed = admit_policy(
        policy,
        checkpoint=replace(checkpoint, artifact_sha256="b" * 64),
        **kwargs,
    )
    assert not changed.admitted
    assert "policy.checkpoint_identity_mismatch" in changed.diagnostics


def test_external_checkpoint_provenance_reaches_existing_model_context() -> None:
    base = _policy()
    checkpoint = _checkpoint(base)
    policy = replace(base, checkpoint=checkpoint)
    admission = admit_policy(
        policy,
        _binding(),
        field_catalogue=_catalogue(),
        observation_version=(1, 1),
        action_versions={"PilotActionAssignment": (1, 0)},
        action_dimensions={"PilotActionAssignment": 4},
        checkpoint=checkpoint,
    )
    model = _BoundModel()
    binding = PolicyRuntimeBinding(
        policy,
        admission,
        model,
        bounds=((-1, 1),) * 4,
        timing="window",
    )
    binding.reset(context={})
    binding.decide(
        observation={"ownship.velocity": [1.0, 2.0, 3.0]},
        context={},
        dt=0.0,
    )
    assert model.observations[0][1]["policy_checkpoint_ref"] == checkpoint.checkpoint_ref
    assert model.observations[0][1]["policy_checkpoint_sha256"] == checkpoint.artifact_sha256
    assert model.observations[0][1]["policy_checkpoint_owner"] == checkpoint.owner_ref


def test_checkpoint_bytes_are_verified_before_owner_loading() -> None:
    base = _policy()
    payload = b"owner-checkpoint-bytes"
    checkpoint = replace(_checkpoint(base), artifact_sha256=hashlib.sha256(payload).hexdigest())
    loaded: list[bytes] = []
    model = _BoundModel()

    result = load_policy_checkpoint(
        checkpoint,
        payload,
        owner_loader=lambda value: loaded.append(value) or model,
    )
    assert result is model
    assert loaded == [payload]

    with pytest.raises(PolicyCheckpointLoadError, match="artifact_digest_mismatch"):
        load_policy_checkpoint(checkpoint, b"tampered", owner_loader=lambda value: model)
    assert loaded == [payload]


def test_checkpoint_owner_loader_must_return_existing_model_protocol() -> None:
    base = _policy()
    payload = b"owner-checkpoint-bytes"
    checkpoint = replace(_checkpoint(base), artifact_sha256=hashlib.sha256(payload).hexdigest())
    with pytest.raises(PolicyCheckpointLoadError, match="model_protocol_invalid"):
        load_policy_checkpoint(checkpoint, payload, owner_loader=lambda value: object())


def test_checkpoint_artifact_binding_factory_keeps_owner_loader_in_the_existing_binding() -> None:
    base = _policy()
    payload = b"owner-checkpoint-bytes"
    checkpoint = replace(_checkpoint(base), artifact_sha256=hashlib.sha256(payload).hexdigest())
    policy = replace(base, checkpoint=checkpoint)
    admission = admit_policy(
        policy,
        _binding(),
        field_catalogue=_catalogue(),
        observation_version=(1, 1),
        action_versions={"PilotActionAssignment": (1, 0)},
        action_dimensions={"PilotActionAssignment": 4},
        checkpoint=checkpoint,
    )
    loaded: list[bytes] = []
    model = _BoundModel()
    binding = PolicyRuntimeBinding.from_checkpoint_artifact(
        policy,
        admission,
        payload,
        owner_loader=lambda value: loaded.append(value) or model,
        bounds=((-1, 1),) * 4,
        timing="window",
    )
    binding.reset(context={})
    binding.decide(
        observation={"ownship.velocity": [1.0, 2.0, 3.0]},
        context={},
        dt=0.0,
    )
    assert loaded == [payload]
    assert model.observations[0][1]["policy_checkpoint_ref"] == checkpoint.checkpoint_ref


@pytest.mark.parametrize("case,exception,error", [
    ("forged", ValueError, "admission_not_owner_validated"),
    ("rejected", ValueError, "runtime_binding_not_admitted"),
    ("checkpoint", ValueError, "runtime_binding_checkpoint_mismatch"),
    ("timing", ValueError, "action_timing_mismatch"),
    ("dimension", ValueError, "action_dimension_mismatch"),
    ("authorizer", TypeError, "action_authorizer must be callable"),
    ("projector", TypeError, "action_projector must be callable"),
    ("false_projector", TypeError, "action_projector must be callable"),
    ("observation_projector", TypeError, "observation_projector must be callable"),
    ("action_values", TypeError, "action_values must be callable"),
    ("schema", ValueError, "admission_not_owner_validated"),
    ("identity", ValueError, "runtime_binding_not_admitted"),
    ("view_receipt", ValueError, "admission_not_owner_validated"),
    ("resealed", ValueError, "admission_not_owner_validated"),
    ("stale_policy", ValueError, "runtime_binding_policy_mismatch"),
    ("stale_owner", ValueError, "runtime_binding_checkpoint_mismatch"),
    ("nonfinite_bounds", ValueError, "bounds must be finite and ordered"),
    ("reversed_bounds", ValueError, "bounds must be finite and ordered"),
    ("malformed_bounds", ValueError, "bounds must be finite and ordered"),
])
def test_checkpoint_binding_rejects_invalid_contract_before_owner_loader(
    case, exception, error, monkeypatch
):
    payload = b"owner-checkpoint-bytes"
    base = _policy()
    checkpoint = replace(_checkpoint(base), artifact_sha256=hashlib.sha256(payload).hexdigest())
    policy = replace(base, checkpoint=checkpoint)
    admission = admit_policy(
        policy, _binding(), field_catalogue=_catalogue(), observation_version=(1, 1),
        action_versions={"PilotActionAssignment": (1, 0)},
        action_dimensions={"PilotActionAssignment": 4}, checkpoint=checkpoint,
    )
    assert admission.admitted
    kwargs = dict(bounds=((-1, 1),) * 4, timing="window")
    if case == "forged":
        admission = PolicyAdmission(True, policy.policy_id, (), checkpoint=checkpoint)
    elif case == "rejected":
        admission = admit_policy(
            policy, _binding(), field_catalogue={}, observation_version=(1, 1),
            action_versions={"PilotActionAssignment": (1, 0)},
            action_dimensions={"PilotActionAssignment": 4}, checkpoint=checkpoint,
        )
        assert not admission.admitted
    elif case == "checkpoint":
        policy = replace(policy, checkpoint=replace(checkpoint, artifact_sha256="a" * 64))
    elif case == "timing":
        kwargs["timing"] = "per_tick"
    elif case == "dimension":
        kwargs["bounds"] = ((-1, 1),) * 3
    elif case == "authorizer":
        kwargs["action_authorizer"] = object()
    elif case == "projector":
        kwargs["action_projector"] = object()
    elif case == "false_projector":
        kwargs["action_projector"] = False
    elif case in {"observation_projector", "action_values"}:
        kwargs[case] = object()
    elif case == "schema":
        admission = replace(admission, schema_version="echelon_forge.policy_contract.v2")
    elif case == "identity":
        admission = replace(admission, policy_id="another.policy")
    elif case == "view_receipt":
        admission = replace(admission, observation_view_ref="another.view")
    elif case == "resealed":
        rejected = _admit(policy, field_catalogue={})
        admission = replace(rejected, admitted=True, diagnostics=())
    elif case == "stale_policy":
        policy = replace(policy, stateful=True)
    elif case == "stale_owner":
        policy = replace(policy, checkpoint=replace(checkpoint, owner_ref="owner://changed"))
    elif case == "nonfinite_bounds":
        kwargs["bounds"] = ((-math.inf, 1),) * 4
    elif case == "reversed_bounds":
        kwargs["bounds"] = ((1, -1),) * 4
    elif case == "malformed_bounds":
        kwargs["bounds"] = ((-1, 0, 1),) * 4
    loaded = []
    checkpoint_loads = []
    original_loader = policy_contract.load_policy_checkpoint

    def checkpoint_loader(*args, **loader_kwargs):
        checkpoint_loads.append(True)
        return original_loader(*args, **loader_kwargs)

    monkeypatch.setattr(policy_contract, "load_policy_checkpoint", checkpoint_loader)
    with pytest.raises(exception, match=error):
        PolicyRuntimeBinding.from_checkpoint_artifact(
            policy, admission, payload,
            owner_loader=lambda value: loaded.append(value) or _BoundModel(), **kwargs,
        )
    assert loaded == []
    assert checkpoint_loads == []


def test_checkpoint_binding_freezes_owner_inputs_before_loading() -> None:
    payload = b"owner-checkpoint-bytes"
    base = _policy()
    checkpoint = replace(_checkpoint(base), artifact_sha256=hashlib.sha256(payload).hexdigest())
    policy = replace(base, checkpoint=checkpoint)
    bounds = [[-1, 1] for _ in range(4)]

    def load_owner(value):
        assert value == payload
        bounds[0][:] = [math.nan, -math.inf]
        return _BoundModel()

    binding = PolicyRuntimeBinding.from_checkpoint_artifact(
        policy, _admit(policy), payload, owner_loader=load_owner, bounds=bounds, timing="window"
    )
    assert binding.bounds == ((-1, 1),) * 4


def test_checkpoint_construction_checks_binding_once_before_loading(monkeypatch) -> None:
    payload = b"owner-checkpoint-bytes"
    base = _policy()
    checkpoint = replace(_checkpoint(base), artifact_sha256=hashlib.sha256(payload).hexdigest())
    policy = replace(base, checkpoint=checkpoint)
    events = []
    validate_inputs = PolicyRuntimeBinding._validate_binding_inputs

    def validate(*args, **kwargs):
        events.append("binding")
        return validate_inputs(*args, **kwargs)

    def load_owner(value):
        assert value == payload
        assert events == ["binding"]
        events.append("loader")
        return _BoundModel()

    monkeypatch.setattr(PolicyRuntimeBinding, "_validate_binding_inputs", staticmethod(validate))
    runtime = PolicyRuntimeBinding.from_checkpoint_artifact(
        policy, _admit(policy), payload, owner_loader=load_owner,
        bounds=((-1, 1),) * 4, timing="window",
    )
    assert events == ["binding", "loader"]
    runtime.reset(context={})
    assert runtime.decide(observation={"ownship.velocity": [1, 2, 3]}, context={}, dt=0) == (
        0, 0.5, 0, -0.5
    )
    runtime.close()


@pytest.mark.parametrize("tag", [None, "community.new_implementation", "learned"])
def test_policy_runtime_ignores_implementation_labels(tag) -> None:
    policy = replace(_policy(), metadata={"author_labels": ["human", "commander", "new.tag"]})
    model = _BoundModel()
    model.algorithm_label = tag
    binding = PolicyRuntimeBinding(
        policy, _admit(policy), model, bounds=((-1, 1),) * 4, timing="window",
    )
    runtime = DecisionRuntimeAgent(
        DecisionRuntimeAgentSpec("a", policy.policy_id, "air", "autopilot"), binding,
    )
    runtime.reset()
    result = runtime.step(observation={"ownship.velocity": [1, 2, 3]}, clock_s=0)
    assert result.action == model.action
    assert result.report.policy_id == policy.policy_id
    runtime.close()
    assert model.closed


@pytest.mark.parametrize("legacy_kind", ["learned", "novel.owner.category"])
def test_direct_policy_runtime_uses_owner_receipt_for_legacy_metadata(legacy_kind) -> None:
    policy = replace(_policy(), metadata={"legacy_import_label": legacy_kind})
    binding = PolicyRuntimeBinding(
        policy, _admit(policy), _BoundModel(), bounds=((-1, 1),) * 4, timing="window",
    )
    runtime = DecisionRuntimeAgent(
        DecisionRuntimeAgentSpec("a", policy.policy_id, "air", "autopilot"), binding,
    )
    runtime.reset()
    assert runtime.step(observation={"ownship.velocity": [1, 2, 3]}, clock_s=0).action == (
        0, 0.5, 0, -0.5
    )
    runtime.close()


@pytest.mark.parametrize("change", ["version", "observation", "action"])
def test_admission_cannot_be_reused_for_a_changed_descriptor(change) -> None:
    policy = _policy()
    admission = _admit(policy)
    changed = {
        "version": replace(policy, version="2"),
        "observation": replace(policy, observation=replace(policy.observation, major=2)),
        "action": replace(policy, action=replace(policy.action, authority_scope="mission_command")),
    }[change]
    with pytest.raises(ValueError, match="runtime_binding_policy_mismatch"):
        PolicyRuntimeBinding(changed, admission, _BoundModel(), bounds=((-1, 1),) * 4, timing="window")
    with pytest.raises(ValueError, match="runtime_binding_policy_mismatch"):
        project_policy_observation(changed, admission, {}, optional_defaults={})


def test_admission_requires_fresh_validation_for_changed_owner_binding() -> None:
    policy = _policy()
    owner = _binding()
    admission = _admit(policy, owner)
    assert validate_policy_admission(policy, admission, binding=owner) == owner
    changed_owner = replace(owner, allowed_authority_scopes=frozenset())
    with pytest.raises(ValueError, match="owner_binding_mismatch"):
        validate_policy_admission(policy, admission, binding=changed_owner)
    assert not _admit(policy, changed_owner).admitted


@pytest.mark.parametrize("role,scope,error", [
    ("commander", "platform_control", "owner_role_mismatch"),
    ("autopilot", "mission_command", "owner_authority_mismatch"),
])
def test_runtime_rejects_policy_admission_under_another_owner(role, scope, error) -> None:
    policy = _policy()
    binding = PolicyRuntimeBinding(
        policy, _admit(policy), _BoundModel(), bounds=((-1, 1),) * 4, timing="window"
    )
    with pytest.raises(ValueError, match=error):
        DecisionRuntimeAgent(
            DecisionRuntimeAgentSpec("a", policy.policy_id, "air", role, authority_scope=scope), binding
        )


def test_serialized_admission_is_evidence_and_cannot_restore_a_receipt() -> None:
    policy = _policy()
    document = _admit(policy).as_dict()
    assert "_validation_marker" not in document
    reconstructed = PolicyAdmission(**document)
    with pytest.raises(ValueError, match="not_owner_validated"):
        project_policy_observation(policy, reconstructed, {}, optional_defaults={})


@pytest.mark.parametrize("kind", ["scripted", "learned", "human", "hybrid"])
def test_current_policy_path_preserves_existing_mock_runtime_action_parity(kind) -> None:
    policy = replace(_policy(), metadata={"author_labels": [kind, "commander", "community.new"]})
    registration = PolicyRegistration(policy.policy_id, "air", ("autopilot",), _BoundModel)
    registry = PolicyRegistry((registration,))
    spec = DecisionRuntimeAgentSpec("a", registration.policy_id, "air", "autopilot")
    assert registry.get(registration.policy_id) is registration
    admission = admit_policy(
        policy, _binding(), field_catalogue=_catalogue(), observation_version=(1, 1),
        action_versions={"PilotActionAssignment": (1, 0)},
        action_dimensions={"PilotActionAssignment": 4},
    )
    assert admission.admitted
    runtimes = []
    for migrated in (False, True):
        model = registry.create_for(
            domain=registration.domain, role_id=registration.role_ids[0],
            policy_id=registration.policy_id,
        )
        bound = PolicyRuntimeBinding(
            policy, admission, model, bounds=((-1, 1),) * 4, timing="window"
        ) if migrated else model
        runtime = DecisionRuntimeAgent(spec, bound)
        runtime.reset(episode_seed=7)
        runtimes.append((runtime, model))
    outputs = [runtime.step(observation={"ownship.velocity": [1, 2, 3]}, clock_s=0.1)
               for runtime, _model in runtimes]
    assert outputs[0] == outputs[1]
    for runtime, model in runtimes:
        runtime.close()
        assert model.closed


@pytest.mark.parametrize("case", ["role", "domain", "status"])
def test_current_registry_rejects_selection_mismatch_without_constructing_models(case) -> None:
    created = []
    registry = PolicyRegistry((PolicyRegistration(
        "legacy", "air", ("autopilot",), lambda: created.append(True) or _BoundModel(),
        status="demo" if case == "status" else "maintained",
    ),))
    domain = "naval" if case == "domain" else "air"
    role = "commander" if case == "role" else "autopilot"
    expected = {
        "role": "does not declare role", "domain": "belongs to domain", "status": "status is not admitted",
    }[case]
    with pytest.raises(ValueError, match=expected):
        registry.create_for(
            policy_id="legacy", domain=domain, role_id=role,
            statuses=frozenset({"maintained"}),
        )
    assert created == []


def test_current_policy_metadata_does_not_translate_labels_into_rights() -> None:
    registry = PolicyRegistry((PolicyRegistration(
        "legacy", "air", ("autopilot",), _BoundModel,
    ),))
    assert registry.get("legacy").policy_id == "legacy"
    policy = replace(_policy(), metadata={"author_labels": ["human", "commander"]})
    denied = admit_policy(
        policy, replace(_binding(), allowed_authority_scopes=frozenset()),
        field_catalogue=_catalogue(), observation_version=(1, 1),
        action_versions={"PilotActionAssignment": (1, 0)},
        action_dimensions={"PilotActionAssignment": 4},
    )
    assert not denied.admitted
    assert any("authority_scope_unauthorized" in error for error in denied.diagnostics)


def test_current_registry_has_no_legacy_wire_reader_or_aliases() -> None:
    from python.tasking_contracts.common import decision_registry

    for retired in (
        "LegacyPolicyAdapter", "LegacyDecisionModelAdapter",
        "LEGACY_DECISION_MODEL_SCHEMA_VERSION", "DECISION_MODEL_STATUSES",
    ):
        assert not hasattr(decision_registry, retired)
        assert retired not in decision_registry.__all__
    # Historical wire documents are not current registration or descriptor
    # values. Neither an explicit former token, unknown token nor missing
    # version implicitly gains an admitted current object.
    legacy = {"model_id": "fixture", "domain": "fixture", "role_id": "sample",
              "model_kind": "opaque"}
    for document in (legacy, {**legacy, "schema_version": "v2"},
                     {**legacy, "schema_version": "echelon_forge.legacy_decision_model.v1"}):
        with pytest.raises(TypeError, match="PolicyRegistration"):
            PolicyRegistry().register(document)
        with pytest.raises(TypeError):
            PolicyDescriptor(**document)


def test_unknown_metadata_does_not_grant_authority() -> None:
    policy = PolicyDescriptor(
        "community.custom",
        "1",
        ObservationContract("air_observation", 1, 0, required=()),
        ActionContract("PilotActionAssignment", 1, 0, 4, "mission_command"),
    )
    result = admit_policy(
        policy,
        _binding(),
        field_catalogue={},
        observation_version=(1, 0),
        action_versions={"PilotActionAssignment": (1, 0)},
        action_dimensions={"PilotActionAssignment": 4},
    )
    assert result.admitted is False
    assert "policy.authority_scope_unauthorized" in result.diagnostics[0]


def test_missing_field_shape_and_action_dimension_fail_closed() -> None:
    result = admit_policy(
        _policy(field="tracks"),
        _binding(),
        field_catalogue=_catalogue(),
        observation_version=(1, 1),
        action_versions={"PilotActionAssignment": (1, 0)},
        action_dimensions={"PilotActionAssignment": 3},
    )
    assert result.admitted is False
    assert any(item.startswith("policy.required_field_missing") for item in result.diagnostics)
    assert any(item.startswith("policy.action_dimension_mismatch") for item in result.diagnostics)


def test_present_optional_field_uses_the_same_typed_checks() -> None:
    policy = PolicyDescriptor(
        "p",
        "1",
        ObservationContract(
            "view",
            1,
            0,
            optional=(FieldSpec("temperature", "Scalar", (), "kelvin"),),
        ),
        ActionContract("PilotActionAssignment", 1, 0, 4, "platform_control"),
    )
    result = admit_policy(
        policy,
        _binding(),
        field_catalogue={"temperature": FieldSpec("temperature", "Vector3", (3,), "meter")},
        observation_version=(1, 0),
        action_versions={"PilotActionAssignment": (1, 0)},
        action_dimensions={"PilotActionAssignment": 4},
    )
    assert result.admitted is False
    assert "policy.field_semantics_mismatch:observation.optional.temperature" in result.diagnostics


def test_registered_action_interface_without_dimension_evidence_is_rejected() -> None:
    result = admit_policy(
        _policy(),
        _binding(),
        field_catalogue=_catalogue(),
        observation_version=(1, 1),
        action_versions={"PilotActionAssignment": (1, 0)},
        action_dimensions={},
    )
    assert result.admitted is False
    assert (
        "policy.action_dimension_missing:action.dimension.PilotActionAssignment"
        in result.diagnostics
    )


def test_major_version_and_unauthorized_truth_source_are_rejected() -> None:
    policy = PolicyDescriptor(
        "p",
        "1",
        ObservationContract(
            "view", 2, 0, required=(FieldSpec("truth", "Scalar", source_layer="world_truth"),)
        ),
        ActionContract("PilotActionAssignment", 1, 0, 4, "platform_control"),
    )
    result = admit_policy(
        policy,
        _binding(),
        field_catalogue={"truth": FieldSpec("truth", "Scalar", source_layer="world_truth")},
        observation_version=(1, 0),
        action_versions={"PilotActionAssignment": (1, 0)},
        action_dimensions={"PilotActionAssignment": 4},
    )
    assert result.admitted is False
    assert "policy.version_major_mismatch" in result.diagnostics[0]
    assert any(item.startswith("policy.field_source_unauthorized") for item in result.diagnostics)


def test_unknown_action_interface_is_rejected_independent_of_metadata() -> None:
    policy = _policy()
    policy = PolicyDescriptor(
        policy.policy_id,
        policy.version,
        policy.observation,
        ActionContract("unknown", 1, 0, 4, "platform_control"),
    )
    result = admit_policy(
        policy,
        _binding(),
        field_catalogue=_catalogue(),
        observation_version=(1, 1),
        action_versions={},
        action_dimensions={},
    )
    assert result.admitted is False
    assert "policy.action_interface_unknown:action.interface_ref.unknown" in result.diagnostics


def test_source_provenance_and_action_timing_are_semantics() -> None:
    result = admit_policy(
        _policy(),
        _binding(),
        field_catalogue={
            "ownship.velocity": replace(_catalogue()["ownship.velocity"], source_layer="belief")
        },
        observation_version=(1, 1),
        action_versions={"PilotActionAssignment": (1, 0)},
        action_dimensions={"PilotActionAssignment": 4},
        action_timings={"PilotActionAssignment": "per_tick"},
    )
    assert not result.admitted
    assert any("field_semantics_mismatch" in d for d in result.diagnostics)
    assert "policy.action_timing_mismatch:action.timing" in result.diagnostics


@pytest.mark.parametrize("invalid", [2.0, math.nan, math.inf])
def test_action_rejects_out_of_bounds_or_non_finite_value(invalid) -> None:
    assert validate_policy_action(
        _policy(), (0.0, invalid, 0.0, 0.0), bounds=((-1, 1),) * 4, timing="window"
    ) == ("policy.action_out_of_bounds:action.values[1]",)


def test_explicit_policy_selection_and_legacy_bridge_fail_closed() -> None:
    policies = {"a@1": _policy(), "b@1": replace(_policy(), policy_id="b")}
    assert select_policy(policies, policy_ref="b@1").policy_id == "b"
    with pytest.raises(ValueError, match="selection_missing"):
        select_policy(policies, policy_ref="missing")


def test_optional_minor_projection_has_explicit_default_and_stable_order() -> None:
    base = _policy()
    policy = replace(
        base,
        observation=replace(
            base.observation, optional=(FieldSpec("temperature", "Scalar", unit="kelvin"),)
        ),
    )
    admission = admit_policy(
        policy,
        _binding(),
        field_catalogue=_catalogue(),
        observation_version=(1, 2),
        action_versions={"PilotActionAssignment": (1, 0)},
        action_dimensions={"PilotActionAssignment": 4},
    )
    assert admission.admitted
    with pytest.raises(ValueError, match="field_value_missing:temperature"):
        project_policy_observation(
            policy, admission, {"ownship.velocity": [1, 2, 3]}, optional_defaults={}
        )
    values, sources = project_policy_observation(
        policy,
        admission,
        {"ownship.velocity": [1, 2, 3]},
        optional_defaults={"temperature": 273.15},
    )
    assert values == ((1, 2, 3), 273.15)
    assert sources == ("agent_observation:ownship.velocity", "explicit_default:temperature")


def test_admitted_policy_binds_existing_model_lifecycle_and_action_owner() -> None:
    policy = _policy()
    admission = admit_policy(
        policy,
        _binding(),
        field_catalogue=_catalogue(),
        observation_version=(1, 1),
        action_versions={"PilotActionAssignment": (1, 0)},
        action_dimensions={"PilotActionAssignment": 4},
    )
    model = _BoundModel()
    binding = PolicyRuntimeBinding(
        policy,
        admission,
        model,
        bounds=((-1, 1),) * 4,
        timing="window",
    )
    runtime = DecisionRuntimeAgent(
        DecisionRuntimeAgentSpec(
            agent_id="a1",
            policy_id=policy.policy_id,
            domain="air",
            role_id="autopilot",
                    ),
        binding,
    )
    runtime.reset(context={"episode": "e1"})
    step = runtime.step(
        observation={"ownship.velocity": [1.0, 2.0, 3.0]},
        clock_s=0.1,
        observation_version="air_observation@1.1",
    )
    action = step.action
    assert action == model.action
    assert model.observations[0][0] == ((1.0, 2.0, 3.0),)
    assert model.observations[0][1]["policy_id"] == policy.policy_id
    runtime.close()
    assert model.closed


def test_runtime_binding_rejects_caller_constructed_admission() -> None:
    policy = _policy()
    forged = PolicyAdmission(True, policy.policy_id, ())
    with pytest.raises(ValueError, match="not_owner_validated"):
        PolicyRuntimeBinding(
            policy,
            forged,
            _BoundModel(),
            bounds=((-1, 1),) * 4,
            timing="window",
        )


def test_runtime_binding_rejects_resealed_owner_admission() -> None:
    policy = _policy()
    rejected = admit_policy(
        policy,
        _binding(),
        field_catalogue=_catalogue(),
        observation_version=(1, 1),
        action_versions={"PilotActionAssignment": (1, 0)},
        action_dimensions={"PilotActionAssignment": 3},
    )
    assert not rejected.admitted
    resealed = replace(rejected, admitted=True, diagnostics=())
    with pytest.raises(ValueError, match="not_owner_validated"):
        PolicyRuntimeBinding(
            policy,
            resealed,
            _BoundModel(),
            bounds=((-1, 1),) * 4,
            timing="window",
        )


def test_policy_runtime_binding_rejects_owner_action_before_projection() -> None:
    policy = _policy()
    admission = admit_policy(
        policy,
        _binding(),
        field_catalogue=_catalogue(),
        observation_version=(1, 1),
        action_versions={"PilotActionAssignment": (1, 0)},
        action_dimensions={"PilotActionAssignment": 4},
    )
    binding = PolicyRuntimeBinding(
        policy,
        admission,
        _BoundModel(action=(0.0, 2.0, 0.0, 0.0)),
        bounds=((-1, 1),) * 4,
        timing="window",
    )
    binding.reset(context={})
    with pytest.raises(ValueError, match=r"policy.action_out_of_bounds:action.values\[1\]"):
        binding.decide(
            observation={"ownship.velocity": [1.0, 2.0, 3.0]},
            context={},
            dt=0.0,
        )


def test_policy_runtime_binding_can_delegate_action_projection_to_owner_endpoint() -> None:
    policy = _policy()
    admission = admit_policy(
        policy,
        _binding(),
        field_catalogue=_catalogue(),
        observation_version=(1, 1),
        action_versions={"PilotActionAssignment": (1, 0)},
        action_dimensions={"PilotActionAssignment": 4},
    )
    projected: list[tuple[float, ...]] = []
    binding = PolicyRuntimeBinding(
        policy,
        admission,
        _BoundModel(),
        bounds=((-1, 1),) * 4,
        timing="window",
        action_projector=lambda action: projected.append(tuple(action)) or {"native": tuple(action)},
    )
    binding.reset(context={})
    result = binding.decide(
        observation={"ownship.velocity": [1.0, 2.0, 3.0]},
        context={},
        dt=0.0,
    )
    assert result == {"native": (0.0, 0.5, 0.0, -0.5)}
    assert projected == [(0.0, 0.5, 0.0, -0.5)]


def test_existing_runtime_path_runs_owner_action_authorization_before_projection() -> None:
    policy = replace(_policy(), metadata={"algorithm": "novel.owner.algorithm"})
    admission = admit_policy(
        policy,
        _binding(),
        field_catalogue=_catalogue(),
        observation_version=(1, 1),
        action_versions={"PilotActionAssignment": (1, 0)},
        action_dimensions={"PilotActionAssignment": 4},
    )
    projected: list[tuple[float, ...]] = []
    owner_state = {"authorized": True}

    def owner_authorizer(action, context, _dt):
        del action
        errors = []
        if context.get("action_mask_open") is not True:
            errors.append("policy.action_mask_closed")
        if context.get("authority_scope") != "platform_control" or not owner_state["authorized"]:
            errors.append("policy.action_authority_missing")
        expiry = context.get("action_expires_at_s")
        if expiry is None or context["clock_s"] > expiry:
            errors.append("policy.action_expired")
        return tuple(errors)

    binding = PolicyRuntimeBinding(
        policy,
        admission,
        _BoundModel(),
        bounds=((-1, 1),) * 4,
        timing="window",
        action_authorizer=owner_authorizer,
        action_projector=lambda action: projected.append(tuple(action)) or tuple(action),
    )
    runtime = DecisionRuntimeAgent(
        DecisionRuntimeAgentSpec(
            agent_id="a1",
            policy_id=policy.policy_id,
            domain="air",
            role_id="autopilot",
                        authority_scope="platform_control",
        ),
        binding,
    )
    runtime.reset(context={})
    accepted = runtime.step(
        observation={"ownship.velocity": [1.0, 2.0, 3.0]},
        clock_s=0.1,
        observation_version="air_observation@1.1",
        context={"action_mask_open": True, "action_expires_at_s": 1.0},
    )
    assert accepted.action == (0.0, 0.5, 0.0, -0.5)
    assert projected == [accepted.action]

    owner_state["authorized"] = False
    with pytest.raises(ValueError, match="policy.action_authority_missing"):
        runtime.step(
            observation={"ownship.velocity": [1.0, 2.0, 3.0]}, clock_s=0.15,
            context={"action_mask_open": True, "action_expires_at_s": 1.0},
        )
    assert projected == [accepted.action]
    owner_state["authorized"] = True
    with pytest.raises(RuntimeError, match="must be reset"):
        runtime.step(observation={"ownship.velocity": [1.0, 2.0, 3.0]}, clock_s=0.2)
    runtime.reset(context={})

    with pytest.raises(ValueError, match="policy.action_mask_closed"):
        runtime.step(
            observation={"ownship.velocity": [1.0, 2.0, 3.0]}, clock_s=0.2,
            context={"action_mask_open": False, "action_expires_at_s": 1.0},
        )
    assert projected == [accepted.action]

    runtime.reset(context={})
    with pytest.raises(ValueError, match="policy.action_expired"):
        runtime.step(
            observation={"ownship.velocity": [1.0, 2.0, 3.0]},
            clock_s=2.0,
            observation_version="air_observation@1.1",
            context={"action_mask_open": True, "action_expires_at_s": 1.0},
            force_decide=True,
        )
    assert projected == [accepted.action]
    runtime.close()


def test_policy_descriptor_snapshots_opaque_metadata() -> None:
    metadata = {"algorithm": ["custom", {"family": "user-defined"}]}
    policy = replace(_policy(), metadata=metadata)
    admission = _admit(policy)

    metadata["algorithm"].append("mutated")
    assert policy.metadata["algorithm"] == ("custom", {"family": "user-defined"})
    assert validate_policy_admission(policy, admission) == _binding()


def test_agent_binding_snapshots_mutable_grant_inputs() -> None:
    sources = {"agent_observation"}
    actions = {"PilotActionAssignment"}
    scopes = {"platform_control"}
    binding = AgentBinding("autopilot", sources, actions, scopes)
    policy = _policy()
    admission = _admit(policy, binding)

    scopes.clear()
    scopes.add("mission_command")
    actions.clear()

    assert binding.allowed_authority_scopes == frozenset({"platform_control"})
    assert binding.allowed_action_interfaces == frozenset({"PilotActionAssignment"})
    assert validate_policy_admission(policy, admission, binding=binding) == binding


def test_field_and_observation_contract_snapshot_mutable_sequences() -> None:
    shape = [3]
    required = [FieldSpec("velocity", "Vector3", shape)]
    policy = PolicyDescriptor(
        "snapshot.policy",
        "1",
        ObservationContract("view", 1, 0, required=required),
        ActionContract("PilotActionAssignment", 1, 0, 4, "platform_control"),
        metadata={"labels": ["custom"]},
    )
    shape.append(9)
    required.clear()
    assert policy.observation.required[0].shape == (3,)
    assert policy.metadata["labels"] == ("custom",)


def _ordinary_owner_observation_contract(requires_owner_input=True):
    """Inert receipt/owner callback boundary test, no runtime/field authority."""
    field = FieldSpec("record_value", "float64", unit="kelvin", source_layer="world_truth")
    policy = PolicyDescriptor(
        "ordinary-owner-record", "1",
        ObservationContract(
            "ordinary-owner-record-view", 1, 0,
            required=(field,), requires_owner_input=requires_owner_input,
        ),
        ActionContract("ordinary-record-output", 1, 0, 0, "record"),
    )
    grant = AgentBinding(
        "record-reader", frozenset({"world_truth"}),
        frozenset({"ordinary-record-output"}), frozenset({"record"}),
    )

    class View:
        view_id = policy.observation.view_ref
        schema_version = "1.0"

    return policy, grant, dict(
        field_catalogue={field.name: field}, observation_version=(1, 0),
        observation_view=View(), observation_view_admitter=lambda view: view,
        action_versions={policy.action.interface_ref: (1, 0)},
        action_dimensions={policy.action.interface_ref: 0},
    )


def test_selected_owner_input_requirement_retained_by_receipt_and_detached_evidence():
    policy, grant, kwargs = _ordinary_owner_observation_contract()
    missing = admit_policy(policy, grant, **kwargs)
    assert not missing.admitted
    assert "policy.observation_owner_input_missing" in missing.diagnostics
    selected = object()

    def owner_project(value):
        if value is not selected:
            raise ValueError("wrong source")
        return policy_contract.OwnerObservationProjection(
            {"record_value": 285.15}, {"revision": 0}, lambda: None,
        )

    admitted = admit_policy(
        policy, grant, **kwargs, observation_input_admitter=owner_project,
    )
    assert admitted.admitted
    assert admitted.as_dict()["observation_owner_input_required"] is True
    assert project_policy_observation(
        policy, admitted, selected, optional_defaults={},
    ) == ((285.15,), ("world_truth:record_value",))
    with pytest.raises(ValueError, match="wrong source"):
        project_policy_observation(policy, admitted, {"record_value": 285.15}, optional_defaults={})
    with pytest.raises(ValueError, match="admission_not_owner_validated"):
        validate_policy_admission(
            policy, replace(admitted, _observation_input_admitter=lambda value: value),
        )
    with pytest.raises(ValueError, match="admission_not_owner_validated"):
        validate_policy_admission(policy, replace(admitted, observation_owner_input_required=False))
    with pytest.raises(ValueError, match="admission_not_owner_validated"):
        validate_policy_admission(policy, PolicyAdmission(**admitted.as_dict()))

    legacy, legacy_grant, legacy_kwargs = _ordinary_owner_observation_contract(False)
    unexpected = admit_policy(
        legacy, legacy_grant, **legacy_kwargs, observation_input_admitter=owner_project,
    )
    assert not unexpected.admitted
    assert "policy.observation_owner_input_unexpected" in unexpected.diagnostics
    legacy_admitted = admit_policy(legacy, legacy_grant, **legacy_kwargs)
    assert legacy_admitted.admitted
    assert "observation_owner_input_required" not in legacy_admitted.as_dict()
    assert project_policy_observation(
        legacy, legacy_admitted, {"record_value": 285.15}, optional_defaults={},
    ) == ((285.15,), ("world_truth:record_value",))


@pytest.mark.parametrize("phase", ["input-admitter", "input-freshness"])
def test_selected_owner_input_callbacks_observe_actual_scheduler_assignment_fence(phase):
    policy, grant, kwargs = _ordinary_owner_observation_contract()
    events = []
    agents = {}

    def fresh():
        events.append("fresh")
        if phase == "input-freshness":
            agents["agent"].reset(episode_seed=2)

    def admit_input(_):
        events.append("admit-input")
        if phase == "input-admitter":
            agents["agent"].reset(episode_seed=2)
        return policy_contract.OwnerObservationProjection(
            {"record_value": 285.15}, {"revision": 0}, fresh,
        )

    admitted = admit_policy(policy, grant, **kwargs, observation_input_admitter=admit_input)
    assert admitted.admitted
    model = _BoundModel(action=())
    binding = PolicyRuntimeBinding(
        policy, admitted, model, bounds=(), timing="window",
        observation_projector=lambda values, sources: events.append("project") or values,
    )
    agent = DecisionRuntimeAgent(
        DecisionRuntimeAgentSpec(
            "ordinary-record", policy.policy_id, "laboratory", grant.role_id,
            authority_scope=policy.action.authority_scope,
        ),
        binding,
    )
    agents["agent"] = agent
    agent.reset(episode_seed=1)
    with pytest.raises(RuntimeError, match="assignment_changed"):
        agent.step(observation=object(), clock_s=0.0)
    assert events == (
        ["admit-input"] if phase == "input-admitter" else ["admit-input", "fresh"]
    )
    assert model.observations == []
