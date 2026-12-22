# Ordinary room-temperature recordings and readouts

Use the read-only maintenance report to inspect explicitly recorded room
temperatures from a JSON file. It is ordinary static data inspection, not a
runtime adapter, reference-physics mechanism admission, or a state-transfer API.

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
