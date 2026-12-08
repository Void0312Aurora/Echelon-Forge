# CSG-S3 Iterative Roadmap

Document kind: `roadmap`
Lifecycle: `planned`
Owner: `domains/naval`
Baseline: CSG-S1/S2 bounded acceptance

## 1. Purpose and scope

CSG-S1 and CSG-S2 establish surface transit, local AAW, bounded shared-track cueing,
ASuW/ASW/EW/carrier-air substrate, commander/RL seams, and deterministic replay.
CSG-S3 advances that baseline from isolated or bounded vertical slices to a
multi-platform, multi-threat, continuously replanned CSG tactical loop.

This roadmap deliberately separates executable runtime evidence from platform
metadata, scripted adapters, and calibration assumptions. It does not claim
operational effectiveness, waveform fidelity, full CEC authentication, full
carrier air-wing scale, or large-scale RL training.

The previous outline called this a nine-stage plan while numbering S3-0 through
S3-9. To remove ambiguity, this roadmap treats S3-0 as the foundation gate and
S3-1 through S3-9 as the nine capability gates: ten gates in total.

## 2. Global execution rule

Each gate is completed through the same iteration:

1. Freeze the contract and minimum scenario.
2. Implement the smallest native/runtime slice.
3. Add focused positive and negative tests only for affected mechanisms.
4. Produce deterministic event and replay evidence.
5. Add or update the visualization/replay projection when the gate changes it.
6. Run the gate suite plus all lower-gate regressions.
7. Record evidence, limitations, claim ceiling, and unresolved risks.
8. Re-plan the next gate from actual runtime feedback.

A gate is not complete from JSON metadata, an adapter, a database field, or a
passing unit test that does not exercise the native mechanism.

## 3. Dependency graph

```text
S3-0 foundation and evidence
  |
  v
S3-1 shared tactical picture and target assignment
  |
  +--> S3-2 multi-target layered AAW
  +--> S3-3 ASuW formation employment
  +--> S3-4 ASW formation coordination
  +--> S3-5 EW/decoy soft-kill closure
  +--> S3-6 carrier-air task cycle
          |
          +--> S3-7 damage degradation and formation reconstitution
                         |
                         v
                  S3-8 commander/RL closed loop
                         |
                         v
                  S3-9 unified S3 acceptance
```

S3-2 through S3-6 may proceed in parallel after S3-1, but S3-7 must consume
real outputs from at least the AAW, ASuW/ASW, and carrier-air paths. S3-8 must
consume the native scheduler and degraded-capability state rather than bypassing
them.

## 4. Gate matrix

| Gate | Capability | Minimum runtime outcome | Primary evidence | Exit claim |
| --- | --- | --- | --- | --- |
| S3-0 | Build, event, replay, visualization freeze | Reproducible artifact and unified event stream | environment probe, event digest, replay equality | infrastructure ready |
| S3-1 | Shared tactical picture and assignment | 2+ blue shooters maintain 3+ threats and deterministic ownership | track/relay/fusion/assignment events | bounded multi-ship coordination |
| S3-2 | Layered AAW | Multi-target VLS/mid/CIWS/soft-kill transitions with leaker consequence | per-target defense chain | bounded layered defense |
| S3-3 | ASuW formation employment | Multiple surface shooters assign and engage without collapsing screen | assignment, release, re-station events | bounded cooperative ASuW |
| S3-4 | ASW formation coordination | Multi-platform submarine track, shooter selection, torpedo/reacquire path | sonar/fusion/torpedo/screen events | bounded cooperative ASW |
| S3-5 | EW/decoy soft kill | Jammer/ECM/decoy changes track or seeker outcome and is replayed | EW/seeker/decoy evidence | bounded non-calibrated EW |
| S3-6 | Carrier-air task cycle | Multiple roles execute at least two launch/recovery cycles with deck gates | sortie/deck/turnaround events | bounded multi-sortie carrier air |
| S3-7 | Damage degradation/reconstitution | System damage changes capabilities and causes task reassignment/reformation | damage-to-capability causal chain | bounded degraded CSG behavior |
| S3-8 | Commander/RL closed loop | Intent -> task -> MissionCommand -> scheduler -> native effect | authority/action/decision trace | bounded policy-controlled CSG |
| S3-9 | Unified S3 acceptance | All prior domains run together with deterministic replay | persisted acceptance artifact | bounded integrated S3 |

The proposed S3 claim ceiling is provisional and must be raised only after the
corresponding evidence passes. No gate raises a calibration or operational
-effectiveness claim.

## 5. Detailed gate plans

### S3-0 — Foundation and evidence freeze

**Scope**

- Pin the supported Python/runtime build and `CMO_BUILD_DIR`.
- Add a startup compatibility probe for Python version, `ef_py` path, binding
  symbols, and required packages.
- Define versioned event envelopes and stable event IDs.
- Define frame digest plus event digest canonicalization.
- Extend the acceptance artifact to contain units, tracks, assignments, events,
  effects, damage, sortie state, commander/RL state, and limitations.
- Add a Unified S2 profile/replay smoke test and stale-overlay reset check.
- Freeze the S3 seed, timestep, scenario identity, and evidence schema.

