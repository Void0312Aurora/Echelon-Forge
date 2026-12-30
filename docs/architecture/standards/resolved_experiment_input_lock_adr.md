# ADR: resolved experiment input lock and comparability

Language:
- English canonical: `resolved_experiment_input_lock_adr.md`
- Chinese companion: [resolved_experiment_input_lock_adr.zh.md](resolved_experiment_input_lock_adr.zh.md)

Document kind: `standard`
Lifecycle: `proposed`
Canonical: `docs/architecture/standards/resolved_experiment_input_lock_adr.md`
Owner: `architecture/experiment-contracts`
Last verified: `2026-12-03`

**Status:** active Python `ResolvedExperiment` input-lock contract (`python/training/input_lock.py`); the opt-in native `EF_ENABLE_TRAINING_RUN_RECORDER` / file-ledger shell described below was retired in PR `#356` (2026-12), while pure world/scenario state serialization was retained in `src/core/engine/native_world_state_codec.cpp`.

The maintained qualification builder obtains the registered config base and
evaluation protocol through Experiment's
[`resolve_experiment`](../../../python/experiment/definition.py) plan. Its
common declaration/reference binding returns exact owner ordinals; the owner
composes the config from its frozen snapshots. An unregistered qualification
candidate can be resolved without registering a definition. This is only a
static input projection; it does not create a receipt or establish normal
matrix execution.

## Decision

Add an opt-in `ResolvedExperiment` projection that references, rather than
recomputes or replaces, existing native composition identities, scheduler
topology evidence, RunReceipt and ledger records. It separates experiment
intent, resolved input closure, native admitted composition, run receipt and
comparison profile.

The input lock records effective scenario/content/platform/force/mechanism/
policy references, schema versions, evaluation protocol and effective seed
policy. It distinguishes physics-affecting inputs from report metadata and
labels values as claimed, admitted, observed or referenced. A shared lock may
be used by multiple run receipts; a logical experiment may resolve to a new
lock when dependencies change.

The lifecycle has two evidence moments. The pre-run lock freezes intended
inputs and dependency closure; it cannot contain observed completion or mint a
RunReceipt. A post-run evidence join references the native admitted composition,
realized scheduler identity and RunReceipt/status emitted by their owners. The
experiment layer never recomputes or replaces those native hashes.

## Canonicalization and comparability

Canonical identity uses logical IDs, versions, normalized JSON and dependency
closure; key order and import traversal do not change semantics. ScenarioCompiler
captures each source/import/selected-resource occurrence's digest at the owner read boundary,
preserving the historical dependency profile: canonical `.json` targets use
semantic digests, while JSON targets with other suffixes use raw-byte digests.
The occurrence spelling/role and read-time canonical identity remain distinct.
Aliases with identical canonical facts coalesce in the lock; conflicting digests
or profiles for one canonical dependency reject instead of overwriting a row.
The root `ScenarioRef` is semantic JSON even when its `.json` spelling aliases a
non-`.json` target: its semantic fact and the target-profile dependency fact are
captured from the same bytes. The lock projection uses these facts. Freshness
checks may reread current paths to validate them, never to supply a replacement
digest for the retained product. A `compile_data` source label is diagnostic provenance only and
does not mint a file fact; strict projection rejects an inline or label-only root.
The ordinary selected World bundle path records manifest and consumed product
snapshots as `resource` occurrences, preserving these same lock digest profiles.
The independently selected bundle raw pin remains distinct scenario provenance;
resource interpretation and native admission stay with their existing owners.
Missing or stale resources, incomplete compiler facts, unsupported
schemas and native identity mismatches prevent a full-comparability claim. Hash
equality alone does not establish calibration,
scientific validity or cross-machine numerical determinism.

Comparison profiles must state allowed axes such as policy-only or
mechanism-only changes. A partially failed or state-uncertain batch is
segregated from successful samples using the failure-domain and RunReceipt
owners. Declarative composition identity is not a substitute for realized
Flecs scheduler topology; the experiment layer only references the existing
topology evidence.

The comparison result follows this matrix:

