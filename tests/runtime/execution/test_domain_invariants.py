from __future__ import annotations

import math
import unittest
from types import SimpleNamespace

from python.runtime_bootstrap import ensure_repo_imports, resolve_repo_path

ensure_repo_imports()

import ef_py  # noqa: E402
from gym_envs.scenario_loader import ScenarioLoader  # noqa: E402
from gym_envs.leader_env_parts import contracts as leader_contracts  # noqa: E402
from gym_envs.scenario_loader.behavior_runtime import scripted_opponents  # noqa: E402
from gym_envs.scenario_loader.reward_runtime import air_combat as air_combat_reward  # noqa: E402
from gym_envs.scenario_loader.spatial_runtime import utils as spatial_utils  # noqa: E402
from gym_envs.scenario_loader.step_evaluation import build_step_evaluation_inputs  # noqa: E402
from gym_envs.universal_env_parts import air_combat_event_action  # noqa: E402
from python.content.unit_loadout import station_for  # noqa: E402

_DB_PATH = resolve_repo_path("examples", "config", "database")
_AMRAAM_STATION = station_for("F-16C_Block50", "AIM-120C-7")


def _make_headon_air_kernel(
    *,
    range_m: float = 6000.0,
    ammo_count: int = 2,
    time_step_s: float = 0.05,
) -> tuple[ef_py.SimulationKernel, int, int]:
    sim = ef_py.SimulationKernel()
    if not sim.load_database(_DB_PATH):
        raise AssertionError("failed to load runtime database")
    sim.set_time_step(time_step_s)
    sim.set_terrain_type("flat")
    sim.set_wind(0.0, 0.0, 0.0)

    blue_id = int(
        sim.spawn_unit(
            ef_py.Side.Blue,
            "F-16C_Block50",
            0.0,
            0.0,
            2500.0,
            0.0,
            0.0,
            0.0,
            0.0,
            220.0,
            0.0,
        )
    )
    red_id = int(
        sim.spawn_unit(
            ef_py.Side.Red,
            "F-16C_Block50",
            0.0,
            float(range_m),
            2500.0,
            180.0,
            0.0,
            0.0,
            0.0,
            -220.0,
            0.0,
        )
    )
    sim.set_unit_ammo(blue_id, ammo_count, max(ammo_count, 4))
    sim.set_unit_ammo(red_id, 0, 4)
    sim.set_weapon_cooldown(blue_id, 0.0, -1.0)
    return sim, blue_id, red_id


def _wait_for_contact(sim: ef_py.SimulationKernel, shooter_id: int, target_id: int, *, max_steps: int = 80) -> None:
    for _ in range(max_steps):
        sim.step()
        obs = sim.get_agent_observation(shooter_id)
        if any(int(getattr(track, "id", 0)) == target_id for track in getattr(obs, "contacts", [])):
            return
    raise AssertionError(f"shooter {shooter_id} did not acquire contact {target_id} within {max_steps} steps")


def _authorize_fire(sim: ef_py.SimulationKernel, shooter_id: int, target_id: int) -> None:
    mission = ef_py.MissionCommand()
    mission.active = True
    mission.authorization_to_fire = True
    mission.assigned_target_id = int(target_id)
    mission.engagement_authority_holder_id = int(shooter_id)
    sim.set_mission_command(shooter_id, mission)


