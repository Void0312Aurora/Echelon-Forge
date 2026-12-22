"""Actual ordinary-room owner-to-Policy observation handoff qualification.

The admitted consumer records one scalar and returns no executable output.
"""

from __future__ import annotations

from dataclasses import replace

import pytest

from python.runtime_bootstrap import ensure_repo_imports

ensure_repo_imports()

import ef_py  # noqa: E402

from python.simulation.room_temperature_observation import (  # noqa: E402
    ROOM_TEMPERATURE_OBSERVATION,
    ROOM_TEMPERATURE_RECORD_OUTPUT,
    RoomTemperatureObservationOwner,
)
from python.tasking_contracts.policy import (  # noqa: E402
    AgentBinding,
    PolicyDescriptor,
    PolicyRuntimeBinding,
    admit_policy,
    project_policy_observation,
)
from tests.runtime.bindings.test_reference_physics_facade_bindings import (  # noqa: E402
    PLAN_PATH,
    _ordinary_room_descriptor,
    _ordinary_room_setup,
)


class _Recorder:
    def __init__(self):
        self.records = []

    def reset(self, *, context):
        pass

    def decide(self, *, observation, context, dt):
        self.records.append((observation, context))
        return ()

    def close(self):
        pass


def _worlds(count=1):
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
    runtime = ef_py.RuntimeFacade(count, PLAN_PATH.read_text(encoding="utf-8"))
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


def _policy():
    return PolicyDescriptor(
        "room-temperature-record", "1", ROOM_TEMPERATURE_OBSERVATION,
        ROOM_TEMPERATURE_RECORD_OUTPUT,
    )


def _grant(*layers):
    return AgentBinding(
        "room-record-reader", frozenset(layers),
        frozenset({ROOM_TEMPERATURE_RECORD_OUTPUT.interface_ref}),
        frozenset({ROOM_TEMPERATURE_RECORD_OUTPUT.authority_scope}),
    )


def _binding(owner, **kwargs):
    policy = _policy()
    admitted = owner.admit(policy, _grant("world_truth"))
    assert admitted.admitted, admitted.diagnostics
    recorder = _Recorder()
    binding = PolicyRuntimeBinding(
        policy, admitted, recorder, bounds=(), timing="window", **kwargs,
    )
    return binding, recorder


def test_selected_room_readout_enters_existing_admitted_policy_observation():
    runtime, _, (ref,) = _worlds()
    initial = runtime.read_room_temperature(ref, "celsius")
    selected = runtime.runtime_entity_ref(initial)
    owner = RoomTemperatureObservationOwner(runtime, selected)
    binding, recorder = _binding(owner)
    binding.reset(context=None)
    # Owner view does not consume Celsius's rounded/converted scalar. It
    # projects the actual underlying published Kelvin fact and exact source.
    assert binding.decide(
        observation=initial, context={"observation_owner_source": {"forged": True}}, dt=0.0
    ) == ()
    value, context = recorder.records[-1]
    assert value == (initial.source_temperature_kelvin,)
    assert value[0] == pytest.approx(285.15)
    assert context["observation_provenance"] == ("world_truth:temperature_kelvin",)
    assert context["policy_observation_view_ref"] == ROOM_TEMPERATURE_OBSERVATION.view_ref
    facts = context["observation_owner_source"]
    assert facts["entity"] == selected
    assert facts["binding_id"] == initial.binding_id
    assert facts["identity_digest"] == initial.identity_digest
    assert facts["graph_identity_digest"] == initial.graph_identity_digest
    assert facts["publication_index"] == 0
    assert facts["source_publication_interval_seconds"] is None
    assert "forged" not in facts
    with pytest.raises(TypeError):
        facts["publication_index"] = 8

    # New publication of the same selected room is eligible; old publication
    # remains historical and may not be silently refreshed by the adapter.
    runtime.step_batch()
    fresh = runtime.read_room_temperature(ref)
    assert runtime.runtime_entity_ref(fresh) == selected
    assert binding.decide(observation=fresh, context={}, dt=0.25) == ()
    assert recorder.records[-1][1]["observation_owner_source"]["publication_index"] == 1
    assert recorder.records[-1][1]["observation_owner_source"][
        "source_publication_interval_seconds"
    ] == 0.25
    with pytest.raises(ValueError, match="publication_not_current"):
        binding.decide(observation=initial, context={}, dt=0.25)
    assert len(recorder.records) == 2


