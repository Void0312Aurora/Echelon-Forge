"""Actual read-only ordinary room recording contract and maintenance CLI."""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from dataclasses import FrozenInstanceError
from pathlib import Path

import pytest

from python.mechanisms.room_temperature_readout import (
    RoomTemperatureSnapshot,
    parse_room_temperature_snapshot,
    project_room_temperature_readout,
)

ROOT = Path(__file__).resolve().parents[3]


def _document():
    return {
        "schema_version": "room_temperature_snapshot.v1",
        "source_id": "example-building",
        "revision": 3,
        "rooms": [
            {"room_id": "north-room", "temperature_c": 12},
            {"room_id": "south-room", "temperature_c": 28},
        ],
    }


def _bytes(document):
    return json.dumps(document).encode("utf-8")


def test_readout_preserves_explicit_source_correspondence_and_exact_byte_facts():
    raw = _bytes(_document())
    snapshot = parse_room_temperature_snapshot(raw)
    assert RoomTemperatureSnapshot(raw) == snapshot
    report = project_room_temperature_readout(snapshot)
    assert report == {
        "schema_version": "room_temperature_readout.v1",
        "source": {
            "source_id": "example-building",
            "revision": 3,
            "sha256": hashlib.sha256(raw).hexdigest(),
            "size_bytes": len(raw),
        },
        "observations": [
            {"room_id": "north-room", "temperature_c": 12.0},
            {"room_id": "south-room", "temperature_c": 28.0},
        ],
        "derived": {"room_count": 2, "mean_temperature_c": 20.0},
    }
    # A detached report is not a mutable view of the source observations.
    report["observations"][0]["temperature_c"] = 100
    report["source"]["revision"] = 10
    report["derived"]["mean_temperature_c"] = 64
    rebuilt = project_room_temperature_readout(snapshot)
    assert rebuilt["source"]["revision"] == 3
    assert rebuilt["observations"][0]["temperature_c"] == 12.0
    assert rebuilt["derived"]["mean_temperature_c"] == 20.0
    with pytest.raises(FrozenInstanceError):
        snapshot.rooms[0].temperature_c = 100


def test_same_label_same_revision_does_not_replace_exact_source_byte_facts():
    document = _document()
    raw = _bytes(document)
    reserialized = json.dumps(document, indent=2).encode("utf-8")
    a = parse_room_temperature_snapshot(raw)
    b = parse_room_temperature_snapshot(reserialized)
    assert a.source_id == b.source_id and a.revision == b.revision
    assert a.rooms == b.rooms
    assert a.source_sha256 != b.source_sha256
    # A distinct recording can have an identical mean; never merge the rooms.
    document["revision"] = 4
    document["rooms"][0]["temperature_c"] = 16
    document["rooms"][1]["temperature_c"] = 24
    next_snapshot = parse_room_temperature_snapshot(_bytes(document))
    older = project_room_temperature_readout(a)
    newer = project_room_temperature_readout(next_snapshot)
    assert older["derived"] == newer["derived"]
    assert older["observations"] != newer["observations"]
    assert older["source"]["revision"] == 3 and newer["source"]["revision"] == 4


def test_generated_readout_cannot_be_used_as_authoritative_snapshot_input():
    snapshot = parse_room_temperature_snapshot(_bytes(_document()))
    report = project_room_temperature_readout(snapshot)
    with pytest.raises(ValueError, match="recording, not a generated readout"):
        parse_room_temperature_snapshot(_bytes(report))


@pytest.mark.parametrize("revision", [True, -1, 1.5, "3", None])
def test_invalid_recorded_revision_is_rejected(revision):
    document = _document()
    document["revision"] = revision
    with pytest.raises(ValueError, match="revision"):
        parse_room_temperature_snapshot(_bytes(document))


@pytest.mark.parametrize("temperature", [True, "12", None, float("nan"), float("inf"), 10**400])
def test_invalid_temperature_is_rejected_without_substitution(temperature):
    document = _document()
    document["rooms"][0]["temperature_c"] = temperature
    with pytest.raises(ValueError, match="finite Celsius"):
        parse_room_temperature_snapshot(_bytes(document))


def test_integer_temperature_cannot_be_silently_rounded_during_projection():
    document = _document()
    document["rooms"][0]["temperature_c"] = 2**53 + 1
    with pytest.raises(ValueError, match="not exactly representable"):
        parse_room_temperature_snapshot(_bytes(document))


def test_snapshot_cannot_accept_caller_supplied_byte_facts():
    with pytest.raises(TypeError):
        RoomTemperatureSnapshot(
            _bytes(_document()), source_sha256="not-derived-from-the-recording"
        )


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"source_id": ""}, "source_id"),
        ({"source_id": "\ud800"}, "valid Unicode"),
        ({"rooms": []}, "non-empty array"),
        ({"rooms": [{"room_id": "", "temperature_c": 20}]}, "room_id"),
        ({"rooms": [{"room_id": "north-room"}]}, "missing"),
        ({"rooms": [{"room_id": "r", "temperature_c": 20, "mean_c": 20}]}, "unexpected"),
        (
            {
                "rooms": [
                    {"room_id": "r", "temperature_c": 20},
                    {"room_id": "r", "temperature_c": 21},
                ]
            },
            "duplicate room_id",
        ),
        ({"schema_version": "room_temperature_snapshot.v2"}, "recording"),
        ({"mean_temperature_c": 20}, "unexpected"),
    ],
)
def test_invalid_snapshot_structure_and_room_correspondence_are_rejected(change, message):
    document = _document()
    document.update(change)
    with pytest.raises(ValueError, match=message):
        parse_room_temperature_snapshot(_bytes(document))


def test_duplicate_raw_json_members_are_not_silently_selected():
    raw = _bytes(_document()).replace(
        b'"revision": 3', b'"revision": 3, "revision": 4', 1
    )
    with pytest.raises(ValueError, match="duplicate decoded object key"):
        parse_room_temperature_snapshot(raw)


def _cli(path: Path, *args: str):
    return subprocess.run(
        [
            sys.executable, "-S", "-B", "-m", "tools.maintenance.room_temperature_report",
            str(path), *args,
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )


def test_maintained_report_cli_consumes_exact_recording_and_leaves_it_unchanged(tmp_path):
    path = tmp_path / "room-recording.json"
    raw = _bytes(_document())
    path.write_bytes(raw)
    result = _cli(path, "--expect-source", "example-building", "--expect-revision", "3")
    assert result.returncode == 0 and not result.stderr
    report = json.loads(result.stdout)
    assert report["source"]["sha256"] == hashlib.sha256(raw).hexdigest()
    assert report["derived"] == {"room_count": 2, "mean_temperature_c": 20.0}
    assert path.read_bytes() == raw
    assert list(tmp_path.iterdir()) == [path]


@pytest.mark.parametrize(
    ("args", "message"),
    [
        (("--expect-source", "wrong-building"), "source_id"),
        (("--expect-revision", "4"), "revision"),
    ],
)
def test_report_cli_refuses_wrong_declared_source_or_revision(tmp_path, args, message):
    path = tmp_path / "room-recording.json"
    raw = _bytes(_document())
    path.write_bytes(raw)
    result = _cli(path, *args)
    assert result.returncode != 0
    assert not result.stdout and message in result.stderr
    assert path.read_bytes() == raw


def test_report_cli_refuses_malformed_recording_without_output(tmp_path):
    path = tmp_path / "invalid.json"
    path.write_bytes(b"{")
    result = _cli(path)
    assert result.returncode != 0 and not result.stdout
    assert "room temperature report:" in result.stderr
    assert path.read_bytes() == b"{"
