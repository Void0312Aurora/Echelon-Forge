# CSG Stage and Evidence Standard

Language: English (`csg_stage_and_evidence.md`) | [简体中文](csg_stage_and_evidence.zh.md)

Document kind: `standard`
Lifecycle: `maintained`
Canonical: `docs/domains/naval/standards/csg_stage_and_evidence.md`
Owner: `domains/naval`
Last verified: `2026-12-08`

## Purpose

This standard records the maintained CSG stage boundaries and the evidence
required before a stage claim is raised. It separates executable runtime
closure from platform metadata, historical planning records, and diagnostics.

The current development baseline is `main@5e7d0306c` and the isolated follow-on
branch is `work/csg-s2-aaw`.

## Evidence rules

A stage claim requires all of the following:

1. the named and mirror variants, when the stage defines both, run on the maintained runtime;
2. focused tests cover every mechanism introduced by the stage;
3. the scenario uses the declared CPU canonical path and fixed-step settings;
4. replay or event evidence is deterministic for the declared seed;
5. every named-platform parameter carries provenance and a claim ceiling;
6. lower-stage contracts remain green;
7. metadata, adapter, diagnostic, and executable-mechanism evidence are labelled separately.

A database field, OOB row, replay projection, or scripted adapter does not by
itself prove a weapon, sensor, carrier-aviation, or learned-policy mechanism.

## Maintained stage matrix

| Stage | Claim ceiling | Maintained evidence | Boundary |
| --- | --- | --- | --- |
| CSG-S0 | G0 | group composition, geodetic placement, hull identity, embarked inventory, agent-free deterministic replay | aircraft inventory is not a live flight deck; OOB remains research-grade/non-authoritative |
| CSG-S1 | G1-G2 | bounded surface transit, guide waypoints, escort station offsets, settling/stop, replay/live spectator equality | submarines remain at S0 behavior; air wing remains stowed; no combat authority |
| N4 station/screen | bounded tasking gate | `naval_station3`, `naval_screen_station_v1`, contact/report-chain, assignment, ROE and station geometry | scripted/diagnostic policy surface; no weapon, damage, kill, or learned-policy claim |
| CSG-S2-A/AAW | provisional G3-A | one HVU, one DDG, inbound air/missile targets; real contact/track, authority, mission release, launch/effect, damage and deterministic replay; bounded CEC-like shared-track relay; bounded ASuW (`35`), ASW torpedo (`37`), and single-helo sortie/turnaround substrate gates | local causal AAW slice, one-hop shared-track cueing, and isolated single-pulse ASuW/ASW/helo substrate gates; full multi-platform CSG-S3 closed loops (group arbitration, multi-aircraft carrier deck cycles, damage-driven reconstitution, calibrated EW/lethality, RL training) remain outside the claim ceiling |

`CSG-S2-A/AAW` is the current development label for the DDG/HVU combat
vertical slice. Historical archive documents also used `S2-A` for carrier
deck-cycle planning; that historical label is not evidence that deck-cycle
runtime exists.

## Current stage evidence

### S0

- [CSG S0 named scenario](../../../../scenarios/naval/csg/csg_s0_ford_vs_fujian_named_v1.json)
- [CSG S0 mirror scenario](../../../../scenarios/naval/csg/csg_s0_ford_mirror_v1.json)
- [CSG composition test](../../../../tests/scenario/test_csg_group_composition.py)
- S0 composition and replay contracts in `tests/smoke/ci_contract_suite.json`

### S1

- [CSG S1 named scenario](../../../../scenarios/naval/csg/csg_s1_ford_vs_fujian_named_v1.json)
- [CSG S1 transit controller](../../../../python/scenario/runtime/csg_transit.py)
- [CSG S1 transit test](../../../../tests/scenario/test_csg_surface_transit.py)
- [CSG replay runtime](../../../../python/scenario/runtime/csg_replay.py)
- [CSG replay profile test](../../../../tests/viz/test_csg_replay_profiles.py)

S1 is a long-running/nightly surface-transit surface. Its Python tests are
listed in `tests/smoke/ci_naval_long_suite.json` and executed by the coverage
nightly workflow; they are intentionally separate from the short release
smoke lane.

### N4

- [Naval observation contract](observation_contract.md)
- [Naval station policy surface test](../../../../tests/runtime/naval/test_naval_station_policy_surface.py)
- [Naval scripted execution test](../../../../tests/runtime/naval/test_naval_scripted_execution.py)
- [Naval station evaluator](../../../../tools/eval/naval_station_policy_eval.py)

### S2-A/AAW initial slice

- [S2-A scenario metadata](../../../../scenarios/naval/csg/csg_s2_a_aaw_ciws_v1.json)
- [S2-A native probe](../../../../python/scenario/runtime/csg_s2_aaw.py)
- [S2-A scenario test](../../../../tests/scenario/test_csg_s2_aaw.py)
- [S2-A contract](../../../../tests/contracts/unit/naval/csg/csg_s2_a_aaw_ciws_v1.json)
- [CEC-like shared-track relay test](../../../../tests/runtime/naval/test_naval_cec_track_relay.py)
- Area-AAW mission code `36` selects a tactically usable hostile air/missile
  track with a current contact or a fresh DataLink/Fused shared track, then
  routes through `NavalMissionWeaponRelease` to the real VLS-SAM launch path.
  The release service remains the sole owner of VLS mount consumption; command
  `34` remains the direct CIWS fallback seam.
