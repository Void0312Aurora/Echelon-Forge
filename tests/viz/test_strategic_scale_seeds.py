"""Geodetic scene anchors and unit echelon inference."""

from __future__ import annotations

from pathlib import Path

import pytest

from examples.viz.runtime.scene_geometry import load_scene_geometry_payload
from examples.viz.runtime.unit_semantics import infer_echelon


REPO_ROOT = Path(__file__).resolve().parents[2]
CHICAGO_BUNDLE = (
    REPO_ROOT
    / "tests"
    / "scenario"
    / "fixtures"
    / "environment_substrate"
    / "arnis_bundle_v1"
    / "chicago_river_phase1"
    / "expected"
)


@pytest.fixture(scope="module")
def payload() -> dict:
    return load_scene_geometry_payload(str(CHICAGO_BUNDLE))


def test_scene_geometry_carries_geodetic_anchor(payload: dict) -> None:
    anchor = payload["geodetic_anchor"]
    assert anchor is not None
    assert anchor["frame"] == "local_enu_m"
    assert anchor["source"] == "arnis_bundle_bbox_wgs84"
    # Chicago river fixture: anchor is the bbox midpoint.
    assert anchor["anchor_lat_deg"] == pytest.approx((41.8865 + 41.8895) / 2.0)
    assert anchor["anchor_lon_deg"] == pytest.approx((-87.6355 + -87.6315) / 2.0)
    bbox = anchor["bbox_wgs84"]
    assert bbox["min_lat"] == pytest.approx(41.8865)
    assert bbox["max_lon"] == pytest.approx(-87.6315)
    # The projection that produced the local frame travels with the anchor.
    assert "web_mercator" in anchor["projection"]


def test_infer_echelon_from_type_naming() -> None:
    assert infer_echelon("Ground_Platoon_MVP") == "platoon"
    assert infer_echelon("Some_Company_Type") == "company"
    assert infer_echelon(None, "Blue_Squad_Alpha") == "squad"
    assert infer_echelon("F-16C") == ""
    assert infer_echelon("") == ""
