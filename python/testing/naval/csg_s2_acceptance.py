"""Deterministic integrated CSG-S2 acceptance execution.

The runner deliberately uses the existing unified scenario and maintained runtime
surfaces.  It emits compact evidence rather than claiming calibrated combat
outcomes: each phase records the runtime observation that proves its seam was
executed.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Mapping

from python.runtime_bootstrap import ensure_repo_imports, resolve_repo_path
from python.scenario.runtime.csg_s3_events import CsgS3EventLog, append_native_engagement_events

ensure_repo_imports()

import ef_py  # noqa: E402

from gym_envs.scenario_loader import ScenarioLoader  # noqa: E402
from python.rl.runtime.cooperative_world_batch_vec_env import (  # noqa: E402
    CooperativeWorldBatchVecEnv,
)
from python.rl.runtime.world_batch.vec_env import WorldBatchVecEnv  # noqa: E402


DEFAULT_SCENARIO = resolve_repo_path(
    "scenarios", "naval", "csg", "csg_s2_unified_acceptance_v1.json"
)
DEFAULT_DATABASE = resolve_repo_path("examples", "config", "database")
ACCEPTANCE_SCHEMA = "csg.s2.unified.acceptance.evidence.v1"
S3_ARTIFACT_SCHEMA = "csg.s3.acceptance.artifact.v1"


def _detection(target_id: int, range_m: float, sensor_type: int) -> Any:
    detection = ef_py.Detection()
    detection.target_id = int(target_id)
    detection.range = float(range_m)
    detection.bearing = 0.0
    detection.elevation = 0.0
    detection.closing_speed = 250.0
    detection.signal_strength = 1.0
    detection.sensor_type = int(sensor_type)
    detection.local_sensor_hit = True
    detection.timestamp = 0.0
    return detection


def _stable_digest(rows: Any) -> str:
    payload = json.dumps(
        rows,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
        allow_nan=False,
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def _load_world(scenario_path: str | Path, seed: int) -> tuple[Any, ScenarioLoader]:
    kernel = ef_py.SimulationKernel()
    kernel.reset(int(seed))
    if not kernel.load_database(DEFAULT_DATABASE):
        raise RuntimeError(f"database load failed: {DEFAULT_DATABASE}")
    loader = ScenarioLoader(kernel)
    loader.load_scenario(str(scenario_path), seed=int(seed))
    return kernel, loader


def _native_combat_phase(scenario_path: str | Path, seed: int) -> dict[str, Any]:
    kernel, loader = _load_world(scenario_path, seed)
    ids = {name: int(entity_id) for name, entity_id in loader.entities.items()}
    ddg = ids["Blue_AAW_DDG"]
    cec = ids["Blue_CEC_DDG"]
    ssn = ids["Blue_SSN_Virginia"]
    growler = ids["Blue_EW_Growler"]
    carrier = ids["Blue_HVU_CVN78"]
    air = ids["Red_Air_Raid"]
    surface = ids["Red_Surface_Raid"]
    submarine = ids["Red_Submarine_Raid"]

    # CEC-like relay is executed before the firing unit receives a local contact.
    relay_detection = _detection(air, 50_000.0, int(ef_py.SensorType.Radar))
    for index in range(4):
        relay_detection.timestamp = float(index) * float(kernel.get_time_step())
        kernel.set_contact_list(cec, [relay_detection])
        kernel.step()
    relay_tracks = [
        track
        for track in kernel.get_track_debug_view(ddg)
        if int(track.entity_id) == air
    ]
    if not relay_tracks:
        raise AssertionError("CEC relay did not produce a DDG track")
    relay_track = relay_tracks[0]
    cec_evidence = {
        "track_entity_id": int(relay_track.entity_id),
        "source": int(relay_track.source),
        "usability": int(relay_track.usability),
        "messages": len(kernel.get_unit_messages(ddg)),
    }

    # AAW, ASuW and ASW release gates use their native contact and mount paths.
    kernel.set_contact_list(ddg, [_detection(air, 50_000.0, int(ef_py.SensorType.Radar))])
    aaw_before = tuple(float(v) for v in kernel.debug_get_naval_weapon_counts(ddg))
    aaw_fired = bool(kernel.fire_naval_weapon(ddg, air, 1))
    aaw_after = tuple(float(v) for v in kernel.debug_get_naval_weapon_counts(ddg))

    kernel.set_contact_list(ddg, [_detection(surface, 8_000.0, int(ef_py.SensorType.Radar))])
    asuw_before = tuple(float(v) for v in kernel.debug_get_naval_weapon_counts(ddg))
    asuw_fired = bool(kernel.fire_naval_weapon(ddg, surface, 2))
    asuw_after = tuple(float(v) for v in kernel.debug_get_naval_weapon_counts(ddg))

    sonar = _detection(submarine, 12_000.0, int(ef_py.SensorType.Sonar))
    dt = float(kernel.get_time_step())
    for index in range(3):
        sonar.timestamp = float(4 + index) * dt
        kernel.set_contact_list(ssn, [sonar])
        kernel.step()
    asw_before = tuple(float(v) for v in kernel.debug_get_naval_weapon_counts(ssn))
    asw_fired = bool(kernel.fire_naval_weapon(ssn, submarine, 4))
    asw_after = tuple(float(v) for v in kernel.debug_get_naval_weapon_counts(ssn))

    action = ef_py.PilotAction()
    action.active = True
    action.jammer_transmit = True
    action.jammer_mode = 1
    kernel.set_pilot_action(growler, action)
    kernel.step()
    jammer = kernel.get_instrument_state(growler)
    ew_evidence = {
        "transmitting": bool(jammer.jammer_transmitting),
        "mode": int(jammer.jammer_mode),
        "start_time_s": float(jammer.jammer_transmit_start_time_s),
    }

    # Carrier-air launch/recovery/turnaround uses the authored Ford helo record.
    helo = int(kernel.debug_get_embarked_helo(carrier))
    if helo <= 0:
        raise AssertionError("Ford carrier has no embarked helo")
    launch = ef_py.MissionCommand()
    launch.active = True
    launch.command_code = 31
    launch.embarked_helo_entity_id = helo
    launch.launch_helo = True
    launch.cmd_speed_mps = 5.0
    kernel.set_mission_command(carrier, launch)
    kernel.step()
    airborne = float(kernel.get_unit_position(helo)[2]) > 100.0
    recover = ef_py.MissionCommand()
    recover.active = True
    recover.command_code = 32
    recover.embarked_helo_entity_id = helo
    recover.recover_helo = True
    kernel.set_mission_command(carrier, recover)
    kernel.step()
    recovered = float(kernel.get_unit_position(helo)[2]) <= 1.0
    kernel.set_mission_command(carrier, launch)
    kernel.step()
    blocked_by_turnaround = float(kernel.get_unit_position(helo)[2]) <= 1.0
    kernel.set_time_step(1800.0)
    kernel.set_mission_command(carrier, launch)
    kernel.step()
    kernel.set_time_step(dt)
    relaunched = float(kernel.get_unit_position(helo)[2]) > 100.0
    carrier_air_evidence = {
        "helo_id": helo,
        "airborne": airborne,
        "recovered": recovered,
        "blocked_by_turnaround": blocked_by_turnaround,
        "relaunched_after_turnaround": relaunched,
    }

    task = kernel.get_task_order(ddg)
    events = kernel.export_recent_engagement_events()
    event_log = CsgS3EventLog()
    event_log_tick = 0
    event_log_time_s = 0.0
    append_native_engagement_events(event_log, events, tick=event_log_tick, default_time_s=event_log_time_s)
    return {
        "entities": sorted(ids),
        "cec": cec_evidence,
        "aaw": {
            "fired": aaw_fired,
            "vls_before": aaw_before[1],
            "vls_after": aaw_after[1],
        },
        "asuw": {
            "fired": asuw_fired,
            "deck_gun_before": asuw_before[2],
            "deck_gun_after": asuw_after[2],
        },
        "asw": {
            "fired": asw_fired,
            "torpedo_before": asw_before[4],
            "torpedo_after": asw_after[4],
        },
        "ew": ew_evidence,
        "carrier_air": carrier_air_evidence,
        "commander": {
            "task_active": bool(task.active),
            "task_group_id": int(task.task_group_id),
            "supporting_node_id": int(task.supporting_node_id),
        },
        "event_stream": event_log.evidence(),
        "engagement_events": {
            "launch": len(events.launch_events),
            "effects": len(events.effects_events),
            "damage_reports": len(events.damage_reports),
            "warhead_mechanism": len(events.warhead_mechanism_events),
            "diagnostics": len(events.diagnostics_traces),
        },
    }


def _rl_phase(scenario_path: str | Path, seed: int) -> dict[str, Any]:
    import numpy as np

    env = WorldBatchVecEnv(
        scenario_path=str(scenario_path),
        n_envs=1,
        worker_threads=1,
        include_visual=False,
        include_proprio=True,
        action_mode="naval_station3",
        mission_obs_mode="naval_screen_station_v1",
    )
    try:
        env.seed(int(seed))
        env.reset()
        _obs, rewards, dones, infos = env.step(np.zeros((1, 3), dtype=np.float32))
        return {
            "steps": 1,
            "reward": float(rewards[0]),
            "done": bool(dones[0]),
            "reward_terms": dict(infos[0].get("reward_terms", {})),
        }
    finally:
        env.close()


def _native_authority_chain_phase(scenario_path: str | Path, seed: int) -> dict[str, Any]:
    """Verify native mission-command OTC/ROE release authority on the unified scenario."""
    kernel, loader = _load_world(scenario_path, seed)
    ids = {name: int(entity_id) for name, entity_id in loader.entities.items()}
    ddg = ids["Blue_AAW_DDG"]
    cec = ids["Blue_CEC_DDG"]
    carrier = ids["Blue_HVU_CVN78"]
    air = ids["Red_Air_Raid"]
    dt = float(kernel.get_time_step())
    kernel.set_command_link(ddg, 0.0, 0.0)

    relay_detection = _detection(air, 50_000.0, int(ef_py.SensorType.Radar))
    step_idx = 0
    for _ in range(4):
        relay_detection.timestamp = float(step_idx) * dt
        kernel.set_contact_list(cec, [relay_detection])
        kernel.step()
        step_idx += 1

    def make_cmd(
        *,
        roe_state: int,
        otc_id: int,
        grantor_id: int,
        holder_id: int,
    ) -> Any:
        cmd = ef_py.MissionCommand()
        cmd.active = True
        cmd.command_code = 36
        cmd.roe_state = int(roe_state)
        cmd.authorization_to_fire = True
        cmd.officer_in_tactical_command = int(otc_id)
        cmd.engagement_authority_grantor_id = int(grantor_id)
        cmd.engagement_authority_holder_id = int(holder_id)
        cmd.assigned_target_id = air
        return cmd

    def step_with_cmd(cmd: Any) -> tuple[float, bool]:
        nonlocal step_idx
        relay_detection.timestamp = float(step_idx) * dt
        kernel.set_contact_list(cec, [relay_detection])
        kernel.set_mission_command(ddg, cmd)
        kernel.step()
        step_idx += 1
        vls_ready = float(kernel.debug_get_naval_weapon_counts(ddg)[1])
        consumed = bool(kernel.get_mission_command(ddg).weapon_release_consumed)
        return vls_ready, consumed

    vls_before = float(kernel.debug_get_naval_weapon_counts(ddg)[1])
    vls_after_self_grant, consumed_self_grant = step_with_cmd(
        make_cmd(roe_state=2, otc_id=carrier, grantor_id=ddg, holder_id=ddg)
    )
    self_grant_rejected = (vls_after_self_grant == vls_before) and not consumed_self_grant

    vls_after_all_zero, consumed_all_zero = step_with_cmd(
        make_cmd(roe_state=2, otc_id=0, grantor_id=0, holder_id=0)
    )
    all_zero_authority_rejected = (vls_after_all_zero == vls_before) and not consumed_all_zero

    vls_after_zero_roe, consumed_zero_roe = step_with_cmd(
        make_cmd(roe_state=0, otc_id=carrier, grantor_id=carrier, holder_id=ddg)
    )
    unspecified_roe_rejected = (vls_after_zero_roe == vls_before) and not consumed_zero_roe

    vls_after_valid, consumed_valid = step_with_cmd(
        make_cmd(roe_state=2, otc_id=carrier, grantor_id=carrier, holder_id=ddg)
    )
    otc_delegated_release_fired = (vls_after_valid == vls_before - 1.0) and consumed_valid

    return {
        "evidence_kind": "native_mission_command_release",
        "otc_entity_id": carrier,
        "shooter_entity_id": ddg,
        "target_entity_id": air,
        "self_grant_rejected": self_grant_rejected,
        "all_zero_authority_rejected": all_zero_authority_rejected,
        "unspecified_roe_rejected": unspecified_roe_rejected,
        "otc_delegated_release_fired": otc_delegated_release_fired,
        "weapon_release_consumed": consumed_valid,
        "vls_before": vls_before,
        "vls_after": vls_after_valid,
    }


def _commander_phase(scenario_path: str | Path, seed: int) -> dict[str, Any]:
    import numpy as np

    env = CooperativeWorldBatchVecEnv(
        scenario_path=str(scenario_path),
        n_envs=1,
        worker_threads=1,
        include_visual=False,
        include_proprio=True,
        action_mode="naval_station3",
        mission_obs_mode="naval_screen_station_v1",
    )
    try:
        env.seed(int(seed))
        env.reset()
        slot = env._slots[0]
        if slot is None:
            raise AssertionError("cooperative CSG slot was not created")
        commander = int(slot.loader.entities["Blue_AAW_DDG"])
        target = int(slot.loader.entities["Red_Air_Raid"])
        env.set_leader_overrides(
            {
                "assigned_target_name": "Red_Air_Raid",
                "threat_state": 3,
                "authorization_to_fire": True,
                "engagement_authority_holder_id": commander,
                "engagement_authority_grantor_id": commander,
            }
        )
        _obs, rewards, dones, infos = env.step(np.zeros((1, 3), dtype=np.float32))
        command = slot.loader.mission_cmd
        return {
            "evidence_kind": "tasking_authority_projection",
            "steps": 1,
            "target_id": int(command.get("assigned_target_id", 0)),
            "target_expected": target,
            "threat_state": int(command.get("threat_state", 0)),
            "authorized": bool(command.get("authorization_to_fire", False)),
            "authority_holder_id": int(command.get("engagement_authority_holder_id", 0)),
            "reward": float(rewards[0]),
            "done": bool(dones[0]),
            "reward_terms": dict(infos[0].get("reward_terms", {})),
        }
    finally:
        env.close()


def _repo_relative_posix(path: Path) -> str:
    repo_root = Path(resolve_repo_path(".")).resolve()
    resolved = path.resolve()
    try:
        return resolved.relative_to(repo_root).as_posix()
    except ValueError:
        return resolved.name


def _replay_projection(scenario_path: str | Path, seed: int, max_steps: int) -> dict[str, Any]:
    kernel, loader = _load_world(scenario_path, seed)
    rows = []
    event_log = CsgS3EventLog()
    dt = float(kernel.get_time_step())
    for step in range(max_steps):
        kernel.step()
        rows.append(
            {
                "step": step + 1,
                "units": {
                    name: [
                        round(float(value), 6)
                        for value in kernel.get_unit_position(int(entity_id))
                    ]
                    for name, entity_id in sorted(loader.entities.items())
                },
            }
        )
    native_events = kernel.export_recent_engagement_events()
    append_native_engagement_events(event_log, native_events, tick=max_steps, default_time_s=max_steps * dt)
    return {
        "frame_count": len(rows),
        "frame_digest_sha256": _stable_digest(rows),
        "event_count": len(event_log.events),
        "event_digest_sha256": event_log.digest(),
    }


def _mapping(obj: Any) -> Mapping[str, Any]:
    return obj if isinstance(obj, Mapping) else {}


def validate_csg_s2_acceptance_artifact(
    artifact: Mapping[str, Any],
    scenario_payload: Mapping[str, Any] | None = None,
) -> tuple[bool, list[str]]:
    """Validate an acceptance artifact against every declared required domain and evidence item."""
    failures: list[str] = []
    if scenario_payload is not None:
        contract = _mapping(scenario_payload.get("acceptance"))
    else:
        contract = _mapping(artifact.get("acceptance_contract"))
    required_domains = contract.get("required_domains")
    required_evidence = contract.get("required_evidence")
    if not isinstance(required_domains, list) or not required_domains:
        failures.append("contract:missing_required_domains")
        required_domains = []
    if not isinstance(required_evidence, list) or not required_evidence:
        failures.append("contract:missing_required_evidence")
        required_evidence = []

    native = _mapping(artifact.get("native"))
    cec = _mapping(native.get("cec"))
    aaw = _mapping(native.get("aaw"))
    asuw = _mapping(native.get("asuw"))
    asw = _mapping(native.get("asw"))
    ew = _mapping(native.get("ew"))
    carrier_air = _mapping(native.get("carrier_air"))
    commander = _mapping(native.get("commander"))
    authority_chain = _mapping(native.get("authority_chain"))
    engagement_events = _mapping(native.get("engagement_events"))
    commander_rl = _mapping(artifact.get("commander_rl"))
    replay = _mapping(artifact.get("replay"))
    verification = _mapping(artifact.get("verification"))

    cec_ok = (
        int(cec.get("track_entity_id", 0)) > 0
        and int(cec.get("usability", 0)) == 2
        and int(cec.get("source", 0)) in {3, 4}
        and int(cec.get("messages", 0)) >= 1
    )
    ew_ok = bool(ew.get("transmitting")) and int(ew.get("mode", 0)) > 0
    carrier_air_ok = (
        int(carrier_air.get("helo_id", 0)) > 0
        and bool(carrier_air.get("airborne"))
        and bool(carrier_air.get("recovered"))
        and bool(carrier_air.get("blocked_by_turnaround"))
        and bool(carrier_air.get("relaunched_after_turnaround"))
    )
    commander_projection_ok = (
        bool(commander.get("task_active"))
        and int(commander.get("task_group_id", 0)) > 0
        and bool(commander_rl.get("authorized"))
        and int(commander_rl.get("target_expected", 0)) > 0
        and int(commander_rl.get("target_id", 0)) == int(commander_rl.get("target_expected", 0))
        and int(commander_rl.get("authority_holder_id", 0)) > 0
    )
    native_authority_ok = (
        authority_chain.get("evidence_kind") == "native_mission_command_release"
        and bool(authority_chain.get("self_grant_rejected"))
        and bool(authority_chain.get("all_zero_authority_rejected"))
        and bool(authority_chain.get("unspecified_roe_rejected"))
        and bool(authority_chain.get("otc_delegated_release_fired"))
        and bool(authority_chain.get("weapon_release_consumed"))
    )
    replay_ok = (
        bool(replay.get("deterministic"))
        and int(replay.get("frame_count", 0)) > 0
        and bool(verification.get("frame_digest_deterministic"))
        and bool(verification.get("event_digest_deterministic"))
        and bool(verification.get("native_event_stream_present"))
    )

    domain_checks = {
        "AAW": bool(aaw.get("fired"))
        and float(aaw.get("vls_after", 0.0)) < float(aaw.get("vls_before", 0.0)),
        "ASuW": bool(asuw.get("fired"))
        and float(asuw.get("deck_gun_after", 0.0)) < float(asuw.get("deck_gun_before", 0.0)),
        "ASW": bool(asw.get("fired"))
        and float(asw.get("torpedo_after", 0.0)) < float(asw.get("torpedo_before", 0.0)),
        "EW": ew_ok,
        "CEC": cec_ok,
        "carrier_air": carrier_air_ok,
        "commander": commander_projection_ok,
        "replay": replay_ok,
    }
    evidence_checks = {
        "track": cec_ok,
        "launch": int(engagement_events.get("launch", 0)) >= 3,
        "effects": int(engagement_events.get("effects", 0)) >= 1,
        "damage": int(engagement_events.get("damage_reports", 0)) >= 1,
        "jammer_projection": ew_ok,
        "sortie_turnaround": bool(carrier_air.get("blocked_by_turnaround"))
        and bool(carrier_air.get("relaunched_after_turnaround")),
        "authority_chain": native_authority_ok and commander_projection_ok,
        "deterministic_trace": replay_ok and int(engagement_events.get("diagnostics", 0)) >= 1,
    }

    for domain in required_domains:
        key = str(domain)
        if key not in domain_checks:
            failures.append(f"domain:unknown:{key}")
        elif not domain_checks[key]:
            failures.append(f"domain:{key}")

    for evidence in required_evidence:
        key = str(evidence)
        if key not in evidence_checks:
            failures.append(f"evidence:unknown:{key}")
        elif not evidence_checks[key]:
            failures.append(f"evidence:{key}")

    return len(failures) == 0, failures


def run_csg_s2_acceptance(
    scenario_path: str | Path = DEFAULT_SCENARIO,
    *,
    seed: int = 20261240,
    output_path: str | Path | None = None,
) -> dict[str, Any]:
    """Execute every maintained CSG-S2 acceptance seam and return evidence."""
    resolved_scenario = Path(scenario_path).resolve()
    scenario_payload = json.loads(resolved_scenario.read_text(encoding="utf-8"))
    env_cfg = scenario_payload.get("environment", {}) if isinstance(scenario_payload, dict) else {}
    acceptance_cfg = (
        scenario_payload.get("acceptance", {}) if isinstance(scenario_payload, dict) else {}
    )
    time_step_s = float(env_cfg.get("time_step", 0.5))
    max_steps = int(env_cfg.get("max_steps", 240))
    native = _native_combat_phase(resolved_scenario, int(seed))
    native["authority_chain"] = _native_authority_chain_phase(resolved_scenario, int(seed))
    native_replay = _native_combat_phase(resolved_scenario, int(seed))
    projection_a = _replay_projection(resolved_scenario, int(seed), max_steps)
    projection_b = _replay_projection(resolved_scenario, int(seed), max_steps)
    scenario_sha256 = hashlib.sha256(resolved_scenario.read_bytes()).hexdigest()
    native_event_digest_a = str(native["event_stream"]["event_digest_sha256"])
    native_event_digest_b = str(native_replay["event_stream"]["event_digest_sha256"])
    native_event_count = int(native["event_stream"]["event_count"])
    frame_deterministic = projection_a["frame_digest_sha256"] == projection_b["frame_digest_sha256"]
    event_deterministic = (
        native_event_count > 0 and native_event_digest_a == native_event_digest_b
    )
    replay = {
        "frame_count": projection_a["frame_count"],
        "frame_digest_sha256": projection_a["frame_digest_sha256"],
        "event_count": native_event_count,
        "event_digest_sha256": native_event_digest_a,
        "digest_a": projection_a["frame_digest_sha256"],
        "digest_b": projection_b["frame_digest_sha256"],
        "event_digest_a": native_event_digest_a,
        "event_digest_b": native_event_digest_b,
        "deterministic": frame_deterministic and event_deterministic,
        "canonicalization": "json.sort_keys=true,separators=(',',':'),ensure_ascii=true,allow_nan=false",
    }
    artifact = {
        "schema": S3_ARTIFACT_SCHEMA,
        "source_schema": ACCEPTANCE_SCHEMA,
        "scenario": _repo_relative_posix(resolved_scenario),
        "scenario_sha256": scenario_sha256,
        "seed": int(seed),
        "acceptance_contract": {
            "required_domains": list(acceptance_cfg.get("required_domains", [])),
            "required_evidence": list(acceptance_cfg.get("required_evidence", [])),
            "deferred_claims": list(acceptance_cfg.get("deferred_claims", [])),
        },
        "runtime": {
            "python": __import__("sys").version.split()[0],
            "ef_py_module": Path(str(getattr(ef_py, "__file__", "ef_py"))).name,
        },
        "environment": {"time_step_s": time_step_s, "max_steps": max_steps},
        "native": native,
        "rl": _rl_phase(resolved_scenario, int(seed)),
        "commander_rl": _commander_phase(resolved_scenario, int(seed)),
        "events": native["event_stream"],
        "frames": {
            "frame_count": replay["frame_count"],
            "frame_digest_sha256": replay["frame_digest_sha256"],
        },
        "replay": replay,
        "limitations": [
            "event stream is the maintained native engagement export projection",
            "direct fire_naval_weapon probes and commander_rl tasking projection are recorded separately from native.authority_chain mission-command release verification",
            "operational effectiveness and calibration remain deferred",
        ],
        "verification": {
            "frame_digest_deterministic": frame_deterministic,
            "event_digest_deterministic": event_deterministic,
            "native_event_stream_present": bool(native_event_count),
        },
    }
    passed, failed_checks = validate_csg_s2_acceptance_artifact(artifact, scenario_payload)
    artifact["verification"]["passed"] = passed
    artifact["verification"]["failed_checks"] = failed_checks
    if output_path is not None:
        destination = Path(output_path)
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(
            json.dumps(artifact, sort_keys=True, indent=2, ensure_ascii=True, allow_nan=False) + "\n",
            encoding="utf-8",
        )
    return artifact


__all__ = [
    "ACCEPTANCE_SCHEMA",
    "DEFAULT_SCENARIO",
    "S3_ARTIFACT_SCHEMA",
    "run_csg_s2_acceptance",
    "validate_csg_s2_acceptance_artifact",
]
