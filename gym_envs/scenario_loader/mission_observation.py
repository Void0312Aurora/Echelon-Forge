import ef_py
import numpy as np

from gym_envs import observation_view
from python.mission_obs_taxonomy import (
    MISSION_OBS_NAVAL_SCREEN_STATION_V1,
    mission_obs_mode_code,
    mission_observation_adapter_kind,
    mission_observation_compiled_fallback_mode,
    mission_observation_dim,
    mission_observation_field_names,
    mission_observation_owner,
    mission_observation_python_owned,
    mission_observation_uses_maintained_adapter,
)
from python.scenario.runtime import find_active_roster_member
from python.tasking_contracts.common.bridge_views import loader_owned_runtime_view, mission_command_view

from .common import formation_role_code_from_member


# G4 information-state declaration (architecture design doc §3/§15; facility in
# python/architecture/information_layer.py). This adapter produces the policy
# observation vector (Agent Observation). The Python-owned modes read
# authoritative truth (truth.contacts / missiles_remaining / x,y) and the support
# report chain. As of the T8 second slice those reads flow through the declared
# observation view (observation_view own-ship / track / Shared-Tactical-Picture
# faces), which owns the raw truth/runtime-view access; TL1/TL2 are converged and
# TL3 (report chain) is routed through the view's Shared-Tactical-Picture face.
# Pure metadata; no runtime cost.
INFORMATION_LAYER_CONSUMED = ("World Truth", "Shared Tactical Picture")
INFORMATION_LAYER_PRODUCED = ("Agent Observation",)
SEMANTIC_STAGE = ("P10 ObservationExport",)


def mission_nav_inputs(loader, truth, inst, route_result):
    if route_result is None or not bool(getattr(route_result, "valid", False)):
        return None
    idx = int(getattr(route_result, "idx", -1))
    if idx < 0 or idx >= len(loader.waypoints):
        return None

    wp = loader.waypoints[idx]
    inputs = ef_py.MissionNavInputs()
    inputs.own_altitude_m = float(observation_view.own_ship_field(truth, "z", 0.0))
    inputs.truth_heading_deg = float(observation_view.own_ship_field(truth, "heading", 0.0))
    inputs.truth_speed_mps = float(observation_view.own_ship_field(truth, "speed", 0.0))
    inputs.inst_heading_deg = float("nan")
    inputs.inst_ground_track_deg = float("nan")
    inputs.inst_ias_mps = float("nan")
    if inst is not None:
        inputs.inst_heading_deg = loader._instrument_scalar(inst, "heading", 9)
        inputs.inst_ground_track_deg = loader._instrument_scalar(inst, "ground_track", 30)
        inputs.inst_ias_mps = loader._instrument_scalar(inst, "ias", 0)
    inputs.waypoint_altitude_m = float(loader._slot_target_altitude_for_waypoint(wp))
    inputs.cdi_full_scale_m = float(loader._lnav_runtime_cfg.cdi_full_scale_m)
    return inputs


def build_mission_nav_products(loader, route_result, truth, inst):
    inputs = mission_nav_inputs(loader, truth, inst, route_result)
    if inputs is None:
        return None
    products = ef_py.compute_waypoint_mission_nav(route_result, inputs)
    if not bool(getattr(products, "valid", False)):
        return None
    return {
        "active_wp_idx": float(products.active_wp_idx),
        "total_wps": float(products.total_wps),
        "selected_steerpoint": float(products.selected_steerpoint),
        "steerpoint_mode_code": float(products.steerpoint_mode_code),
        "dist_m": float(products.dist_m),
        "xtk_m": float(products.xtk_m),
        "dtg_m": float(products.dtg_m),
        "direct_bearing_deg": float(products.direct_bearing_deg),
        "desired_leg_track_deg": float(products.desired_leg_track_deg),
        "bearing_rel_deg": float(products.bearing_rel_deg),
        "altitude_delta_m": float(products.altitude_delta_m),
        "cdi_norm": float(products.cdi_norm),
        "track_angle_error_deg": float(products.track_angle_error_deg),
        "next_turn_deg": float(products.next_turn_deg),
        "distance_to_turn_m": float(products.distance_to_turn_m),
    }


