"""Owner-selected v1 resource occurrences over the common declaration index.

Effective occurrences are intentionally selected *before* registration:
static validation reads the last profile while projection reads the first;
individual component IDs are unique but their semantic families may repeat.
These are existing Environment policies, not alternate kernel key semantics.
"""
from __future__ import annotations

from collections.abc import Iterable, Iterator, Mapping
from typing import TypeVar

from python.composition.declarations import (
    Declaration,
    DeclarationError,
    DeclarationIndex,
    DeclarationKey,
)

_T = TypeVar("_T")


class _ResourceIndex(Mapping[str, _T]):
    """Read common declaration metadata; owner payloads remain separate."""

    def __init__(
        self,
        resources: Iterable[_T],
        *,
        kind: str,
        id_field: str,
        first: bool = False,
    ) -> None:
        self._payloads = tuple(resources)
        self._namespace = f"environment.{kind}"
        # This temporary projection selects actual owner ordinals. Replacing
        # an ordinal retains first key insertion order (v1 dict ordering).
        effective: dict[str, int] = {}
        for ordinal, resource in enumerate(self._payloads):
            resource_id = getattr(resource, id_field)
            if first:
                effective.setdefault(resource_id, ordinal)
            else:
                effective[resource_id] = ordinal
        index = DeclarationIndex()
        for resource_id, ordinal in effective.items():
            key = DeclarationKey(self._namespace, resource_id)
            index.register(Declaration(key, kind, f"{kind}[{ordinal}]", ordinal))
        self._metadata = index.snapshot()

    def __getitem__(self, resource_id: str) -> _T:
        if not isinstance(resource_id, str):
            raise KeyError(resource_id)
        record = self._metadata.find(DeclarationKey(self._namespace, resource_id))
        if record is None:
            raise KeyError(resource_id)
        return self._payloads[record.payload_index]

    def __iter__(self) -> Iterator[str]:
        return (row.key.local_id for row in self._metadata.records)

    def __len__(self) -> int:
        return len(self._metadata.records)


def _ids_are_unique(ids: Iterable[str]) -> bool:
    """Keep aggregate/first-error policy at validator call sites."""
    index = DeclarationIndex()
    for ordinal, resource_id in enumerate(ids):
        key = DeclarationKey("environment.id", resource_id)
        try:
            index.register(Declaration(key, "id", f"id[{ordinal}]", ordinal))
        except DeclarationError:
            return False
    return True
