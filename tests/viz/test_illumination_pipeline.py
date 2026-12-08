"""Scenario illumination normalization, engine confirmation, and sun-vector convention."""

from __future__ import annotations

import math

from examples.viz.runtime.illumination import (
    resolve_scenario_illumination,
    sun_vector_from_angles,
)


def _scenario(illumination=None):
    environment = {"zones": []}
    if illumination is not None:
        environment["illumination"] = illumination
    return {"environment": environment}


class _SimWithSun:
    def __init__(self, azimuth_deg: float, elevation_deg: float) -> None:
        self._vec = sun_vector_from_angles(azimuth_deg, elevation_deg)

    def get_sun_direction(self):
        return self._vec


def test_payload_defaults_match_engine_defaults():
    payload = resolve_scenario_illumination(_scenario(None))
    assert payload["sun_azimuth_deg"] == 0.0
    assert payload["sun_elevation_deg"] == 45.0
    assert payload["configured"] is False
    assert payload["engine_confirmed"] is False


def test_payload_normalizes_configured_angles():
    payload = resolve_scenario_illumination(
        _scenario({"sun_azimuth_deg": -110.0, "sun_elevation_deg": 400.0})
    )
    assert payload["sun_azimuth_deg"] == 250.0
    assert payload["sun_elevation_deg"] == 90.0
    assert payload["configured"] is True


def test_payload_survives_malformed_config():
    payload = resolve_scenario_illumination(
        _scenario({"sun_azimuth_deg": "not-a-number"})
    )
    assert payload["sun_azimuth_deg"] == 0.0
    assert payload["sun_elevation_deg"] == 45.0


def test_engine_confirmation_cross_checks_kernel_vector():
    confirmed = resolve_scenario_illumination(
        _scenario({"sun_azimuth_deg": 250.0, "sun_elevation_deg": 15.0}),
        sim=_SimWithSun(250.0, 15.0),
    )
    assert confirmed["engine_confirmed"] is True

    mismatched = resolve_scenario_illumination(
        _scenario({"sun_azimuth_deg": 250.0, "sun_elevation_deg": 15.0}),
        sim=_SimWithSun(70.0, 60.0),
    )
    assert mismatched["engine_confirmed"] is False


def test_sun_vector_matches_engine_nav_convention():
    east, north, up = sun_vector_from_angles(0.0, 45.0)
    assert abs(east - 0.0) < 1e-9
    assert abs(north - math.cos(math.radians(45.0))) < 1e-9
    assert abs(up - math.sin(math.radians(45.0))) < 1e-9
    # East-pointing sun at the horizon.
    east, north, up = sun_vector_from_angles(90.0, 0.0)
    assert abs(east - 1.0) < 1e-9
    assert abs(north) < 1e-9
    assert abs(up) < 1e-9