def cached_waypoint_nav_products(loader, *, truth=None, inst=None):
    cache = getattr(loader, "_runtime_eval_cache", None)
    route_key_ready = isinstance(cache, dict) and "route_guidance_key" in cache
    route_key = cache.get("route_guidance_key") if route_key_ready else None
    if route_key_ready and cache.get("waypoint_nav_products_key") == route_key:
        cached_products = cache.get("waypoint_nav_products")
        return cached_products if cached_products is not None else None

    route_result = loader._query_route_guidance_result(truth=truth, inst=inst)
    route_key_ready = isinstance(cache, dict) and "route_guidance_key" in cache
    route_key = cache.get("route_guidance_key") if route_key_ready else None
    if route_result is None:
        if route_key_ready:
            cache["waypoint_nav_products_key"] = route_key
            cache["waypoint_nav_products"] = None
        return None

    products = build_mission_nav_products(loader, route_result, truth, inst)
    if route_key_ready:
        cache["waypoint_nav_products_key"] = route_key
        cache["waypoint_nav_products"] = products
    return products


def mission_observation_mode_code(mode: str) -> int:
    return int(mission_obs_mode_code(mode))


def python_owned_mission_observation_mode(mode: str | None) -> bool:
    return mission_observation_python_owned(mode)


def build_mission_observation_runtime_inputs(loader, mode: str, *, truth=None, inst=None):
    if python_owned_mission_observation_mode(mode):
        return None
    cmd_view = mission_command_view(loader)
    inputs = ef_py.MissionObservationInputs()
    inputs.mode_code = int(mission_observation_mode_code(mode))
    inputs.command_code = float(cmd_view.int_field("command_code", 0))
    inputs.target_heading_deg = float(cmd_view.float_field("target_heading", 0.0))
    route_target_altitude_m = loader._current_route_target_altitude_m(truth=truth, inst=inst)
    inputs.target_altitude_m = float(
        cmd_view.float_field("target_altitude", 0.0) if route_target_altitude_m is None else route_target_altitude_m
    )
    inputs.target_speed_mps = float(cmd_view.float_field("target_speed", 0.0))
    inputs.takeoff_procedure_code = float(cmd_view.int_field("takeoff_procedure_code", 0))
    inputs.takeoff_clearance_code = float(cmd_view.int_field("takeoff_clearance_code", 0))
    inputs.takeoff_interval_s = float(cmd_view.float_field("takeoff_interval_s", 0.0))
    inputs.runway_slot_code = float(cmd_view.int_field("runway_slot_code", 0))
    inputs.form_offset_x = float(cmd_view.float_field("form_offset_x", 0.0))
    inputs.form_offset_y = float(cmd_view.float_field("form_offset_y", 0.0))
    inputs.form_offset_z = float(cmd_view.float_field("form_offset_z", 0.0))
    if int(inputs.mode_code) in (4, 5):
        member = find_active_roster_member(getattr(loader, "active_roster", None), entity_id=loader.agent_id)
        ref_member = None
        if member is not None and getattr(member, "reference_entity_id", None) is not None:
            ref_member = find_active_roster_member(
                getattr(loader, "active_roster", None),
                entity_id=int(member.reference_entity_id),
            )
        inputs.self_role_code = float(getattr(member, "role_code", 0) or 0)
        inputs.self_formation_role_code = float(formation_role_code_from_member(member))
        inputs.relative_slot_code = float(getattr(member, "relative_slot_code", 0) or 0)
        inputs.reference_relative_slot_code = float(getattr(ref_member, "relative_slot_code", 0) or 0)

    if int(inputs.mode_code) == 0:
        return inputs

    if truth is None:
        truth = loader.get_policy_agent_observation(loader.agent_id)
    if inst is None:
        inst = loader.get_policy_instrument_state(loader.agent_id)
    if truth is not None:
        route_result = loader._query_route_guidance_result(truth=truth, inst=inst)
        if route_result is not None:
            nav_inputs = mission_nav_inputs(loader, truth, inst, route_result)
            if nav_inputs is not None:
                inputs.has_route_guidance = True
                inputs.route_guidance = route_result
                inputs.nav_inputs = nav_inputs
    return inputs


