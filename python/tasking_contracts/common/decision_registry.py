"""Algorithm-agnostic registry for Policy implementations.

The registry resolves stable Policy identity against owner-maintained domain,
role, and registration-status constraints. It does not classify algorithms or
interpret implementation metadata. Factories remain behind this boundary;
Agent runtimes consume only the structural Policy protocol.

The historical DecisionModel v1 adapter below is temporary
read-compatibility shims. They do not participate in target selection or
runtime dispatch.
"""

from __future__ import annotations

from dataclasses import dataclass
from types import MappingProxyType
from typing import Any, Callable, Mapping

from python.composition.declarations import _insert_unique, _lookup
from ..policy import (
    AgentBinding,
    Policy,
    PolicyAdmission,
    PolicyDescriptor,
    PolicyRuntimeBinding,
    admit_policy,
)

POLICY_REGISTRATION_STATUSES: frozenset[str] = frozenset(
    {"maintained", "adapter", "demo", "diagnostics"}
)
# Historical import alias; status is lifecycle metadata, not an algorithm kind.
DECISION_MODEL_STATUSES = POLICY_REGISTRATION_STATUSES
LEGACY_DECISION_MODEL_SCHEMA_VERSION = "echelon_forge.legacy_decision_model.v1"


@dataclass(frozen=True)
class LegacyPolicyAdapter:
    """Read-only compatibility adapter for serialized v1 model references.

    The old kind value is retained as opaque legacy metadata only. It is never
    validated against a closed vocabulary and never used for selection,
    dispatch, admission, or authorization.
    """

    model_id: str
    domain: str
    role_id: str
    model_kind: str | None = None
    schema_version: str = LEGACY_DECISION_MODEL_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.schema_version != LEGACY_DECISION_MODEL_SCHEMA_VERSION:
            raise ValueError("unsupported legacy decision model schema version")
        for name in ("model_id", "domain", "role_id"):
            value = getattr(self, name)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"legacy decision model {name} must be non-empty")
            object.__setattr__(self, name, value.strip().lower() if name == "domain" else value.strip())
        if self.model_kind is not None:
            object.__setattr__(self, "model_kind", str(self.model_kind).strip())

    @classmethod
    def from_dict(cls, document: Mapping[str, Any]) -> LegacyPolicyAdapter:
        required = {"schema_version", "model_id", "domain", "role_id"}
        allowed = required | {"model_kind"}
        if not required.issubset(document) or not set(document).issubset(allowed):
            raise ValueError("legacy decision model format fields invalid")
        return cls(**document)

    def as_dict(self) -> dict[str, str]:
        result = {
            "schema_version": self.schema_version,
            "model_id": self.model_id,
            "domain": self.domain,
            "role_id": self.role_id,
        }
        if self.model_kind is not None:
            result["model_kind"] = self.model_kind
        return result

    def select_registration(
        self,
        registry: PolicyRegistry,
        *,
        statuses: frozenset[str] | None = None,
    ) -> PolicyRegistration:
        """Validate v1 identity/owner constraints; ignore the legacy kind tag."""
        registration = registry.get(self.model_id)
        allowed_statuses = POLICY_REGISTRATION_STATUSES if statuses is None else frozenset(statuses)
        unknown_statuses = allowed_statuses - POLICY_REGISTRATION_STATUSES
        if unknown_statuses:
            raise ValueError(f"unknown Policy registration statuses: {sorted(unknown_statuses)!r}")
        mismatch = None
        if registration.domain != self.domain:
            mismatch = f"belongs to domain {registration.domain!r}, not {self.domain!r}"
        elif self.role_id not in registration.role_ids:
            mismatch = f"does not declare role {self.role_id!r}"
        elif registration.status not in allowed_statuses:
            mismatch = (
                f"has status {registration.status!r}, not admitted by {sorted(allowed_statuses)!r}"
            )
        if mismatch is not None:
            raise ValueError(
                f"policy.legacy_registration_mismatch: Policy {self.model_id!r} {mismatch}"
            )
        return registration

    def validate_runtime_model(self, model: Policy, *, authority_scope: str) -> None:
        """Validate owner binding only; implementation labels are irrelevant."""
        if isinstance(model, PolicyRuntimeBinding):
            model.validate_agent_binding(role_id=self.role_id, authority_scope=authority_scope)

    def admit_policy(
        self,
        registry: PolicyRegistry,
        policy: PolicyDescriptor,
        binding: AgentBinding,
        *,
        statuses: frozenset[str] | None = None,
        **owner_evidence: Any,
    ) -> PolicyAdmission:
        self.select_registration(registry, statuses=statuses)
        if binding.role_id != self.role_id:
            raise ValueError("policy.legacy_registration_mismatch")
        return admit_policy(policy, binding, **owner_evidence)


PolicyFactory = Callable[..., Policy]
@dataclass(frozen=True)
class PolicyRegistration:
    """Owner-maintained registration for one Policy implementation factory."""

    policy_id: str
    domain: str
    role_ids: tuple[str, ...]
    factory: PolicyFactory
    policy_version: str = "1"
    status: str = "maintained"
    note: str = ""

    def __post_init__(self) -> None:
        policy_id = str(self.policy_id).strip()
        domain = str(self.domain).strip().lower()
        roles = tuple(str(role).strip() for role in self.role_ids)
        version = str(self.policy_version).strip()
        if not policy_id:
            raise ValueError("Policy id must be non-empty")
        if not domain:
            raise ValueError("Policy domain must be non-empty")
        if not version:
            raise ValueError("Policy version must be non-empty")
        if not roles or any(not role for role in roles):
            raise ValueError("Policy role_ids must contain non-empty role ids")
        if len(set(roles)) != len(roles):
            raise ValueError("Policy role_ids must be unique")
        if not callable(self.factory):
            raise TypeError("Policy factory must be callable")
        status = str(self.status).strip().lower()
        if status not in POLICY_REGISTRATION_STATUSES:
            raise ValueError(f"unknown Policy registration status: {self.status!r}")
        object.__setattr__(self, "policy_id", policy_id)
        object.__setattr__(self, "domain", domain)
        object.__setattr__(self, "role_ids", roles)
        object.__setattr__(self, "policy_version", version)
        object.__setattr__(self, "status", status)
        object.__setattr__(self, "note", str(self.note))


