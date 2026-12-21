from __future__ import annotations

import math
from typing import Any

import numpy as np

from gym_envs import observation_view
from python.tasking_contracts.common.bridge_views import mission_command_dict


# G4 information-state declaration (architecture design doc §3/§15; facility in
# python/architecture/information_layer.py). This reward surface consumes
# authoritative truth (own truth.x,y, target truth.contacts) plus other-unit
# position/observation reads and the support report chain. As of the T8 second
# slice those reads flow through the declared observation view (observation_view
# own-ship / track / Shared-Tactical-Picture faces), which owns the raw truth/sim
# access; TL8 is converged and TL9 (report chain) is routed through the view's
# Shared-Tactical-Picture face. Reward is an output, not an information layer, so
# PRODUCED is empty. Pure metadata; no runtime cost.
INFORMATION_LAYER_CONSUMED = ("World Truth", "Shared Tactical Picture")
INFORMATION_LAYER_PRODUCED = ()
SEMANTIC_STAGE = ("P10 ObservationExport",)


def _is_naval_profile(loader: Any) -> bool:
    scenario = getattr(loader, "scenario_data", {}) if loader is not None else {}
    mission = mission_command_dict(loader) if loader is not None else {}
    task = getattr(loader, "task_order", None)
    candidates = [
        scenario.get("tasking_profile") if isinstance(scenario, dict) else None,
        mission.get("tasking_profile") if isinstance(mission, dict) else None,
        getattr(task, "tasking_profile", None),
        getattr(task, "service_profile", None),
    ]
    for value in candidates:
        text = str(value).strip().lower()
        if text in {"naval", "navy"} or "navy" in text:
            return True
    return False


def _cfg_float(cfg: dict[str, Any], name: str, default: float) -> float:
    try:
        return float(cfg.get(name, default))
    except (TypeError, ValueError, OverflowError):
        return float(default)


# Terms this surface computes on every step, whatever the geometry, as opposed to
# terms gated on an event (contact, shared track, ROE hold, an action having been
# taken). A declared term must appear in the breakdown even when its value is
# exactly zero, because the surface is observed as a key set: the station policy
# test and `tools/eval/naval_station_policy_eval.py` both read the emitted names,
# and the eval gate fails the run on `required_reward_terms_missing`. `_add_term`
# drops exact zeros to keep shared breakdowns sparse, and a ship sitting exactly on
# station has zero station error and exactly zero separation error — precisely the
# state in which a dropped key reads as "the term is missing" rather than as "the
# term is zero".
DECLARED_NAVAL_TERMS = frozenset(
    {
        "naval_station_error_penalty",
        "naval_screen_separation_penalty",
    }
)


def _add_term(rb: dict[str, float], name: str, value: float) -> float:
    v = float(value)
    if v != 0.0:
        rb[name] = float(rb.get(name, 0.0) + v)
    return v


def _add_declared_term(rb: dict[str, float], name: str, value: float) -> float:
    """Record a declared naval surface term, including an exactly-zero value.

    See `DECLARED_NAVAL_TERMS`. Terms gated on an event stay on `_add_term`, so an
    absent gated term keeps meaning "the event did not happen".
    """
    v = float(value)
    rb[name] = float(rb.get(name, 0.0) + v)
    return v


def _merge_naval_terms(rb: dict[str, float], terms: dict[str, float]) -> None:
    """Merge a computed term dict into the breakdown, declared terms included.

    The merge is where the zero got dropped a second time: `_station_reward_terms`
    can record a declared zero, and merging its dict with `_add_term` discarded it
    again, so the fix has to live on both sides of the boundary.
    """
    for name, value in terms.items():
        if name in DECLARED_NAVAL_TERMS:
            _add_declared_term(rb, name, value)
        else:
            _add_term(rb, name, value)


def _entity_position(sim: Any, entity_id: int) -> tuple[float, float] | None:
    if sim is None or entity_id <= 0:
        return None
    try:
        pos = observation_view.support_unit_position(sim, int(entity_id))
    except (AttributeError, RuntimeError, TypeError, ValueError):
        return None
    if pos is None or len(pos) < 2:
        return None
    return float(pos[0]), float(pos[1])


