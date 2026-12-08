"""Minimal deterministic CSG-S2-A AAW/CIWS probe on the CPU kernel path."""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

from python.runtime_bootstrap import ensure_repo_imports, resolve_repo_path


SCENARIO_PATH = resolve_repo_path("scenarios", "naval", "csg", "csg_s2_a_aaw_ciws_v1.json")
_DATABASE_PATH = resolve_repo_path("examples", "config", "database")


def _spawn_probe(seed: int, *, target_range_m: float = 900.0):
    ensure_repo_imports()
    import ef_py

    kernel = ef_py.SimulationKernel()
    kernel.reset(int(seed))
    kernel.set_time_step(0.5)
    if not kernel.load_database(_DATABASE_PATH):
        raise RuntimeError("CSG-S2-A database load failed")

    hvu = int(
        kernel.spawn_unit(
            ef_py.Side.Blue,
            "CSG_US_CVN-78_Gerald_R_Ford",
            0.0,
            0.0,
            0.0,
            heading=0.0,
            pitch=0.0,
            roll=0.0,
            vx=0.0,
            vy=0.0,
            vz=0.0,
        )
    )
    ddg = int(
        kernel.spawn_unit(
            ef_py.Side.Blue,
            "DDG-51_Flight_I_USS_Arleigh_Burke",
            0.0,
            0.0,
            0.0,
            heading=0.0,
            pitch=0.0,
            roll=0.0,
            vx=0.0,
            vy=0.0,
            vz=0.0,
        )
    )
    inbound_platform = int(
        kernel.spawn_unit(
            ef_py.Side.Red,
            "DDG-51_Flight_I_USS_Arleigh_Burke",
            0.0,
            float(target_range_m),
            50.0,
            heading=180.0,
            pitch=0.0,
            roll=0.0,
            vx=0.0,
            vy=-250.0,
            vz=0.0,
        )
    )
    inbound_detection = ef_py.Detection()
    inbound_detection.target_id = hvu
    inbound_detection.range = float(target_range_m)
    inbound_detection.bearing = 0.0
    inbound_detection.elevation = 0.0
    inbound_detection.closing_speed = 250.0
    inbound_detection.signal_strength = 1.0
    inbound_detection.sensor_type = int(ef_py.SensorType.Radar)
    inbound_detection.local_sensor_hit = True
    inbound_detection.timestamp = 0.0
    kernel.set_contact_list(inbound_platform, [inbound_detection])
    missile = int(kernel.fire_missile(inbound_platform, hvu))
    if missile <= 0:
        raise RuntimeError("CSG-S2-A inbound VLS missile fixture failed to launch")
    return kernel, hvu, ddg, inbound_platform, missile


def _set_inbound_contact(
    kernel: Any, ddg: int, missile: int, *, range_m: float = 900.0, timestamp_s: float = 0.0
) -> None:
    import ef_py

    detection = ef_py.Detection()
    detection.target_id = missile
    detection.range = float(range_m)
    detection.bearing = 0.0
    detection.elevation = 2.0
    detection.closing_speed = 250.0
    detection.signal_strength = 1.0
    detection.sensor_type = int(ef_py.SensorType.Radar)
    detection.local_sensor_hit = True
    detection.timestamp = float(timestamp_s)
    kernel.set_contact_list(ddg, [detection])


def _warm_tactical_track(kernel: Any, ddg: int, missile_ids: list[int], *, range_m: float) -> None:
    """Run the real sensor/track manager confirmation window before release."""
    for idx in range(3):
        if len(missile_ids) == 1:
            _set_inbound_contact(
                kernel, ddg, missile_ids[0], range_m=range_m, timestamp_s=0.5 * idx
            )
        else:
            _set_release_contact(
                kernel, ddg, missile_ids, range_m=range_m, timestamp_s=0.5 * idx
            )
        kernel.step()