def compiled_mission_observation_enabled(loader) -> bool:
    return bool(getattr(loader, "use_compiled_execution_step_runtime", True)) and hasattr(
        ef_py, "MissionObservationInputs"
    ) and hasattr(ef_py, "compute_mission_observation")


def compute_mission_observation_products(loader, mode: str, *, truth=None, inst=None):
    inputs = build_mission_observation_runtime_inputs(loader, mode, truth=truth, inst=inst)
    return ef_py.compute_mission_observation(inputs)


def get_waypoint_nav_products(loader, *, truth=None, inst=None):
    if truth is None:
        truth = loader.get_policy_agent_observation(loader.agent_id)
        if truth is None:
            return None
    if inst is None:
        inst = loader.get_policy_instrument_state(loader.agent_id)
    return cached_waypoint_nav_products(loader, truth=truth, inst=inst)


def _role_vector(loader):
    member = find_active_roster_member(getattr(loader, "active_roster", None), entity_id=loader.agent_id)
    ref_member = None
    if member is not None and getattr(member, "reference_entity_id", None) is not None:
        ref_member = find_active_roster_member(
            getattr(loader, "active_roster", None),
            entity_id=int(member.reference_entity_id),
        )
    return np.array(
        [
            float(getattr(member, "role_code", 0) or 0),
            float(formation_role_code_from_member(member)),
            float(getattr(member, "relative_slot_code", 0) or 0),
            float(getattr(ref_member, "relative_slot_code", 0) or 0),
        ],
        dtype=np.float32,
    )


def _formation_vector(loader):
    return np.array(
        [
            float(loader.mission_cmd.get("form_offset_x", 0.0)),
            float(loader.mission_cmd.get("form_offset_y", 0.0)),
            float(loader.mission_cmd.get("form_offset_z", 0.0)),
        ],
        dtype=np.float32,
    )


def _takeoff_vector(loader):
    return np.array(
        [
            float(loader.mission_cmd.get("takeoff_procedure_code", 0.0)),
            float(loader.mission_cmd.get("takeoff_clearance_code", 0.0)),
            float(loader.mission_cmd.get("takeoff_interval_s", 0.0)),
            float(loader.mission_cmd.get("runway_slot_code", 0.0)),
        ],
        dtype=np.float32,
    )


def _target_track(truth, target_id: int):
    return observation_view.target_track(truth, target_id)


def _truth_missiles_remaining(truth) -> int | None:
    return observation_view.own_missiles_remaining(truth)


def _air_combat_observed_release_count(loader, truth) -> int:
    try:
        reward_release_count = max(0, int(getattr(loader, "_air_combat_reward_release_count", 0) or 0))
    except (TypeError, ValueError, OverflowError):
        reward_release_count = 0

    current_missiles = _truth_missiles_remaining(truth)
    if current_missiles is None:
        return int(reward_release_count)

    initial_missiles = getattr(loader, "_air_combat_c2_roe_initial_missiles", None)
    if initial_missiles is None:
        initial_missiles = getattr(loader, "_air_combat_reward_prev_missiles", None)
    try:
        initial_missiles = int(initial_missiles)
    except (TypeError, ValueError, OverflowError):
        initial_missiles = int(current_missiles)
    if initial_missiles < int(current_missiles):
        initial_missiles = int(current_missiles)
    setattr(loader, "_air_combat_c2_roe_initial_missiles", int(initial_missiles))

    missile_delta_release_count = max(0, int(initial_missiles) - int(current_missiles))
    return max(int(reward_release_count), int(missile_delta_release_count))