**Likely entry points**

- `python/runtime_bootstrap.py`
- `python/testing/naval/csg_s2_acceptance.py`
- `python/scenario/runtime/csg_replay.py`
- `tools/runners/run_csg_s2_acceptance.py`
- `examples/viz/runtime/viz_session.py`
- `examples/viz/web_viz/static/js/store.js`
- `examples/viz/web_viz/static/js/session.js`

**Focused tests/evidence**

- runtime compatibility probe;
- S1/S2 acceptance and replay regression;
- artifact round-trip and digest equality;
- unified profile load/stream test.

**Exit criteria**

- Same seed and action sequence produce equal frame and event digests.
- The artifact can be persisted and reloaded without schema loss.
- S1/S2 gates remain green.
- Unsupported/deferred claims are explicit in the artifact.

**Risks**

- Mixing Python 3.13/3.14 extension artifacts;
- changing event ordering without digest/version changes;
- broad test collection importing unrelated optional dependencies.

### S3-1 — Shared tactical picture and target assignment

**Scope**

- Track identity, source, freshness, confidence, quality, usability, and
  threat-band fields.
- Multi-sensor fusion and deterministic tie-breaking.
- Relay latency, drop, range, stale-track rejection, and link recovery.
- Threat assessment and explicit assignment owner/reason.
- Assignment release, completion, expiry, shooter loss, and reassignment.
- Prevent duplicate firing unless a policy explicitly requests salvo coverage.

**Likely entry points**

- Naval track/datalink runtime and CEC-like relay implementation;
- `python/testing/naval/csg_s2_acceptance.py`;
- native `NavalMissionWeaponRelease` and tasking/authority DTOs.

**Minimum fixture**

- 1 CVN, 2 DDG, 1 SSN, 1 Growler;
- 3 air/missile tracks, 1 surface track, 1 submarine track;
- at least one delayed and one stale relay.

**Focused tests/evidence**

- fusion/deduplication;
- stale/advisory/invalid-source rejection;
- deterministic assignment and shooter handoff;
- event trace from track to assignment.

**Exit criteria**

- Two or more blue shooters maintain the same tactical picture.
- Three or more simultaneous threats receive deterministic owners.
- At least one assignment changes after a track expires or shooter becomes unavailable.
- Every assignment has an auditable reason and source track.

### S3-2 — Multi-target layered AAW

**Scope**

- VLS/long-range, mid-range, CIWS, and soft-kill scheduling.
- Per-target defense state machine and cross-layer handoff.
- Ammo, readiness, range, cooldown, authority, and duplicate-engagement gates.
- Intercept, miss, decoyed, jammed, lost, and leaker outcomes.
- Leaker-to-HVU/escort damage consequence and reassignment.

**Likely entry points**

- S2 AAW native probe and `NavalMissionWeaponRelease`;
- seeker/guidance/fuze/effects/damage event surfaces;
- shared assignment scheduler from S3-1.

**Minimum fixture**

- 2–3 DDG, 1 CVN, 3–5 inbound targets, one high-priority target, one decoy.

**Exit criteria**

- At least three simultaneous targets are scheduled.
- At least one target crosses defense layers.
- Intercept, miss/leaker, and EW/decoy-influenced outcomes are all observed.
- A leaker changes an actual defender capability or formation decision.
- No duplicate or unauthorized release occurs.

### S3-3 — ASuW formation employment

**Scope**

- Surface track ranking and multi-shooter target allocation.
- Deck gun and anti-ship weapon scheduling.
- High-value target priority and decoy/low-value target handling.
- Post-engagement return to screen station.
- Preserve AAW coverage while assigning ASuW tasks.

**Likely entry points**

- Naval surface-engage command code `35`;
- deck-gun/anti-ship mount release path;
- S1 transit/screen controller;
- S3-1 assignment scheduler.

**Exit criteria**

- Two DDG do not independently duplicate the same target without an explicit
  salvo policy.
- At least one native deck-gun and one authored anti-ship release are observed.
- A destroyed/expired target causes deterministic reassignment.
- At least one escort returns to screen station.
- AAW screen coverage remains within the scenario bound.

### S3-4 — ASW formation coordination

**Scope**

- SSN, DDG, and helo sensor contributions to a shared submarine track.
- Track fusion, loss, reacquisition, and confidence decay.
- ASW shooter selection and torpedo scheduling.
- Post-shot search and screen integrity.

**Likely entry points**

- Naval ASW command code `37`;
- acoustic/sonar track runtime;
- torpedo native release/effects path;
- carrier helo mission/turnaround path.

**Exit criteria**

- Two or more platforms contribute to one submarine track.
- One deterministic shooter assignment and torpedo launch occur.
- At least one track loss or reacquisition path occurs.
- ASW movement does not remove the minimum HVU screen.

### S3-5 — EW, decoy, and soft-kill closure

**Scope**

- Growler stand-off jamming and ship ECM projection.
- Track confidence, seeker lock, terminal guidance, and dropout effects.
- Chaff/decoy admission, target switching, and false-track handling.
- Soft-kill failure handoff to hard-kill layers.
- Keep ship authoring and engineering tuning assumptions distinct.

