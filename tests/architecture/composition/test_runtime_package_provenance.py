"""The neutral producer receipts bind real package resolution and input identities."""

from copy import deepcopy
import hashlib
import json
import platform
import unicodedata

from jsonschema import Draft202012Validator
import pytest

from python.composition.values import thaw_json_value
from python.simulation.composition import manifest, package, package_provenance as owner
from tests.architecture.helpers import REPO_ROOT


RESOURCE_ROOT = REPO_ROOT / "python/simulation/composition"
FIXTURES = REPO_ROOT / "tests/architecture/composition/fixtures"


def _read(path):
    raw = path.read_bytes()
    return json.loads(raw), raw


@pytest.fixture
def receipt_inputs():
    descriptor, descriptor_raw = _read(RESOURCE_ROOT / "packages/default-compatibility.package.json")
    definition, definition_raw = _read(RESOURCE_ROOT / "profiles/default-compatibility.definition.json")
    bundle, bundle_raw = _read(RESOURCE_ROOT / "profiles/default-compatibility.bundle.json")
    overlay, overlay_raw = _read(RESOURCE_ROOT / "overlays/default-compatibility.default.v1.json")
    resolved = package.resolve_runtime_package(
        descriptor=descriptor,
        descriptor_bytes=descriptor_raw,
        profile=definition,
        profile_definition_bytes=definition_raw,
        profile_bundle=bundle,
        profile_bundle_bytes=bundle_raw,
        overlays=[{"overlay": overlay, "bytes": overlay_raw}],
    )
    data = {
        "request": package.lower_default_profile(resolved["effective_profile"]),
        "catalog_lock": _read(FIXTURES / "default_admitted_catalog_lock.v1.json")[0],
        "profile_projection": _read(FIXTURES / "default_runtime_profile_projection.v1.json")[0],
        # Explicit test-only byte inputs to the pure owner. The real CLI
        # and isolated installed-consumer seam test actual repo/source bytes.
        "source_inventory": {path: ("test-only: " + path).encode() for path in owner.SOURCE_INVENTORY_PATHS},
    }
    return resolved, data


def _reseal(value, key):
    payload = {k: v for k, v in value.items() if k not in {"canonical_json", key}}
    canonical = manifest.canonical_json_bytes(payload)
    value["canonical_json"] = canonical.decode("utf-8")
    value[key] = hashlib.sha256(canonical).hexdigest()


