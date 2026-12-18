# Ground Specialization Baseline

Language: English canonical; [Chinese companion](specialization_baseline.zh.md).

Document kind: `standard`
Lifecycle: `maintained`
Canonical: `docs/domains/ground/standards/specialization_baseline.md`
Owner: `domains/ground`
Last verified: `2026-12-04`

## Scope

This standard defines the stable Ground specialization boundary and the claims
supported by the current repository. It governs Ground identity, content and
component ownership, and the separation between accepted static infrastructure
and held execution behavior.

It does not own Joint command relationships, Army service organization, or
cross-domain runtime architecture.

## Normative Identity And Routing

- The maintained specialization name MUST be `ground`.
- The text aliases `army`, `ground`, and `land`, plus
  `ServiceProfile.Army`, MUST resolve through the maintained `ground` tasking
  profile.
- `Army` MUST remain the service profile. `land` MUST remain an alias. Neither
  name creates an additional runtime stack or documentation owner.
- An unknown explicit tasking profile or service-profile hint MUST fail closed;
  it MUST NOT silently fall back to Ground.
- Joint/common-core names and authority relationships MUST remain owned by
  [the Joint standards](../../joint/standards/command_and_modeling_baseline.md).
  Army-specific organization and service interpretation remain with the
  [Army service profile](../../joint/service_profiles/standards/army_profile.md).

## Accepted Implementation Baseline

The following surfaces are implemented and test-backed:

- `UnitType::Ground` is exposed through the Python binding.
- `Ground_Platoon_MVP` is a runtime-loadable native content definition with
  `specialization=ground`, `service_profile=Army`,
  `tasking_profile=ground`, `echelon=platoon`,
  `platform_family=dismounted_unit`, and `doctrine_family=land_tactics`.
- `src/components/domains/ground/` owns Ground component slices. The current
  command/tasking slices are static G0/G1 metadata, not execution dynamics.
- Native and compatibility-shell Ground scenarios use the shared loader and
  tasking bridge; they do not create a private Ground runtime path.
- `Ground_Infantry_Soldier_MVP` is a native individual fixture whose
  `MoveStatic` command is consumed by the bounded `GroundInfantryMovement`
  system. The system applies surface and slope speed costs and advances a
  horizontal kinematic step; it does not establish route following or a full
  infantry dynamics model.
- The default environment provider can explicitly load the exact pinned Eastern
  continuous elevation/landcover fixture through
  `SimulationKernel.load_eastern_plain_terrain_fixture(fixture_root)`. Its
  owner table replaces the old general bundle decoder; a relocated root must
  retain the original bytes. This is an explicit provider load, not automatic runtime setup
  (`tests/runtime/ground/test_ground_infantry_native_unit.py`).
- The native provider samples the fixed Eastern hydrology and bridge road
  vectors for bounded point classification: river corridors are water and a
  declared bridge segment overrides them as a hard-packed crossing surface.
  This is bounded local sampling, not a route graph or general passability
  product (`tests/runtime/ground/test_ground_infantry_native_unit.py`).
- Movement cost is stance-, surface-, slope-, and vegetation-aware. A sampled
  one-tick transition observation (5 m segment intervals) supplies the
  average combined movement multiplier that `GroundInfantryMovement`
  consumes, and the same local transition check blocks any one-tick segment
  that intersects water or an unknown/obstacle cell without advancing the
  transform. This is a local segment-cost observation and transition block,
  not a route-level cost grid or general passability mask
  (`tests/runtime/ground/test_ground_infantry_native_unit.py`).
- A bounded native direct-fire slice is admitted for the infantry fixture:
  `GroundWeaponState` plus `SimulationKernel.fire_ground_weapon` require a
  tracked hostile Ground contact, finite rifle range, ammunition, and
  cooldown, and enter the shared effects/damage bridge on a successful shot.
  Before release, the environment terrain-line-of-sight query must report the
  bare-earth sight line visible from the shooter's authored eye height to the
  target's authored centre-of-mass height for the held stance. Blocked terrain,
  unknown terrain, or unauthored posture geometry rejects the shot before any
  round, cooldown, or hit roll is consumed. Posture heights are
  `engineering_proxy` content, not calibrated anthropometry. This is a
  deterministic close-range proxy; it does not claim cover, concealment,
  suppression, ballistics, indirect fire, or a complete fire-control model
  (`tests/runtime/ground/test_ground_infantry_native_unit.py`,
  `src/tests/test_ground_direct_fire_line_of_sight.cpp`).
  These native probe bindings live on the quarantined
  `bindings_core_kernel_diagnostics_ground.cpp` diagnostics surface, not the
  maintained `SimulationKernel` binding surface.

## Registered And Reachable, But Not A Capability

`src/models/domains/ground/` owns a structured ground effects route. It selects a
target only when the ground-owned `GroundPlatformDamageState` and the shared
hitbox, system-health, and platform-damage surfaces are all present, applies
warhead mechanism load into the ground state, projects that state onto the shared
capability fields, and then calls the shared finalize. The component id is resolved
once per world in the composition path and passed to the route — the effects unit no
longer resolves a component type to find it — so the route selects and the mechanism
runs. Measured `2026-09-22`: one structural hit against a spawned ground element
leaves the shared capability vector at `[0.8167, 1.0000, 0.9010, 0.8680]` rather than
the placeholder fallback's all-zero destroyed result, and every world of a
many-world process produces that same consequence. The current maintained evidence is covered by the
[Ground damage response tests](../../../../tests/runtime/ground/test_ground_damage_response.py);
the historical repair packet is retired and remains recoverable through `git log`.