**Likely entry points**

- native seeker/decoy/warhead test seam;
- jammer projection and EW runtime;
- S3-2 defense scheduler.

**Exit criteria**

- EW on/off produces a measurable, deterministic track or seeker change.
- Dropout, reacquire, and at least one decoy switch are evidenced.
- Decoy engagement produces no platform damage.
- Soft-kill failure enters a hard-kill path.
- No claim of calibrated EW effectiveness is made.

### S3-6 — Carrier-air task cycle

**Scope**

- Multiple embarked roles and sortie queue.
- Launch/recovery intervals, deck occupancy, turnaround, and conflicts.
- CAP, AAW intercept, EW escort, CEC relay, and ASW patrol roles.
- Damage-driven sortie capacity degradation.

**Likely entry points**

- authored carrier sortie budget/launch/recovery runtime;
- mission command and carrier deck state;
- S3-1 task assignment and S3-7 capability state.

**Exit criteria**

- At least two sortie cycles complete.
- At least two aircraft are airborne or queued concurrently.
- Launch/recovery queue and turnaround gates are observed.
- A deck conflict or delay is handled deterministically.
- Carrier damage reduces sortie capacity in a traceable way.

### S3-7 — Damage degradation and formation reconstitution

**Scope**

- Component/system damage for radar, VLS, CIWS, deck, command, datalink,
  propulsion, and sonar.
- GREEN/AMBER/RED/BREAK_CONTACT capability states.
- Capability-aware scheduler filtering.
- Screen radius, speed, sortie capacity, and authority fallback changes.
- Escort takeover, reformation, withdrawal, and recovery.

**Likely entry points**

- native damage report and component consequence path;
- scheduler readiness/capability query;
- S1 screen/transit controller;
- carrier-air and commander state.

**Exit criteria**

- At least one sensor and one weapon system damage change scheduler output.
- HVU damage affects carrier-air or screen behavior.
- Command/datalink damage triggers a documented fallback.
- At least one task is reassigned after damage.
- Damage-to-behavior causality is present in the event artifact.

### S3-8 — Commander and RL closed loop

**Scope**

- Commander intent, zone/task assignment, ROE, authority, and replanning.
- RL observation from shared tactical picture.
- RL action constrained by commander intent and native gates.
- Action, observation, reward, decision, and result digests.
- Fallback when commander or policy output is unavailable.

**Likely entry points**

- cooperative commander/runtime facade;
- `WorldBatchRuntime`/`WorldBatchVecEnv` station path;
- MissionCommand and scheduler;
- shared event/replay artifact.

**Exit criteria**

```text
RL action
 -> commander intent
 -> task assignment
 -> MissionCommand
 -> native scheduler
 -> native effect
```

- RL cannot bypass authority, ROE, ammo, range, cooldown, or capability state.
- Every release is traceable to an intent/rule and assignment.
- Same seed plus same actions produces the same decision and event digest.

### S3-9 — Unified S3 acceptance

**Scope**

- One fixed-step scenario combining S3-1 through S3-8.
- Blue: 1 CVN, 2–3 DDG, 1 SSN, Growler, fighters, relay/AEW, ASW helo.
- Red: 3 air threats, 2 surface threats, 1–2 submarines, decoy/EW contact.
- Bounded timeline with phase markers so each capability has a causal window.
- Persisted acceptance artifact and visualization/replay profile.

**Required evidence**

```text
shared picture
track fusion/relay
assignment
layered AAW
ASuW
ASW
EW/decoy
carrier sortie
damage degradation
commander/RL
frame digest
event digest
```

**Exit criteria**

- Two or more escorts participate in one tactical picture.
- Three or more threats coexist.
- Automatic assignment and reassignment occur.
- At least one defense-layer transition occurs.
- ASuW and ASW coordination both occur.
- EW/decoy changes a weapon-chain result.
- Two carrier-air cycles occur.
- Damage causes capability degradation and replanning.
- Commander/RL path reaches native runtime effects.
- S1/S2 regression remains green.
- Artifact is reproducible and limitations/deferred claims are explicit.

## 6. Iteration and evidence ledger

For every gate, maintain one small evidence record with:

- gate and contract version;
- scenario path and SHA-256;
- build/runtime identity;
- seed, timestep, and max steps;
- focused test commands and results;
- event/frame digest;
- artifact path;
- known warnings and limitations;
- claim ceiling and deferred claims;
- next-gate blockers.

The next gate starts only after its predecessor's exit criteria are met. If a
runtime failure is found, keep the contract and test narrow, fix the affected
component, rerun lower-gate regression, and update this roadmap rather than
silently widening the claim.

## 7. First implementation slice

Begin with S3-0, then the smallest S3-1 vertical slice:

```text
2 DDG + 1 CVN
2 inbound tracks
1 shared relay
1 automatic shooter assignment
1 reassignment after track expiry
1 deterministic event/replay artifact
```

This slice is intentionally smaller than the final S3 scene. It validates the
shared tactical picture and scheduler before parallel ASuW, ASW, EW, and
carrier-air expansion.
