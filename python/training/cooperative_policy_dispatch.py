"""Route-aware cooperative policy dispatch.

The cooperative runtime owns slot ordering and advances a shared world once per
call to ``env.step``.  This module owns only the policy-side operation: select
the model for each declared ``policy_route``, predict actions for that route's
slots, and scatter the results back into the runtime's canonical flat slot
order.  It deliberately does not implement a second environment or a second
world-step loop.
"""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
import os
from typing import Any, Mapping

import numpy as np

from python.composition.declarations import ContentPin
from python.rl.policy_algo.model_contracts import launch_decision_surface_active
from python.rl.sb3_checkpoint_resource import SB3CheckpointSelection, require_receipt_sha256


class CooperativePolicyDispatchError(ValueError):
    """Raised when route configuration or a policy output is unsafe to use."""


def _route_name(value: Any, context: str) -> str:
    route = value.strip() if isinstance(value, str) else ""
    if not route:
        raise CooperativePolicyDispatchError(f"{context} must be a non-empty route name")
    return route


@dataclass(frozen=True)
class CooperativePolicyLoad:
    """Detached loader inputs for one route, not a loaded model or a grant."""

    model_path: str
    expected_config: dict[str, Any] | None
    resource_selection: SB3CheckpointSelection | None
    receipt_sha256: str | None = None


def _route_pin(value: Any) -> ContentPin:
    if not isinstance(value, Mapping) or value.keys() != {"profile", "digest"}:
        raise CooperativePolicyDispatchError("route pin requires profile and digest")
    return ContentPin(value["profile"], value["digest"])


def _policy_load(value: Any, *, route: str, launch: bool, directory: str | None) -> CooperativePolicyLoad:
    fields = {"model_path": value} if isinstance(value, str) else value
    if not isinstance(fields, Mapping) or set(fields) - {
        "model_path", "path", "model_pin", "sidecar_pin", "expected_config", "receipt_sha256",
    }:
        raise CooperativePolicyDispatchError(f"invalid policy_models declaration for {route!r}")
    if ("model_path" in fields) == ("path" in fields):
        raise CooperativePolicyDispatchError(f"policy_models[{route!r}] requires exactly one model_path or path")
    path = fields.get("model_path", fields.get("path"))
    if not isinstance(path, str) or not path.strip():
        raise CooperativePolicyDispatchError(f"policy_models[{route!r}] requires a non-empty model_path")
    path = path.strip()
    if directory is not None:
        path = os.path.abspath(os.path.join(directory, path))
        if not path.endswith(".zip"):
            path += ".zip"
    # The outer dispatch config is not the config that produced each checkpoint.
    config = fields.get("expected_config")
    requires_pair = isinstance(config, dict) and launch_decision_surface_active(config)
    if (launch or "expected_config" in fields) and not requires_pair:
        raise CooperativePolicyDispatchError(f"launch route {route!r} requires its producer's expected_config")
    selection = None
    if "model_pin" in fields or "sidecar_pin" in fields:
        if "model_pin" not in fields or requires_pair != ("sidecar_pin" in fields):
            raise CooperativePolicyDispatchError(f"incomplete or unused checkpoint pins for route {route!r}")
        try:
            selection = SB3CheckpointSelection(
                _route_pin(fields["model_pin"]), _route_pin(fields["sidecar_pin"]) if requires_pair else None,
            )
        except (TypeError, ValueError) as exc:
            raise CooperativePolicyDispatchError(f"invalid checkpoint pins for route {route!r}: {exc}") from exc
    receipt = None
    if "receipt_sha256" in fields:
        if selection is not None:
            raise CooperativePolicyDispatchError(f"conflicting checkpoint selections for route {route!r}")
        try:
            receipt = require_receipt_sha256(fields["receipt_sha256"])
        except (TypeError, ValueError) as exc:
            raise CooperativePolicyDispatchError(f"invalid receipt pin for route {route!r}") from exc
    return CooperativePolicyLoad(path, deepcopy(config), selection, receipt)


