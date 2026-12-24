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

## Detached metadata artifact publication and reopening

Trusted owner assembly may publish this exact metadata to a new local file
before retiring the checkpoint. The explicitly selected metadata, not the
private captured state, is the only output. The offline consumer uses the
same independently retained pin and count rather than calculating its
expectation from the candidate file.

```python
from pathlib import Path
from python.simulation.consumer_checkpoint import publish_neutral_record_checkpoint_metadata
from echelon_forge_sdk.contracts.consumer_checkpoint_artifacts import (
    read_checkpoint_metadata_file,
)

path = Path("checkpoint-metadata.json")  # existing trusted parent, absent file
published = publish_neutral_record_checkpoint_metadata(checkpoint, path, selection=selected)

# Subsequently, even in a new SDK-only process with no native Runtime:
reopened = read_checkpoint_metadata_file(path, selection=selected)
assert reopened == published
```

The owner-side publication first uses the existing selected read path to
verify actual checkpoint currentness and digest/length. It writes only the
same existing canonical metadata bytes; no new envelope or schema is
introduced. With caller-serialized assembly and a local filesystem that
supports hard links, the publisher writes and flushes a temporary file
before linking its complete bytes to the new destination. Existing paths
(including symlinks) are never overwritten, and ordinary refusal or failure
before the link leaves no published file. I/O errors are explicit; there is
no overwrite or copy fallback. This is not an append-only journal, storage
service, signature, directory-confinement mechanism, or power-loss guarantee
(the directory entry has not been durably acknowledged). Use an existing
trusted parent directory and regular files, not a hostile path namespace.

The detached reader also accepts bytes with
`read_checkpoint_metadata_bytes(data, selection=selected)`. Both reader
entry points enforce a positive selected length of at most 16,384 bytes,
exact independent raw pin and exact length before parsing, duplicate-free
canonical v2 JSON, exact metadata schema/fields, and the existing metadata
and nested Runtime Identity validators. A noncanonical encoding or invalid
field is refused even if repinned. File reads are bounded by the selected
length plus one byte. Unsupported selections and malformed/mismatched
artifacts raise `CheckpointMetadataArtifactError`; file access errors
propagate as I/O errors. A valid detached artifact establishes only selected
content and format, not who published it. It remains readable after owner
closure without native runtime dependencies; it cannot attest a live
checkpoint, successful execution, access permission, replay or restoration.
The actual publisher, retirement, isolated SDK-only reopening, substitution,
exclusive destination and I/O failure tests extend the existing two test
modules above.

## Remaining RunReceipt and World-association dependencies

