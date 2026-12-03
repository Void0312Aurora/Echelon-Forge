"""Neutral registry for decision-model factories of every supported kind.

This module owns model-factory registration only. It deliberately does not own
the compiled ``AgentRole`` contract, scenario loading, world stepping, or RL
adapters. Those surfaces remain consumers of this registry. Keeping the
registry in ``python.tasking_contracts`` preserves the maintained dependency
direction::

    gym_envs -> python.tasking_contracts <- python.rl

The registry uses a structural lifecycle protocol rather
than inventing a second observation or action DTO. Domain adapters pass the
existing observation/intent/action packets through ``observation`` and the
factory's returned value. A later slice may add typed helpers only when two
named domain consumers require the same shape.
"""

from __future__ import annotations

from dataclasses import dataclass
from types import MappingProxyType
from typing import Any, Callable, Mapping, Protocol, runtime_checkable

from ..policy import (
    AgentBinding, PolicyAdmission, PolicyDescriptor, PolicyRuntimeBinding, admit_policy,
)

# Compatibility vocabulary for legacy selection/report formats, never rights.
DECISION_MODEL_KINDS: frozenset[str] = frozenset(
    {"scripted", "learned", "human", "hybrid"}
)
DECISION_MODEL_STATUSES: frozenset[str] = frozenset(
    {"maintained", "adapter", "demo", "diagnostics"}
)
LEGACY_DECISION_MODEL_SCHEMA_VERSION = "echelon_forge.legacy_decision_model.v1"


def normalize_legacy_model_kind(value: str) -> str:
    """Validate the closed legacy discriminator without interpreting categories."""
    kind = str(value).strip().lower()
    if kind not in DECISION_MODEL_KINDS:
        raise ValueError(f"unknown decision model kind: {value!r}")
    return kind


@dataclass(frozen=True)
class LegacyDecisionModelAdapter:
    """Versioned legacy selection data lowered to ordinary Policy admission.

    This adapter invokes no factory and dispatches no decisions. Consumers
    admit with owner evidence, then use the existing registry construction,
    PolicyRuntimeBinding and DecisionModel reset/decide/close path. The legacy
    kind constrains selection only; neither it nor open categories grant rights.
    """

    model_id: str
    domain: str
    role_id: str
    model_kind: str
    schema_version: str = LEGACY_DECISION_MODEL_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.schema_version != LEGACY_DECISION_MODEL_SCHEMA_VERSION:
            raise ValueError("unsupported legacy decision model schema version")
        for name in ("model_id", "domain", "role_id"):
            value = getattr(self, name)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"legacy decision model {name} must be non-empty")
            object.__setattr__(self, name, value.strip().lower() if name == "domain" else value.strip())
        object.__setattr__(self, "model_kind", normalize_legacy_model_kind(self.model_kind))

    @classmethod
    def from_dict(cls, document: Mapping[str, Any]) -> LegacyDecisionModelAdapter:
        if set(document) != {"schema_version", "model_id", "domain", "role_id", "model_kind"}:
            raise ValueError("legacy decision model format fields invalid")
        return cls(**document)

    def as_dict(self) -> dict[str, str]:
        return {
            "schema_version": self.schema_version,
            "model_id": self.model_id,
            "domain": self.domain,
            "role_id": self.role_id,
            "model_kind": self.model_kind,
        }

    def select_registration(
        self,
        registry: DecisionModelRegistry,
        *,
        statuses: frozenset[str] | None = None,
    ) -> DecisionModelRegistration:
        """Interpret v1 selection constraints, without granting action rights."""
        registration = registry.get(self.model_id)
        allowed_statuses = DECISION_MODEL_STATUSES if statuses is None else frozenset(statuses)
        unknown_statuses = allowed_statuses - DECISION_MODEL_STATUSES
        if unknown_statuses:
            raise ValueError(f"unknown decision model statuses: {sorted(unknown_statuses)!r}")
        mismatch = None
        if registration.domain != self.domain:
            mismatch = f"belongs to domain {registration.domain!r}, not {self.domain!r}"
        elif self.role_id not in registration.role_ids:
            mismatch = f"does not declare role {self.role_id!r}"
        elif registration.model_kind != self.model_kind:
            mismatch = f"has kind {registration.model_kind!r}, not {self.model_kind!r}"
        elif registration.status not in allowed_statuses:
            mismatch = (
                f"has status {registration.status!r}, not admitted by {sorted(allowed_statuses)!r}"
            )
        if mismatch is not None:
            raise ValueError(
                f"policy.legacy_registration_mismatch: decision model {self.model_id!r} {mismatch}"
            )
        return registration

    def validate_runtime_model(self, model: DecisionModel, *, authority_scope: str) -> None:
        """Use owner admission for Policy bindings; interpret raw models as v1.

        Raw legacy models retain their selection-tag agreement check. They do
        not acquire a Policy receipt or command rights from this conversion.
        Policy bindings use the issuing owner receipt, independent of model
        tags or legacy metadata. Selection is checked when importing a format
        through ``admit_policy``, never as a second runtime admission gate.
        """
        if isinstance(model, PolicyRuntimeBinding):
            model.validate_agent_binding(role_id=self.role_id, authority_scope=authority_scope)
            return
        declared_kind = getattr(model, "model_kind", None)
        if declared_kind is None:
            declared_kind = getattr(model, "_decision_model_kind", None)
        if declared_kind is None:
            raise ValueError(
                f"decision model {self.model_id!r} must declare model_kind "
                "before direct runtime construction"
            )
        normalized_kind = normalize_legacy_model_kind(declared_kind)
        if normalized_kind != self.model_kind:
            raise ValueError(
                f"decision model kind mismatch for {self.model_id!r}: "
                f"spec={self.model_kind!r}, model={normalized_kind!r}"
            )

    def admit_policy(
        self,
        registry: DecisionModelRegistry,
        policy: PolicyDescriptor,
        binding: AgentBinding,
        *,
        statuses: frozenset[str] | None = None,
        **owner_evidence: Any,
    ) -> PolicyAdmission:
        """Require legacy selection agreement, then negotiate owner contracts.

        ``owner_evidence`` is exactly the catalogue/version/checkpoint evidence
        accepted by ``admit_policy``. No authority is inferred from model_kind.
        A mismatch fails before construction; incompatible contracts return the
        usual rejected PolicyAdmission and must never be bound or loaded.
        """
        self.select_registration(registry, statuses=statuses)
        if binding.role_id != self.role_id:
            raise ValueError("policy.legacy_registration_mismatch")
        if policy.legacy_model_kind != self.model_kind:
            raise ValueError("policy.legacy_model_kind_mismatch")
        return admit_policy(policy, binding, **owner_evidence)