| Case | Result | Reason |
| --- | --- | --- |
| Equal resolved lock, native identities and complete successful receipt | `comparable` | All truth-affecting inputs and realized execution evidence agree |
| Explicit policy-only or mechanism-only change allowed by the profile, with otherwise equal evidence | `conditionally comparable` | The changed axis is declared and must be analyzed separately |
| Hidden content, native manifest, executable graph or realized topology difference | `incomparable` | An undeclared truth-affecting difference invalidates the comparison |
| Effective seed set differs | `incomparable` unless the profile explicitly admits seed variation | Seed identity changes the sampled experiment |
| Partial, failed or state-unknown WorldBatch outcome | `incomparable` to a completed successful sample | #251/#210 outcome authority does not establish synchronized success |
| Different or missing host mode | `incomparable` | Dark/shadow references cannot attest a production execution path |
| Lock artifact referenced without owner-observed execution of its semantics | `incomparable` | Durable reference publication is not full experiment execution |

## Proof and non-goals

The first proof is non-running and covers one existing Air experiment, key
order/import reorder, a truth-affecting change, effective seeds, a stale
resource, native identity mismatch, a policy-only comparison and a failed-run
segregation. It proves static lock construction only; it does not prove runtime
reproducibility, native receipt equivalence or durable host publication.
Existing `Experiment`, report envelopes, matrix output and
RunReceipt ABI remain unchanged by default. No second ledger, replay engine,
composition authority or telemetry bus is introduced.

## Option comparison and implementation checkpoint

The `execution` and `cooperative_execution` training factories pass the exact
admitted `CompiledScenario` to `WorldBatchVecEnv` and `CooperativeWorldBatchVecEnv`,
respectively. Both check source identity and freshness before native construction.
Setup, slot resets and the initial action bias use that selection without
recompiling the admitted path.
Preflight compares canonical targets but compiles the invoked root locator, so
the compiler can still detect a retargeted alias. An edit between admission and
construction invalidates the handoff if the timestamp or the selected content
changes. Even with unchanged timestamps, new path selections and training
admission check the exact bytes of each World manifest and payload in addition
to v1 dependency freshness. A JSON whitespace edit can preserve the historical
semantic projection while invalidating the selected World resource. Neither
the v1 wire format nor existence-only prerequisites change. See the
[factory handoff cases](../../../tests/training/test_training_input_lock.py).
This is not a filesystem lease, receipt binding or
proof of complete training/World continuation; other runtime entry points do not
acquire this opt-in admission merely by accepting a scenario path.

| Option | Disposition in this proposed ADR |
| --- | --- |
| Use native composition evidence unchanged | does not close Experiment/scenario/policy/content references |
| Immutable opt-in projection using existing compiler and receipt | proposed route; preserves independent input and observed runtime identities |
| New experiment runtime/receipt/ledger | rejected; duplicates native execution and durable evidence owners |

Input identity is deeply immutable and independent of subsequent native evidence. Scenario dependencies are projected from ScenarioCompiler rather than recompiled; the compiled semantic snapshot is checked in addition to dependency mtimes. Native topology is distinct from executable-graph identity. Comparability requires bound validated RunReceipt evidence and complete outcomes. The evidence join preserves the host receipt identity, backend system-graph digest, native-validator evidence digest and durable acknowledgement; when a native adapter supplies the same binding, mismatches fail closed. A file-bound helper can consume a host-published canonical RunReceipt and reject noncanonical bytes before invoking the existing validator. Receipt vectors remain synthetic qualification fixtures. The native receipt-reference checkpoint below establishes local publication and reopening only; full experiment execution and production wiring remain open.

### Native receipt-reference checkpoint

> **Current support boundary:** The checkpoint below and the old
> candidate-specific execution in “World identity association” describe historical
> execution before retirement of the dark host scaffolding (see the
> [architecture overview](../overview.md)). The maintained CMake graph and
> production wheel do not supply `ef_runtime_candidate_py`. It is not a
> runnable maintained receipt-reference or training entry point today. Retain
> this historical evidence and the receipt/association contract requirements;
> infer no present native execution from the old extension name.

The native provenance source now accepts an optional `resolved_input_lock_path`.
It hashes the exact JSON bytes supplied by the experiment owner and does not
redefine that owner's canonicalization or admit the described scenario. The
file ledger verifies the optional lock blob during admission, finalization and
receipt reads. Missing durable bytes reject admission; source drift after
admission makes the host receipt failed. The default source configuration and
existing RunReceipt ABI remain unchanged.

