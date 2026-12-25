# RFC #636 — authoritative World step position: owner migration and acceptance

中文：[权威 World 步位置：所有者迁移及验收](rfc636_authoritative_world_step_design.zh.md).

**Status: HELD; owner-step foundation implemented, complete migration and qualification pending.**
The [selected Dynamics/time contract](../../../../echelon_forge_sdk/contracts/consumer_time.md)
reads actual ordinary-room elapsed World time but deliberately leaves
v1 world_step_index unavailable; its separately negotiated v2 projection reads the optional actual owner count. The full #636 WP2/WP3/WP6/WP7 requirements,
including general authoritative time, step, barrier and window coordination,
remain unchanged. This note specifies the Native prerequisite for one gate.

## Why the existing positions are not interchangeable

| Existing owner/path | Evidence and limitation |
| --- | --- |
| [SimulationKernel reset/step](../../../../src/core/engine/simulation_kernel.cpp) | The actual methods call ecs.progress and ecs_reset_clock, guard active/unfinished state and check reference failure before/after advancement. Vendored Flecs resets elapsed time, **not** its lifetime frame_count_total; lifetime frames are not episode steps. |
| [Exact-stage/replay](../../../../src/core/engine/exact_stage_inventory.cpp) | Direct stages, manual frame begin/end and replay-time restoration can mutate or advance Flecs frames without equivalent full World progression. The ordinary-room reference profile does not admit these development routes. |
| [Flecs CPU backend](../../../../src/runtime/facade/internal/flecs_cpu_backend.cpp) | native_step_sequences_ increments only after successful whole-batch advance and resets only on explicit backend reset, not batch setup or single-World layout setup. It cannot represent isolated/selected steps or partial native advancement on failed dispatch. |
| [World batch runtime](../../../../src/core/engine/world_batch_runtime.cpp) | Batch, selected and isolated steps converge at SimulationKernel::step; setup/layout and explicit resets converge at SimulationKernel::reset. A failed batch forbids implicit continuation; isolated recovery does not imply batch recovery. |
| [Native state codec](../../../../src/core/engine/native_world_state_codec.cpp) | clock.v2/v3 serialize **caller-supplied** step and barrier positions. Clock restore sets elapsed, cadence and (v3) frame count, not an actual committed-step owner. World restore retires the owner incarnation independently of clock restore. Reference-room full state transfer is not admitted. |
| [Snapshot/branch owner](../../../../src/runtime/facade/runtime_facade_native_owner.cpp) | Branches retain a separate step value; legacy snapshot facts set event_cursor = step, and branch clock serialization uses step + 1 as a local barrier placeholder. Neither is reliable event or scheduler/barrier evidence. |

A room's publication index is local to the entity and can start at zero
after its World has advanced. Publication index, elapsed/cadence quotient,
lifetime frame, branch-local step, window, input acceptance and barrier are
separate facts. Do not infer one from another.

## Dependency-ordered implementation

1. **Native step owner.** Define one generation-bound count of committed,
   complete maintained fixed-step World advances in an episode lineage,
   not method calls or ECS frames. Keep it on the actual kernel under its
   existing composition operation. Initialize zero only on a completed
   genuine reset; invalidate evidence before potentially failing reset
   mutations. Check exhaustion before effects; increment once only after
   the complete step pipeline and reference/boundary checks succeed.
   Partial, unknown or unsuccessful advancement invalidates the evidence
   rather than reporting a stale index, claiming rollback, or inventing a
   step. Preserve existing failure semantics. Manual trace/direct/raw/replay
   and individual state replacements require explicit step admission or
   invalidation. All current core batch/selected/isolated paths must use
   the same owner truth. Shutdown or missing owner refuses.
2. **Exact lifecycle and codec admission.** Extend the existing clock
   serialization through a reviewed, versioned, actual owner-derived step
   field and restore transaction/identity boundary. Legacy v2/v3 remains
   compatible where existing transfer admits it, but cannot by itself
   certify the new position: require verified metadata or leave it
   unavailable. Standalone clock/world changes without provenance,
   including clock-only restore, cannot recertify the count. A coherent
   admitted clone inherits the source lineage's position under a **new**
   exact World owner and then independently advances. Reset creates a new
   episode at zero. Malformed, partial or unqualified restoration must not
   certify a count.
