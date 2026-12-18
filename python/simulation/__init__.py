"""Simulation execution boundary shared by scripted and learned agents.

The package owns backend selection, not a physics implementation. Decision
models depend on the backend protocol and may run without importing RL; a
RL provider is explicitly assembled by its owning entry point; no automatic
RL import occurs in this package.
"""

from .backend import (
    SimulationBackendRegistration,
    SimulationBatchBackend,
    SimulationCooperativeBatchBackend,
    SimulationExecutionRuntime,
    SimulationScenarioBackend,
    create_cooperative_backend,
    get_backend_registration,
    create_single_backend,
    create_single_execution_runtime,
    create_scenario_backend,
    register_backend,
)

__all__ = [
    "SimulationBackendRegistration",
    "SimulationBatchBackend",
    "SimulationCooperativeBatchBackend",
    "SimulationExecutionRuntime",
    "SimulationScenarioBackend",
    "create_cooperative_backend",
    "get_backend_registration",
    "create_single_backend",
    "create_single_execution_runtime",
    "create_scenario_backend",
    "register_backend",
]
