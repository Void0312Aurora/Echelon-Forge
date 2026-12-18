"""Independent benign serialized document ingress controls (no producer oracle)."""
from __future__ import annotations

import hashlib
import json
from copy import deepcopy

import pytest

from python.scenario.environment_substrate.scenario_ingestion import ingest_projection_setup_payloads_into_scenario


def _payload(names=("garden", "orchard"), source_ids=("item-a", "item-b")):
    return {
        "contract_version": "environment_substrate.g0_l.projection_setup.v1",
        "target": "world_zone_definition",
        "no_held_capability_release": True,
        "manifest_id": "fixture-manifest",
        "profile_id": "fixture-profile",
        "zones": [
            {"name": name, "x": "0", "y": False, "width": 2, "length": 3,
             "heading": 0, "surface": "SoftDirt"} for name in names
        ],
        "zone_evidence": [
            {"target": "world_zone_definition", "profile_id": "fixture-profile",
             "no_held_capability_release": True, "source_object_id": source,
             "source_manifest_id": "fixture-manifest"} for source in source_ids
        ],
        "projection_evidence": {
            "target": "world_zone_definition", "no_held_capability_release": True,
            "source_object_ids": list(source_ids), "dropped_attributes": [],
        },
    }


def _scenario(payloads, *, existing=()):
    return {"environment": {"zones": list(existing), "environment_substrate": {
        "projection_setup_payloads": list(payloads),
    }}}


def test_serialized_ingress_preserves_append_order_repeated_source_and_digest():
    payload = _payload(source_ids=("same-item", "same-item"))
    payload["zone_evidence"][0]["source_manifest_id"] = " fixture-manifest "
    raw = _scenario([payload], existing=[{"name": "already"}, {"name": "already"}, {"name": False}])
    before = deepcopy(raw)
    result = ingest_projection_setup_payloads_into_scenario(raw)
    assert result.valid, result.errors
    assert raw == before
    env = result.scenario_data["environment"]
    assert [z["name"] for z in env["zones"]] == ["already", "already", False, "garden", "orchard"]
    assert type(env["zones"][-1]["y"]) is float
    metadata = env["environment_substrate"]
    assert "projection_setup_payloads" not in metadata
    evidence = metadata["projection_ingestion_evidence"][0]
    assert evidence["source_object_ids"] == ["same-item", "same-item"]
    digest = hashlib.sha256(json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False,
    ).encode("utf-8")).hexdigest()
    assert evidence["payload_digest_sha256"] == digest


@pytest.mark.parametrize("case,expected", [
    ("source-order", "source IDs do not match zones"),
    ("manifest-mismatch", "source manifest evidence mismatch"),
    ("order-before-manifest", "source IDs do not match zones"),
    ("empty-manifest", "source manifest evidence mismatch"),
])
def test_serialized_source_evidence_retains_exact_rejection_phase(case, expected):
    payload = _payload()
    if case in {"source-order", "order-before-manifest"}:
        payload["projection_evidence"]["source_object_ids"].reverse()
    if case in {"manifest-mismatch", "order-before-manifest"}:
        payload["zone_evidence"][-1]["source_manifest_id"] = "other-manifest"
    if case == "empty-manifest":
        payload["manifest_id"] = ""
    result = ingest_projection_setup_payloads_into_scenario(_scenario([payload]))
    assert not result.valid and result.fail_closed
    assert result.rejection_reason == "environment_substrate_projection_ingestion_evidence_required"
    message = f"payload 0 projection evidence {expected}" if expected.startswith("source IDs") else f"payload 0 {expected}"
    assert result.errors == (message,)


@pytest.mark.parametrize("case", ["existing", "within", "across"])
def test_serialized_zone_conflict_owner_error_and_no_partial_publish(case):
    payload = _payload()
    existing = []
    payloads = [payload]
    if case == "existing":
        existing = [{"name": " garden "}]
    elif case == "within":
        payload["zones"][-1]["name"] = "garden"
    else:
        payloads.append(_payload(("garden",), ("item-c",)))
    raw = _scenario(payloads, existing=existing)
    before = deepcopy(raw)
    result = ingest_projection_setup_payloads_into_scenario(raw)
    assert not result.valid and result.fail_closed
    assert result.rejection_reason == "environment_substrate_projection_ingestion_zone_name_conflict"
    assert result.errors == ("projection zone 'garden' conflicts with an existing zone",)
    assert result.scenario_data is None and raw == before


def test_serialized_payload_validation_precedes_zone_conflict():
    payload = _payload()
    payload["zones"][-1]["width"] = 0
    result = ingest_projection_setup_payloads_into_scenario(_scenario([payload], existing=[{"name": "garden"}]))
    assert result.rejection_reason == "environment_substrate_projection_ingestion_zone_invalid"
    assert "positive dimensions" in result.errors[0]


@pytest.mark.parametrize(("payload_profile", "evidence_profile", "metadata_profile"), [
    (" fixture-profile ", " fixture-profile ", "fixture-profile"),
    ("", "", ""),
    ("\u00e9", "\u00e9", "\u00e9"),
    (None, None, ""),
    (True, 1, "True"),
    ([1], [True], "[1]"),
])
def test_serialized_profile_preserves_v1_admission_and_payload_digest(
    payload_profile, evidence_profile, metadata_profile,
):
    payload = _payload()
    payload["profile_id"] = payload_profile
    for evidence in payload["zone_evidence"]:
        evidence["profile_id"] = evidence_profile
    result = ingest_projection_setup_payloads_into_scenario(_scenario([payload]))

    assert result.valid, result.errors
    evidence = result.scenario_data["environment"]["environment_substrate"][
        "projection_ingestion_evidence"
    ][0]
    assert evidence["profile_id"] == metadata_profile
    assert evidence["payload_digest_sha256"] == hashlib.sha256(json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False,
    ).encode("utf-8")).hexdigest()


@pytest.mark.parametrize(("payload_profile", "evidence_profile"), [
    (" fixture-profile ", "fixture-profile"),
    ("\u00e9", "e\u0301"),
    ("1", 1),
    (None, ""),
])
def test_serialized_profile_preserves_exact_comparison_and_first_error(
    payload_profile, evidence_profile,
):
    payload = _payload()
    payload["profile_id"] = payload_profile
    for evidence in payload["zone_evidence"]:
        evidence["profile_id"] = payload_profile
    evidence = payload["zone_evidence"][0]
    evidence["profile_id"] = evidence_profile
    # All these later failures must remain subordinate to the first profile
    # mismatch, even though the manifest references bind as a batch.
    evidence["no_held_capability_release"] = False
    payload["zones"][1]["width"] = 0
    payload["projection_evidence"]["source_object_ids"].reverse()
    raw = _scenario([payload])
    before = deepcopy(raw)
    result = ingest_projection_setup_payloads_into_scenario(raw)

    assert not result.valid and result.fail_closed
    assert result.rejection_reason == "environment_substrate_projection_ingestion_evidence_required"
    assert result.errors == ("payload 0 zone 0 profile evidence mismatch",)
    assert result.scenario_data is None and raw == before
