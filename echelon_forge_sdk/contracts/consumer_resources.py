"""Selected static presentation-resource read values (no Content owner import).

These are independently selected exact descriptor/body facts and a detached
readout of the existing v1 Content owner, not a second descriptor schema or
resource registry. The declared source/license/format are not trust decisions.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from echelon_forge_sdk.composition.declarations import DeclarationKey
from echelon_forge_sdk.contracts.consumer_bytes import PinnedByteSelection
from echelon_forge_sdk.contracts.consumer_capabilities import ConsumerCapabilityFamily
from echelon_forge_sdk.contracts.consumer_host import ConsumerServiceSelection


PRESENTATION_RESOURCE_READ = ConsumerServiceSelection(
    ConsumerCapabilityFamily.RESOURCES_CONTENT,
    "ef.presentation-resource.v1.selected_read", "1",
)


@dataclass(frozen=True)
class PresentationResourceSelection:
    """Exact v1 Content selection, with independently supplied byte expectations."""

    key: DeclarationKey
    owner_ref: str
    media_type: str
    format_version: str
    descriptor: PinnedByteSelection
    content: PinnedByteSelection

    def __post_init__(self) -> None:
        if (
            type(self.key) is not DeclarationKey
            or type(self.descriptor) is not PinnedByteSelection
            or type(self.content) is not PinnedByteSelection
        ):
            raise TypeError("expected exact declaration key and descriptor/content selections")
        values = (
            self.key.namespace, self.key.local_id, self.key.exact_version,
            self.owner_ref, self.media_type, self.format_version,
        )
        if any(
            type(value) is not str or not value or value.strip() != value or "\0" in value
            for value in values
        ):
            raise ValueError("exact resource identity and compatibility are required")
        try:
            for value in values:
                value.encode("utf-8")
        except UnicodeEncodeError as error:
            raise ValueError("resource expectations must use valid UTF-8 text") from error


@dataclass(frozen=True)
class PresentationResourceReading:
    """Detached owner-admitted byte readout, not a live resource grant."""

    selection: PresentationResourceSelection
    descriptor_bytes: bytes = field(repr=False)
    data: bytes = field(repr=False)
    declared_source_ref: str
    declared_license: str
