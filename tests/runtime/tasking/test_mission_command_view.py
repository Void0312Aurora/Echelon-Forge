from __future__ import annotations

from types import SimpleNamespace

import pytest

from python.tasking_contracts.common.bridge_views import (
    LoaderOwnedRuntimeView,
    MissionCommandView,
    _positive_finite_time_step,
)


class _UnexpectedConversionFailure:
    def __int__(self) -> int:
        raise RuntimeError("unexpected conversion failure")

    def __float__(self) -> float:
        raise RuntimeError("unexpected conversion failure")


def test_mission_command_view_falls_back_only_for_invalid_scalar_values() -> None:
    view = MissionCommandView({"bad_int": object(), "bad_float": object()})

    assert view.int_field("bad_int", 7) == 7
    assert view.float_field("bad_float", 2.5) == 2.5
    assert _positive_finite_time_step(object(), 0.1) == 0.1


def test_mission_command_view_does_not_swallow_unexpected_conversion_errors() -> None:
    view = MissionCommandView({"bad_int": _UnexpectedConversionFailure(), "bad_float": _UnexpectedConversionFailure()})

    with pytest.raises(RuntimeError, match="unexpected conversion failure"):
        view.int_field("bad_int", 7)
    with pytest.raises(RuntimeError, match="unexpected conversion failure"):
        view.float_field("bad_float", 2.5)
    with pytest.raises(RuntimeError, match="unexpected conversion failure"):
        _positive_finite_time_step(_UnexpectedConversionFailure(), 0.1)


def test_optional_runtime_view_catches_native_runtime_unavailability_only() -> None:
    def unavailable() -> None:
        raise RuntimeError("runtime unavailable")

    view = LoaderOwnedRuntimeView(SimpleNamespace(sim=SimpleNamespace(read=unavailable)))
    assert view.call_optional("read", default="fallback") == "fallback"

    def broken() -> None:
        raise TypeError("programming error")

    broken_view = LoaderOwnedRuntimeView(SimpleNamespace(sim=SimpleNamespace(read=broken)))
    with pytest.raises(TypeError, match="programming error"):
        broken_view.call_optional("read", default="fallback")