def _target_track(truth: Any, target_id: int) -> Any | None:
    # Naval guard variant (target_id <= 0, uncoerced) -- distinct from the
    # mission-observation variant; see observation_view.naval_target_track.
    return observation_view.naval_target_track(truth, target_id)


def _support_entity_ids(loader: Any) -> list[int]:
    agent_id = int(getattr(loader, "agent_id", 0) or 0)
    out: list[int] = []
    for member in list(getattr(loader, "active_roster", []) or []):
        try:
            entity_id = int(getattr(member, "entity_id", 0) or 0)
            if entity_id <= 0 or entity_id == agent_id:
                continue
            reference_id = int(getattr(member, "reference_entity_id", 0) or 0)
            if reference_id == agent_id or not bool(getattr(member, "is_agent", True)):
                out.append(entity_id)
        except (AttributeError, TypeError, ValueError, OverflowError):
            continue
    return out


def _support_has_target_track(sim: Any, support_ids: list[int], target_id: int) -> bool:
    if sim is None or target_id <= 0:
        return False
    for entity_id in support_ids:
        try:
            obs = observation_view.support_agent_observation(sim, int(entity_id))
        except (AttributeError, RuntimeError, TypeError, ValueError):
            continue
        if _target_track(obs, target_id) is not None:
            return True
    return False


def _support_has_shared_target_track(sim: Any, support_ids: list[int], target_id: int) -> bool:
    if sim is None or target_id <= 0:
        return False
    for entity_id in support_ids:
        try:
            obs = observation_view.support_agent_observation(sim, int(entity_id))
        except (AttributeError, RuntimeError, TypeError, ValueError):
            continue
        track = _target_track(obs, target_id)
        if track is None:
            continue
        try:
            if int(getattr(track, "source", 0)) == 3:
                return True
        except (AttributeError, TypeError, ValueError, OverflowError):
            continue
    return False


def _support_received_target_report(sim: Any, support_ids: list[int], target_id: int) -> bool:
    if sim is None or target_id <= 0:
        return False
    if not hasattr(sim, "get_unit_messages"):
        return False
    for entity_id in support_ids:
        try:
            messages = list(observation_view.support_unit_messages(sim, int(entity_id)))
        except (AttributeError, RuntimeError, TypeError, ValueError):
            continue
        for msg in messages:
            try:
                if int(getattr(msg, "entity_ref", 0)) == int(target_id):
                    return True
            except (AttributeError, TypeError, ValueError, OverflowError):
                continue
    return False


