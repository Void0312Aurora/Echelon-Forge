"""Selected authored neutral environment inspection using actual owner production."""
from __future__ import annotations

from dataclasses import FrozenInstanceError, replace
import json

import pytest

from echelon_forge_sdk.client.transport import EmbeddedConsumerTransport
from echelon_forge_sdk.composition.byte_facts import raw_sha256
from echelon_forge_sdk.composition.declarations import ContentPin
from echelon_forge_sdk.composition.identity import encode_ascii_finite_json_bytes
from echelon_forge_sdk.composition.values import thaw_json_value
from echelon_forge_sdk.contracts.consumer_bytes import PinnedByteSelection
from echelon_forge_sdk.contracts.consumer_environment import (
    STATIC_ENVIRONMENT_PROJECTION,
    StaticEnvironmentProjectionSelection,
    StaticEnvironmentRegionExtent,
    StaticProjectedSurfaceZone,
)
from echelon_forge_sdk.contracts.consumer_host import ConsumerRefusal, ConsumerRefusalReason, SelectedReadService
from python.scenario.environment_substrate import consumer_environment
from python.scenario.environment_substrate.consumer_environment import StaticEnvironmentProjectionConsumerService
from python.scenario.environment_substrate.manifest import (
    EnvironmentBranchMembership, EnvironmentComponent, EnvironmentGenerationMetadata,
    EnvironmentGeometry, EnvironmentManifest, EnvironmentObject, EnvironmentProjectionProfile, EnvironmentRegionExtent,
)
from python.scenario.environment_substrate.projection_setup import build_world_zone_projection_setup_payload
from python.scenario.environment_substrate.validation import validate_environment_manifest
from python.simulation.consumer_host import EmbeddedReadHost

from tests.runtime.bindings.consumer_passive_owner_fixtures import selected_environment_projection

PROFILE = "garden-rectangle-v1"


def _pin(raw):
    return PinnedByteSelection(ContentPin("raw-file-sha256.v1", raw_sha256(raw)), len(raw))


def _fixture(*, empty=False):
    return selected_environment_projection(empty=empty)


def _service(selection, source, *, contract=STATIC_ENVIRONMENT_PROJECTION, source_budget=65536, product_budget=65536):
    return StaticEnvironmentProjectionConsumerService(
        selection, source, contract=contract, max_source_bytes=source_budget, max_product_bytes=product_budget,
    )


def _refused(service, reason=ConsumerRefusalReason.OWNER_REFUSED):
    with pytest.raises(ConsumerRefusal) as exc:
        service.read()
    assert exc.value.reason is reason
    return exc.value.diagnostic


def test_actual_owner_surface_projection_preserves_exact_independent_source_and_product_pins():
    manifest, product, selection, raw, product_bytes = _fixture()
    service = _service(selection, raw)
    assert isinstance(service, SelectedReadService)
    result = service.read()
    assert result.selection == selection
    assert result.source_bytes == raw and result.setup_bytes == product_bytes
    assert selection.source.matches(result.source_bytes) and selection.expected_setup_product.matches(result.setup_bytes)
    assert result.target == product.target == "world_zone_definition"
    assert result.source_schema_version == manifest.schema_version and result.source_contract_version == manifest.contract_version
    assert result.setup_contract_version == product.contract_version
    assert result.region_extent == StaticEnvironmentRegionExtent(0.0, 0.0, 20.0, 20.0)
    assert len(result.zones) == 1
    row = result.zones[0]
    assert type(row) is StaticProjectedSurfaceZone
    assert row.source_object_id == "garden:plot"
    assert (row.x, row.y, row.width, row.length, row.heading, row.surface) == (4.0, 5.0, 2.5, 3.5, 0.0, "SoftDirt")
    assert thaw_json_value(row.source_evidence) == product.zone_evidence[0]
    assert thaw_json_value(result.projection_evidence) == product.projection_evidence
    assert result.projection_evidence["no_held_capability_release"] is True
    assert not hasattr(result, "world_ref") and not hasattr(row, "live_surface")
    with pytest.raises(FrozenInstanceError):
        row.x = 99.0
    with pytest.raises(TypeError):
        row.source_evidence["object_provenance"]["notes"][1]["sample"] = 2
    service.close()
    service.close()
    _refused(service, ConsumerRefusalReason.LOCAL_ACCESS_CLOSED)
    assert result.setup_bytes == product_bytes


