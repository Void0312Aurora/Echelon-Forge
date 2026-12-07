from types import SimpleNamespace

import pytest

from gym_envs.scenario_loader.route_generation import sample_int, sample_uniform


class _Rng:
    def uniform(self, low: float, high: float) -> float:
        return (low + high) / 2.0

    def randint(self, low: int, high: int) -> int:
        return low


def test_route_range_sampling_falls_back_only_for_invalid_values() -> None:
    loader = SimpleNamespace(rng=_Rng())

    assert sample_uniform(loader, [2.0, 4.0], -1.0) == 3.0
    assert sample_uniform(loader, [4.0, 2.0], -1.0) == -1.0
    assert sample_uniform(loader, [0.0, float("inf")], -1.0) == -1.0
    assert sample_uniform(loader, [float("nan"), 1.0], -1.0) == -1.0
    assert sample_uniform(loader, [float("-inf"), float("inf")], -1.0) == -1.0
    assert sample_uniform(loader, object(), -1.0) == -1.0
    assert sample_int(loader, [2, 4], -1) == 2
    assert sample_int(loader, [4, 2], -1) == 2
    assert sample_int(loader, object(), -1) == -1


def test_route_range_sampling_propagates_rng_failures() -> None:
    def fail(*_args: object) -> float:
        raise RuntimeError("rng failure")

    loader = SimpleNamespace(rng=SimpleNamespace(uniform=fail, randint=fail))
    with pytest.raises(RuntimeError, match="rng failure"):
        sample_uniform(loader, [2.0, 4.0], -1.0)
    with pytest.raises(RuntimeError, match="rng failure"):
        sample_int(loader, [2, 4], -1)
