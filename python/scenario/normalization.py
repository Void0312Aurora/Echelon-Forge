"""Small shared normalization primitives for scenario descriptors."""

from __future__ import annotations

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
