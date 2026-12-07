import importlib.util
from pathlib import Path
from types import SimpleNamespace

import pytest


_MODULE_PATH = (
    Path(__file__).resolve().parents[3]
    / "gym_envs/scenario_loader/preparation_runtime/task_order_randomization.py"
)
_SPEC = importlib.util.spec_from_file_location("task_order_randomization_under_test", _MODULE_PATH)
_MODULE = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(_MODULE)
randomize_task_order = _MODULE.randomize_task_order


class _Rng:
    def uniform(self, low: float, high: float) -> float:
        return (low + high) / 2.0

    def randint(self, low: int, high: int) -> int:
        return low


def _loader(randomization, rng=None):
    return SimpleNamespace(
        scenario_data={"task_order": {"randomization": randomization}},
        mission_cmd={},
        rng=rng or _Rng(),
    )


def test_task_order_randomization_keeps_fallback_for_invalid_ranges() -> None:
    loader = _loader({"target_altitude_range_m": ["invalid", 2000]})
    randomize_task_order(loader)
    assert loader.scenario_data["task_order"]["target_altitude_m"] == 0.0
    for bounds in (
        [2000, 1000],
        [0.0, float("inf")],
        [float("nan"), 1.0],
        [float("-inf"), float("inf")],
    ):
        loader = _loader({"target_altitude_range_m": bounds})
        randomize_task_order(loader)
        assert loader.scenario_data["task_order"]["target_altitude_m"] == 0.0


@pytest.mark.parametrize(
    "randomization",
    [
        {"target_altitude_range_m": [1000, 2000]},
        {"priority_range": [1, 3]},
        {"station_type_choices": ["A", "B"]},
    ],
)
def test_task_order_randomization_propagates_rng_failures(randomization) -> None:
    def fail(*_args: object) -> float:
        raise RuntimeError("rng failure")

    rng = SimpleNamespace(uniform=fail, randint=fail)
    with pytest.raises(RuntimeError, match="rng failure"):
        randomize_task_order(_loader(randomization, rng))
