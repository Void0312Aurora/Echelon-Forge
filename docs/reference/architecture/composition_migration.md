# Composition Migration Status and TODO

Language: English canonical | [简体中文](composition_migration.zh.md)

Document kind: `reference`
Lifecycle: `maintained`
Canonical: `docs/reference/architecture/composition_migration.md`
Owner: `architecture/composition`

## Purpose and authority

This is the maintained handoff and actionable TODO for the composition migration
in [#558](https://github.com/Void0312Aurora/Echelon-Forge/issues/558), not a new
architecture decision, exception ledger, release checklist framework, or claim of
completed migration. Update the checkboxes, owning code routes and verification
boundary when a slice actually closes; Git history preserves earlier status.

The [accepted scope freeze](https://github.com/Void0312Aurora/Echelon-Forge/issues/558#issuecomment-7704666608)
and [K3 acceptance / K4 execution decision](https://github.com/Void0312Aurora/Echelon-Forge/issues/558#issuecomment-7737812420)
remain controlling. All 132 responsibility families, 260 question resolutions,
56 retained-mechanics dispositions and the supplemental persisted-reader duties
remain in scope. K0–K3 are not reopened. Keep #558 open until its actual migration
acceptance; a pushed branch or passing focused suite is not that acceptance.

**Checkpoint: K4 accepted and integrated.**
The [maintainer decision](https://github.com/Void0312Aurora/Echelon-Forge/issues/558#issuecomment-7793182113)
accepts the ordered ten-layer integration at main
`9d75aa3b313f4171ab5bfd3e0a4546ae4cc5cac0`, tree
`d82160dc38819279eac746d4689fe9bebf144e5f`.
The [final integration and CI receipt](https://github.com/Void0312Aurora/Echelon-Forge/issues/558#issuecomment-7792807761)
records exact-main smoke 9/9, coverage 1/1 and CUDA compile/link 1/1, with
the [immutable evidence](https://github.com/Void0312Aurora/Echelon-Forge/blob/28dcfda186025acb1805b51b26ae60f09fef971f/K4-MAIN-INTEGRATION.json).
The two P1 corrections are accepted; external-only specifications and unchanged
skips are not execution passes. CUDA qualification was compile/link only.

**Checkpoint: K5 implementation, scope and pre-integration qualification accepted.**
The [K5 maintainer decision](https://github.com/Void0312Aurora/Echelon-Forge/issues/558#issuecomment-7805247566)
accepts the five-PR integration at main `6fd3e06787b938a32bd2c6f9713c9c4bb846266f`,
tree `c52d6c5e3a0b4514c7d0ab47bba027d17949c7fa`. The two K5 normal consumers
and applicable adjacent generic duties are accepted within that scope; earlier
local candidate observations below are historical, not a competing status.
The original integrated revision had a distinct final-main verification
condition: [smoke](https://github.com/Void0312Aurora/Echelon-Forge/actions/runs/50047002706),
[coverage](https://github.com/Void0312Aurora/Echelon-Forge/actions/runs/50047002847)
and [CUDA compile/link](https://github.com/Void0312Aurora/Echelon-Forge/actions/runs/50047003192).
The original Windows native smoke failed its timestamp-sensitive qualification
fixture; this is not a passed check or a K6 exception.
The ordinary test-only repair in [#588](https://github.com/Void0312Aurora/Echelon-Forge/pull/588)
was subsequently integrated at main `c1bc1f116a5b3ad964ab471ac21f74ac1549cb18`,
tree `9431c54260701ba53c5b413c0a5d335a0c81412b`. Its
[final-main receipt](https://github.com/Void0312Aurora/Echelon-Forge/issues/558#issuecomment-7837242738)
records smoke 9/9, coverage 1/1 and CUDA compile/link 1/1 success. This satisfies
the K5 final-main prerequisite for bounded K6 implementation; CUDA execution,
K6 acceptance, K7 and RFC closure are not inferred from those checks.

**Checkpoint: K6 accepted and integrated; full K7 authorized.**
The [maintainer decision](https://github.com/Void0312Aurora/Echelon-Forge/issues/558#issuecomment-7866038586)
accepts the ordered #591/#592/#593/#595/#596/#597 integration at main
`d15139661defa72722f06596f8a63c8f55469472`, tree
`7c89dc8ae10ccf58c0a6f831b1f178af1c870e42`. The
[published closure packet](https://github.com/Void0312Aurora/Echelon-Forge/tree/338dfe8f3b4ed20131bbeb48c8f903ba68429a88/evidence/k6)
and exact-main [smoke](https://github.com/Void0312Aurora/Echelon-Forge/actions/runs/50478222496),
[coverage](https://github.com/Void0312Aurora/Echelon-Forge/actions/runs/50478222572)
and [CUDA compile/link](https://github.com/Void0312Aurora/Echelon-Forge/actions/runs/50478248139)
resolve the earlier independent/final-integration conditions below. These are
10/10, 1/1 and 1/1 completed jobs respectively; CUDA runtime is not qualified.
The K6 checkboxes now reflect that explicit decision, not a new self-acceptance.
All frozen families, questions, retained dispositions and supplemental populations
remain the K7 baseline. K7 cost assessment, any resulting fix's independent review
and exact resulting-main qualification, and final RFC acceptance remain distinct.
Keep #558 open.

The [bounded K6 implementation/qualification progress record](https://github.com/Void0312Aurora/Echelon-Forge/issues/558#issuecomment-7838616887)
preserves the exact original-tree extraction, unchanged frozen inputs and the
seven remaining concrete endpoint cutovers. Source coverage is not whole-family
acceptance. It records Linux native, authoring and clean installed-wheel evidence
at their actual revisions and the earlier failed attempts. Its then-open Windows
work was subsequently supplemented by the local observations below and closed
by the explicit K6 decision above, not by the progress record alone.

**Historical local K6 implementation checkpoint (2026-12-18).** The implementation at
`8c5f308878adaa74df652eb82fc3752ab565812b`, tree
`c33adde7479801cc948788fd00c3276edcdd0398`, covers all seven formerly unresolved
concrete endpoints. The frozen reconciliation remains **90 accepted-prior +
42 implemented-unqualified** families, not 132 newly accepted K6 families.
All 132 family records, 260 questions and 56 retained dispositions are unchanged;
the supplement remains one obligation and two populations, with all 31 original
file identities, 12 artifact pins and 14 checksum-envelope members intact.

One Linux-produced backend sdist, SHA-256
`65c8b69435ad2d09b811f31a4fa6a8d6992c3a2f180b9c6e6f64b76d9f8121dd`,
has now passed strict handoff on both Linux and Windows. Both hosts built fresh
production wheels from separate verified extractions and passed outside-checkout
common, native, Runtime, lifecycle and authoring consumers. All installed
source/resource bytes and the native pair were checked; the exact 33 approved
repository-only omissions remain explicit. Authoring compares the wheel and
installed bytes with the canonical extraction, never an OS-converted checkout.
Both installed facade branch/checkpoint and WorldBatch reset/step/close routes
also passed without Torch or SB3 installed. The installed content bundle and
reference database agree field-for-field, with identical native observations at
setup and after three steps through the existing typed and reference spawn paths.
No startup-hook exemption, executable mode rewrite or broader resource exclusion
was introduced.

Linux source smoke and the 55 existing frozen-owner files passed at this revision
using the explicitly identified fresh `a3ad0a599` native build with unchanged
production sources and the same Python ABI; that build is not relabelled as a
fresh `8c5f3088` build. Windows has a new exact-revision MSVC source build, with
release 9/9, aggregate 1/1 and Environment/Kernel 3/3 passing. Both hosts' source
smoke passes 968 cases with 12 explicit skips; the 55-file frozen-owner selection
passes 1,103 with four skips. The complete authoring selection passes 1,384 with
six skips on each host, at the stated Linux base/Windows current revisions.
Independently rebuilt standalone core/JSON tests pass 1/1 and 2/2 on each host;
separate-source consumers pass 5/5 and 6/6, including real negative include/link
builds. Both cross-language common selections pass all 444 cases. A separate
optional-renderer environment passes all 20 retained preview checks, including
PNG output; the original minimal-environment skip records remain intact.
Source static checks pass 143 cases and configured-boundary/startup controls pass
95. Overlapping selections are not summed as distinct coverage. Opt-in cost,
Torch/SB3 and host-specific skips retain their exact identities and reasons.
These maintained selections, rather than two K5 demonstrations alone, provide
the local verification boundary. See the
[testing guide](../../guides/engineering/testing_and_ci.md) for those maintained
commands. Raw local receipts stay outside source control; older failed runs and
the immutable qualification index retain their original revision and status.
This is implementation and local execution status, not independent approval,
hosted qualification, final-main integration, K7 cost acceptance or RFC closure.

## Prerequisite foundation (accepted and integrated)

- [x] **Shared value snapshots and metadata traversal.** One private walk behind
  the existing JSON and Tasking container policies in
  [values.py](../../../python/composition/values.py); actual Experiment, Content,
  Mechanism, Force/CSG and Tasking callers migrated. The former JSON-value module,
  duplicate Tasking traversal and incidental exports were retired. Opaque leaves,
  key coercion/collision order, tuple adaptation and owner admission remain distinct.
- [x] **Declaration/index/reference and dependency mechanics.**
  [Declarations](../../../python/composition/declarations.py),
  [references](../../../python/composition/references.py) and
  [graphs](../../../python/composition/graph.py) have independently exercised
  native/Python intersection tests. Content family registration, existing mutable
  registry key operations and Runtime authoring ordering use the shared mechanics.
  Landing a binder is not normal Experiment or Scenario consumer adoption.
- [x] **Fixed overlays and existing-only paths.**
  [Overlay](../../../python/composition/overlay.py) and
  [path](../../../python/composition/paths.py) consumers migrated, including Contract
  extends/case patches, Experiment composition, Scenario generation and platform
  paths. JSON copies and dict/deepcopy copies retain separate policies. Scenario
  prefab append/occurrence behavior is not replaced by recursive overlay merging.
- [x] **Named v2 identity and Authority declaration/native admission.**
  [Python identity](../../../python/composition/identity.py) serves real Authority
  and Experiment callers without duplicate generic encoders.
  [Authority declarations](../../../python/runtime_contracts/authority_specifications.py)
  emit both schemas and the actual native owner/field table, including the existing
  fifth execution-plan selector. The optional
  [native integer writer](../../../native/kernel/src/identity.cpp) is used in
  actual Authority byte comparison with UTF-16 key order, recursive safe integers
  and pre-DOM decoded-duplicate screening. Core/optional-JSON include negatives,
  standalone probes, mandatory independent Node CI selection and owner docs moved
  together. This is not complete Python semantic-owner relocation or Cordis retirement.

## Invariants that every remaining slice preserves

- Keep domain admission, immutable metadata, opaque owner payloads and execution
  authority separate. Do not add a generic service/event host or new domain behavior.
- Full Python v2 is Unicode-scalar/no-NFC/UTF-16 with safe-number admission;
  Experiment retains float-free validation and its own framing/errors. Native
  Authority is an integer-token subset, not a full binary64 renderer.
- InputLock and receipt-file code-point/finite-Python encoding, Force ASCII-escaped
  encoding, direct Runtime v1 ASCII/int64/nofloat and outer closed-plan sorted-UTF8
  identities remain distinct. Do not silently reseal persisted artifacts.
- A meaningful independent admission check or test oracle is not a duplicate to
  remove. Conversely, a retained domain wrapper does not justify a second generic
  walker/index/encoder. Move callers, exports, generated artifacts, packaging, CI
  and living documentation with each retirement.
- No new authority, trust, plugin, reader population or normal Force/CSG execution
  follows from structural compatibility or helper reuse. Concrete scope conflicts
  return for a scoped maintainer decision, not an implicit exception.

## Runtime cutover implementation entry points

The current Runtime implementation places semantic owners in
[`python/simulation/composition/`](../../../python/simulation/composition/) and
[`python/runtime_contracts/`](../../../python/runtime_contracts/).
Experiment's [InputLock owner](../../../python/experiment/resolved_input_lock.py)
retains the binding-reader roles, and native registration expands the same
[Engine declaration rows](../../../src/core/engine/system_contribution_registry_rows.inc)
that generate Python structural metadata.
The single [artifact graph CLI](../../../tools/maintenance/runtime_composition_artifacts.py)
provides `generate`, `check`, and explicitly addressed `produce` commands. The
[producer](../../../python/simulation/composition/producer.py) performs the
stdlib-only handoff to independent native admission. The production
Cordis package is retired; the [independent JS oracle](../../../tests/composition/authority_oracle.test.mjs)
is test-only. The [native production Authority test](../../../src/tests/test_runtime_authority_production.cpp)
and [separate qualification test](../../../src/tests/test_runtime_authority_contract.cpp)
do not grant additional admission.

### Historical K4 local qualification before formal integration

The [immutable separate review evidence record](https://github.com/Void0312Aurora/Echelon-Forge/tree/80e0be4c2141c8a4e333d9017ec1d89ae0c6e089) publishes the
132 family, 260 question and 56 retained-mechanics dispositions, supplemental
reader obligation, exact test identity/outcome inventory, reopened finding
remediation, old producer retirement and explicit later gate crosswalk. It
anchors the actual local executions and artifacts to `b6337d7` and its original
stack tree, not to the subsequent documentation-only review update.

- Local Linux: full configured native 309 build actions, 14 main and four
  distinct owner CTest passes, 543 aggregate doctest cases and three separate
  child-probe cases. Actual affected owner selections, independent native
  handoff/source comparisons, installed production wheel and extracted sdist
  source checks are in that record; overlapping counts are not additive.
- Prior hosted results: [Linux release and kernel matrix](https://github.com/Void0312Aurora/Echelon-Forge/actions/runs/49801133832)
  at `3314431`, and [Windows native and production-wheel qualification](https://github.com/Void0312Aurora/Echelon-Forge/actions/runs/49812817539)
  at `c6827d44`, succeeded and were acknowledged by the maintainer. They retain
  their original source provenance; skipped jobs are not passes, and these
  results cannot qualify a new source revision.
- [Two remaining P1 conditions](https://github.com/Void0312Aurora/Echelon-Forge/pull/571#issuecomment-7790138400)
  require active correction, not deferral. The capability-ownership correction
  `5341484` explicitly classifies `ef_runtime_candidate_py` as unsupported by
  the maintained target/export surface. All 14 original external-native nodes
  retain explicit-only specifications (not passes); 48 unchanged contract-only
  nodes plus seven new negative/selection nodes pass the focused source selection.
  The first clean wheel showed an eager numeric adapter import could mask
  genuine absence without NumPy installed; `fd6490b` defers that adapter until
  explicit execution, adds a no-site-packages regression and retains the strict
  installed probe. No new backend, alias or dependency is introduced.
- The binding correction `62ad18c` isolates true cold imports and mock tests
  and defines a main-interpreter, once-per-loaded-image initialization contract
  at the native binding owner. The pinned nanobind 1.9.2 single-phase module
  could be recreated from CPython’s cached dictionary without entering native
  registration; the multi-phase execution slot rejects forced reinitialization
  before another registration attempt. That correction alone did not remove
  the actual shutdown diagnostic. Two independent examinations found the
  retained bound-method default value’s untraversed heap-type reference.
  `494e44c` adds GC traversal of that existing value type, preserving the
  method signature, default, constructor and data members. The two actual
  local native modules each pass isolated cold/ordinary, forced-rejection
  and removal-only collectability probes (six child processes, exit 0 and
  empty stderr). The 223 original combined case identities are retained,
  with an additional negative regression. Applicable real source and wheel
  gates include removal-only collection as well as forced rejection; see the
  [fresh correction evidence](https://github.com/Void0312Aurora/Echelon-Forge/blob/k4/review-evidence/local-qualification-b6337d7/P1-CORRECTION.md)
  for exact execution results. No general leak-free claim, diagnostic
  suppression, cache restoration or new backend is made.
- Fresh exact-revision hosted qualification and review of both corrections
  were open at that checkpoint and were subsequently resolved by the accepted
  exact-main qualification above. The full extracted-sdist build/install and
  K5–K7 obligations were still open at that historical K4 checkpoint, not a
  current K5/K6 status. The accepted K5 and K6 results above supersede those
  outstanding checkpoint items; K7 and #558 remain open.

### Prior K4 local delivery evidence (historical, superseded for current scope)

The reconstructed source at `ccbc7c7` was verified locally against actual
branch baseline `4c671f1`. The following evidence records that revision's selected checks, not current
K4 closure. Independent review found unfinished shared Runtime binding/index
mechanics, re-sealed invalid order/owner inputs accepted by Python consumers,
and qualification-only compatibility code shipped in the prior production wheel.
The native admission boundary independently rejected the malformed execution plan.
The K4 completion judgment is withdrawn; the old checkpoint remains evidence.

- Real old Cordis and replacement stdlib CLI: ten files, seven retained
  artifacts byte-identical and three deliberate producer-specific changes; the
  shared graph checks 43 maintained products.
- Selected Python integration at `bf85e17`: 1,323 passed, no failures/skips;
  1,111 former passing nodes retained (including 17 explicit replacements).
  Two CTest inventory checks requiring the unbuilt aggregate `ef_test_all`
  were explicitly deselected in the final selection; they did not pass.
- Actual native selection: baseline 11/11, reconstructed 12/12;
  `ccbc7c7` corrected a static include-direction edge and independently
  rebuilt/ran Authority production, qualification and boundary (3/3).
  Full CI static selection: 139 passed with no failures/skips.
- Actual Linux CPython 3.12 production wheel at `ccbc7c7`: isolated direct
  native import, owned branch/checkpoint, installed Runtime owner products,
  evidence, receipt and original InputLock file/digest readback passed.

That historical checkpoint was superseded by the local reconciliation above.
The later K4 review and qualification gates are now accepted. Explicit
K4–K6 overlap duties remain binding at their selected endpoints; do not infer
their closure from a K4 summary.

## Implementation and consumer TODO — 16 planning units

### Runtime contracts and producer — accepted K4 implementation

- [x] **Runtime Python semantic-contract ownership**.
  Move the importable manifest/request/catalog-lock/profile/closed-plan/evidence/
  Authority owners out of
  [maintenance tools](../../../tools/maintenance/README.md) into the appropriate
  Runtime Python contract owner; keep CLI I/O in tools. Consolidate matching field,
  shape and diagnostic mechanics without merging independent semantic validators.
  Done when real imports/callers, schemas/generation, native joins, package exports
  and docs use the new owner, and superseded generic bodies are removed.
- [x] **InputLock, RunReceipt and remaining named encoding profiles.**
  Preserve the former binding reader's (now in the [InputLock owner](../../../python/experiment/resolved_input_lock.py))
  actual supported roles while separating Experiment document ownership from
  Runtime receipt ownership. Consolidate matching code-point/finite encoders and
  receipt field declarations; do not replace receipt-file serialization with v2
  payload hashing. Done requires exact old file/digest facts, joined/unjoined lock,
  artifact/completion/corruption/world-association negatives and installed readback.
- [x] **Engine-owned registration metadata.**
  Extract the component/system declaration rows from the actual
  [registrar](../../../src/core/engine/system_contribution_registry.cpp) into one
  engine-owned declaration source usable by native registration and the producer.
  Remove duplicate producer membership tables; preserve real functions, topology,
  order and domain owner mapping. Done requires actual registry observation and
  default/reference artifact equivalence, not only matching counts.
- [x] **Neutral stdlib Runtime producer and explicit CLI.**
  Depends on the contract/metadata cutovers above. Transfer descriptor resolution,
  raw pins, provenance, scalar overlays, lowering, six-input plan joins, generation
  and filesystem/native handoff to the
  [Runtime producer](../../../python/simulation/composition/producer.py).
  Preserve the first seven retained outputs byte/logically as selected; revise
  the last three producer-specific contracts explicitly with real Python source/
  interpreter provenance and `dependency_lock: null`, not invented npm facts.
  Done includes real CLI execution, malformed-pin/overlay/join/cleanup negatives.
- [x] **Complete production Cordis retirement.**
  Follows the replacement producer. Migrate root and glob-subpath SDK consumers,
  CLI, npm dependency/lock, raw-pin graph, generated headers, native handoff,
  CMake/CTest names, package rules, CI and EN/ZH docs, then remove the
  former production Cordis package and redundant
  producer. Keep useful dependency-free JS verification in the test domain only.
  Retire obsolete legacy-authority production adaptation after its real callers
  move, while retaining meaningful qualification and negative fixtures.

### Normal consumers and adjacent mechanics

- [x] **Experiment matrix normal consumer — first K5 endpoint (K5 implementation accepted).**
  Both [Air](../../../python/experiment/air_combat_matrix.py) and
  [cooperative](../../../python/experiment/cooperative_flight_matrix.py) generator
  check/write/manifest actions must resolve shared-bound owner snapshots and use
  the same declaration index, explicit binder and selected overlay. Reuse the
  [shared-bound Experiment owner plan](../../../python/experiment/definition.py)
  already introduced for the qualification InputLock builder; retire any remaining
  separate matrix binding bodies. Done requires all generated training bytes/types,
  stale/negative controls, mutation/order/config checks and normal training readback.
  The two matrices count as **one**, not two, normal endpoints.
  In the initial K5 authoring candidate, both owner modules now resolve
  the shared-bound plan for check/write, and the manifest consumes the same
  plan rather than raw references. The existing 44 focused cases retain their
  identities and outcomes, six benign binding/projection cases pass, and both
  manifests plus all 36 generated files match the accepted baseline bytes in
  isolated check/write comparisons. The existing 100 InputLock/training
  readback cases also retain their identities and outcomes using the same
  provisioned K4 native artifact (not a fresh K5 build). At that revision this was
  scoped local evidence only, not K5 consumer acceptance. The subsequent
  comparison layer moves the former generator-local
  exact JSON comparison to the common values module, with additional nested
  literal and explicit JSON owned-union controls. The actual typed vocabulary
  union retains its distinct owner equality policy, so no claim is made that
  a separate JSON union owner has been migrated.
- [x] **Scenario prefab normal consumer — second K5 endpoint (K5 implementation accepted).**
  Migrate meaningful source/entity/reference/occurrence bookkeeping in the
  [compiler](../../../python/scenario/compiler/merge.py), not just its hashes.
  Preserve lexical paths, read/validation per occurrence, append order, repeated
  instances, blank-name exemption, compiler phases and freshness. Done requires
  the real airport prefab through ScenarioCompiler to facade/setup, plus missing,
  malformed, duplicate, repeated-include and mtime/semantic-freshness cases.
  The resource-bookkeeping candidate now binds each import occurrence against
  shared declaration metadata, validates every occurrence before append, and
  uses the shared entity index for owner-formatted duplicate diagnostics.
  Source, import and existence observations occupy one owner dependency tuple;
  the former imported-file and mtime accessors are projections, and InputLock
  reads that tuple directly. The 134 existing compiler/lock cases and seven
  existing dependency-freshness controls retain their outcomes; seven new
  benign occurrence/phase/freshness cases pass. A follow-up adds six
  dependency-role invariant and existence-only readback controls, preventing
  an incomplete observation from silently bypassing the timestamp projection.
  Those initial local tests used the same provisioned K4 native artifact;
  the later K5 decision records the independently reviewed qualification.
  Final-main verification remains separate.
- [x] **Experiment adjacent structural mechanisms (accepted K6 scope).**
  Close the remaining selected branch/trace/projection/stage structure and
  type-exact comparison duties under [Experiment](../../../python/experiment/),
  including matched Git revision mechanics. Keep lineage/state transitions,
  kind-specific framing, owner error handling and meaningful independent checks.
  Done requires actual callers and trace/session/report/replay/export regressions,
  not an alias-to-alias equality test or a new execution registry. Runtime
  candidate publication and lookup now use the same private keyed mechanics
  as the reference session; the owner state map remains the only mutable branch
  storage and trace parents use shared binding. Capture/replay and preallocation
  duplicate checks remain in the existing owner. All 138 source-only
  branch/session/trace cases (including an independent duplicate preallocation
  control) pass before and after. Local native/installed consumers are now recorded
  above; their independent/final-integration conditions are closed by K6 above.
- [x] **Mechanism / Force / CSG generic index, reference and cycle mechanics (accepted K6 scope).**
  Migrate matching mechanisms in [ports](../../../python/mechanisms/ports.py) and
  [Force packages](../../../python/scenario/force_package.py). Shared selected-edge
  DFS/cycle facts must preserve root-reachable logical analysis and scoped
  occurrences; do not treat Kahn residuals as SCCs or deduplicate repeated children.
  Keep typed port legality, independent native admission, weak issuing receipts,
  seals and qualification-only boundaries. Done includes physical/native parity,
  independent negatives and exact artifacts, without production activation.
- [x] **World/content metadata and native content preflight (accepted K6 scope).**
  Finish the selected Catalog, Manifest, reference/provenance/projection,
  blueprint/capability/loadout and native hardpoint immutable-preflight mechanics
  under [content](../../../python/content/) and
  [Environment substrate](../../../python/scenario/environment_substrate/).
  Preserve each owner's first/last/equal-coalescing rules, physical constraints,
  false/zero/held values, rich attributes and seals. Two K5 demos do not close
  these separate families. Done includes complete affected suites and actual
  installed resource/database consumers. The serialized Environment ingestion
  candidate binds each manifest-evidence and exact string profile-evidence
  occurrence through common references and tracks existing/projected zone-name
  conflicts in the common index. Source-object ordering, legacy non-string
  profile equality, and first rejection remain owner policy. The payload digest
  uses the named finite ASCII identity encoder directly. Nine independent benign
  serialized controls, 40 existing Environment tests, and ten additional profile
  compatibility controls pass before and after their respective migrations.
  No new projection entitlement is introduced. The Content
  native/legacy bridge's three module-reference coalescing bodies now use one
  owner projection over the common owned union. Opaque serialized references,
  later equal typed-record selection and both owner error spellings remain.
  Five benign module-index and six existing source-only owner controls pass.
  The assembly resolver now projects slot/hardpoint metadata into the common
  immutable index, and binds actual module mapping occurrences with the common
  exact-reference and kind checks. Its owner-specific successful-occurrence
  coverage and constraint order remain; missing or wrong-kind attempts do not
  claim slots. The content identity callers share exact raw byte hashing.
  Neutral owner tests retain both the public identity and private seal. The local
  native/installed checkpoint above supplies historical execution evidence;
  retirement and final integrated qualification are closed by K6 above.
  Existing Environment resource inventory, checksum and preview readers now
  share the raw file byte facts and portable lexical path facts. Their strict
  path resolution, regular-file policy, failure mapping and size admission
  remain owner-specific. No new resource reader population or generator
  support is introduced; the frozen-reader and generator retirement endpoints
  remain separately tracked.
  Generator request catalog admission, realization and manifest/object catalog
  admission now consume actual common-bound resource occurrences with explicit
  request/manifest keys. Empty optional inventory, sorted unknown IDs, effective
  occurrence choice and generator v2 document/seed/projection identities remain
  unchanged. Evidence labels with no supplied declaration population retain
  owner-only metadata validation, not a fabricated evidence registry.
  The native content loader no longer copies raw entries or computes discarded
  warning/tally reports on normal loading; both meaningful explicit observability
  helpers remain. Default-factory preflight projects station identity and owner
  ordinals through the native common immutable index, retaining the existing
  early validation and first-error phases and all owner constraints. Fresh native
  build/regression evidence is recorded at its actual revisions above; it does
  not replace the later independent review/final-integration receipts above.
- [x] **Environment finite profile and versioned generator transition (accepted K6 scope).**
  Apply the selected finite-only encoding and explicit version transition in the
  [generator](../../../python/scenario/environment_substrate/generator.py).
  Inventory persisted populations first. Compare full-request seed, six-decimal
  geometry, manifest, provenance, projection and lock effects, even on finite
  inputs. Retain historical v1 bytes/provenance; no unchanged-version reseal or
  indefinite old producer. Done includes explicit old/new version and fixture facts.
  The local candidate explicitly emits `environment_substrate.generator_catalog.v2`
  with unchanged request shape/version 1 and uses the common finite ASCII profile.
  Old/unknown producer tokens and nested nonfinite request values fail closed;
  full normalized request/evidence remains seed material. The tracked v1 token
  had no serialized production population. A synthetic before/after comparison
  records changed seed, geometry, provenance and identity; the existing static
  projection stays byte-identical and the generated fixture's unsupported
  projection remains rejected. The lock comparison carries the synthetic document
  as test metadata, not as a new supported product path. Seven new version/byte/
  finite controls pass, with existing Environment cases retained. The installed
  checkpoint above exercises the current owner modules; independent approval
  and final integrated qualification are closed by K6 above.
- [x] **Policy v1 reader support termination (accepted K6 scope).**
  Resolve known consumers, adapter/alias exports and support documentation in the
  [registry](../../../python/tasking_contracts/common/decision_registry.py) and
  accepted [Policy decision](../../decisions/policy_observation_action_contract_adr.md)
  with its Chinese companion. Remove the obsolete reader after that cutover;
  preserve the current domain registry and runtime behavior. Unknown external
  users are not a permanent compatibility obligation. The local retirement
  candidate removes the four obsolete reader/alias exports, and maps all nine
  formerly reader-specific cases to the current identity/owner paths and
  explicit absence of the old wire format. The 101 registry/Policy contract
  cases and nine generic runtime lifecycle cases pass before and after; the
  current registry/admission/runtime implementations are not changed.
  Local full-owner and installed evidence supplements the historical focused
  result above. Independent/final integrated qualification is closed by K6 above;
  overhead assessment belongs to K7, not an unfinished reader implementation.

### Arnis retirement and bounded persisted-reader cutovers

- [x] **Arnis production toolchain retirement (accepted K6 scope).**
  The historical bootstrap/build/pins/patch/export/CLI and Python production
  importer have been retired; see [retained evidence](../../systems/environment/frozen_arnis_fixture_evidence.md).
  Preserve historical input bytes, source rights, attribution and required
  evidence. No new Arnis inputs or broader integration. Generator removal and
  the three owner-specific reader cutovers below are separate obligations;
  the K6 decision above closes their independent evidence conditions.
  Named Chicago/Eastern source evidence binds all 31 original file pins and the
  checksum envelopes to the same verified byte snapshots. General test importers
  and serialized synthetic bundle writers are retired; controlled in-memory math
  and fixed original provenance assertions remain. Digest-only checks stay
  streaming. Portable component checks reject Windows-only
  stream, device and normalized-name aliases before resolution on either OS.
  Those checks preserve source evidence, not a general production reader API.
  The separate fixed owner endpoints and distribution checks are described below
  and in the local implementation checkpoint above.
- [x] **Native Environment frozen-resource reader (accepted K6 scope).**
  Move the exact named frozen population to an Environment-owned decoded-data or
  fixed-resource entry, then retire the obsolete bundle-schema decoder. Preserve
  native interpolation, terrain, LOS, vectors/overlay, failure candidate and atomic
  state behavior. Done requires exact original bytes/hash/provenance plus actual
  native parity and independent admission/lineage/checksum negatives.
  The implementation now uses the Eastern-only literal table and
  `load_eastern_plain_terrain_fixture` / `load_eastern_plain_field_overlay`.
  Relocated resources must retain exact length/digest pins; terrain and companion
  overlay commit separately and failed candidates preserve active state.
  The general bundle/vector decoder is retired. A compiled test-only table probe,
  typed candidate negatives and source-test-only synthetic cells are present.
  Local native/table and clean production-wheel exclusion/lifecycle evidence is
  recorded above at its actual Linux/Windows revisions. Independent approval and
  exact final integration qualification are closed by K6 above.
- [x] **Ground frozen-resource reader and independent oracle (accepted K6 scope).**
  Move the exact supported fixture maps, native probe/env bounds, proxy and
  curriculum readback to the Ground-owned frozen-data entry. Preserve the original
  raster/overlay and independently authored expected values, quarantine and
  diagnostic-only restrictions. Do not replace the oracle with production-helper
  equality or imply a new maintained Ground runtime capability. The existing
  independent overlay-source provenance check uses resolved fixture-root
  confinement and a streaming raw-byte digest; it admits no new resource and
  does not itself retire the bundle decoder.
  Ground's existing owners now use one default fixture location, exact literal
  pins and owned raster snapshots; descriptor/vector decoding and memmap reopen
  are retired. The independent math and ordered 26-case population are retained.
  Missing fixed bounds raise the owning probe error, not arbitrary wide bounds.
  The linked Linux authoring receipt exercises native reset/step, acceptance
  matrix, curriculum and replay using the explicitly identified fresh native
  build. The local checkpoint above adds Windows native and installed-distribution
  evidence; final independent/integrated evidence is closed by K6 above.
- [x] **Viz frozen-scene reader (accepted K6 scope).**
  Migrate the actual Chicago normal profile to its selected fixed scene snapshot,
  removing runtime dependence on the retiring tools decoder. Done includes full
  geometry/profile/transport parity, held/source bindings and atomic replacement;
  retain display-only/no-release semantics. This does not approve a general World
  format or move source truth into presentation.
  The fixed Chicago snapshot and actual normal-profile/session callers are now
  implemented. Existing independent full-payload, detached-read and failed
  replacement controls remain in the maintained authoring selection. Their local
  results do not themselves grant acceptance. The later K6 decision closes this
  fixed-reader cutover, not approval of a general World format.

## Closure gates — K6 accepted, K7 remains open

- [x] **Full-tree retirement, packaging and persisted support closure — K6.**
  After the relevant implementation cutovers, reconcile every original family and
  supplemental population against actual callers, dynamic/serialized references,
  includes/imports, lazy exports/`__all__`, generated pins, CMake/install rules,
  workflow/test selectors and EN/ZH docs. Remove obsolete transitional bodies.
  Build and inspect actual wheel **and sdist**, consume them outside the checkout,
  verify supported resources and absence of retired modules/dependencies/SDKs.
  The temporary Patuxent GLB and its special frontend branches are retired by
  the owner's disposition; auxiliary ships use the existing procedural fallback.
  Independent DDG51 attribution remains explicit. A successful archive or wheel
  is not source-distribution closure. A narrow Linux producer now supplies one
  unchanged, verified backend sdist to both wheel workflows. Each independently
  checks its Git revision/tree and archive SHA-256, builds from a fresh
  extraction and checks every installed
  source/resource byte plus the native pair before outside-checkout runtime
  consumers. Both Linux and Windows real-artifact execution are now recorded in
  the local implementation checkpoint above; the later independent/final integrated
  qualification is closed by K6 above. No executable mode is rewritten or waived to
  accommodate a Windows checkout. A baseline inventory
  found 31 tracked documentation records absent from the source archive; two
  packaged research configurations contain an exact reference to one absent
  historical record. The maintained release policy, resource installation rules,
  documentation, and source versus installed qualification were checked; no
  explicit installed-use commitment was identified for these two files. The
  maintainer's disposition is therefore repository-only research configuration:
  the exact two paths excluded by both CMake install and `sdist.exclude` are
  retained unchanged in the source repository, including their historical
  reference; the historical record remains in the repository and outside both
  distributions. Source-level authoring and freshness checks still apply.
  Matrix registration metadata is not a promise that every generated output
  is an installed resource. No other supported resource is excluded. Of the
  31 baseline documentation omissions, 30 review-packet JSON files (including
  the named historical record above) have individually adjudicated
  repository-only historical-record status. Their original Git identities,
  historical references, and source research obligations remain; same-named
  maintained database resources retain their existing distribution scope.
  Current owner and release documentation, archive membership and source path
  evidence support this distinction; basename matches alone are not a
  dependency or redistribution determination. The separately ignored
  [preserved verification fixture](../../domains/air/README.md#preserved-test-fixture)
  is required in the repository by the maintainer's and release owner's joint
  disposition, not an installed resource or ordinary disposable archive. Its
  source provenance verification and existing source CI remain unchanged;
  a shallow checkout is not sufficient evidence of a Git-ancestry failure.
  The two research configurations, 30 historical records and one verification
  fixture form 33 exact approved omissions, verified by the archive probes
  without broad pattern-based waivers. The generic inventory still reports
  omissions; this resolves the specific missing-resource disposition only,
  not full source-distribution or integrated acceptance.
  No numerical deletion quota.
- [ ] **Integrated regression, costs and migration acceptance — K7.**
  Review the final implementation revision, both static/shared native hosts,
  fresh standalone core/JSON consumers, both normal K5 endpoints, independent
  language/profile evidence, installed consumers and full affected regressions.
  Compare equivalent outputs before timing; capture source/toolchain/flags,
  cold/warm/cache/concurrency conditions, memory, native init/fork/teardown,
  process/import, build time and binary size. Use explicit warmup and at least
  five independent warm runs with median/range. Assess the disclosed 12–14%
  initialization/fork cost increase rather than assuming acceptance. Report
  failures, skips and unexecuted checks; obtain actual migration acceptance.
  Current K7 observations are not an acceptance: exact-main standalone/installed
  and regression evidence is bound to individual frozen fields and named
  witnesses rather than aggregate green counts. A same-host pre-K3/pre-K6/d151
  matrix exposed redundant closed-plan validation before extraction. The bounded
  candidate uses one complete validation/extraction result per call, preserves
  admission diagnostics, and adds neither a cache nor an unchecked path. Its
  static/shared qualification and paired cost/resource observations remain
  separately identified from unmodified d151. Independent review and qualification
  of the exact resulting main remain mandatory before K7 acceptance; no numerical
  threshold or favorable interpretation of the historical 12–14% sample is assumed.
  The candidate's local affected-regression and direct production-wheel installed
  consumers have completed; this is neither hosted candidate CI nor an
  sdist-derived candidate wheel. Residual unfavorable pre-K3 timing/allocation
  observations remain explicit assessment items, not declared resolved by the
  reduction relative to unmodified d151.
  Matrix registration/resolve and normal-prefab costs also retain absolute-time
  deltas and observed ranges; the candidate's unchanged Python source does not
  turn separate repeats into a paired speedup claim. The frozen ledger's named
  witnesses, accepted-K6 seven-owner function inventory, historical-node
  dispositions and supplemental population fields remain separate evidence sets.
  The 345 accepted-K6 detailed fields also retain individual original references
  and candidate pass/skip/reuse bindings, separate from the 1,074 original ledger
  fields. A selected but skipped witness is not a candidate pass; in particular,
  the GCC-specific standalone-header witness on Windows retains its explicit
  missing-compiler skip and separately identified exact-main Linux evidence.
  The separately recorded candidate
  [Linux standalone/language/Authority supplement](https://github.com/Void0312Aurora/Echelon-Forge/issues/558#issuecomment-7885563976)
  and [Linux full-host/installed supplement](https://github.com/Void0312Aurora/Echelon-Forge/issues/558#issuecomment-7887064959)
  add candidate pass witnesses without rewriting that Windows skip. The full-host
  selection supplies 85/88 original named requirements; together with the distinct
  standalone supplement, Linux witness coverage is 88/88. That requirement set
  is separate from the accepted-K6 seven-owner inventory of 88 functions. These
  local observations and the direct candidate wheel are not resulting-main,
  canonical-sdist-derived wheel or hosted qualification.
  The selected five-pair fresh/incremental build and size campaign, separate
  terrain-point body and narrow public/profile/quarantine/Viz/scenario supplements
  have completed locally. The pre-K6-to-candidate build comparison spans K6 and
  the fix; unfavorable build/size observations remain explicit, not waived by
  completed commands or overlapping sample ranges. This is still not resulting-main
  or candidate canonical-source-distribution qualification.

## Execution order and per-unit done rule

The accepted K4 implementation includes **Runtime Python semantic-contract
ownership**, the named InputLock/RunReceipt profiles and engine metadata, neutral
producer cutover and Cordis production removal. K5 integrated Experiment first
and Scenario second as separate normal-consumer units over the common layer;
its repaired-main prerequisite is recorded above, not pending implementation.
The World/Environment/reader units retain their own owner dependencies; they are
not automatically postponed until every producer task finishes. K6 closed through
the explicit decision above. K7 qualifies the completed implementation and its
costs; a plan or aggregate green count does not replace implementation evidence.

For each checkbox, review the real consumer and retired body together, keep every
applicable persisted contract or approved version transition explicit, and run the
complete affected owner selection plus independent negatives. Compare complete
before/after test node identities/outcomes and artifact bytes, not only pass counts.
Update this document and its companion only with observed completion. These are
execution criteria from the existing scope, not new architecture approval gates.

## Historical fourth-slice verification and open baseline debt

The following are **recorded local results for the fourth-slice source**, not new
CI results for the pushed documentation commit or proof of full K4 completion.
Prior disposable builds/environments were cleaned after their evidence was retained.
Rebuild the required artifacts for future native execution; use the
[maintained testing guide](../../guides/engineering/testing_and_ci.md).

| Recorded surface | Observed result / limitation |
| --- | --- |
| Windows/MSVC and WSL/GCC separate source probes plus mandatory builtin-only Node | 418 composition tests passed on each platform, no skips in those explicit selections. |
| Independent binary64 oracle | 24,293 distinct bits: 12,763 admitted exact bytes, 11,525 finite unsafe-integral rejections, five nonfinite rejections, zero mismatch. Finite evidence, not all-binary64 proof. |
| Five Authority kinds plus actual default/reference plan schemas | 69 passed; schema shape remains weaker than owner semantic/digest validation. |
| Native Authority and standalone Kernel | Authority 25 cases / 713 assertions on Windows and GCC; GCC core 50 cases and JSON/identity 18 cases. Native encoding remains the integer subset. |
| Actual artifacts and profiles | 57 retained/generated byte facts identical; archived-source public Authority and Experiment encoding comparisons each covered 1,526 inputs with zero observed difference. |
| Wider owner selection | Before: 2,340 nodes, 2,291 passed / 25 skipped / 14 failed / 10 errors. After: 2,531 nodes, 2,481 passed / 26 skipped / 14 failed / 10 errors. All 2,340 original node identities/outcomes retained; no introduced failure. |
| Missing prerequisites in that wider run | Six coverage failures and ten missing native fault-probe errors passed separate focused reruns after actual prerequisites were supplied: 16 passed before and 16 after. The original complete XML remains red; these are not rewritten full-suite totals. |
| Remaining baseline failures | Eight unchanged nodes: two air launch-acceptance expectations, one approach/phase expectation and five old `air_adapter.ef_py` mock assumptions. Track separately from migration completion; no production workaround or weakened test was added. |
| Build/governance | 153 passed, seven explicitly opt-in pinned-fmt-source qualifications skipped; include-direction gate 19 passed and dependency-policy findings empty. |
| Packaging | Actual facade-only Windows wheel built and installed; outside-checkout isolated contract and native-facade consumption passed. This does not satisfy the still-open full-sdist obligation. |

The native UTF-8-order helper testcase was deliberately replaced by the approved
UTF-16 integer-profile expectation; this is not described as every old native
expectation remaining unchanged. Original lexical BOM/fraction/exponent/negative-
zero screening keeps its first-error precedence; structural-preflight diagnostic
detail can differ while the owning error category is retained.

Local raw logs, machine paths, recovery scripts and archive copies are not source
deliverables. Keep exact execution evidence and its provenance with the existing
issue/PR review process when it is submitted, separate from this living TODO.
