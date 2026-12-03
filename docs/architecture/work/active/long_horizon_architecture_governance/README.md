# Long-Horizon Architecture Governance

Status: `2026-09-28` active long-horizon architecture-governance program; P0
authority and baseline, P1 target-architecture decisions, the complete
P3-A/P3-B/P3-C contract, authority-envelope, ledger, and compatibility
foundations, and P4-A dark/shadow host lifecycle are accepted after independent
review. P4-B dark/shadow candidate implementation and its historical review
are complete; the first P4-C build-tree/internal candidate task is accepted at
candidate scope. The bounded P8 acceptance is now recorded for the executable
Windows CPU in-process lane; unsupported wider rows remain fail-closed.
P2-A now has an implemented manifest-level lifecycle baseline, and P2-B has a first repeatable local
sustainability baseline. P5-D is accepted by the project owner for plan continuation; its old production
rebuild authority is retired while the test/fault-injection seam remains retained. The decision and executable
retirement evidence are recorded in [the owner acceptance packet](evidence/p5d_owner_acceptance_and_rebuild_retirement_20260927.md).
Representative cadence, external-provider readiness, hosted CI enforcement,
and production rollback observation are registered as post-acceptance
governance probes rather than acceptance blockers. No new independent agent
review is required for this bounded scope.
The maintained caller migration, process-resync, mandatory production-state release/receipt binding, the durable
ArtifactLedger rollout controller, and initial operations drill evidence are recorded in [P5-D evidence]
(evidence/p5d_production_binding_operations_20260923.md) and [the SQLite controller packet]
(evidence/p5d_sqlite_rollout_controller_20260923.md), with the real process/package
rollback drill recorded in [the rollback packet]
(evidence/p5d_real_process_package_rollback_20260923.md). The follow-up
three-cycle supported-row SLO/adoption measurement is recorded in [the
measurement packet](evidence/p5d_supported_row_measurement_20260923.md).
The real admission-bound facade VecEnv reset/step check is recorded in [the
VecEnv canary packet](evidence/p5d_facade_vecenv_canary_20260923.md).
The complete local durable rollout lifecycle/retention check and the separate
fail-closed rebuild-retirement gate are recorded in [the lifecycle controller
packet](evidence/p5d_sqlite_rollout_controller_20260923.md) and [the rebuild
retirement gate packet](evidence/p5d_rebuild_retirement_gate_20260924.md).
The consolidated branch-side P5-D gate matrix is recorded in [the local gate
matrix](evidence/p5d_local_gate_matrix_20260925.md).
The post-decision rebuild-unreachability inventory, which records zero
maintained callers and retired production authority with the test seam retained,
is recorded in [the rebuild packet](evidence/p5d_rebuild_unreachability_20260923.md).
The initial P2-B control/cost/retrieval baseline is recorded in [the
sustainability packet](evidence/p2b_sustainability_baseline_20260923.md).
The distinct-package cadence follow-up is recorded in [the cadence packet]
(evidence/p2b_release_cadence_followup_20260924.md); longer cadence is a
post-acceptance monitoring item.

The P6-A test-authority baseline is recorded in [the derived audit packet]
(evidence/p6a_test_authority_audit_20260924.md): architecture tier manifests
now carry owner/failure-audience/execution-strategy metadata, and the derived
report preserves source-scan residuals while rejecting orphan and duplicate
assignments. Native CTest now exposes primary lane labels for all 25 entries.
P6-A replacement/retirement evidence and P6-B workflow lane work have a
bounded local baseline; hosted drift is handled by the post-acceptance monitor.

Language:

- English canonical: `README.md`
- Chinese companion: [README.zh.md](README.zh.md)

Document kind: `task`
Lifecycle: `maintained`
Canonical: `docs/architecture/work/active/long_horizon_architecture_governance/README.md`
Owner: `cross-domain architecture`
Last verified: `2026-09-24`

Related authority:

