from __future__ import annotations

from python.scenario.runtime.csg_s3_events import (
    CsgS3Event,
    CsgS3EventLog,
    EVENT_DIGEST_SCHEMA,
    EVENT_SCHEMA,
    append_native_engagement_events,
    canonical_events,
    event_digest,
)


def test_naval_event_envelope_has_stable_identity_and_schema() -> None:
    event = CsgS3Event(
        time_s=1.23456789,
        event_type="target_assigned",
        actor_id=11,
        target_id=22,
        source="csg_scheduler",
        reason="highest_threat",
        authority="valid",
        data={"quality": 0.9},
    )
    row = event.as_dict()
    assert row["schema"] == EVENT_SCHEMA
    assert row["tick"] == 0
    assert row["event_id"] == ""
    assert row["time_s"] == 1.234568
    assert len(row["evidence_id"]) == 16
    assert event.as_dict() == row


def test_naval_event_log_digest_is_order_independent_after_canonical_sort() -> None:
    first = CsgS3EventLog()
    first.record(time_s=2.0, tick=2, event_type="weapon_released", actor_id=11, target_id=22)
    first.record(time_s=1.0, tick=1, event_type="track_created", actor_id=11, target_id=22)

    second = CsgS3EventLog()
    second.record(time_s=1.0, tick=1, event_type="track_created", actor_id=11, target_id=22)
    second.record(time_s=2.0, tick=2, event_type="weapon_released", actor_id=11, target_id=22)

    assert [row["event_id"] for row in first.events] == ["e000001", "e000000"]
    assert [row["event_id"] for row in second.events] == ["e000000", "e000001"]
    assert first.digest() == second.digest()
    evidence = first.evidence()
    assert evidence["schema"] == EVENT_DIGEST_SCHEMA
    assert evidence["event_count"] == 2
    assert evidence["event_digest_sha256"] == event_digest(second.events)


def test_naval_event_log_deduplicates_cumulative_native_engagement_events() -> None:
    from types import SimpleNamespace

    recent = SimpleNamespace(
        launch_events=[
            SimpleNamespace(
                event_id=701,
                event_time_s=1.5,
                shooter=SimpleNamespace(entity_id=101),
                target=SimpleNamespace(entity_id=202),
                selected_munition="naval:vls_sam",
                selected_launcher="fwd_vls_sam",
                accepted=True,
                reason="",
                request_id=700,
                ammo_delta=-1,
            )
        ],
        effects_events=[
            SimpleNamespace(
                event_id=801,
                detonation_time_s=2.0,
                munition=SimpleNamespace(entity_id=303),
                target=SimpleNamespace(entity_id=202),
                trigger_type="naval_ciws_intercept",
                outcome_state="hit",
                effect_family="ciws",
            )
        ],
        damage_reports=[],
        diagnostics_traces=[],
        platform_consequence_events=[],
    )

    log = CsgS3EventLog()
    first_added = append_native_engagement_events(log, recent, tick=3, default_time_s=1.5)
    second_added = append_native_engagement_events(log, recent, tick=4, default_time_s=2.0)
    assert first_added == 2
    assert second_added == 0
    assert len(log.events) == 2
    launch_row = next(row for row in log.events if row["event_type"] == "weapon_released")
    assert launch_row["evidence_id"] == "native:weapon_released:701"
    assert launch_row["actor_id"] == 101
    assert launch_row["target_id"] == 202
    assert launch_row["data"]["selected_launcher"] == "fwd_vls_sam"
    effect_row = next(row for row in log.events if row["event_type"] == "effect_applied")
    assert effect_row["evidence_id"] == "native:effect_applied:801"
    assert effect_row["actor_id"] == 303
    assert effect_row["target_id"] == 202


def test_naval_event_log_keeps_authority_and_reason_auditable() -> None:
    log = CsgS3EventLog()
    log.record(
        time_s=4.0,
        event_type="engagement_authorized",
        actor_id=11,
        target_id=22,
        source="commander",
        reason="roe_and_track_valid",
        authority="valid",
    )
    row = log.events[0]
    assert row["source"] == "commander"
    assert row["reason"] == "roe_and_track_valid"
    assert row["authority"] == "valid"


def test_canonical_events_and_digest_tie_break_mapping_rows_by_data() -> None:
    base = {
        "schema": EVENT_SCHEMA,
        "tick": 3,
        "time_s": 1.5,
        "parent_event_id": "",
        "event_type": "diagnostic",
        "actor_id": 11,
        "target_id": 22,
        "source": "runtime",
        "reason": "tied_metadata",
        "authority": "observed",
        "evidence_id": "",
    }
    row_a = {**base, "event_id": "e000001", "data": {"label": "alpha", "value": 1}}
    row_b = {**base, "event_id": "e000002", "data": {"label": "beta", "value": 2}}

    fwd = canonical_events([row_a, row_b])
    rev = canonical_events([row_b, row_a])
    assert [row["data"] for row in fwd] == [row_a["data"], row_b["data"]]
    assert [row["data"] for row in rev] == [row_a["data"], row_b["data"]]
    assert event_digest([row_a, row_b]) == event_digest([row_b, row_a])

    dup_a = {**row_a, "evidence_id": "dup:1"}
    dup_b = {**row_b, "evidence_id": "dup:1"}
    assert event_digest([dup_a, dup_b]) == event_digest([dup_b, dup_a])
