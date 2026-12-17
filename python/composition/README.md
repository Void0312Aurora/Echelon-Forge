# Shared composition mechanics

This dependency-terminal package uses only the standard library. Domain owners
choose their admitted inputs and identity profiles; sharing a snapshot does not
make a value an admitted artifact, execution request, or lifecycle resource.

## Value snapshots

[`values.py`](values.py) has two closed container profiles over one private walk:

| Entry | Mapping keys | Sequences | Sets and other leaves |
| --- | --- | --- | --- |
| `freeze_json_mapping` | Validate nonempty strings before snapshot | Lists/tuples become tuples | Reject sets, unsupported leaves and nonfinite floats |
| `freeze_json_value` / `thaw_json_value` | Preserve keys, without admission | Freeze lists/tuples; thaw both to lists | Preserve unchecked leaves |
| `freeze_metadata` | Apply `str(key)` in insertion order; later collisions replace the value without moving the first key | Lists/tuples become tuples | Sets/frozensets become frozensets; opaque leaves stay the same objects |
| `thaw_metadata` | Apply `str(key)` | Tuples become lists; raw lists stay unchanged | Frozensets become `repr`-sorted lists; other leaves stay unchanged |

JSON admission preserves finite floats, arbitrary Python integers, scalar types,
string spelling and insertion order. It performs no NFC, numeric narrowing,
sorting or canonical encoding. The unchecked JSON value entry retains its prior
unchecked behavior; callers that need admission use `ensure_json_value` or the
validated mapping entry. Existing recursion behavior is unchanged: these are
not cycle-aware, alias-preserving graph copiers.

Both profiles snapshot ordinary mappings/sequences into detached containers.
This is not deep immutability for arbitrary metadata leaves, a generic payload
freezer, a configurable registry, or a native-extension dependency. Experiment,
Content, Mechanism, Force/CSG and Tasking consumers import the named entries
directly instead of keeping historical forwarding modules or incidental exports.

`inspect_field_keys` reports only exact missing/unexpected key facts for an
already selected object shape. Owners choose admission, required/optional
fields, diagnostic order and error text; it neither validates values nor
coerces names.

`strict_json_equal` compares admitted JSON mapping/list structure and exact
scalar types without encoding, admission or number coercion. Matrix literal
overrides use it directly. Explicit owned unions may supply it for owner-held
JSON payloads through the existing equality callback (including nested
type-conflict controls); typed vocabulary owners continue supplying their own
typed equivalence. This is not the JavaScript-number comparison contract.

## Ordered overlays and existing paths

[`overlay.py`](overlay.py) has one private merge walk and two fixed entries:

- `merge_json_mapping` merges mappings in base-key order, appending new patch
  keys in patch order; lists/null/scalars replace wholesale. Its unchecked JSON
  copying adapts tuples to lists and keeps opaque leaves identical. Experiment's
  meaningful `compose_config` adapter retains root Mapping checks; trailing-key
  presentation stays with Experiment.
- `merge_contract_spec` recurses only for dict/dict values. Initial base values
  and replacements each get their own `deepcopy` call/memo. An overlapping key is
  considered against the already copied value, including custom `__deepcopy__`
  results. This deliberately preserves subclass hooks, alias separation and
  deepcopy-compatible cyclic replacement leaves; it is not a JSON freezer.

Contract extends/scenario/case patches import that entry directly; depth-four
extends admission, filesystem selection, cycle detection and error text remain
with the Contract runner. Scenario prefab append/clone and Runtime's scalar-only
overlay are distinct owner operations, not extra switches on this merge walk.

[`paths.py`](paths.py) shares existing-only lookup/replacement after owner grammar
adaptation. Its dict/list profile serves Scenario setup generation; its Mapping
profile serves PlatformBlueprint's mapping-only legacy paths. Neither entry
creates containers, parses a path language or clones values. Replacement checks
the final slot before writing without reading it. Owners translate only mechanical
`ExistingPathError` misses; exceptions from container access remain observable.
Scenario's create-container helper and PlatformBlueprint's frozen-value/digest
comparison remain owner operations. These extractions do not count as the K5
normal prefab-resource selection/binding migration.

## Canonical identity profiles

[`identity.py`](identity.py) owns the shared v2 Unicode-scalar/UTF-16 encoding
walk and Authority domain/media/raw-byte framing. `canonical_v2_bytes` validates
and detaches full v2 input; `encode_float_free_v2_bytes` emits the values already
admitted by Experiment's meaningful validator. Experiment retains tuple arrays,
all-float rejection, its own error text and digest prefix. The full profile
retains finite binary64 spelling and safe-integer admission; numeric subclass
formatting hooks retain their existing Python behavior rather than being claimed
as ECMAScript conformance. Neither entry performs NFC or gains Runtime's depth cap.