_AIR_COMBAT_C2_ROE_LAUNCH_WINDOW_MIN_RANGE_M = 8000.0
_AIR_COMBAT_C2_ROE_LAUNCH_WINDOW_MAX_RANGE_M = 30000.0
_AIR_COMBAT_C2_ROE_LAUNCH_WINDOW_MAX_TRACK_AGE_S = 5.0
_AIR_COMBAT_C2_ROE_QUALITY_MIN_WINDOW_AGE_STEPS = 32


def _air_combat_c2_roe_policy_fire_mask_open(
    *,
    wcs_state: int,
    authorization_to_fire: bool,
    engage_order_state: int,
    shot_policy_state: int,
    shot_budget_remaining: int,
    pending_assessment: bool,
    target_contact_present: bool,
) -> bool:
    engage_hold = int(engage_order_state) in {3, 4, 5, 6}
    return bool(
        target_contact_present
        and authorization_to_fire
        and int(wcs_state) != 1
        and not engage_hold
        and int(shot_policy_state) > 0
        and int(shot_budget_remaining) > 0
        and not pending_assessment
    )


def _air_combat_c2_roe_launch_window_open(target_track) -> bool:
    if target_track is None:
        return False
    try:
        target_range_m = float(getattr(target_track, "range", 0.0))
    except (AttributeError, TypeError, ValueError, OverflowError):
        target_range_m = 0.0
    try:
        target_track_age_s = float(getattr(target_track, "time_since_update", 0.0))
    except (AttributeError, TypeError, ValueError, OverflowError):
        target_track_age_s = float("inf")
    return bool(
        np.isfinite(target_range_m)
        and _AIR_COMBAT_C2_ROE_LAUNCH_WINDOW_MIN_RANGE_M <= target_range_m <= _AIR_COMBAT_C2_ROE_LAUNCH_WINDOW_MAX_RANGE_M
        and np.isfinite(target_track_age_s)
        and target_track_age_s <= _AIR_COMBAT_C2_ROE_LAUNCH_WINDOW_MAX_TRACK_AGE_S
    )


def _air_combat_c2_roe_window_age(
    loader,
    *,
    attr_name: str,
    step_attr_name: str,
    open_now: bool,
) -> int:
    try:
        step = int(getattr(loader, "steps", 0) or 0)
    except (TypeError, ValueError, OverflowError):
        step = 0
    last_step = getattr(loader, step_attr_name, None)
    if last_step == step:
        try:
            return max(0, int(getattr(loader, attr_name, 0) or 0))
        except (TypeError, ValueError, OverflowError):
            return 0

    previous_age = 0
    try:
        if last_step is not None and int(last_step) <= step:
            previous_age = max(0, int(getattr(loader, attr_name, 0) or 0))
    except (TypeError, ValueError, OverflowError):
        previous_age = 0
    age = previous_age + 1 if bool(open_now) else 0
    setattr(loader, attr_name, int(age))
    setattr(loader, step_attr_name, int(step))
    return int(age)


def _air_combat_c2_roe_age_norm(age_steps: int) -> float:
    return float(np.clip(float(max(0, int(age_steps))) / float(_AIR_COMBAT_C2_ROE_QUALITY_MIN_WINDOW_AGE_STEPS), 0.0, 1.0))


