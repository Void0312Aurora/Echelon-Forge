"""Deterministic event envelope and canonical digest substrate for CSG-S3."""

from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import json
import math
from typing import Any, Iterable, Mapping, Sequence


EVENT_SCHEMA = "csg.s3.event.v1"
EVENT_DIGEST_SCHEMA = "csg.s3.event_stream.v1"

EVENT_TYPES = frozenset(
    {
        "track_created",
        "track_relayed",
        "track_fused",
        "track_degraded",
        "track_expired",
        "target_assigned",
        "authority_checked",
        "engagement_authorized",
        "weapon_released",
        "nearest_approach",
        "fuze_evaluated",
        "effect_applied",
        "damage_reported",
        "warhead_mechanism",
        "platform_consequence",
        "jammer_state_changed",
        "sortie_launched",
        "sortie_recovered",
        "commander_decision",
        "rl_action",
        "diagnostic",
    }
)


def canonical_digest(payload: Any) -> str:
    encoded = json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
        allow_nan=False,
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _entity_id(value: Any) -> int:
    if value is None:
        return 0
    if hasattr(value, "entity_id"):
        value = getattr(value, "entity_id")
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def _finite_float(value: Any, fallback: float) -> float:
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return float(fallback)
    return parsed if math.isfinite(parsed) else float(fallback)


def _first_present_id(obj: Any, *attr_names: str) -> int | None:
    for name in attr_names:
        val = getattr(obj, name, None)
        if val is not None:
            try:
                parsed = int(val)
                if parsed != 0:
                    return parsed
            except (TypeError, ValueError):
                continue
    return None


@dataclass(frozen=True)
class CsgS3Event:
    time_s: float
    event_type: str
    tick: int = 0
    event_id: str = ""
    parent_event_id: str = ""
    actor_id: int = 0
    target_id: int = 0
    source: str = "runtime"
    reason: str = ""
    authority: str = "unknown"
    evidence_id: str = ""
    data: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "schema": EVENT_SCHEMA,
            "tick": int(self.tick),
            "time_s": round(float(self.time_s), 6),
            "event_id": str(self.event_id),
            "parent_event_id": str(self.parent_event_id),
            "event_type": str(self.event_type),
            "actor_id": int(self.actor_id),
            "target_id": int(self.target_id),
            "source": str(self.source),
            "reason": str(self.reason),
            "authority": str(self.authority),
            "evidence_id": str(self.evidence_id),
            "data": dict(self.data),
        }
        if not payload["evidence_id"]:
            identity = {k: v for k, v in payload.items() if k not in {"event_id", "evidence_id"}}
            payload["evidence_id"] = canonical_digest(identity)[:16]
        return payload


def _canonical_content_json(row: Mapping[str, Any]) -> str:
    content = {k: v for k, v in row.items() if k != "event_id"}
    return json.dumps(
        content,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
        allow_nan=False,
    )


def _canonical_sort_key(row: Mapping[str, Any]) -> tuple[Any, ...]:
    return (
        int(row.get("tick", 0)),
        float(row.get("time_s", 0.0)),
        str(row.get("event_type", "")),
        int(row.get("actor_id", 0)),
        int(row.get("target_id", 0)),
        str(row.get("source", "")),
        str(row.get("reason", "")),
        str(row.get("authority", "")),
        str(row.get("evidence_id", "")),
        str(row.get("parent_event_id", "")),
        _canonical_content_json(row),
    )


def canonical_events(events: Iterable[CsgS3Event | Mapping[str, Any]]) -> list[dict[str, Any]]:
    rows = [event.as_dict() if isinstance(event, CsgS3Event) else dict(event) for event in events]
    return sorted(rows, key=_canonical_sort_key)


def event_digest(events: Iterable[CsgS3Event | Mapping[str, Any]]) -> str:
    # Exclude run-local insertion-order `event_id` so canonical sorting produces
    # a genuinely insertion-order-independent content digest.
    normalized = [
        {k: v for k, v in row.items() if k != "event_id"}
        for row in canonical_events(events)
    ]
    return canonical_digest(normalized)


