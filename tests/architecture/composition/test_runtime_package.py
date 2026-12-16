"""Pure Runtime package replacement of the former Cordis package contract."""
from __future__ import annotations

import copy
import json
from pathlib import Path

import jsonschema
import pytest

from python.composition.values import thaw_json_value
from python.simulation.composition import package, projection

ROOT = Path(__file__).resolve().parents[3]
RESOURCES = ROOT / "python/simulation/composition"


def _json_bytes(value: object) -> bytes:
    return (json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")


def _inputs() -> dict:
    def read(relative: str) -> tuple[bytes, dict]:
        raw = (RESOURCES / relative).read_bytes()
        return raw, package.parse_runtime_package_json(raw)

    descriptor_raw, descriptor = read(package.DEFAULT_DESCRIPTOR_PATH)
    profile_raw, profile = read(package.PROFILE_DEFINITION_PATH)
    bundle_raw, bundle = read(package.PROFILE_BUNDLE_PATH)
    overlay_raw, overlay = read(package.DEFAULT_OVERLAY_PATH)
    return {
        "descriptor": descriptor, "descriptor_bytes": descriptor_raw,
        "profile": profile, "profile_definition_bytes": profile_raw,
        "profile_bundle": bundle, "profile_bundle_bytes": bundle_raw,
        "overlays": [{"overlay": overlay, "bytes": overlay_raw}],
    }


def _seal_descriptor(value: dict) -> None:
    value["descriptor_bytes"] = _json_bytes(value["descriptor"])


def _seal_overlay(value: dict, index: int = 0) -> None:
    row = value["overlays"][index]
    row["bytes"] = _json_bytes(row["overlay"])
    value["descriptor"]["overlays"][index]["sha256"] = package.raw_sha256(row["bytes"])
    _seal_descriptor(value)


def _seal_profile(value: dict) -> None:
    value["profile_definition_bytes"] = _json_bytes(value["profile"])
    profile_id = value["descriptor"]["profile"]["definition_dependency_id"]
    row = next(row for row in value["descriptor"]["dependencies"] if row["dependency_id"] == profile_id)
    row["sha256"] = package.raw_sha256(value["profile_definition_bytes"])
    _seal_descriptor(value)


def _seal_bundle(value: dict) -> None:
    value["profile_bundle_bytes"] = _json_bytes(value["profile_bundle"])
    bundle_id = value["descriptor"]["profile"]["bundle_dependency_id"]
    row = next(row for row in value["descriptor"]["dependencies"] if row["dependency_id"] == bundle_id)
    row["sha256"] = package.raw_sha256(value["profile_bundle_bytes"])
    _seal_descriptor(value)


def _append_overlay(value: dict, overlay: dict) -> None:
    raw = _json_bytes(overlay)
    value["overlays"].append({"overlay": overlay, "bytes": raw})
    value["descriptor"]["overlays"].append({
        "overlay_id": overlay["overlay_id"], "path": "overlays/other.json",
        "required": True, "requires": ["profile.bundle"], "sha256": package.raw_sha256(raw),
    })
    _seal_descriptor(value)


def _artifact_inputs() -> dict[str, bytes]:
    return {key: (ROOT / path).read_bytes() for key, path in package.BUNDLE_ARTIFACT_PATHS.items()}


@pytest.mark.static_check
def test_package_resources_are_derived_schema_valid_and_raw_pinned() -> None:
    artifacts = _artifact_inputs()
    products = package.default_package_products(artifacts)
    assert set(products) == {
        package.DEFAULT_DESCRIPTOR_PATH, package.PROFILE_DEFINITION_PATH, package.PROFILE_BUNDLE_PATH,
        package.DEFAULT_OVERLAY_PATH, package.PACKAGE_SCHEMA_PATH, package.OVERLAY_SCHEMA_PATH,
    }
    for relative, raw in products.items():
        assert raw == (RESOURCES / relative).read_bytes()
    inputs = _inputs()
    jsonschema.Draft202012Validator.check_schema(package.package_schema())
    jsonschema.Draft202012Validator.check_schema(package.configuration_overlay_schema())
    jsonschema.validate(inputs["descriptor"], package.package_schema())
    jsonschema.validate(inputs["overlays"][0]["overlay"], package.configuration_overlay_schema())
    bundle = inputs["profile_bundle"]
    for key, raw in artifacts.items():
        assert bundle["artifacts"][key] == {
            "path": package.BUNDLE_ARTIFACT_PATHS[key], "sha256": package.raw_sha256(raw),
        }


def test_resource_generation_uses_actual_upstream_artifact_bytes() -> None:
    artifacts = _artifact_inputs()
    before = package.default_package_products(artifacts)
    artifacts["catalog_lock"] += b"\n"
    after = package.default_package_products(artifacts)
    assert before[package.PROFILE_DEFINITION_PATH] == after[package.PROFILE_DEFINITION_PATH]
    assert before[package.DEFAULT_OVERLAY_PATH] == after[package.DEFAULT_OVERLAY_PATH]
    assert before[package.PACKAGE_SCHEMA_PATH] == after[package.PACKAGE_SCHEMA_PATH]
    assert before[package.PROFILE_BUNDLE_PATH] != after[package.PROFILE_BUNDLE_PATH]
    assert before[package.DEFAULT_DESCRIPTOR_PATH] != after[package.DEFAULT_DESCRIPTOR_PATH]
    bundle = package.parse_runtime_package_json(after[package.PROFILE_BUNDLE_PATH])
    assert bundle["artifacts"]["catalog_lock"]["sha256"] == package.raw_sha256(artifacts["catalog_lock"])
    descriptor = package.parse_runtime_package_json(after[package.DEFAULT_DESCRIPTOR_PATH])
    bundle_dep = next(dep for dep in descriptor["dependencies"] if dep["dependency_id"] == "profile.bundle")
    assert bundle_dep["sha256"] == package.raw_sha256(after[package.PROFILE_BUNDLE_PATH])


def test_resolved_package_deterministic_and_request_unchanged() -> None:
    inputs = _inputs()
    original = package.resolve_runtime_package(**inputs)
    package.validate_resolved_package(original)
    assert original["descriptor"]["package_id"] == "builtin.default_compatibility.package"
    assert original["dependency_graph"]["order"] == (
        "profile.definition", "profile.bundle", "builtin.default_compatibility.overlay.default",
    )
    assert original["profile_definition_sha256"] == package.raw_sha256(inputs["profile_definition_bytes"])
    assert original["profile_bundle_sha256"] == package.raw_sha256(inputs["profile_bundle_bytes"])
    assert thaw_json_value(original["effective_profile"]) == inputs["profile"]
    fixture = ROOT / "tests/architecture/composition/fixtures/default_runtime_composition_request.v1.json"
    request = package.lower_default_profile(original["effective_profile"])
    assert _json_bytes(request) == fixture.read_bytes()
    assert projection.validate_request(request) == []
    assert original == package.resolve_runtime_package(**_inputs())
    # Only the raw descriptor identity changes when discovery order changes.
    inputs["descriptor"]["dependencies"].reverse()
    _seal_descriptor(inputs)
    reordered = package.resolve_runtime_package(**inputs)
    assert reordered["dependency_graph"] == original["dependency_graph"]
    assert reordered["descriptor_sha256"] != original["descriptor_sha256"]


def test_definitions_and_resolved_package_are_immutable_and_detached() -> None:
    inputs = _inputs()
    descriptor = package.define_runtime_package(inputs["descriptor"])
    overlay = package.define_configuration_overlay(inputs["overlays"][0]["overlay"])
    with pytest.raises(TypeError):
        descriptor["profile"]["profile_id"] = "attacker.profile"
    with pytest.raises(TypeError):
        descriptor["dependencies"][0]["requires"][0:0] = ("attacker",)
    with pytest.raises(TypeError):
        overlay["configuration_patch"]["seed"] = 999
    result = package.resolve_runtime_package(**inputs)
    with pytest.raises(TypeError):
        result["effective_profile"]["configuration"]["seed"] = 999
    with pytest.raises(TypeError):
        result["descriptor"]["profile"]["profile_id"] = "attacker.profile"
    with pytest.raises(TypeError):
        result["configuration_overlays"][0]["precedence"] = 99
    with pytest.raises(TypeError):
        result["descriptor_sha256"] = "0" * 64
    exported = thaw_json_value(result)
    exported["effective_profile"]["configuration"]["seed"] = 999
    assert result["effective_profile"]["configuration"]["seed"] == 42
    assert inputs["profile"]["configuration"]["seed"] == 42
    assert inputs["descriptor"]["profile"]["profile_id"] == "builtin.default_compatibility"
    inputs["descriptor"]["profile"]["profile_id"] = "different.profile"
    inputs["overlays"][0]["overlay"]["configuration_patch"]["seed"] = 123
    assert descriptor["profile"]["profile_id"] == "builtin.default_compatibility"
    assert overlay["configuration_patch"]["seed"] == 42
    assert result["descriptor"]["profile"]["profile_id"] == "builtin.default_compatibility"
    assert result["effective_profile"]["configuration"]["seed"] == 42


@pytest.mark.parametrize(("mutation", "diagnostic"), [
    ("missing", "dependency is missing"),
    ("cycle", "dependency cycle"),
    ("duplicate", "contains a duplicate"),
    ("extra", "unverified artifact dependencies"),
    ("npm", "unsupported fields"),
    ("unverified_id", "profile dependency is missing"),
])
def test_graph_rejects_invalid_or_unverified_dependencies(mutation: str, diagnostic: str) -> None:
    inputs = _inputs()
    descriptor = inputs["descriptor"]
    definition = next(dep for dep in descriptor["dependencies"] if dep["dependency_id"] == "profile.definition")
    bundle = next(dep for dep in descriptor["dependencies"] if dep["dependency_id"] == "profile.bundle")
    if mutation == "missing":
        definition["requires"] = ["missing.dependency"]
    elif mutation == "cycle":
        definition["requires"] = [bundle["dependency_id"]]
    elif mutation == "duplicate":
        descriptor["overlays"][0]["overlay_id"] = bundle["dependency_id"]
    elif mutation == "extra":
        descriptor["dependencies"].append({
            **definition, "dependency_id": "extra.artifact", "path": "extra.json",
        })
    elif mutation == "npm":
        descriptor["dependencies"].append({
            "dependency_id": "npm.runtime", "kind": "npm_package", "package_name": "cordis",
            "version": "4.0.0-rc.8", "requires": [],
        })
    else:
        descriptor["profile"]["definition_dependency_id"] = "missing.definition"
    _seal_descriptor(inputs)
    with pytest.raises(ValueError, match=diagnostic):
        package.resolve_runtime_package(**inputs)


@pytest.mark.parametrize("path", [
    "../out.json", "nested/../out.json", "./out.json", "a//out.json", ".",
    "/abs.json", "C:/abs.json", "a\\b.json", "a b.json", "a?b.json", "a\n.json",
])
def test_unsafe_descriptor_paths_fail_closed(path: str) -> None:
    inputs = _inputs()
    inputs["descriptor"]["dependencies"][0]["path"] = path
    _seal_descriptor(inputs)
    with pytest.raises(ValueError, match="literal relative path"):
        package.resolve_runtime_package(**inputs)


@pytest.mark.parametrize(("raw", "message"), [
    (b"\xff", "UTF-8 JSON"),
    (b"\xef\xbb\xbf{}", "UTF-8 JSON"),
    (b'{"x":1,"x":2}', "duplicate decoded object key"),
    (b'{"x":{"a":1,"\\u0061":2}}', "duplicate decoded object key"),
    (b'{"x":NaN}', "non-finite"),
    (b'{"x":1e500}', "non-finite"),
])
def test_strict_package_json_rejects_invalid_raw_inputs(raw: bytes, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        package.parse_runtime_package_json(raw)


@pytest.mark.parametrize("field", ["profile_definition_bytes", "profile_bundle_bytes", "overlay_bytes"])
def test_raw_pin_tampering_rejected_even_when_json_value_matches(field: str) -> None:
    inputs = _inputs()
    if field == "overlay_bytes":
        inputs["overlays"][0]["bytes"] += b"\n"
    else:
        inputs[field] += b"\n"
    with pytest.raises(ValueError, match="hash mismatch"):
        package.resolve_runtime_package(**inputs)


def test_descriptor_object_bytes_must_match_and_nonascii_identity_rejected() -> None:
    inputs = _inputs()
    inputs["descriptor"]["package_id"] = "different.package"
    with pytest.raises(ValueError, match="bytes do not match"):
        package.resolve_runtime_package(**inputs)
    inputs["descriptor"]["package_id"] = "builtin.默认.package"
    _seal_descriptor(inputs)
    with pytest.raises(ValueError, match="ASCII string"):
        package.resolve_runtime_package(**inputs)


@pytest.mark.parametrize(("field", "message"), [
    ("profile_id", "unsupported profile"),
    ("configuration", "unsupported profile bundle contents"),
])
def test_exact_owner_profile_preserved_even_when_resealed(field: str, message: str) -> None:
    inputs = _inputs()
    if field == "profile_id":
        inputs["profile"][field] = "unsupported.profile"
    else:
        inputs["profile"][field]["seed"] = 123
    _seal_profile(inputs)
    with pytest.raises(ValueError, match=message):
        package.resolve_runtime_package(**inputs)


@pytest.mark.parametrize(("mutation", "diagnostic"), [
    ("wrong-profile", "targets another profile"),
    ("changed-truth", "unsupported profile bundle contents"),
    ("unowned-key", "introduces an unowned key"),
    ("changed-type", "changes the type of key"),
    ("unsafe-number", "patch value is unsupported"),
    ("nonfinite", "patch value is unsupported"),
])
def test_configuration_overlay_rejects_invalid_or_unapproved_change(mutation: str, diagnostic: str) -> None:
    inputs = _inputs()
    overlay = inputs["overlays"][0]["overlay"]
    if mutation == "wrong-profile":
        overlay["target_profile"]["profile_id"] = "different.profile"
    elif mutation == "changed-truth":
        overlay["configuration_patch"]["seed"] = 999
    elif mutation == "unowned-key":
        overlay["configuration_patch"] = {"attacker_key": 1}
    elif mutation == "changed-type":
        overlay["configuration_patch"]["seed"] = True
    elif mutation == "unsafe-number":
        overlay["configuration_patch"]["seed"] = 9007199254740992
    elif mutation == "nonfinite":
        overlay["configuration_patch"]["seed"] = float("inf")
        with pytest.raises(ValueError, match=diagnostic):
            package.define_configuration_overlay(overlay)
        return
    _seal_overlay(inputs)
    with pytest.raises(ValueError, match=diagnostic):
        package.resolve_runtime_package(**inputs)


@pytest.mark.parametrize("mode", ["missing", "unexpected", "duplicate", "conflict"])
def test_overlay_reference_coverage_and_precedence_conflict(mode: str) -> None:
    inputs = _inputs()
    if mode == "missing":
        inputs["overlays"] = []
        diagnostic = "required configuration overlay is missing"
    elif mode == "duplicate":
        inputs["overlays"].append(copy.deepcopy(inputs["overlays"][0]))
        diagnostic = "resolved overlay is duplicated"
    else:
        overlay = copy.deepcopy(inputs["overlays"][0]["overlay"])
        overlay["overlay_id"] = "another.overlay"
        if mode == "unexpected":
            inputs["overlays"].append({"overlay": overlay, "bytes": _json_bytes(overlay)})
            diagnostic = "undeclared configuration overlay"
        else:
            _append_overlay(inputs, overlay)
            diagnostic = "precedence conflict"
    with pytest.raises(ValueError, match=diagnostic):
        package.resolve_runtime_package(**inputs)


def test_scalar_overlay_order_is_deterministic_and_precedence_is_owner_only() -> None:
    inputs = _inputs()
    first = copy.deepcopy(inputs["overlays"][0]["overlay"])
    second = copy.deepcopy(first)
    first["configuration_patch"] = {"seed": 99}
    first["precedence"] = 0
    second["overlay_id"] = "restore.owner.overlay"
    second["precedence"] = 1
    second["configuration_patch"] = {"seed": 42}
    effective = package.apply_configuration_overlays(inputs["profile"], [second, first])
    assert effective["configuration"]["seed"] == 42
    # Only full original effective profile may lower.
    package.lower_default_profile(effective)


@pytest.mark.parametrize("field", ["path", "extra", "source"])
def test_unverified_profile_bundle_members_rejected(field: str) -> None:
    inputs = _inputs()
    bundle = inputs["profile_bundle"]
    if field == "path":
        bundle["artifacts"]["catalog_lock"]["path"] = "../elsewhere.json"
        message = "literal relative path"
    elif field == "extra":
        bundle["artifacts"]["extra"] = bundle["artifacts"]["catalog_lock"]
        message = "unsupported fields"
    else:
        bundle["artifact_source"] = "external_provider"
        message = "artifact source is unsupported"
    _seal_bundle(inputs)
    with pytest.raises(ValueError, match=message):
        package.resolve_runtime_package(**inputs)


@pytest.mark.parametrize("field", ["graph", "summary", "profile-pin", "bundle", "profile"])
def test_resolved_package_consistency_validator_rejects_forgery(field: str) -> None:
    resolved = thaw_json_value(package.resolve_runtime_package(**_inputs()))
    if field == "graph":
        resolved["dependency_graph"]["order"].reverse()
    elif field == "summary":
        resolved["configuration_overlays"][0]["sha256"] = "0" * 64
    elif field == "profile-pin":
        resolved["profile_definition_sha256"] = "0" * 64
    elif field == "bundle":
        resolved["profile_bundle"]["profile_version"] = "9.9.9"
    else:
        resolved["effective_profile"]["configuration"]["seed"] = 999
    with pytest.raises(ValueError):
        package.validate_resolved_package(resolved)


def test_overlay_binding_returns_payload_ordinals_independent_of_discovery_order() -> None:
    inputs = _inputs()
    overlay = copy.deepcopy(inputs["overlays"][0]["overlay"])
    first = inputs["overlays"][0]
    first["overlay"]["configuration_patch"]["seed"] = 99
    _seal_overlay(inputs)
    overlay["overlay_id"] = "restore.owner.overlay"
    overlay["precedence"] = 1
    overlay["configuration_patch"]["seed"] = 42
    _append_overlay(inputs, overlay)
    expected = package.resolve_runtime_package(**inputs)
    inputs["overlays"].reverse()
    assert package.resolve_runtime_package(**inputs) == expected
    assert expected["effective_profile"]["configuration"]["seed"] == 42
    # Supplying the raw bytes of a different exact overlay cannot be repaired
    # by selecting a sibling declaration, even when both have valid digests.
    inputs["overlays"][0]["bytes"] = inputs["overlays"][1]["bytes"]
    with pytest.raises(ValueError, match="bytes do not match"):
        package.resolve_runtime_package(**inputs)