def _set_release_command(
    kernel: Any,
    ddg: int,
    missile: int,
    *,
    roe_state: int,
    authority_holder_id: int,
    authorization_to_fire: bool,
) -> None:
    import ef_py

    command = ef_py.MissionCommand()
    command.active = True
    command.command_code = 34  # kMissionCommandCodeNavalAutoCloseInDefense
    command.roe_state = int(roe_state)
    command.authorization_to_fire = bool(authorization_to_fire)
    command.engagement_authority_holder_id = int(authority_holder_id)
    command.engagement_authority_grantor_id = int(authority_holder_id)
    command.assigned_target_id = int(missile)
    command.assigned_target_track_id = int(missile)
    command.assigned_target_source_id = int(ddg)
    command.assigned_target_snapshot_time_s = 0.0
    kernel.set_mission_command(ddg, command)


def _spawn_bounded_raid(seed: int) -> tuple[Any, int, int, list[int]]:
    import ef_py

    kernel, hvu, ddg, inbound_platform, first_missile = _spawn_probe(seed)
    detection = ef_py.Detection()
    detection.target_id = hvu
    detection.range = 900.0
    detection.bearing = 0.0
    detection.elevation = 0.0
    detection.closing_speed = 250.0
    detection.signal_strength = 1.0
    detection.sensor_type = int(ef_py.SensorType.Radar)
    detection.local_sensor_hit = True
    detection.timestamp = 0.0
    kernel.set_contact_list(inbound_platform, [detection])
    second_missile = int(kernel.fire_missile(inbound_platform, hvu))
    if second_missile <= 0:
        raise RuntimeError("CSG-S2-A bounded raid second missile fixture failed to launch")
    return kernel, hvu, ddg, [first_missile, second_missile]


def _set_release_contact(
    kernel: Any,
    ddg: int,
    missiles: list[int],
    *,
    range_m: float = 900.0,
    timestamp_s: float = 0.0,
) -> None:
    import ef_py

    detections = []
    for missile in missiles:
        detection = ef_py.Detection()
        detection.target_id = int(missile)
        detection.range = float(range_m)
        detection.bearing = 0.0
        detection.elevation = 2.0
        detection.closing_speed = 250.0
        detection.signal_strength = 1.0
        detection.sensor_type = int(ef_py.SensorType.Radar)
        detection.local_sensor_hit = True
        detection.timestamp = float(timestamp_s)
        detections.append(detection)
    kernel.set_contact_list(ddg, detections)


def _deactivate_mission_command(kernel: Any, ddg: int) -> None:
    import ef_py

    command = ef_py.MissionCommand()
    command.active = False
    kernel.set_mission_command(ddg, command)


