# ADR: layered simulation failure domains and recovery

Language:
- English canonical: `simulation_failure_domain_adr.md`
- Chinese companion: [simulation_failure_domain_adr.zh.md](simulation_failure_domain_adr.zh.md)

Document kind: `standard`
Lifecycle: `proposed`
Canonical: `docs/architecture/standards/simulation_failure_domain_adr.md`
Owner: `architecture/failure-contracts`
Last verified: `2026-12-03`

**Status:** proposed contract; no new host, transaction engine or production
cutover is authorized. The bounded native #210 owner repair is integrated into
`main` by PR #278 and re-verified on the maintained CPU/facade stack (PRs #319,
#329, #330, and post-stack facade-caller consolidation); multi-process
supervisor isolation, per-world commit truth, rollback, and transactional
semantics remain explicitly deferred unless motivated by a measured
availability fault model.

## Decision

Use a layered outcome vocabulary that distinguishes admission, mechanism/stage,
single-world, batch and host/process failures. Each layer reports observed
facts, while native world/ECS truth remains authoritative for state validity.
Facade and Python translate the outcome and must not infer rollback from an
exception.

The target CPU/facade policy is fail-closed: preflight rejection has no
publication; a mid-step or worker fault creates an explicit generation fence
and an unknown/untrusted state unless reliable per-world evidence exists;
callers may not transparently retry. Reset/recreate is explicit and is the
only default recovery for unknown mutation. Read-only operations, idempotent
setup, reset, irreversible step and issued command have separate retry rules.
The bounded native #210 owner repair exercises that target for the tested
`WorldBatchRuntime` path on `main`. The broader production path remains an open
integration gate because supervisor isolation, per-world commit truth, rollback,
and transactional semantics are not established by this repair.

## Current state and transition matrix

The following matrix separates observed branch evidence from the proposed
contract. It does not infer a state transition from an exception alone.

| State | Observed meaning | Allowed operations | Evidence required to leave the state |
| --- | --- | --- | --- |
| `healthy` | The generation has no recorded failure fence | Admitted setup, step, read-only export and reset according to the owning API | Successful operation or successful reset evidence |
| `failed/untrusted` | A preflight-safe failure, worker fault or post-mutation uncertainty has been recorded; rollback is not implied | Diagnostics and an explicit reset/recreate; no mutating retry or synchronized-success export | A successful reset/recreate that reinitializes the complete expected world scope |
| `failed/host-recreate-required` | A running Flecs callback left readonly/defer scopes unfinished | Diagnostics and host retirement; reset, step and synchronized exports remain fenced | A separate replacement host initializes and successfully runs a fresh native batch |
| `healthy` after reset | A new usable generation was initialized | Normal operations for the new generation | Reset result plus native state/setup evidence; this is not proof of rollback |

The current branch proves native-issued generation identity, the reset path for
tested setup/launch faults, and terminal host recreation for an injected running
system exception. Bounded subprocess controls observe fatal exit and kill/reap a
nonterminating callback, followed by successful replacement-host startup. They
do not establish production supervisor isolation, reliable per-world commit,
rollback, cancellation or safe teardown of an interrupted Flecs world.

## Outcome contract

An outcome records operation/generation identity, layer and failure class,
affected world/stage, pre/post-publication certainty, completion state
(`completed`, `failed`, `skipped`, `unknown`), evidence references and permitted
recovery. A partial batch is never reported as synchronized success. A caught
exception does not imply an unmodified batch; `abort`, deadlock and blocked
native code are outside same-process recovery claims and require bounded
subprocess/supervisor qualification.

