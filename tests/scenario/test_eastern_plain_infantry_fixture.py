from __future__ import annotations

from tests.scenario.frozen_arnis_fixture_evidence import verify_frozen_population
from tests.scenario.frozen_field_acceptance_evidence import evaluate_frozen_field_map


def test_eastern_plain_fixture_identity_and_feature_counts_match_original_request() -> None:
    evidence = verify_frozen_population("eastern_plain_infantry_phase1")
    descriptor = evidence.snapshots["expected/bundle.json"]
    request = evidence.json("request.json")
    assert descriptor.sha256 == "eea7c8bcb37baa31ede236276b390fb01657c3cb8b1564e30467ac83d51f51e2"
    assert request["expected"]["bundle_manifest_sha256"] == descriptor.sha256
    assert len(evidence.json("expected/vectors/roads.cmo.json")["features"]) == 5
    assert len(evidence.json("expected/vectors/hydrology.cmo.json")["features"]) == 2
    assert len(evidence.json("expected/vectors/buildings.cmo.json")["features"]) == 4
    assert request["expected"]["feature_counts"] == {"roads": 5, "hydrology": 2, "buildings": 4}


def test_eastern_plain_fixture_retains_metadata_overlay_and_acceptance_report() -> None:
    evidence = verify_frozen_population("eastern_plain_infantry_phase1")
    overlay = evidence.json("field_overlay.json")
    report = evidence.json("field_acceptance.json")
    assert overlay["contract_version"] == "field_overlay.v1"
    assert overlay["evidence"]["metadata_only"] is True
    assert report == evaluate_frozen_field_map()
    assert report["valid"] is True
    assert report["evidence"]["no_passability_release"] is True
