"""Inspect an ordinary recorded room-temperature snapshot without a runtime."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from python.mechanisms.room_temperature_readout import (
    parse_room_temperature_snapshot,
    project_room_temperature_readout,
)
from tools.maintenance.room_temperature_recording import (
    load_pinned_room_recording,
    load_saved_room_recording,
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path, help="recording JSON, or archive with --archive")
    parser.add_argument(
        "--archive", action="store_true", help="read a saved original recording pair"
    )
    parser.add_argument(
        "--expect-sha256", help="independently selected raw digest (required for archive)"
    )
    parser.add_argument("--expect-source", help="require an exact recorded source label")
    parser.add_argument("--expect-revision", type=int, help="require an exact recorded revision")
    args = parser.parse_args(argv)
    if args.archive and args.expect_sha256 is None:
        parser.error("--archive requires --expect-sha256")
    try:
        if args.archive:
            snapshot = load_saved_room_recording(args.snapshot, expected_sha256=args.expect_sha256)
        elif args.expect_sha256 is not None:
            snapshot = load_pinned_room_recording(args.snapshot, expected_sha256=args.expect_sha256)
        else:
            snapshot = parse_room_temperature_snapshot(args.snapshot.read_bytes())
        if args.expect_source is not None and snapshot.source_id != args.expect_source:
            raise ValueError("recorded source_id does not match --expect-source")
        if args.expect_revision is not None and snapshot.revision != args.expect_revision:
            raise ValueError("recorded revision does not match --expect-revision")
        report = project_room_temperature_readout(snapshot)
    except (OSError, ValueError) as exc:
        print(f"room temperature report: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(report, indent=2, allow_nan=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