def _capture_case(
    name: str,
    *,
    seed: int,
    contact: bool,
    roe_state: int,
    authority_holder: int | str,
    authorization_to_fire: bool,
    target_range_m: float = 900.0,
    mount_ready_count: int | None = None,
    mount_last_fire_time: float | None = None,
) -> dict[str, Any]:
    spawn_range_m = 50000.0 if not contact else float(target_range_m)
    kernel, hvu, ddg, _inbound_platform, missile = _spawn_probe(seed, target_range_m=spawn_range_m)
    if contact:
        _warm_tactical_track(kernel, ddg, [missile], range_m=target_range_m)
    effective_authority_holder_id = ddg if authority_holder == "ddg" else int(authority_holder)
    _set_release_command(
        kernel,
        ddg,
        missile,
        roe_state=roe_state,
        authority_holder_id=effective_authority_holder_id,
        authorization_to_fire=authorization_to_fire,
    )
    if mount_ready_count is not None:
        kernel.debug_set_naval_weapon_mount_state(
            ddg,
            3,
            int(mount_ready_count),
            float(mount_last_fire_time if mount_last_fire_time is not None else -1.0),
        )
    before = [int(value) for value in kernel.debug_get_naval_weapon_counts(ddg)]
    hvu_health_before = [float(value) for value in kernel.get_unit_health(hvu)]
    kernel.step()
    after = [int(value) for value in kernel.debug_get_naval_weapon_counts(ddg)]
    events = kernel.export_recent_engagement_events()
    launches = [
        event for event in events.launch_events if str(event.selected_munition) == "naval:ciws"
    ]
    effects = [
        event for event in events.effects_events if str(event.trigger_type) == "naval_ciws_intercept"
    ]
    launch = launches[-1] if launches else None
    ciws_effect = effects[-1] if effects else None
    miss_effect_outcome = (
        str(ciws_effect.outcome_state) if name == "ciws_miss_leaker" and ciws_effect else ""
    )
    leaker_damage_applied = False
    hvu_health_delta = 0.0
    damage_chain = {
        "nearest_approach_event_count": 0,
        "fuze_event_count": 0,
        "proximity_effect_event_count": 0,
        "damage_report_count": 0,
        "damage_chain_valid": False,
        "fuze_triggered": False,
        "fuze_terminal_track_valid": False,
        "fuze_target_detected": False,
        "fuze_detonation_point_source": "",
        "proximity_effect_event_id": 0,
        "damage_report_source_event_id": 0,
    }
    if name == "ciws_miss_leaker" and bool(kernel.is_unit_active(missile)):
        _deactivate_mission_command(kernel, ddg)
        for _ in range(12):
            if not kernel.is_unit_active(missile):
                break
            kernel.step()
        post_damage = kernel.export_recent_engagement_events()
        def entity_id(ref: object) -> int:
            return int(ref.entity_id)
        missile_fuzen = [event for event in post_damage.fuze_evaluation_events
                         if entity_id(event.header.munition) == missile]
        missile_nearest = [event for event in post_damage.nearest_approach_events
                           if entity_id(event.header.munition) == missile]
        missile_effects = [event for event in post_damage.effects_events
                           if str(event.trigger_type) == "proximity_fuze"
                           and entity_id(event.munition) == missile]
        effect_ids = {int(event.event_id) for event in missile_effects}
        missile_damage = [report for report in post_damage.damage_reports
                          if int(report.source_event_id) in effect_ids]
        fuze = missile_fuzen[-1] if missile_fuzen else None
        proximity_effect = missile_effects[-1] if missile_effects else None
        damage_report = missile_damage[-1] if missile_damage else None
        damage_chain.update({
            "nearest_approach_event_count": len(missile_nearest),
            "fuze_event_count": len(missile_fuzen),
            "proximity_effect_event_count": len(missile_effects),
            "damage_report_count": len(missile_damage),
            "fuze_triggered": bool(fuze.triggered) if fuze is not None else False,
            "fuze_terminal_track_valid": bool(fuze.terminal_track_valid) if fuze is not None else False,
            "fuze_target_detected": bool(fuze.target_detected) if fuze is not None else False,
            "fuze_detonation_point_source": str(proximity_effect.detonation_point_source) if proximity_effect is not None else "",
            "proximity_effect_event_id": int(proximity_effect.event_id) if proximity_effect is not None else 0,
            "damage_report_source_event_id": int(damage_report.source_event_id) if damage_report is not None else 0,
        })
        damage_chain["damage_chain_valid"] = bool(
            fuze is not None
            and proximity_effect is not None
            and damage_report is not None
            and fuze.triggered
            and str(proximity_effect.outcome_state) == "damage_applied"
            and int(damage_report.source_event_id) == int(proximity_effect.event_id)
            and entity_id(proximity_effect.target) == hvu
        )
        native_impact = bool(damage_chain["damage_chain_valid"])
        hvu_health_after = [float(value) for value in kernel.get_unit_health(hvu)]
        hvu_health_delta = min(
            (after - before for before, after in zip(hvu_health_before, hvu_health_after)),
            default=0.0,
        )
        leaker_damage_applied = native_impact and hvu_health_delta < 0.0
    target_active = bool(kernel.is_unit_active(missile))
    if name == "accepted_ciws_intercept" and not target_active and ciws_effect is not None:
        termination_reason = "ciws_intercept_hit"
    elif name == "ciws_miss_leaker" and not target_active and leaker_damage_applied:
        termination_reason = "native_proximity_impact"
    elif not target_active:
        termination_reason = "munition_terminated"
    else:
        termination_reason = "release_gate_hold"
    return {
        "case": name,
        "hvu_id": hvu,
        "ddg_id": ddg,
        "target_id": missile,
        "contact": bool(contact),
        "roe_state": int(roe_state),
        "authority_holder_id": int(effective_authority_holder_id),
        "authorization_to_fire": bool(authorization_to_fire),
        "ciws_before": before[3] if len(before) > 3 else None,
        "ciws_after": after[3] if len(after) > 3 else None,
        "ammo_delta": (after[3] - before[3]) if len(before) > 3 and len(after) > 3 else None,
        "launch_count": len(launches),
        "launch_accepted": bool(launch.accepted) if launch is not None else False,
        "selected_launcher": str(launch.selected_launcher) if launch is not None else "",
        "selected_munition": str(launch.selected_munition) if launch is not None else "",
        "cooldown_delta_s": float(launch.cooldown_delta_s) if launch is not None else 0.0,
        "effect_count": len(effects),
        "effect_trigger": str(ciws_effect.trigger_type) if ciws_effect is not None else "",
        "effect_outcome": str(ciws_effect.outcome_state) if ciws_effect is not None else "",
        "miss_effect_outcome": miss_effect_outcome,
        "damage_chain": damage_chain,
        "leaker_damage_applied": leaker_damage_applied,
        "hvu_health_delta": hvu_health_delta,
        "target_active": target_active,
        "termination_reason": termination_reason,
    }


