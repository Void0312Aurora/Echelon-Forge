from __future__ import annotations

import copy
import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

from python.runtime_bootstrap import ensure_repo_imports, resolve_repo_path

ensure_repo_imports()

from python.testing.naval.csg_s2_acceptance import (  # noqa: E402
  run_csg_s2_acceptance,
  validate_csg_s2_acceptance_artifact,
)
from tools.runners import run_csg_s2_acceptance as acceptance_cli  # noqa: E402


_SCENARIO = resolve_repo_path("scenarios", "naval", "csg", "csg_s2_unified_acceptance_v1.json")


def _synthetic_valid_artifact() -> dict:
  return {
    "schema": "csg.s3.acceptance.artifact.v1",
    "source_schema": "csg.s2.unified.acceptance.evidence.v1",
    "scenario": "scenarios/naval/csg/csg_s2_unified_acceptance_v1.json",
    "seed": 20261240,
    "acceptance_contract": {
      "required_domains": ["AAW", "ASuW", "ASW", "EW", "CEC", "carrier_air", "commander", "replay"],
      "required_evidence": [
        "track", "launch", "effects", "damage", "jammer_projection",
        "sortie_turnaround", "authority_chain", "deterministic_trace",
      ],
      "deferred_claims": [
        "calibrated_operational_effectiveness",
        "full_carrier_air_wing_cycle",
        "large_scale_rl_training",
      ],
    },
    "native": {
      "cec": {"track_entity_id": 100, "source": 4, "usability": 2, "messages": 4},
      "aaw": {"fired": True, "vls_before": 90.0, "vls_after": 89.0},
      "asuw": {"fired": True, "deck_gun_before": 600.0, "deck_gun_after": 599.0},
      "asw": {"fired": True, "torpedo_before": 4.0, "torpedo_after": 3.0},
      "ew": {"transmitting": True, "mode": 1, "start_time_s": 0.0},
      "carrier_air": {
        "helo_id": 200,
        "airborne": True,
        "recovered": True,
        "blocked_by_turnaround": True,
        "relaunched_after_turnaround": True,
      },
      "commander": {"task_active": True, "task_group_id": 9201, "supporting_node_id": 9201},
      "authority_chain": {
        "evidence_kind": "native_mission_command_release",
        "otc_entity_id": 10,
        "shooter_entity_id": 11,
        "target_entity_id": 100,
        "self_grant_rejected": True,
        "all_zero_authority_rejected": True,
        "unspecified_roe_rejected": True,
        "otc_delegated_release_fired": True,
        "weapon_release_consumed": True,
        "vls_before": 90.0,
        "vls_after": 89.0,
      },
      "engagement_events": {
        "launch": 3,
        "effects": 2,
        "damage_reports": 1,
        "warhead_mechanism": 0,
        "diagnostics": 1,
      },
    },
    "commander_rl": {
      "evidence_kind": "tasking_authority_projection",
      "target_id": 100,
      "target_expected": 100,
      "authorized": True,
      "authority_holder_id": 11,
    },
    "replay": {"frame_count": 240, "deterministic": True},
    "verification": {
      "frame_digest_deterministic": True,
      "event_digest_deterministic": True,
      "native_event_stream_present": True,
    },
  }