This metadata artifact must not be relabeled as a RunReceipt or used as
execution-world association. The
[Experiment InputLock and comparability ADR](../../docs/architecture/standards/resolved_experiment_input_lock_adr.md)
records one earlier native receipt-reference qualification and the retirement
of the opt-in RunRecorder/ledger shell (#356). Its historical evidence is
not a maintained production publisher. The maintained native Facade and its
[session](../experiment/runtime_session_adapter.py) /
[backend](../experiment/runtime_facade_backend.py) adapters provide selected
local operation and result facts, not the durable terminal run and
acknowledgment required by the existing
[RunReceipt validator](../runtime_contracts/run_receipt.py). A separate
[training export](../experiment/runtime_facade_training_export.py) is also
explicitly not a RunReceipt. The captured private World of a checkpoint is
not its historical source, and neither identity provides an observed mapping
from execution outcome indexes to receipt World IDs.

An owner-led production integration therefore has these dependencies, all
beyond this metadata implementation:

| Dependency | Owner and acceptance boundary |
| --- | --- |
| 1. Admission and attempt | The actual maintained execution owner binds an independent canonical InputLock and admitted composition to run/attempt/host identity and writes an acknowledged admission before effects. A rejected attempt never becomes an admitted run; a crash between admission and execution must preserve ambiguity rather than fabricate completion. |
| 2. Terminal lifecycle and output | Capture actual scheduler topology, plan/build/dependencies, effective seeds/config, native validation and operation/results with the admitted lifetime. Persist actual terminal events, journal tail, result and referenced output artifact bytes; only owner-observed durable acknowledgment permits receipt completion. Interruptions, unknown state and partial world outcomes cannot pass a completed run gate. |
| 3. Exact World association | At the same execution boundary record the actual World IDs and full host boot/incarnation/epoch association for every expected outcome index, then persist the receipt-bound topology and World scope artifacts. No ordering, cardinality, detached checkpoint ID or caller-generated substitutes. |
| 4. Reopen and join | The production owner emits the existing RunReceipt envelope using its established writer role/canonical contract; reuse `validate_run_receipt` and `join_run_receipt_path` in [ResolvedInputLock](../experiment/resolved_input_lock.py). Reopen from a fresh process and verify canonical bytes, artifact size/digest/media/retention, source run and exact complete World binding. Refuse corrupt, missing, substituted, stale or foreign evidence. Interrupted, failed or partially completed runs must remain non-comparable to completed successful samples. |

The first two dependencies require selection/design of a maintained durable
owner mechanism, not a new SDK-authority role or reactivation of the retired
candidate. Native owner integration must satisfy the existing lifecycle
semantics and use independently observed facts. Validation/qualification
fixtures are not production evidence. The detached SDK may transport and
validate the eventual owner outputs, but cannot issue them or upgrade their
assurance level.

If the exclusive hard-link publication succeeds but removing the staging link
then fails, the call can report an I/O error while the complete target already
exists. Do not retry by overwriting it; re-open the exact selected pathname
with the independently retained pin to resolve the outcome. This is not a
durable directory-acknowledged transaction.

## Explicit neutral text-state artifact and independent record import

The checkpoint owner also supports a **different, data-bearing artifact**
for its single inert neutral record. This is deliberately not the
metadata-only Consumer read route or a portable Native checkpoint. Trusted
assembly explicitly selects the actual captured checkpoint, including its
record text, and retains the exact new artifact's pin and length independently.
The artifact is named `ef.neutral_record.checkpoint_text_state.v1`. It has
exactly three fields: schema version, the existing canonical
`checkpoint_metadata` object, and the one captured `record_text` string.
No other dynamic records, Native World state, policy/model executable data,
source grants or live owners are exported.

```python
from python.simulation.neutral_record_transfer import (
    describe_world_record_checkpoint_text_state,
    import_world_record_checkpoint_text_state,
)
from python.simulation.consumer_checkpoint import publish_neutral_record_checkpoint_text_state
from echelon_forge_sdk.contracts.consumer_checkpoint_artifacts import (
    read_checkpoint_text_state_file,
)

# Trusted capture boundary: select the exact actual record content for this
# separate artifact using describe_world_record_checkpoint_text_state(checkpoint).
# retained_selection must independently bind those entire exact artifact bytes,
# not the metadata-only selection or a pin inferred from a candidate file.
published = publish_neutral_record_checkpoint_text_state(
    checkpoint, record_path, selection=retained_selection,
)
# Later, possibly after the source checkpoint/process has retired:
reading = read_checkpoint_text_state_file(record_path, selection=retained_selection)
# destination_world: independently obtained live native World and expectation
# destination_record: independently admitted current empty neutral record endpoint
expected = import_world_record_checkpoint_text_state(
    reading.state.canonical_bytes(), destination_world, destination_record,
    selection=retained_selection,
)
```

Publication rechecks currentness of the actual private captured checkpoint,
requires exact selected content and uses the same exclusive staged local-file
publisher as metadata-only artifacts. The text-state reader is SDK-only,
bounds selected positive bytes to 65,536, requires exact raw SHA-256/length
before duplicate-free canonical v2 parsing, reuses the existing checkpoint
metadata validator, and verifies the entire canonical encoding. Preserves
exact Unicode scalar text including newlines and non-normalized characters;
a text value or encoded artifact outside supported bounds is refused
explicitly. The existing live record may contain other text spellings which
this portable profile cannot encode; that is not silently normalized. Neither
metadata-only nor text-state reader accepts the other's format. Bytes or
file mismatches raise `CheckpointTextStateArtifactError`; ordinary I/O
errors propagate. Use the same trusted local path and publication limitations
above. The artifact contains caller-recorded **data** and is not encrypted
or signed; choose export/storage/access accordingly. No data-bearing value is
silently added to the original metadata-only route.

Record import is a trusted, externally serialized **owner-side** operation,
not a Consumer write grant and not `restore_world_record_checkpoint`. It
validates the entire independently selected raw artifact again, resolves the
actual current admitted neutral record member and admission using the
existing resource checks, requires the exact captured descriptor/artifact
pins and an empty destination revision, and checks the independently
selected actual Native World and expectation. Its six observed snapshot facts
(step, cursor, state/RNG digests, termination, seed) must match the captured
metadata. Mismatch is not repaired by moving or advancing the World. The
existing `record_world_text` owner publication is the only commit boundary.
Old record and World expectations are never reconstructed from the artifact:
it writes the one exact text value to the new actual attachment and returns
the owner's new record revision. The historical identities remain in the
artifact; the imported live record's `copied_from` is not a World-copy
claim.

The destination supplies its **own** admission and grant; matching resource
pins are not equality of complete Policy descriptor/grant. No source Policy
or role is loaded or inherited. The destination owner must already exist;
import does not establish authorization, source provenance or cross-release
compatibility. The six snapshot facts are not complete Native World or
continuation identity. A matching current destination has only the recorded
comparison facts, not a proven deterministic equivalent World. There is no
Native state/World rehydration, replay, generalized state transfer, or
RunReceipt here. Full World + record restoration remains local using the
actual private checkpoint owner and its stronger complete resource and
guarded native clone contract. Portable full-state closure and actual
production RunReceipt/World association retain their original dependency
and acceptance gates above.

The actual tests reopen selected text after source retirement and in a fresh
process create an independently admitted native/record destination, confirm
the new distinct World identity and unchanged current native state, and
import the captured record through the actual commit boundary. Wrong pin,
different actual capture, malformed format/metadata, stale or different
World facts, different resource, nonempty/stale destination and overwrite
refuse without recreating any World or replacing the receiver's prior text.