def _air_combat_c2_roe_vector(loader, *, truth=None, inst=None, state_completion: bool = False) -> np.ndarray:
    _ = inst
    if truth is None:
        truth = loader.get_policy_agent_observation(loader.agent_id)
    cmd_view = mission_command_view(loader)

    assigned_target_id = int(cmd_view.int_field("assigned_target_id", 0))
    target_id = assigned_target_id if assigned_target_id > 0 else int(getattr(loader, "primary_target_id", 0) or 0)
    target_track = _target_track(truth, target_id)
    target_contact_present = 1.0 if target_track is not None else 0.0
    target_range_m = float(getattr(target_track, "range", 0.0) or 0.0) if target_track is not None else 0.0
    target_track_age_s = (
        float(getattr(target_track, "time_since_update", 0.0) or 0.0) if target_track is not None else 0.0
    )
    track_identity = int(getattr(target_track, "classification", 0) or 0) if target_track is not None else 0
    target_identity = cmd_view.int_field(
        "target_identity_state",
        cmd_view.int_field("threat_state", track_identity),
    )
    wcs_state = int(cmd_view.int_field("wcs_state", 1))
    authorization_to_fire = bool(cmd_view.bool_field("authorization_to_fire", False))
    engage_order_state = int(cmd_view.int_field("engage_order_state", 0))
    shot_policy_state = int(cmd_view.int_field("shot_policy_state", 0))
    shot_budget_remaining = max(0, int(cmd_view.int_field("shot_budget_remaining", 0)))
    release_count = _air_combat_observed_release_count(loader, truth)
    if release_count > 0 and shot_budget_remaining > 0:
        shot_budget_remaining = max(0, int(shot_budget_remaining) - int(release_count))
    pending_assessment = bool(cmd_view.bool_field("pending_assessment", False))
    if release_count > 0 and shot_policy_state == 1:
        pending_assessment = True
    own_missiles_in_flight_count = max(
        int(cmd_view.int_field("own_missiles_in_flight_count", 0)),
        int(release_count),
    )

    base_values = [
        float(cmd_view.int_field("command_code", 0)),
        float(cmd_view.float_field("target_heading", 0.0)),
        float(cmd_view.float_field("target_altitude", 0.0)),
        float(cmd_view.float_field("target_speed", 0.0)),
        float(cmd_view.int_field("roe_state", 0)),
        float(wcs_state),
        1.0 if authorization_to_fire else 0.0,
        float(cmd_view.int_field("engagement_authority_holder_id", 0)),
        float(cmd_view.int_field("engagement_authority_grantor_id", 0)),
        float(assigned_target_id),
        float(cmd_view.int_field("assigned_target_track_id", 0)),
        float(cmd_view.int_field("assigned_target_source_id", 0)),
        float(cmd_view.float_field("assigned_target_snapshot_time_s", 0.0)),
        float(target_identity),
        float(engage_order_state),
        float(shot_policy_state),
        float(shot_budget_remaining),
        1.0 if bool(pending_assessment) else 0.0,
        float(own_missiles_in_flight_count),
        float(target_contact_present),
    ]
    if not bool(state_completion):
        return np.array(base_values, dtype=np.float32)

    fire_mask_open = _air_combat_c2_roe_policy_fire_mask_open(
        wcs_state=int(wcs_state),
        authorization_to_fire=bool(authorization_to_fire),
        engage_order_state=int(engage_order_state),
        shot_policy_state=int(shot_policy_state),
        shot_budget_remaining=int(shot_budget_remaining),
        pending_assessment=bool(pending_assessment),
        target_contact_present=bool(target_contact_present > 0.5),
    )
    launch_window_open = _air_combat_c2_roe_launch_window_open(target_track)
    legal_open_age_steps = _air_combat_c2_roe_window_age(
        loader,
        attr_name="_air_combat_c2_roe_legal_open_age_steps",
        step_attr_name="_air_combat_c2_roe_legal_open_age_step_key",
        open_now=bool(fire_mask_open),
    )
    launch_window_age_steps = _air_combat_c2_roe_window_age(
        loader,
        attr_name="_air_combat_c2_roe_launch_window_age_steps",
        step_attr_name="_air_combat_c2_roe_launch_window_age_step_key",
        open_now=bool(fire_mask_open and launch_window_open),
    )
    quality_window_ready = bool(
        fire_mask_open
        and launch_window_open
        and int(legal_open_age_steps) >= int(_AIR_COMBAT_C2_ROE_QUALITY_MIN_WINDOW_AGE_STEPS)
    )
    return np.array(
        [
            *base_values,
            1.0 if fire_mask_open else 0.0,
            1.0 if launch_window_open else 0.0,
            1.0 if quality_window_ready else 0.0,
            float(legal_open_age_steps),
            _air_combat_c2_roe_age_norm(int(legal_open_age_steps)),
            float(launch_window_age_steps),
            _air_combat_c2_roe_age_norm(int(launch_window_age_steps)),
            float(target_range_m),
            float(target_track_age_s),
        ],
        dtype=np.float32,
    )


