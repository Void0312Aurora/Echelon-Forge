"""Read-only projection of ordinary, recorded room temperatures.

This static value contract does not obtain observations from a runtime or
admit, update, restore, or execute a World. Source labels are local to the
recording; exact input byte facts are separate from those labels.
"""

from __future__ import annotations

import json
import math
from dataclasses import InitVar, dataclass, field
from statistics import mean
from typing import Any

from echelon_forge_sdk.composition.byte_facts import raw_sha256
from echelon_forge_sdk.composition.identity import reject_duplicate_json_pairs
from echelon_forge_sdk.composition.values import inspect_field_keys

SNAPSHOT_SCHEMA = "room_temperature_snapshot.v1"
READOUT_SCHEMA = "room_temperature_readout.v1"


@dataclass(frozen=True)
class RoomTemperatureReading:
    room_id: str
    temperature_c: float


@dataclass(frozen=True)
class RoomTemperatureSnapshot:
    """Detached value returned after parsing a recording's exact bytes."""

    raw_bytes: InitVar[bytes]
    source_id: str = field(init=False)
    revision: int = field(init=False)
    rooms: tuple[RoomTemperatureReading, ...] = field(init=False)
    source_sha256: str = field(init=False)
    source_size_bytes: int = field(init=False)

    def __post_init__(self, raw_bytes: bytes) -> None:
        source_id, revision, rooms = _snapshot_fields(raw_bytes)
        object.__setattr__(self, "source_id", source_id)
        object.__setattr__(self, "revision", revision)
        object.__setattr__(self, "rooms", rooms)
        object.__setattr__(self, "source_sha256", raw_sha256(raw_bytes))
        object.__setattr__(self, "source_size_bytes", len(raw_bytes))


def _object_fields(value: Any, fields: tuple[str, ...], label: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValueError(f"{label} must be a JSON object")
    facts = inspect_field_keys(value, fields)
    if not facts.exact:
        raise ValueError(
            f"{label} fields: missing={sorted(facts.missing)}, "
            f"unexpected={sorted(facts.unexpected)}"
        )
    return value


def _label(value: Any, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} must be a non-empty string")
    try:
        value.encode("utf-8")
    except UnicodeEncodeError as exc:
        raise ValueError(f"{field} must contain valid Unicode text") from exc
    return value


def _temperature(value: Any, field: str) -> float:
    if type(value) not in (int, float):
        raise ValueError(f"{field} must be a finite Celsius number")
    try:
        temperature = float(value)
    except OverflowError as exc:
        raise ValueError(f"{field} must be a finite Celsius number") from exc
    if not math.isfinite(temperature):
        raise ValueError(f"{field} must be a finite Celsius number")
    if type(value) is int and int(temperature) != value:
        raise ValueError(f"{field} integer is not exactly representable as a Celsius number")
    return temperature


def _snapshot_fields(raw_bytes: bytes) -> tuple[str, int, tuple[RoomTemperatureReading, ...]]:
    if not isinstance(raw_bytes, bytes):
        raise TypeError("snapshot input must be immutable bytes")
    document = json.loads(raw_bytes.decode("utf-8"), object_pairs_hook=reject_duplicate_json_pairs)
    if not isinstance(document, dict) or document.get("schema_version") != SNAPSHOT_SCHEMA:
        raise ValueError(f"expected a {SNAPSHOT_SCHEMA} recording, not a generated readout")
    _object_fields(document, ("schema_version", "source_id", "revision", "rooms"), "snapshot")
    source_id = _label(document["source_id"], "source_id")
    revision = document["revision"]
    if type(revision) is not int or revision < 0:
        raise ValueError("revision must be a non-negative integer")
    raw_rooms = document["rooms"]
    if not isinstance(raw_rooms, list) or not raw_rooms:
        raise ValueError("rooms must be a non-empty array of recorded readings")
    rooms = []
    seen = set()
    for index, entry in enumerate(raw_rooms):
        field = f"rooms[{index}]"
        row = _object_fields(entry, ("room_id", "temperature_c"), field)
        room_id = _label(row["room_id"], f"{field}.room_id")
        if room_id in seen:
            raise ValueError(f"duplicate room_id: {room_id!r}")
        seen.add(room_id)
        rooms.append(
            RoomTemperatureReading(
                room_id, _temperature(row["temperature_c"], f"{field}.temperature_c")
            )
        )
    return source_id, revision, tuple(rooms)


def parse_room_temperature_snapshot(raw_bytes: bytes) -> RoomTemperatureSnapshot:
    """Admit a recorded snapshot for display, not a readout or runtime state.

    The only ingress is a UTF-8 snapshot object with explicitly named source,
    local revision and unique room readings. There is no reverse projection
    from an aggregate, or interpretation of the labels as runtime identities.
    """
    return RoomTemperatureSnapshot(raw_bytes)


def project_room_temperature_readout(snapshot: RoomTemperatureSnapshot) -> dict[str, Any]:
    """Return a detached ordinary report with separate observations and derived values.

    This projection does not mutate or replace the source snapshot. The
    arithmetic mean describes the recorded room values, not a state that can
    replace individual rooms or a volume/energy-weighted physical quantity.
    """
    return {
        "schema_version": READOUT_SCHEMA,
        "source": {
            "source_id": snapshot.source_id,
            "revision": snapshot.revision,
            "sha256": snapshot.source_sha256,
            "size_bytes": snapshot.source_size_bytes,
        },
        "observations": [
            {"room_id": row.room_id, "temperature_c": row.temperature_c} for row in snapshot.rooms
        ],
        "derived": {
            "room_count": len(snapshot.rooms),
            "mean_temperature_c": mean(row.temperature_c for row in snapshot.rooms),
        },
    }
