"""Air-owned completed-step values shared by actual native execution adapters."""

from __future__ import annotations

from dataclasses import dataclass
from math import isfinite
from typing import Any


@dataclass(frozen=True, slots=True)
class AirExecutionReport:
    """Historical status, not delivery, task completion or mission success.

    Task identity belongs to the actual executor: a numeric task-order id or
    an explicit navigation-task string. Neither form grants execution rights.
    """

    entity_key: tuple[int, int]
    step_index: int
    requested_command_code: int
    task_id: int | str
    phase_name: str
    decision_index: int
    action_source: str
    observation_version: str
    decision_clock_s: float
    decision_observation_version: str
    prior_clock_s: float
    observation_clock_s: float
    prior_position_m: tuple[float, float, float]
    position_m: tuple[float, float, float]

    def __post_init__(self) -> None:
        if (not 0 <= self.decision_clock_s <= self.prior_clock_s < self.observation_clock_s
                or self.action_source not in ("decided", "held")
                or (self.action_source == "decided" and (
                    self.decision_clock_s != self.prior_clock_s
                    or self.decision_observation_version != self.observation_version))):
            raise ValueError("air.execution_report.decision_origin_mismatch")


def _execution_observations(snapshot: Any, keys: tuple[tuple[int, int], ...]) -> dict:
    """Validate actual returned identities/clocks; never synthesize completion."""
    if tuple(snapshot.entity_keys) != keys or len(set(keys)) != len(keys):
        raise RuntimeError("air.execution_report.provider_roster_changed")
    observations = tuple(snapshot.observations)
    if len(observations) != len(keys):
        raise RuntimeError("air.execution_report.provider_observation_count")
    result = {}
    for key, observation in zip(keys, observations):
        clock = float(observation.sim_time)
        position = tuple(float(getattr(observation, name)) for name in ("x", "y", "z"))
        if observation.id != key[1] or not isfinite(clock) or clock < 0 or not all(map(isfinite, position)):
            raise RuntimeError("air.execution_report.provider_observation_invalid")
        result[key] = (clock, position)
    return result