def resolve_cooperative_policy_loads(
    train_config: Mapping[str, Any], *, train_config_path: str | None = None,
) -> dict[str, CooperativePolicyLoad]:
    """Validate all route declarations before the first SB3 load."""
    cooperative = train_config.get("cooperative_execution")
    if cooperative is None:
        return {}
    if not isinstance(cooperative, Mapping):
        raise CooperativePolicyDispatchError("cooperative_execution must be an object")
    if "policy_models" not in cooperative:
        return {}
    raw = cooperative["policy_models"]
    if not isinstance(raw, (Mapping, list)) or not raw:
        raise CooperativePolicyDispatchError("policy_models must be a non-empty object or list")
    directory = os.path.dirname(os.path.abspath(train_config_path)) if train_config_path is not None else None
    launch = launch_decision_surface_active(train_config)
    result = {}
    for name, value in (raw.items() if isinstance(raw, Mapping) else enumerate(raw)):
        if isinstance(raw, list):
            if not isinstance(value, Mapping):
                raise CooperativePolicyDispatchError(f"policy_models[{name}] must be an object")
            value = dict(value)
            name = value.pop("route", None)
        route = _route_name(name, "policy_models route")
        if route in result:
            raise CooperativePolicyDispatchError(f"duplicate policy route {route!r}")
        result[route] = _policy_load(value, route=route, launch=launch, directory=directory)
    return result


def resolve_cooperative_policy_models(train_config: Mapping[str, Any]) -> dict[str, str]:
    """Legacy path-only projection. Never strip a route's admission requirements."""
    loads = resolve_cooperative_policy_loads(train_config)
    if any(item.resource_selection is not None or item.expected_config is not None
           or item.receipt_sha256 is not None for item in loads.values()):
        raise CooperativePolicyDispatchError("use resolve_cooperative_policy_loads for selected resources")
    return {route: item.model_path for route, item in loads.items()}


def _slice_observation(observation: Any, indices: list[int]) -> Any:
    """Gather a VecEnv observation in route-slot order."""

    if isinstance(observation, Mapping):
        return {key: _slice_observation(value, indices) for key, value in observation.items()}
    array = np.asarray(observation)
    if array.ndim == 0:
        raise CooperativePolicyDispatchError("observation must have a slot dimension")
    return np.asarray(array[indices])


def _scatter_action(actions: Any, indices: list[int], total_slots: int, *, route: str) -> np.ndarray:
    array = np.asarray(actions)
    if array.ndim == 0:
        if len(indices) != 1:
            raise CooperativePolicyDispatchError(
                f"policy route {route!r} returned a scalar for {len(indices)} slots"
            )
        array = array.reshape(1)
    if array.shape[0] != len(indices):
        # SB3 may return a single action vector for a one-slot route.
        if len(indices) == 1 and array.ndim >= 1 and array.shape[0] != 1:
            array = np.expand_dims(array, axis=0)
        else:
            raise CooperativePolicyDispatchError(
                f"policy route {route!r} returned {array.shape[0]} actions for {len(indices)} slots"
            )
    if not np.issubdtype(array.dtype, np.number):
        raise CooperativePolicyDispatchError(f"policy route {route!r} returned non-numeric actions")
    if not np.all(np.isfinite(array.astype(np.float64, copy=False))):
        raise CooperativePolicyDispatchError(f"policy route {route!r} returned non-finite actions")
    return array


@dataclass(frozen=True)
class CooperativeRouteLayout:
    """Validated route-to-flat-slot mapping."""

    slots_by_route: dict[str, tuple[int, ...]]
    total_slots: int

    @classmethod
    def from_env(cls, env: Any) -> "CooperativeRouteLayout":
        raw = env.slot_indices_by_policy_route()
        if not isinstance(raw, Mapping):
            raise CooperativePolicyDispatchError("environment route layout must be a mapping")
        slots_by_route: dict[str, tuple[int, ...]] = {}
        seen: set[int] = set()
        max_slot = -1
        for raw_route, raw_indices in raw.items():
            route = _route_name(raw_route, "environment policy route")
            if route in slots_by_route:
                raise CooperativePolicyDispatchError(f"duplicate environment route {route!r}")
            try:
                indices = tuple(int(index) for index in raw_indices)
            except (TypeError, ValueError) as exc:
                raise CooperativePolicyDispatchError(
                    f"environment route {route!r} has invalid slot indices"
                ) from exc
            if not indices:
                raise CooperativePolicyDispatchError(f"environment route {route!r} has no slots")
            if any(index < 0 for index in indices):
                raise CooperativePolicyDispatchError(f"environment route {route!r} has negative slot index")
            if len(set(indices)) != len(indices):
                raise CooperativePolicyDispatchError(f"environment route {route!r} repeats a slot index")
            overlap = seen.intersection(indices)
            if overlap:
                raise CooperativePolicyDispatchError(f"slot indices belong to multiple routes: {sorted(overlap)}")
            seen.update(indices)
            max_slot = max(max_slot, max(indices))
            slots_by_route[route] = indices
        if not slots_by_route:
            raise CooperativePolicyDispatchError("environment has no policy routes")
        expected = set(range(max_slot + 1))
        if seen != expected:
            missing = sorted(expected - seen)
            raise CooperativePolicyDispatchError(f"environment route layout has missing slots: {missing}")
        return cls(slots_by_route=slots_by_route, total_slots=max_slot + 1)