- [Architecture owner](../../../README.md)
- [Simulation system architecture design](../../../standards/simulation_system_architecture_design.md)
- [Runtime workflow and contract baseline](../../../standards/runtime_workflow_and_contract_baseline.md)
- [Runtime composition baseline](../../../standards/runtime_composition_baseline.md)
- [Archived Cordis composition program](../../archive/cordis_simulation_composition_kernel/README.md)
- [Document lifecycle policy](../../../../engineering/documentation/standards/document_lifecycle_policy.md)
- [Subproject creation standard](../../../../engineering/automation/rules/subproject_creation_standard.md)
- [Subagent usage policy](../../../../engineering/automation/standards/subagent_usage_policy.md)
- [Independent P0-B plan review](../../../reviews/long_horizon_architecture_governance_plan_review_20260825.md)
- [P1-A host lifecycle and episode authority decision](decisions/p1a_host_lifecycle_and_episode_authority_decision_20260825.md)
- [P1-B plan and RunReceipt authority decision](decisions/p1b_plan_and_run_receipt_authority_decision_20260825.md)
- [P1-C rollout, operations and security decision](decisions/p1c_rollout_operations_and_security_decision_20260825.md)
- [Independent P1 architecture review](../../../reviews/long_horizon_architecture_governance_p1_review_20260825.md)

## Purpose

This program changes how Echelon Forge evolves its runtime architecture and how
architecture controls are created, promoted, renewed, and retired. It is not a
repository-cleanup wave and must not be redefined as a short-term test, CI, or
documentation reduction project.

The long-horizon outcome is an immutable admitted kernel constructed from one
closed executable plan, replacement owned by a host-level lifecycle boundary,
production bindings physically restricted to facade contracts, and governance
controls that expire or renew instead of accumulating after every migration.

## Current State

| Area | Status | Evidence | Boundary |
| --- | --- | --- | --- |
| Runtime composition | accepted bounded default CPU-exact baseline | [runtime composition standard](../../../standards/runtime_composition_baseline.md) and [`SimulationKernel`](../../../../../src/core/engine/simulation_kernel.cpp) | accepted construction and evidence do not prove that in-kernel rebuild has a production consumer |
| Composition replacement | implemented but strategically unresolved | `rebuild_world_composition`, mutation barriers, raw-world quarantine, scope generations, and handover machinery | no maintained non-test caller or binding currently requires in-place kernel rebuild |
| Runtime boundary | facade direction accepted; compatibility surfaces remain | [runtime facade guards](../../../../../tests/architecture/runtime_facade/test_runtime_escape_hatches.py) | source scans describe the boundary but do not make it physically unrepresentable |
| Contract and evidence chain | complete for the accepted default profile | request, catalog lock, projection, requested/resolved manifests, provenance, parity, and closure artifacts | intermediate migration artifacts remain permanent governance inputs |
| Public/runtime authority boundary | P3-A/P3-B/P3-C and P4-A accepted; P4-B independently passed; P4-C candidate task accepted | [`ef_runtime_contracts`](../../../../../include/echelon_forge/runtime_contracts/runtime_identity.h), [`RuntimeHostCandidate`](../../../../../src/runtime/host/runtime_host_candidate.h), [P4-B candidate](p4b_state_transfer_candidate_20260830.md), [P4-C candidate seam](p4c_internal_candidate_seam_20260915.md), twelve-row owner adapters, exact vectors, non-production ArtifactLedger simulator, fresh Windows/MSVC native gates and [P4-B independent review](../../../reviews/long_horizon_architecture_governance_p4b_review_20260831.md) | P4-A/B/C remain dark/shadow only; bounded maintained-facade parity and P5-D local durability are evidenced; wider activation remains fail-closed |
| Test and CI governance | local P6-A/P6-B authority and selector baseline accepted; hosted enforcement is monitored separately | [CI smoke suite](../../../../../tests/smoke/ci_smoke_suite.json), [governance audit suite](../../../../../tests/suites/governance_audit_suite.json), [P6-A derived audit](evidence/p6a_test_authority_audit_20260924.md), and [retention authority](../../../../engineering/documentation/reference/retention_authority.json) | hosted CI/branch-protection and source-scan trend evidence are post-acceptance probes; archive routing is constrained by the P7-A authority |
| Documentation lifecycle | P7-A retention authority baseline implemented | [P7-A retention evidence](evidence/p7a_retention_authority_20260924.md), [document lifecycle policy](../../../../engineering/documentation/standards/document_lifecycle_policy.md), [retention authority](../../../../engineering/documentation/reference/retention_authority.json), archive gate, and current architecture archive | one registered Cordis owner-local archive is allowed; every other archive path is forbidden and retired material uses owner ledgers/Git history |

## Scope

In scope:

