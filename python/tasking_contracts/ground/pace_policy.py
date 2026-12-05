"""Tasking-owned Ground pace policy for the bounded infantry adapter.

The policy combines an explicit task pace profile with an explicit situation
label supplied by the tasking runtime. It does not inspect native state,
terrain, contacts, or health; endurance and movement remain the native owners
of capability constraints and physical execution.
"""

from __future__ import annotations

from dataclasses import dataclass
from math import isfinite
from typing import Any


GROUND_PACE_PROFILES: tuple[str, ...] = ("deliberate", "normal", "urgent")
GROUND_SITUATIONS: tuple[str, ...] = ("routine", "contact", "threatened")

_PROFILE_SCALE: dict[str, float] = {
    "deliberate": 0.5,
    "normal": 1.0,
    "urgent": 1.0,
}
_SITUATION_SCALE: dict[str, float] = {
    "routine": 1.0,
    "contact": 0.75,
    "threatened": 0.5,
}


class GroundPacePolicyError(ValueError):
    """Raised when tasking supplies an unrepresentable pace policy input."""


@dataclass(frozen=True)
class GroundPaceDecision:
    """Resolved tasking scale; no native capability claim is implied."""

    pace_profile: str
    situation: str
    scale: float


def _label(value: Any, *, name: str, choices: tuple[str, ...]) -> str:
    label = str(value).strip().lower()
    if label not in choices:
        raise GroundPacePolicyError(f"{name} must be one of {choices}")
    return label


def resolve_ground_pace_policy(*, pace_profile: Any, situation: Any = "routine") -> GroundPaceDecision:
    """Resolve a bounded task/situation pace scale deterministically.

    The returned scale only changes the command's requested speed fraction. A
    value is always in ``[0, 1]`` and the native endurance/movement systems
    remain authoritative for effective speed and movement execution.
    """

    profile = _label(pace_profile, name="pace_profile", choices=GROUND_PACE_PROFILES)
    situation_label = _label(situation, name="situation", choices=GROUND_SITUATIONS)
    scale = min(_PROFILE_SCALE[profile], _SITUATION_SCALE[situation_label])
    if not isfinite(scale) or not 0.0 <= scale <= 1.0:
        raise GroundPacePolicyError("resolved Ground pace scale must be finite in [0, 1]")
    return GroundPaceDecision(profile, situation_label, scale)


__all__ = [
    "GROUND_PACE_PROFILES",
    "GROUND_SITUATIONS",
    "GroundPaceDecision",
    "GroundPacePolicyError",
    "resolve_ground_pace_policy",
]
