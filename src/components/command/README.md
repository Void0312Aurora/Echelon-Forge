# `src/components/command` Boundary

`components/command` is the home directory for pilot actions, mission commands, command links, and legacy control commands. The old `components/physics/action.h` is retained as a compatibility umbrella include.

Similar to tasking, the command side is now documented as a common foundation
with domain extensions, rather than an `air + ship` split. `common` carries
cross-domain command transport and shared execution intent, while
`components/domains/<domain>/command` carries each domain extension. Ground
movement, sensing, fires, terrain, and damage controls remain held.

## Allowed

- `PilotAction` and its action-space configuration.
- `MissionCommand`, the execution command DTO issued by upper-layer tasks or training environments.
- `MovementCommand`, `ActionCommand`, and other legacy command surfaces, but only as compatibility DTOs owned by explicit bridge seams.
- `CommandLink`, `CommandLag`, pending commands, and other command link states.

## Not Allowed

- `TaskOrder`, `LeaderIntent`, `PilotReport`, and other C2/tasking states; these go into `components/tasking`.
- Physics integration, control law execution, sensor scanning, or weapon guidance logic.
- JSON codec, episode transition, reward breakdown; these belong in `core/mission`.
- Python binding code.

## Split Direction

- `common command` holds cross-domain shared execution semantics: for example, command transport, latency/drop, pending delivery, and basic command vectors reusable across multiple domains.
- `components/domains/air/command` holds the currently aviation-specific execution surface: existing legacy flight control surfaces and command extensions with route/recovery/takeoff/runway/formation semantics.
- `components/domains/naval/command` models the current ship/maritime execution DTO slice separately, including stationing, embarked helo launch/recovery, OTH relay, and naval surface-engagement command codes. Do not directly generalize air's heading/altitude/runway/recovery combinations into a "ship command".
- `components/domains/ground/command` holds the current static task metadata slice in `MissionCommandGround`: objective/area references, static task mode, tactical commander ID, and tactical cadence. Keep land movement/sensing/fires control out of `common/` until the ground schema/runtime owner is defined.

## Notes on `MissionCommand`

`MissionCommand` has completed the first stage of compatible splitting into `common + air`, but it remains a high-risk consumer convergence point on the command side:

- In terms of code structure, `mission_command.h` is now only a compatibility umbrella, externally exposing the flat `MissionCommand`, while the underlying layers have been split into `common/mission_command_core.h` and `components/domains/<domain>/command/*`.
- Semantically, it remains deeply coupled with the air execution surface and directly connects to command delivery, mission episode state, mission runtime JSON codec, instrumentation/observation, and the air control model.
- Therefore, subsequent work should prioritize maintaining the existing flat compatibility layer and consumer symmetry, rather than aggressively pushing toward nested objectification or broader domain-specific execution splits at this layer.

At the code level, `CommandLink` is closer to a truly shared core than `MissionCommand`; `MissionCommand` currently still looks more like a “shared shell + a lot of air payload”.

## Dependency Direction

Command DTOs can be consumed by `systems/`, `core/engine`, `core/mission`, `runtime/facade`, and `interfaces/python`. They do not depend on these layers in reverse.

Maintained air-control consumers must resolve legacy command fallback through
`components/domains/air/command/control_input_resolution.h`. Ad-hoc `MovementCommand`/`ActionCommand`
probing inside maintained systems is not an allowed pattern.

Current explicit compatibility seams that may still depend on `legacy_command.h`:

- `src/components/command/legacy_command_bridge.h`
- `src/systems/core/operation_system.h`
- `src/systems/systems/command_link_system.h`
- compatibility-only or still-unmigrated consumers guarded by architecture tests

## Migration Notes

Already implemented:

- `pilot_action.h`
- `mission_command.h`
- `command_link.h`
- `legacy_command.h`
- `components/domains/air/command/mission_command_air.h`
- `components/domains/naval/command/mission_command_naval.h`
- `components/domains/ground/command/mission_command_ground.h`

WP0 document scope:

