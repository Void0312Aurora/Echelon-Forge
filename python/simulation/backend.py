"""Backend selection boundary for simulation episodes.

This substrate never imports RL, Gym, NumPy, or native implementation
modules to select an RL provider. The RL owner supplies explicit registration
when its route is selected; facade and custom providers remain neutral.
"""

from __future__ import annotations

from dataclasses import dataclass
from importlib import import_module
from typing import Any, Callable, Mapping, Protocol, Sequence, runtime_checkable

from python.composition.declarations import _insert_unique

@runtime_checkable
class SimulationBatchBackend(Protocol):
    """Small batch-provider surface consumed by direct episode entry points."""

    def seed(self, seed: int) -> Any: ...

    def reset(self) -> Any: ...

    def step(self, actions: Any) -> Any: ...

    def close(self) -> Any: ...


@runtime_checkable
class SimulationCooperativeBatchBackend(SimulationBatchBackend, Protocol):
    """Public cooperative metadata surface shared by batch providers."""

    slots_per_world: int

    def cooperative_slot_metadata(self) -> Sequence[Mapping[str, Any]]: ...


@runtime_checkable
class SimulationExecutionRuntime(Protocol):
    """Single-world execution wrapper surface used by trajectory diagnostics."""

    def reset(self, *, seed: int | None = None, options: dict[str, Any] | None = None) -> Any: ...

    def step(self, action: Any) -> Any: ...

    def close(self) -> Any: ...


@runtime_checkable
class SimulationScenarioBackend(Protocol):
    """Native scenario-provider surface with explicit setup and snapshots."""

    def seed(self, seed: int) -> Any: ...

    def reset(self) -> Any: ...

    def snapshot(self) -> Any: ...

    def step(self, actions: Mapping[Any, Any]) -> Any: ...

    def close(self) -> Any: ...


class LeaderExecutionProvider(Protocol):
    """Provider operations explicitly supplied to leader environment assembly."""

    def create_single_execution_runtime(
        self, *, backend_id: str | None = None, **kwargs: Any
    ) -> SimulationExecutionRuntime: ...

    def resolve_execution_wrapper_spec(
        self, config: Mapping[str, Any]
    ) -> tuple[type | None, dict[str, Any] | None]: ...

    def create_leader_window_runtime(self, env: Any) -> Any: ...

    def load_execution_policy(
        self, model_path: str, algo_name: str = "auto", device: str = "cpu",
        fallback_on_error: bool = False,
        *, resource_selection: Any = None, expected_config: Mapping[str, Any] | None = None,
    ) -> Any: ...


SingleBackendFactory = Callable[..., SimulationBatchBackend]
CooperativeBackendFactory = Callable[..., SimulationCooperativeBatchBackend]
ExecutionRuntimeFactory = Callable[..., SimulationExecutionRuntime]
ScenarioBackendFactory = Callable[..., SimulationScenarioBackend]


@dataclass(frozen=True)
class SimulationBackendRegistration:
    """Factories for one simulation provider.

    ``single_factory`` and ``cooperative_factory`` are intentionally opaque;
    their keyword arguments belong to the selected simulation provider.
    """

    backend_id: str
    single_factory: SingleBackendFactory | None = None
    cooperative_factory: CooperativeBackendFactory | None = None
    execution_factory: ExecutionRuntimeFactory | None = None
    scenario_factory: ScenarioBackendFactory | None = None
    implementation_owner: str = "python.simulation"
    requires_rl: bool = False

    def __post_init__(self) -> None:
        backend_id = str(self.backend_id).strip().lower()
        if not backend_id:
            raise ValueError("simulation backend_id must be non-empty")
        if (
            self.single_factory is None
            and self.cooperative_factory is None
            and self.execution_factory is None
            and self.scenario_factory is None
        ):
            raise ValueError("simulation backend must expose at least one factory")
        implementation_owner = str(self.implementation_owner).strip()
        if not implementation_owner:
            raise ValueError("simulation backend implementation_owner must be non-empty")
        if not isinstance(self.requires_rl, bool):
            raise TypeError("simulation backend requires_rl must be a bool")
        object.__setattr__(self, "backend_id", backend_id)
        object.__setattr__(self, "implementation_owner", implementation_owner)


_REGISTRATIONS: dict[str, SimulationBackendRegistration] = {}
_BUILTIN_BACKEND_ID = "world_batch"
_RESERVED_BACKEND_IDS = frozenset({_BUILTIN_BACKEND_ID, "facade_batch"})


