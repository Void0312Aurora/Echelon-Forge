from __future__ import annotations

import numpy as np
import pytest

from tests.scenario.frozen_field_acceptance_evidence import (
    FIELD_ACCEPTANCE_CONTRACT_VERSION,
    FieldAcceptanceError,
    _slope_metrics,
    evaluate_frozen_field_map,
)


def test_flat_field_map_passes_composition_gate() -> None:
    report = evaluate_frozen_field_map()

    assert report["contract_version"] == FIELD_ACCEPTANCE_CONTRACT_VERSION
    assert report["valid"] is True
    assert report["fail_closed"] is False
    assert report["failures"] == []
    assert report["terrain"]["fraction_below_5deg"] >= 0.85
    assert report["terrain"]["slope_p95_deg"] <= 8.0
    assert report["landcover"]["open_landcover_fraction"] >= 0.65
    assert report["landcover"]["tree_cover_fraction"] <= 0.20
    assert report["overlay_counts"]["farmland_area"] == 4
    assert report["evidence"]["no_passability_release"] is True


def test_flat_field_map_gate_fails_closed_for_stricter_slope_requirement() -> None:
    report = evaluate_frozen_field_map(
        thresholds={"max_slope_p95_deg": 0.01},
    )

    assert report["valid"] is False
    assert report["fail_closed"] is True
    assert "flatness_p95_slope" in report["failures"]


@pytest.mark.parametrize("step", [[0.0, 1.0], [1.0, float("nan")], [float("inf"), -1.0]])
def test_controlled_slope_math_requires_finite_nonzero_metric_steps(step):
    with pytest.raises(FieldAcceptanceError, match="positive and finite"):
        _slope_metrics(np.ones((3, 3)), {"metadata": {"step_xy_m": step}})


def test_controlled_slope_math_retains_independent_float64_metric_gradient():
    y, x = np.mgrid[:5, :7]
    plane = (100.0 + 0.2 * x * 2.0 + 0.1 * y * 3.0).astype("<f4")
    metrics = _slope_metrics(plane, {"metadata": {"step_xy_m": [2.0, -3.0]}})
    expected = float(np.degrees(np.arctan(np.hypot(0.2, 0.1))))
    assert metrics["slope_p50_deg"] == pytest.approx(expected, abs=1e-4)
    assert metrics["fraction_below_5deg"] == 0.0
