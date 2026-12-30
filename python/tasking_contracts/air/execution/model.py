"""Neutral air execution model built from the maintained flight controllers.

The model is the first concrete consumer of ``PolicyRegistry``. It owns
air phase-to-controller selection and keeps environment-specific phase lookup in
the ``gym_envs`` adapter. It does not load scenarios, access a kernel, or
depend on RL.
"""

from __future__ import annotations

from dataclasses import dataclass
from math import isfinite
from typing import Any

import numpy as np

from ...common.mission_defs import (
    COMMAND_CODE_LANDING,
    normalize_phase_name,
    scripted_mode_for_phase_name,
)
from .landing import ScriptedLandingController
from ...common.decision_registry import (
    Policy,
)
from .stable_flight import ScriptedStableFlightController
from .takeoff import ScriptedTakeoffController


AIR_SCRIPTED_EXECUTION_MODEL_ID = "air.execution.phase_scripted"
AIR_EXECUTION_CHECKPOINT_SCHEMA = "air.execution.private_state.v1"
_AIR_CHECKPOINT_ISSUER = object()


@dataclass(frozen=True, slots=True)
class _TakeoffControllerState:
    loc_integral: float
    departure_track_integral: float
    target_track_deg: float | None
    mission_track_deg: float | None
    clearance_code: int


@dataclass(frozen=True, slots=True)
class _StableFlightControllerState:
    altitude_integral: float
    throttle: float
    altitude_reference_m: float | None
    airspeed_reference_mps: float | None
    heading_reference_deg: float | None
    command_code: int


@dataclass(frozen=True, slots=True)
class _LandingControllerState:
    throttle: float
    airspeed_reference_mps: float
    course_reference_deg: float
    localizer_integral: float
    previous_localizer_deviation: float | None


@dataclass(frozen=True, slots=True)
class _AirExecutionState:
    schema: str
    action_dim: int
    configured_dt: float
    dt: float
    transition_alt_agl_m: float
    runway_length_m: float
    active_mode: str
    takeoff: _TakeoffControllerState
    stable_flight: _StableFlightControllerState
    landing_ils: _LandingControllerState


class AirExecutionCheckpoint:
    """Opaque in-process snapshot of this Air model's private controller state.

    This owner-issued value contains only immutable controller integrator and
    phase state. It is not a Policy binding, scheduler, held Action, admission,
    grant, native World or resource checkpoint.
    """

    __slots__ = ("_issuer", "_state")

    def __init__(self) -> None:
        raise TypeError("air.execution.checkpoint_owner_issued")

    @classmethod
    def _issue(cls, state: _AirExecutionState) -> "AirExecutionCheckpoint":
        checkpoint = object.__new__(cls)
        object.__setattr__(checkpoint, "_issuer", _AIR_CHECKPOINT_ISSUER)
        object.__setattr__(checkpoint, "_state", state)
        return checkpoint

    def __setattr__(self, name: str, value: Any) -> None:
        raise AttributeError("air.execution.checkpoint_immutable")

    def __copy__(self) -> "AirExecutionCheckpoint":
        raise TypeError("air.execution.checkpoint_not_transferable")

    def __deepcopy__(self, memo: dict[int, Any]) -> "AirExecutionCheckpoint":
        raise TypeError("air.execution.checkpoint_not_transferable")

    def __reduce_ex__(self, protocol: int) -> Any:
        raise TypeError("air.execution.checkpoint_not_transferable")


