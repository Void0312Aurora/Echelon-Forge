"""RL-owned assembly for the existing named simulation provider.

The neutral registry does not discover or import this module. RL entry points
choose this owner explicitly; concrete constructor imports remain lazy.
"""

from __future__ import annotations

from importlib import import_module
from typing import Any, Mapping

from python.simulation import backend


def register_world_batch_provider() -> backend.SimulationBackendRegistration:
    """Assemble the existing WorldBatch provider explicitly at the RL owner."""

    try:
        return backend.get_backend_registration("world_batch")
    except KeyError:
        pass

    single_module = import_module("python.rl.runtime.world_batch.vec_env")
    cooperative_module = import_module("python.rl.runtime.cooperative_world_batch_vec_env")
    registration = backend.SimulationBackendRegistration(
        backend_id="world_batch",
        single_factory=getattr(single_module, "WorldBatchVecEnv", None),
        cooperative_factory=getattr(cooperative_module, "CooperativeWorldBatchVecEnv", None),
        execution_factory=getattr(
            import_module("python.rl.runtime.single_world_batch_runtime"),
            "build_single_world_batch_execution_runtime",
            None,
        ),
        implementation_owner="python.rl.runtime",
        requires_rl=True,
    )
    return backend.register_world_batch_backend(registration)


def _assemble_selected_provider(backend_id: str | None) -> None:
    if backend_id is not None and str(backend_id).strip().lower() == "world_batch":
        register_world_batch_provider()


def create_single_backend(*, backend_id: str | None = None, **kwargs: Any) -> backend.SimulationBatchBackend:
    _assemble_selected_provider(backend_id)
    return backend.create_single_backend(backend_id=backend_id, **kwargs)


def create_cooperative_backend(
    *, backend_id: str | None = None, **kwargs: Any
) -> backend.SimulationCooperativeBatchBackend:
    _assemble_selected_provider(backend_id)
    return backend.create_cooperative_backend(backend_id=backend_id, **kwargs)


def create_single_execution_runtime(
    *, backend_id: str | None = None, **kwargs: Any
) -> backend.SimulationExecutionRuntime:
    _assemble_selected_provider(backend_id)
    return backend.create_single_execution_runtime(backend_id=backend_id, **kwargs)


def resolve_execution_wrapper_spec(
    config: Mapping[str, Any],
) -> tuple[type | None, dict[str, Any] | None]:
    """Resolve an execution wrapper through the RL provider owner.

    The maintained wrapper implementation remains a provider detail. The provider's existing lazy import behavior is preserved.
    """

    provider = import_module("python.rl.control.wrappers")
    resolver = getattr(provider, "get_action_wrapper_spec")
    wrapper_class, wrapper_kwargs = resolver(config)
    return wrapper_class, wrapper_kwargs


def create_leader_window_runtime(env: Any) -> Any:
    """Create the leader-window provider selected by the active execution runtime."""

    provider = import_module("python.rl.runtime.leader_window_runtime")
    execution_runtime = getattr(env, "_exec_runtime", None)
    if bool(getattr(env, "execution_world_batch_runtime", False)) and hasattr(
        execution_runtime, "rollout_window"
    ):
        runtime_class = getattr(provider, "WorldBatchLeaderWindowRuntime")
    else:
        runtime_class = getattr(provider, "LocalLeaderWindowRuntime")
    return runtime_class(env)


def load_execution_policy(
    model_path: str,
    algo_name: str = "auto",
    device: str = "cpu",
    fallback_on_error: bool = False,
    *,
    resource_selection=None,
    expected_config: Mapping[str, Any] | None = None,
) -> Any:
    """Load frozen execution through the retained SB3 resource/loader owner."""

    from python.artifact_paths import resolve_artifact_path
    from python.rl.policy_checkpoint import load_sb3_policy

    resolved_path = resolve_artifact_path(model_path) or str(model_path)
    return load_sb3_policy(
        str(resolved_path), algo=str(algo_name or "auto").strip(), device=device,
        fallback_on_error=bool(fallback_on_error), resource_selection=resource_selection,
        expected_config=expected_config,
    )


def create_scenario_runtime_adapter(world_count: int = 1, **kwargs: Any) -> Any:
    """Create the scenario runtime adapter through the selected provider."""

    provider = import_module("python.rl.runtime.world_batch.adapter")
    adapter_class = getattr(provider, "RuntimeFacadeAdapter")
    return adapter_class(int(world_count), **kwargs)