@runtime_checkable
class DecisionModel(Protocol):
    """Minimal lifecycle required from a registered decision model.

    ``context`` and ``observation`` intentionally remain opaque at this layer.
    The common runtime must not duplicate domain observation or action DTOs;
    domain adapters own those payloads and the registry only controls model
    selection and lifecycle entry points.
    """

    def reset(self, *, context: Any) -> None: ...

    def decide(self, *, observation: Any, context: Any, dt: float) -> Any: ...

    def close(self) -> None: ...


DecisionModelFactory = Callable[..., DecisionModel]


@dataclass(frozen=True)
class DecisionModelRegistration:
    """Immutable declaration for one decision model factory."""

    model_id: str
    domain: str
    role_ids: tuple[str, ...]
    factory: DecisionModelFactory
    model_kind: str
    status: str = "maintained"
    note: str = ""

    def __post_init__(self) -> None:
        model_id = str(self.model_id).strip()
        domain = str(self.domain).strip().lower()
        roles = tuple(str(role).strip() for role in self.role_ids)
        if not model_id:
            raise ValueError("decision model_id must be non-empty")
        if not domain:
            raise ValueError("decision model domain must be non-empty")
        if not roles or any(not role for role in roles):
            raise ValueError("decision model role_ids must contain non-empty role ids")
        if len(set(roles)) != len(roles):
            raise ValueError("decision model role_ids must be unique")
        if not callable(self.factory):
            raise TypeError("decision model factory must be callable")
        model_kind = normalize_legacy_model_kind(self.model_kind)
        status = str(self.status).strip().lower()
        if status not in DECISION_MODEL_STATUSES:
            raise ValueError(f"unknown decision model status: {self.status!r}")
        object.__setattr__(self, "model_id", model_id)
        object.__setattr__(self, "domain", domain)
        object.__setattr__(self, "role_ids", roles)
        object.__setattr__(self, "model_kind", model_kind)
        object.__setattr__(self, "status", status)
        object.__setattr__(self, "note", str(self.note))


