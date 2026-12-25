"""Selected static presentation-resource read values (no Content owner import).

These are independently selected exact descriptor/body facts and a detached
readout of the existing v1 Content owner, not a second descriptor schema or
resource registry. The declared source/license/format are not trust decisions.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from echelon_forge_sdk.composition.declarations import DeclarationKey
from echelon_forge_sdk.contracts.consumer_bytes import PinnedByteSelection, read_regular_file_candidate
from echelon_forge_sdk.contracts.consumer_capabilities import ConsumerCapabilityFamily
from echelon_forge_sdk.contracts.consumer_host import ConsumerServiceSelection
from echelon_forge_sdk.contracts.presentation_resource import (
    parse_presentation_resource,
    verify_presentation_resource,
)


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

def _require_read_budget(
    selection: PresentationResourceSelection, *, max_descriptor_bytes: int, max_content_bytes: int,
) -> None:
    if type(selection) is not PresentationResourceSelection:
        raise TypeError("presentation resource reader requires exact owner selection")
    if any(type(limit) is not int or limit <= 0 for limit in (max_descriptor_bytes, max_content_bytes)):
        raise ValueError("positive local resource byte budgets are required")
    if (
        selection.descriptor.size_bytes > max_descriptor_bytes
        or selection.content.size_bytes > max_content_bytes
    ):
        raise ValueError("selected resource exceeds local byte budget")


def read_selected_presentation_resource(
    selection: PresentationResourceSelection, descriptor: bytes, data: bytes, *,
    max_descriptor_bytes: int, max_content_bytes: int,
) -> PresentationResourceReading:
    """Verify both independently selected byte pins via the canonical Content codec.

    This pure read grants neither trust nor rights and never renders the body.
    The result retains the actual immutable inputs, not re-encoded bytes.
    """
    _require_read_budget(
        selection, max_descriptor_bytes=max_descriptor_bytes, max_content_bytes=max_content_bytes,
    )
    if type(descriptor) is not bytes or type(data) is not bytes:
        raise TypeError("presentation resource reader requires prebound immutable bytes")
    if len(descriptor) > max_descriptor_bytes or len(data) > max_content_bytes:
        raise ValueError("selected resource exceeds local byte budget")
    if not selection.descriptor.matches(descriptor):
        raise ValueError("selected presentation descriptor bytes do not match pin/size")
    resource = parse_presentation_resource(descriptor)
    # Untrusted descriptor metadata must never choose the independent content pin.
    if (
        resource.declaration.content_pin != selection.content.pin
        or resource.size_bytes != selection.content.size_bytes
    ):
        raise ValueError("selected presentation content pin/size mismatch")
    verified = verify_presentation_resource(
        resource, data,
        expected_key=selection.key, expected_owner_ref=selection.owner_ref,
        expected_media_type=selection.media_type, expected_format_version=selection.format_version,
    )
    return PresentationResourceReading(
        selection, descriptor, verified.data, resource.source_ref, resource.license,
    )


def read_selected_presentation_resource_files(
    descriptor_path: Path, content_path: Path, *, selection: PresentationResourceSelection,
    max_descriptor_bytes: int, max_content_bytes: int,
) -> PresentationResourceReading:
    """Read only explicit caller-selected regular files within independent budgets.

    Neither a descriptor reference nor any locator is opened. Both files are
    bounded by the selected sizes plus one byte to detect extension; any
    concurrent change that violates the independent pins is refused. No
    trust bootstrap, filesystem confinement or concurrent publish guarantee.
    """
    _require_read_budget(
        selection, max_descriptor_bytes=max_descriptor_bytes, max_content_bytes=max_content_bytes,
    )
    descriptor = read_regular_file_candidate(
        descriptor_path, size_bytes=selection.descriptor.size_bytes,
        error=ValueError("expected regular presentation descriptor file"),
    )
    data = read_regular_file_candidate(
        content_path, size_bytes=selection.content.size_bytes,
        error=ValueError("expected regular presentation content file"),
    )
    return read_selected_presentation_resource(
        selection, descriptor, data,
        max_descriptor_bytes=max_descriptor_bytes, max_content_bytes=max_content_bytes,
    )
