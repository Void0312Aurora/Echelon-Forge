"""Pure step-timing dict coercion helper shared with gym_envs.

Runtime adapters import ``coerce_timing_dict`` directly; remaining scaling
helpers stay ``python.rl``-internal because ``gym_envs`` never needs them.
"""

from __future__ import annotations

from typing import Any


def coerce_timing_dict(raw: Any) -> dict[str, float]:
    """Retain numeric timing entries; skip invalid numeric conversions only."""
    if not isinstance(raw, dict):
        return {}
    out: dict[str, float] = {}
    for key, value in raw.items():
        try:
            converted = float(value)
        except (TypeError, ValueError, OverflowError):
            continue
        out[str(key)] = converted
    return out


__all__ = ["coerce_timing_dict"]