A bounded subprocess uses the existing dark `RuntimeKernelCandidate`, native
RunRecorder and file ledger to reference the compiled first Air matrix lock,
spawn a native Aircraft, step three times, shut down, and reopen the issued
receipt through a read-only ledger owner. It also rejects a missing input blob
and detects loss of that blob on a subsequent process read. Release/rollout
authority inputs are qualification fixtures; no production trust or signature
claim follows. This is an actual local host receipt with a referenced Air lock,
not execution of that entire Air experiment. The probe explicitly reports
`input_lock_semantics_executed=false`, so comparison rejects it. An opt-in
candidate flag now captures the existing kernel owner's realized CPU topology
before shutdown and persists its exact JSON as a run-retained output artifact.
The receipt binds this artifact separately from the immutable composition seal.
Reopening rejects missing or corrupted topology bytes. The file-bound evidence
join requires the bytes when a topology artifact is claimed and checks their
receipt digest, size, media, retention and native topology identity. These checks
establish same-run evidence for this single-world native probe. They do not
establish Air matrix execution. Comparability additionally requires an
owner-observed `input_lock_semantics_executed=true` and matching nonempty
`host_mode`; intentional input axes cannot override those execution boundaries.
Full Air execution/admission, production wiring and external
durable availability remain open gates.

### World identity association

World cardinality alone does not bind an outcome's indexes to receipt worlds.
The default-off `persist_world_scope_binding` candidate option now exports an
owner projection of the actual `RuntimeWorldRef` before shutdown. The candidate
uses the same identity formatter for its existing RunRecorder binding and the
`runtime-world-scope-binding` output artifact. It preserves existing boot,
incarnation, world-ID and world-generation meanings; composition instance IDs
are not substituted for receipt IDs. No published world is claimed when a
candidate is cancelled before start.

The join requires an explicit association for every expected outcome index,
unique world identities matching the receipt, and matching host boot,
incarnation and world epoch. Without the association it retains `unknown` even
when receipt and aggregate outcome say completed. A file-bound association
claim additionally requires its receipt-referenced artifact bytes and metadata.
Comparison rechecks the stored scope and completed per-world coverage. Receipt
ID ordering is not used to infer index association. Native single-world
publication and new-process loss/corruption controls are exercised; two-world
mapping controls remain synthetic owner-contract fixtures. This is not a batch
commit certificate, production trust proof or production multiworld admission.

The first Air matrix smoke requires CUDA. The Windows development environment
still has no CUDA build, but the maintained HEI checkout has an RTX 3090 and
the declared PyTorch CUDA runtime. On 2026-10-22, that checkout completed the
registered `air_combat_1v1_f16c_scripted_red_world_batch_smoke_v1` configuration
for its full 512-step smoke budget through the existing Python
`WorldBatchVecEnv`/`RuntimeFacade` path. This is real Air training execution,
but it did not yet bind a resolved input-lock digest at the existing native
RunReceipt boundary or reopen a durable RunReceipt for that training run.
Consequently it is execution evidence only; it does not satisfy the #239
comparability gate. The historical dark candidate was a separate receipt-reference
probe and cannot be substituted for the maintained training path.

The same HEI setup also supplied the first repeat/A-B evidence requested by
#239: a second run of the same registered configuration with seed `239`
completed 512 steps, and a controlled policy-only variant replacing
`HierarchicalMoEExecutionPolicy` with the existing
`SquashedMultiInputPolicy` completed the same 512-step budget. These runs
produced the normal training checkpoints and final models, but neither run was
bound to a native RunReceipt or durably reopened. They therefore establish
repeatable execution and an executable policy-only comparison surface, not
comparability or production acceptance.

### Training invocation preflight