class PolicyRegistry:
    """Deterministic, algorithm-neutral registry of Policy factories."""

    def __init__(self, registrations: tuple[PolicyRegistration, ...] = ()) -> None:
        self._registrations: dict[str, PolicyRegistration] = {}
        for registration in registrations:
            self.register(registration)

    def register(self, registration: PolicyRegistration) -> None:
        if not isinstance(registration, PolicyRegistration):
            raise TypeError("registry entries must be PolicyRegistration")
        if not _insert_unique(self._registrations, registration.policy_id, registration):
            raise ValueError(f"Policy already registered: {registration.policy_id}")

    def get(self, policy_id: str) -> PolicyRegistration:
        key = str(policy_id).strip()
        try:
            return _lookup(self._registrations, key)
        except KeyError as exc:
            raise KeyError(f"unknown Policy: {key}") from exc

    def resolve(
        self,
        *,
        domain: str,
        role_id: str | None = None,
        policy_version: str | None = None,
        statuses: frozenset[str] | None = None,
    ) -> tuple[PolicyRegistration, ...]:
        domain_key = str(domain).strip().lower()
        role_key = None if role_id is None else str(role_id).strip()
        version_key = None if policy_version is None else str(policy_version).strip()
        allowed_statuses = POLICY_REGISTRATION_STATUSES if statuses is None else frozenset(statuses)
        unknown_statuses = allowed_statuses - POLICY_REGISTRATION_STATUSES
        if unknown_statuses:
            raise ValueError(f"unknown Policy registration statuses: {sorted(unknown_statuses)!r}")
        return tuple(
            registration
            for registration in self._registrations.values()
            if registration.domain == domain_key
            and (role_key is None or role_key in registration.role_ids)
            and (version_key is None or registration.policy_version == version_key)
            and registration.status in allowed_statuses
        )

    def create(self, policy_id: str, **factory_kwargs: Any) -> Policy:
        registration = self.get(policy_id)
        policy = registration.factory(**factory_kwargs)
        if not isinstance(policy, Policy):
            raise TypeError(
                f"Policy factory {registration.policy_id!r} returned an object "
                "without reset/decide/close lifecycle methods"
            )
        return policy

    def create_for(
        self,
        *,
        domain: str,
        role_id: str,
        policy_id: str | None = None,
        policy_version: str | None = None,
        statuses: frozenset[str] | None = None,
        **factory_kwargs: Any,
    ) -> Policy:
        """Resolve by Policy identity and owner constraints, then construct."""
        if policy_id is not None and str(policy_id).strip():
            registration = self.get(policy_id)
            if registration.domain != str(domain).strip().lower():
                raise ValueError(
                    f"Policy {registration.policy_id!r} belongs to domain "
                    f"{registration.domain!r}, not {str(domain).strip().lower()!r}"
                )
            if str(role_id).strip() not in registration.role_ids:
                raise ValueError(f"Policy {registration.policy_id!r} does not declare role {role_id!r}")
            if policy_version is not None and registration.policy_version != str(policy_version).strip():
                raise ValueError(f"Policy {registration.policy_id!r} version mismatch")
            allowed_statuses = POLICY_REGISTRATION_STATUSES if statuses is None else frozenset(statuses)
            unknown_statuses = allowed_statuses - POLICY_REGISTRATION_STATUSES
            if unknown_statuses:
                raise ValueError(
                    f"unknown Policy registration statuses: {sorted(unknown_statuses)!r}"
                )
            if registration.status not in allowed_statuses:
                raise ValueError(f"Policy {registration.policy_id!r} status is not admitted")
        else:
            matches = self.resolve(
                domain=domain, role_id=role_id, policy_version=policy_version, statuses=statuses
            )
            if not matches:
                raise LookupError(
                    f"no Policy registered for domain={str(domain).strip().lower()!r}, "
                    f"role={str(role_id).strip()!r}"
                )
            if len(matches) != 1:
                raise ValueError(
                    f"ambiguous Policies for domain={str(domain).strip().lower()!r}, "
                    f"role={str(role_id).strip()!r}: {[entry.policy_id for entry in matches]!r}"
                )
            registration = matches[0]
        return self.create(registration.policy_id, **factory_kwargs)

    def snapshot(self) -> tuple[PolicyRegistration, ...]:
        return tuple(self._registrations.values())

    def as_mapping(self) -> Mapping[str, PolicyRegistration]:
        return MappingProxyType(self._registrations)


# Temporary v1 wire-format reader alias. The parsed value is opaque metadata.
LegacyDecisionModelAdapter = LegacyPolicyAdapter

__all__ = [
    "POLICY_REGISTRATION_STATUSES",
    "DECISION_MODEL_STATUSES",
    "LEGACY_DECISION_MODEL_SCHEMA_VERSION",
    "LegacyPolicyAdapter",
    "LegacyDecisionModelAdapter",
    "Policy",
    "PolicyFactory",
    "PolicyRegistration",
    "PolicyRegistry",
]