def test_selected_room_view_rejects_unissued_wrong_and_recreated_inputs():
    runtime, setup, (ref, other_ref) = _worlds(2)
    initial = runtime.read_room_temperature(ref)
    selected = runtime.runtime_entity_ref(initial)
    owner = RoomTemperatureObservationOwner(runtime, selected)
    binding, recorder = _binding(owner)
    foreign, _, (foreign_ref,) = _worlds()
    for invalid in (
        initial.value, {"temperature_kelvin": initial.value},
        {"entity": selected, "publication_index": 0, "temperature_kelvin": initial.value},
    ):
        with pytest.raises(TypeError, match="requires_native_readout"):
            binding.decide(observation=invalid, context={}, dt=0.0)
    with pytest.raises(ValueError, match="selected_room_mismatch"):
        binding.decide(
            observation=runtime.read_room_temperature(other_ref), context={}, dt=0.0,
        )
    with pytest.raises(ValueError, match="publication_not_current"):
        binding.decide(
            observation=foreign.read_room_temperature(foreign_ref), context={}, dt=0.0,
        )
    with pytest.raises(ValueError, match="selected_room_not_current"):
        RoomTemperatureObservationOwner(foreign, selected)

    recreated, _ = runtime.apply_world_setup(setup).typed_platform_spawn_results
    new_ref = ef_py.WorldEntityRef()
    new_ref.world_index = recreated.world_index
    new_ref.entity_id = recreated.entity_id
    new = runtime.read_room_temperature(new_ref)
    assert new.value == initial.value
    with pytest.raises(ValueError, match="selected_room_mismatch"):
        binding.decide(observation=new, context={}, dt=0.0)
    with pytest.raises(ValueError, match="selected_room_not_current"):
        owner.admit(_policy(), _grant("world_truth"))
    assert recorder.records == []


def test_selected_room_visibility_contract_and_receipt_cannot_fallback_to_mapping():
    runtime, _, (ref,) = _worlds()
    readout = runtime.read_room_temperature(ref)
    owner = RoomTemperatureObservationOwner(runtime, runtime.runtime_entity_ref(readout))
    policy = _policy()
    denied = owner.admit(policy, _grant("agent_observation"))
    assert not denied.admitted
    assert any("policy.field_source_unauthorized" in value for value in denied.diagnostics)
    denied_mapping = admit_policy(
        policy, _grant("world_truth"),
        field_catalogue={field.name: field for field in policy.observation.required},
        observation_version=(1, 0),
        action_versions={policy.action.interface_ref: (1, 0)},
        action_dimensions={policy.action.interface_ref: 0},
    )
    assert not denied_mapping.admitted
    assert "policy.observation_owner_input_missing" in denied_mapping.diagnostics
    with pytest.raises(ValueError, match="unsupported_policy_contract"):
        owner.admit(
            replace(policy, observation=replace(policy.observation, requires_owner_input=False)),
            _grant("world_truth"),
        )
    accepted = owner.admit(policy, _grant("world_truth"))
    assert accepted.as_dict()["observation_owner_input_required"] is True
    assert project_policy_observation(
        policy, accepted, readout, optional_defaults={}
    )[0] == (readout.source_temperature_kelvin,)
    with pytest.raises(ValueError, match="admission_not_owner_validated"):
        project_policy_observation(
            policy, replace(accepted, _observation_input_admitter=lambda raw: raw),
            readout, optional_defaults={},
        )
    with pytest.raises(TypeError, match="requires_native_readout"):
        project_policy_observation(
            policy, accepted, {"temperature_kelvin": readout.value}, optional_defaults={},
        )


@pytest.mark.parametrize("phase", ["observation_projector", "model_callback"])
def test_selected_room_source_change_stops_later_policy_callback(phase):
    runtime, _, (ref,) = _worlds()
    readout = runtime.read_room_temperature(ref)
    owner = RoomTemperatureObservationOwner(runtime, runtime.runtime_entity_ref(readout))
    later_calls = []

    def project(values, sources):
        if phase == "observation_projector":
            runtime.step_batch()
        return values

    def output_values(output):
        later_calls.append("output-validation")
        return output

    binding, recorder = _binding(owner, observation_projector=project, action_values=output_values)

    if phase == "model_callback":
        original = recorder.decide

        def change_source(**kwargs):
            output = original(**kwargs)
            runtime.step_batch()
            return output

        recorder.decide = change_source
    with pytest.raises(ValueError, match="publication_not_current"):
        binding.decide(observation=readout, context={}, dt=0.0)
    # An already entered callback is not rolled back, but no later callback
    # sees an outdated owner input, and stale output is never issued.
    assert len(recorder.records) == int(phase == "model_callback")
    assert later_calls == []