class NavalCsgS2AcceptanceRunnerTests(unittest.TestCase):
  def test_runner_emits_all_required_evidence_and_deterministic_replay(self) -> None:
    with tempfile.TemporaryDirectory() as tmpdir:
      output = Path(tmpdir) / "csg_s2_acceptance.json"
      artifact = run_csg_s2_acceptance(_SCENARIO, seed=20261240, output_path=output)
      self.assertEqual(artifact["schema"], "csg.s3.acceptance.artifact.v1")
      self.assertEqual(artifact["source_schema"], "csg.s2.unified.acceptance.evidence.v1")
      self.assertEqual(artifact["environment"], {"time_step_s": 0.5, "max_steps": 240})
      self.assertEqual(artifact["frames"]["frame_count"], 240)
      self.assertEqual(artifact["replay"]["frame_digest_sha256"], artifact["frames"]["frame_digest_sha256"])
      self.assertEqual(artifact["replay"]["event_digest_sha256"], artifact["events"]["event_digest_sha256"])
      self.assertTrue(artifact["native"]["aaw"]["fired"])
      self.assertTrue(artifact["native"]["asuw"]["fired"])
      self.assertTrue(artifact["native"]["asw"]["fired"])
      self.assertTrue(artifact["native"]["ew"]["transmitting"])
      self.assertTrue(artifact["native"]["carrier_air"]["airborne"])
      self.assertTrue(artifact["native"]["carrier_air"]["recovered"])
      self.assertTrue(artifact["native"]["carrier_air"]["blocked_by_turnaround"])
      self.assertTrue(artifact["native"]["carrier_air"]["relaunched_after_turnaround"])
      auth = artifact["native"]["authority_chain"]
      self.assertEqual(auth["evidence_kind"], "native_mission_command_release")
      self.assertTrue(auth["self_grant_rejected"])
      self.assertTrue(auth["all_zero_authority_rejected"])
      self.assertTrue(auth["unspecified_roe_rejected"])
      self.assertTrue(auth["otc_delegated_release_fired"])
      self.assertTrue(auth["weapon_release_consumed"])
      self.assertTrue(artifact["replay"]["deterministic"])
      self.assertEqual(
        artifact["replay"]["digest_a"], artifact["replay"]["digest_b"]
      )
      self.assertGreaterEqual(artifact["native"]["engagement_events"]["launch"], 3)
      self.assertGreaterEqual(artifact["native"]["engagement_events"]["effects"], 1)
      self.assertGreaterEqual(artifact["native"]["engagement_events"]["damage_reports"], 1)
      self.assertGreaterEqual(artifact["native"]["engagement_events"]["diagnostics"], 1)
      self.assertEqual(artifact["commander_rl"]["evidence_kind"], "tasking_authority_projection")
      self.assertEqual(artifact["commander_rl"]["target_id"], artifact["commander_rl"]["target_expected"])
      self.assertTrue(artifact["commander_rl"]["authorized"])
      self.assertTrue(artifact["verification"]["passed"])
      self.assertEqual(artifact["verification"]["failed_checks"], [])
      self.assertTrue(output.exists())
      persisted = json.loads(output.read_text(encoding="utf-8"))
      self.assertEqual(persisted["replay"], artifact["replay"])

  def test_cli_exit_code_enforces_every_required_domain_and_evidence_section(self) -> None:
    base = _synthetic_valid_artifact()
    with tempfile.TemporaryDirectory() as tmpdir:
      out_path = str(Path(tmpdir) / "out.json")
      buf = io.StringIO()
      with mock.patch("python.testing.naval.csg_s2_acceptance.run_csg_s2_acceptance", return_value=base):
        with redirect_stdout(buf):
          self.assertEqual(acceptance_cli.main(["--scenario", str(_SCENARIO), "--output", out_path]), 0)

      mutations = [
        ("cec_usability", lambda a: a["native"]["cec"].__setitem__("usability", 1)),
        ("cec_source", lambda a: a["native"]["cec"].__setitem__("source", 1)),
        ("ew_transmitting", lambda a: a["native"]["ew"].__setitem__("transmitting", False)),
        ("carrier_air_turnaround", lambda a: a["native"]["carrier_air"].__setitem__("blocked_by_turnaround", False)),
        ("carrier_air_recovery", lambda a: a["native"]["carrier_air"].__setitem__("recovered", False)),
        ("commander_task", lambda a: a["native"]["commander"].__setitem__("task_active", False)),
        ("commander_projection", lambda a: a["commander_rl"].__setitem__("authorized", False)),
        ("authority_self_grant", lambda a: a["native"]["authority_chain"].__setitem__("self_grant_rejected", False)),
        ("authority_release", lambda a: a["native"]["authority_chain"].__setitem__("otc_delegated_release_fired", False)),
        ("aaw_fired", lambda a: a["native"]["aaw"].__setitem__("fired", False)),
        ("asuw_fired", lambda a: a["native"]["asuw"].__setitem__("fired", False)),
        ("asw_fired", lambda a: a["native"]["asw"].__setitem__("fired", False)),
        ("damage_missing", lambda a: a["native"]["engagement_events"].__setitem__("damage_reports", 0)),
        ("effects_missing", lambda a: a["native"]["engagement_events"].__setitem__("effects", 0)),
        ("replay_nondeterministic", lambda a: a["verification"].__setitem__("event_digest_deterministic", False)),
      ]
      for label, mutate in mutations:
        with self.subTest(label=label):
          broken = copy.deepcopy(base)
          mutate(broken)
          buf = io.StringIO()
          with mock.patch("python.testing.naval.csg_s2_acceptance.run_csg_s2_acceptance", return_value=broken):
            with redirect_stdout(buf):
              rc = acceptance_cli.main(["--scenario", str(_SCENARIO), "--output", out_path])
          self.assertEqual(rc, 1)
          summary = json.loads(buf.getvalue())
          self.assertFalse(summary["verification"]["passed"])
          self.assertTrue(summary["verification"]["failed_checks"])

  def test_validator_fails_closed_on_unknown_required_contract_items_and_ignores_deferred(self) -> None:
    base = _synthetic_valid_artifact()
    scenario = json.loads(Path(_SCENARIO).read_text(encoding="utf-8"))
    ok, failures = validate_csg_s2_acceptance_artifact(base, scenario)
    self.assertTrue(ok)
    self.assertEqual(failures, [])

    bad_domain_scenario = copy.deepcopy(scenario)
    bad_domain_scenario["acceptance"]["required_domains"].append("unimplemented_domain")
    ok_bad_domain, failures_bad_domain = validate_csg_s2_acceptance_artifact(base, bad_domain_scenario)
    self.assertFalse(ok_bad_domain)
    self.assertIn("domain:unknown:unimplemented_domain", failures_bad_domain)

    bad_ev_scenario = copy.deepcopy(scenario)
    bad_ev_scenario["acceptance"]["required_evidence"].append("unimplemented_evidence")
    ok_bad_ev, failures_bad_ev = validate_csg_s2_acceptance_artifact(base, bad_ev_scenario)
    self.assertFalse(ok_bad_ev)
    self.assertIn("evidence:unknown:unimplemented_evidence", failures_bad_ev)


if __name__ == "__main__":
  unittest.main()
