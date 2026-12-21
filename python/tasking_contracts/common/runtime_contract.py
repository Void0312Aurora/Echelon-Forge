"""Structural runtime contract for the ``ScenarioLoader.sim`` seam.

``gym_envs.scenario_loader.core.ScenarioLoader`` receives a runtime handle at
construction (``ScenarioLoader(sim_kernel)``) and stores it as ``self.sim``.
On the maintained training path that handle is
``python.rl.runtime.world_batch.adapter._ScenarioLoaderRuntimeProxy`` (built
exclusively by ``RuntimeFacadeAdapter._scenario_loader_runtime`` and injected
via ``ScenarioLoader(self._scenario_loader_runtime(int(index)))``); raw
``ef_py.SimulationKernel`` injection is a test-only convenience that lives
under ``tests/`` and ``python/testing/`` (single-kernel contract harnesses).
This module gives that seam a name: a pure-stdlib structural
``typing.Protocol`` that both the maintained proxy and the test-only raw
kernel satisfy, without this neutral layer importing either side.

Layering (G2): ``gym_envs -> python.tasking_contracts <- python.rl``. This
module imports **stdlib ``typing`` only** — no ``ef_py``, no ``numpy``, no
``gym_envs``, no ``python.rl`` — so it is dependency-terminal. The boundary is
enforced by ``tests/architecture/tasking_contracts/test_tasking_contracts_boundary.py``
and by the stdlib-only import gate in
``tests/architecture/tasking_contracts/test_scenario_loader_runtime_contract.py``.

The protocol below defines the required methods. The maintained proxy
deliberately omits the separately listed optional methods; callers must probe
for them and accept their documented fallbacks. Adding facade-backed support
for optional reference-motion, report, event, or diagnostic data requires a
separate capability decision.

Raw single-kernel loading applies world layouts through the loader handle.
The maintained world-batch path loads prepared worlds and applies layouts
through the facade instead.
"""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable


#: Methods every maintained ``ScenarioLoader.sim`` handle must provide
#: (mirrors :class:`ScenarioLoaderRuntime`; used by the conformance test).
SCENARIO_LOADER_RUNTIME_REQUIRED_METHODS: frozenset[str] = frozenset(
    {
        "get_agent_observation",
        "get_instrument_state",
        "get_time_step",
        "domain_profile",
        "pipeline_phase_policy",
        "is_unit_active",
        "get_unit_position",
        "set_command",
        "fire_missile",
        "set_mission_command",
        "set_task_order",
        "set_leader_intent",
        "set_pilot_report",
    }
)

#: Duck-typed optionals: probed via ``hasattr``/``call_optional`` with a
#: defined fallback; the maintained proxy deliberately omits every one.
SCENARIO_LOADER_RUNTIME_OPTIONAL_METHODS: frozenset[str] = frozenset(
    {
        "get_unit_velocity",
        "get_unit_messages",
        "export_recent_engagement_events",
        "get_unit_health",
        "debug_get_aircraft_damage_state",
        "debug_get_ground_contact_state",
    }
)


@runtime_checkable
class ScenarioLoaderRuntime(Protocol):
    """Structural type of the ``ScenarioLoader.sim`` seam.

    Satisfied structurally by the maintained facade-backed
    ``_ScenarioLoaderRuntimeProxy`` (python/rl/runtime/world_batch/adapter.py)
    and, on explicitly test-only paths, by a raw ``ef_py.SimulationKernel``.
    Signatures mirror the maintained proxy exactly; the conformance test
    compares them member-for-member.
    """

    def get_agent_observation(self, entity_id: int) -> Any: ...

    def get_instrument_state(self, entity_id: int) -> Any: ...

    def get_time_step(self) -> float: ...

    def domain_profile(self) -> str: ...

    def pipeline_phase_policy(self) -> str: ...

    def is_unit_active(self, entity_id: int) -> bool: ...

    def get_unit_position(self, entity_id: int) -> tuple[float, float, float]: ...

    def set_command(
        self,
        entity_id: int,
        target_heading_deg: float,
        target_speed_mps: float,
        target_altitude_m: float,
    ) -> None: ...

    def fire_missile(self, entity_id: int, target_id: int) -> int: ...

    def set_mission_command(self, entity_id: int, command: Any) -> None: ...

    def set_task_order(self, entity_id: int, order: Any) -> None: ...

    def set_leader_intent(self, entity_id: int, intent: Any) -> None: ...

    def set_pilot_report(self, entity_id: int, report: Any) -> None: ...


__all__ = [
    "SCENARIO_LOADER_RUNTIME_OPTIONAL_METHODS",
    "SCENARIO_LOADER_RUNTIME_REQUIRED_METHODS",
    "ScenarioLoaderRuntime",
]