def test_provenance_uses_actual_interpreter_and_explicit_producer_source_bytes(receipt_inputs):
    resolved, inputs = receipt_inputs
    original = (thaw_json_value(resolved), deepcopy(inputs))
    provenance = owner.build_runtime_package_provenance(resolved, **inputs)
    diagnostics = owner.build_runtime_package_diagnostics(resolved, provenance, **inputs)
    metadata = owner.build_producer_metadata(resolved, provenance, **inputs)
    assert (thaw_json_value(resolved), inputs) == original

    expected_hashes = {
        path: hashlib.sha256(raw).hexdigest() for path, raw in inputs["source_inventory"].items()
    }
    assert provenance["producer"] == {
        "package_name": "python.simulation.composition",
        "python_implementation": platform.python_implementation(),
        "python_version": platform.python_version(),
        "unicode_database_version": unicodedata.unidata_version,
        "source_inventory": expected_hashes,
        "dependency_lock": None,
    }
    assert metadata["producer"] == "python"
    assert metadata["source_inventory"] == expected_hashes
    assert metadata["dependency_lock"] is None
    assert metadata["profile_definition_sha256"] == resolved["profile_definition_sha256"]
    assert metadata["runtime_package_dependency_graph_sha256"] == resolved["dependency_graph"]["graph_sha256"]
    assert metadata["runtime_package_provenance_sha256"] == provenance["provenance_sha256"]
    assert provenance["runtime_artifacts"]["request_sha256"] == inputs["catalog_lock"]["request_sha256"]
    assert provenance["runtime_artifacts"]["lock_sha256"] == inputs["catalog_lock"]["lock_sha256"]
    assert provenance["runtime_artifacts"]["profile_projection_sha256"] == inputs["profile_projection"]["projection_sha256"]
    assert diagnostics["status"] == "ready_for_native_validation"
    assert diagnostics["summary"]["provenance_sha256"] == provenance["provenance_sha256"]
    assert diagnostics["summary"]["overlay_count"] == len(resolved["configuration_overlays"])
    assert [e["code"] for e in diagnostics["events"]] == [
        "package.descriptor.validated",
        "dependency.graph.resolved",
        "configuration.overlay.applied",
        "runtime.request_lock.bound",
        "runtime.profile_projection.bound",
        "package.provenance.sealed",
    ]
    payload = {k: v for k, v in provenance.items() if k not in {"canonical_json", "provenance_sha256"}}
    encoded = json.dumps(payload, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode()
    assert provenance["canonical_json"] == encoded.decode()
    assert provenance["provenance_sha256"] == hashlib.sha256(encoded).hexdigest()
    assert "cordis" not in json.dumps(provenance)
    assert str(RESOURCE_ROOT) not in json.dumps((provenance, diagnostics, metadata))
    owner.validate_runtime_package_provenance(resolved, provenance, **inputs)
    for schema, document in zip(owner.provenance_schemas().values(), (provenance, diagnostics, metadata)):
        Draft202012Validator.check_schema(schema)
        Draft202012Validator(schema).validate(document)


def test_provenance_detaches_admitted_package_snapshot(receipt_inputs):
    resolved, inputs = receipt_inputs
    original = thaw_json_value(resolved)
    value = owner.build_runtime_package_provenance(resolved, **inputs)
    # The raw resolver freezes its evidence; a structural export is not
    # itself raw-input proof, but yields identical receipt bytes when valid.
    assert value == owner.build_runtime_package_provenance(original, **inputs)
    with pytest.raises(TypeError):
        resolved["configuration_overlays"][0]["sha256"] = "a" * 64
    value["configuration_overlays"][0]["sha256"] = "a" * 64
    assert thaw_json_value(resolved) == original
    assert owner.build_runtime_package_provenance(resolved, **inputs)["configuration_overlays"] == original["configuration_overlays"]


@pytest.mark.parametrize("tamper", ["descriptor", "profile", "graph", "overlays", "artifact", "source", "interpreter", "lock"])
def test_resealed_provenance_substitution_is_rejected_by_both_output_builders(receipt_inputs, tamper):
    resolved, inputs = receipt_inputs
    value = owner.build_runtime_package_provenance(resolved, **inputs)
    if tamper == "descriptor":
        value["package"]["descriptor_sha256"] = "a" * 64
    elif tamper == "profile":
        value["profile"]["definition_sha256"] = "a" * 64
    elif tamper == "graph":
        value["dependency_resolution"]["order"].reverse()
    elif tamper == "overlays":
        value["configuration_overlays"][0]["sha256"] = "a" * 64
    elif tamper == "artifact":
        value["runtime_artifacts"]["request_sha256"] = "a" * 64
    elif tamper == "source":
        value["producer"]["source_inventory"][owner.SOURCE_INVENTORY_PATHS[0]] = "a" * 64
    elif tamper == "interpreter":
        value["producer"]["python_version"] += ".counterfeit"
    else:
        value["producer"]["dependency_lock"] = "a" * 64
    _reseal(value, "provenance_sha256")
    for build in (owner.build_runtime_package_diagnostics, owner.build_producer_metadata):
        with pytest.raises(ValueError, match="does not match package resolution"):
            build(resolved, value, **inputs)


def test_unsealed_provenance_is_rejected(receipt_inputs):
    resolved, inputs = receipt_inputs
    value = owner.build_runtime_package_provenance(resolved, **inputs)
    value["runtime_artifacts"]["request_sha256"] = "a" * 64
    with pytest.raises(ValueError, match="sealed identity"):
        owner.build_runtime_package_diagnostics(resolved, value, **inputs)


@pytest.mark.parametrize("kind", ["missing", "extra", "not-bytes"])
def test_producer_inventory_requires_the_declared_complete_source_set(receipt_inputs, kind):
    resolved, inputs = receipt_inputs
    first = owner.SOURCE_INVENTORY_PATHS[0]
    if kind == "missing":
        del inputs["source_inventory"][first]
    elif kind == "extra":
        inputs["source_inventory"]["outside.py"] = b"extra"
    else:
        inputs["source_inventory"][first] = "not bytes"
    with pytest.raises(ValueError, match="source inventory"):
        owner.build_runtime_package_provenance(resolved, **inputs)


def test_new_actual_source_bytes_cannot_reuse_old_provenance(receipt_inputs):
    resolved, inputs = receipt_inputs
    before = owner.build_runtime_package_provenance(resolved, **inputs)
    source = owner.SOURCE_INVENTORY_PATHS[0]
    inputs["source_inventory"][source] += b"changed"
    after = owner.build_runtime_package_provenance(resolved, **inputs)
    assert before["provenance_sha256"] != after["provenance_sha256"]
    with pytest.raises(ValueError, match="does not match package resolution"):
        owner.build_producer_metadata(resolved, before, **inputs)


@pytest.mark.parametrize("tamper", ["request", "lock", "projection"])
def test_receipt_requires_real_request_lock_projection_binding(receipt_inputs, tamper):
    resolved, inputs = receipt_inputs
    if tamper == "request":
        inputs["request"]["configuration"]["seed"] += 1
    elif tamper == "lock":
        inputs["catalog_lock"]["request_sha256"] = "a" * 64
        _reseal(inputs["catalog_lock"], "lock_sha256")
    else:
        inputs["profile_projection"]["lock_sha256"] = "a" * 64
        _reseal(inputs["profile_projection"], "projection_sha256")
    with pytest.raises(ValueError, match="runtime package provenance"):
        owner.build_runtime_package_provenance(resolved, **inputs)


def test_neutral_schema_files_are_fresh_and_detached():
    for name, schema in owner.provenance_schemas().items():
        path = RESOURCE_ROOT / "contracts" / name
        assert path.read_bytes() == manifest.pretty_json_text(schema).encode("utf-8")
        Draft202012Validator.check_schema(schema)
    schemas = owner.provenance_schemas()
    schemas["runtime_package_provenance.v1.schema.json"]["properties"].clear()
    assert owner.runtime_package_provenance_schema()["properties"]


@pytest.mark.parametrize("kind", ["provenance", "diagnostics", "metadata"])
def test_emitted_receipt_root_fields_must_match_owner_declaration(receipt_inputs, monkeypatch, kind):
    resolved, inputs = receipt_inputs
    provenance = owner.build_runtime_package_provenance(resolved, **inputs)
    schema_name, build, args = {
        "provenance": ("runtime_package_provenance_schema", owner.build_runtime_package_provenance, (resolved,)),
        "diagnostics": ("runtime_package_diagnostics_schema", owner.build_runtime_package_diagnostics, (resolved, provenance)),
        "metadata": ("runtime_package_producer_metadata_schema", owner.build_producer_metadata, (resolved, provenance)),
    }[kind]
    schema = getattr(owner, schema_name)

    def add_declared_field():
        changed = schema()
        changed["properties"]["new_field"] = {"type": "string"}
        changed["required"].append("new_field")
        return changed

    monkeypatch.setattr(owner, schema_name, add_declared_field)
    with pytest.raises(ValueError, match="emitted fields differ from its declaration"):
        build(*args, **inputs)
