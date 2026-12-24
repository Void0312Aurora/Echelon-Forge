"""Behavioral regression evidence for retained Scenario/World identity profiles."""
from __future__ import annotations

import hashlib
import json
from types import MappingProxyType

import pytest

from echelon_forge_sdk.composition.identity import (
    encode_ascii_finite_json_bytes,
    encode_content_finite_json_bytes,
    encode_codepoint_finite_json_bytes,
    encode_ascii_escaped_python_json_v1_bytes,
)
from python.scenario.environment_substrate.components import (
    missing_required_component_attributes,
)
from python.scenario.identifiers import stable_ref_id
from python.scenario.normalization import clone_scenario_value, finite_float_or_none


def test_finite_ascii_profile_exact_historical_bytes_and_distinct_legacy_domain() -> None:
    value = {"é": (0.0, False, 2**70), "𝄞": -0.0, "中": {"雪": 1e-7}}
    expected = json.dumps(
        value, ensure_ascii=True, allow_nan=False, sort_keys=True, separators=(",", ":"),
    ).encode("utf-8")
    assert encode_ascii_finite_json_bytes(value) == expected
    assert expected != encode_codepoint_finite_json_bytes(value)
    expected_id = int.from_bytes(hashlib.sha1(expected).digest()[:8], "big") or 1
    assert stable_ref_id(value) == expected_id
    for invalid in (float("inf"), -float("inf"), float("nan")):
        with pytest.raises(ValueError):
            encode_ascii_finite_json_bytes({"nested": [invalid]})
        assert encode_ascii_escaped_python_json_v1_bytes([invalid]) == json.dumps([invalid]).encode()


def test_content_identity_preserves_legacy_mapping_set_and_number_spelling() -> None:
    payload = MappingProxyType({
        "é": {"b", "a"}, "sub": MappingProxyType({"int": 2, "float": 2.0}),
    })
    expected = '{"sub":{"float":2.0,"int":2},"é":["a","b"]}'.encode()
    assert encode_content_finite_json_bytes(payload) == expected
    with pytest.raises(TypeError):
        encode_codepoint_finite_json_bytes(payload)
    with pytest.raises(ValueError):
        encode_content_finite_json_bytes({"bad": [float("nan")]})


def test_environment_v1_numeric_coercion_and_component_presence() -> None:
    class FailedConversion:
        def __float__(self):
            raise RuntimeError("owner conversion failure")

    assert finite_float_or_none(True) == 1.0
    assert finite_float_or_none(False) == 0.0
    assert finite_float_or_none("3.5") == 3.5
    for invalid in (None, "no", "nan", "inf", 10**500, FailedConversion()):
        assert finite_float_or_none(invalid) is None
    source = {"zero": 0, "false": False, "empty": {}, "blank": "  ", "none": None}
    assert missing_required_component_attributes(
        ("missing", "zero", "false", "empty", "blank", "none"), source,
    ) == ["blank", "missing", "none"]


def test_environment_detachment_preserves_deepcopy_alias_policy() -> None:
    shared = {"nested": []}
    source = {"left": shared, "right": shared}
    result = clone_scenario_value(source)
    assert result["left"] is result["right"]
    assert result["left"] is not shared
    result["left"]["nested"].append("new")
    assert shared["nested"] == []


def test_environment_effective_resource_occurrence_order_and_payload_identity() -> None:
    from dataclasses import dataclass

    from python.scenario.environment_substrate._resource_index import _ResourceIndex

    @dataclass(frozen=True)
    class Record:
        id: str
        version: str

    first = Record("sample", "first")
    middle = Record("next", "middle")
    last = Record("sample", "last")
    rows = (first, middle, last)
    validation = _ResourceIndex(rows, kind="test", id_field="id")
    projection = _ResourceIndex(rows, kind="test", id_field="id", first=True)
    assert tuple(validation) == tuple(projection) == ("sample", "next")
    assert validation["sample"] is last
    assert projection["sample"] is first
    assert validation["next"] is middle
    assert validation.get("missing") is None
    with pytest.raises(KeyError):
        projection["missing"]


def test_environment_projection_keeps_actual_first_profile_and_last_component() -> None:
    from dataclasses import replace

    from python.scenario.environment_substrate import (
        build_deterministic_environment_fixture,
        project_manifest_to_world_zone_projection,
        validate_environment_manifest,
    )

    manifest = build_deterministic_environment_fixture()
    first_profile = manifest.projection_profiles[0]
    duplicate_profile = replace(
        first_profile, surface_code_mapping={**first_profile.surface_code_mapping, "Concrete": "Asphalt"}
    )
    duplicated = replace(manifest, projection_profiles=(first_profile, duplicate_profile))
    assert validate_environment_manifest(duplicated).valid
    baseline = project_manifest_to_world_zone_projection(manifest, profile_id=first_profile.profile_id)
    assert baseline.valid
    assert project_manifest_to_world_zone_projection(
        duplicated, profile_id=first_profile.profile_id
    ).to_metadata() == baseline.to_metadata()

    original = manifest.objects[0]
    component = original.components[0]
    repeated_family = replace(
        component, component_id=component.component_id + ":extra",
        attributes={**component.attributes, "surface": "Asphalt"},
    )
    selected = replace(original, components=(*original.components, repeated_family))
    candidate = replace(duplicated, objects=(selected, *manifest.objects[1:]))
    assert validate_environment_manifest(candidate).valid
    result = project_manifest_to_world_zone_projection(candidate, profile_id=first_profile.profile_id)
    assert result.valid and result.zones[0].surface == "Asphalt"

    duplicate_id = replace(original, components=(*original.components, component))
    rejected = validate_environment_manifest(replace(manifest, objects=(duplicate_id, *manifest.objects[1:])))
    assert rejected.rejection_reason == "environment_substrate_duplicate_component"


def test_environment_binding_reads_actual_effective_occurrence_and_hides_consumer():
    from dataclasses import dataclass

    from echelon_forge_sdk.composition.declarations import DeclarationKey
    from python.scenario.environment_substrate._resource_index import _ResourceIndex

    @dataclass(frozen=True)
    class Record:
        id: str
        label: str

    before = Record("same", "first")
    after = Record("same", "last")
    consumer = DeclarationKey("environment.test_document", "doc", "1")
    for first, expected in ((True, before), (False, after)):
        index = _ResourceIndex(
            (before, after), kind="test", id_field="id", first=first, consumer=consumer,
        )
        assert tuple(index) == ("same",)
        assert len(index) == 1
        assert index.bind("same", slot="refs[0]") is expected
        assert index.bind("missing", slot="refs[1]") is None
        assert index.bind("same", slot="refs[2]") is expected
        assert index.get("doc") is None
    empty = _ResourceIndex((), kind="test", id_field="id", consumer=consumer)
    assert not empty
    assert empty.bind("same", slot="refs[0]") is None
