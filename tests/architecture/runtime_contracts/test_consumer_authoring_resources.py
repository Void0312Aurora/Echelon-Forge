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


def test_static_materialization_passive_selection_and_actual_fact_shape():
    from echelon_forge_sdk.contracts.consumer_authoring import (
        MAX_SELECTED_STATIC_WORLDS, InlineScenarioInspection, StaticScenarioMaterializationSelection,
        StaticScenarioFrameAnchor, StaticScenarioGeometryEvidence, StaticScenarioMaterializationEvidence,
        StaticScenarioWorldEvidence, StaticScenarioZoneEvidence,
    )
    from echelon_forge_sdk.contracts.runtime_identity_projection import project_runtime_identity, read_runtime_identity
    from tests.architecture.runtime_contracts.test_consumer_checkpoint_contract import _metadata

    raw = b"{}\n"
    compiled = b"{}"
    source = InlineScenarioSelection(PinnedByteSelection(ContentPin("raw-file-sha256.v1", raw_sha256(raw)), len(raw)))
    product = PinnedByteSelection(ContentPin("raw-file-sha256.v1", raw_sha256(compiled)), len(compiled))
    selected = StaticScenarioMaterializationSelection(source, product, (1, 2))
    for bad in ((), (True,), (-1,), (2**32,), (1,) * (MAX_SELECTED_STATIC_WORLDS + 1), [1]):
        with pytest.raises(ValueError):
            replace(selected, seeds=bad)
    inspection = InlineScenarioInspection(source, "Garden", 0, 0, (), raw_sha256(compiled), compiled)
    identity = _metadata().historical_source_world
    world_value = read_runtime_identity(identity, expected_kind="runtime_world_ref", expected_sha256=raw_sha256(identity))
    first, _ = project_runtime_identity("runtime_world_ref", {**world_value, "world_slot": 0})
    second, _ = project_runtime_identity("runtime_world_ref", {**world_value, "world_slot": 1})
    worlds = (StaticScenarioWorldEvidence(first, 1, 0.05, "a" * 64),
              StaticScenarioWorldEvidence(second, 2, 0.05, "b" * 64))
    evidence = StaticScenarioMaterializationEvidence(selected, inspection, worlds)
    assert evidence.worlds == worlds
    empty = StaticScenarioGeometryEvidence(True, ())
    new_worlds = tuple(replace(world, native_geometry=empty) for world in worlds)
    assert replace(evidence, worlds=new_worlds).worlds == new_worlds
    anchor = StaticScenarioFrameAnchor(12.5, 123.0, 6.0)
    alternate = replace(anchor, height_m=7.0)
    anchored = replace(empty, frame_anchor=anchor)
    exact_worlds = tuple(replace(world, native_geometry=anchored) for world in worlds)
    framed = replace(selected, contract_version="2", expected_anchor=anchor)
    assert replace(evidence, selection=framed, worlds=exact_worlds).worlds == exact_worlds
    for value in ({"latitude_deg": 90.0}, {"longitude_deg": float("nan")},
                  {"height_m": float("inf")}, {"height_m": True}):
        with pytest.raises(ValueError):
            replace(anchor, **value)
    with pytest.raises(TypeError, match="independently selected"):
        replace(selected, contract_version="2")
    with pytest.raises(ValueError, match="requires v2"):
        replace(selected, expected_anchor=anchor)
    with pytest.raises(ValueError, match="unsupported"):
        replace(selected, contract_version="3")
    for candidate_worlds in (
        worlds, new_worlds,
        (exact_worlds[0], replace(worlds[1], native_geometry=replace(anchored, frame_anchor=alternate))),
    ):
        with pytest.raises(ValueError, match="anchor readback"):
            replace(evidence, selection=framed, worlds=candidate_worlds)
    with pytest.raises(ValueError, match="anchors must agree"):
        replace(evidence, worlds=(exact_worlds[0], new_worlds[1]))
    for geometry in (
        StaticScenarioGeometryEvidence(False, ()),
        StaticScenarioGeometryEvidence(True, (
            StaticScenarioZoneEvidence("park", 0.0, 0.0, 1.0, 2.0, 0.0, 3),
        )),
    ):
        with pytest.raises(ValueError, match="geometry readback"):
            replace(evidence, worlds=tuple(replace(world, native_geometry=geometry) for world in worlds))
    with pytest.raises(ValueError, match="geometry readback"):
        replace(evidence, worlds=(new_worlds[0], worlds[1]))
    zone = StaticScenarioZoneEvidence("park", 0.0, 0.0, 1.0, 2.0, 0.0, 3)
    one_zone = StaticScenarioGeometryEvidence(True, (zone,))
    inconsistent = StaticScenarioGeometryEvidence(True, (replace(zone, width=2.0),))
    with pytest.raises(ValueError, match="geometries must agree"):
        replace(evidence, inspection=replace(inspection, zone_count=1), worlds=(
            replace(worlds[0], native_geometry=one_zone),
            replace(worlds[1], native_geometry=inconsistent),
        ))
    for changes in ({"x": float("nan")}, {"width": 0.0}, {"heading": float("inf")},
                    {"surface_type": True}, {"surface_type": -1}):
        with pytest.raises(ValueError):
            replace(zone, **changes)
    for changes in (
        {"selection": replace(selected, expected_product=replace(product, size_bytes=30))},
        {"selection": replace(selected, seeds=(2, 1))},
        {"worlds": (worlds[0], replace(worlds[1], world_identity=first))},
        {"worlds": (replace(worlds[0], world_identity=second), replace(worlds[1], world_identity=first))},
        {"worlds": worlds[:1]},
        {"inspection": replace(inspection, compiled_semantic_sha256="0" * 64)},
    ):
        with pytest.raises(ValueError):
            replace(evidence, **changes)
    for changes in (
        {"configured_time_step_s": float("nan")}, {"configured_time_step_s": 0.0},
        {"episode_seed": -1}, {"native_world_payload_sha256": "Bad"},
        {"world_identity": b"{}"},
    ):
        with pytest.raises(ValueError):
            replace(worlds[0], **changes)
    assert not hasattr(evidence, "read") and not hasattr(evidence, "execute")
