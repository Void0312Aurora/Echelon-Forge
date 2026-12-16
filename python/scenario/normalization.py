"""Small shared normalization primitives for scenario descriptors."""

from __future__ import annotations

import math
from copy import deepcopy
from typing import Any, Iterable


def clone_scenario_value(value: Any) -> Any:
    """Return an isolated copy of a JSON-like scenario value."""
    return deepcopy(value)


def normalized_text(value: Any) -> str:
    return str(value or "").strip()


def normalized_unique_texts(values: Iterable[Any]) -> tuple[str, ...]:
    """Normalize, discard blanks, deduplicate and sort text values."""
    return tuple(sorted({text for value in values if (text := normalized_text(value))}))


def finite_float_or_none(value: Any) -> float | None:
    """Preserve Environment's permissive v1 finite-float conversion.

    Boolean and string numerics remain admitted. A failed conversion (including
    an exception from custom conversion code) or nonfinite result is absent.
    Strict content and other narrower coercion policies do not use this helper.
    """
    try:
        candidate = float(value)
    except Exception:
        return None
    return candidate if math.isfinite(candidate) else None