class CooperativeRoutePolicyDispatcher:
    """Predict route-specific actions and scatter them into flat VecEnv order."""

    def __init__(self, models: Mapping[str, Any], layout: CooperativeRouteLayout):
        if not isinstance(models, Mapping) or not models:
            raise CooperativePolicyDispatchError("at least one route model is required")
        normalized: dict[str, Any] = {}
        for raw_route, model in models.items():
            route = _route_name(raw_route, "model route")
            if model is None or not callable(getattr(model, "predict", None)):
                raise CooperativePolicyDispatchError(f"model for route {route!r} has no predict()")
            if route in normalized:
                raise CooperativePolicyDispatchError(f"duplicate model route {route!r}")
            normalized[route] = model
        expected = set(layout.slots_by_route)
        actual = set(normalized)
        if actual != expected:
            missing = sorted(expected - actual)
            extra = sorted(actual - expected)
            raise CooperativePolicyDispatchError(
                f"route model mismatch; missing={missing!r} extra={extra!r}"
            )
        self._models = normalized
        self.layout = layout

    @property
    def routes(self) -> tuple[str, ...]:
        return tuple(self.layout.slots_by_route)

    def predict_actions(self, observation: Any, *, deterministic: bool = True) -> np.ndarray:
        if isinstance(observation, Mapping):
            first_value = next(iter(observation.values()), None)
            if first_value is None:
                raise CooperativePolicyDispatchError("observation mapping is empty")
            observed_slots = int(np.asarray(first_value).shape[0])
        else:
            observed_slots = int(np.asarray(observation).shape[0])
        if observed_slots != self.layout.total_slots:
            raise CooperativePolicyDispatchError(
                f"observation has {observed_slots} slots; expected {self.layout.total_slots}"
            )

        scattered: np.ndarray | None = None
        for route, indices_tuple in self.layout.slots_by_route.items():
            indices = list(indices_tuple)
            route_obs = _slice_observation(observation, indices)
            route_actions, _state = self._models[route].predict(route_obs, deterministic=bool(deterministic))
            route_array = _scatter_action(route_actions, indices, self.layout.total_slots, route=route)
            if scattered is None:
                scattered = np.empty((self.layout.total_slots,) + route_array.shape[1:], dtype=route_array.dtype)
            elif scattered.shape[1:] != route_array.shape[1:]:
                raise CooperativePolicyDispatchError(
                    f"policy route {route!r} action shape {route_array.shape[1:]} does not match {scattered.shape[1:]}"
                )
            scattered[indices] = route_array
        assert scattered is not None
        return scattered

    def predict(self, observation: Any, *, deterministic: bool = True):
        """SB3-compatible predict result: ``(flat_actions, recurrent_state)``."""

        return self.predict_actions(observation, deterministic=deterministic), None

    def step(self, env: Any, observation: Any, *, deterministic: bool = True):
        """Predict all route actions and invoke exactly one shared env.step."""

        actions, _state = self.predict(observation, deterministic=deterministic)
        return env.step(actions)


__all__ = [
    "CooperativePolicyDispatchError",
    "CooperativePolicyLoad",
    "CooperativeRouteLayout",
    "CooperativeRoutePolicyDispatcher",
    "resolve_cooperative_policy_loads",
    "resolve_cooperative_policy_models",
]
