"""Save, recover, copy and compare explicitly pinned ordinary room recordings.

This maintenance owner keeps the original recorded bytes, not an evolving
state store or a reverse conversion from a display. Paths are explicitly
selected local files; operation requires serialized use without concurrent
writers, as with the existing staged publication helper.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from echelon_forge_sdk.composition.byte_facts import read_raw_file_snapshot
from python.mechanisms.room_temperature_readout import (
    RoomTemperatureSnapshot,
    parse_room_temperature_snapshot,
)
from tools.maintenance.artifact_publication import publish_products

RECORDING_NAME = "recording.json"
DIGEST_NAME = "recording.sha256"


def _digest_line(digest: str) -> bytes:
    if (
        not isinstance(digest, str)
        or len(digest) != 64
        or any(char not in "0123456789abcdef" for char in digest)
    ):
        raise ValueError("expected a lowercase SHA-256 digest")
    return (digest + "\n").encode("ascii")


def _require_new_destination(path: Path) -> None:
    try:
        path.lstat()
    except FileNotFoundError:
        return
    raise ValueError("recording destination must not already exist")


def _require_separate_destination(archive: Path, destination: Path) -> None:
    _require_new_destination(destination)
    try:
        inside = destination.resolve().is_relative_to(archive.resolve(strict=True))
    except RuntimeError as exc:
        raise ValueError("cannot resolve selected recording paths") from exc
    if inside:
        raise ValueError("destination must be outside the selected recording archive")


def _read_pinned(
    path: Path, expected_sha256: str
) -> tuple[bytes, RoomTemperatureSnapshot]:
    _digest_line(expected_sha256)
    if not path.is_file():
        raise ValueError("recording input must be a regular file")
    original = read_raw_file_snapshot(path)
    if original.sha256 != expected_sha256:
        raise ValueError("recording bytes do not match the independently expected digest")
    # Interpret precisely the already checked bytes, not a re-opened source.
    return original.data, parse_room_temperature_snapshot(original.data)


def load_pinned_room_recording(path: Path, *, expected_sha256: str) -> RoomTemperatureSnapshot:
    """Load an explicitly pinned original file for a read-only consumer."""
    return _read_pinned(path, expected_sha256)[1]


def _read_archive(
    archive: Path, expected_sha256: str
) -> tuple[bytes, RoomTemperatureSnapshot]:
    expected_line = _digest_line(expected_sha256)
    sidecar = archive / DIGEST_NAME
    if not sidecar.is_file() or sidecar.stat().st_size != len(expected_line):
        raise ValueError("missing or invalid recording digest sidecar")
    if sidecar.read_bytes() != expected_line:
        raise ValueError("recording sidecar does not match the independent expected digest")
    return _read_pinned(archive / RECORDING_NAME, expected_sha256)


def load_saved_room_recording(archive: Path, *, expected_sha256: str) -> RoomTemperatureSnapshot:
    """Verify the exact saved pair and return the detached original observation."""
    return _read_archive(archive, expected_sha256)[1]


def _publish_archive(out: Path, raw: bytes, snapshot: RoomTemperatureSnapshot) -> None:
    publish_products(
        out,
        {RECORDING_NAME: raw, DIGEST_NAME: _digest_line(snapshot.source_sha256)},
    )


def save_room_recording(
    source: Path, out: Path, *, expected_sha256: str
) -> RoomTemperatureSnapshot:
    """Save the verified original recording unmodified to a new directory."""
    _require_new_destination(out)
    raw, snapshot = _read_pinned(source, expected_sha256)
    _publish_archive(out, raw, snapshot)
    return snapshot


def restore_room_recording(
    archive: Path, out: Path, *, expected_sha256: str
) -> RoomTemperatureSnapshot:
    """Recover the verified original bytes to a new independent file."""
    _require_separate_destination(archive, out)
    raw, snapshot = _read_archive(archive, expected_sha256)
    publish_products(out.parent, {out.name: raw})
    return snapshot


def copy_room_recording(
    archive: Path, out: Path, *, expected_sha256: str
) -> RoomTemperatureSnapshot:
    """Copy a verified pair to an independent new directory, not a new identity."""
    _require_separate_destination(archive, out)
    raw, snapshot = _read_archive(archive, expected_sha256)
    _publish_archive(out, raw, snapshot)
    return snapshot


def _source_facts(snapshot: RoomTemperatureSnapshot) -> dict[str, str | int]:
    return {
        "source_id": snapshot.source_id,
        "revision": snapshot.revision,
        "sha256": snapshot.source_sha256,
        "size_bytes": snapshot.source_size_bytes,
    }


def compare_room_recordings(
    left: Path, right: Path, *, left_sha256: str, right_sha256: str
) -> dict:
    """Compare verified recordings without deriving identity from the display."""
    left_raw, left_snapshot = _read_archive(left, left_sha256)
    right_raw, right_snapshot = _read_archive(right, right_sha256)
    return {
        "left": _source_facts(left_snapshot),
        "right": _source_facts(right_snapshot),
        "same_exact_bytes": left_raw == right_raw,
        "same_source_label_and_revision": (
            left_snapshot.source_id == right_snapshot.source_id
            and left_snapshot.revision == right_snapshot.revision
        ),
        "same_ordered_observations": left_snapshot.rooms == right_snapshot.rooms,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    save = commands.add_parser("save", help="save a pinned original file to a new archive")
    save.add_argument("source", type=Path)
    restore = commands.add_parser("restore", help="restore a verified archive to a new file")
    restore.add_argument("source", type=Path, help="archive directory")
    copy = commands.add_parser("copy", help="copy a verified archive to a new archive")
    copy.add_argument("source", type=Path, help="archive directory")
    for command in (save, restore, copy):
        command.add_argument("--out", type=Path, required=True)
        command.add_argument("--sha256", required=True, help="independently selected raw digest")
    compare = commands.add_parser("compare", help="compare two independently pinned archives")
    compare.add_argument("left", type=Path)
    compare.add_argument("right", type=Path)
    compare.add_argument("--left-sha256", required=True)
    compare.add_argument("--right-sha256", required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == "compare":
            result = compare_room_recordings(
                args.left, args.right, left_sha256=args.left_sha256, right_sha256=args.right_sha256
            )
        else:
            operation = {
                "save": save_room_recording,
                "restore": restore_room_recording,
                "copy": copy_room_recording,
            }[args.command]
            snapshot = operation(args.source, args.out, expected_sha256=args.sha256)
            result = {"status": args.command, "source": _source_facts(snapshot)}
    except (OSError, ValueError) as exc:
        print(f"room recording {args.command}: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2, allow_nan=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
