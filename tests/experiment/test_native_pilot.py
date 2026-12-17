"""Source-only contracts retained independently of the optional native specification."""

from __future__ import annotations

from dataclasses import FrozenInstanceError

import pytest

from python.experiment.native_pilot import FlightAction, SpeedChangeEvaluator
from python.experiment.runtime_candidate import RuntimeCandidateError


@pytest.mark.parametrize(
    "values",
    [{"throttle": True}, {"throttle": 1001}, {"throttle": 0, "pitch": -1001}, {"throttle": 0.5}],
)
def test_flight_catalog_rejects_noncanonical_or_out_of_range_controls(values) -> None:
    with pytest.raises(RuntimeCandidateError):
        FlightAction(**values)


def test_flight_catalog_is_immutable_and_evaluator_is_explicit() -> None:
    action = FlightAction(1000)
    with pytest.raises(FrozenInstanceError):
        action.throttle = 0
    with pytest.raises(RuntimeCandidateError, match="evaluator"):
        SpeedChangeEvaluator("combat_reward")
