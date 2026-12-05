"""Domain-level invariant tests for RL step evaluation boundaries (#426, #430)."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from gym_envs.scenario_loader.step_evaluation import build_step_evaluation_inputs


class _MinimalLoader:
    def __init__(self, tasking_profile: str):
        self.agent_id = 1
        self.scenario_data = {"tasking_profile": tasking_profile, "rewards": {}}
        self.mission_cmd = {"command_code": 0, "target_heading": 0.0}
        self._compiled_rewards_cfg = {}
        self._safety_reward_cfg = SimpleNamespace(
            crash_penalty=-100.0,
            waypoint_mission_success_bonus=0.0,
        )
        self._approach_reward_cfg = SimpleNamespace(active=False)
        self._spatial_geometry = None
        self.waypoints = []
        self.off_runway_steps = 0
        self.sim = SimpleNamespace(get_time_step=lambda: 0.05)

    def get_rewards_config(self):
        return {}

    def _instrument_scalar(self, _src, _name, _idx):
        return 0.0

    def _command_tracking_error_deg(self, _src, _heading):
        return 0.0

    def _build_safety_runtime_inputs(self, _cfg, **kwargs):
        return kwargs

    def _build_flight_shaping_runtime_inputs(self, _cfg, **kwargs):
        return kwargs

    def _build_conditional_objective_inputs(self, *_args, **kwargs):
        return kwargs


def _sample_truth():
    return SimpleNamespace(
        x=0.0,
        y=0.0,
        z=0.0,
        vx=0.0,
        vy=0.0,
        vz=0.0,
        speed=0.0,
        pitch=0.0,
        roll=0.0,
        heading=0.0,
        health=100.0,
    )


def _sample_inst_vec():
    return [0.0] * 42


@pytest.mark.parametrize(
    ("profile", "expected_air_shaping"),
    [
        ("air", True),
        ("ground", False),
        ("naval", False),
    ],
)
def test_step_evaluation_isolates_runway_and_flight_shaping_to_air_profile(
    profile: str,
    expected_air_shaping: bool,
):
    loader = _MinimalLoader(profile)
    inst_obj = SimpleNamespace(
        on_runway=False,
        gear_collapsed=False,
        gear_stress=0.0,
        alt_radar=0.0,
        ias_mps=0.0,
        alt_baro_m=0.0,
        alt_radar_m=0.0,
        aoa_deg=0.0,
        roll_deg=0.0,
        g_load_normal=1.0,
    )

    out = build_step_evaluation_inputs(
        loader,
        truth=_sample_truth(),
        inst_obj=inst_obj,
        inst_vec=_sample_inst_vec(),
        ils_vec=[0.0, 0.0, 0.0, 0.0],
        steps=1,
        max_steps=100,
    )

    assert out["domain_flight_shaping_enabled"] is expected_air_shaping
    assert out["runway_surface_phase"] is expected_air_shaping
    assert (out["shaping_inputs"] is not None) is expected_air_shaping


def test_step_evaluation_nan_guard_detects_raw_instrument_nan_before_sanitized_vec():
    loader = _MinimalLoader("air")
    # Simulate compute_execution_observation_runtime sanitizing NaN -> 0.0 in inst_vec
    # while the raw InstrumentState still carries NaN.
    raw_inst_with_nan = SimpleNamespace(
        on_runway=True,
        gear_collapsed=False,
        gear_stress=0.0,
        alt_radar=0.0,
        ias_mps=float("nan"),
        alt_baro_m=0.0,
        alt_radar_m=0.0,
        aoa_deg=0.0,
        roll_deg=0.0,
        g_load_normal=1.0,
    )

    out = build_step_evaluation_inputs(
        loader,
        truth=_sample_truth(),
        inst_obj=raw_inst_with_nan,
        inst_vec=_sample_inst_vec(),
        ils_vec=[0.0, 0.0, 0.0, 0.0],
        steps=1,
        max_steps=100,
    )

    assert out["finite_state_valid"] is False
    assert out["safety_inputs"].finite_state_valid is False