def _capture_layered_aaw(seed: int) -> dict[str, Any]:
    """Run a VLS-SAM area-defense pulse followed by a CIWS leaker pulse."""
    import ef_py

    kernel = ef_py.SimulationKernel()
    kernel.reset(int(seed))
    kernel.set_time_step(0.5)
    if not kernel.load_database(_DATABASE_PATH):
        raise RuntimeError("CSG-S2-A layered AAW database load failed")
    hvu = int(kernel.spawn_unit(ef_py.Side.Blue, "CSG_US_CVN-78_Gerald_R_Ford", 0.0, 0.0, 0.0,
                                heading=0.0, pitch=0.0, roll=0.0, vx=0.0, vy=0.0, vz=0.0))
    ddg = int(kernel.spawn_unit(ef_py.Side.Blue, "DDG-51_Flight_I_USS_Arleigh_Burke", 0.0, 0.0, 0.0,
                                heading=0.0, pitch=0.0, roll=0.0, vx=0.0, vy=0.0, vz=0.0))
    inbound_platform = int(kernel.spawn_unit(
        ef_py.Side.Red, "DDG-51_Flight_I_USS_Arleigh_Burke", 0.0, 15000.0, 50.0,
        heading=180.0, pitch=0.0, roll=0.0, vx=0.0, vy=-180.0, vz=0.0))
    source_detection = ef_py.Detection()
    source_detection.target_id = hvu
    source_detection.range = 15000.0
    source_detection.bearing = 0.0
    source_detection.elevation = 0.0
    source_detection.closing_speed = 180.0
    source_detection.signal_strength = 1.0
    source_detection.sensor_type = int(ef_py.SensorType.Radar)
    source_detection.local_sensor_hit = True
    source_detection.timestamp = 0.0
    kernel.set_contact_list(inbound_platform, [source_detection])
    first_missile = int(kernel.fire_missile(inbound_platform, hvu))

    def set_contacts(timestamp_s: float, target_ids: list[int], range_m: float) -> None:
        detections = []
        for target_id in target_ids:
            detection = ef_py.Detection()
            detection.target_id = int(target_id)
            detection.range = float(range_m)
            detection.bearing = 0.0
            detection.elevation = 2.0
            detection.closing_speed = 180.0
            detection.signal_strength = 1.0
            detection.sensor_type = int(ef_py.SensorType.Radar)
            detection.local_sensor_hit = True
            detection.timestamp = float(timestamp_s)
            detections.append(detection)
        kernel.set_contact_list(ddg, detections)

    _warm_tactical_track(kernel, ddg, [first_missile], range_m=15000.0)
    area_command = ef_py.MissionCommand()
    area_command.active = True
    area_command.command_code = 36
    area_command.roe_state = 2
    area_command.authorization_to_fire = True
    area_command.assigned_target_id = first_missile
    area_command.assigned_target_track_id = first_missile
    area_command.assigned_target_source_id = ddg
    area_command.engagement_authority_holder_id = ddg
    area_command.engagement_authority_grantor_id = ddg
    kernel.set_mission_command(ddg, area_command)
    set_contacts(1.5, [first_missile], 15000.0)
    vls_before = [int(value) for value in kernel.debug_get_naval_weapon_counts(ddg)]
    launch_count_before_vls = len(kernel.export_recent_engagement_events().launch_events)
    kernel.step()
    vls_after = [int(value) for value in kernel.debug_get_naval_weapon_counts(ddg)]
    vls_events = kernel.export_recent_engagement_events()
    vls_launches = [event for event in vls_events.launch_events[launch_count_before_vls:]
                    if str(event.selected_munition) == "naval:vls_sam"]

    area_command.active = False
    kernel.set_mission_command(ddg, area_command)

    # Spawn a genuine close-in leaker inside the 1,800 m Phalanx CIWS envelope
    # so the inner defense layer engages at true 3D range rather than a spoofed contact.
    leaker_platform = int(kernel.spawn_unit(
        ef_py.Side.Red, "DDG-51_Flight_I_USS_Arleigh_Burke", 0.0, 1400.0, 50.0,
        heading=180.0, pitch=0.0, roll=0.0, vx=0.0, vy=-180.0, vz=0.0))
    leaker_detection = ef_py.Detection()
    leaker_detection.target_id = hvu
    leaker_detection.range = 1400.0
    leaker_detection.bearing = 0.0
    leaker_detection.elevation = 0.0
    leaker_detection.closing_speed = 180.0
    leaker_detection.signal_strength = 1.0
    leaker_detection.sensor_type = int(ef_py.SensorType.Radar)
    leaker_detection.local_sensor_hit = True
    leaker_detection.timestamp = 2.0
    kernel.set_contact_list(leaker_platform, [leaker_detection])
    second_missile = int(kernel.fire_missile(leaker_platform, hvu))
    missiles = [first_missile, second_missile]

    def actual_range_to_ddg(target_id: int) -> float:
        px, py, pz = (float(v) for v in kernel.get_unit_position(ddg))
        tx, ty, tz = (float(v) for v in kernel.get_unit_position(target_id))
        return float(((tx - px) ** 2 + (ty - py) ** 2 + (tz - pz) ** 2) ** 0.5)

    for step_idx in range(3):
        set_contacts(2.0 + step_idx * 0.5, [second_missile], actual_range_to_ddg(second_missile))
        kernel.step()
    ciws_command = ef_py.MissionCommand()
    ciws_command.active = True
    ciws_command.command_code = 34
    ciws_command.roe_state = 2
    ciws_command.authorization_to_fire = True
    ciws_command.assigned_target_id = second_missile
    ciws_command.assigned_target_track_id = second_missile
    ciws_command.assigned_target_source_id = ddg
    ciws_command.engagement_authority_holder_id = ddg
    ciws_command.engagement_authority_grantor_id = ddg
    kernel.set_mission_command(ddg, ciws_command)
    set_contacts(3.5, [second_missile], actual_range_to_ddg(second_missile))
    ciws_before = [int(value) for value in kernel.debug_get_naval_weapon_counts(ddg)]
    kernel.step()
    ciws_after = [int(value) for value in kernel.debug_get_naval_weapon_counts(ddg)]
    events = kernel.export_recent_engagement_events()
    ciws_launches = [event for event in events.launch_events[launch_count_before_vls:]
                     if str(event.selected_munition) == "naval:ciws"]
    ciws_effects = [event for event in events.effects_events
                    if str(event.trigger_type) == "naval_ciws_intercept"]
    return {
        "hvu_id": hvu,
        "ddg_id": ddg,
        "target_ids": missiles,
        "vls_before": vls_before,
        "vls_after": vls_after,
        "vls_ammo_delta": vls_after[1] - vls_before[1],
        "vls_launch_count": len(vls_launches),
        "vls_launch_accepted": bool(vls_launches[-1].accepted) if vls_launches else False,
        "ciws_before": ciws_before,
        "ciws_after": ciws_after,
        "ciws_ammo_delta": ciws_after[3] - ciws_before[3],
        "ciws_launch_count": len(ciws_launches),
        "ciws_launch_accepted": bool(ciws_launches[-1].accepted) if ciws_launches else False,
        "ciws_effect_count": len(ciws_effects),
        "ciws_effect_outcome": str(ciws_effects[-1].outcome_state) if ciws_effects else "",
        "first_target_active": bool(kernel.is_unit_active(first_missile)),
        "second_target_active": bool(kernel.is_unit_active(second_missile)),
        "hvu_active": bool(kernel.is_unit_active(hvu)),
    }


