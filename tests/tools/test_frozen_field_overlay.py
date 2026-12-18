"""Retain the former producer's assertions over the immutable checked-in output."""

from __future__ import annotations

from tests.scenario.frozen_arnis_fixture_evidence import verify_frozen_population


def test_field_overlay_preserves_plain_map_semantics_without_runtime_claims() -> None:
    payload = verify_frozen_population("eastern_plain_infantry_phase1").json("field_overlay.json")

    assert payload["contract_version"] == "field_overlay.v1"
    assert payload["profile_id"] == "eastern_plain_infantry_phase1"
    assert payload["source"]["synthetic"] is True
    assert payload["source"]["path"] == "osm_extract_synthetic.json"
    assert payload["summary"]["counts_by_kind"] == {
        "bridge_crossing": 1,
        "farmland_area": 4,
        "river_corridor": 2,
        "settlement_anchor": 2,
        "settlement_structure": 4,
        "tree_line": 3,
    }
    assert payload["evidence"] == {
        "metadata_only": True,
        "no_runtime_setup_application": True,
        "no_movement_release": True,
        "no_passability_release": True,
        "no_los_cover_release": True,
        "no_fire_control_release": True,
    }
    for entry in payload["entries"]:
        assert entry["evidence"]["metadata_only"] is True
        assert entry["evidence"]["no_passability_release"] is True
        assert entry["geometry"]["geometry_type"] in {"point", "line", "polygon"}


def test_field_overlay_matches_frozen_original_bytes() -> None:
    # Frozen amendment population pin, independent of parsing or the retired producer.
    snapshot = verify_frozen_population("eastern_plain_infantry_phase1").snapshots["field_overlay.json"]
    assert (snapshot.sha256, snapshot.size) == (
        "f116c7c2c405f17be00fe87686c4ab969e76a71f0569ffa710e4c69a4a1714fd",
        18056,
    )
