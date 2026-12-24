"""Shared lexical and structural predicates for existing Runtime contracts.

The predicates grant no authority. Domain validators retain their own error
messages, admission rules, generation bindings, and reference relationships.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Set
from typing import Any, TypeGuard

from echelon_forge_sdk.composition.identity import MAX_SAFE_INTEGER
from python.simulation.composition.contract_shapes import inspect_closed_object


SHA256_PATTERN = r"^[0-9a-f]{64}$"
IDENTIFIER_PATTERN = r"^[A-Za-z][A-Za-z0-9._:-]{0,127}$"
GENERATION_PATTERN = r"^(?:0|[1-9][0-9]*)$"
SIGNATURE_FIELDS = ("algorithm", "key_id", "signature", "signer_context")

_SHA256_RE = re.compile(SHA256_PATTERN)
_IDENTIFIER_RE = re.compile(IDENTIFIER_PATTERN)
_GENERATION_RE = re.compile(GENERATION_PATTERN)


def is_nonempty_text(value: Any) -> TypeGuard[str]:
  return isinstance(value, str) and bool(value)


def is_identifier(value: Any) -> TypeGuard[str]:
  return isinstance(value, str) and _IDENTIFIER_RE.fullmatch(value) is not None


def is_sha256(value: Any) -> TypeGuard[str]:
  return isinstance(value, str) and _SHA256_RE.fullmatch(value) is not None


def is_generation(value: Any) -> TypeGuard[str]:
  return isinstance(value, str) and _GENERATION_RE.fullmatch(value) is not None


def generation_order_key(value: str) -> tuple[int, str]:
  """Order an admitted canonical decimal string without numeric coercion."""
  return len(value), value


def is_generation_window_inverted(minimum: str, maximum: str) -> bool:
  """Compare the endpoints of an already admitted decimal-string window."""
  return generation_order_key(minimum) > generation_order_key(maximum)


def is_nonnegative_safe_integer(value: Any) -> TypeGuard[int]:
  return isinstance(value, int) and not isinstance(value, bool) and 0 <= value <= MAX_SAFE_INTEGER


def is_exact_object(value: Any, fields: Set[str]) -> TypeGuard[dict[str, Any]]:
  return inspect_closed_object(value, fields).exact


def is_sorted_unique(values: list[str], *, key: Callable[[str], Any] | None = None) -> bool:
  """Test an admitted identity list with its owner's existing ordering key."""
  return values == sorted(values, key=key) and len(set(values)) == len(values)