def _capture_vls_guidance_trace(seed: int) -> dict[str, Any]:
    """Capture Naval VLS seeker/guidance state across a multi-tick release."""
    import ef_py

    kernel = ef_py.SimulationKernel()
    kernel.reset(int(seed))
    kernel.set_time_step(0.05)
    if not kernel.load_database(_DATABASE_PATH):
        raise RuntimeError("CSG-S2-A VLS guidance database load failed")
    hvu = int(kernel.spawn_unit(ef_py.Side.Blue, "CSG_US_CVN-78_Gerald_R_Ford", 0.0, 0.0, 0.0,
                                heading=0.0, pitch=0.0, roll=0.0, vx=0.0, vy=0.0, vz=0.0))
    ddg = int(kernel.spawn_unit(ef_py.Side.Blue, "DDG-51_Flight_I_USS_Arleigh_Burke", 0.0, 0.0, 0.0,
                                heading=0.0, pitch=0.0, roll=0.0, vx=0.0, vy=0.0, vz=0.0))
    source = int(kernel.spawn_unit(
        ef_py.Side.Red, "DDG-51_Flight_I_USS_Arleigh_Burke", 0.0, 15000.0, 50.0,
        heading=180.0, pitch=0.0, roll=0.0, vx=0.0, vy=-180.0, vz=0.0))
    source_detection = ef_py.Detection()
    source_detection.target_id = hvu
    source_detection.range = 15000.0
    source_detection.bearing = 0.0
    source_detection.elevation = 0.0
    source_detection.closing_speed = 180.0
    source_detection.signal_strength = 1.0
    source_detection.sensor_type = int(ef_py.SensorType.Radar)
    source_detection.local_sensor_hit = True
    source_detection.timestamp = 0.0
    kernel.set_contact_list(source, [source_detection])
    target = int(kernel.fire_missile(source, hvu))

    target_detection = ef_py.Detection()
    target_detection.target_id = target
    target_detection.range = 15000.0
    target_detection.bearing = 0.0
    target_detection.elevation = 2.0
    target_detection.closing_speed = 180.0
    target_detection.signal_strength = 1.0
    target_detection.sensor_type = int(ef_py.SensorType.Radar)
    target_detection.local_sensor_hit = True
    for index in range(3):
        target_detection.timestamp = float(index) * 0.05
        kernel.set_contact_list(ddg, [target_detection])
        kernel.step()

    command = ef_py.MissionCommand()
    command.active = True
    command.command_code = 36
    command.roe_state = 2
    command.authorization_to_fire = True
    command.assigned_target_id = target
    command.assigned_target_track_id = target
    command.assigned_target_source_id = ddg
    command.engagement_authority_holder_id = ddg
    command.engagement_authority_grantor_id = ddg
    kernel.set_mission_command(ddg, command)
    launch_count_before = len(kernel.export_recent_engagement_events().launch_events)
    launches = []
    launch_pulses = 0
    for pulse in range(8):
        launch_pulses = pulse + 1
        target_detection.timestamp = 0.15 + pulse * 0.05
        kernel.set_contact_list(ddg, [target_detection])
        kernel.step()
        events = kernel.export_recent_engagement_events()
        launches = [event for event in events.launch_events[launch_count_before:]
                    if str(event.selected_munition) == "naval:vls_sam"
                    and event.has_spawned_munition
                    and int(event.spawned_munition.entity_id) != target]
        if launches:
            break
    if not launches:
        return {"launched": False, "trace": []}
    interceptor = int(launches[-1].spawned_munition.entity_id)
    command.active = False
    kernel.set_mission_command(ddg, command)
    trace = []
    dropout_seen = False
    reacquire_seen = False
    base_time_s = (3 + launch_pulses) * 0.05
    for index in range(420):
        mx, my, mz = (float(value) for value in kernel.get_unit_position(interceptor))
        mvx, mvy, mvz = (float(value) for value in kernel.get_unit_velocity(interceptor))
        tx, ty, tz = (float(value) for value in kernel.get_unit_position(target))
        tvx, tvy, tvz = (float(value) for value in kernel.get_unit_velocity(target))
        dx, dy, dz = tx - mx, ty - my, tz - mz
        range_m = max((dx * dx + dy * dy + dz * dz) ** 0.5, 1.0)
        world_bearing = float(math.degrees(math.atan2(dx, dy)))
        horiz_speed = (mvx * mvx + mvy * mvy) ** 0.5
        missile_heading = float(math.degrees(math.atan2(mvx, mvy))) if horiz_speed > 1.0e-3 else 0.0
        rel_bearing = ((world_bearing - missile_heading + 180.0) % 360.0) - 180.0
        horizontal = max((dx * dx + dy * dy) ** 0.5, 1.0e-9)
        world_elevation = float(math.degrees(math.atan2(dz, horizontal)))
        missile_pitch = float(math.degrees(math.atan2(mvz, max(horiz_speed, 1.0e-9))))
        rel_elevation = world_elevation - missile_pitch
        rvx, rvy, rvz = tvx - mvx, tvy - mvy, tvz - mvz
        closing_speed = -(rvx * dx + rvy * dy + rvz * dz) / range_m
        detection = ef_py.Detection()
        detection.target_id = target
        detection.range = range_m
        detection.bearing = rel_bearing
        detection.elevation = rel_elevation
        detection.closing_speed = closing_speed
        detection.signal_strength = 1.0
        detection.sensor_type = int(ef_py.SensorType.Radar)
        detection.local_sensor_hit = True
        detection.timestamp = base_time_s + index * 0.05
        if 8 <= index < 30:
            kernel.set_contact_list(interceptor, [])
        else:
            kernel.set_contact_list(interceptor, [detection])
        kernel.step()
        if not kernel.is_unit_active(interceptor):
            break
        state = kernel.debug_get_missile_runtime_state(interceptor)
        mode = int(state["seeker_mode"])
        dropout_seen = dropout_seen or mode in (1, 2)
        reacquire_seen = reacquire_seen or (dropout_seen and mode == 0)
        trace.append({
            "seeker_has_valid_track": bool(state["seeker_has_valid_track"]),
            "seeker_mode": int(state["seeker_mode"]),
            "terminal_seeker_active": bool(state["terminal_seeker_active"]),
            "filtered_range_m": float(state["filtered_range_m"]),
            "guidance_accel_mps2": float(state["guidance_postclamp_accel_mps2"]),
            "proximity_min_dist_m": float(state["proximity_min_dist_m"]),
            "fuze_terminal_track_valid": bool(state["fuze_terminal_track_valid"]),
            "fuze_target_detected": bool(state["fuze_target_detected"]),
        })
    events = kernel.export_recent_engagement_events()
    def ref_id(ref: object) -> int:
        return int(ref.entity_id)
    interceptor_fuze = [event for event in events.fuze_evaluation_events
                        if ref_id(event.header.munition) == interceptor]
    interceptor_effects = [event for event in events.effects_events
                           if ref_id(event.munition) == interceptor]
    interceptor_damage = [report for report in events.damage_reports
                          if int(report.source_event_id) in {int(event.event_id) for event in interceptor_effects}]
    return {
        "launched": True,
        "interceptor_id": interceptor,
        "target_id": target,
        "trace": trace,
        "first": trace[0] if trace else {},
        "last": trace[-1] if trace else {},
        "target_active": bool(kernel.is_unit_active(target)),
        "dropout_seen": dropout_seen,
        "reacquire_seen": reacquire_seen,
        "fuze_event_count": len(interceptor_fuze),
        "effects_event_count": len(interceptor_effects),
        "damage_report_count": len(interceptor_damage),
        "fuze_triggered": bool(interceptor_fuze[-1].triggered) if interceptor_fuze else False,
        "fuze_failure_reason": str(interceptor_fuze[-1].failure_reason) if interceptor_fuze else "",
        "effect_trigger": str(interceptor_effects[-1].trigger_type) if interceptor_effects else "",
        "effect_outcome": str(interceptor_effects[-1].outcome_state) if interceptor_effects else "",
        "damage_hp_delta": float(interceptor_damage[-1].hp_delta) if interceptor_damage else 0.0,
    }