- Prioritize identifying truly shared command transport / base intent.
- Air-specific semantics have been separated from the shared layer into `MissionCommandAir`, but a flat compatibility shell is still maintained.
- Naval-specific command semantics have landed in `MissionCommandNaval`, without using the “air + ship” dichotomy.
- Ground command now has a maintained static task metadata owner slice; route movement, terrain, sensing, fires, damage, and combat command semantics remain held.

New code should include specific header files and should no longer depend on `components/physics/action.h`.

## `legacy_command_bridge.h` Consumer Inventory & Staged Retirement Plan

Remaining direct C++ consumers of `src/components/command/legacy_command_bridge.h` (audited under #390):

| Consumer | Bridge Helpers Used | Retirement Prerequisite | Target Phase |
| --- | --- | --- | --- |
| `src/systems/systems/ew_system.h` | `resolve_jammer_command` (typed `PilotAction`), `resolve_compatibility_countermeasure_command` | Migrate remaining legacy `ActionCommand` countermeasure triggers onto `PilotAction` and move `resolve_jammer_command` to a typed EW command helper | Phase 1 |
| `src/tests/test_air_ew_decoy.cpp` | `resolve_jammer_command` | Follows `resolve_jammer_command` extraction out of `legacy_command_bridge.h` | Phase 1 |
| `src/systems/systems/logistics_system.h` | `resolved_compatibility_jettison_tanks` | Drop `ActionCommand::jettison_tanks` fallback once all callers emit `PilotAction::jettison_emergency` | Phase 1 |
| `src/systems/systems/data_link_system.cpp` | `resolve_compatibility_message_command` | Replace `ActionCommand` `send_msg`/`msg_*` fields with a typed `DataLinkTransmitRequest` component | Phase 2 |
| `src/systems/domains/naval/embarked_air_ops_system.h` | `set_compatibility_autopilot_movement_command`, `deactivate_compatibility_movement_command` | Write `MissionCommandControlState` directly once downstream embarked-helo readers no longer inspect `MovementCommand` mirrors | Phase 2 |
| `src/systems/systems/command_link_system.h` | `refresh_optional_compatibility_autopilot_movement_command_from_control_state`, `refresh_optional_compatibility_lagged_command_mirror_from_control_state` | Remove mirror projection once `MovementCommand`/`LaggedCommand` readers are retired | Phase 3 |
| `src/systems/core/operation_system.h` | `make_compatibility_control_state_seed`, `refresh_compatibility_typed_air_control_from_legacy_action`, `refresh_optional_compatibility_*` | Retire once `ActionCommand` and `MovementCommand` mirror syncing is no longer required by scenario/replay baselines | Phase 3 |
| `src/core/engine/simulation_kernel_command_api.cpp` | `set_compatibility_autopilot_control_target`, `set_quarantined_compatibility_stick_movement_command`, `refresh_compatibility_typed_air_control_from_action_command` | Retire legacy `set_command`/`set_action` API compatibility entry points after external/Python callers migrate | Phase 4 |
| `src/interfaces/python/bindings_core_kernel_legacy.cpp` | `set_compatibility_autopilot_movement_command`, `deactivate_compatibility_movement_command` | Retire quarantined Python debug write seam together with Phase 4 | Phase 4 |

Staged retirement checklist:
1. **Phase 1 (Low-risk typed surfaces):** Move `resolve_jammer_command` (which already consumes only `PilotAction`) to a typed EW header; retire `ActionCommand` fallbacks for countermeasures and tank jettison once legacy scenarios no longer write `ActionCommand`.
2. **Phase 2 (Dedicated command DTOs):** Introduce a typed datalink transmit request component and switch embarked-air autopilot control to `MissionCommandControlState` directly.
3. **Phase 3 (Mirror removal):** Stop projecting `MissionCommandControlState` back into `MovementCommand`/`LaggedCommand` in `operation_system.h` and `command_link_system.h`, verifying zero regressions across `ef_test_all` and `architecture_guard_suite.json`.
4. **Phase 4 (Kernel & binding sunset):** Remove quarantined legacy command APIs in `simulation_kernel_command_api.cpp` and `bindings_core_kernel_legacy.cpp`, then delete `legacy_command_bridge.h`.
