"""Shared structural inspection and emission, not Runtime semantic admission.

Each contract retains its own validators, vocabulary, identity profile and
ContractError type. These helpers inspect object shape and build common
diagnostic values and JSON schema fragments using the owner's selected
constraints.
"""

from __future__ import annotations

from collections.abc import Set
from dataclasses import dataclass
from typing import Any, Iterable


ASCII_PATTERN = r"^[\u0000-\u007F]*$"


@dataclass(frozen=True, order=True)
class ValidationIssue:
  code: str
  path: str
  detail: str

  def to_dict(self) -> dict[str, str]:
    return {"code": self.code, "path": self.path, "detail": self.detail}


class ContractIssuesError(ValueError):
  """Deterministic presentation of an owner's independent admission findings."""

  def __init__(self, issues: Iterable[ValidationIssue]):
    self.issues = tuple(sorted(issues))
    super().__init__("; ".join(f"{row.code}@{row.path}" for row in self.issues))


def append_issue(issues: list[ValidationIssue], code: str, path: str, detail: str) -> None:
  issues.append(ValidationIssue(code, path, detail))


@dataclass(frozen=True)
class ClosedObjectInspection:
  """Structural facts only; owners choose diagnostics and continuation rules."""

  is_object: bool
  missing: frozenset[str]
  unexpected: frozenset[Any]

  @property
  def has_required_fields(self) -> bool:
    return self.is_object and not self.missing

  @property
  def exact(self) -> bool:
    return self.has_required_fields and not self.unexpected


def inspect_closed_object(value: Any, fields: Set[str]) -> ClosedObjectInspection:
  """Inspect a dict without coercion, traversing values or assigning diagnostics.

  Non-objects have no field facts. For objects the immutable differences are
  unordered: an owner can preserve its precise diagnostic ordering or reject
  the entire shape before further validation.
  """
  if not isinstance(value, dict):
    return ClosedObjectInspection(False, frozenset(), frozenset())
  actual = frozenset(value)
  required = frozenset(fields)
  return ClosedObjectInspection(True, required - actual, actual - required)


def object_schema(
  properties: dict[str, Any], *, required: Iterable[str] | None = None,
) -> dict[str, Any]:
  """Closed object shape; omitted required fields means all named fields."""
  return {
    "type": "object",
    "additionalProperties": False,
    "properties": properties,
    "required": list(required if required is not None else properties),
  }


def string_schema(
  pattern: str | None = None,
  *,
  min_length: int | None = 1,
  enum: Iterable[str] | None = None,
  max_length: int | None = None,
) -> dict[str, Any]:
  schema: dict[str, Any] = {"type": "string"}
  if min_length is not None:
    schema["minLength"] = min_length
  schema["pattern"] = ASCII_PATTERN if pattern is None else pattern
  if enum is not None:
    schema["enum"] = list(enum)
  if max_length is not None:
    schema["maxLength"] = max_length
  return schema


def string_array_schema(
  *, min_items: int | None = None, items: dict[str, Any] | None = None,
) -> dict[str, Any]:
  schema = {"type": "array", "items": string_schema() if items is None else items}
  if min_items is not None:
    schema["minItems"] = min_items
  schema["uniqueItems"] = True
  return schema