def _capture_bounded_raid(seed: int) -> dict[str, Any]:
    kernel, hvu, ddg, missiles = _spawn_bounded_raid(seed)
    _warm_tactical_track(kernel, ddg, missiles, range_m=900.0)
    for missile in missiles:
        _set_release_contact(kernel, ddg, missiles)
        _set_release_command(
            kernel,
            ddg,
            missile,
            roe_state=2,
            authority_holder_id=ddg,
            authorization_to_fire=True,
        )
        kernel.step()
    events = kernel.export_recent_engagement_events()
    launches = [
        event for event in events.launch_events if str(event.selected_munition) == "naval:ciws"
    ]
    effects = [
        event for event in events.effects_events if str(event.trigger_type) == "naval_ciws_intercept"
    ]
    return {
        "launch_count": len(launches),
        "intercept_count": len(effects),
        "all_targets_terminated": all(not kernel.is_unit_active(missile) for missile in missiles),
        "hvu_active": bool(kernel.is_unit_active(hvu)),
    }


def _normalize_case_for_replay(case: dict[str, Any]) -> dict[str, Any]:
    return {
        key: value
        for key, value in case.items()
        if key not in {"hvu_id", "ddg_id", "target_id", "authority_holder_id"}
    }


def run_csg_s2_aaw_probe(
    seed: int = 20261235, *, scenario_path: str | Path = SCENARIO_PATH
) -> dict[str, Any]:
    """Run release gates, deterministic CIWS hit/miss outcomes, and damage evidence."""
    ensure_repo_imports()

    with Path(scenario_path).open(encoding="utf-8") as handle:
        scenario = json.load(handle)
    if scenario.get("schema") != "csg.s2.aaw.v1":
        raise ValueError(f"unexpected CSG-S2-A schema: {scenario.get('schema')!r}")

    cases = run_csg_s2_aaw_probe_once(seed)
    accepted = cases[-1]
    raid = _capture_bounded_raid(seed)
    layered = _capture_layered_aaw(seed)
    vls_guidance = _capture_vls_guidance_trace(seed)
    guidance_replay = _capture_vls_guidance_trace(seed)
    replay = run_csg_s2_aaw_probe_once(seed)
    return {
        "schema": scenario["schema"],
        "stage": scenario["stage"],
        "claim_ceiling": scenario["claim_ceiling"],
        "cases": cases,
        "accepted": accepted,
        "raid": raid,
        "layered": layered,
        "vls_guidance": vls_guidance,
        "vls_guidance_replay_equal": vls_guidance == guidance_replay,
        "same_seed_replay_equal": [
            _normalize_case_for_replay(case) for case in cases
        ] == [_normalize_case_for_replay(case) for case in replay],
    }