def test_known_empty_selected_projection_is_not_missing_actual_environment():
    _, payload, selection, raw, _ = _fixture(empty=True)
    result = _service(selection, raw).read()
    assert result.zones == () and payload.zones == ()
    assert result.projection_evidence["source_object_ids"] == ()
    assert result.projection_evidence["no_held_capability_release"] is True


@pytest.mark.parametrize("damage", ["source_pin", "source_size", "product_pin", "product_size", "manifest", "profile", "frame", "source_budget", "product_budget"])
def test_independent_exact_selection_and_local_byte_budgets_fail_closed(damage):
    _, _, selection, raw, product_bytes = _fixture()
    options = {}
    if damage == "source_pin":
        selection = replace(selection, source=_pin(raw + b" "))
    elif damage == "source_size":
        selection = replace(selection, source=replace(selection.source, size_bytes=len(raw) + 1))
    elif damage == "product_pin":
        selection = replace(selection, expected_setup_product=_pin(b"other expected product"))
    elif damage == "product_size":
        selection = replace(selection, expected_setup_product=replace(selection.expected_setup_product, size_bytes=len(product_bytes) + 1))
    elif damage == "manifest":
        selection = replace(selection, manifest_id="other:manifest")
    elif damage == "profile":
        selection = replace(selection, profile_id="other-profile")
    elif damage == "frame":
        selection = replace(selection, coordinate_frame="other-frame")
    elif damage == "source_budget":
        options["source_budget"] = len(raw) - 1
    elif damage == "product_budget":
        options["product_budget"] = len(product_bytes) - 1
    _refused(_service(selection, raw, **options))


@pytest.mark.parametrize("damage,expected", [
    ("missing_field", "exact complete"), ("extra_field", "unexpected keyword"), ("coercion", "exact complete"),
    ("duplicate", "duplicate"), ("malformed_utf8", "utf-8"), ("nonfinite", "not JSON compliant"),
    ("schema", "identity/profile"), ("contract", "identity/profile"), ("frame", "identity/profile"),
    ("target", "environment_substrate_unsupported_target_field"),
    ("nonrect", "environment_substrate_unsupported_geometry"), ("missing_surface", "environment_substrate_missing_required_component_attribute"),
    ("unknown_surface", "environment_substrate_unknown_surface"), ("invalid_surface", "environment_substrate_projection_invalid_surface_code"),
    ("rich_drop", "environment_substrate_projection_derived_product_forbidden"),
    ("unknown_branch", "environment_substrate_unknown_branch"),
])
def test_malformed_metadata_and_actual_owner_projection_refusal(damage, expected):
    manifest, _, selection, original, _ = _fixture()
    payload = manifest.to_metadata()
    if damage == "missing_field":
        del payload["capability_claims"]
    elif damage == "extra_field":
        payload["unexpected"] = True
    elif damage == "coercion":
        payload["region_extent"]["min_x"] = False
    elif damage == "schema":
        payload["schema_version"] = "2"
    elif damage == "contract":
        payload["contract_version"] = "foreign-version"
    elif damage == "frame":
        payload["coordinate_frame"] = "other-frame"
        selection = replace(selection, coordinate_frame="other-frame")
    elif damage == "target":
        payload["projection_profiles"][0]["target"] = "world_wind_assignment"
    elif damage == "nonrect":
        payload["objects"][0]["geometry"]["geometry_type"] = "polygon"
    elif damage == "missing_surface":
        payload["objects"][0]["components"][0]["attributes"] = {}
    elif damage == "unknown_surface":
        payload["objects"][0]["components"][0]["attributes"]["surface"] = "not-mapped"
    elif damage == "invalid_surface":
        payload["projection_profiles"][0]["surface_code_mapping"]["SoftDirt"] = "not-supported-code"
    elif damage == "rich_drop":
        payload["objects"][0]["properties"]["display_note"] = "extra"
    elif damage == "unknown_branch":
        payload["objects"][0]["branch_membership"][0]["branch_id"] = "unknown"
    elif damage == "nonfinite":
        payload["objects"][0]["geometry"]["coordinates"]["x"] = float("nan")
    raw = json.dumps(payload).encode()
    if damage == "duplicate":
        raw = b'{"schema_version":"1",' + original[1:]
    elif damage == "malformed_utf8":
        raw = b"\xff"
    diagnostic = _refused(_service(replace(selection, source=_pin(raw)), raw))
    assert expected.lower() in diagnostic.lower()


