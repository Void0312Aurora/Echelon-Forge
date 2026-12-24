"""Portable exact byte selections and detached values add no owner authority."""
from __future__ import annotations

from dataclasses import FrozenInstanceError, replace

import pytest

from echelon_forge_sdk.composition.byte_facts import raw_sha256
from echelon_forge_sdk.composition.declarations import ContentPin, DeclarationKey
from echelon_forge_sdk.contracts.consumer_authoring import (
    INLINE_SCENARIO_INSPECTION,
    InlineScenarioSelection,
)
from echelon_forge_sdk.contracts.consumer_bytes import PinnedByteSelection
from echelon_forge_sdk.contracts.consumer_capabilities import ConsumerCapabilityFamily
from echelon_forge_sdk.contracts.consumer_resources import (
    PRESENTATION_RESOURCE_READ,
    PresentationResourceSelection,
)


def test_exact_raw_pin_selection_is_passive_and_independent():
    original = b"{}\n"
    pinned = PinnedByteSelection(ContentPin("raw-file-sha256.v1", raw_sha256(original)), len(original))
    assert pinned.matches(original)
    assert not pinned.matches(b"{}")  # no normalization
    assert not pinned.matches(bytearray(original))
    assert not replace(pinned, size_bytes=0).matches(original)
    assert not replace(pinned, pin=ContentPin("raw-file-sha256.v1", "0" * 64)).matches(original)
    with pytest.raises(FrozenInstanceError):
        pinned.size_bytes = 0
    for bad_size in (-1, True, 1.0, None):
        with pytest.raises(ValueError):
            replace(pinned, size_bytes=bad_size)
    for bad_pin in (
        pinned.pin.digest,
        ContentPin("sha256", pinned.pin.digest),
        ContentPin("raw-file-sha256.v1", pinned.pin.digest.upper()),
        ContentPin("raw-file-sha256.v1", "0" * 63),
        ContentPin("raw-file-sha256.v1", "x" * 64),
    ):
        with pytest.raises(ValueError):
            replace(pinned, pin=bad_pin)


def test_selected_authoring_and_resource_contracts_are_distinct_and_exact():
    pinned = PinnedByteSelection(ContentPin("raw-file-sha256.v1", raw_sha256(b"")), 0)
    source = InlineScenarioSelection(pinned)
    assert source.source is pinned
    asset = PresentationResourceSelection(
        DeclarationKey("neutral.assets", "symbol", "1"), "owner", "image/png", "v1", pinned, pinned,
    )
    assert asset.content is asset.descriptor is pinned
    for invalid in (
        {"key": DeclarationKey("neutral.assets", "symbol")},
        {"key": DeclarationKey("neutral.assets", "", "1")},
        {"owner_ref": ""},
        {"media_type": " image/png"},
        {"format_version": "v1\0"},
        {"owner_ref": "\ud800"},
    ):
        with pytest.raises(ValueError):
            replace(asset, **invalid)
    with pytest.raises(TypeError):
        InlineScenarioSelection(pinned.pin)
    with pytest.raises(TypeError):
        replace(asset, content=pinned.pin)

    # Passive selectors contain no callable provider and establish no access.
    assert INLINE_SCENARIO_INSPECTION.family is ConsumerCapabilityFamily.WORLD_AUTHORING
    assert PRESENTATION_RESOURCE_READ.family is ConsumerCapabilityFamily.RESOURCES_CONTENT
    assert INLINE_SCENARIO_INSPECTION != PRESENTATION_RESOURCE_READ
    for selection in (source, asset, INLINE_SCENARIO_INSPECTION, PRESENTATION_RESOURCE_READ):
        assert not hasattr(selection, "read")
        assert not hasattr(selection, "attach")