- choose and implement the long-term immutable-kernel and host-owned replacement architecture;
- define the host lifecycle state machine, publication linearization point, epoch/fencing/lease model, unique episode-barrier authority, drain/reclamation rules, and complete state-transfer census;
- consolidate runtime composition interchange and run evidence into the minimum durable contract chain;
- support mixed-version producer/native/wheel rollout with single-writer, bounded dual-reader, canary/shadow, rollback-window, and backout semantics;
- replace source-text boundary governance with CMake target, header visibility,
  package, type, runtime-contract, and behavior boundaries;
- establish a lifecycle for architecture controls, including ownership, detection purpose, renewal, expiration, replacement, and retirement;
- redesign test and CI lanes around feedback purpose without weakening native, facade, wheel, replay, parity, or CPU-canonical correctness;
- move historical acceptance and evidence out of permanent execution authority while retaining reproducible provenance;
- migrate existing callers, compatibility paths, documentation, and evidence without creating a second runtime truth;
- define supported platform/process topologies, operational owners, lifecycle SLOs, adoption telemetry, and fail-closed multi-process/external-host activation gates.

Out of scope:

- weakening deterministic CPU-exact execution or treating CUDA as canonical without its own promotion evidence;
- accepting external plugins, remote catalogs, or live reload without authenticity, compatibility, state-transfer, and failure-containment rules;
- deleting behavior, packaging, or native admission evidence merely to improve repository ratios;
- claiming that a documentation, inventory, or source-scan pass implements the target architecture;
- replacing the long-horizon target with a cleanup-only or short-term delivery plan because the core migration is difficult.

## Architecture Decision

The target direction is:

1. `SimulationKernel` is constructed from an immutable `ResolvedCompositionPlan` and does not change truth-affecting composition in place during its lifetime.
2. A host-level composition owner has an explicit lifecycle state machine,
   one-CAS initial/replacement/checkpoint-recovery publication, terminal
   shutdown, pre-publication quiescence and final-state transfer fence,
   monotonic generations, fenced world/entity/request/result references,
   jointly linearized instance leases, drain/quarantine budgets and
   deterministic reclamation. Native simulation owns the authoritative episode
   barrier; Python mirrors participate through a versioned handshake.
3. The versioned resolved-plan shell and engine-independent public-contracts target exist before truth-changing host cutover; dark/shadow work cannot publish a seam based on transitional JSON or engine-owned DTOs.
4. Durable execution artifacts converge on an experiment request, one closed
   resolved executable plan, and native per-run receipt. Orthogonal
   ReleaseManifest, RolloutDecision and StateCheckpoint authorities have one
   writer/validator each. Catalog, projection, generated diagnostics/metadata
   and migration artifacts have explicit derived/transitional/history routes.
5. A canonical JSON/detached-digest contract and versioned rollout authority
   govern N/N-1 producer/native/stored-plan/wheel combinations through one
   writer, bounded readers, non-authoritative shadow, one production-canary
   cutover decision, rollback checkpoints, kill switches, and backout triggers.
6. Per-run `RunReceipt` binds exact plan bytes/hash, executable/module/wheel
   digests, build/toolchain/ABI/platform, scenario/content/config/seed,
   world/episode/run identity, lifecycle receipts, determinism profile,
   result hashes, and completion state. Durable journal admission precedes truth
   mutation; recovery/finalization is fenced and rollback artifacts are
   restorable before production cutover.
7. Maintained Python, RL, visualization, and host paths link only through
   runtime contracts and facade targets. Raw engine access is isolated in a
   diagnostics-only build and package surface.
8. Stable invariants prefer compiler, target, type, runtime-contract, and
   behavior enforcement. Source scans are temporary migration instruments with
   metadata attached to their existing gate declarations. An expired migration
   control cannot silently renew: one bounded renewal is allowed with an
   independent sponsor and forced removal date; otherwise it retires or is
   re-admitted as a permanent semantic control.
9. The accepted topology/platform matrix is explicit. Unsupported multi-process execution fails closed; activation requires leader fencing, persistent epochs, crash recovery, authentication/authorization, authenticity, quotas, and the same native owner.
10. Normative standards and current operator/developer entries remain maintained;
   closed review packets, dispatch records, and acceptance evidence move to an
   admitted review, git-ledger, release, or CI artifact retention surface.