@pytest.mark.parametrize("bad_field,bad_value,reason", [
    ("properties", [], "environment_substrate_invalid_object_properties"),
    ("properties", None, "environment_substrate_invalid_object_properties"),
    ("provenance", [], "environment_substrate_invalid_object_provenance"),
    ("provenance", "not a record", "environment_substrate_invalid_object_provenance"),
    ("component_attributes", ["surface"], "environment_substrate_invalid_component_attributes"),
    ("component_attributes", [], "environment_substrate_invalid_component_attributes"),
    ("geometry_coordinates", [], "environment_substrate_unsupported_geometry"),
    ("relationships", ["not a record"], "environment_substrate_invalid_relationship_records"),
    ("validation_evidence", [[]], "environment_substrate_invalid_validation_evidence_records"),
])
def test_roundtrip_exact_wrong_metadata_collection_shapes_refuse_at_owner_and_selected_host(
    bad_field, bad_value, reason,
):
    manifest, _, selection, _, _ = _fixture()
    raw_metadata = manifest.to_metadata()
    if bad_field == "component_attributes":
        raw_metadata["objects"][0]["components"][0]["attributes"] = bad_value
    elif bad_field == "geometry_coordinates":
        raw_metadata["objects"][0]["geometry"]["coordinates"] = bad_value
    elif bad_field in ("properties", "provenance"):
        raw_metadata["objects"][0][bad_field] = bad_value
    else:
        raw_metadata[bad_field] = bad_value

    # The owner's constructor intentionally preserves these JSON-like values.
    # The complete metadata roundtrip alone cannot establish field admission.
    malformed = EnvironmentManifest(**raw_metadata)
    assert encode_ascii_finite_json_bytes(malformed.to_metadata()) == encode_ascii_finite_json_bytes(raw_metadata)
    validation = validate_environment_manifest(malformed)
    assert not validation.valid and validation.fail_closed
    assert validation.rejection_reason == reason
    owner = build_world_zone_projection_setup_payload(malformed, profile_id=PROFILE)
    assert not owner.valid and owner.fail_closed and owner.payload is None
    assert owner.rejection_reason == reason

    # An exact independently selected source pin cannot bypass actual
    # validation, and the adapter cannot return a misleading setup product.
    selected_bytes = json.dumps(raw_metadata, ensure_ascii=False).encode("utf-8")
    selected = replace(selection, source=_pin(selected_bytes))
    adapter = _service(selected, selected_bytes)
    assert reason in _refused(adapter)
    host = EmbeddedReadHost(STATIC_ENVIRONMENT_PROJECTION, lambda: adapter)
    try:
        with pytest.raises(ConsumerRefusal) as exc:
            host.attach(STATIC_ENVIRONMENT_PROJECTION)
        assert exc.value.reason is ConsumerRefusalReason.OWNER_REFUSED
        assert reason in exc.value.diagnostic
        assert adapter.closed and not host.closed
    finally:
        host.close()


