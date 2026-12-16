# Independent frozen-ledger scope review — bd902eda

**Exact candidate:** `bd902eda031e636ea96e94110395bb3a8815a45a`,
tree `65100645a60c1d9d008bc7457c1ba67e1e755032`. Clean tracked tree at the
beginning and end of the read-only candidate scan. Original accepted archive
SHA-256 `ccac0717ba12d431724f02f288623ea29fd05d6f0495d4191f6d44d1dae95623`.
No source changes, remote operation, issue close, scope amendment, or independent
behavior/build/package approval by this scope reviewer.

## Decision: OPEN / not accepted

The independent scan confirms substantial actual K4 source migration, not merely
TODO marks. It also tracks exact open P1 findings from the independent Runtime and
foundation reviews, a missing shared graph input mapping clarified by the maintainer, and concrete
remaining verification obligations. Fixes on another revision are not fixes on
this exact candidate; the resultant final tree needs renewed read-only review and
actual current verification. **Do not declare local K4 complete.**

## Complete inventory and classification

Re-read original frozen archive directly, independently checked all eight input
hashes, exact 132 row IDs and all selected frozen fields, 260 question
resolutions and evidence gates, 56 retained comparison records, supplemental
obligation and population data. Unique pointers and row ownership match the
original, not a new scope selection. Every question record carries its exact
frozen resolution and evidence gate plus candidate row-specific actual
source observation/remaining or later proof; every retained comparison carries
its **full** frozen generic mechanism decision and candidate reconciliation.
None is automatically marked independently completed.

The machine-readable `final_candidate_scope_review-bd902eda.json` contains
all 132 original families, exact obligations (targets, consumer changes,
compatibility, displaced implementation, retirement, closure surfaces and
acceptance evidence), all 260 question records and all 56 retained decisions,
specific row observations and next steps, source anchors/hash or tracked tree
presence, owner reports and independent-addendum findings; also the separate
supplemental row and raw-byte verification. For readable summary of the initial
scope pass see `final_scope_row_review.tsv` (the independent P1/ambiguity
addenda in the final JSON supersede the initial per-row labels). The read-only
helper is `final_candidate_scope_review.py`; the addenda JSON records the
independent review messages received after the clean candidate snapshot.

| Scope review class (not acceptance count) | Families |
|---|---:|
| Prior accepted K2/K3 scope retained; affected proof open | 20 |
| Prior gates retained; explicit current K4 affected proof open | 14 |
| K4 source endpoint observed, final independent proof open | 29 |
| K4 independent demonstrated source/retirement blocker on this candidate | 7 |
| K4 integration/evidence blocker (actual build/install/negative gates) | 7 |
| K5 normal actual end-to-end endpoint still open (K4 foundations distinguished) | 8 |
| K4 overlapping selected foundation or qualification source work observed, further proof/closure open | 19 |
| K4–K6 overlapping mixed migration obligation, final endpoints incomplete | 25 |
| Retained independent/already-shared facility observed, current proof open | 3 |
| **Total original families** | **132** |

All 132 exact current independent overall family evidence verdicts remain
OPEN. Prior K2/K3 acceptance is preserved; we did not reopen their architecture
or use K4 as reason to claim future K7 proofs. Category counts describe this
scope-review worksheet, not completed work estimates.

## Blocking independent-review inputs on exact candidate

- **P1 Runtime diagnostics and owner contract dependence** — rows 40,
  46, 47: independent Runtime review found exact diagnostic parity issue
  (row 40) and `profile.py` / `package_provenance.py` imports of
  `validate_resolved_manifest` from Authority instead of Manifest owning shape,
  order and hash verification. Authority must map the owning Manifest result,
  not make profile/package depend upward. Correct both on a subsequent
  candidate and independently rerun actual affected owner and native joins;
  do not count a planned correction as landed on bd902eda.