Phasing and strategic mechanisms guide long-term evolution and may be amended
with measured evidence and owner review. Routine Host candidate iteration is
governed by the short **Candidate Integration Contract** (Stage 1) rather than
full Stage 3 production deployment/release gates; see the
[Staged Next-Step Matrix](long_horizon_architecture_governance_acceptance_20260825.md#candidate-integration-contract-and-staged-next-step-matrix).
Historical bounded P8 acceptance (`2026-09-24` / `2026-09-28`) remains legible
for its declared scope without freezing the active roadmap.

## Phase Plan

| Phase | Goal | Entry condition | Exit condition | Status |
| --- | --- | --- | --- | --- |
| `P0 Authority And Baseline` | Establish verified source, control, CI, evidence, and ownership baselines plus independent review. | user authorization and latest `origin/main` | project packet, measurements, review findings, and owner index are current | accepted |
| `P1 Target Architecture` | Freeze lifecycle, episode authority, versioning/rollout, platform/process topology, contract-chain, boundary, and control-lifecycle decisions. | P0 evidence accepted | decisions include compatibility, rollback, operations, storage and security activation paths and pass independent architecture review | accepted |
| `P2 Control Lifecycle` | Make every architecture control permanent, renewable, migratory, or evidentiary with explicit ownership and retirement. | P1 terminology frozen | existing controls are classified and migration controls have enforced exit criteria | P2-A/P2-B short-cycle baseline accepted; longer cadence is monitored |
| `P3 Contract And Public Boundary Foundation` | Land canonical authority envelopes, resolved-plan/release/rollout/checkpoint shells, engine-independent public DTO target, ledger foundation and target visibility before host cutover. | P1 accepted | transitional adapters are single-owner and host work can use final public types/storage without publishing a second truth | P3-A/P3-B/P3-C accepted |
| `P4 Host Lifecycle And Immutable Kernel Candidate` | Implement fenced host replacement, unique episode authority, complete state-transfer semantics, and an immutable candidate path in dark/shadow mode. | P3 contract/boundary foundation stable | the candidate path is state-complete and fenced but cannot become production truth or retire production rebuild | P4-A accepted; P4-B independently passed; P4-C candidate-scope task accepted; wider activation remains outside bounded acceptance |
| `P5 Plan, Evidence, Binding, And Production Cutover` | Close the executable plan, introduce complete RunReceipt, finish physical facade/diagnostics packaging, then execute the only production cutover/backout and retire rebuild. | P4 candidate proven in dark/shadow mode | Cordis/native/facade/wheel use one plan; supported callers cut over once with rollback evidence and rebuild loses production authority | P5-D owner-accepted; production rebuild authority retired; broader topology remains fail-closed |
| `P6 Test And CI Architecture` | Align fast, qualification, nightly, release, and research lanes with unique failure audiences. | P2 control classes and P5 boundaries available | permanent gates have named detection value and migration scans are absent or expiring | bounded P6-A/P6-B local lane baseline accepted; hosted drift is monitored |
| `P7 Evidence And Documentation Lifecycle` | Retain reproducible proof without keeping closed work packages in permanent authority. | P2 classes and P5 evidence ownership stable | standards, current references, historical records, and generated evidence have singular owners and routes | P7-A/P7-B local retention and SQLite restore accepted; provider readiness is monitored |
| `P8 Long-Horizon Acceptance` | Prove bounded migration compatibility, operational sustainability, and absence of duplicate truth. | P3-P7 local evidence available | local matrix, short-cycle evidence, SQLite restore, and fail-closed topology checks pass | [P8-A acceptance baseline](evidence/p8_acceptance_baseline_20260924.md) accepted for bounded scope; later probes are tracked by [post-acceptance governance](evidence/p8_post_acceptance_governance_20260928.md) |

## Task Clusters

- [Finite task-cluster plan](long_horizon_architecture_governance_task_clusters_20260825.md)
- [Current status and risk register](long_horizon_architecture_governance_current_status_20260825.md)
- [Dispatch queue](long_horizon_architecture_governance_dispatch_queue_20260825.md)
- [Acceptance contract](long_horizon_architecture_governance_acceptance_20260825.md)
- [P0 authority inventory](evidence/p0_authority_inventory_20260825.md)
- [P1-A lifecycle decision](decisions/p1a_host_lifecycle_and_episode_authority_decision_20260825.md)
- [P1-B authority decision](decisions/p1b_plan_and_run_receipt_authority_decision_20260825.md)
- [P1-C rollout decision](decisions/p1c_rollout_operations_and_security_decision_20260825.md)
- [P1 independent review](../../../reviews/long_horizon_architecture_governance_p1_review_20260825.md)
- [P3-A independent review](../../../reviews/long_horizon_architecture_governance_p3a_review_20260825.md)
- [P3-B independent review](../../../reviews/long_horizon_architecture_governance_p3b_review_20260825.md)
- [P3-C independent review](../../../reviews/long_horizon_architecture_governance_p3c_review_20260827.md)
- [P4-A independent review](../../../reviews/long_horizon_architecture_governance_p4a_review_20260827.md)
- [P4-B independent review and post-repair pass](../../../reviews/long_horizon_architecture_governance_p4b_review_20260831.md)
- [P4-B state-transfer candidate snapshot](p4b_state_transfer_candidate_20260830.md)
- [P4-B remediation route](p4b_remediation_route_20260830.md)
- [P4-B owner adapter inventory](p4b_owner_adapter_inventory_20260830.md)
- [P4-C internal candidate seam](p4c_internal_candidate_seam_20260915.md)
- [P4-C independent review](../../../reviews/long_horizon_architecture_governance_p4c_review_20260919.md)
- [P2-A control lifecycle inventory](evidence/p2_control_lifecycle_inventory_20260923.md)
- [P2-B sustainability baseline](evidence/p2b_sustainability_baseline_20260923.md)
- [P2-B release cadence follow-up](evidence/p2b_release_cadence_followup_20260924.md)
- [P8 post-acceptance governance monitor](evidence/p8_post_acceptance_governance_20260928.md)

## Outputs And Evidence

Expected outputs include:

- reviewed architecture decisions and compatibility maps;
- a host-owned construction/replacement seam and immutable kernel contract;
- a consolidated composition-plan and run-evidence contract;
- epoch-bearing references, episode authority, lifecycle SLOs, runbooks, and adoption/rollback telemetry;
- CMake/package boundaries for facade-only production bindings and isolated raw
  diagnostics;
- a classified control inventory with renewal and retirement evidence;
- purpose-specific CI lanes and behavior-preserving test migration;
- owner-local standards, references, reviews, admitted history-retention routes, and externalized evidence with working retrieval paths;
- replay, parity, failure-injection, packaging, resource, and migration evidence
  sufficient to reject a second truth path.

## Acceptance Gate

This program can be accepted only when:

- maintained runtime composition is immutable within a kernel, or any approved exception proves unavoidable identity and complete state transfer;
- host replacement, facade ownership, raw diagnostics isolation, and compatibility migration are implemented and tested;
- request, resolved plan, and run evidence form the durable authority chain
  without a second Cordis, Python, native, or fixture-owned resolver;
- replacement publication, leases, fencing, state transfer, mixed-version
  rollout, canary/backout, complete RunReceipt, and supported topology/platform
  rules are implemented and tested;
- every permanent control names its invariant and unique detection path; every migration control retires or has one bounded independently reviewed renewal;
- local CI and documentation evidence demonstrate repeatability for the
  admitted Windows CPU in-process lane;
- unsupported multi-process, external-host, and CUDA-canonical rows fail
  closed.

External providers, hosted branch protection, representative or long-running
evolution, production rollback-window observation, and new independent review
are outside this gate and are tracked by the post-acceptance governance
monitor.

## Residuals And Next Steps

- P1-A/P1-B/P1-C are accepted at decision level after independent initial and
  repair reviews. P3-A/P3-B/P3-C are separately accepted after independent
  repair reviews; this unlocks P2-A/P2-B and P4 dark/shadow candidate work, not
  runtime truth publication or production migration.
- Dynamic in-place replacement remains a candidate exception, not an assumed
  requirement; its admission requires a real consumer and state-transfer proof.
- The initial accepted topology is in-process unless P1 and P8 explicitly
  admit a fenced multi-process topology; unsupported topologies fail closed.
- External plugin distribution and CUDA promotion retain their existing owners
  and must integrate with, not bypass, this program.

## Archive

The active README and current-status file remain the entry points while the
program is open. Accepted decisions move to architecture standards or reviews.
P7-A reconciles the owner-archive policy through
`retention_authority.json`: the accepted Cordis history is the sole registered
owner-local archive, while every other archive path remains forbidden. Retired
material outside that route uses the owner ledger and Git history. The active
directory remains a current execution surface, not an append-only evidence
store. The first two P7-B contained retirements are recorded in [the P7-B
evidence packet](evidence/p7b_zero_inventory_retirement_20260924.md); provider
and production probes are post-acceptance governance items.
