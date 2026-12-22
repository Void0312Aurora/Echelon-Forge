# Ordinary room-temperature recordings and readouts

Use the read-only maintenance report to inspect explicitly recorded room
temperatures from a JSON file. The recording maintenance tool can save and
recover these original static bytes. Neither is a runtime adapter,
reference-physics mechanism admission, or a World state-transfer API.

## Recorded snapshot

For example, save the following as `room-recording.json`:

```json
{
  "schema_version": "room_temperature_snapshot.v1",
  "source_id": "example-building",
  "revision": 3,
  "rooms": [
    {"room_id": "north-room", "temperature_c": 12},
    {"room_id": "south-room", "temperature_c": 28}
  ]
}
```

The source label, non-negative integer revision, room labels and Celsius
values are all declared by the recording. Room labels are unique in this
snapshot; spelling and order are preserved. All fields are required. Duplicate
JSON keys, duplicate or blank room labels, blank source labels, empty room
lists, unsupported versions, unknown fields and nonfinite or nonnumeric
temperatures are refused. Values must be finite binary64 numbers after
conversion; integer values must remain exactly representable. The report does
not certify physical plausibility or sensor trust.

Run from the repository root:

```sh
python -S -B -m tools.maintenance.room_temperature_report room-recording.json \
  --expect-source example-building --expect-revision 3
```

The two optional expectations compare directly with the recorded local labels,
not an external registry. Errors return nonzero with a diagnostic and no report.
Successful inspection writes JSON only to standard output. It does not change
the selected file or search for another source.

## Saving and recovering an original recording

For a recording that must remain available after its original file is removed,
retain an independently selected SHA-256 of the exact input bytes (for example,
calculate it before selecting the source for publication). In the following
commands, `$RECORDING_SHA256` is that expected lowercase digest, not a value
subsequently discovered from the saved archive.

```sh
python -S -B -m tools.maintenance.room_temperature_recording save \
  room-recording.json --sha256 "$RECORDING_SHA256" --out saved-recording
python -S -B -m tools.maintenance.room_temperature_report saved-recording \
  --archive --expect-sha256 "$RECORDING_SHA256" \
  --expect-source example-building --expect-revision 3
```

The archive has two fixed files: `recording.json` contains the exact original
recording bytes, and `recording.sha256` contains their lowercase digest followed
by one newline. Saving first verifies the independently expected raw digest
and the ordinary snapshot schema. The report's archive mode requires the
independent digest and verifies both files; it interprets only the already
checked original bytes, not a copied or regenerated report. A raw file may
also be inspected using `room_temperature_report <file> --expect-sha256 <digest>`.

The original file need not exist to recover or copy a verified archive:

```sh
python -S -B -m tools.maintenance.room_temperature_recording restore \
  saved-recording --sha256 "$RECORDING_SHA256" --out recovered.json
python -S -B -m tools.maintenance.room_temperature_recording copy \
  saved-recording --sha256 "$RECORDING_SHA256" --out independent-copy
python -S -B -m tools.maintenance.room_temperature_recording compare \
  saved-recording independent-copy \
  --left-sha256 "$RECORDING_SHA256" --right-sha256 "$RECORDING_SHA256"
```

Recovery writes a new ordinary source JSON file. Copy writes a new independent
archive with the same original bytes and digest; neither changes the recording
identity, labels, revision or room values, or creates a new World. Comparison
requires independent expected digests for both selected archives and reports
exact byte equality, equality of source label and revision, and equality of the
ordered numeric room observations as separate facts. Equal labels, equal
observations or equal derived mean are not a claim of equal original bytes.

All writing operations require a new destination; there is no overwrite or
implicit update, and recovery/copy cannot target a location inside the selected
archive. A generated readout is not an eligible source even when its raw bytes
have a matching digest. Invalid/missing files, wrong pins and unsupported
recordings fail before publication. The single local staged publication helper
publishes the exact files and reports synchronous I/O failure and any incomplete
rollback. Use explicitly selected ordinary local paths, without concurrent
writers or changes during these operations. This is not an atomic open,
crash-consistent multi-file transaction, concurrent-writer guarantee, or
authentication of labels/sensor origin. Destination existence checks are
defined in that serialized maintenance scope.

## Readout

`room_temperature_readout.v1` carries:

- `source`: the recorded label and revision, plus SHA-256 and byte count of the
  exact input. The byte facts describe the source file, not a canonicalized
  report or an authenticated origin. Matching source labels and revisions
  alone do not imply matching recorded data.
- `observations`: detached individual room values in the recorded order and
  Celsius units.
- `derived`: the room count and arithmetic mean in Celsius. The mean describes
  the recorded room values only, not an energy- or volume-weighted physical
  quantity or an authoritative replacement for individual rooms.

Two distinct source snapshots may have equal derived means. A readout is not a
snapshot input and cannot be converted back implicitly. Refreshing a report
requires reading the newly selected recording; retained observations do not
update implicitly. Labels, revisions and byte facts do not authorize runtime
access, certify freshness, or supply a World reset, restore, or fork.

For other static reporting consumers, the maintained Python entry points are
`parse_room_temperature_snapshot(raw_bytes)`, which returns a detached frozen
snapshot, and `project_room_temperature_readout(snapshot)`, which returns a
fresh readout object. They use shared exact byte-fact and decoded-field checks
without introducing new identity, execution, or scheduling facilities.
