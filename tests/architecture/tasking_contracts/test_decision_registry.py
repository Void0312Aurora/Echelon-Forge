from __future__ import annotations

import pytest

from python.tasking_contracts.common.decision_registry import (
    Policy,
    PolicyRegistration,
    PolicyRegistry,
)
from python.tasking_contracts.common.scripted_capability import (
    parse_scripted_capability,
    resolve_scripted_model_id,
)


class _StubPolicy:
    def __init__(self, marker: str = "") -> None:
        self.marker = marker
        self.reset_context = None
        self.decisions: list[tuple[object, object, float]] = []
        self.closed = False

    def reset(self, *, context: object) -> None:
        self.reset_context = context

    def decide(self, *, observation: object, context: object, dt: float) -> object:
        self.decisions.append((observation, context, float(dt)))
        return {"marker": self.marker, "dt": float(dt)}

    def close(self) -> None:
        self.closed = True


def _registration(
    policy_id: str = "air.execution.v1",
    *,
    domain: str = "air",
    roles: tuple[str, ...] = ("autopilot_controller",),
    version: str = "1",
    status: str = "maintained",
) -> PolicyRegistration:
    return PolicyRegistration(
        policy_id=policy_id,
        domain=domain,
        role_ids=roles,
        factory=_StubPolicy,
        policy_version=version,
        status=status,
    )


def test_registry_resolves_by_identity_domain_role_and_preserves_order() -> None:
    registry = PolicyRegistry(
        (
            _registration(),
            _registration("air.c2.v1", roles=("flight_lead",)),
            _registration("naval.station.v1", domain="naval", roles=("naval_warfare_commander",)),
        )
    )
    assert [entry.policy_id for entry in registry.resolve(domain="air")] == [
        "air.execution.v1", "air.c2.v1"
    ]
    assert [entry.policy_id for entry in registry.resolve(domain="air", role_id="flight_lead")] == [
        "air.c2.v1"
    ]
    assert [entry.policy_id for entry in registry.snapshot()] == [
        "air.execution.v1", "air.c2.v1", "naval.station.v1"
    ]


def test_registry_creates_any_structural_policy_without_algorithm_tags() -> None:
    registry = PolicyRegistry((_registration(),))
    policy = registry.create("air.execution.v1", marker="baseline")
    assert isinstance(policy, Policy)
    assert not hasattr(policy, "model_kind")
    policy.reset(context={"entity_id": 7})
    assert policy.reset_context == {"entity_id": 7}
    assert policy.decide(observation={"heading": 90.0}, context=None, dt=0.05) == {
        "marker": "baseline", "dt": 0.05
    }
    policy.close()
    assert policy.closed is True


def test_registry_rejects_duplicate_ids_and_unknown_statuses() -> None:
    registry = PolicyRegistry((_registration(),))
    with pytest.raises(ValueError, match="already registered"):
        registry.register(_registration())
    with pytest.raises(ValueError, match="unknown Policy registration status"):
        _registration("air.bad", status="rl")
    with pytest.raises(ValueError, match="unknown Policy registration statuses"):
        registry.resolve(domain="air", statuses=frozenset({"rl"}))
    with pytest.raises(ValueError, match="unknown Policy registration statuses"):
        registry.create_for(
            domain="air",
            role_id="autopilot_controller",
            policy_id="air.execution.v1",
            statuses=frozenset({"maintained", "typo"}),
        )


def test_registration_requires_stable_identity_version_and_factory() -> None:
    with pytest.raises(ValueError, match="Policy id"):
        PolicyRegistration("", "air", ("pilot",), _StubPolicy)
    with pytest.raises(ValueError, match="Policy version"):
        PolicyRegistration("air.p", "air", ("pilot",), _StubPolicy, policy_version="")


def test_registry_rejects_a_factory_that_does_not_implement_the_lifecycle() -> None:
    registry = PolicyRegistry((PolicyRegistration("air.invalid", "air", ("pilot",), lambda: object()),))
    with pytest.raises(TypeError, match="without reset/decide/close"):
        registry.create("air.invalid")


def test_registry_create_for_resolves_one_role_and_validates_explicit_identity() -> None:
    registry = PolicyRegistry((_registration(),))
    inferred = registry.create_for(domain="air", role_id="autopilot_controller", marker="inferred")
    assert inferred.marker == "inferred"
    explicit = registry.create_for(
        domain="air", role_id="autopilot_controller", policy_id="air.execution.v1", marker="explicit"
    )
    assert explicit.marker == "explicit"
    with pytest.raises(ValueError, match="belongs to domain"):
        registry.create_for(domain="naval", role_id="autopilot_controller", policy_id="air.execution.v1")
    with pytest.raises(ValueError, match="does not declare role"):
        registry.create_for(domain="air", role_id="flight_lead", policy_id="air.execution.v1")


def test_registry_create_for_fails_closed_on_missing_or_ambiguous_identity() -> None:
    registry = PolicyRegistry((_registration(),))
    with pytest.raises(LookupError, match="no Policy registered"):
        registry.create_for(domain="naval", role_id="naval_warfare_commander")
    registry.register(_registration("air.execution.v2", version="2"))
    with pytest.raises(ValueError, match="ambiguous Policies"):
        registry.create_for(domain="air", role_id="autopilot_controller")
    assert registry.create_for(
        domain="air", role_id="autopilot_controller", policy_version="2"
    ).marker == ""


def test_capability_manifest_accepts_empty_deferred_claims_for_resolved_surface() -> None:
    manifest = parse_scripted_capability(
        {
            "scripted_capability": {
                "version": "scripted_capability.v1",
                "domain": "air",
                "label": "playable",
                "model_id": "air.execution.phase_scripted",
                "role_id": "autopilot_controller",
                "lifecycle": "reset_decide_close",
                "evidence_refs": ["test:acceptance"],
                "deferred_claims": [],
            }
        }
    )
    assert manifest.deferred_claims == ()
    assert (
        resolve_scripted_model_id(
            manifest,
            expected_domain="air",
            expected_role_id="autopilot_controller",
        )
        == "air.execution.phase_scripted"
    )
    with pytest.raises(ValueError, match="does not match"):
        resolve_scripted_model_id(
            manifest,
            expected_domain="naval",
            expected_role_id="autopilot_controller",
        )