def _support_entity_ids(loader) -> list[int]:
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


def _support_has_target_track(runtime_view, support_ids: list[int], target_id: int) -> bool:
    if int(target_id) <= 0:
        return False
    for entity_id in support_ids:
        try:
            obs = observation_view.support_agent_observation(runtime_view, int(entity_id))
        except RuntimeError as exc:
            if str(exc) == "SimulationKernel::get_agent_observation cannot be used after shutdown":
                continue
            raise
        if _target_track(obs, int(target_id)) is not None:
            return True
    return False


def _support_received_target_report(runtime_view, support_ids: list[int], target_id: int) -> bool:
    if int(target_id) <= 0:
        return False
    for entity_id in support_ids:
        messages = observation_view.support_unit_messages_optional(runtime_view, int(entity_id)) or []
        for msg in messages:
            try:
                if int(getattr(msg, "entity_ref", 0)) == int(target_id):
                    return True
            except (AttributeError, TypeError, ValueError, OverflowError):
                continue
    return False


def _first_support_position(runtime_view, support_ids: list[int]) -> tuple[float, float] | None:
    for entity_id in support_ids:
        try:
            pos = observation_view.support_unit_position(runtime_view, int(entity_id))
        except RuntimeError as exc:
            if str(exc) == "SimulationKernel::get_unit_position cannot be used after shutdown":
                continue
            raise
        if pos is None or len(pos) < 2:
            continue
        return float(pos[0]), float(pos[1])
    return None


def _naval_screen_station_vector(loader, *, truth=None, inst=None) -> np.ndarray:
    _ = inst
    if truth is None:
        truth = loader.get_policy_agent_observation(loader.agent_id)
    task = getattr(loader, "task_order", None)
    cmd_view = mission_command_view(loader)
    mission_cmd = getattr(loader, "mission_cmd", {}) if isinstance(getattr(loader, "mission_cmd", {}), dict) else {}
    runtime_view = loader_owned_runtime_view(loader)

    station_radius_m = float(
        getattr(task, "station_radius_m", 0.0)
        if task is not None
        else cmd_view.float_field("station_radius_m", 0.0)
    )
    station_bearing_deg = float(
        getattr(task, "station_heading_deg", 0.0)
        if task is not None
        else cmd_view.float_field("station_bearing_deg", cmd_view.float_field("target_heading", 0.0))
    )
    support_ids = _support_entity_ids(loader)
    ref_pos = _first_support_position(runtime_view, support_ids)
    own_x = float(observation_view.own_ship_field(truth, "x", 0.0)) if truth is not None else 0.0
    own_y = float(observation_view.own_ship_field(truth, "y", 0.0)) if truth is not None else 0.0
    own_relative_x_m = 0.0
    own_relative_y_m = 0.0
    desired_relative_x_m = 0.0
    desired_relative_y_m = 0.0
    station_error_m = 0.0
    separation_m = 0.0
    separation_error_m = 0.0
    if ref_pos is not None:
        ref_x, ref_y = ref_pos
        own_relative_x_m = own_x - ref_x
        own_relative_y_m = own_y - ref_y
        heading_rad = np.deg2rad(station_bearing_deg)
        desired_relative_x_m = float(np.sin(heading_rad) * station_radius_m)
        desired_relative_y_m = float(np.cos(heading_rad) * station_radius_m)
        station_error_m = float(
            np.hypot(desired_relative_x_m - own_relative_x_m, desired_relative_y_m - own_relative_y_m)
        )
        separation_m = float(np.hypot(own_relative_x_m, own_relative_y_m))
        separation_error_m = float(separation_m - station_radius_m)

    target_id = int(getattr(loader, "primary_target_id", 0) or mission_cmd.get("assigned_target_id", 0) or 0)
    target_contact_present = 1.0 if _target_track(truth, target_id) is not None else 0.0
    support_track_present = 1.0 if _support_has_target_track(runtime_view, support_ids, target_id) else 0.0
    report_chain_seen = 1.0 if _support_received_target_report(runtime_view, support_ids, target_id) else 0.0
    if report_chain_seen <= 0.0 and support_track_present > 0.0:
        report_chain_seen = 0.5

    station_norm = max(1.0, station_radius_m)
    member = find_active_roster_member(getattr(loader, "active_roster", None), entity_id=getattr(loader, "agent_id", 0))
    ref_member = None
    if member is not None and getattr(member, "reference_entity_id", None) is not None:
        ref_member = find_active_roster_member(
            getattr(loader, "active_roster", None),
            entity_id=int(member.reference_entity_id),
        )

    return np.array(
        [
            float(cmd_view.int_field("command_code", 0)),
            float(cmd_view.float_field("target_heading", 0.0)),
            float(cmd_view.float_field("target_speed", 0.0)),
            float(station_radius_m),
            float(station_bearing_deg),
            float(station_error_m),
            float(station_error_m / station_norm),
            float(separation_m),
            float(separation_error_m),
            float(own_relative_x_m),
            float(own_relative_y_m),
            float(desired_relative_x_m),
            float(desired_relative_y_m),
            float(target_contact_present),
            float(support_track_present),
            float(report_chain_seen),
            float(cmd_view.int_field("roe_state", 0)),
            1.0 if bool(cmd_view.bool_field("authorization_to_fire", False)) else 0.0,
            float(target_id),
            float(cmd_view.int_field("assigned_target_source_id", 0)),
            float(getattr(member, "role_code", 0) or 0),
            float(getattr(member, "relative_slot_code", 0) or 0),
            float(getattr(ref_member, "relative_slot_code", 0) or 0),
        ],
        dtype=np.float32,
    )


