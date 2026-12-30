# `gym_envs/` Layer Responsibilities

`gym_envs/` is the training environment wrapper layer. It turns the kernel/runtime exposed by `ef_py`, the scenario runtime data from `python/scenario/compiler/` and `python/scenario/runtime/`, and training-side observation/action/reward logic into Gymnasium-style interfaces.

The main dependency flow is roughly (arrows point from consumers to dependencies):

```text
python/rl/runtime (explicit provider assembly and batch adapters)
  -> gym_envs/leader_env.py (injected provider contract)
  -> gym_envs/universal_env_parts (shared helpers)
  -> gym_envs/scenario_loader
       -> ef_py + python/scenario/compiler + python/scenario/runtime
```

## Allowed

- Gymnasium environment wrappers and reset/step/render organization.
- Python-side glue for scenario loading, reward, termination, and shaping.
- Bridging between the leader decision layer and the execution layer.
- Lightweight runtime adaptation around the `ef_py` kernel and observation assembly.

## Domain Posture

- The maintained environment path is still strongest for air/execution and cooperative/common training.
- Maintained production training reaches the runtime through `python.rl.runtime.world_batch.vec_env.WorldBatchVecEnv` for execution and `python.rl.runtime.cooperative_world_batch_vec_env.CooperativeWorldBatchVecEnv` for cooperative execution.
- The former `gym_envs/universal_env.py` compatibility shell has been retired; shared execution-layer helpers live in `gym_envs/universal_env_parts/`, and active training, evaluation, and diagnostics use maintained world-batch/facade adapters instead of constructing the removed raw `ef_py.SimulationKernel` route.
- Naval hooks exist where explicitly listed, including station actions, screen behavior, scoped reward surfaces, and N4 contact-evidence plumbing through the runtime path.
- Ground-domain movement, sensing, terrain, fires, damage, and full runtime behavior are not implemented here. References to takeoff ground roll or runway geometry are air/execution runway-phase logic, not ground-domain support.

## Forbidden

- Re-implementing C++ kernel truth logic inside env files.
- Putting generic training algorithm logic directly into `gym_envs/`; that belongs in `python/rl/`.
- Adding more isomorphic env scripts for a single experiment instead of reusing the existing loader/runtime subdomains.
- Further growing single-file monster modules; prefer the existing split subpackages.

## Defensive Boundary Policy (Two-Gate Rule)

Boundary handling in `gym_envs/` follows a strict two-gate discipline (tracked under `#430`):

1. **Ingress gate (scenario & input boundaries):** Validate scenario payloads, randomization overrides, and command/config fields explicitly at load/ingress boundaries (`python/scenario/compiler/`, `scenario_loader/loading.py`, `python/coercion.py`). Narrow exception handlers to expected conversion/lookup errors (such as `(TypeError, ValueError, OverflowError)` or specific boundary exceptions) instead of broad `except Exception:` blocks that silently swallow programming bugs.
2. **Egress gate (`NanGuard` before sanitization):** Evaluate `finite_state_valid` / `NanGuard` strictly against raw kernel truth and raw `InstrumentState` fields (`scenario_loader/step_evaluation.py`) **before** any observation projection, clipping, or `nan_to_num` sanitization runs. Sanitization must never mask non-finite simulation state as a healthy step.

### Intentionally Retained `except Exception` Boundaries in `gym_envs/`

All remaining broad `except Exception` sites in `gym_envs/` are non-swallowing (re-raising, aggregating, or surfacing fault reports) or best-effort teardown hooks:

| Location | Classification | Rationale |
| --- | --- | --- |
| `scenario_loader/behavior_runtime/scripted_opponents.py` | Fault-reporting isolation | Isolates external scripted opponent `step()` errors and records `mode="error"` + error detail in `scripted_opponent_reports`. |
| `scenario_loader/reward_runtime/objectives.py` | Non-swallowing wrapper | Immediately re-raises `_objective_shaping_binding_error(exc) from exc` to preserve binding diagnostic context. |
| `scenario_loader/runtime_state.py` | Non-swallowing aggregator | Collects every cache-rederivation failure across state-transfer replacement and raises an aggregated `RuntimeError`. |
| `leader_env_parts/execution_runtime/policy_runtime.py` | Best-effort teardown | Closes heterogeneous user/RL execution policy runtimes during `close_execution_runtime()`. |
| `leader_env_parts/runtime_facade.py` | Best-effort teardown | Invokes `super().close()` during Gymnasium environment shutdown. |

## Subdirectory Conventions

- [universal_env_parts/](universal_env_parts)
  - Shared action, observation, space, and step-info helpers consumed by the maintained batch environment.
- [leader_env.py](leader_env.py)
  - Base environment for the leader decision layer, driving an explicitly supplied execution backend. The RL entry point is `python.rl.runtime.leader_env.LeaderTrainingEnv`, which supplies its provider.
- `scenario_loader/`
  - Scenario loading plus mission-state, route, reward, shaping, and transition glue.
- `leader_env_parts/`
   - Split subdomain and shared services for `leader_env.py`.

### Scripted executive reset and replacement

The actual leader caller, [ScriptedExecutiveController](leader_env_parts/scripted_exec.py),
selects the existing Air registry model using agent/model identity, action dimension,
native timestep, transition altitude and the selected runway length. Each explicit
reset re-reads that setup selection. Equal selections reuse the runtime and reset
its episode state; changed selections prepare and reset a fresh model/runtime before
replacing and closing the old one. A failed new selection or candidate reset closes
the candidate and propagates the error without publishing it. Callers must handle
the failed setup, not continue as though the new episode had reset successfully.