class DomainInvariantsTests(unittest.TestCase):
    def test_fuel_conservation_monotonic_and_nonnegative(self) -> None:
        sim = ef_py.SimulationKernel()
        self.assertTrue(sim.load_database(_DB_PATH))
        sim.set_time_step(0.05)
        sim.set_terrain_type("flat")
        sim.set_wind(0.0, 0.0, 0.0)
        aircraft_id = int(
            sim.spawn_unit(
                ef_py.Side.Blue,
                "F-16C_Block50",
                0.0,
                0.0,
                3000.0,
                0.0,
                0.0,
                0.0,
                0.0,
                220.0,
                0.0,
            )
        )
        sim.set_stick_command(aircraft_id, 0.0, 0.0, 0.85, False)

        initial_fuel = list(sim.get_unit_fuel(aircraft_id))
        self.assertEqual(len(initial_fuel), 4)
        prev_total = float(initial_fuel[0]) + float(initial_fuel[2])
        self.assertGreater(prev_total, 0.0)
        first_total = prev_total

        for _ in range(60):
            sim.step()
            fuel = list(sim.get_unit_fuel(aircraft_id))
            internal, max_internal, external, max_external = [float(v) for v in fuel]
            self.assertTrue(all(math.isfinite(v) for v in fuel))
            self.assertGreaterEqual(internal, 0.0)
            self.assertGreaterEqual(external, 0.0)
            self.assertLessEqual(internal, max_internal + 1e-6)
            self.assertLessEqual(external, max_external + 1e-6)
            total = internal + external
            self.assertLessEqual(total, prev_total + 1e-6)
            prev_total = total

        self.assertLess(prev_total, first_total)

    def test_ammo_conservation_and_exhaustion_boundary(self) -> None:
        sim, blue_id, red_id = _make_headon_air_kernel(range_m=8000.0, ammo_count=2)
        _authorize_fire(sim, blue_id, red_id)
        _wait_for_contact(sim, blue_id, red_id)

        obs0 = sim.get_agent_observation(blue_id)
        self.assertEqual(int(obs0.missiles_remaining), 2)

        m1 = int(sim.fire_missile(blue_id, red_id))
        self.assertGreater(m1, 0)
        self.assertEqual(int(sim.get_agent_observation(blue_id).missiles_remaining), 1)

        m2 = int(sim.fire_missile(blue_id, red_id))
        self.assertGreater(m2, 0)
        self.assertNotEqual(m1, m2)
        self.assertEqual(int(sim.get_agent_observation(blue_id).missiles_remaining), 0)

        # Third launch attempt with empty inventory must be rejected and never underflow.
        m3 = int(sim.fire_missile(blue_id, red_id))
        self.assertEqual(m3, 0)
        self.assertEqual(int(sim.get_agent_observation(blue_id).missiles_remaining), 0)

    def test_damage_monotonicity_without_self_healing(self) -> None:
        # Use standard 60 Hz kernel timestep so high-closure head-on missile
        # proximity fuze geometry is resolved cleanly without coarse-step overshoot.
        sim, blue_id, red_id = _make_headon_air_kernel(
            range_m=6000.0,
            ammo_count=3,
            time_step_s=float(ef_py.DEFAULT_TIME_STEP_S),
        )
        _authorize_fire(sim, blue_id, red_id)
        pilot = ef_py.PilotAction()
        pilot.active = True
        pilot.weapon_select_id = _AMRAAM_STATION
        sim.set_pilot_action(blue_id, pilot)
        _wait_for_contact(sim, blue_id, red_id, max_steps=180)

        initial_health = list(sim.get_unit_health(red_id))
        self.assertEqual(len(initial_health), 2)
        prev_hp = float(initial_health[0])
        max_hp = float(initial_health[1])
        self.assertGreater(prev_hp, 0.0)
        self.assertLessEqual(prev_hp, max_hp + 1e-9)
        prev_caps = [float(v) for v in sim.get_unit_damage_state(red_id)]
        self.assertEqual(len(prev_caps), 4)

        launched = int(sim.fire_missile(blue_id, red_id))
        self.assertGreater(launched, 0)

        observed_inactive = False
        observed_damage = False
        for tick in range(500):
            if tick == 60 and not observed_inactive:
                _ = sim.fire_missile(blue_id, red_id)
            sim.step()
            active = bool(sim.is_unit_active(red_id))
            if observed_inactive:
                # Destroyed / inactive platforms never spontaneously resurrect.
                self.assertFalse(active)
                continue
            if not active:
                observed_inactive = True
                observed_damage = True
                prev_hp = 0.0
                prev_caps = [0.0, 0.0, 0.0, 0.0]
                continue
            hp = float(sim.get_unit_health(red_id)[0])
            self.assertTrue(math.isfinite(hp))
            self.assertGreaterEqual(hp, 0.0)
            self.assertLessEqual(hp, prev_hp + 1e-6)
            caps = [float(v) for v in sim.get_unit_damage_state(red_id)]
            self.assertEqual(len(caps), 4)
            for cur_cap, prev_cap in zip(caps, prev_caps, strict=True):
                self.assertTrue(math.isfinite(cur_cap))
                self.assertGreaterEqual(cur_cap, 0.0)
                self.assertLessEqual(cur_cap, prev_cap + 1e-6)
                if cur_cap < prev_cap - 1e-6:
                    observed_damage = True
            if hp < prev_hp - 1e-6:
                observed_damage = True
            prev_hp = hp
            prev_caps = caps

        self.assertTrue(
            observed_damage,
            "expected AMRAAM engagement to inflict monotonic health or subsystem capability damage",
        )

    def test_alliance_and_domain_profile_isolation_and_nanguard_before_sanitization(self) -> None:
        # 1. Alliance isolation: friendly fire is rejected without consuming ammo.
        sim = ef_py.SimulationKernel()
        self.assertTrue(sim.load_database(_DB_PATH))
        sim.set_time_step(0.05)
        sim.set_terrain_type("flat")
        blue_lead = int(
            sim.spawn_unit(ef_py.Side.Blue, "F-16C_Block50", 0.0, 0.0, 2000.0, 0.0, 0.0, 0.0, 0.0, 200.0, 0.0)
        )
        blue_wing = int(
            sim.spawn_unit(ef_py.Side.Blue, "F-16C_Block50", 0.0, 3000.0, 2000.0, 0.0, 0.0, 0.0, 0.0, 200.0, 0.0)
        )
        sim.set_unit_ammo(blue_lead, 2, 4)
        sim.set_weapon_cooldown(blue_lead, 0.0, -1.0)
        _authorize_fire(sim, blue_lead, blue_wing)
        for _ in range(10):
            sim.step()
        self.assertEqual(int(sim.fire_missile(blue_lead, blue_wing)), 0)
        self.assertEqual(int(sim.get_agent_observation(blue_lead).missiles_remaining), 2)

        # 2. Domain-profile isolation: naval profile disables air runway / flight shaping.
        naval_scenario = {
            "scenario_name": "naval_isolation_invariant",
            "tasking_profile": "naval",
            "environment": {
                "time_step": 0.5,
                "terrain_type": "flat",
                "wind": {"speed_mps": 0.0, "dir_from_deg": 0.0, "shear_mps_per_km": 0.0},
            },
            "mission_command": {
                "command_code": 0,
                "tasking_profile": "naval",
                "target_heading": 0.0,
                "target_altitude": 0.0,
                "target_speed": 10.0,
            },
            "entities": [
                {
                    "name": "Blue_DDG",
                    "type": "Ship",
                    "side": "Blue",
                    "is_agent": True,
                    "pos": [0.0, 0.0, 0.0],
                    "vel": [0.0, 10.0, 0.0],
                    "heading": 0.0,
                }
            ],
            "objectives": [],
            "rewards": {},
        }
        naval_sim = ef_py.SimulationKernel()
        self.assertTrue(naval_sim.load_database(_DB_PATH))
        loader = ScenarioLoader(naval_sim)
        agent_id = int(loader.load_scenario_data(naval_scenario, seed=7))
        truth = naval_sim.get_agent_observation(agent_id)
        inst = naval_sim.get_instrument_state(agent_id)
        inst_vec = [0.0] * 38
        ils_vec = [0.0, 0.0, 0.0, 0.0]
        prepared = build_step_evaluation_inputs(
            loader,
            truth=truth,
            inst_obj=inst,
            inst_vec=inst_vec,
            ils_vec=ils_vec,
            steps=1,
            max_steps=100,
        )
        self.assertTrue(bool(prepared["finite_state_valid"]))
        self.assertFalse(bool(prepared["domain_flight_shaping_enabled"]))
        self.assertFalse(bool(prepared["runway_surface_phase"]))
        self.assertFalse(bool(prepared["on_runway_task"]))
        self.assertIsNone(prepared["shaping_inputs"])

        # 3. Two-gate egress invariant: NanGuard evaluates raw inst_obj before sanitized inst_vec.
        corrupted_inst = SimpleNamespace(
            ias=float("nan"),
            alt_baro=0.0,
            alt_radar=0.0,
            aoa=0.0,
            roll=0.0,
            g_load=1.0,
            ground_track=0.0,
            on_runway=False,
            gear_collapsed=False,
            gear_stress=0.0,
        )
        corrupted_prepared = build_step_evaluation_inputs(
            loader,
            truth=truth,
            inst_obj=corrupted_inst,
            inst_vec=inst_vec,  # sanitized finite zeros must NOT mask raw NaN
            ils_vec=ils_vec,
            steps=1,
            max_steps=100,
        )
        self.assertFalse(bool(corrupted_prepared["finite_state_valid"]))

    def test_deterministic_native_snapshot_roundtrip_via_branch_fork(self) -> None:
        # Native branch forks require the built-in reproducible unit catalog.
        facade = ef_py.RuntimeFacade(1)
        setup = ef_py.BatchWorldSetupRequest()
        setup.seeds = [12345]
        setup.time_steps = [0.05]
        spawn = ef_py.WorldSpawnRequest()
        spawn.type_name = "Aircraft"
        spawn.entity_name = "Blue_Lead"
        spawn.is_agent = True
        spawn.z = 3000.0
        spawn.vy = 210.0
        setup.spawn_requests = [spawn]
        entity_id = int(facade.apply_world_setup(setup).entity_ids[0])
        ref = ef_py.WorldEntityRef()
        ref.entity_id = entity_id

        action = ef_py.PilotAction()
        action.active = True
        action.throttle = 0.75
        action.stick_roll = 0.1
        assignment = ef_py.WorldPilotActionAssignment()
        assignment.entity_id = entity_id
        assignment.action = action

        for _ in range(5):
            facade.set_pilot_actions_batch([assignment])
            facade.step_batch()

        parent_before = facade.native_snapshot_facts()
        child = facade.fork_native_branch(0, "b" * 64, 10)
        self.assertIsNotNone(child)
        self.assertTrue(child.valid())
        child_before = child.snapshot_facts()
        self.assertEqual(child_before.step, parent_before.step)
        self.assertEqual(child_before.state_digest, parent_before.state_digest)
        self.assertEqual(child_before.rng_digest, parent_before.rng_digest)
        self.assertEqual(child_before.episode_seed, parent_before.episode_seed)

        for _ in range(10):
            facade.set_pilot_actions_batch([assignment])
            facade.step_batch()
            self.assertTrue(child.step_pilot_actions([assignment]))

        parent_after = facade.native_snapshot_facts()
        child_after = child.snapshot_facts()
        self.assertEqual(child_after.step, parent_after.step)
        self.assertEqual(child_after.state_digest, parent_after.state_digest)
        self.assertEqual(child_after.rng_digest, parent_after.rng_digest)

        parent_obs = facade.export_observation_packet([ref]).agent_observations[0]
        child_obs = child.read_observation_packet([ref]).agent_observations[0]
        for field in ("x", "y", "z", "vx", "vy", "vz", "speed", "heading", "health"):
            self.assertEqual(float(getattr(child_obs, field)), float(getattr(parent_obs, field)))

    def test_narrowed_conversion_helpers_propagate_unexpected_programming_errors(self) -> None:
        class _BrokenFloat:
            def __float__(self) -> float:
                raise ZeroDivisionError("unexpected internal programming bug")

        class _BrokenInt:
            def __int__(self) -> int:
                raise ZeroDivisionError("unexpected internal programming bug")

        # Expected invalid inputs degrade cleanly to defaults across narrowed helpers.
        self.assertEqual(air_combat_reward._as_int("invalid", 7), 7)
        self.assertEqual(air_combat_reward._as_int("12.9", 0), 12)
        self.assertEqual(scripted_opponents._resolve_scripted_target_id(SimpleNamespace(entities={}), {"target_id": "bad"}, 9), 9)
        self.assertIsNone(air_combat_event_action._missiles_remaining(SimpleNamespace(missiles_remaining="bad")))
        self.assertEqual(spatial_utils.instrument_scalar(SimpleNamespace(ias="bad"), "ias", default=-1.0), -1.0)

        # Unexpected internal failures must fail fast instead of being silently swallowed.
        with self.assertRaises(ZeroDivisionError):
            air_combat_reward._as_int(_BrokenFloat(), 0)
        with self.assertRaises(ZeroDivisionError):
            scripted_opponents._resolve_scripted_target_id(SimpleNamespace(entities={}), {"target_id": _BrokenInt()}, 9)
        with self.assertRaises(ZeroDivisionError):
            air_combat_event_action._missiles_remaining(SimpleNamespace(missiles_remaining=_BrokenInt()))
        with self.assertRaises(ZeroDivisionError):
            spatial_utils.instrument_scalar(SimpleNamespace(ias=_BrokenFloat()), "ias", default=-1.0)

        class _BrokenTarget:
            def __setattr__(self, name: str, value) -> None:
                raise ZeroDivisionError("unexpected setter bug")

        with self.assertRaises(ZeroDivisionError):
            leader_contracts.clone_assign_field(_BrokenTarget(), "x", 1)

    def test_domain_profile_runtime_isolation_fails_closed_on_mismatched_kernel(self) -> None:
        ground_scenario = {
            "scenario_name": "ground_domain_isolation_invariant",
            "domain_profile": "core,ground",
            "environment": {
                "time_step": 0.1,
                "terrain_type": "flat",
                "wind": {"speed_mps": 0.0, "dir_from_deg": 0.0, "shear_mps_per_km": 0.0},
            },
            "entities": [
                {
                    "name": "Blue_Infantry",
                    "type": "Ground_Infantry_Soldier_MVP",
                    "side": "Blue",
                    "is_agent": True,
                    "pos": [0.0, 0.0, 0.0],
                    "vel": [0.0, 0.0, 0.0],
                    "heading": 90.0,
                }
            ],
            "mission_command": {
                "command_code": 1,
                "target_heading": 90.0,
                "target_speed": 2.0,
                "target_altitude": 0.0,
            },
        }
        ground_sim = ScenarioLoader.create_kernel_for_scenario(ground_scenario)
        self.assertTrue(ground_sim.load_database(_DB_PATH))
        self.assertEqual(ground_sim.domain_profile(), "core,ground")
        loader = ScenarioLoader(ground_sim)
        agent_id = int(loader.load_scenario_data(ground_scenario, seed=11))
        ground_sim.step()
        self.assertTrue(ground_sim.is_unit_active(agent_id))

        air_only_sim = ef_py.SimulationKernel("core,air")
        self.assertTrue(air_only_sim.load_database(_DB_PATH))
        with self.assertRaises(ValueError):
            ScenarioLoader(air_only_sim).load_scenario_data(ground_scenario, seed=11)

    def test_mandatory_kernel_command_sync_propagates_failures_and_preserves_dirty_flag(self) -> None:
        from gym_envs.leader_env_parts.bridges import LeaderCommandBridge
        from gym_envs.leader_env_parts.execution_runtime.policy_runtime import sync_bridge_from_loader
        from gym_envs.leader_env_parts.runtime_facade import LeaderRuntimeFacadeMixin
        from gym_envs.scenario_loader.behavior_runtime.command_chain import (
            sync_kernel_command_chain,
            sync_kernel_mission_command,
        )

        class _Harness(LeaderRuntimeFacadeMixin):
            def __init__(self, loader, bridge):
                self._unwrapped = SimpleNamespace(loader=loader)
                self._bridge = bridge
                self._defer_kernel_command_sync = False
                self._kernel_command_sync_dirty = True

            @property
            def unwrapped(self):
                return self._unwrapped

        # 1. Mission-command sync failure (RuntimeError and AttributeError) propagates and keeps dirty=True.
        for exc_cls in (RuntimeError, AttributeError):
            bridge_calls = []

            class _RecordingBridge:
                def set_state(self, **kwargs):
                    bridge_calls.append(("set_state", kwargs))

                def sync_to_kernel(self, loader):
                    bridge_calls.append(("sync_to_kernel", loader))

            def _failing_mission_sync(cls=exc_cls):
                raise cls("injected mission command sync failure")

            loader = SimpleNamespace(
                _sync_kernel_mission_command=_failing_mission_sync,
                task_order=None,
                leader_intent=None,
                pilot_report=None,
            )
            harness = _Harness(loader, _RecordingBridge())
            harness._kernel_command_sync_dirty = False
            with self.assertRaises(exc_cls):
                harness.flush_kernel_command_sync()
            self.assertTrue(harness._kernel_command_sync_dirty)
            self.assertEqual(bridge_calls, [])

        # 2. Bridge sync_to_kernel failure propagates on both flush_kernel_command_sync and
        #    sync_bridge_from_loader without clearing _kernel_command_sync_dirty.
        for exc_cls in (RuntimeError, AttributeError):
            fail_state = {"should_fail": True}

            class _FaultyBridge:
                def __init__(self):
                    self.synced = 0

                def set_state(self, **kwargs):
                    self.last_state = kwargs

                def sync_to_kernel(self, loader):
                    if fail_state["should_fail"]:
                        raise exc_cls("injected bridge sync failure")
                    self.synced += 1

            bridge = _FaultyBridge()
            mission_calls = []
            loader = SimpleNamespace(
                _sync_kernel_mission_command=lambda: mission_calls.append(1),
                task_order="task",
                leader_intent="intent",
                pilot_report="report",
            )
            harness = _Harness(loader, bridge)
            harness._kernel_command_sync_dirty = False
            with self.assertRaises(exc_cls):
                harness.flush_kernel_command_sync()
            self.assertTrue(harness._kernel_command_sync_dirty)
            self.assertEqual(len(mission_calls), 1)
            self.assertEqual(bridge.synced, 0)

            with self.assertRaises(exc_cls):
                sync_bridge_from_loader(harness)
            self.assertTrue(harness._kernel_command_sync_dirty)

            # Subsequent healthy flush clears _kernel_command_sync_dirty once sync actually succeeds.
            fail_state["should_fail"] = False
            harness.flush_kernel_command_sync()
            self.assertFalse(harness._kernel_command_sync_dirty)
            self.assertEqual(bridge.synced, 1)

        # 3. Optional vs mandatory capability distinction:
        #    - Missing optional loader._sync_kernel_mission_command on a minimal stub still runs
        #      mandatory bridge.sync_to_kernel and clears dirty flag.
        #    - Missing mandatory bridge.sync_to_kernel fails closed with dirty=True.
        ok_bridge_syncs = []

        class _OkBridge:
            def set_state(self, **kwargs):
                pass

            def sync_to_kernel(self, loader):
                ok_bridge_syncs.append(loader)

        minimal_loader = SimpleNamespace(task_order=None, leader_intent=None, pilot_report=None)
        minimal_harness = _Harness(minimal_loader, _OkBridge())
        minimal_harness.flush_kernel_command_sync()
        self.assertFalse(minimal_harness._kernel_command_sync_dirty)
        self.assertEqual(len(ok_bridge_syncs), 1)

        broken_bridge = SimpleNamespace(set_state=lambda **kwargs: None)
        broken_harness = _Harness(minimal_loader, broken_bridge)
        with self.assertRaises(RuntimeError):
            broken_harness.flush_kernel_command_sync()
        self.assertTrue(broken_harness._kernel_command_sync_dirty)

        # 4. ScenarioLoader command-chain sync propagates runtime write faults instead of swallowing
        #    them, while cleanly skipping stubs that do not expose optional set_mission_command.
        class _FailingSim:
            def set_mission_command(self, agent_id, cmd):
                raise RuntimeError("injected set_mission_command failure")

            def set_task_order(self, agent_id, order):
                raise RuntimeError("injected set_task_order failure")

        failing_loader = ScenarioLoader(_FailingSim())
        failing_loader.agent_id = 7
        failing_loader.scenario_data = {"task_order": {"task_type": "CAP"}}
        failing_loader.mission_cmd = {
            "command_code": 1,
            "target_heading": 90.0,
            "target_altitude": 3000.0,
            "target_speed": 200.0,
        }
        with self.assertRaises(RuntimeError):
            sync_kernel_mission_command(failing_loader)

        task = ef_py.TaskOrder()
        task.active = True
        bridge = LeaderCommandBridge()
        bridge.set_state(task_order=task, leader_intent=None, pilot_report=None)
        failing_loader.task_order = task
        failing_loader._leader_phase_manager = bridge
        with self.assertRaises(RuntimeError):
            sync_kernel_command_chain(failing_loader)

        stub_loader = ScenarioLoader(SimpleNamespace())
        stub_loader.agent_id = 7
        stub_loader.scenario_data = {}
        sync_kernel_mission_command(stub_loader)


if __name__ == "__main__":
    unittest.main()