class CsgS3EventLog:
    """Append-only collector with deterministic run-local event sequence."""

    def __init__(self) -> None:
        self._events: list[CsgS3Event] = []
        self._next_seq: int = 0
        self._seen_native_keys: set[tuple[str, int]] = set()

    def _allocate_event_id(self) -> str:
        event_id = f"e{self._next_seq:06d}"
        self._next_seq += 1
        return event_id

    def append(self, event: CsgS3Event) -> CsgS3Event:
        if event.event_type not in EVENT_TYPES:
            raise ValueError(f"unsupported CSG-S3 event type: {event.event_type}")
        if event.event_id:
            if event.event_id.startswith("e") and event.event_id[1:].isdigit():
                self._next_seq = max(self._next_seq, int(event.event_id[1:]) + 1)
            self._events.append(event)
            return event
        return self.record(
            tick=event.tick,
            time_s=event.time_s,
            event_type=event.event_type,
            actor_id=event.actor_id,
            target_id=event.target_id,
            source=event.source,
            reason=event.reason,
            authority=event.authority,
            parent_event_id=event.parent_event_id,
            evidence_id=event.evidence_id,
            data=event.data,
        )

    def record(
        self,
        *,
        time_s: float,
        event_type: str,
        tick: int = 0,
        actor_id: int = 0,
        target_id: int = 0,
        source: str = "runtime",
        reason: str = "",
        authority: str = "unknown",
        parent_event_id: str = "",
        evidence_id: str = "",
        data: Mapping[str, Any] | None = None,
    ) -> CsgS3Event:
        if event_type not in EVENT_TYPES:
            raise ValueError(f"unsupported CSG-S3 event type: {event_type}")
        event = CsgS3Event(
            time_s=time_s,
            event_type=event_type,
            tick=tick,
            event_id=self._allocate_event_id(),
            parent_event_id=parent_event_id,
            actor_id=actor_id,
            target_id=target_id,
            source=source,
            reason=reason,
            authority=authority,
            evidence_id=evidence_id,
            data=dict(data or {}),
        )
        self._events.append(event)
        return event

    @property
    def events(self) -> list[dict[str, Any]]:
        return canonical_events(self._events)

    def digest(self) -> str:
        return event_digest(self._events)

    def evidence(self) -> dict[str, Any]:
        return {
            "schema": EVENT_DIGEST_SCHEMA,
            "event_count": len(self._events),
            "event_digest_sha256": self.digest(),
            "events": self.events,
            "canonicalization": "json.sort_keys=true,separators=(',',':'),ensure_ascii=true,allow_nan=false",
        }