- **P1 live owner terminology retirement** — independent foundation report
  `independent-foundation-candidate-bd902ed.md` F-1 identifies
  `python/mechanisms/ports.py:226–229,1257` live references to the former
  Cordis catalog/lock (rows 36, 105, 110). Update to actual Runtime
  catalog-lock owner without changing behavior, native independence or
  historical/versioned wire tokens. This is a concrete living documentation
  closure failure, **not** evidence of live Cordis npm consumer imports.
- **Blocking missing selected mapping, row 109 Q1.** Original question resolution
  specifies common logical key identifies authored graph declaration and
  explicit profile pin identifies reusable graph content. The existing
  `MechanismBindingReference.from_graph` takes a directly supplied compiled
  graph, so there is no old graph-selection registry to replace. Actual node
  lookup uses common metadata index owner ordinals and parameter bytes/raw
  pins use a shared fixed profile; graph ID/digest remain directly supplied
  immutable fields, not explicit common graph key/pin mapping. The maintainer
  has now expressly clarified this requirement: **要求在实际 graph 输入边界显式
  映射到共用 DeclarationKey / ContentPin，不增建 graph registry.** On bd902eda
  the selected actual graph-input boundary mapping is missing. A narrow fix
  is assigned separately (not present on this candidate). Verify actual owner
  boundary mapping and use, logical graph vs reusable content vs binding
  parameter identity separation and preserved exact wire/native authority
  semantics. No new implementation registry or tautological self-validation.
  Questions 2–3 still require typed override and actual DTO/consumer/byte and
  native independent admission evidence.


## Important actual progress confirmed in tracked source

- **Prior row 96 omission corrected.** `ExperimentRegistry` uses single
  typed, role-specific unversioned `DeclarationIndex` and owner-held ordinal
  payloads instead of three private keyed dictionaries. `register_bound`
  performs duplicate-first/current refs binding, and actual
  `resolve_experiment` binds base and protocol slots and selects payload
  ordinals before composing detached owner plan. Existing
  `build_resolved_input_lock` consumes this plan. This makes real qualification
  migration, not a fabricated normal K5 consumer. Owner differential states
  32 exact historical/current payload identity comparisons; actual final
  installed reader/native receipt and current regression still open.
- **Row 105** actual `union_owned_declarations` common implementation is
  called by vocabulary owner; strict registration still rejects duplicates,
  owner payload callback synchronous, source records immutable. **Row 110**
  actual `_analyze_stage_manifest_bindings` shared by checker and projection,
  consuming bound owner payload ordinals rather than independent successful
  lookup. These actual source improvements do not yet prove native current
  identity, owner rejection or doc retirement.
- **Runtime source migration:** actual descriptor/raw replay/flat overlay/
  producer and six-input plan owner paths call shared identity, metadata,
  slot/graph mechanisms; source code of old Cordis npm package is absent;
  independent test-only Node oracle remains. Evidence and reference graph
  generation use actual engine-owned rows/owner compiler rather than duplicate
  generated tables. Static generated data is not actual native registered
  topology. The P1s above specifically prevent accepting the selected
  Runtime/retirement family.
- **Qualification boundaries:** production Python legacy authority and receipt
  test helper paths physically removed and replaced under test support;
  existing test-only CMake qualification target present under BUILD_TESTING,
  current RunReceipt and InputLock file vs authority payload profiles distinct.
  Final actual installed outside-tree production negative imports and compiled
  static/shared owner behavior are still required; cannot infer from source
  package config.
- **Actual foundation and host callers:** closed JSON vs opaque Tasking
  metadata profile, fixed shared overlay entries, common checked live keyed
  insertion/lookup, current Mechanism/Force cycle witness actual callers,
  source-only shared paths, and report/benchmark common raw Git HEAD
  call observed; owner accepted domains distinct. Independent foundation
  reviewer reports 247 exact-candidate source tests, 480 bounded differential
  cases equal to prior pinned source, not native/installed/whole-row proof.
  Do not sum overlapping owner suites or call unrun/deselected tests passes.

## Explicit mixed and later obligations