def _mission_observation_adapter_diagnostic(
    *,
    mode: str,
    vector: np.ndarray,
) -> dict[str, object]:
    mode_norm = str(mode).strip().lower()
    return {
        "mission_obs_mode": mode_norm,
        "adapter_kind": mission_observation_adapter_kind(mode_norm),
        "owner": mission_observation_owner(mode_norm),
        "compiled_fallback_mode": mission_observation_compiled_fallback_mode(mode_norm),
        "policy_vector_source": "scenario_loader_mission_observation",
        "policy_vector_dim": int(np.asarray(vector, dtype=np.float32).reshape(-1).size),
        "expected_vector_dim": int(mission_observation_dim(mode_norm)),
        "field_names": mission_observation_field_names(mode_norm),
        "compatibility_only": False,
        "maintained_adapter": bool(mission_observation_uses_maintained_adapter(mode_norm)),
        "air_takeoff_formation_fallback": False,
    }


def _record_mission_observation_adapter(loader, *, mode: str, vector: np.ndarray) -> None:
    diagnostic = _mission_observation_adapter_diagnostic(mode=mode, vector=vector)
    setattr(loader, "_mission_observation_adapter", dict(diagnostic))
    if str(mode).strip().lower() == MISSION_OBS_NAVAL_SCREEN_STATION_V1:
        setattr(loader, "_naval_screen_station_v1_observation_adapter", dict(diagnostic))


def get_python_owned_mission_observation(loader, mode: str, *, truth=None, inst=None):
    mode_norm = str(mode).strip().lower()
    if mode_norm == "naval_screen_station_v1":
        vector = _naval_screen_station_vector(loader, truth=truth, inst=inst)
        _record_mission_observation_adapter(loader, mode=mode_norm, vector=vector)
        return vector
    if mode_norm == "air_combat_c2_roe_v1":
        return _air_combat_c2_roe_vector(loader, truth=truth, inst=inst)
    if mode_norm == "air_combat_c2_roe_v2":
        return _air_combat_c2_roe_vector(loader, truth=truth, inst=inst, state_completion=True)
    raise ValueError(f"Unknown Python-owned mission observation mode: {mode!r}")


