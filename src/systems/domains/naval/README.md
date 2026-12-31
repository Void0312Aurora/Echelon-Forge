# `src/systems/domains/naval` Boundary

`systems/domains/naval` contains the per-tick progression logic for ship,
submarine, and embarked aviation token-level runtime. It consumes
`components/domains/naval/platform`, `components/command`, and foundational
movement components, but does not own mission/tasking orchestration or facades.

This is an active naval runtime slice, not a placeholder. It is still bounded to
platform motion, embarked-air tokens, OTH relay, and naval weapon-release hooks;
tasking/contact evidence is surfaced through contracts/facade packets rather
than owned here as a full N4 mission runtime.

## Allowed

- Updates to ship/submarine motion, heading, speed, and depth.
- Per-frame mutation for naval platforms such as sea-state response, seakeeping, and station keeping.
- Token-level runtime scheduling for launch/recovery of embarked aircraft and OTH relay behavior.
- Naval mission-command weapon-release hooks that call the shared weapon release service.

## Forbidden

- Defining naval platform components or command/tasking DTOs.
- Mission rewards, termination, scenario compilation, or episode transitions.
- Python bindings, facades, training scripts, or multi-world owners.
- Expanding the embarked aviation MVP runtime into a large, unfrozen mission orchestration layer.
- Owning N4 contact evidence, tasking packets, or pre-fire diagnostics exports.

## Current Files

- [ship_motion_system.h](ship_motion_system.h)
  - Declares ship motion and its native lifecycle fence; the implementation is
    [ship_motion_system.cpp](ship_motion_system.cpp). It updates speed, heading,
    sea-state drag and station keeping through private per-invocation candidates.
- [submarine_motion_system.h](submarine_motion_system.h)
  - Declares submarine motion and its native lifecycle fence, implemented in
    [submarine_motion_system.cpp](submarine_motion_system.cpp). Updates speed,
    heading and depth through population-private candidates. An entity may
    attach `SubmarineBathymetryPolicy` to opt into the shared environment
    segment query. The policy requires an explicit Transform-to-keel distance
    and matching horizontal/vertical frame identifiers; it does not infer a
    hull reference from `draft_m`.
- [embarked_air_ops_system.h](embarked_air_ops_system.h)
  - Token-level runtime for launch/recovery of embarked helicopters and OTH relay behavior.
- [naval_mission_weapon_release_system.h](naval_mission_weapon_release_system.h)
  - Naval mission-command weapon-release bridge into the shared weapon release service.
- [naval_logistics_system.h](naval_logistics_system.h)
  - Naval underway replenishment progression for abstract stores transfer.

## Dependency Direction

This directory may consume `components/domains/naval/platform`,
`components/command`, `components/basic`, and the required pieces of
`core/interfaces`. It should not depend on `runtime/facade`,
`interfaces/python`, or training/scenario glue.

### Surface-ship publication boundary

`ShipMotion` is a physical process distinct from fixed-air and reference-room
execution. The existing `ShipPlatform` binding selects the existing
surge/quadratic-resistance/Nomoto/turn-loss law. Manual controls, typed naval
intent, previous-step damage and the selected Environment maritime override
remain separate inputs. The system uses the accepted native interval and clock;
its existing direct-system fallback interval remains a compatibility behavior,
not an alternate kernel clock or cadence selector.

The owner copies all bound ships before calling child services, computes private
candidates, validates every existing publication target, then copies only scalar
physical fields. A moving station reference therefore reads the same prior
publication regardless of table order. Incomplete physical state, nonfinite
consumed inputs, invalid candidates and child exceptions latch failure without
publishing any ship from that invocation. Iteration is drained on candidate-copy
failure; C++ child exceptions do not unwind through Flecs.

The callback owns the fault latch, not a new ECS state shard. Kernel stepping and
direct-stage execution fence retries; native World export/restore requires a
quiescent healthy owner. Episode reset retires SimObjects before clearing the
latch. No solver history or pending candidate survives a healthy invocation, so
the existing reflected physical state remains the supported continuation closure.
Independently loaded native catalog profiles are still required at receivers;
ordinary facade branching does not acquire or transfer that catalog implicitly.

