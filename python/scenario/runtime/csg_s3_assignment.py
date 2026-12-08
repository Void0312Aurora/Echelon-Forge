"""Deterministic S3-1 tactical-picture assignment projection.

This module consumes the maintained native track debug surface. It does not
invent a second CEC graph or replace the native fire-control gate.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable

from python.scenario.runtime.csg_s3_events import CsgS3EventLog

# Mirrors C++ `TrackClass::Hostile` (`src/components/systems/track_management.h`).
HOSTILE_TRACK_CLASS = 2


@dataclass(frozen=True)
class TacticalTrack:
    entity_id: int
    track_id: int
    source_id: int
    source: int
    status: int
    usability: int
    quality: float
    confidence: float
    range_m: float
    classification: int
    time_since_update_s: float

    @classmethod
    def from_native(cls, track: Any, source_id: int = 0) -> "TacticalTrack":
        return cls(
            entity_id=int(getattr(track, "entity_id", 0)),
            track_id=int(getattr(track, "id", 0)),
            source_id=int(source_id),
            source=int(getattr(track, "source", 0)),
            status=int(getattr(track, "status", 0)),
            usability=int(getattr(track, "usability", 0)),
            quality=float(getattr(track, "quality", 0.0)),
            confidence=float(getattr(track, "confidence", 0.0)),
            range_m=float(getattr(track, "range", 0.0)),
            classification=int(getattr(track, "classification", 0)),
            time_since_update_s=float(getattr(track, "time_since_update", 0.0)),
        )

    @property
    def tactical(self) -> bool:
        return (
            self.entity_id > 0
            and self.classification == HOSTILE_TRACK_CLASS
            and self.usability == 2
            and self.status == 1
        )

    @property
    def threat_band(self) -> int:
        if self.range_m <= 2_500.0:
            return 3
        if self.range_m <= 12_000.0:
            return 2
        return 1


def rank_tracks(tracks: Iterable[TacticalTrack]) -> list[TacticalTrack]:
    """Apply the documented deterministic S3-1 priority order."""
    return sorted(
        (track for track in tracks if track.tactical),
        key=lambda track: (
            -track.threat_band,
            -track.confidence,
            track.range_m,
            -track.quality,
            track.track_id,
            track.entity_id,
            track.source_id,
            track.source,
        ),
    )


def assign_target(
    tracks: Iterable[TacticalTrack],
    *,
    shooter_id: int,
    time_s: float = 0.0,
    time_step_s: float = 0.5,
    event_log: CsgS3EventLog | None = None,
) -> TacticalTrack | None:
    """Select one tactical owner and record an auditable assignment event."""
    ranked = rank_tracks(tracks)
    selected = ranked[0] if ranked else None
    step_s = float(time_step_s) if float(time_step_s) > 0.0 else 0.5
    if selected is not None and event_log is not None:
        event_log.record(
            tick=round(float(time_s) / step_s),
            time_s=time_s,
            event_type="target_assigned",
            actor_id=shooter_id,
            target_id=selected.entity_id,
            source="s3_1_assignment_projection",
            reason="threat_band_confidence_range_quality_track_id",
            authority="native_fire_control_pending",
            data={
                "track_id": selected.track_id,
                "source_id": selected.source_id,
                "threat_band": selected.threat_band,
                "quality": round(selected.quality, 6),
                "confidence": round(selected.confidence, 6),
            },
        )
    return selected


__all__ = ["HOSTILE_TRACK_CLASS", "TacticalTrack", "assign_target", "rank_tracks"]
