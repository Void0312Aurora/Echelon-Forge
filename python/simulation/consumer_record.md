# Selected local neutral record consumer

[Chinese](consumer_record.zh.md)

The [NeutralTextRecordConsumerService](consumer_record.py) is an independent
trusted, caller-serialized **embedded read-only** consumer of an actual
resource-admitted local neutral text record. It delegates to the existing
[neutral record owner](neutral_record_transfer.py) and its admitted
resource/member, fixed record revision and actual World/state attachment
checks. This is a selected neutral record projection, not an ordinary-room
physical observation, a general Information/Policy or UAA service, a
checkpoint reader, or a transfer API. The record contains inert caller-recorded
text, not physical or observed World truth.

## Exact selection and use

At the trusted owner assembly edge:

- Independently select the existing `NativeRecordWorldSelection` (actual
  supported native facade/branch, public World value and opaque current state
  expectation).
- Independently select the existing `NeutralRecordEndpoint` (actual roster
  and current member, exact descriptor/artifact pins and exact record
  expectation).
- Select contract ref `echelon_forge.neutral_text_record`, version `1`, family
  `INFORMATION_VIEWS`, mode `EMBEDDED`. The selector refers solely to this
  concrete v1 local record shape. The existing resource body remains exactly
  `echelon_forge.neutral_text_record.v1\n`; the service introduces no resource
  encoding, cross-release API guarantee or transport profile.

```python
from python.simulation.consumer_record import NeutralTextRecordConsumerService

# world and endpoint were selected from actual admitted owners at the
# trusted owner assembly edge.
service = NeutralTextRecordConsumerService(
    world, endpoint,
    contract_ref="echelon_forge.neutral_text_record",
    contract_version="1",
)
try:
    reading = service.read()
    text = reading.text
    source_world = reading.world_ref
finally:
    service.close()
```

An independent consumer may receive this service through the selected
synchronous read-only protocol instead of receiving a native facade,
record owner or roster. The read returns the frozen, point-in-time
`NeutralTextRecordReading`: exact inert text, detached read-only
World identifier, source World identifier if previously copied, and the
independently selected descriptor/artifact pins. It returns no native
snapshot expectation, model, member, callback, branch handle or resource
bytes. The result does not admit receipt, state transfer, visibility or
subsequent owner access and is not a portable artifact serialization.

The supported API does not acquire or advance a World, issue a record,
load a resource, reset/replace a member, capture or restore a checkpoint,
or make a decision. Every `read()` uses the existing owner
`read_world_record` and exact owner checks. It refuses missing record
value (not represented by an empty string), wrong resource/member/world
selection, stale record or stale World state/attachment and retired
member/resource. An actual recorded empty string is a supported value.
The service never refreshes a stale expectation or resolves a newer record
by name. Owner assembly must independently select a fresh record and World
before constructing a new service. A previously returned inert reading is
unchanged when later owner state changes and is not a claim of currentness.

`close()` releases only the local selected service references and is
idempotent; it neither closes the World, resets/retires the record nor
destroys independent consumers. Closed access refuses reads. The caller must
externally serialize all operations on the actual World, roster, record
owner and service, including other consumers and lifecycle changes. Local
`ConsumerRefusal` maps the existing explicit owner refusal; it is not an
authoritative execution outcome or a remotely safe diagnostic. No claim of
multi-client concurrency, sandboxing, authentication, permission,
remote access or durable history is made.

The qualification in
[test_consumer_record_service.py](../../tests/runtime/bindings/test_consumer_record_service.py)
uses actual existing admitted resource/member and native World/branch
fixtures, not a fabricated current expectation. The room-read service and
this inert record service are distinct selected owner paths. General
Information, resource access and state transfer remain separately held
unless actually qualified by their owners.

A separate [owner commit-journal service](../../echelon_forge_sdk/contracts/consumer_record_journal.md)
reads one explicitly selected record-owner generation, including its
coherent record snapshot and actual retained commits. It deliberately
does not claim the exact current Native World/attachment read of this
fixed service. Their admission and currentness scopes are distinct.
