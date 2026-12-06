from __future__ import annotations

from types import SimpleNamespace

import pytest

from python.tasking_contracts.common.bridge_views import (
    LoaderOwnedRuntimeView,
    LoaderOwnedScriptedOpponentKernelView,
    MissionCommandView,
    _positive_finite_time_step,
    get_policy_agent_observation,
    get_policy_instrument_state,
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


def test_optional_runtime_view_falls_back_only_when_method_is_absent() -> None:
    view = LoaderOwnedRuntimeView(SimpleNamespace(sim=SimpleNamespace()))
    assert view.call_optional("read", default="fallback") == "fallback"
    view.sync_mission_command(17, object())

    def broken(*_args):
        raise RuntimeError("maintained interface failure")

    view = LoaderOwnedRuntimeView(
        SimpleNamespace(sim=SimpleNamespace(read=broken, set_mission_command=broken))
    )
    with pytest.raises(RuntimeError, match="maintained interface failure"):
        view.call_optional("read", default="fallback")
    with pytest.raises(RuntimeError, match="maintained interface failure"):
        view.sync_mission_command(17, object())


@pytest.mark.parametrize("view_type", [LoaderOwnedRuntimeView, LoaderOwnedScriptedOpponentKernelView])
def test_typed_runtime_view_does_not_hide_callee_conversion_errors(view_type) -> None:
    loader = SimpleNamespace(sim=SimpleNamespace())
    assert view_type(loader).fire_missile(17, 18) == 0

    for error in (TypeError, ValueError, OverflowError, RuntimeError):
        def broken(*_args):
            raise error("callee failure")

        loader.sim.fire_missile = broken
        with pytest.raises(error, match="callee failure"):
            view_type(loader).fire_missile(17, 18)


@pytest.mark.parametrize(
    ("read", "maintained_name", "raw_name"),
    [
        (get_policy_agent_observation, "get_policy_agent_observation", "get_agent_observation"),
        (get_policy_instrument_state, "get_policy_instrument_state", "get_instrument_state"),
    ],
)
def test_policy_read_fallback_does_not_mask_contract_failures(read, maintained_name, raw_name) -> None:
    loader = SimpleNamespace(agent_id=17, sim=SimpleNamespace())
    assert read(loader) is None

    def inactive(_agent_id):
        raise RuntimeError(f"SimulationKernel::{raw_name} cannot be used after shutdown")

    setattr(loader.sim, raw_name, inactive)
    assert read(loader) is None

    def broken(_agent_id):
        raise RuntimeError("maintained interface failure")

    setattr(loader.sim, raw_name, broken)
    with pytest.raises(RuntimeError, match="maintained interface failure"):
        read(loader)
    setattr(loader, maintained_name, broken)
    with pytest.raises(RuntimeError, match="maintained interface failure"):
        read(loader)

    setattr(loader, maintained_name, lambda _agent_id: None)
    assert read(loader) is None
