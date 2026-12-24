"""Algorithm-agnostic registry for Policy implementations.

The registry resolves stable Policy identity against owner-maintained domain,
role, and registration-status constraints. It does not classify algorithms or
interpret implementation metadata. Factories remain behind this boundary;
Agent runtimes consume only the structural Policy protocol.

The registry supports current Policy identities and owner metadata only.
Historical DecisionModel v1 wire readers are not part of this target.
"""

from __future__ import annotations

from dataclasses import dataclass
from types import MappingProxyType
from typing import Any, Callable, Mapping

from echelon_forge_sdk.composition.declarations import _insert_unique, _lookup
from ..policy import Policy

POLICY_REGISTRATION_STATUSES: frozenset[str] = frozenset(
    {"maintained", "adapter", "demo", "diagnostics"}
)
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


__all__ = [
    "POLICY_REGISTRATION_STATUSES",
    "Policy",
    "PolicyFactory",
    "PolicyRegistration",
    "PolicyRegistry",
]