def register_backend(registration: SimulationBackendRegistration) -> None:
    """Register one explicit simulation provider, rejecting ambiguous IDs."""

    if not isinstance(registration, SimulationBackendRegistration):
        raise TypeError("simulation backend registration has an invalid type")
    if registration.backend_id in _RESERVED_BACKEND_IDS:
        raise ValueError(f"simulation backend id is reserved by the built-in provider: {registration.backend_id}")
    if not _insert_unique(_REGISTRATIONS, registration.backend_id, registration):
        raise ValueError(f"simulation backend already registered: {registration.backend_id}")


def register_world_batch_backend(
    registration: SimulationBackendRegistration,
) -> SimulationBackendRegistration:
    """Admit the reserved provider supplied explicitly by its owning layer."""

    if not isinstance(registration, SimulationBackendRegistration):
        raise TypeError("simulation backend registration has an invalid type")
    if registration.backend_id != _BUILTIN_BACKEND_ID or not registration.requires_rl:
        raise ValueError("world_batch requires the explicit RL provider registration")
    return _REGISTRATIONS.setdefault(registration.backend_id, registration)


def _load_facade_batch_backend() -> SimulationBackendRegistration:
    provider = import_module("python.simulation.facade_batch")
    registration = SimulationBackendRegistration(
        backend_id="facade_batch",
        single_factory=provider.FacadeBatchBackend,
        cooperative_factory=provider.FacadeBatchBackend,
        scenario_factory=provider.FacadeBatchBackend,
        implementation_owner="python.simulation.facade_batch",
        requires_rl=False,
    )
    _REGISTRATIONS.setdefault(registration.backend_id, registration)
    return _REGISTRATIONS[registration.backend_id]


def _resolve_backend(backend_id: str) -> SimulationBackendRegistration:
    key = str(backend_id).strip().lower()
    if not key:
        raise ValueError("simulation backend_id must be non-empty")
    try:
        registration = _REGISTRATIONS[key]
    except KeyError:
        registration = None
    if registration is None and key == "facade_batch":
        registration = _load_facade_batch_backend()
    if registration is None:
        known = ", ".join(sorted(_REGISTRATIONS)) or "<none>"
        raise KeyError(f"unknown simulation backend {key!r}; registered={known}")
    return registration


def get_backend_registration(backend_id: str) -> SimulationBackendRegistration:
    """Inspect the selected provider and its dependency ownership."""

    return _resolve_backend(backend_id)


def create_single_backend(*, backend_id: str | None = None, **kwargs: Any) -> SimulationBatchBackend:
    """Construct an explicitly selected single-world provider.

    The former implicit ``world_batch`` default is retired.  Training and
    evaluation callers must name their provider, which prevents a no-RL
    scenario provider from being selected accidentally at a vector boundary.
    """

    if backend_id is None:
        raise ValueError("single-world backend_id is required; select 'world_batch' explicitly")

    factory = _resolve_backend(backend_id).single_factory
    if factory is None:
        raise ValueError(f"simulation backend {backend_id!r} has no single-world factory")
    return factory(**kwargs)


def create_cooperative_backend(
    *, backend_id: str | None = None, **kwargs: Any
) -> SimulationCooperativeBatchBackend:
    """Construct an explicitly selected cooperative provider."""

    if backend_id is None:
        raise ValueError("cooperative backend_id is required; select 'world_batch' explicitly")

    factory = _resolve_backend(backend_id).cooperative_factory
    if factory is None:
        raise ValueError(f"simulation backend {backend_id!r} has no cooperative factory")
    return factory(**kwargs)


def create_single_execution_runtime(
    *, backend_id: str | None = None, **kwargs: Any
) -> SimulationExecutionRuntime:
    """Construct a single-world execution wrapper through the backend seam."""

    if backend_id is None:
        raise ValueError("execution backend_id is required; select 'world_batch' explicitly")

    factory = _resolve_backend(backend_id).execution_factory
    if factory is None:
        raise ValueError(f"simulation backend {backend_id!r} has no execution factory")
    return factory(**kwargs)


def create_scenario_backend(
    *, backend_id: str = "facade_batch", **kwargs: Any
) -> SimulationScenarioBackend:
    """Construct a setup/snapshot scenario provider through the backend seam."""

    factory = _resolve_backend(backend_id).scenario_factory
    if factory is None:
        raise ValueError(f"simulation backend {backend_id!r} has no scenario factory")
    return factory(**kwargs)


__all__ = [
    "SimulationBackendRegistration",
    "SimulationBatchBackend",
    "SimulationCooperativeBatchBackend",
    "SimulationExecutionRuntime",
    "SimulationScenarioBackend",
    "create_cooperative_backend",
    "create_single_backend",
    "create_single_execution_runtime",
    "create_scenario_backend",
    "get_backend_registration",
    "register_backend",
    "register_world_batch_backend",
]