The accepted phase plan fixes two K4 stacks and names K4–K6 mixed stacks;
no exact earlier endpoint for every mixed family is assigned per ID. K4
selected foundation/qualification/compatibility duties and every touched
path's constraints apply now. Remaining concrete owner endpoints through
K6 are not waived. Require maintainer phase decision only where a finer
stage interpretation changes implementation/admission or actual conflict, not
a blanket "future work" excuse.

- **K5:** both Experiment matrices' actual check/write/manifest/compiled
  config plus generated training bytes/readback (rows 92–94) count **one**
  example. Actual Scenario prefab compiler source/entity/occurrence/cache/
  loader/facade/RL chain (58–60,97) counts **one**. Existing Scenario
  cache still has parallel source/dependency mtime records; must reconcile
  actual normal selected caller and role-tagged occurrence/freshness
  semantics. Shared helper presence or qualification path does not count.
- **World/Environment mixed:** actual effective first/last metadata index,
  finite/value/text helpers migrated in 65–72, but heterogeneous ordered
  reference/slot/evidence joins in 66/68/70/72 and manual conflict-name
  set remain. No full consumer closure. Row 69 legacy generator token
  `environment_substrate.g0_k.generator_catalog.v1` remains and uses
  named shared legacy permissive ASCII encoder. Required explicit finite v2
  profile/token, request/evidence seed material and fixture/projection/
  lock consequences remain open. Prior preview calculation is not actual
  new producer. No silent v2 behavior under v1 or historical reseal.
- **Persisted Arnis:** rows 73–78 and supplemental: independently verified
  all 31 raw file sizes/SHA-256, all 12 frozen payload pin/length facts, all
  14 checksum byte identities on exact candidate. This is raw evidence
  identity only. Producer/CLI/build/importer retirement and each named
  independent reader/verification migration remain open, including
  `native_env.py` and `infantry_proxy.py` additional readers, as do other
  named native/Ground/Viz/readback owners. No new population or broader
  admission authorized. Actual final old-format reader endpoints by K6.
- **Content/native:** 79–80 private selected blueprint slot/module/hardpoint
  lookup/uniqueness remains; content finite bytes and capability index/
  family registry progress (81–84) do not complete entire authoring/
  native preflight migration. 86–89 native content loader/compile
  observability/factory preflight/build/schema/export actual closure
  remain open by K6. Distinct tolerant authored and native admission
  roles (85) no forced duplicate-policy unification.
- **Policy row 127:** actual live registration/lookup uses common checked
  helper, but legacy adapter aliases and living EN/ZH support claims remain.
  Exact nine-case replacement/format/lifecycle/no-rights/owner-mismatch
  and simultaneous reader/export/docs retirement selected through K6.
  No unknown-external forever exception.

## Final current candidate evidence gates

Fresh source-only owner checks and bounded independent tests help, but exact
current end-to-end native, static/facade/shared and actual outside-source
wheel are blockers in 57/117/119/120/121/122/124 and their related native/Runtime
rows. Final affected native CTest with nonempty configured inventory, all
meaningful successor node outcomes, actual loaded binary/module/digest and
production/test definition/library/negative checks, real seven-authoring
artifact handoff and default/reference observed native registry/world
behavior must be recorded. Exact current generated checks/old-new first-seven
identities and explicit last-three actual provenance must be independently
reviewed. CMake source file existence does not establish evaluated dependency
closure or fault/test boundary, nor Windows/remote CI. Actual wheel and
negative old import/source-only isolated owner tests remain mandatory K4.
Full-sdist redistribution limitation remains named open from K4 authorization;
do not misrepresent as waived final proof or broaden K4 into unrelated K7
full platform/cost gate.

**Conclusion: reject local completion on this exact candidate.** Resolve
blocking source findings and the clarified row-109 actual input mapping, run
independent behavior and packaging review on final exact tree, reconcile each
remaining K4-required proof and record named K5/K6/K7 obligations as such.
