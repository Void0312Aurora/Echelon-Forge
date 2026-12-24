"""Passive exact prefab source set and separate inline/selected contracts."""

from __future__ import annotations

from dataclasses import FrozenInstanceError, replace

import pytest

from echelon_forge_sdk.composition.byte_facts import raw_sha256
from echelon_forge_sdk.composition.declarations import ContentPin
from echelon_forge_sdk.contracts.consumer_authoring import (
    INLINE_SCENARIO_INSPECTION,
    PREBOUND_PREFAB_SCENARIO_INSPECTION,
    PreboundPrefabScenarioSelection,
    PrefabSourceSelection,
)
from echelon_forge_sdk.contracts.consumer_bytes import PinnedByteSelection
from echelon_forge_sdk.contracts.consumer_capabilities import ConsumerCapabilityFamily


def test_prebound_prefab_source_set_is_passive_immutable_and_exact():
    data = b"{}"
    pin = PinnedByteSelection(ContentPin("raw-file-sha256.v1", raw_sha256(data)), len(data))
    one = PrefabSourceSelection("catalog/park.json", pin)
    two = PrefabSourceSelection("catalog/path.json", pin)
    selected = PreboundPrefabScenarioSelection(pin, (one, two))
    assert selected.source == one.content == two.content
    assert selected.prefabs == (one, two)
    with pytest.raises(FrozenInstanceError):
        selected.prefabs = ()
    with pytest.raises(FrozenInstanceError):
        one.file_ref = two.file_ref
    with pytest.raises(TypeError):
        PreboundPrefabScenarioSelection(pin, [one, two])
    with pytest.raises(TypeError):
        PreboundPrefabScenarioSelection(pin, ())
    with pytest.raises(ValueError):
        replace(selected, prefabs=(one, replace(one, content=pin)))
    with pytest.raises(TypeError):
        PrefabSourceSelection("catalog/park.json", "wrong")
    with pytest.raises(ValueError):
        PrefabSourceSelection(" ", pin)
    assert PREBOUND_PREFAB_SCENARIO_INSPECTION != INLINE_SCENARIO_INSPECTION
    assert PREBOUND_PREFAB_SCENARIO_INSPECTION.family is ConsumerCapabilityFamily.WORLD_AUTHORING
    for value in (one, selected, PREBOUND_PREFAB_SCENARIO_INSPECTION):
        assert not hasattr(value, "read") and not hasattr(value, "attach") and not hasattr(value, "resolve")