Select the projection with `runtime.production_evidence.resolved_input_lock_path`
or the earlier direct `runtime.resolved_input_lock_path`. A sibling evidence
object does not shadow a direct path. Both paths together, blank or null values
and non-object evidence are errors. Omission preserves ordinary path selection.
The [leader factory](../../../python/training/README.md#locked-leader-workers) uses the
existing owner dependency map for `leader_execution`. It hands the admitted
scenario and detached execution configuration to each worker. The optional
shared WorldBatch requires the same admitted compilation across its workers.
The parent verifies the selected frozen ZIP and any required sidecar before
launch; each loader checks the pins again on its actual bytes. This does not
change the v1 lock format or select a checkpoint for the outer learner.

For all three factories, preflight checks the effective configuration,
seed, world count (not flattened slots), environment settings, scenario path
and ScenarioCompiler dependency closure. Inactive launch translation preserves
absent keys rather than inserting empty hyperparameter or policy objects. Root identity and the entire
scenario-family dependency subset must match; unrelated owner references remain
in the lock without being consumed by this scenario preflight. This is an
invocation check, not an exclusive lease over later file reads or a guarantee
that independently recompiling runtime consumers observe no subsequent change.
Evidence transport paths are
excluded from the configuration comparison. Rejection here means the current
invocation does not match the experiment owner's lock; acceptance does not
establish native execution, completion or comparability. The native training
recorder described below is historical, not part of the current preflight.
Receipt-bound full Air repeat/A-B runs on a CUDA-capable GPU host remain
a separate execution gate.

Historical qualification checkpoint notes (`docs/architecture/work/issues/rfc_qualified_composition_implementation.md`, retired to Git history in PRs `#355`–`#358`) remain recoverable via `git log`. Lifecycle remains proposed; this checkpoint does not establish owner approval or production admission.


### Opt-in native training RunRecorder

`EF_ENABLE_TRAINING_RUN_RECORDER` defaults to `OFF`. Both static `ef_facade`
and shared `ef_facade_backend` compile the same facade hooks; only `ON` links
those consumers to the existing native RunRecorder. The ordinary constructor,
RunReceipt v1 fields, canonicalization and default execution behavior remain
unchanged. `RuntimeFacade.training_run_recorder_enabled()` reports the build
capability. Explicit recorder construction or reopening on an `OFF` build
raises `training_recorder.disabled`.

On an `ON` build, `runtime.run_recorder.enabled=true` selects native recording
for the maintained execution `WorldBatchVecEnv` factory. Its configuration
supplies `run_id`, `writer_id`, `ledger_root`, `header_path`,
`receipt_template_path`, `resolved_input_lock_path`, `run_receipt_path`, and
`execution_sources`. The projection path contains the full pre-run experiment
document. `execution_sources.resolved_input_lock_path` contains only the exact
canonical input-lock payload whose SHA-256 is the lock identity. These paths
must differ. Other execution sources are the existing resolved execution plan,
composition request, package, wheel and explicit build/ABI owner facts. Header
and receipt templates supply authority bindings; native owners replace current
process measurements, journal, lifecycle, scope, results and terminal fields.
Qualification authority fixtures do not establish production trust.

Before native construction, Python validates the effective configuration,
scenario dependency closure, environment settings, world count, seed and both
lock file roles. `run_recorder` and `production_evidence` are transport settings
excluded from the execution configuration comparison. The native constructor
independently checks the payload digest, configuration, seed, world count and
positive `total_timesteps`, stages owner input bytes through the existing
PlanCompiler ledger role and admits the journal before constructing worlds.
Training world seeds are the selected seed plus world index; uint32 overflow
is rejected. Native step observations retain actual episode seeds, world and
episode generations, state/RNG digests, and the batch generation. The required
batch step budget is `ceil(total_timesteps / n_envs)`; extra committed steps
are retained, including algorithm rollout rounding and maintained assessment
steps. This is a runtime execution budget, not an optimizer convergence claim.

The facade owns a process boot identity, a unique incarnation and an explicit
receipt world association for each native world index. Composition instance
IDs remain composition evidence. `bind_runtime_scope` accepts sorted, unique,
nonempty world, episode and request identities, allows an empty entity set,
and journals monotonic additions with nonregressing decimal epoch strings.
Changing owner identity, losing an identity, or missing a generation fences
the recorder. The existing single-world binding method retains its contract.
The composition incarnation also fences shrink/regrow ABA replacement.

Before and after each step, native code checks complete healthy world coverage,
composition identity, realized CPU topology and episode generations. Completion
rechecks source provenance and the committed execution budget, persists
`runtime-cpu-scheduler-topology`, `runtime-world-scope-binding`,
`runtime-training-observation` and `runtime-training-validation`, then records
native results, drain, shutdown, reclamation and the existing durable RunReceipt.
The executable graph and system-contribution digests retain their distinct
meanings. A reset/setup failure, projection failure, generation replacement,
input/module drift, incomplete budget, abandonment or failed world prevents a
completed receipt. Explicit finish is idempotent after durable finalization;
uncertain terminal writes never become completion claims.

`WorldBatchVecEnv.close()` finalizes natively and reopens through a
`ReadOnlyAuditor` ledger handle. Python exports those exact canonical receipt
bytes atomically to `run_receipt_path`, validates the receipt-bound observation
and joins through `join_run_receipt_path` with the durable topology and world
scope artifacts. It creates no receipt or completion status. Missing/corrupt
receipt, input or artifact bytes, a failed receipt, mismatched run/lock identity
or topology prevents the evidence join. A successful join is exposed as
`resolved_training_run`; cleanup still runs if finalization or reopening fails.

Repeat comparison requires complete native identities and world coverage.
An intentional `policy` axis permits the embedded configuration's `policy` and
`policy_kwargs` keys to differ; all other configuration fields remain checked.
This does not permit arbitrary configuration changes under a policy label.
Tests cover bounded CPU WorldBatch execution and owner contract failures under
both feature builds. Production release authorization and external durable
availability remain separately gated.

### Registered Air CUDA matrix execution, repeat/A-B proof, and measured overhead (2026-12-03, Issue #239)

To avoid false-positive `training_recorder.input_drift` rejections caused by
lazy `dlopen` of PyTorch CUDA/NVML, Triton, NumPy FFT, TensorBoard, and Python
stdlib C extensions after `RuntimeFacade` construction,
`build_execution_world_batch_vec_env()` invokes
`warm_training_recorder_process_modules(deps)` strictly before constructing the
recorded `RuntimeFacade` (and only when `runtime.run_recorder.enabled` is true).
The native `observed == admitted` provenance check in
`RuntimeTrainingRunRecorder::prepare_finish()` stays completely intact and
records the real loaded CUDA/runtime dependency set in the receipt.

Executed on the CUDA-capable Linux GPU host (`HEI`, NVIDIA RTX 3090, PyTorch
`2.5.1+cu121`, Python 3.13.5, `-DEF_ENABLE_TRAINING_RUN_RECORDER=ON`, with PR
#344 state-transfer serialization fixes on `main`) through the maintained
`train.py` entrypoint on registered matrix entry
`air_combat_1v1_f16c_scripted_red_world_batch_smoke_v1`
(`scenarios/air_combat/air_combat_1v1_headon_sensor_smoke_v1.json`, 512 steps,
seed `239`, CUDA):

| Run | Policy | Recorded | Wall time (s) | Input-lock digest | Terminal / joined status | Ledger bytes | Exported receipt (B) | Reopen + join (ms) |
| --- | --- | --- | ---: | --- | --- | ---: | ---: | ---: |
| `baseline_unrecorded` | `HierarchicalMoEExecutionPolicy` | No | `18.304` | — | — | — | — | — |
| `recorded_repeat1` | `HierarchicalMoEExecutionPolicy` | Yes | `122.077` | `50cda138558d5cde...` | `completed` / `completed` | `1,584,955` | `42,293` | `114.14` |
| `recorded_repeat2` | `HierarchicalMoEExecutionPolicy` | Yes | `122.713` | `50cda138558d5cde...` | `completed` / `completed` | `1,584,987` | `42,294` | `124.89` |
| `recorded_policy_ab` | `SquashedMultiInputPolicy` | Yes | `120.149` | `8459a1576920b699...` | `completed` / `completed` | `1,590,066` | `42,302` | `113.13` |

Every recorded run persisted all four receipt-bound native output artifacts
(`runtime-cpu-scheduler-topology`, `runtime-world-scope-binding`,
`runtime-training-observation`, `runtime-training-validation`) and reopened
cleanly through `ReadOnlyAuditor` + `reopen_training_input_lock()`:

- `compare_resolved_input_locks(repeat1, repeat2)`: `comparable=True`, `differences=[]` (`"same resolved inputs and complete realized native identity"`).
- `compare_resolved_input_locks(repeat1, policy_ab)` (strict): `comparable=False`, `differences=["config", "policy"]`.
- `compare_resolved_input_locks(repeat1, policy_ab, intentional_axes={"policy"})`: `comparable=True`, `differences=[]`.
- **Measured overhead & rollback**: per-step native world-serialization digests and durable journal appends add `+104.091 s` wall time over the 512-step unrecorded baseline (`18.304 s -> 122.395 s` mean, `~203 ms/step`), `1,584,971 B` mean ledger storage (`~3.1 KiB/step`), and `119.52 ms` mean read-only reopen+join latency. Rollout remains strictly opt-in and reversible via CMake `-DEF_ENABLE_TRAINING_RUN_RECORDER=OFF` (default) and `runtime.run_recorder.enabled: false`, imposing zero overhead on ordinary training runs.

### Receipt projection field ownership, trust boundaries, and overhead audit (Issue #296)

Issue #296 audited which fields in `ResolvedInputLock`, `native_runtime`,
`receipt_binding`, `completion_evidence`, world scope, realized topology, and
comparison axes are independently authoritative versus duplicated across
projections, without relaxing any #251 fail-closed unknown-state gate.

#### 1. Field-level ownership map

| Projection field / section | Authoritative owner | Classification | Independent purpose / consolidation disposition |
| --- | --- | --- | --- |
| `input_lock` (`experiment_id`, `scenario`, `config`, `effective_seed_set`, `policy`, `dependencies`, `identity_digest`) | `ResolvedInputLock` / `ScenarioCompiler` | **Independently derived fact** (pre-run canonical closure) | Defines pre-run input identity strictly separate from execution truth; never mutated by native runtime or receipt join. |
| `native_runtime` (`resolved_manifest_sha256`, `executable_graph_sha256`, `realized_topology_digest`, `host_mode`, `input_lock_semantics_executed`, optional `composition_evidence_sha256`, `topology_artifact_digest`, `world_scope_artifact_digest`) | Native `RuntimeFacade` / composition evidence export | **Digest reference & observed runtime facts** | Identifies native admitted composition and realized scheduler topology; **redundant `receipt_binding`, flat receipt fields, and `receipt_world_bindings` copies are stripped from newly joined `native_runtime` projections** (still checked if supplied on legacy inputs via `_validate_native_receipt_projection`). |
| `completion_evidence.receipt_sha256` & `receipt_binding` (`receipt_id`, `run_id`, `attempt_id`, `backend_system_graph_sha256`, `validation_evidence_sha256`, `output_artifacts`, `durable_ack`) | Native `RunReceipt` (`validate_run_receipt`) | **Single joined value copy + canonical SHA-256 digest reference** | Sole location for receipt-derived identity and durable output bindings inside a joined projection; prevents cross-run/cross-artifact substitution. |
| `completion_evidence.world_scope` (`host_boot_id`, `incarnation_epoch`, `world_epoch`, `world_ids`, `bindings`) | Native `RunReceipt` + `runtime-world-scope-binding` artifact | **Single joined value copy** | Maps expected batch world indices to receipt `world_ids`, boot ID, incarnation, and world epoch; no longer duplicated in `native_runtime.receipt_world_bindings`. |
| `completion_evidence.outcome` (`schema_version`, `batch_generation_ref`, `result`, `worlds`, `expected_world_indices`, `recovery_admission`) | `#251` / `#210` `BatchOperationOutcome` | **Value copied (owner-issued outcome)** | Preserves #251 unknown/partial failure semantics; required so a failed/partial batch can never be treated as synchronized completion. |
| `ResolvedInputLock._validated_receipt_sha256` | Process-local `join_run_receipt` validator | **Non-serialized provenance handle** | Proves the in-memory `ResolvedInputLock` passed owner validation in this process; deserialized or hand-constructed `status="completed"` documents cannot enter `compare_resolved_input_locks` without rejoining through owner receipt validation. |
| Comparison axes (`scenario`, `config`, `policy`, `effective_seed_set`, `dependencies`, `native_runtime`, `completion_evidence`) | `compare_resolved_input_locks` | **Independently derived comparison decision** | Compares pre-run inputs and post-run owner evidence directly against read-only `lock.document` without deep-thawing; intentional axes (`policy`, `mechanisms`, `seeds`) can never override failed status, host mode, or unexecuted lock semantics. |

#### 2. Trust-boundary check placement

The maintained Experiment reader `load_resolved_input_lock_path` accepts the
canonical unjoined v1 projection with exactly seven fields (`schema_version`,
`status`, `experiment_ref`, `intent`, `input_lock`, `native_runtime` and
`provenance`). Historical joined values remain readable through the
`ResolvedInputLock` domain constructor with the supplied input digest; the
unjoined file reader does not accept the additional `completion_evidence` field,
and deserialization never restores process-local receipt validation. The
InputLock and RunReceipt file transport uses compact UTF-8, code-point key
ordering, finite Python number spellings and exact unnormalized text; the
separate Runtime receipt validator verifies the Authority-v2 framed payload
identity. Neither profile may be substituted for the other.

- **File / host trust boundary (`_load_canonical_receipt`, `join_run_receipt_path`, `assert_run_receipt_input_lock_path`)**: single shared canonical-byte loader rejects unreadable, non-UTF8, non-mapping, and non-canonical JSON before invoking `validate_run_receipt`; verifies referenced topology and world-scope artifact bytes, size, media type, retention, and SHA-256 against the receipt's `output_artifacts`.
- **Join boundary (`join_run_receipt`)**: verifies detached receipt payload digest and schema through `validate_run_receipt`, binds `inputs.artifacts.resolved_input_lock` to `candidate.identity_digest`, validates optional legacy `native_runtime` receipt/world copies against the receipt, checks world index coverage and host boot/incarnation/world-epoch alignment, strips duplicate receipt fields from `native_runtime`, and stamps process-local `_validated_receipt_sha256`.
- **Comparison boundary (`compare_resolved_input_locks`)**: requires `status == "completed"`, structural completeness of `completion_evidence`, exact `_validated_receipt_sha256 == completion_evidence["receipt_sha256"]` provenance, and consistency of any legacy `native_runtime` copies; never relaxes #251 unknown/partial failure segregation.

#### 3. Measured storage, parsing, and revalidation overhead (2026-12-03)

Measured on Windows 11 CPython 3.12 (`build-project-delivery-20261123`) using the
registered `air_combat_1v1_f16c_scripted_red_world_batch_smoke_v1` input lock
(seed `239`) and canonical `run_receipt.v1.json` envelope (5,986 bytes; 100
samples after 5 warmups for join/compare, 50 samples for topology projection):

- **Canonical joined projection storage**: **4,795 bytes → 3,975 bytes**
  (**-820 bytes / -17.1%**) after consolidating receipt-binding and world-scope
  copies out of `native_runtime` into the single `completion_evidence` section.
- **Join + owner validation median latency**: **1.6476 ms** (`join_run_receipt`
  including full `validate_run_receipt` verification).
- **Comparison median latency**: **0.0327 ms** (`compare_resolved_input_locks`
  operating directly on immutable `lock.document` without deep-thawing).
- **Multi-world topology projection (`project_native_composition_evidence`)**
  deduplicating identical per-world topology JSON strings via `dict.fromkeys`
  while preserving exact world-count coverage checks:

| World count | Naive per-world JSON parse + SHA-256 (median ms) | Deduplicated projection (median ms) | Speedup |
| ---: | ---: | ---: | ---: |
| 1 | 0.0687 | 0.0695 | 1.0x |
| 4 | 0.2809 | 0.0715 | 3.9x |
| 16 | 1.1122 | 0.0732 | 15.2x |
| 64 | 4.9074 | 0.0893 | 55.0x |

#### 4. Adversarial rejection matrix (verified in `tests/experiment/test_resolved_input_lock.py`)

Covered fail-closed negative cases: forged `status="completed"` (both direct
construction and serialized round-trip without rejoining), changed world
identities / world index order swap / missing world coverage, changed realized
topology digest or mismatched world topology exports, missing or corrupted
topology/world-scope artifact files or metadata drift, partial/unknown
`BatchOperationOutcome` (`#251`), receipt/input-lock digest mismatch, legacy
`native_runtime` receipt copy drift, and stale host boot / incarnation /
world-epoch generations.

The lifecycle of this ADR remains proposed.