3. **Close ownership migration.** Move maintained backend snapshot and
   branch consumers to the one actual owner, reconcile detached legacy
   facts, and retire duplicate internal counters once no legitimate
   consumers require them. Preserve independent branch horizon and
   transfer restrictions. Do not change event_cursor or barrier semantics
   under the guise of step migration; reliable events and Window
   Coordinator require separate actual owner commit facts.
4. **Consumer admission.** Expose only exact current RuntimeWorldRef-
   generation or independently selected ordinary-room/source/publication,
   with provider, pipeline/owner health, lifecycle and count-validity
   checks. No raw ECS or arbitrary scheduling operation. Unknown providers
   refuse and unqualified detached step remains None. Restrictive
   MechanismReferenceV1 ordinary rooms may be separately qualified without
   claiming general transfer, all-provider or barrier parity. Unified
   owner/codec migration and applicable acceptance must precede declaring
   a new general World-step capability supported.

## Current owner foundation

The kernel now retains an optional committed World-step index under its
existing composition operation. A complete reset with no outstanding raw
Flecs lease establishes zero; a normal complete successful full step advances
a valid lineage once. The previous index is unavailable during an effect and
is retired on failed/uncertain progress, unqualified raw or manual-stage
access, standalone replay-time change and actual legacy World/clock/RNG/settings restore.
Flecs const-world leases are not inherently mutation-proof, so any public
raw lease conservatively retires that episode's count. A retained lease
prevents certifying a reentrant reset. The batch helper uses the existing
failure fence; selected ordinary-room Native access requires the same exact
generation-bearing source/publication guard as elapsed time, not an inferred
index. The existing SDK v1 time route still reports None. The separately negotiated
v2 read-only route projects only this exact selected Native owner count.

The maintained in-process native clone now uses one four-shard transaction
owned by `NativeWorldStateCodec`: capture actual source lineage and
incarnation, canonical World/RNG/clock/settings, then restore and re-export
all shards and verify the projected composition on a newly restored child
incarnation. The codec's existing canonical logical identities provide the
source/child entity remap; the clone no longer exposes raw Flecs leases for
name mapping. Only the complete verified owner transaction may transfer a
known position; absent source evidence remains absent across the clone.
A separate legacy supplied step/barrier is preserved by the existing
clock codec but cannot certify count. Unsupported transfer profiles refuse
before capture and failed admitted World serialization retires uncertain
source evidence. The ordinary-room reference profile still does not admit
Native state transfer. A neutral empty-input branch advances independently
without exposing a raw lease; nonempty branch/compatibility reads that
still expose raw capability remain unqualified.

This is not the unified migration: legacy snapshot/branch step counters,
event and barrier fields remain distinct and unchanged; portable versioned
owner-derived state-transfer metadata and cross-process admission,
remaining trusted owner reads, general provider/time/visibility,
and the original complete acceptance remain HELD. No new general SDK
capability is advertised.

## Actual acceptance gates (all remain applicable)

| Layer | Required evidence |
| --- | --- |
| Kernel | Construction/reset valid zero under new exact identity; complete steps increment once through varying cadence; invalid preflight, cancel and read-only operations do not advance; injection of failure/partial effect gives no certifiable position; exhaustion refuses before effect. |
| Batch lifecycle | Setup after progression resets every recreated episode; single layout/reset affects only its World; selected/isolated/full-batch routes advance actual targets, not siblings; failed batch access refuses, explicit healthy sibling recovery separately tested; resize shrink/re-add rejects old generation while retained Worlds keep positions. |
| Source vs World | Spawn an actual neutral room after earlier core World steps; room publication zero with nonzero World position. No reconstruction from publication or cadence. |
| Transfer | Actual owner-derived codec round-trips position with new target owner through clone/checkpoint/branch/fork and independent advancement; old legitimate bytes cannot accidentally certify supplied sequences; malformed/partial restore and standalone clock/replay invalidate or unqualify count; stale owner refused on replacement. |
| Consumer | Exact current source and expected publication; duplicate/no-effect cancel; stale/foreign/generation, closed/failure/unknown provider refusals; elapsed and step separate; installed dual-package probe exercises declared route with rebuilt Native binary. |

Use actual C++/binding owner entry points and existing failure injection,
not a Python substitute. Re-run native transfer, branch and batch recovery,
architecture/compatibility gates, installed dual-package acceptance and
applicable provider/platform qualification. A local selected fixture cannot
close the full WP2/WP3/WP6/WP7 scope.