def get_mission_observation(loader, mode: str = "basic", *, truth=None, inst=None):
    mode_norm = str(mode).strip().lower()
    _ = mission_observation_mode_code(mode_norm)
    if python_owned_mission_observation_mode(mode_norm):
        return get_python_owned_mission_observation(loader, mode_norm, truth=truth, inst=inst)

    if compiled_mission_observation_enabled(loader):
        cached = loader._get_cached_step_evaluation(truth=truth, inst_obj=inst, mission_obs_mode=mode_norm)
        if isinstance(cached, dict):
            frame_products = cached.get("frame_products")
            if frame_products is not None and bool(getattr(frame_products, "mission_observation_evaluated", False)):
                return np.asarray(frame_products.mission_observation.values, dtype=np.float32)
        products = compute_mission_observation_products(loader, mode_norm, truth=truth, inst=inst)
        return np.asarray(products.values, dtype=np.float32)

    base = np.array(
        [
            float(loader.mission_cmd["command_code"]),
            float(loader.mission_cmd["target_heading"]),
            float(loader.mission_cmd["target_altitude"]),
            float(loader.mission_cmd["target_speed"]),
        ],
        dtype=np.float32,
    )
    if mode_norm in ("", "basic"):
        return base

    products = get_waypoint_nav_products(loader, truth=truth, inst=inst)
    if products is None:
        nav_zeros = np.zeros((7 if mode_norm == "nav_v1" else 10,), dtype=np.float32)
        if mode_norm in ("nav_v2_formation_v1", "nav_v2_formation_role_v1", "nav_v2_cooperative_takeoff_v1"):
            formation = _formation_vector(loader)
            if mode_norm in ("nav_v2_formation_role_v1", "nav_v2_cooperative_takeoff_v1"):
                role = _role_vector(loader)
                if mode_norm == "nav_v2_cooperative_takeoff_v1":
                    return np.concatenate([base, nav_zeros, _takeoff_vector(loader), formation, role], axis=0)
                return np.concatenate([base, nav_zeros, formation, role], axis=0)
            return np.concatenate([base, nav_zeros, formation], axis=0)
        return np.concatenate([base, nav_zeros], axis=0)

    if mode_norm == "nav_v1":
        nav = np.array(
            [
                float(products["active_wp_idx"]),
                float(products["total_wps"]),
                float(products["dist_m"]),
                float(products["xtk_m"]),
                float(products["dtg_m"]),
                float(products["direct_bearing_deg"]),
                float(products["desired_leg_track_deg"]),
            ],
            dtype=np.float32,
        )
        return np.concatenate([base, nav], axis=0)

    nav2 = np.array(
        [
            float(products["selected_steerpoint"]),
            float(products["steerpoint_mode_code"]),
            float(products["dist_m"]),
            float(products["bearing_rel_deg"]),
            float(products["altitude_delta_m"]),
            float(products["cdi_norm"]),
            float(products["track_angle_error_deg"]),
            float(products["dtg_m"]),
            float(products["next_turn_deg"]),
            float(products["distance_to_turn_m"]),
        ],
        dtype=np.float32,
    )
    if mode_norm in ("nav_v2_formation_v1", "nav_v2_formation_role_v1", "nav_v2_cooperative_takeoff_v1"):
        formation = _formation_vector(loader)
        if mode_norm in ("nav_v2_formation_role_v1", "nav_v2_cooperative_takeoff_v1"):
            role = _role_vector(loader)
            if mode_norm == "nav_v2_cooperative_takeoff_v1":
                return np.concatenate([base, nav2, _takeoff_vector(loader), formation, role], axis=0)
            return np.concatenate([base, nav2, formation, role], axis=0)
        return np.concatenate([base, nav2, formation], axis=0)
    return np.concatenate([base, nav2], axis=0)
