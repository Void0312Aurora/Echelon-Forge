# Runtime value contracts

[`authority.py`](authority.py) owns semantic Authority admission; its five existing
kind/domain/media/writer/required-field declarations live in
[`authority_specifications.py`](authority_specifications.py).
[`authority_identity.py`](authority_identity.py) retains the named Authority
encoding domain and delegates shared byte mechanics to
[`composition/identity.py`](../composition/identity.py). The declarations
generate both checked-in Authority schemas and native selector/required-field
metadata. The fifth execution-plan selector repairs an omission, not kind or
trust admission. Native semantic joins remain independently validated.

[`run_receipt.py`](run_receipt.py) and
[`run_receipt_specifications.py`](run_receipt_specifications.py) own Runtime
receipt semantics and receipt field declarations. The code-point/finite-Python
receipt-file encoding remains distinct from v2 payload hashing.
Experiment's [resolved input lock](../experiment/resolved_input_lock.py) owns
InputLock documents and supported binding-reader roles.

[`authority_qualification.py`](../../tests/support/authority_qualification.py) and
[`run_receipt_qualification.py`](../../tests/support/run_receipt_qualification.py) live under
repository test support for explicit qualification only and are not installed in
the production wheel. The independent native production Authority case does not invoke qualification adapters; neither test helpers nor
a producer claim extend the authority boundary.

Refresh or check the dependency-ordered artifact graph from the repository root:

```sh
python -S -B -m tools.maintenance.runtime_composition_artifacts generate
python -S -B -m tools.maintenance.runtime_composition_artifacts check
```

Schemas and native metadata are checked in; native builds/runtime do not invoke
Python or Node generation. The CLI performs repository I/O; pure owner modules
do not import it. See the [composition owner](../simulation/composition/) and
[maintenance instructions](../../tools/maintenance/README.md).

### Public identity projection (reviewable v1 proposal)

The passive [identity projection](runtime_identity_projection.py) implements
the proposed singular versioned JSON shape and detached digest for all eight
public identity DTO shapes. It consumes structured integer values, not native
memory. Exact closed field names and unsigned decimal text preserve uint64
precision; composition owns canonical v2 JSON and raw-byte SHA-256 mechanics.
Expected kind and independently selected digest are explicit reader inputs.

This implementation is pending approval of its artifact version/owner and
publication scope. The same proposed profile is implemented natively by the
separate non-installed adapter in `src/runtime/contracts/identity_artifacts`.
Neither implementation is an existing runtime caller cutover, cross-release ABI,
live-reference validity, or runtime admission.

#### Local artifact handoff

The repository maintenance tool
[`runtime_identity_artifacts.py`](../../tools/maintenance/runtime_identity_artifacts.py)
provides a real file-to-file producer and independent checker for this draft.
The author explicitly selects a JSON source of structured integer values and
its expected raw SHA-256. `produce` publishes `identity.json` and
`identity.sha256` using the existing serialized, staged local publisher.
`check` requires an independently chosen kind and digest and checks both
stored files; it does **not** accept the detached digest alone as an
independent expectation. The digest file is precisely the lowercase SHA-256
text followed by LF.

The source is read once and checked against the supplied pin before decoding.
The source's exact byte digest and the output artifact's exact byte digest
are distinct. The producer emits the observed handoff facts to stdout;
sizes, permissions, authenticity, native publication and live-reference
validity are not inferred.

For example, run with a locally selected JSON source and its previously
measured raw hash:

```sh
python -m tools.maintenance.runtime_identity_artifacts produce \
  --source identity-source.json --source-sha256 "$SOURCE_SHA256" \
  --kind runtime_identity_128 --out identity-artifact

python -m tools.maintenance.runtime_identity_artifacts check \
  --artifact-dir identity-artifact --kind runtime_identity_128 \
  --sha256 "$ARTIFACT_SHA256"
```

The source JSON uses exact integer tokens, not decimal strings or floating
point values; authoring clients must preserve uint64 precision. The emitted
payload represents every uint64 as decimal text. This remains a reviewable
proposal, not a release wire contract or a runtime admission interface.

#### Native passive artifact consumer

Build the focused target `ef_runtime_identity_artifact_check` to verify an
existing local artifact pair with the same independently supplied kind and
digest:

```sh
ef_runtime_identity_artifact_check identity-artifact runtime_identity_128 "$ARTIFACT_SHA256"
```

It checks the detached file and reads the exact payload through the native
adapter, then reproduces the canonical bytes and digest from the passive DTO.
The artifact adapter links the independent public DTO owner and Kernel JSON
and byte mechanics, but the DTO owner itself remains without dependencies.
The standalone maintainer checker never opens a runtime session or acquires
a live reference. The native target is not installed or linked by existing
runtime application targets. The CTest `runtime_identity_artifacts` and
`runtime_identity_artifact_handoff` selections qualify full-width values,
canonical encoding, all eight shape digests and the real Python-to-native file
handoff against the proposed profile.