Mechanism composition reuses this taxonomy for child effects and unknown state;
it does not add a second scheduler or ledger. Existing #209 and #210 retain
their implementation ownership. Existing RunReceipt/evidence and the
resolved-experiment projection (#239) remain evidence authorities.

## Proof gates

Qualification must inject preflight rejection, a mid-step fault and a worker
task exception in serial and parallel 3–4-world batches, record generation and
state evidence, and verify no transparent retry. Dangerous nontermination or
process-fatal controls run only in bounded subprocesses. Candidate host and
CUDA results are reported separately from admitted CPU/facade guarantees.

## Option comparison and implementation checkpoint

| Option | Disposition in this proposed ADR |
| --- | --- |
| Batch-wide fail-stop fence | proposed baseline policy; reuse the native #210 owner and require explicit recovery |
| Per-world outcomes and quarantine | held until native publication evidence can reliably distinguish each world |
| Transactional rollback of all effects | held; no current proof of atomic rollback |

The public `BatchOperationOutcome` constructor requires non-empty expected-world
evidence and exact index coverage for every `completed` result; the default empty
scope cannot be used to bypass that invariant. Skipped/unknown outcomes cannot
masquerade as completion, and aggregate faults project all affected
worlds as unknown without inferring rollback from clocks. The #210 owner repair
from PR #230 was historically ported onto the qualification branch's interfaces,
including the new composition-evidence export guard, and is now integrated on
`main` through PR #278. See the existing
[WorldBatch failure contract](world_batch_failure_contract.md).

Native 3/4-world serial/parallel proofs exercise mixed world advancement, a setup
exception after timestep mutation, guarded exports/retry, invalid recovery input
and explicit reset. Python and the maintained facade consume the same local
native fence, now integrated on `main`. All-unknown aggregate evidence reports
`failed` with explicit reset/recreate required; it does not claim known per-world
commit status. The mechanism child
fault proof separately observes state mutation without outer packet publication.
The maintained `RuntimeFacade` now exposes the immutable
`batch_failure_status()` snapshot from its native backend. The CPU backend
projects the exact `WorldBatchRuntime` health, generation, host-recreate and
reason fields; candidate backends report only their own bounded facts. The
Python qualification adapter prefers this snapshot and keeps the four native
getters only as a compatibility path for raw `WorldBatchRuntime` callers. It
rejects a healthy runtime and never invents a reset result; generation identity
continues to come from the native owner. A separate `project_host_fault` projection accepts an
independent process-survival observation and emits a host-domain failed outcome
with all affected worlds unknown and generation termination required; it does
not claim to provide the supervisor or isolate a blocked native call.
The native batch proof also injects a worker-launch failure and checks that joined
workers, guarded exports, failed recovery and explicit reset remain fail-closed.
The bounded #210 implementation acceptance is recorded in the
[WorldBatch failure contract](world_batch_failure_contract.md); the broader #251
ADR and production supervision scope remain open. The running-system probe
mutates native ECS state before throwing; it verifies that unfinished pipeline
scopes reject reset and raw step, while the batch owner reports
`batch_requires_host_recreate()`. Python translates that native decision into
`terminate_generation`. Dangerous controls run only in disposable subprocesses;
the damaged exception-test process exits without claiming safe Flecs teardown.

See [qualification evidence and remaining gates](../work/issues/rfc_qualified_composition_implementation.md).

## Maintained mutating entrypoint trace (single native failure authority)

All maintained CPU/facade mutating callers now read the single native-owned
`RuntimeBatchFailureStatus` snapshot (`healthy`, `generation`,
`requires_host_recreate`, `failure_reason`) rather than inventing recovery
decisions in Python:

| Surface | Module / owner | Mutating entrypoints | Failure status & recovery behavior |
| --- | --- | --- | --- |
| Native batch owner | `src/core/engine/world_batch_runtime.cpp` | `apply_world_setup*`, `step_batch`, `reset_batch`, `resize` | Owns generation counter, unhealthy fence, and unfinished-pipeline `requires_host_recreate` latch; preflight validation errors do not poison the batch |
| Maintained C++ facade & bindings | `src/runtime/facade/runtime_facade_config.cpp`, `src/interfaces/python/bindings_runtime_facade.cpp` | `apply_world_setup`, `apply_world_layout`, `step_batch`, `run_window`, `reset_batch` | Exposes one immutable `batch_failure_status()` snapshot; guards synchronized exports and composition evidence while unhealthy |
| Facade adapter | `python/rl/runtime/world_batch/adapter.py` (`RuntimeFacadeAdapter`) | `apply_world_setup`, `apply_world_layout`, `step_batch`, `run_maintained_window`, `reset_batch` | Exposes `batch_failure_status()` even when rollout admission is revoked; clears cached layouts/timesteps only after native `reset_batch()` succeeds |
| Standard RL VecEnv | `python/rl/runtime/world_batch/vec_env.py` (`WorldBatchVecEnv`) | `step_async`/`step_wait`, `reset` | Exposes `batch_failure_status()` and `projection_requires_reset`; clears `_actions` in `finally`; refuses in-process `reset()` if `requires_host_recreate`; runs `reset_batch(seeds)` before setup when unhealthy |
| Cooperative RL VecEnv | `python/rl/runtime/cooperative_world_batch_vec_env.py` (`CooperativeWorldBatchVecEnv`) | `step_async`/`step_wait`, `reset` | Same single-authority contract: exposes `batch_failure_status()` and `projection_requires_reset`, clears `_actions` in `finally`, fences incomplete Python publication, refuses in-process `reset()` when `requires_host_recreate`, and recovers unhealthy generations via `_runtime_adapter.reset_batch(world_seeds)` |
| Direct simulation backend | `python/simulation/facade_batch.py` (`FacadeBatchBackend`) | `reset`, `step`, `apply_world_setup`, `submit_*`, `apply_launch_requests` | Exposes `batch_failure_status()`; preflight input errors preserve healthy readiness; mutating/snapshot faults clear `_ready = False`; `reset()` refuses `requires_host_recreate` and recovers unhealthy generations via `facade.reset_batch(BatchResetRequest)` |
| Single-world / Leader runtime wrappers | `python/rl/runtime/world_batch/runtime_access.py`, `single_world_batch_runtime.py`, `leader_world_batch_runtime.py`, `leader_batched_vec_env.py` | `reset`, `step`, `reset_indices`, `step_indices` | Expose `batch_failure_status()` delegating to `WorldBatchVecEnv`; `SingleWorldBatchExecutionRuntimeHandle.reset()` routes unhealthy/incomplete 1-world batches through `WorldBatchVecEnv.reset()` so `requires_host_recreate` and `reset_batch` are enforced |
| Experiment runtime backend | `python/experiment/runtime_facade_backend.py` (`RuntimeFacadeCandidateBackend`) | `step`, `fork_branch`, `step_branch` | Exposes `batch_failure_status()` pass-through to the underlying maintained runtime |
| Python outcome projector | `python/tasking_contracts/failure_domains.py` (`project_native_batch_fault`, `project_host_fault`) | Read-only translation only (no mutation/reset methods) | Prefers `batch_failure_status()`, preserves all-unknown per-world state, maps `requires_host_recreate=True` to `terminate_generation`, and rejects healthy runtimes or mismatched generation references |

## Raw escape-hatch & candidate-host state-model inventory

| Symbol / surface | Location | Scope | Disposition & proof |
| --- | --- | --- | --- |
| `WorldBatchRuntime::world_raw_quarantine()` | `src/core/engine/world_batch_runtime.h` | Diagnostic/test-only raw kernel access | **Retained strictly in diagnostic/test scope**; zero maintained non-test Python callers enforced by `tests/architecture/runtime_facade/test_runtime_escape_hatches.py` (and `python/scenario/runtime/world_setup.py` checks the attribute solely to fail-closed reject raw runtimes) |
| `LegacyNativeBatchHealth` (`batch_healthy`, `batch_failure_reason`, `batch_generation`, `batch_requires_host_recreate`) | `python/tasking_contracts/failure_domains.py` | Raw `WorldBatchRuntime` diagnostic compatibility | **Kept narrow & unexported from `__all__`**; zero maintained production callers (only raw `WorldBatchRuntime` unit/qualification tests); `NativeBatchHealth` (`batch_failure_status()`) is the primary maintained contract |
| `RuntimeHostState`, `RuntimeSlotState`, `RuntimeStateOwnerImportTransactionPhase` | `src/runtime/host/runtime_host_candidate.h`, `runtime_state_transfer_candidate.h` | Dark/shadow candidate host & state-transfer qualification | **Candidate-only, kept separate from production**; never equated to CPU/facade recovery guarantees |
| `CudaWorldStoreState`, `WindowState`, `ReplayRunStatus` | `src/runtime/facade/internal/cuda_resident/`, `src/runtime/contracts/cuda_resident_replay_contract.h` | Experimental CUDA-resident candidate backend | **Candidate-only, kept separate from production**; `CudaResidentBackend::batch_failure_status()` reports only its own bounded status |

## Overhead bound, rollback policy & deferred supervision scope

- **Steady-state overhead:** Healthy `step()` / `step_wait()` calls add zero extra native C++ crossings; `batch_failure_status()` is a single cheap struct read performed once per `reset()` (and on caller diagnostic inspection), and `_require_complete_projection()` is an in-memory Python `None` check.
- **Reversible migration / rollback:** All wrapper guards operate purely on top of the existing `RuntimeFacade::batch_failure_status()` and `reset_batch()` ABI without altering successful-step observation, reward, or binary receipt layouts. Rolling back a wrapper guard requires reverting only that Python adapter file while keeping native #210 fencing intact.
- **Deferred non-goals (Post-stack gate #4):** Out-of-process supervision, per-world commit certificates, and universal cross-world transaction rollback remain intentionally unbuilt until a concrete deployment availability fault model demonstrates they are needed. Lifecycle remains `proposed` for the broader multi-process supervision scope, while the maintained CPU/facade single-authority failure contract is implemented and verified on `main`.
