# Static checkpoint resource handoff

`policy_checkpoint_resource.py` owns the canonical `PolicyCheckpoint` metadata
and its static resource handoff. The Policy contract continues to expose the
same checkpoint types and schema version from `policy.py`; owner admission
and model loading remain there. The static resource module operates on
ordinary opaque bytes and does not interpret or execute their contents.

The caller supplies three independently selected inputs: the candidate
descriptor's exact raw SHA-256 pin, the expected `PolicyCheckpoint` metadata
from its own selected source, and the candidate opaque byte value. The
expected metadata's artifact digest is the expected resource pin; an exact
metadata comparison refuses all differing declarations, including key/owner,
interface references and versions. There is no version negotiation.

`verify_checkpoint_resource` verifies the selected descriptor's raw-byte pin,
rejects duplicate JSON keys and invalid metadata through the existing owner,
compares the complete typed metadata with the independent expectation, and
reuses `PolicyCheckpoint.verified_artifact_bytes`. The returned immutable
`VerifiedCheckpointResource` exposes the checked descriptor and descriptor
pin, their original exact immutable descriptor bytes, the detached verified
resource bytes, and Composition `Declaration`.
The local static declaration's namespace is `policy.checkpoint`, its local ID
is the existing opaque `checkpoint_ref`, its exact version is the existing
`policy_version`, and its kind is `static.checkpoint_resource`. The owner
reference and body `ContentPin` (`raw-file-sha256.v1`) are the verified
descriptor's declared values. These are static handoff facts, not a runtime
identity, a registry registration or owner approval.

## Actual local maintenance reader

The default read-only command takes explicit local paths and separately supplied
expected raw hashes for the candidate descriptor and the expected metadata
file. Both files are decoded using the same existing closed descriptor shape;
they may have different raw spellings but must describe identical typed
values. The expected metadata must come from the caller's independently
chosen record, not from treating the candidate's claims as an expectation.
Its declared body digest supplies the expected resource content pin.

For an ordinary inert record, from the repository root:

```sh
python -S -B -m tools.maintenance.policy_checkpoint_resource \
    --descriptor record-metadata.json --descriptor-sha256 "$DESCRIPTOR_SHA256" \
    --expected-metadata independently-selected-metadata.json \
    --expected-metadata-sha256 "$EXPECTED_METADATA_SHA256" \
    --artifact ordinary-record.bin
```

The default command reads each explicitly selected input once, emits only static
identity and size facts upon success, and otherwise returns nonzero with an
error on stderr. It does not select paths from metadata, write the files, or
emit/interpret the payload. The Python return value supports consumers that
need to retain the verified immutable bytes rather than read a path again.

Add `--verified-out new-independent-directory` to copy the verified pair using
the existing staged local publication helper. The output must be a new
directory, disjoint from the selected inputs; no existing destination is
replaced. It contains `descriptor.json` with the original candidate descriptor's
exact bytes (not reserialized metadata) and `resource.bin` with the verified
opaque body. A successful copy reports `published_verified_static_bytes`;
failed verification never creates the output. The default check creates no
files. These are ordinary maintenance copies, not promoted/registered resources.

These checks establish content/metadata agreement under the caller's supplied
expectations. They do not independently authenticate an expected pin or
publisher, guarantee artifact meaning or source/path confinement, register a
resource, return an admission receipt, grant replacement/authorization, or
establish any live-reference validity. Actual owner compatibility/admission
and supported lifecycle remain separate. Use selected ordinary local files in
a stable worktree with serialized publication; this is neither a hostile-directory
resolver nor a transactional multi-file snapshot or crash-consistent publication
guarantee. No runtime or loader entry has been changed.