class AirScriptedExecutionModel:
    """Compose the existing air takeoff, cruise, and landing controllers.

    ``step`` is the environment-adapter convenience method. ``reset`` and
    ``decide`` implement the neutral scripted-model lifecycle and accept an
    opaque context dictionary with optional ``observation`` and ``phase_name``
    keys. The model never reads a world kernel directly.
    """

    def __init__(
        self,
        *,
        action_dim: int,
        dt: float = 0.05,
        transition_alt_agl_m: float = 140.0,
        runway_length_m: float = 0.0,
    ) -> None:
        self.action_dim = int(action_dim)
        self.dt = float(dt) if float(dt) > 1.0e-6 else 0.05
        self._configured_dt = self.dt
        self.transition_alt_agl_m = float(transition_alt_agl_m)
        self.runway_length_m = max(0.0, float(runway_length_m))
        self.takeoff_ctrl: ScriptedTakeoffController | None = None
        self.stable_ctrl: ScriptedStableFlightController | None = None
        self.landing_ctrl: ScriptedLandingController | None = None
        self.active_mode = "takeoff"
        self._closed = False
        self._checkpoint_ready = False

    def reset_observation(self, obs: dict[str, Any], *, phase_name: str = "") -> None:
        self._checkpoint_ready = False
        self.takeoff_ctrl = ScriptedTakeoffController(action_dim=self.action_dim, dt=self.dt)
        self.stable_ctrl = ScriptedStableFlightController(action_dim=self.action_dim, dt=self.dt)
        self.landing_ctrl = ScriptedLandingController(
            action_dim=self.action_dim,
            dt=self.dt,
            runway_length_m=self.runway_length_m,
        )
        self.active_mode = "takeoff"
        self._closed = False
        self.takeoff_ctrl.reset(obs)
        self.stable_ctrl.reset(obs)
        self.landing_ctrl.reset(obs)
        self._checkpoint_ready = True

    def reset(self, *, context: Any) -> None:
        obs, phase_name = self._context_values(context)
        if not isinstance(obs, dict):
            raise TypeError("air scripted execution reset requires context['observation'] dict")
        self.reset_observation(obs, phase_name=phase_name)

    def decide(self, *, observation: Any, context: Any, dt: float) -> np.ndarray:
        if not isinstance(observation, dict):
            raise TypeError("air scripted execution observation must be a dict")
        if float(dt) > 1.0e-6 and abs(float(dt) - self.dt) > 1.0e-12:
            self.dt = float(dt)
            for controller in (self.takeoff_ctrl, self.stable_ctrl, self.landing_ctrl):
                if controller is not None:
                    controller.dt = self.dt
        phase_name = self._context_phase(context)
        return self.step(observation, phase_name=phase_name)

    def step(self, obs: dict[str, Any], *, phase_name: str = "") -> np.ndarray:
        if self._closed:
            raise RuntimeError("air scripted execution model is closed")
        if self.takeoff_ctrl is None or self.stable_ctrl is None or self.landing_ctrl is None:
            self.reset_observation(obs, phase_name=phase_name)
        mode = self._infer_mode(obs, phase_name)
        self._set_mode(mode, obs)
        controller = self._controller_for_mode(self.active_mode)
        if controller is None:
            return np.zeros((self.action_dim,), dtype=np.float32)
        return np.asarray(controller.step(obs), dtype=np.float32).reshape(-1)

    def close(self) -> None:
        self.takeoff_ctrl = None
        self.stable_ctrl = None
        self.landing_ctrl = None
        self._closed = True
        self._checkpoint_ready = False

    def snapshot(self) -> AirExecutionCheckpoint:
        """Capture exact private Air controller state at a serialized owner boundary.

        The checkpoint can seed an independent Air model with the same selected
        configuration. Policy scheduling/cached output and external owner state
        remain separate and are deliberately absent.
        """
        if self._closed:
            raise RuntimeError("air.execution.snapshot_closed")
        if not self._checkpoint_ready:
            raise RuntimeError("air.execution.snapshot_requires_completed_reset")
        self._require_checkpoint_closure()
        state = _AirExecutionState(
            AIR_EXECUTION_CHECKPOINT_SCHEMA,
            self.action_dim,
            self._configured_dt,
            self.dt,
            self.transition_alt_agl_m,
            self.runway_length_m,
            self.active_mode,
            _TakeoffControllerState(
                self.takeoff_ctrl._loc_int,
                self.takeoff_ctrl._dep_trk_int,
                self.takeoff_ctrl._target_track_deg,
                self.takeoff_ctrl._mission_track_deg,
                self.takeoff_ctrl._takeoff_clearance_code,
            ),
            _StableFlightControllerState(
                self.stable_ctrl._alt_int,
                self.stable_ctrl._thr,
                self.stable_ctrl._alt_ref,
                self.stable_ctrl._ias_ref,
                self.stable_ctrl._hdg_ref,
                self.stable_ctrl._cmd_code,
            ),
            _LandingControllerState(
                self.landing_ctrl._thr,
                self.landing_ctrl._ias_ref,
                self.landing_ctrl._course_ref_deg,
                self.landing_ctrl._loc_int,
                self.landing_ctrl._prev_loc_dev,
            ),
        )
        self._validate_checkpoint_state(state)
        return AirExecutionCheckpoint._issue(state)

    def _require_checkpoint_model(self) -> None:
        expected_model_fields = {
            "action_dim", "dt", "_configured_dt", "transition_alt_agl_m", "runway_length_m",
            "takeoff_ctrl", "stable_ctrl", "landing_ctrl", "active_mode", "_closed", "_checkpoint_ready",
        }
        if type(self) is not AirScriptedExecutionModel or set(vars(self)) != expected_model_fields:
            raise TypeError("air.execution.checkpoint_custom_state_unsupported")

    def _require_checkpoint_closure(self) -> None:
        """A private owner codec never silently drops custom/future state."""
        self._require_checkpoint_model()
        controller_fields = (
            (self.takeoff_ctrl, ScriptedTakeoffController, {
                "action_dim", "dt", "_loc_int", "_dep_trk_int", "_target_track_deg",
                "_mission_track_deg", "_takeoff_clearance_code",
            }),
            (self.stable_ctrl, ScriptedStableFlightController, {
                "action_dim", "dt", "_alt_int", "_thr", "_alt_ref", "_ias_ref",
                "_hdg_ref", "_cmd_code",
            }),
            (self.landing_ctrl, ScriptedLandingController, {
                "action_dim", "dt", "_runway_length_m", "_thr", "_ias_ref",
                "_course_ref_deg", "_loc_int", "_prev_loc_dev", "_loc_full_scale_deg",
            }),
        )
        for controller, kind, fields in controller_fields:
            if type(controller) is not kind or set(vars(controller)) != fields:
                raise TypeError("air.execution.checkpoint_custom_state_unsupported")
            if controller.action_dim != self.action_dim or controller.dt != self.dt:
                raise ValueError("air.execution.checkpoint_controller_configuration_mismatch")
        if (
            self.landing_ctrl._runway_length_m != self.runway_length_m
            or self.landing_ctrl._loc_full_scale_deg != 2.5
        ):
            raise ValueError("air.execution.checkpoint_controller_configuration_mismatch")

    def restore(self, checkpoint: AirExecutionCheckpoint) -> None:
        """Initialize a fresh model from a compatible Air-owner checkpoint.

        All schema, issuer, configuration, mode and numeric checks happen before
        publication. A running model may already belong to a Policy scheduler;
        this operation never rewinds it behind that owner's reset/held-action
        epoch. Scheduling continuation needs its own separately admitted seam.
        """
        if self._closed:
            raise RuntimeError("air.execution.restore_closed")
        self._require_checkpoint_model()
        if any(controller is not None for controller in (
            self.takeoff_ctrl, self.stable_ctrl, self.landing_ctrl,
        )):
            raise RuntimeError("air.execution.restore_requires_fresh_model")
        if (
            type(checkpoint) is not AirExecutionCheckpoint
            or getattr(checkpoint, "_issuer", None) is not _AIR_CHECKPOINT_ISSUER
            or type(getattr(checkpoint, "_state", None)) is not _AirExecutionState
        ):
            raise TypeError("air.execution.checkpoint_kind")
        state = checkpoint._state
        self._validate_checkpoint_state(state)
        if (
            type(state.action_dim) is not int
            or type(self.action_dim) is not int
            or state.action_dim != self.action_dim
            or not self._same_finite_config(state.configured_dt, self._configured_dt)
            or not self._same_finite_config(state.transition_alt_agl_m, self.transition_alt_agl_m)
            or not self._same_finite_config(state.runway_length_m, self.runway_length_m)
        ):
            raise ValueError("air.execution.checkpoint_configuration_mismatch")
        # Construct and populate a full candidate closure before publication.
        takeoff = ScriptedTakeoffController(action_dim=self.action_dim, dt=state.dt)
        takeoff._loc_int = state.takeoff.loc_integral
        takeoff._dep_trk_int = state.takeoff.departure_track_integral
        takeoff._target_track_deg = state.takeoff.target_track_deg
        takeoff._mission_track_deg = state.takeoff.mission_track_deg
        takeoff._takeoff_clearance_code = state.takeoff.clearance_code

        stable_flight = ScriptedStableFlightController(action_dim=self.action_dim, dt=state.dt)
        stable_flight._alt_int = state.stable_flight.altitude_integral
        stable_flight._thr = state.stable_flight.throttle
        stable_flight._alt_ref = state.stable_flight.altitude_reference_m
        stable_flight._ias_ref = state.stable_flight.airspeed_reference_mps
        stable_flight._hdg_ref = state.stable_flight.heading_reference_deg
        stable_flight._cmd_code = state.stable_flight.command_code

        landing = ScriptedLandingController(
            action_dim=self.action_dim, dt=state.dt, runway_length_m=self.runway_length_m,
        )
        landing._thr = state.landing_ils.throttle
        landing._ias_ref = state.landing_ils.airspeed_reference_mps
        landing._course_ref_deg = state.landing_ils.course_reference_deg
        landing._loc_int = state.landing_ils.localizer_integral
        landing._prev_loc_dev = state.landing_ils.previous_localizer_deviation

        self.takeoff_ctrl = takeoff
        self.stable_ctrl = stable_flight
        self.landing_ctrl = landing
        self.active_mode = state.active_mode
        self.dt = state.dt
        self._checkpoint_ready = True

    @staticmethod
    def _same_finite_config(actual: float, expected: float) -> bool:
        return (
            type(actual) in (float, int)
            and type(expected) in (float, int)
            and isfinite(float(actual))
            and isfinite(float(expected))
            and float(actual) == float(expected)
        )

    @staticmethod
    def _validate_checkpoint_state(state: _AirExecutionState) -> None:
        if state.schema != AIR_EXECUTION_CHECKPOINT_SCHEMA:
            raise ValueError("air.execution.checkpoint_schema_mismatch")
        if (
            type(state.action_dim) is not int or state.action_dim <= 0
            or any(type(value) not in (int, float) or not isfinite(value) for value in (
                state.configured_dt, state.transition_alt_agl_m, state.runway_length_m,
            ))
            or state.configured_dt <= 1.0e-6 or state.runway_length_m < 0.0
        ):
            raise ValueError("air.execution.checkpoint_configuration_invalid")
        if type(state.dt) not in (int, float) or not isfinite(state.dt) or state.dt <= 1.0e-6:
            raise ValueError("air.execution.checkpoint_timestep_invalid")
        if type(state.active_mode) is not str or state.active_mode not in {"takeoff", "stable_flight", "landing_ils"}:
            raise ValueError("air.execution.checkpoint_mode_invalid")
        AirScriptedExecutionModel._validate_controller_state(state)

    @staticmethod
    def _validate_controller_state(state: _AirExecutionState) -> None:
        takeoff, stable, landing = state.takeoff, state.stable_flight, state.landing_ils
        if (
            type(takeoff) is not _TakeoffControllerState
            or type(stable) is not _StableFlightControllerState
            or type(landing) is not _LandingControllerState
        ):
            raise TypeError("air.execution.checkpoint_state_kind")
        finite_values = (
            takeoff.loc_integral, takeoff.departure_track_integral,
            stable.altitude_integral, stable.throttle, landing.throttle,
            landing.airspeed_reference_mps, landing.course_reference_deg,
            landing.localizer_integral,
        )
        optional_values = (
            takeoff.target_track_deg, takeoff.mission_track_deg,
            stable.altitude_reference_m, stable.airspeed_reference_mps,
            stable.heading_reference_deg, landing.previous_localizer_deviation,
        )
        if any(type(value) not in (float, int) or not isfinite(float(value)) for value in finite_values):
            raise ValueError("air.execution.checkpoint_nonfinite_state")
        if any(
            value is not None and (type(value) not in (float, int) or not isfinite(float(value)))
            for value in optional_values
        ):
            raise ValueError("air.execution.checkpoint_nonfinite_state")
        if type(takeoff.clearance_code) is not int or type(stable.command_code) is not int:
            raise TypeError("air.execution.checkpoint_discrete_state_kind")

    def _set_mode(self, mode: str, obs: dict[str, Any]) -> None:
        normalized = str(mode or "takeoff")
        if normalized == self.active_mode:
            return
        controller = self._controller_for_mode(normalized)
        if controller is not None:
            controller.reset(obs)
        self.active_mode = normalized

    def _infer_mode(self, obs: dict[str, Any], phase_name: str) -> str:
        normalized_phase = normalize_phase_name(phase_name)
        if normalized_phase == "departure":
            instruments = np.asarray(obs.get("instruments", []), dtype=np.float32).reshape(-1)
            if instruments.size >= 4 and float(instruments[3]) >= self.transition_alt_agl_m:
                return "stable_flight"
            return "takeoff"

        mode = scripted_mode_for_phase_name(normalized_phase)
        if mode:
            return mode

        mission = np.asarray(obs.get("mission", []), dtype=np.float32).reshape(-1)
        if mission.size >= 1 and int(round(float(mission[0]))) >= COMMAND_CODE_LANDING:
            return "landing_ils"

        instruments = np.asarray(obs.get("instruments", []), dtype=np.float32).reshape(-1)
        if instruments.size >= 4 and float(instruments[3]) < self.transition_alt_agl_m:
            return "takeoff"
        return "stable_flight"

    def _controller_for_mode(self, mode: str) -> Any:
        if mode == "landing_ils":
            return self.landing_ctrl
        if mode == "stable_flight":
            return self.stable_ctrl
        return self.takeoff_ctrl

    @staticmethod
    def _context_values(context: Any) -> tuple[Any, str]:
        if not isinstance(context, dict):
            return None, ""
        return context.get("observation"), str(context.get("phase_name", ""))

    @staticmethod
    def _context_phase(context: Any) -> str:
        return "" if not isinstance(context, dict) else str(context.get("phase_name", ""))


def make_air_scripted_execution_model(**kwargs: Any) -> AirScriptedExecutionModel:
    return AirScriptedExecutionModel(**kwargs)


__all__ = [
    "AIR_EXECUTION_CHECKPOINT_SCHEMA",
    "AIR_SCRIPTED_EXECUTION_MODEL_ID",
    "AirExecutionCheckpoint",
    "AirScriptedExecutionModel",
    "make_air_scripted_execution_model",
]
