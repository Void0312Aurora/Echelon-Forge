# ADR proposal: Consumer SDK distribution and public binary boundaries

Language: English canonical; [Chinese companion](consumer_sdk_distribution_and_interface_adr.zh.md).

Document kind: `decision`
Lifecycle: `proposed`
Canonical: `docs/decisions/consumer_sdk_distribution_and_interface_adr.md`
Owner: `architecture/runtime-contracts` and `engineering/release` (proposed joint review)

**Status: proposed, pending maintainer and owner approval.** This is a specific
packaging and compatibility decision within [Consumer SDK RFC #636](https://github.com/Void0312Aurora/Echelon-Forge/issues/636),
not a declaration of a standalone Python SDK, stable native ABI, wire protocol,
Host or release. All original capability families, owner gates and deployment
modes remain target requirements. No new distribution, mandatory dependency,
namespace, wire codec or binary API is authorized by this proposal.

**Local implementation note:** the source paths and census below describe
the exact pre-migration baseline. The later local candidate implements the
recommended namespace/product migration with
`echelon-forge-consumer-sdk==0.2.0` owning
[`echelon_forge_sdk`](../../echelon_forge_sdk/README.md), and the local
`cmo` metadata declaring that exact first-party dependency. This is a
candidate implementation for review, not an upstream ratification or public
release. The independent paired archive, install lifecycle, actual owner and
remaining product gates still apply. Historical receipt/schema bytes are not
rewritten. Sections below preserve the original alternatives and decisions.

## 1. Observed distribution boundary and concrete conflict

The current [`pyproject.toml`](../../pyproject.toml) declares `cmo`, the
scikit-build-core native build, and `wheel.packages = ["python", "gym_envs"]`.
The ordinary installed product owns the broad `python` package, including its
regular `__init__.py`, Composition mechanics, Runtime contracts and the client.
The [production wheel verifier](../../tests/architecture/build_system/wheel_archive_probe.py)
checks all installed source/resource members against the selected Git
candidate, not just a minimal list of imports. The existing
[source/installed behavior probe](../../tests/architecture/build_system/source_only_sdist_probe.py)
checks exact module origins, import closure, detached bytes and tamper refusal.
That evidence qualifies the current client's narrow offline read inside the
actual `cmo` product. Its installed package is not independently distributable
without the `cmo` build/product boundary.

The [same-path distribution ownership probe](../../tests/architecture/build_system/consumer_distribution_ownership_probe.py)
reuses the existing production wheel and source-archive verifier and Python
[dependency inventory](../../tools/architecture/dependency_inventory.py).
It examines verified installed Python source members without importing or
executing them, including implicit package initializers and syntactically
resolved deferred/type-checking imports. A local example using an exact
source/wheel pair (run at the historical pre-migration revision, not the current checkout):

```sh
python -m tests.architecture.build_system.consumer_distribution_ownership_probe \
  /path/to/cmo.whl --revision <source-commit> \
  --source-archive /path/to/cmo.tar.gz
```

The report identifies the offline closure, additional connected-client and
domain source closure, paths the incumbent already owns, and direct retained
incumbent importers. Source inclusion is not operational qualification: a
selected artifact may contain a bounded live adapter or held declarations.
Use `--require-disjoint` when a same-path split must be refused with nonzero
exit status. This is an audit of current same-path ownership, not a candidate
wheel builder or a complete future coinstallation verifier. A real new
namespace must be qualified against both actual install products. The
syntactic graph does not determine computed imports, all third-party
requirements, runtime behavior or the full source-only developer/tooling
migration; the existing independent import and installed tests remain required.

At the inspected local revision `907a50d0c27875f2d7a97b117a35f0b2ea3df0e3`,
actual Linux CPython 3.12 wheel `cmo-0.2.0-cp312-cp312-linux_x86_64.whl`
(SHA-256 `70870fc2fce25cfd0037208b9acba965eb0b1239c378c3f946a3d68e94861887`)
passed production archive verification. The probe measured:

| Actual source closure | Required files already owned by `cmo` |
| --- | --- |
| Top-level `python/__init__.py` | 1 |
| `python/composition`: initializer, `byte_facts`, `declarations`, `diagnostics`, `identity`, `values` | 6 |
| `python/runtime_contracts`: initializer, `consumer_capabilities`, `runtime_identity_projection`, `runtime_identity_artifact_files` | 4 |
| `python/consumer_sdk`: initializer and `offline` | 2 |
| Additional held declarations: `consumer_sdk.transport`, `runtime_contracts.consumer_host`, `runtime_contracts.consumer_services` | 3 |
| **Total**: 13 for actual offline, 16 including held structural contracts | **16** |

There were 56 retained incumbent modules with direct resolved imports into
that combined closure. For example, the actual Scenario compiler, platform
blueprint and presentation resource owners, resolved Experiment input lock,
Policy/resource code and selected local room consumer reuse shared contracts
or capability metadata. The report gives exact module names and edges;
these counts belong to the inspected artifact, not a perpetual numeric gate.
Its result was `same_path_split=refused`; no new wheel was built or installed.

A wheel containing just the current `python/consumer_sdk` tree fails independent
import because the owner modules are absent. A wheel including the dependency
closure would claim installation paths already owned by `cmo`, even where its
bytes are identical. Upgrade/uninstall of either product can overwrite or remove
another distribution's files. Moving only the client namespace while still
importing `python.runtime_contracts` or `python.composition` merely introduces a
`cmo` dependency, not an independent SDK. Copying/renaming the canonical sources
into two importable namespaces also creates different Python class/Enum/error
identities; exact `RuntimeIdentityArtifactSelection`/`ContentPin` checks and
future owner/SDK exchange cannot assume those identities are interchangeable.
Do not repair that problem by weakening owner validation or adding fallback
imports. No new mandatory dependency or breaking ordinary `cmo` change is
approved in the current stage, so a coinstallable standalone library split is
held under those simultaneous constraints.

## 2. Proposed owner and namespace decision, alternatives and migration

### Alternatives

| Option | Evaluation |
| --- | --- |
| Retain current `cmo` product and source-qualified client (current) | Preserves all existing paths, dependencies and production archive validation; no independent library product. Continue actual client/owner work and independently distributed native value package meanwhile. |
| New wheel with current client/contract paths or a differently named project that installs the same files | Reject. Name, equal hashes, namespace conventions or mutually exclusive environment advice do not resolve overlapping install ownership. |
| Separate package that imports `cmo` or only re-exports its client | May be an explicit optional integration convenience in the future; does not meet independent Python client/contract distribution. Do not label it independent SDK. |
| Copy shared owner implementation into a second namespace, generated vendor tree or conditional fallback | Reject. Duplicates canonical contract implementations/module identity and creates divergent admission/compatibility; violates reuse and migration closure. |
| Relocatable source bundle/application-only isolated CLI | A separately qualified offline executable may be useful to a real adopter. It is not an independently coinstalled importable SDK library or a solution to shared owner identity. Preserve explicit process isolation and source selection if separately approved. |
| Single independently owned pure Python contracts/client distribution, disjoint namespace, `cmo` explicitly depends on it | **Recommended for owner review.** Gives one import identity, one installing distribution per path and independent stdlib client. Requires a reviewed first-party dependency and coordinated source/packaging migration; cannot silently proceed under the current no-new-mandatory-dependency constraint. |

Proposed target: a distinct project name and import namespace (illustrative,
not reserved: `echelon-forge-consumer-sdk` / `echelon_forge_sdk`) containing
shared terminal Composition mechanisms, approved public Runtime contract
modules and consumer-side clients as separate subpackages. Maintain the
existing ownership of their semantics; moving a source path does not transfer
World, Agency, Content, evidence or execution authority to the SDK. The first pure distribution is a proposed sequencing
step, not an end-state narrowing of WP9. An ordinary
`cmo` install would depend on an explicitly compatible version of that pure
first-party product, not install its files again. This dependency decision is
material even if no third-party runtime dependency is added. If the maintainer
continues to prohibit it, keep the current held split; do not circumvent it.

The RFC/WP9 target remains **separate independently installable logical
products** for public contracts/codecs, client core, optional embedded
bridge/EF runtime, optional remote transport, offline reader, binding/tools
and schema/artifact bundles. Preserve those dependency boundaries even in
the proposed first pure distribution. Split later physical release products
along their actual dependency and independent-consumer boundaries: public
contract identity, schema/codecs and version ownership must be reusable
without any engine or transport; client core must not load a provider or
specific transport; offline reader must not depend on embedded or remote;
remote must not require a local runtime; optional provider bridges, bindings,
tools and bundles must have separately demonstrated installation and
compatibility. Evaluate exact transitive dependencies, consumer use cases,
resource ownership (including shared namespace initializers), supported
upgrade/version matrix and release maintainability at each split. Every
logical product still has independently demonstrated install/usage and
lifetime gates; only actual qualified slices may be advertised. No later
split may copy canonical implementations or reintroduce conflicting file
owners. The first pure wheel alone does not close WP9.

### Concrete migration sequence (requires approval)

1. **Resolve names and co-ownership.** Choose actual package/distribution
   namespace, version relation to `cmo`/standalone native distribution,
   supported Python versions and release owner. Review all links/imports,
   generated maintenance entrypoints, artifact semantics and direct or
   dynamic importers, not only this installed-source census. Approve the
   shared first-party dependency or an explicitly different product model.
2. **Move canonical sources once.** Move the terminal Composition package as
   a reviewed owner unit rather than duplicating five helpers piecemeal. Move
   only approved public detached identity/capability/client modules and
   reviewed structural contracts into the independent product; existing
   Runtime-specific Authority/RunReceipt modules are not automatically
   portable (`authority.py` and `contract_scalars.py` depend on
   `python.simulation.composition`). Preserve canonical JSON, ContentPin,
   DTO fields and all existing pinned artifact semantics; no new encoding.
   Update production, tool, test and dynamic imports and dependency policy.
3. **Close compatibility and packaging together.** Keep `python/__init__.py`
   and all remaining EF source/resource paths owned only by `cmo`. Exclude
   migrated sources from `cmo`'s install inventory; add its approved exact
   dependency/version selection, build the pure product from the same verified
   source candidate, update the existing source/production wheel and installed
   qualification gates with explicit per-product inventory. Resolve any
   documented external legacy import obligation with a bounded re-export to
   the **same** canonical object (owned only by `cmo`), preserving identity;
   track consumer, deprecation/upgrade and retirement conditions, not permanent
   aliases or duplicate implementations. Where no real external obligation
   exists, migrate callers and remove old internal names directly. Do not
   promise unchanged behavior to an already unsupported toolchain/version.
4. **Prove migration and release as a single coordinated transition.** Do
   not publish the standalone distribution before path ownership, dependency
   selection and existing product compatibility have been proven. Prior
   `cmo` and a newly named SDK could be file-disjoint but have incompatible
   class identities; qualify actual paired versions rather than infer live
   API compatibility from names. Existing detached artifact compatibility
   remains its distinct owner-supported axis. Maintain release/checklist,
   source artifacts, hashes/licenses and supported versions under the
   [release policy](../specifications/engineering/release_and_dependency_policy.md).

### Acceptance and rollback

Use the existing packaging gates, not a replacement green flag:

- Build two exact products from one verified source revision with isolated
  declared build dependencies; prove the independently installable pure wheel
  does not build or require `ef_py`, a native library, simulation/provider,
  maintenance/learning stack or `cmo`. Inspect actual metadata, RECORD and
  installed paths for both. Normalize wheel purelib/platlib/data/script
  destinations and target-platform filename case; **no two distributions own
  the same file**, including package initializers and metadata where applicable.
  Exact generated outputs, licenses, source identities and dependency versions
  must be recorded. No skipped incumbent inventory check to make the split pass.
- In clean environments install independent SDK alone and actual `cmo` with
  its declared dependency, then supported combinations in both install orders.
  Use a working directory outside source. Verify every actual loaded module
  origin belongs to the expected distribution, canonical type identity is
  shared when interoperating, and `pip check` and required version refusal
  agree. Exercise real detached artifacts from the existing owner producer,
  exact correct/incorrect kind/profile/pin and matching-pin noncanonical
  refusal, exact bytes and republication, all remaining existing owner and
  consumer tests. Source inclusion or formal held declarations are not runtime success; any
  actual connected slices must retain their applicable owner tests.
- Upgrade from the last supported incumbent, preserve real legacy public
  consumers and persisted artifacts, exercise supported previous/new API
  combinations or explicitly refuse incompatible versions. Remove `cmo` and
  demonstrate the independent product still works and owns its files. Forcibly
  removing a required SDK dependency while `cmo` remains is an unsupported
  missing-dependency environment; detect it (`pip check` and explicit import
  failure), never silently recover via a vendor copy. Reinstall the approved
  dependency and verify recovery. Verify uninstall/reinstall ordering and
  neither product corrupts unrelated packages.
- Keep original per-owner native/runtime/authoring/wheel behavior qualified.
  No whole #636/W/A/U exit from the offline packaging row. Record actual
  artifact/build/version/profile and supported OS/toolchain matrix, not a claim
  from a source-only prototype.

Rollback before publishing is retaining the original `cmo`-only ownership and
reverting the coordinated namespace/metadata/caller migration together, never
shipping intermediate duplicate owners. After a supported release, rollback
requires reinstalling a verified compatible previous product set in an actual
upgrade/downgrade test (including old artifacts); leave an independent product
installed if another consumer requires it and confirm no file collision.
Release owners record a migration/rollback window; canonical persisted bytes
must not be rewritten just to repair module installation paths.

## 3. Native API, ABI and transport: distinct ownership decisions

The actual [native value package](../../native/runtime_contracts/README.md)
installs the dependency-free `EchelonForge::runtime_contracts` C++20 static
library and public generated identity header closure only, with exact package
version matching and an independent relocated C++ consumer. It does not
export the private Facade/engine or JSON artifact adapter and does not promise
binary compatibility. [`runtime_identity.h`](../../include/echelon_forge/runtime_contracts/runtime_identity.h)
explicitly forbids native object representation as wire/storage encoding.
The regular `cmo` extension and `ef_facade_backend` are same-build product
artifacts, not installed public C ABI services. Their internal symbols, DTO
layout, nanobind signatures, pointers or C++ vtables must not become public
merely because a same-build operation exists. The existing P3-B detached
artifact canonical bytes and raw-file digest remain the maintained local
format, not a live protocol handshake or authorizing token.

A local opt-in cross-language **detached value** candidate now evaluates the
C11/FFI call convention using the same generated identity field lists and
actual C++ value predicates; it is built only in the standalone native package,
under `EF_BUILD_RUNTIME_IDENTITY_C_API=ON`. See the native package README and
its actual relocated C11/ctypes probes. This is neither a second persistent or
wire format nor a service ABI; default static and ordinary CMO installs remain
unchanged. The owner-backed service/lifetime and compatibility gates below
are not satisfied by this value candidate.

**Proposed stable native interface (held):** after an actual owner-approved
service slice, evaluate a small separately versioned C ABI and shared library
boundary with idiomatic C++/Python/other FFI wrappers. Own orchestration and
checks in the concrete EF Host/owner; consumers only own client handles and
requests. Do not add a generic raw-pointer entry point or freeze a speculative
header against held Protocol declarations. The first candidate should be an
actual selected service with a real external C consumer and reviewed admission
and lifetime, not a C shim over an inert fixture.

Required design decisions before freezing even that slice:

| Concern | Proposed boundary and acceptance prerequisite |
| --- | --- |
| ABI identity/versioning | Separate package/source/API, ABI version and symbols, artifact schema/digest, wire encoding and semantic profile. Select explicit compatible ABI and supported entry points; refuse mismatch before allocation/access; no automatic reinterpretation. Explicit version/size for extensible C structures only after layout/alignment, padding, extent and overflow review. |
| Language/memory | `extern "C"` callable surface, fixed-width C types, documented target architecture/calling convention; opaque typed handles (not ECS/private object pointers); no STL, exceptions, nanobind/Flecs layout or implicit string/allocator ownership across boundary. Specify caller-buffer capacity/length and actual result size or owner-owned immutable buffer with matching owner release. Bound lengths and sizes, units, endian and precision; no unqualified host/device zero-copy claim. |
| Lifecycle and access | Actual Host admission returns scope-specific owner-backed handles; stale/closed/revoked and wrong-kind/generation refused. Define retain/release/callback ownership, teardown order and thread confinement/concurrency. Local close is not world destruction or cancellation proof. No assumed retained leases, authority or multi-host access. |
| Error and outcome | Distinct ABI ingress/transport/refusal diagnostics and actual owner commitment/outcome/status; no C++ exception escape, truncation interpreted as zero, client timeout as rollback, or readout as new result identity. Define safe diagnostic length, lifetime and disclosure. Real cancel/status/recovery requires actual owner request admission/evidence. |
| Qualification | Independently compile a C (not only C++) consumer outside checkout from the exact installed public header/library, and supported language FFI adapters; verify symbol/export inventory and no private dependencies. Test mismatched version, null pointers, invalid lengths/sizes, insufficient capacity/overflow, stale/wrong owner handles (document caller pointer validity and ownership; arbitrary inaccessible pointer addresses cannot be safely validated), close/retirement, exact owner refusal/result. Toolchain/platform/architecture debug/release and previous/new binary matrix with measured lifetime/sanitizer/performance evidence where claimed. Do not claim stable ABI from source rebuild alone. |

**Proposed wire boundary (held):** share approved owner semantic contracts
and explicit selection/error/lifetime semantics across Embedded, Remote and
Offline; never share raw C/C++ memory or nanobind objects as a packet. Public
value/schema and codec owners maintain reviewed field declarations, versions,
canonicality/precision/unit/time and compatibility, generated native/client
projections and independent conformance; actual Host/transport owner handles
framing, authenticated admission, scope, bounded decoding/request/stream/bulk
sizes, deadlines, correlation/recovery, and authorization/disclosure. The
client cannot mint owner identities, publication cursor, result receipts or
capability grants. Detached historical integrity stays separate from transport
trust and live admission. Offline does not require transport or allow mutation.

Do not select a universal RPC schema, codec/provider library or protocol major
from the current artifactual JSON or generic method shapes. Once actual scoped
client/Host requirements exist, review candidate framing/codec/transports and
license/dependencies/limits with the owning project, verify exact behavior,
interoperability, denial/failure cases and dependency costs before adoption.
Protocol/encoding feature negotiation must refuse unsupported major/profile,
malformed/oversized values, unauthorized origins and incompatible scope,
without silently falling back to raw runtime. Test independently implemented
readers/writers, known cross-language vectors, equivalent and incompatible
releases, truncation/duplication/gap/resume/disconnect and deliberate denial,
owner effects/results and visibility, platform-specific bulk lifetime and
performance. No remote deployment, general operation recovery, security,
streaming or wire compatibility claim until actual relevant owner and
transport implementations satisfy these gates.

## Decision needed

Approve or revise the Python project/namespace and first-party dependency
migration (the no-new-mandatory-dependency constraint is a real decision),
name shared Composition/Runtime/client/release owners, establish compatibility
and rollback obligations, and authorize the exact initial native service/ABI
and wire owner review. Maintain the executable same-path ownership evidence and
existing release checks in the meantime. The independent native source-level
package and existing actual offline client can continue their bounded
qualification without granting new permissions or sacrificing any #636 scope.