def _station_reward_terms(loader: Any, sim: Any, truth: Any, cfg: dict[str, Any]) -> tuple[float, dict[str, float], float]:
    task = getattr(loader, "task_order", None)
    if task is None or truth is None:
        return 0.0, {}, 0.0

    agent_id = int(getattr(loader, "agent_id", 0) or 0)
    support_ids = _support_entity_ids(loader)
    if not support_ids:
        return 0.0, {}, 0.0

    ref_pos = _entity_position(sim, support_ids[0])
    if ref_pos is None:
        return 0.0, {}, 0.0

    station_radius_m = max(
        1.0,
        float(getattr(loader, "_naval_station3_eval_radius_m", getattr(task, "station_radius_m", 0.0)) or 0.0),
    )
    station_heading_deg = float(
        getattr(loader, "_naval_station3_eval_heading_deg", getattr(task, "station_heading_deg", 0.0)) or 0.0
    )
    heading_rad = math.radians(station_heading_deg)
    desired_x = float(ref_pos[0]) + math.sin(heading_rad) * station_radius_m
    desired_y = float(ref_pos[1]) + math.cos(heading_rad) * station_radius_m
    own_x = float(observation_view.own_ship_field(truth, "x", 0.0))
    own_y = float(observation_view.own_ship_field(truth, "y", 0.0))
    station_error_m = math.hypot(desired_x - own_x, desired_y - own_y)

    terms: dict[str, float] = {}
    reward = 0.0
    norm_m = max(1.0, _cfg_float(cfg, "naval_station_error_norm_m", 1000.0))
    clip = max(0.0, _cfg_float(cfg, "naval_station_error_clip", 4.0))
    error_norm = station_error_m / norm_m
    if clip > 0.0:
        error_norm = min(error_norm, clip)
    reward += _add_declared_term(
        terms,
        "naval_station_error_penalty",
        -abs(_cfg_float(cfg, "naval_station_error_weight", 0.04)) * error_norm,
    )

    band_m = max(0.0, _cfg_float(cfg, "naval_station_band_m", 750.0))
    if band_m > 0.0 and station_error_m <= band_m:
        reward += _add_term(terms, "naval_station_band_bonus", _cfg_float(cfg, "naval_station_band_bonus", 0.04))

    recovery_weight = max(0.0, _cfg_float(cfg, "naval_station_recovery_progress_weight", 0.0))
    last_station_error = getattr(loader, "_naval_reward_last_station_error_m", None)
    if recovery_weight > 0.0 and last_station_error is not None:
        try:
            progress_m = max(0.0, float(last_station_error) - float(station_error_m))
        except (TypeError, ValueError, OverflowError):
            progress_m = 0.0
        progress_norm_m = max(1.0, _cfg_float(cfg, "naval_station_recovery_progress_norm_m", 100.0))
        progress_clip = max(0.0, _cfg_float(cfg, "naval_station_recovery_progress_clip", 1.0))
        progress_norm = progress_m / progress_norm_m
        if progress_clip > 0.0:
            progress_norm = min(progress_norm, progress_clip)
        reward += _add_term(terms, "naval_station_recovery_progress_bonus", recovery_weight * progress_norm)
    setattr(loader, "_naval_reward_last_station_error_m", float(station_error_m))

    own_ref_sep_m = math.hypot(own_x - float(ref_pos[0]), own_y - float(ref_pos[1]))
    sep_error_m = abs(own_ref_sep_m - station_radius_m)
    sep_norm = sep_error_m / max(1.0, _cfg_float(cfg, "naval_screen_separation_norm_m", 1000.0))
    sep_clip = max(0.0, _cfg_float(cfg, "naval_screen_separation_clip", 4.0))
    if sep_clip > 0.0:
        sep_norm = min(sep_norm, sep_clip)
    reward += _add_declared_term(
        terms,
        "naval_screen_separation_penalty",
        -abs(_cfg_float(cfg, "naval_screen_separation_weight", 0.02)) * sep_norm,
    )

    _ = agent_id
    return reward, terms, station_error_m


def _naval_station_action_penalty_terms(loader: Any, cfg: dict[str, Any]) -> tuple[float, dict[str, float]]:
    action = getattr(loader, "_naval_station3_last_action", None)
    if action is None:
        return 0.0, {}
    arr = np.asarray(action, dtype=np.float32).reshape(-1)
    if arr.size != 3:
        return 0.0, {}

    terms: dict[str, float] = {}
    reward = 0.0
    bearing_weight = abs(_cfg_float(cfg, "naval_station_action_bearing_weight", 0.0))
    radius_weight = abs(_cfg_float(cfg, "naval_station_action_radius_weight", 0.0))
    speed_weight = abs(_cfg_float(cfg, "naval_station_action_speed_weight", 0.0))
    total_weight = abs(_cfg_float(cfg, "naval_station_action_weight", 0.0))

    if bearing_weight > 0.0:
        reward += _add_term(terms, "naval_station_action_bearing_penalty", -bearing_weight * abs(float(arr[0])))
    if radius_weight > 0.0:
        reward += _add_term(terms, "naval_station_action_radius_penalty", -radius_weight * abs(float(arr[1])))
    if speed_weight > 0.0:
        reward += _add_term(terms, "naval_station_action_speed_penalty", -speed_weight * abs(float(arr[2])))
    if total_weight > 0.0:
        norm = min(1.0, float(np.linalg.norm(arr, ord=2) / math.sqrt(3.0)))
        reward += _add_term(terms, "naval_station_action_penalty", -total_weight * norm)

    return reward, terms