def test_valid_opaque_metadata_records_remain_preserved_without_semantic_claim():
    manifest, _, selection, _, expected_product = _fixture()
    metadata = manifest.to_metadata()
    # This gate only enforces opaque record shape, not a relationship/evidence
    # interpretation or authoritative provenance.
    metadata["relationships"] = [{"record": "garden note", "values": [0, False, []]}]
    metadata["validation_evidence"] = [{"declared": {"details": ["local note", {}]}}]
    authored = EnvironmentManifest(**metadata)
    assert validate_environment_manifest(authored).valid
    owner = build_world_zone_projection_setup_payload(authored, profile_id=PROFILE)
    assert owner.valid and owner.payload is not None
    assert encode_ascii_finite_json_bytes(owner.payload.to_metadata()) == expected_product
    selected_bytes = json.dumps(authored.to_metadata(), ensure_ascii=False).encode("utf-8")
    reading = _service(replace(selection, source=_pin(selected_bytes)), selected_bytes).read()
    assert reading.source_bytes == selected_bytes and reading.setup_bytes == expected_product


def test_actual_embedded_host_exact_route_and_local_close_without_owner_write():
    _, _, selection, raw, product = _fixture()
    host = EmbeddedReadHost(STATIC_ENVIRONMENT_PROJECTION, lambda: _service(selection, raw))
    first = EmbeddedConsumerTransport().connect(host)
    second = EmbeddedConsumerTransport().connect(host)

    def route(connection):
        session = connection.host.attach(STATIC_ENVIRONMENT_PROJECTION)
        return session.service(STATIC_ENVIRONMENT_PROJECTION.family, contract_ref=STATIC_ENVIRONMENT_PROJECTION.contract_ref,
                               contract_version=STATIC_ENVIRONMENT_PROJECTION.contract_version)

    a, b = route(first), route(second)
    reading = a.read()
    assert reading.setup_bytes == product
    first.close()
    assert a.closed and not b.closed and not host.closed
    _refused(a, ConsumerRefusalReason.LOCAL_ACCESS_CLOSED)
    assert b.read() == reading
    host.close()
    assert b.closed
    second.close()
    wrong = replace(STATIC_ENVIRONMENT_PROJECTION, contract_version="unsupported")
    with pytest.raises(ConsumerRefusal) as exc:
        _service(selection, raw, contract=wrong)
    assert exc.value.reason is ConsumerRefusalReason.UNSUPPORTED_CONTRACT


def test_unexpected_owner_failure_remains_observable(monkeypatch):
    _, _, selection, raw, _ = _fixture()

    def broken_owner(*args, **kwargs):
        raise RuntimeError("unexpected owner failure")

    monkeypatch.setattr(consumer_environment, "build_world_zone_projection_setup_payload", broken_owner)
    with pytest.raises(RuntimeError, match="unexpected owner failure"):
        _service(selection, raw).read()


def test_actual_projection_product_budget_rechecks_emitted_bytes():
    _, _, selection, raw, _ = _fixture()
    # A caller cannot bypass the bound by supplying a false tiny expected size.
    selection = replace(selection, expected_setup_product=_pin(b"x"))
    assert "setup exceeds local byte budget" in _refused(_service(selection, raw, product_budget=1))


def test_projection_keeps_actual_owner_conversion_without_rewriting_selected_source():
    manifest, _, selection, _, _ = _fixture()
    metadata = manifest.to_metadata()
    coordinates = metadata["objects"][0]["geometry"]["coordinates"]
    coordinates["x"] = "4.0"
    del coordinates["heading"]
    authored = EnvironmentManifest(**metadata)
    real = build_world_zone_projection_setup_payload(authored, profile_id=PROFILE)
    assert real.valid and real.payload is not None
    raw = json.dumps(authored.to_metadata(), ensure_ascii=False).encode("utf-8")
    product = encode_ascii_finite_json_bytes(real.payload.to_metadata())
    selected = replace(selection, source=_pin(raw), expected_setup_product=_pin(product))
    read = _service(selected, raw).read()
    assert read.source_bytes == raw and read.setup_bytes == product
    assert read.zones[0].x == real.payload.zones[0]["x"] == 4.0
    assert read.zones[0].heading == real.payload.zones[0]["heading"] == 0.0
