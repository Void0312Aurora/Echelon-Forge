"""CSG-S2-A minimal DDG/CIWS/HVU release-gate vertical slice."""

from __future__ import annotations

import math

from python.runtime_bootstrap import ensure_repo_imports

ensure_repo_imports()

from python.scenario.runtime.csg_s2_aaw import run_csg_s2_aaw_probe


def test_s2_aaw_release_gate_and_ciws_effect_are_native_and_deterministic() -> None:
    result = run_csg_s2_aaw_probe(seed=20261235)
    cases = {case["case"]: case for case in result["cases"]}

    assert all(
        cases[name]["launch_count"] == 0 and cases[name]["ammo_delta"] == 0
        for name in ("no_track", "wrong_authority", "roe_hold", "no_ammo", "cooldown")
    )

    miss = cases["ciws_miss_leaker"]
    assert (
        miss["launch_count"] == 1
        and miss["launch_accepted"]
        and miss["ammo_delta"] == -1
        and miss["miss_effect_outcome"] == "miss"
        and miss["target_active"] is False
        and miss["leaker_damage_applied"]
        and miss["hvu_health_delta"] < 0.0
        and miss["termination_reason"] == "native_proximity_impact"
        and miss["damage_chain"]["damage_chain_valid"] is True
        and miss["damage_chain"]["nearest_approach_event_count"] == 1
        and miss["damage_chain"]["fuze_event_count"] == 1
        and miss["damage_chain"]["proximity_effect_event_count"] == 1
        and miss["damage_chain"]["damage_report_count"] == 1
        and miss["damage_chain"]["fuze_triggered"] is True
        and miss["damage_chain"]["fuze_terminal_track_valid"] is True
        and miss["damage_chain"]["fuze_target_detected"] is True
        and miss["damage_chain"]["proximity_effect_event_id"] == miss["damage_chain"]["damage_report_source_event_id"]
    )

    accepted = cases["accepted_ciws_intercept"]
    assert (
        accepted["launch_count"] == 1
        and accepted["launch_accepted"]
        and accepted["selected_launcher"]
        and accepted["ammo_delta"] == -1
        and accepted["cooldown_delta_s"] > 0.0
        and accepted["effect_trigger"] == "naval_ciws_intercept"
        and accepted["effect_outcome"] == "hit"
        and accepted["target_active"] is False
        and accepted["termination_reason"] == "ciws_intercept_hit"
    )
    layered = result["layered"]
    assert layered["vls_ammo_delta"] == -1
    assert layered["vls_launch_count"] == 1
    assert layered["vls_launch_accepted"] is True
    assert layered["ciws_ammo_delta"] == -1
    assert layered["ciws_launch_count"] == 1
    assert layered["ciws_launch_accepted"] is True
    assert layered["ciws_effect_count"] == 1
    assert layered["ciws_effect_outcome"] == "hit"
    assert layered["first_target_active"] is True
    assert layered["second_target_active"] is False
    assert layered["hvu_active"] is True

    guidance = result["vls_guidance"]
    assert guidance["launched"] is True
    assert len(guidance["trace"]) >= 5
    assert any(item["seeker_has_valid_track"] for item in guidance["trace"])
    assert any(item["terminal_seeker_active"] for item in guidance["trace"])
    assert all(item["seeker_mode"] in (0, 1, 2) for item in guidance["trace"])
    assert all(math.isfinite(float(item["guidance_accel_mps2"])) for item in guidance["trace"])
    assert guidance["first"]["proximity_min_dist_m"] > guidance["last"]["proximity_min_dist_m"]
    assert guidance["dropout_seen"] is True
    assert guidance["reacquire_seen"] is True
    assert isinstance(guidance["fuze_event_count"], int)
    assert isinstance(guidance["effects_event_count"], int)
    assert isinstance(guidance["damage_report_count"], int)
    if guidance["fuze_event_count"] > 0:
        assert guidance["fuze_triggered"] is True
        assert guidance["effect_trigger"] == "proximity_fuze"
        assert guidance["effects_event_count"] >= 1
        assert guidance["damage_report_count"] >= 1
        assert guidance["effect_outcome"] in {"damage_applied", "detonated_no_effect"}
    assert result["vls_guidance_replay_equal"] is True

    raid = result["raid"]
    assert raid == {
        "launch_count": 2,
        "intercept_count": 2,
        "all_targets_terminated": True,
        "hvu_active": True,
    }
    assert result["same_seed_replay_equal"] is True