def apply_naval_reward_surface(
    loader: Any,
    sim: Any,
    truth: Any,
    *,
    reward: float,
    terminated: bool,
    truncated: bool,
    status: list[float],
    reward_breakdown: dict | None,
) -> tuple[float, bool, bool, list[float], dict[str, float], str | None]:
    cfg = loader.get_rewards_config() if hasattr(loader, "get_rewards_config") else {}
    cfg = cfg if isinstance(cfg, dict) else {}
    naval_profile = _is_naval_profile(loader)
    if naval_profile and bool(cfg.get("naval_suppress_off_runway_penalty", False)):
        raise RuntimeError(
            "naval_suppress_off_runway_penalty is retired; naval profiles must disable "
            "runway/off-runway interpretation before safety rewards are built instead "
            "of cancelling off_runway_penalty afterward."
        )
    if not naval_profile or not bool(cfg.get("naval_reward_enabled", False)):
        return float(reward), bool(terminated), bool(truncated), status, dict(reward_breakdown or {}), None

    next_reward = float(reward)
    rb = {str(key): float(value) for key, value in dict(reward_breakdown or {}).items()}

    station_reward, station_terms, station_error_m = _station_reward_terms(loader, sim, truth, cfg)
    next_reward += station_reward
    _merge_naval_terms(rb, station_terms)

    action_reward, action_terms = _naval_station_action_penalty_terms(loader, cfg)
    next_reward += action_reward
    _merge_naval_terms(rb, action_terms)

    target_id = int(getattr(loader, "primary_target_id", 0) or 0)
    target_track = _target_track(truth, target_id)
    contact_seen = target_track is not None
    support_ids = _support_entity_ids(loader)
    shared_seen = _support_has_target_track(sim, support_ids, target_id)
    report_seen = _support_received_target_report(sim, support_ids, target_id)
    if not report_seen and not hasattr(sim, "get_unit_messages"):
        report_seen = _support_has_shared_target_track(sim, support_ids, target_id)

    if contact_seen:
        next_reward += _add_term(rb, "naval_contact_maintained_bonus", _cfg_float(cfg, "naval_contact_maintained_bonus", 0.01))
        if not bool(getattr(loader, "_naval_reward_contact_acquired", False)):
            loader._naval_reward_contact_acquired = True
            next_reward += _add_term(rb, "naval_contact_acquired_bonus", _cfg_float(cfg, "naval_contact_acquired_bonus", 0.08))
    if shared_seen:
        next_reward += _add_term(rb, "naval_shared_track_bonus", _cfg_float(cfg, "naval_shared_track_bonus", 0.015))
        if not bool(getattr(loader, "_naval_reward_shared_track_seen", False)):
            loader._naval_reward_shared_track_seen = True
            next_reward += _add_term(rb, "naval_shared_track_first_bonus", _cfg_float(cfg, "naval_shared_track_first_bonus", 0.08))
    if report_seen and not bool(getattr(loader, "_naval_reward_report_chain_seen", False)):
        loader._naval_reward_report_chain_seen = True
        next_reward += _add_term(rb, "naval_report_chain_bonus", _cfg_float(cfg, "naval_report_chain_bonus", 0.15))

    mission = mission_command_dict(loader)
    authorization_to_fire = bool(mission.get("authorization_to_fire", False)) if isinstance(mission, dict) else False
    roe_state = int(mission.get("roe_state", 0) or 0) if isinstance(mission, dict) else 0
    assigned_target_id = int(mission.get("assigned_target_id", target_id) or 0) if isinstance(mission, dict) else target_id
    if roe_state > 0 and assigned_target_id == target_id and not authorization_to_fire:
        next_reward += _add_term(rb, "naval_pre_fire_roe_hold_bonus", _cfg_float(cfg, "naval_pre_fire_roe_hold_bonus", 0.01))
    elif authorization_to_fire:
        next_reward += _add_term(
            rb,
            "naval_pre_fire_authorization_penalty",
            -abs(_cfg_float(cfg, "naval_pre_fire_authorization_penalty", 1.0)),
        )

    if len(status) >= 4:
        status[0] = float(station_error_m)
        status[1] = 1.0 if contact_seen else 0.0
        status[2] = 1.0 if report_seen else (0.5 if shared_seen else 0.0)

    return next_reward, bool(terminated), bool(truncated), status, rb, None
