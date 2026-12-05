# Ground Infantry Endurance and Movement Coupling ADR

- **Status:** Phase 2 in progress
- **Owner:** architecture/ground-endurance
- **Verified:** 2026-12-05

## Decision

Phase 1 admits a deterministic, bounded endurance model for explicitly authored
individual Ground infantry. The native ECS kernel owns the profile, mutable
state, per-tick work sample, movement constraint, consumption, and recovery.
Ground type alone does not opt an entity into endurance.

The admitted sequence is:

```text
GroundDamageStateUpdate
  -> GroundInfantryEndurancePrepare
  -> GroundInfantryMovement
  -> GroundInfantryEnduranceCommit
```

Movement remains the owner of position, velocity, passability, terrain speed,
stance speed, and actual distance moved. Endurance constrains the effective
movement speed and consumes the resulting distance plus stance work. A blocked
move records no distance work. An entity without an authored profile keeps the
existing movement behavior.

The first model is a normalized work budget, not calibrated human physiology:

- stamina reserve and capacity;
- movement work per metre;
- stance work per second;
- recovery rate and recovery delay;
- terrain effort multipliers derived from existing terrain queries;
- an exhausted movement floor.

Input validation happens at the unit JSON boundary. Internal systems consume
already-admitted native components and remain deterministic. Profile and state
are reflected for native state transfer; no Python-only mirror is introduced.

## Explicit non-goals

This phase does not claim calibrated metabolism, medical state, morale,
suppression, threat-aware pace selection, route planning, formation behavior,
logistics/sustainment, RGB/depth recognition, a Ground-specific runtime, or
WorldBatch/RL production admission. Tasking continues to choose the requested
command and stance; it does not infer a tactical pace.

## Phase plan

1. **Phase 0 — contract:** maintain this ADR and the Chinese companion.
2. **Phase 1 — native slice:** admit one authored infantry profile, attach native
   profile/state/work components, couple movement to reserve, consume/recover,
   and round-trip state transfer.
3. **Phase 2 — narrow observation and damage coupling:** expose only an admitted
   native state view, then add damage-to-mobility coupling with regression
   evidence; do not extend the generic air-oriented observation DTO by default.
4. **Phase 3 — task pace policy:** add explicit task/situation policy only after
   the capability and observation boundaries are maintained.
5. **Phase 4 — WorldBatch/RL:** evaluate production admission from maintained
   native and batch evidence rather than from component presence alone.

## Phase 1 acceptance evidence

Tests stay scoped to the changed surfaces: explicit profile loading and spawn,
reserve consumption, recovery after delay, terrain/stance separation, blocked
movement, exhaustion speed floor, native state reflection/transfer, and
unchanged behavior for unconfigured Ground entities. Broad all-domain, CUDA,
and speculative defensive gates are outside this change.
