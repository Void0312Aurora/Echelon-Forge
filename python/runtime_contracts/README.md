# Runtime value contracts

[Consumer capability inventory and exact selection](consumer_capabilities.md) records the
complete target envelope and explicitly held owner prerequisites. It is not a live
Host advertisement.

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

### Public identity projection (P3-B maintained detached v1 contract)

The supported P3-B scope is the repository-local **detached maintenance
artifact**, not a release wire format or a live identity publisher. The single
versioned canonical JSON projection has eight supported kinds:
`runtime_identity_128`, `runtime_host_identity`, `runtime_incarnation_ref`,
`runtime_world_ref`, `runtime_entity_ref`, `runtime_episode_ref`,
`runtime_request_ref` and `runtime_result_ref`. The envelope has exactly
`schema_version`, `kind` and `value`; nested fields are the closed v1 DTO
shape, not native object memory. Every uint64 is unsigned canonical decimal
text (including a passive zero), preserving full-width precision. Canonical
v2 JSON yields compact ASCII bytes with no trailing newline.

The ownership and dependency boundaries are:

- The independent `ef_runtime_contracts` DTO owner and its existing
  declarative schema own the same-build value shape. The Runtime contract
  owners of this detached mapping are [runtime_identity_projection.py](runtime_identity_projection.py)
  and the corresponding repository-internal native
  [identity_artifacts adapter](../../src/runtime/contracts/README.md#passive-identity-artifact-adapter-p3-b).
  Both implement the one frozen v1 mapping; the field list visitor and
  schema parity checks guard against a second or silently widened format.
- Composition canonical v2 JSON, `ContentPin`, raw-byte SHA-256 and the
  corresponding Kernel JSON and byte primitives own the shared mechanisms;
  neither decides Runtime identity semantics.
- The bounded, stdlib-only local file reader
  [runtime_identity_artifact_files.py](runtime_identity_artifact_files.py)
  owns exact pair-file reading, delegating byte and value verification to
  the projection owner. It neither discovers a trusted pin nor publishes
  files.
- The existing repository maintenance CLI
  [runtime_identity_artifacts.py](../../tools/maintenance/runtime_identity_artifacts.py)
  owns authoring and publication/republication through the existing staged
  publisher and uses the shared reader for independent verification. The native
  `ef_runtime_identity_artifact_check` owns standalone native authoring and
  the independent native read/check and exact-byte handoff, not file-pair
  publication. The native adapter and checker remain non-installed;
  the maintenance route does not establish an installed SDK/API contract.

The actual native facade owners publish and check supported identities under
[P4](../../src/runtime/facade/README.md#native-public-owner-identity-p4).
Those are separate live-owner value/validity paths; they do not use this
detached artifact route. Reading, hashing or projecting a value does not
admit it to any runtime owner. This contract does not require those owners
to export such artifacts.

#### Local artifact handoff

The repository maintenance tool
[`runtime_identity_artifacts.py`](../../tools/maintenance/runtime_identity_artifacts.py)
provides the maintained file-to-file producer and independent checker.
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
payload represents every uint64 as decimal text. The authoring source bytes
are not a second identity encoding or a runtime admission interface.

#### Independent Python passive artifact consumer

The maintained [read-only consumer example](../../examples/consumer/read_runtime_identity_artifact.py)
uses the [offline client](../consumer_sdk/README.md), owner negotiation and shared bounded pair reader, without importing
maintenance tools or engine modules. From the repository root, with an
independently selected expected artifact digest:

```sh
python -S -B -m examples.consumer.read_runtime_identity_artifact \
  --artifact-dir identity-artifact --kind runtime_identity_128 \
  --schema-version ef.runtime-identity-projection.v1 \
  --digest-profile raw-file-sha256.v1 --sha256 "$ARTIFACT_SHA256" > verified.json
```

All selection flags are required; no expectation or version is inferred from
the artifact pair. The example checks format compatibility before file I/O,
returns only exact verified bytes on stdout, and refuses unsupported,
changed or missing data. Capture stdout as bytes (not a text-encoding
redirect on Windows). The owner reader returns the immutable detached
snapshot; the file pair does not establish authenticity or freshness.
This is a caller-selected local regular-file reader, not an arbitrary-path
service; it promises neither symlink confinement nor a concurrent-writer
or crash-consistent filesystem snapshot.

The architecture test runs the external example in an isolated interpreter
using only relocated sources (`python/__init__.py`,
`python/composition/*.py`, `python/consumer_sdk/`, and the package init,
capability catalog, projection and pair reader under `python/runtime_contracts/`),
outside the checkout. An actual maintenance
producer supplies the pair, and the existing publisher independently verifies
and consumes the external example's exact-byte output. This qualifies a
source-based offline reader for the existing P3-B profile only, not an
installed wheel, a live Runtime API, archive replay or a new distribution
contract. The separate exact source/archive and installed-production-wheel
probes also exercise this client from the verified artifact and check its
stdlib-only module origins. These probes do not qualify a standalone Python
SDK distribution.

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
canonical encoding, all eight shape digests, both authoring directions and
selected exact-byte republication through the maintained profile.

#### Native authoring and independent publication

The same maintenance checker target also provides `project-source`. It reads
a pinned bare JSON value graph (the same value shape with uint64 integer
tokens as in the Python authoring tool), returns exact canonical artifact
bytes on stdout, and uses the existing uint64 DTO shape visitor and Kernel
typed integer reader. Source input is bounded to 4096 bytes and 16 levels in
the standalone native path; these are maintenance ingress limits, not a
change to the artifact profile or a promise of identical acceptance of arbitrary
source spellings/whitespace across authoring ingress. No artifact envelope,
decimal-string input or UTF-8 BOM is accepted as source. Projection does not
grant validity.

For a POSIX shell (on Windows capture process stdout as bytes, not with a
text-encoding redirect):

```sh
ef_runtime_identity_artifact_check project-source identity-source.json \
  runtime_identity_128 "$SOURCE_SHA256" > native-identity.json

python -m tools.maintenance.runtime_identity_artifacts produce \
  --source identity-source.json --source-sha256 "$SOURCE_SHA256" \
  --kind runtime_identity_128 --projected-payload native-identity.json \
  --out identity-artifact
```

The existing publisher independently checks the pinned source, selected kind
and exact canonical projection, then stages the supplied immutable projected
bytes with the detached digest. A mismatch does not replace an existing pair.
The source or candidate projection cannot alias the output files. The normal
`check` command and native file checker consume the published pair unchanged.
This qualifies both directions for the local maintenance profile, not a
native runtime publisher, external trust, cross-release ABI or an admission
decision.

#### Selected immutable detached handoff

For local maintenance the selected format is `ef.runtime-identity-projection.v1`
with `raw-file-sha256.v1`: SHA-256 of the complete canonical artifact bytes,
not a hash of native memory, structured source JSON or decoded values. All
eight identity shapes use the same format. The explicit selection comprises
kind, artifact schema version and `ContentPin` (digest profile and digest).
Unknown versions/profiles, wrong kinds or pins, malformed/duplicate/unknown
fields, invalid uint64 text and noncanonical encodings are refused, without
profile fallback, extra-field preservation or automatic conversion. The
existing two-file pair is unchanged; the reader's independent selection is
not taken from either file. Both reader implementations accept at most 4096
artifact bytes (all eight valid v1 shapes fit this bound).

For a detached Python consumer, `runtime_identity_read_contract()` describes
this owner's supported kind set, schema version, digest profile and byte limit
as an immutable `RuntimeIdentityReadContract` value.
Before opening any files a consumer can preflight its explicit selection with
`negotiate_runtime_identity_read_contract(kind=..., schema_version=...,
digest_profile=...)`, rejecting unknown kinds or formats through the existing
owner checks.
This is compatibility discovery for the maintained reader, not a general
capability registry. Successful negotiation does not establish a trusted pin;
the consumer must independently select that pin and verify the actual bytes
through the existing selected-artifact reader. It grants no live authority.

An actual native reader can transfer the exact verified body to the existing
staged maintenance publisher without source authoring or value reserialization:

```sh
ef_runtime_identity_artifact_check read-pair identity-artifact runtime_identity_128 \
  ef.runtime-identity-projection.v1 raw-file-sha256.v1 "$ARTIFACT_SHA256" > verified.json

python -m tools.maintenance.runtime_identity_artifacts republish \
  --artifact-dir identity-artifact --kind runtime_identity_128 \
  --schema-version ef.runtime-identity-projection.v1 \
  --digest-profile raw-file-sha256.v1 --sha256 "$ARTIFACT_SHA256" \
  --verified-payload verified.json --out copied-artifact
```

The independent Python publisher verifies the selected pair, and if an
independent (native or Python) reader output is supplied compares it byte for
byte before publishing that exact body with the detached pin. Input paths
cannot alias the output files.
An incompatible selection, changed/missing pair, mismatched external body or
noncanonical artifact is refused before replacing the destination pair.
The shared `read_identity_artifact_files` returns the selection, immutable body
and deeply frozen detached value (or a mutable copy on request).
`publish_identity_artifact_bytes` verifies caller-supplied selected pin and
body independently before using the maintained staged publisher. It neither
reopens a previously checked source path nor treats a caller's holder as
admission. The maintainer publication path requires serialized writers and
retains the staged publisher's synchronous I/O rollback semantics; it does
not promise crash-consistent or concurrent/distributed publication.

#### Compatibility and limits of support

Within this maintained scope, the existing v1 canonical bytes, digest spelling,
pair filenames, default reader and producer behavior and legacy positional
native checker/`project-source` forms remain compatible. Python
`produce`, `check` and `republish` accept explicit schema/profile options;
their omitted flags select the same v1/raw profile. The frozen v1 encoding cannot be redefined in place; changes to this closed
mapping, version or digest profile require an explicit new compatibility
decision and producer/reader qualification. Readers select the version
explicitly or via the unchanged v1 default; they never infer it from an
untrusted file or silently reinterpret another version as v1.

This is deliberately a local maintenance compatibility commitment, not a
cross-release wire/storage or durable distribution protocol, raw-memory ABI,
installed SDK contract, authentication/authorization or provenance guarantee.
Neither a content pin, immutable verified snapshot nor repeated verification
supplies generation freshness, a lease, publication by a live host, or runtime
authority. Live-owner production of detached artifacts or adoption beyond
this maintained route requires its own explicit owner and compatibility
decision; it is not a prerequisite imposed on the existing P4 live contract.

### Proposed Consumer domain service boundaries

[Consumer domain service boundaries](consumer_services.md) separates the held
World, Agency, Resource, Publication, Experiment and other service concerns
from any actual qualified narrow owner interface. The declarations are not
callable broad APIs or Host grants.