A reachable mechanism is still not a capability. This is not a released Ground effects
model: no Ground task, scenario, or observation claim may rest on it. No Ground hit
degrades mobility today on the synthesized bootstrap surface every shipped Ground unit uses,
for any warhead family: the effects model estimates warhead mechanism load only for
structured air targets, so the chassis mobility and track branches cannot be reached on
that surface. On `2026-09-28` the expectation that a hit degrades mobility was withdrawn
rather than satisfied with uncalibrated physics. An authored Ground `damage_model` with an
`engine`/`fuel` system is a separate, known exposure: it reaches `mobility_capability`
through a pre-existing generic non-air system-name coefficient, recorded and scoped in the
route-repair package rather than claimed as Ground damage fidelity. The current contract is pinned by a runtime test; the historical component-attributed
follow-up and pre-repair measurement are retired and remain recoverable through `git log`.
The maintained behavior is covered by the
[Ground damage response tests](../../../../tests/runtime/ground/test_ground_damage_response.py).

`src/systems/domains/ground/` owns the Ground per-tick systems surface. The
ground damage response is registered from
`src/systems/domains/ground/damage_system_ground.h` as
`builtin.system.ground_damage` at stage 30 of the default composition, and it is
paired with `GroundInfantryMovement` from
`src/systems/domains/ground/movement_system.h` as
`builtin.system.ground_infantry_movement` at stage 34. That second system is a
bounded single-step consumer for the individual infantry fixture, not a release
of route movement, passability, sensing, fires, logistics, or observation export.
The maintained admission evidence is covered by the
[Ground native infantry test](../../../../tests/runtime/ground/test_ground_infantry_native_unit.py);
the historical movement review is retired and remains recoverable through `git log`.

## Content And Capability Rules

- New maintained Ground unit definitions MUST use native Ground identity rather
  than an `Aircraft` substitute.
- `Ground_Platoon_MVP` MAY be used as evidence for native schema loading,
  static identity, health/state inspection, and the static task/status chain.
- Compatibility-shell scenarios that spawn `Aircraft` MAY remain as regression
  fixtures, but MUST declare that boundary and MUST NOT be cited as native
  Ground platform evidence.
- The platoon `ground_mobility_flat_deferred` declaration and
  `static_or_caller_initial_velocity_only` behavior MUST NOT be described as
  route movement or terrain mobility. The individual infantry declaration may
  cite only the bounded `MoveStatic` surface/slope step admitted above.
- A future Ground system, model, or scenario MUST extend shared runtime stages
  and contracts. It MUST NOT introduce a Ground-only scheduler, packet family,
  or command/status pipeline.

## Held Boundaries

The current maintained surface does not establish, beyond the bounded local
slices admitted above:

- route following, waypoint/route planning, acceleration/fatigue/formation
  dynamics, a route graph, a general passability mask, or route-level
  river-crossing planning, obstacles, or breach behavior (the admitted surface
  is a local one-tick transition sample and block, not a route product);
- Ground sensing, line of sight beyond the bare-earth terrain gate on the
  bounded rifle, cover, concealment, track fusion, data-link behavior, or
  observation export beyond the bounded terrain/transition/field-semantic
  observation tuples named above;
- indirect fire, suppression, attrition, full fire control, ballistics, or a
  combat runtime
  (the admitted direct-fire slice is a deterministic close-range proxy on a
  quarantined diagnostics binding surface, not a fire-control or ballistics
  model, and the ground damage mechanism it feeds remains a reachable
  mechanism rather than a released effects capability);
- logistics, sustainment, recovery, or a learned Ground policy;
- formal Ground `CommandPacket`, `ObservationPacket`, or `TrackPacket`
  specializations.

These areas require separate standards and acceptance evidence before a task or
scenario can claim them as maintained capabilities. A reachable mechanism is not that
evidence: the ground damage mechanism now runs and produces the measured consequence
above for the hit the runtime suite exercises, and that still does not make effects,
damage, suppression, or attrition a Ground capability, a scenario claim, or a model the
domain may rely on.

## Verification

Current evidence anchors:

- [Ground component boundary](../../../../src/components/domains/ground/README.md)
- [Ground tasking component boundary](../../../../src/components/domains/ground/tasking/README.md)
- [Ground model boundary](../../../../src/models/domains/ground/README.md)
- [Ground native platform schema tests](../../../../tests/runtime/ground/test_ground_native_platform_schema.py)
- [Ground native static scenario tests](../../../../tests/runtime/ground/test_ground_native_static_scenario.py)
- [Ground native infantry movement test](../../../../tests/runtime/ground/test_ground_infantry_native_unit.py)
- [Ground damage response tests](../../../../tests/runtime/ground/test_ground_damage_response.py)
- [Ground training contract tests](../../../../tests/training/test_ground_infantry_contracts.py)

## Non-goals

This standard does not authorize work, define Army doctrine, or promote the
current static MVP into a complete land-warfare model. Active work and maturity
decisions belong with the [Ground owner](../../../domains/ground/README.md).