Resolved InputLock and receipt-file transport remain code-point/finite-Python-JSON;
Force's ASCII-escaped profile and direct Runtime v1 ASCII/int64 profile also remain
distinct. Existing artifact bytes are not re-encoded under v2 by this extraction.
The finite ASCII profile preserves existing Scenario/Environment escaping and
rejects nonfinite values. The Environment generator selects that same fixed
spelling as `environment-json-ascii-finite.v2` through its explicit
`environment_substrate.generator_catalog.v2` producer version; it does not
reinterpret v1 request tokens. The historical ASCII Python-JSON profile retains its
previous number spelling and admission. Content's existing finite code-point
profile alone adapts Mapping and sorted set containers. `byte_facts.py` provides
exact raw SHA-256 and optional byte-size comparison without resolving paths,
repairing newlines, inferring profile membership or granting authority.
The raw file fact operation hashes and counts the same bounded byte stream,
leaving path confinement, owner diagnostic mapping and pin admission to the
actual resource readers.
The independent builtin-only Node oracle reconstructs exact binary64 bits and uses
`JSON.stringify`; it imports no production JavaScript. Set
`EF_REQUIRE_NODE_IDENTITY_ORACLE=1` to require that test dependency rather than
skip its three oracle gates when Node is absent.

## Declarations and exact references

[`declarations.py`](declarations.py) stores immutable structural metadata and a
nonnegative owner payload ordinal. The owner keeps JSON snapshots, callables or
runtime DTOs separately. A key is `(namespace, local_id, exact_version)`; `None`
is exactly unversioned, not a wildcard, and kind/owner/content pin are not key
components. Equal duplicate registrations fail without replacing the first one.
Python names retain their owner-admitted spelling, including Python-only source
strings outside native's nonempty scalar UTF-8/no-NUL intersection.

`DeclarationIndex.snapshot()` returns a read-only ordered view independent of
later builder registration. This Python snapshot does not close the builder;
native `freeze()` additionally closes native registration. There is no public
replacement/unregister/discovery API or automatic payload freezer.

[`references.py`](references.py) offers completed-index `bind_references` and
the separate immediate `register_bound(index, declaration, references)` helper.
Immediate binding checks duplicates first and only sees already registered
targets, then appends on success. Batch issues remain in reference-source order,
followed by required-slot order; any issue suppresses all usable bindings.
Targets may repeat in distinct slots. Missing names, wrong kind, exact-version
misses, absent content identity and mismatched profile/digest are distinct facts.

The content family registry uses the index with owner callable ordinals. Existing
backend, Policy and execution-mode registries instead share only the small private
checked-key operations over their existing live dictionaries. Lazy loading,
reserved names, owner filtering, factory dispatch and direct per-step calls stay
with those owners. Mechanism graph qualification uses a structural node/port
index, consumer slot bindings, explicit composite boundary references and
owner-selected native stage references. Schema and freshness vocabularies use
common strict snapshot uniqueness in distinct semantic namespaces. The explicit
`union_owned_declarations` operation groups internally unique source declarations
by key, preserving source/ordinal provenance; a group coalesces only after exact
kind, owner, pin and synchronous owner-payload equivalence checks. The owner
keeps and compares its own payloads and selects the historically equivalent
entry from each group. No payload, callback or persisted shadow catalog is
retained by the common mechanism, and ordinary strict registration still
rejects duplicates. These are qualification-only authoring paths, not either of the
normal Experiment/Scenario adoption endpoints. Policy's historical reader is
a separate support cutover.

## Dependency ordering

[`graph.py`](graph.py) implements prerequisite-first Kahn ordering with unsigned
UTF-8 ready-node ties. Equal edges deduplicate; duplicate nodes and unknown
endpoints are explicit issues. An invalid report's prefix is analysis only, never
a complete executable order. Its residual includes cycles and downstream blocked
nodes: it is neither an SCC decomposition nor a minimal cycle witness.

Runtime's manifest validator maps these facts to its existing domain diagnostics
after owner endpoint checks; valid manifest identities and order stay unchanged.
Mechanism's instantaneous-edge validator uses the selected-edge
`cycle_witnesses` operation after endpoint binding; each repeated active node
produces a complete path witness in owner traversal order. The related
`rooted_cycle_witnesses` operation examines every root-reachable occurrence
path but stops at a repeated active node. Force's expansion, instances and
scoped diagnostics remain domain-owned. Neither witness entry is an
execution order or an SCC decomposition; independent source-audit SCC
reporting remains its own operation.

## Independent language conformance

The source-consumer project under [`tests/composition/native`](../../tests/composition/native)
links the standalone native Kernel without JSON or engine dependencies. Build it
explicitly and set `EF_COMPOSITION_CONFORMANCE_PROBE` to its probe executable when
running the native-conformance pytest file. Without that explicit artifact the
native differential is skipped, not reported as a successful language comparison.
Python-only strings and native-only ingress rejections are tested separately from
the structural metadata/reference/graph intersection.

The optional `EF_COMPOSITION_JSON_PATH_PROBE=ON` build adds a separate consumer of
the actual read-only native `JsonCursor::member/element` APIs; set
`EF_COMPOSITION_JSON_PATH_PROBE` to that executable to run its pytest gate.
Without the option the core probe still builds with JSON off. Native conformance
is limited to representable existing lookup paths, with native diagnostics and
Python owner errors checked independently. Native mutable paths, Python deepcopy
hooks/aliases/cycles, Mapping snapshots and overlay merging are not implied by
this read-only intersection test.