def run_csg_s2_aaw_probe_once(seed: int) -> list[dict[str, Any]]:
    return [
        _capture_case(
            "no_track",
            seed=seed,
            contact=False,
            roe_state=2,
            authority_holder="ddg",
            authorization_to_fire=True,
        ),
        _capture_case(
            "wrong_authority",
            seed=seed,
            contact=True,
            roe_state=2,
            authority_holder=999999,
            authorization_to_fire=True,
        ),
        _capture_case(
            "roe_hold",
            seed=seed,
            contact=True,
            roe_state=1,
            authority_holder="ddg",
            authorization_to_fire=True,
        ),
        _capture_case(
            "no_ammo",
            seed=seed,
            contact=True,
            roe_state=2,
            authority_holder="ddg",
            authorization_to_fire=True,
            mount_ready_count=0,
        ),
        _capture_case(
            "cooldown",
            seed=seed,
            contact=True,
            roe_state=2,
            authority_holder="ddg",
            authorization_to_fire=True,
            mount_ready_count=60,
            # Three 0.5 s warmup steps advance sim time to 1.5 s; release step runs at 2.0 s.
            # CIWS cooldown is 0.5 s, so last_fire_time=1.75 s leaves 0.25 s elapsed (< 0.5 s).
            mount_last_fire_time=1.75,
        ),
        _capture_case(
            "ciws_miss_leaker",
            seed=seed,
            contact=True,
            roe_state=2,
            authority_holder="ddg",
            authorization_to_fire=True,
            target_range_m=1700.0,
        ),
        _capture_case(
            "accepted_ciws_intercept",
            seed=seed,
            contact=True,
            roe_state=2,
            authority_holder="ddg",
            authorization_to_fire=True,
        ),
    ]