This remains a configured Gym adapter, not the independently release-pinned Air
checkpoint profile. It neither loads that profile's incompatible four-action
resource nor grants action rights, copies private state, performs live hot reload,
or checkpoints the leader/native World. Optional missing timestep/runway metadata
retains the existing adapter defaults. Direct behavior is covered by
[Air scripted execution tests](../tests/runtime/air/test_air_scripted_execution.py).

## Current Entry Points for Reading

- [universal_env_parts/__init__.py](universal_env_parts/__init__.py)
- [leader_env.py](leader_env.py)
- [scenario_loader/__init__.py](scenario_loader/__init__.py)
- [leader_env_parts/__init__.py](leader_env_parts/__init__.py)

## Current File Locations

- Root
  - [leader_env.py](leader_env.py)
    - Leader training environment, execution backend integration, and decision-interval control.
- `universal_env_parts/`
  - [actions.py](universal_env_parts/actions.py)
    - Pilot action construction, action normalization, and basic numeric transforms.
  - [naval_actions.py](universal_env_parts/naval_actions.py)
    - Scoped naval station-action adaptation for `naval_station3`.
  - [observations.py](universal_env_parts/observations.py)
    - General observation assembly and visual downsampling helpers.
  - [spaces.py](universal_env_parts/spaces.py)
    - Action/observation space definitions and mission observation dimension conventions.
  - [info.py](universal_env_parts/info.py)
    - Assembly of step info and terminal-only info.
- `scenario_loader/`
  - [core.py](scenario_loader/core.py)
    - `ScenarioLoader` owner and cross-subdomain orchestration.
  - [common.py](scenario_loader/common.py)
    - Shared constants, JSON handling, mode normalization, and common helpers.
  - [loading.py](scenario_loader/loading.py)
    - Scenario loading plus initialization of compiled scenario/runtime state.
  - [mission_observation.py](scenario_loader/mission_observation.py)
    - Mission observation assembly and encoding.
  - [route_generation.py](scenario_loader/route_generation.py)
    - Route generation and derived helpers.
  - [runtime_state.py](scenario_loader/runtime_state.py)
    - Loader/runtime-state structures and their connection to the current world state.
  - [step_evaluation.py](scenario_loader/step_evaluation.py)
    - Step-level termination, success, and reward decomposition helpers.
  - `behavior_runtime/`
    - Command chains, post-waypoint transitions, and scoped naval screen station hold.
  - `execution_runtime/`
    - Main step path, shadow state, and shaping path.
  - `navigation_runtime/`
    - Guidance and waypoint rewards.
  - `preparation_runtime/`
    - Mission, task-order, and waypoint preparation plus randomization.
  - `reward_runtime/`
    - Shaping inputs, objectives, safety constraints, compiled reward runtime, and scoped naval reward surfaces.
  - `spatial_runtime/`
    - Geometry, world transforms, and spatial helpers.
- `leader_env_parts/`
  - [common.py](leader_env_parts/common.py)
    - Shared helpers for JSON, angle handling, args stubs, and similar utilities.
  - [contracts.py](leader_env_parts/contracts.py)
    - Fields and clone helpers for leader intent, pilot report, and task order.
  - [bridges.py](leader_env_parts/bridges.py)
    - Leader command bridge.
  - [runtime_services.py](leader_env_parts/runtime_services.py)
    - Aggregation of leader runtime services.
  - [scripted_exec.py](leader_env_parts/scripted_exec.py)
    - Scripted executive controller.
  - [policy.py](leader_env_parts/policy.py)
    - Loading and adapting frozen execution policies.
  - `decision_runtime/`
    - Command interpretation, action decoding, observation building, and terminal context.
  - `execution_runtime/`
    - Construction of execution env/policy/runtime and state synchronization.

## Troubleshooting Guide

If you are looking into:

- "Why is the mission/waypoint state wrong after env reset?"
  - Start with `scenario_loader/loading.py` and `preparation_runtime/`
- "Why did a step go down this shaping/reward/termination branch?"
  - Start with `execution_runtime/`, `reward_runtime/`, and `step_evaluation.py`
- "Why is the mission observation layout or field set inconsistent?"
  - Start with `mission_observation.py` and `universal_env_parts/observations.py`
- "Why are action/space/info structured this way?"
  - Start with `universal_env_parts/`
- "Why was the leader policy output interpreted as this command?"
  - Start with `leader_env_parts/decision_runtime/`
- "Why does the leader environment use the frozen/scripted execution backend?"
  - Start with `leader_env_parts/execution_runtime/` and [leader_env.py](leader_env.py)
- "Why does `gym_envs.universal_env` / `UniversalEnv` no longer exist?"
  - The raw single-env compatibility shell has been retired. Active callers should use maintained world-batch/facade runtime adapters and import shared helpers directly from `gym_envs.universal_env_parts.*`.

## Migration Notes

- `scenario_loader/` has already been split by runtime subdomain. New loader logic should go into the corresponding package instead of expanding `core.py` into a grab bag again.
- `gym_envs/` should use the packaged scenario entry points under `python/scenario/compiler/` and `python/scenario/runtime/`.
- The former `python/scenario/diagnostics/` setup wrapper has been removed; environment setup should use `python/scenario/runtime/` maintained helpers directly.
- The former `universal_env.py` compatibility shell has been removed; shared helpers are owned directly by `gym_envs/universal_env_parts/`, and maintained training, eval, diagnostics, and regression tests stay on runtime-facade/world-batch adapters.
- `leader_env.py` remains the base environment owner; RL callers use `python.rl.runtime.leader_env.LeaderTrainingEnv`. The base implementation should continue to move down into `leader_env_parts/`.
- If the future design keeps only package entry points instead of root-level single-file env modules, make sure the import paths in `tools/`, `tests/`, and training entry points are migrated together first.