class DecisionModelRegistry:
    """Deterministic registry for decision model declarations.

    The registry is intentionally explicit and small: duplicate ids fail
    closed, resolution order is registration order, and model construction is
    the only operation that invokes a factory. It does not import or discover
    Python modules implicitly.
    """

    def __init__(self, registrations: tuple[DecisionModelRegistration, ...] = ()) -> None:
        self._registrations: dict[str, DecisionModelRegistration] = {}
        for registration in registrations:
            self.register(registration)

    def register(self, registration: DecisionModelRegistration) -> None:
        if not isinstance(registration, DecisionModelRegistration):
            raise TypeError("registry entries must be DecisionModelRegistration")
        if registration.model_id in self._registrations:
            raise ValueError(f"decision model already registered: {registration.model_id}")
        self._registrations[registration.model_id] = registration

    def get(self, model_id: str) -> DecisionModelRegistration:
        key = str(model_id).strip()
        try:
            return self._registrations[key]
        except KeyError as exc:
            raise KeyError(f"unknown decision model: {key}") from exc

    def resolve(
        self,
        *,
        domain: str,
        role_id: str | None = None,
        model_kind: str | None = None,
        statuses: frozenset[str] | None = None,
    ) -> tuple[DecisionModelRegistration, ...]:
        domain_key = str(domain).strip().lower()
        role_key = None if role_id is None else str(role_id).strip()
        kind_key = None if model_kind is None else normalize_legacy_model_kind(model_kind)
        allowed_statuses = DECISION_MODEL_STATUSES if statuses is None else frozenset(statuses)
        unknown_statuses = allowed_statuses - DECISION_MODEL_STATUSES
        if unknown_statuses:
            raise ValueError(f"unknown decision model statuses: {sorted(unknown_statuses)!r}")
        return tuple(
            registration
            for registration in self._registrations.values()
            if registration.domain == domain_key
            and (role_key is None or role_key in registration.role_ids)
            and (kind_key is None or registration.model_kind == kind_key)
            and registration.status in allowed_statuses
        )

    def create(self, model_id: str, **factory_kwargs: Any) -> DecisionModel:
        registration = self.get(model_id)
        model = registration.factory(**factory_kwargs)
        if not isinstance(model, DecisionModel):
            raise TypeError(
                f"decision model factory {registration.model_id!r} returned an object "
                "without reset/decide/close lifecycle methods"
            )
        # The registry declaration is the single source of truth for models
        # created through it. Runtime agents can reject an explicitly tagged
        # model that is paired with an incompatible spec.
        for attribute in ("model_kind", "_decision_model_kind"):
            try:
                setattr(model, attribute, registration.model_kind)
                break
            except Exception:
                continue
        return model

    def create_for(
        self,
        *,
        domain: str,
        role_id: str,
        model_id: str | None = None,
        model_kind: str | None = None,
        statuses: frozenset[str] | None = None,
        **factory_kwargs: Any,
    ) -> DecisionModel:
        """Select through the v1 adapter, then construct the existing model.

        A scenario may provide ``model_id`` for deterministic selection.  The
        registry still validates that the selected declaration belongs to the
        requested domain, role, and allowed status set.  Without an explicit
        id exactly one registration must match; ambiguity fails closed rather
        than silently choosing registration order.
        """

        if model_id is not None and str(model_id).strip():
            registration = self.get(model_id)
        else:
            matches = self.resolve(
                domain=domain, role_id=role_id, model_kind=model_kind, statuses=statuses
            )
            if not matches:
                raise LookupError(
                    f"no decision model registered for domain={str(domain).strip().lower()!r}, "
                    f"role={str(role_id).strip()!r}"
                )
            if len(matches) != 1:
                raise ValueError(
                    f"ambiguous decision models for domain={str(domain).strip().lower()!r}, "
                    f"role={str(role_id).strip()!r}: {[entry.model_id for entry in matches]!r}"
                )
            registration = matches[0]
        adapter = LegacyDecisionModelAdapter(
            registration.model_id, str(domain), str(role_id),
            registration.model_kind if model_kind is None else model_kind,
        )
        selected = adapter.select_registration(self, statuses=statuses)
        return self.create(selected.model_id, **factory_kwargs)

    def snapshot(self) -> tuple[DecisionModelRegistration, ...]:
        """Return registrations in deterministic insertion order."""

        return tuple(self._registrations.values())

    def as_mapping(self) -> Mapping[str, DecisionModelRegistration]:
        """Return an immutable view for diagnostics and scenario compilation."""

        return MappingProxyType(self._registrations)


__all__ = [
    "DECISION_MODEL_KINDS",
    "DECISION_MODEL_STATUSES",
    "LEGACY_DECISION_MODEL_SCHEMA_VERSION",
    "LegacyDecisionModelAdapter",
    "normalize_legacy_model_kind",
    "DecisionModel",
    "DecisionModelFactory",
    "DecisionModelRegistration",
    "DecisionModelRegistry",
]