- The focused `NavalCecLikeTrackRelayTests` fixture proves one-hop Blue DDG
  shared-track relay: a sensor DDG reports a confirmed tactical inbound missile
  track to a second DDG that has no local contact, and an explicit ROE/authority
  mission pulse consumes one VLS round on the remote shooter. Negative gates cover
  stale/advisory tracks, wrong authority, hold/no-authorization ROE, empty or
  cooling mounts, and out-of-range links. Same-seed replay preserves report
  timing, track identity/source/usability, and mount counts. Area-AAW automatic
  assignment now ranks eligible tactical hostile tracks by threat band, then
  confidence, range, quality, and stable track id; explicit assignments retain
  precedence and are rejected when their requested track is absent, stale,
  friendly, or type-incompatible rather than silently retasked. A bounded
  multi-tick trace also reaches native nearest-approach, fuze, effects, and
  damage-report events on the miss-through branch while preserving shooter
  survival; this is outcome/evidence closure, not an intercept-probability or
  calibrated remote-engagement claim.
  This is CEC-like/shared-track substrate evidence only: it does not claim a
  general CEC model, authenticated network, multi-shooter arbitration, waveform
  fidelity, or operational remote-engagement calibration. MissionCommand weapon
  release is a bounded pulse: a successful release is latched until a fresh
  command is delivered, preventing repeated launches from a persistent active
  command while permitting an explicit re-arm pulse. CommandLink latency is
  applied before the pulse reaches the Naval projection; a dropped command
  leaves weapon inventory unchanged and does not create a release. Area-AAW
  VLS selection now skips ready layers whose authored engagement range cannot
  reach the tactical track; authored mount order remains the deterministic
  layer priority, while non-Area-AAW legacy missile paths retain prior mount
  selection behavior. Focused evidence covers both the short-range-first
  fallback to a later VLS layer and the all-layers-out-of-range rejection path.
  A VLS release also carries the authored seeker lock range, guidance cadence,
  and terminal-seeker runtime state into the launched native missile entity.
  The same native launch exposes the resolved fuze trigger radius/reliability,
  fuze type, and warhead damage scalar for downstream lethality evidence. Naval
  hulls without an authored `ew_suite_ref` retain an uninstalled jammer, so an
  ECM cockpit command remains inert rather than inventing ship EW capability.
  Surface-engage mission code 35 now follows the same tactical-track scheduler:
  a hostile surface track and explicit authority pulse consume one authored
  deck-gun mount and emit a native `naval:deck_gun` launch event. Submarine
  ASW command code 37 now admits a hostile submarine tactical track through the
  same scheduler and consumes an authored `torpedo` mount, projecting a native
  `naval:torpedo` release path. Carrier embarked-air operations now enforce
  authored sortie budget, launch interval, recovery interval, and turnaround
  gates while preserving the existing helo launch/relay/recovery loop.

### S2-A/AAW entry criteria

The first combat slice must produce an auditable chain:

```text
contact/track
  -> report and assignment
  -> ROE and engagement authority
  -> MissionCommand pulse
  -> NavalMissionWeaponRelease
  -> actual launch/intercept effect
  -> target or defender damage
  -> deterministic replay and termination reason
```

The maintained S2-A behavior check covers release gates, accepted CIWS
intercept, a bounded two-inbound raid, one deterministic miss followed by native
leaker damage, same-seed replay, and a focused VLS-SAM mission-command release
probe. The VLS probe establishes command-to-launch and mount-consumption closure.
The multi-tick VLS trace additionally records shared seeker/guidance and
proximity state across the release, with same-seed trajectory-state replay. The
leaker path now audits the native damage chain
`nearest_approach -> fuze_evaluation -> proximity_effect -> damage_report`,
including effect/report linkage and terminal-track detection. A native-only
Naval-tagged EW slice also exercises `naval:vls_sam` launch selection, an
explicit radar seeker tuning overlay, target-owned chaff admission inside the
resolution cell, deterministic seeker target switching, and the invariant that
an acquired decoy is not a fuze/damage target. The DDG database still has no
asserted EW suite/countermeasure inventory; the test therefore uses a focused
runtime tuning fixture rather than claiming ship authoring. These remain
cross-domain substrate evidence rather than authoritative Naval calibration;
the damage scalar, decoy discrimination, and ship consequence are engineering
assumptions. This does not raise the claim to a full layered raid,
authoritative seeker/fuze/EW performance, or full multi-platform CSG-S3
closed-loop ASuW, ASW, and carrier-air operations, which remain outside the
current claim ceiling.

## Historical references

The retired active-package records remain in the archive refs created on
2026-12-04:

- `archive/naval-csg-s1-20261204`
- `archive/naval-mechanisms-20261204`
- `archive/pr86-ci-20261001-20261204`
- `archive/pr87-ci-20261001-20261204`

They are provenance and planning evidence, not current runtime ownership. The
main branch's slim living docs are authoritative for current behavior.