def _extract_native_scalar_fields(native: Any, field_names: Sequence[str]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for field_name in field_names:
        if hasattr(native, field_name):
            value = getattr(native, field_name)
            if isinstance(value, float) and not math.isfinite(value):
                continue
            out[field_name] = (
                value if isinstance(value, (str, int, float, bool)) else str(value)
            )
    return out


def append_native_engagement_events(
    log: CsgS3EventLog,
    recent_events: Any,
    *,
    tick: int = 0,
    default_time_s: float = 0.0,
) -> int:
    """Map the maintained native engagement export into the S3 envelope.

    `export_recent_engagement_events()` returns a cumulative rolling buffer;
    deduplicate by `(event_type, native_id)` so repeated per-step ingestion
    records each native event exactly once.
    """

    mappings: Sequence[tuple[str, str, tuple[str, ...]]] = (
        ("launch_events", "weapon_released", ("event_time_s",)),
        ("nearest_approach_events", "nearest_approach", ("nearest_approach_time_s", "source_time_s")),
        ("fuze_evaluation_events", "fuze_evaluated", ("detonation_time_s", "source_time_s")),
        ("effects_events", "effect_applied", ("detonation_time_s", "nearest_approach_time_s")),
        ("damage_reports", "damage_reported", ("report_time_s",)),
        ("warhead_mechanism_events", "warhead_mechanism", ("detonation_time_s", "source_time_s")),
        ("platform_consequence_events", "platform_consequence", ("event_time_s", "source_time_s")),
        ("diagnostics_traces", "diagnostic", ("source_time_s", "event_time_s")),
    )
    count = 0
    for attribute, event_type, time_fields in mappings:
        for native in list(getattr(recent_events, attribute, ())):
            header = getattr(native, "header", None)
            native_id = _first_present_id(native, "event_id", "report_id", "trace_id")
            if native_id is None and header is not None:
                native_id = _first_present_id(header, "event_id", "trace_id")

            if native_id is not None:
                dedup_key = (event_type, int(native_id))
                if dedup_key in log._seen_native_keys:
                    continue
                log._seen_native_keys.add(dedup_key)

            target = _entity_id(getattr(native, "target", None))
            if not target and header is not None:
                target = _entity_id(getattr(header, "target", None))

            actor = 0
            for candidate_obj in (native, header):
                if candidate_obj is None:
                    continue
                for attr_name in ("shooter", "launcher", "munition", "spawned_munition"):
                    actor = _entity_id(getattr(candidate_obj, attr_name, None))
                    if actor:
                        break
                if actor:
                    break

            event_time = float(default_time_s)
            for time_field in time_fields:
                raw_time = getattr(native, time_field, None)
                if raw_time is None and header is not None:
                    raw_time = getattr(header, time_field, None)
                if raw_time is not None:
                    parsed_time = _finite_float(raw_time, float("nan"))
                    if math.isfinite(parsed_time):
                        event_time = parsed_time
                        break

            data: dict[str, Any] = {"native_type": type(native).__name__}
            if event_type == "weapon_released":
                data.update(
                    {
                        "accepted": bool(getattr(native, "accepted", False)),
                        "selected_launcher": str(getattr(native, "selected_launcher", "")),
                        "selected_munition": str(getattr(native, "selected_munition", "")),
                        "ammo_delta": int(getattr(native, "ammo_delta", 0)),
                    }
                )
            elif event_type == "damage_reported":
                data.update(
                    {
                        "hp_delta": _finite_float(getattr(native, "hp_delta", 0.0), 0.0),
                        "destroyed": bool(getattr(native, "destroyed", False)),
                        "source_event_id": int(getattr(native, "source_event_id", 0)),
                    }
                )
            elif event_type == "warhead_mechanism":
                data.update(
                    _extract_native_scalar_fields(
                        native,
                        (
                            "mechanism_family",
                            "warhead_mass_kg",
                            "lethal_radius_m",
                            "damage_scalar",
                            "effective_radius_m",
                        ),
                    )
                )
            elif event_type == "platform_consequence":
                data.update(
                    _extract_native_scalar_fields(
                        native,
                        (
                            "outcome_state",
                            "loss_state",
                            "mobility_kill",
                            "firepower_kill",
                            "sensor_kill",
                            "source_event_id",
                        ),
                    )
                )
            elif event_type == "diagnostic":
                data.update(
                    _extract_native_scalar_fields(
                        native,
                        ("stage", "reason", "status", "outcome_state", "trace_id"),
                    )
                )
            else:
                data.update(
                    _extract_native_scalar_fields(
                        native,
                        (
                            "trigger_type",
                            "outcome_state",
                            "triggered",
                            "failure_reason",
                            "miss_distance_m",
                            "fuze_type",
                            "effect_family",
                        ),
                    )
                )

            evidence_id = f"native:{event_type}:{native_id}" if native_id is not None else ""
            log.record(
                tick=tick,
                time_s=event_time,
                event_type=event_type,
                actor_id=actor,
                target_id=target,
                source="native_engagement_export",
                reason="native_event",
                authority="observed",
                evidence_id=evidence_id,
                data=data,
            )
            count += 1
    return count


__all__ = [
    "CsgS3Event",
    "CsgS3EventLog",
    "EVENT_DIGEST_SCHEMA",
    "EVENT_SCHEMA",
    "EVENT_TYPES",
    "append_native_engagement_events",
    "canonical_digest",
    "canonical_events",
    "event_digest",
]
