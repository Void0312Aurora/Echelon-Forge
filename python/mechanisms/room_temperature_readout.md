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

## Native owner readout (ordinary room only)

The static recording/readout contract above is unchanged. The independently
admitted ordinary room reference definition also has a narrow **live read**
on `RuntimeFacade` for the Flecs CPU owner:

- `read_room_temperature(WorldEntityRef, unit="kelvin")` captures an immutable
  `RoomTemperatureReadout` from the selected batch/world and the kernel's
  actually published `ThermalState`, under that kernel's existing serialized
  operation lock. The ordinary reference graph must have been admitted by its
  existing owner. The input `WorldEntityRef` is the existing owner-local
  lookup value, not an epoch-bearing authority: a bare stale or foreign ref
  cannot prove that it selects the original source. Only an owner-issued
  readout supports the currentness query below. No other backend/profile,
  graph (including a composite heated room), missing/destroyed entity or
  invalid published state can supply this readout. Reads and currentness
  queries through a failed-closed batch are refused.
- The copied `ref`, `binding_id`, `graph_identity_digest`,
  `parameter_overrides_sha256`, `identity_digest`, `publication_index`,
  `source_temperature_kelvin` and `source_publication_interval_seconds`
  describe the original source. The interval is absent for the initializer;
  for a published step it is the actual last committed publication interval,
  not the current or next configured time step.
- `unit` is exactly `kelvin` or `celsius`; `value` is the corresponding
  projection. `reproject(unit)` preserves all the copied source facts and
  derives from the original Kelvin number, not an already converted/rounded
  scalar. Unsupported units, aggregates and reverse conversion from a derived
  scalar are not admitted state representations. Reading or reprojecting does
  not change the room, commit a state, update a cache in the owner or advance
  a clock.
- The maintained state shard is `ThermalState` (the owner's Kelvin value and
  committed publication metadata). `ThermalWorkspace` is stage scratch and
  cannot supply the readout, including a pending candidate. The readout is
  detached **derived** data: retaining it is not retaining persistent World
  state. Its copied source/value remain meaningful as history, including
  after the owner is gone.
- `room_temperature_readout_is_current(readout)` checks the selected live
  owner, owner epoch, entity reference, actual binding and actual committed
  source facts. Both supported unit projections of the same current source
  pass. A subsequent publication, entity replacement/destroy, different
  owner or reset (even when it recreates byte-identical state), or removed
  world invalidates currentness. This is a point-in-time owner query; serialize
  calls with all owner operations, as required by the existing facade. It is
  not a reader lease, notification/authorization mechanism, portable
  identity or durable state-transfer format.

The live representation is intentionally not a
`room_temperature_snapshot.v1` recording: those labels and revisions are
recording-local, not native owner identity. Neither the detached readout nor
the static report is accepted to restore, replace, fork, or admit native
reference state. No reference native snapshot/restore/fork support is added.
The display is on-demand, separately from the fixed-step publication cadence.


## Live Policy record consumer

The maintained `python.simulation.room_temperature_observation` adapter is
separate from the static recording tools. It selects a current owner-issued
public room identity on the actual native facade and supplies one
`ROOM_TEMPERATURE_OBSERVATION` with a required Kelvin scalar. The owner must
explicitly pass its existing AgentBinding with `world_truth` visibility and
the inert zero-dimensional `ROOM_TEMPERATURE_RECORD_OUTPUT` compatibility.
The actual ordinary-room readout is the input to the existing admitted
Policy binding; neither naked values nor detached recordings can substitute.
The source metadata and actual currentness are checked as described in the
[Policy ADR](../../docs/decisions/policy_observation_action_contract_adr.md#selected-live-ordinary-room-observation-w2-to-policy).
This neither introduces additional visibility nor enables transfer/restore
of the reference-physics World.

## Selected local World read consumer

The trusted, caller-serialized [Consumer read service](../simulation/consumer_room.md)
reuses the same selected observation owner and exact-source projection. Its
single selected World-truth read does not perform Policy visibility admission,
create a host session or expose a mutable World. Ordinary Policy consumers
continue using the independently admitted Policy path above.
