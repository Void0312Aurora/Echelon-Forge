# Selected local neutral record checkpoint evidence

[Chinese](consumer_checkpoint.zh.md)

The maintained [neutral record checkpoint owner](neutral_record_transfer.py)
captures an actual branch and admitted neutral text record into a private
native clone. The new
[checkpoint evidence service](consumer_checkpoint.py) inspects one explicitly
selected, existing local checkpoint. It neither captures a checkpoint nor
restores one on behalf of a consumer. It is a narrowly qualified passive
`STATE_TRANSFER` metadata slice, not the full State Transfer family.

## Exact selection and read

Trusted owner assembly already owns the actual
`NeutralRecordCheckpoint` from `capture_world_record_checkpoint`. The owner
exposes detached metadata through `describe_world_record_checkpoint`.
Assembly selects the exact expected metadata at the trusted capture boundary
(or receives the expected facts through an independent trusted channel),
before opening the consumer service. Supply the expected raw SHA-256 and
byte count as a `PinnedByteSelection`; the service does not generate a
selection from candidate evidence, search for checkpoints, or refresh the
selection after mismatch.

```python
from echelon_forge_sdk.contracts.consumer_checkpoint import NEUTRAL_RECORD_CHECKPOINT_EVIDENCE
from python.simulation.consumer_checkpoint import NeutralRecordCheckpointConsumerService

# checkpoint: actual selected opaque owner; selected: independently pinned
# expected metadata serialization of that precise checkpoint.
route = NEUTRAL_RECORD_CHECKPOINT_EVIDENCE
service = NeutralRecordCheckpointConsumerService(
    checkpoint, selected,
    contract_ref=route.contract_ref, contract_version=route.contract_version,
)
try:
    reading = service.read()
    source_identity = reading.metadata.historical_source_world
    private_identity = reading.metadata.captured_state_world
    native_state_digest = reading.metadata.state_digest
finally:
    service.close()
```

Select the exact contract `ef.neutral_record.checkpoint_evidence` version 1,
mode `EMBEDDED`. The metadata owner checks the actual captured private branch's
original native expectation on **every** read using the existing checkpoint
currentness check. It returns actual owner facts only, without creating
another clone. The immutable
[SDK contract](../../echelon_forge_sdk/contracts/consumer_checkpoint.py)
encodes a canonical v2 JSON metadata document with schema
`ef.neutral_record.checkpoint_evidence.v1`:

- Historical source World identity and the distinct private captured-state
  World identity use the existing Runtime Identity v1 projection. Each is an
  exact detached canonical `runtime_world_ref` artifact, nested as a JSON
  object in the metadata document.
- Captured native step, event cursor, state digest, RNG digest, termination,
  and episode seed retain the existing native snapshot fact semantics; the
  three uint64 scalar fields are encoded as decimal text without precision
  loss.
- Exact admitted neutral record descriptor/artifact pins describe the
  selected resource schema, **not** the dynamic record text.
- The entire canonical document's raw SHA-256 and byte count bind the
  immutable metadata; this is neither the native state digest nor an
  established checkpoint codec, full closure identity, receipt, signature,
  serialization of the state payload or cross-release compatibility identity.

The historical source World may advance, replace its record, or retire
without changing the independently captured state. Restored Worlds (through
the separate existing owner API, not this service) can share the captured
snapshot facts but have distinct native identities. Similarly, another
checkpoint captured from the same source and facts has its own private
World identity and does not match this selection.

Wrong owner, retired checkpoint, stale private expectation, incorrect
metadata digest or incorrect byte count refuses explicitly. The local
service maps existing owner errors to `ConsumerRefusal(OWNER_REFUSED)`;
the adapter closes its own access without closing the checkpoint, original
World, or any independently restored World. Previously returned metadata
remains inert historical evidence after close/refusal. Consumers receive no
record contents, state bytes, native expectation, branch, roster, resource
owner, access grant, mutation or restore method. The private captured
identity is not a locator or an access credential.

Trusted assembly must serialize all owner and service calls. No concurrent
ownership, principal authorization, remote visibility, external archive
verification, durable state, generalized state transfer or replay, or
independent execution evidence is established. The native owner still owns
capture/restoration; the full plan/build/profile, clock, pending work,
complete applicable state/resource/Agency closure and further compatibility,
security and owner admission remain separate requirements.

Actual capture, currentness, historical isolation, wrong-checkpoint refusal,
retirement and Host read path tests are in
[test_consumer_checkpoint_evidence.py](../../tests/runtime/bindings/test_consumer_checkpoint_evidence.py).
Passive contract shape/precision/selection tests are in
[test_consumer_checkpoint_contract.py](../../tests/architecture/runtime_contracts/test_consumer_checkpoint_contract.py).