This is a ShipMotion publication barrier, not whole-step rollback: the failed
step's clock and other systems may already have advanced, and child-service side
effects are not compensated. Native service calls remain trusted and serialized,
not a concurrent/reentrant world-mutation interface. The change does not establish
real-world hydrodynamic validity, mixed-fidelity replacement, a general Dynamics
executor, cross-owner ship/submarine atomicity, or broader resource transfer.

### Submarine publication boundary

`SubmarineMotion` retains its bounded kinematic speed/heading/depth law, previous
damage input, optional explicit bathymetry policy, native interval and existing
direct-system fallback. It is not a Nomoto/ship or full hydrodynamic law. The
owner copies every bound platform, physical input, consumed intent/damage and
optional policy before sampling Environment. Queries observe the prior complete
submarine physical and policy-diagnostic publication, never a partially advanced
population or an eagerly reset diagnostic record.

All calculations, query results, policy strings and target validation precede
publication. The sole terminal pass copies existing pose/velocity and diagnostic
scalars and swaps the prepared diagnostic string without allocation, callbacks,
queries, structural mutation or notifications. Missing physical bindings,
nonfinite consumed motion input, invalid candidates and thrown child failures
latch the callback without publishing any submarine from that invocation.
The callback drains failed copy iteration and finishes suppressed iterators;
exceptions do not unwind through Flecs. Ordinary `UnknownBathymetry`,
`InvalidPolicy` and `RejectedTrajectory` remain observable conservative outcomes,
not execution faults. Absent/disabled policy and mobility-kill coasting behavior
remain unchanged.

The callback latch is owner-private health, not serialized solver state. Kernel
step/direct-stage and native export/restore fence active/failed execution; native
retry stops before clock advancement. Batch quarantine uses the existing failure
owner, and episode reset retires SimObjects before clearing the latch. A healthy
scalar-only submarine continues through the existing independent native branch;
this adds no bathymetry-resource/catalog acquisition at the receiver. See
[bathymetry and publication tests](../../../tests/test_submarine_bathymetry.cpp).

This barrier covers only SubmarineMotion's physical/diagnostic publication.
The failed step's clock, ship or other stages may already have advanced, and child
service side effects are not rolled back. Services remain trusted, serialized,
non-mutating queries, not concurrent/reentrant World writers. No generic Dynamics
executor, multi-owner transaction, calibrated hydrodynamics or new schema is added.

### Bathymetry admission boundary

Bathymetry-aware motion is an explicit profile. The environment owns
`IEnvironmentModel::get_bathymetry_along_segment`; the naval system does not
own a raster or infer water depth from generic terrain elevation. The provider
must return `Valid`, a finite minimum water depth for the complete horizontal
step, matching horizontal/vertical frame identifiers, a non-empty source, zero
water-surface elevation in the Transform datum, and an explicit
time-invariant-for-step declaration. `Unavailable`, `Dry`, `OutOfCoverage`,
`InvalidDatum`, and incomplete metadata reject the whole step and report an
observable policy status. An entity without the policy retains the legacy
open-water kinematic behavior.

`SubmarineBathymetryPolicy` is an admitted, reflected optional component. This
initial test slice attaches it through the native world lease; content loading
and Agent observations do not enable or expose it. Its addition changes the
sealed composition identity and is carried through the compatibility manifest,
resolved plan, Runtime package provenance, and host/batch evidence. The policy and its
last status/source survive native state transfer. The default environment
returns `Unavailable`; no atlas or ocean-depth data is fabricated.

Clearance and hull-reference offset must both be finite and nonnegative.
Water too shallow to contain the hull even at surface zero rejects horizontal
movement. A segment already incompatible with the current depth also rejects
the horizontal sweep and permits only rate-limited vertical movement toward
the allowed depth. Unknown metadata holds depth and horizontal movement;
heading may still evolve within the existing turn limit. A conservative segment
minimum can reject trajectories that a future continuous solver could admit.

This slice limits commands and trajectories only. It does not model seabed
contact, collision response, damage, or hydrodynamics.

The native opt-in tests exercise two independently implemented synthetic
bathymetry queries: a full-segment interior shoal and a linear seabed slope.
They establish consumer interoperability, not availability of real bathymetry
data. Before promoting this slice after integration with other native changes,
recompute the state-transfer migration digest and run the default composition,
host state-owner roundtrip, and host/batch parity gates on the combined commit.
Per-PR green checks do not establish that combined evidence.
