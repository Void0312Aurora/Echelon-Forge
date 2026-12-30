from __future__ import annotations

from typing import Any

import numpy as np

from gym_envs.scenario_loader.spatial_runtime.geometry import select_ils_beacon
from python.tasking_contracts.air.execution.model import AIR_SCRIPTED_EXECUTION_MODEL_ID
from python.tasking_contracts.air.registry import AIR_SCRIPTED_MODEL_REGISTRY
from python.tasking_contracts.common.decision_runtime import (
    DecisionRuntimeAgent,
    DecisionRuntimeAgentSpec,
    DecisionRuntimeStep,
)


class ScriptedExecutiveController:
    """Gym-owned selection of the existing scripted Air model.

    Reset reuses an unchanged runtime, but stages a fresh model/runtime when its
    selected configuration changes. This is episode setup, not live hot reload,
    resource admission or controller-state transfer.
    """

    def __init__(
        self,
        env: Any,
        *,
        transition_alt_agl_m: float = 140.0,
        model_id: str = AIR_SCRIPTED_EXECUTION_MODEL_ID,
    ):
        self.env = env
        self.transition_alt_agl_m = float(transition_alt_agl_m)
        self.model_id = str(model_id).strip() or AIR_SCRIPTED_EXECUTION_MODEL_ID
        self._model = None
        self._runtime_agent: DecisionRuntimeAgent | None = None
        self._runtime_selection: tuple | None = None
        self._last_runtime_step: DecisionRuntimeStep | None = None

    @property
    def active_mode(self) -> str:
        return "takeoff" if self._model is None else self._model.active_mode

    @property
    def takeoff_ctrl(self):
        return None if self._model is None else self._model.takeoff_ctrl

    @property
    def stable_ctrl(self):
        return None if self._model is None else self._model.stable_ctrl

    @property
    def landing_ctrl(self):
        return None if self._model is None else self._model.landing_ctrl

    @property
    def runtime_report(self):
        return None if self._last_runtime_step is None else self._last_runtime_step.report

    @property
    def replay_identity(self) -> str | None:
        return None if self._runtime_agent is None else self._runtime_agent.replay_identity

    @property
    def action_dim(self) -> int:
        return int(self.env.action_space.shape[0])

    def reset(self, obs: dict, *, episode_seed: int | None = None) -> None:
        dt = 0.05
        try:
            dt = float(getattr(self.env.unwrapped.sim, "get_time_step", lambda: 0.05)())
        except (AttributeError, RuntimeError, TypeError, ValueError):
            dt = 0.05
        loader = getattr(self.env.unwrapped, "loader", None)
        runway_length_m = 0.0
        try:
            truth = loader.get_policy_agent_observation(loader.agent_id)
            beacon = select_ils_beacon(loader, float(truth.x), float(truth.y))
            if isinstance(beacon, dict):
                runway_length_m = float(beacon.get("length", 0.0))
        except (AttributeError, KeyError, RuntimeError, TypeError, ValueError):
            pass
        agent_id = str(getattr(self.env.unwrapped, "agent_id", "air-scripted-executive"))
        action_dim = self.action_dim
        selection = (
            agent_id, self.model_id, action_dim, dt,
            self.transition_alt_agl_m, runway_length_m,
        )
        context = {"observation": obs, "phase_name": self._phase_name()}
        if self._runtime_agent is not None and self._runtime_selection == selection:
            self._runtime_agent.reset(context=context, episode_seed=episode_seed)
        else:
            # Keep the currently selected owner until its replacement has
            # completed construction AND reset. Failed replacement is not a
            # successful reset of the old episode, nor a fallback to old inputs.
            model = AIR_SCRIPTED_MODEL_REGISTRY.create_for(
                domain="air",
                role_id="autopilot_controller",
                policy_id=self.model_id,
                action_dim=action_dim,
                dt=dt,
                transition_alt_agl_m=self.transition_alt_agl_m,
                runway_length_m=runway_length_m,
            )
            agent = None
            try:
                agent = DecisionRuntimeAgent(
                    DecisionRuntimeAgentSpec(
                        agent_id=agent_id,
                        policy_id=self.model_id,
                        domain="air",
                        role_id="autopilot_controller",
                        authority_scope="air_execution",
                    ),
                    model,
                )
                agent.reset(context=context, episode_seed=episode_seed)
            except BaseException:
                # Resource cleanup only; preserve the observable setup failure.
                (model if agent is None else agent).close()
                raise
            previous = self._runtime_agent
            self._model, self._runtime_agent = model, agent
            self._runtime_selection = selection
            if previous is not None:
                previous.close()
        self._last_runtime_step = None

    def _phase_name(self) -> str:
        loader = getattr(self.env.unwrapped, "loader", None)
        return "" if loader is None else str(getattr(loader, "mission_phase_name", ""))

    def predict(self, obs: dict) -> np.ndarray:
        if self._runtime_agent is None:
            self.reset(obs)
        assert self._runtime_agent is not None
        dt = 0.05
        try:
            dt = float(getattr(self.env.unwrapped.sim, "get_time_step", lambda: 0.05)())
        except (AttributeError, RuntimeError, TypeError, ValueError):
            dt = 0.05
        clock_s = float(getattr(self.env.unwrapped, "steps", 0)) * max(dt, 1.0e-6)
        phase_name = self._phase_name()
        reset_index = int(getattr(self._runtime_agent, "reset_index", 0))
        self._last_runtime_step = self._runtime_agent.step(
            observation=obs,
            clock_s=clock_s,
            observation_version=f"obs:{int(getattr(self.env.unwrapped, 'steps', 0))}:reset:{reset_index}",
            context={"observation": obs, "phase_name": phase_name},
        )
        return np.asarray(self._last_runtime_step.action, dtype=np.float32).reshape(-1)

    def close(self) -> None:
        if self._runtime_agent is not None:
            self._runtime_agent.close()
        self._runtime_agent = None
        self._runtime_selection = None
        self._last_runtime_step = None
        self._model = None
