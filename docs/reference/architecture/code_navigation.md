# Code Navigation by Developer Task

Language: English canonical; [Chinese companion](code_navigation.zh.md).

This lookup routes a question to its owning implementation and existing tests;
it is not a second layer specification. Read the [architecture overview](../../architecture/overview.md)
for topology and the [authority rule](../../README.md#authority-rule) when current
implementation and an accepted contract disagree.

| Question | Start here | Existing verification / boundary |
| --- | --- | --- |
| Which component or command field owns this value? | [components](../../../src/components/README.md), [runtime contracts](../../../src/runtime/contracts/README.md) | Keep internal DTOs distinct from the versioned [public identity types](../../../include/echelon_forge/runtime_contracts/runtime_identity.h); native bytes are not a wire format. |
| Why does a per-tick behavior change? | [systems](../../../src/systems/README.md), [replaceable models](../../../src/models/README.md) | Domain behavioral tests under [runtime tests](../../../tests/runtime/); use the domain owner, not a binding workaround. |
| Where are mission objectives, rewards and termination computed? | [mission](../../../src/core/mission/README.md), [episode](../../../src/core/mission/episode/README.md) | [Mission tests](../../../tests/runtime/mission/) and [scenario contract handlers](../../../python/testing/contracts/). |
| Why does a JSON input become this runtime setup? | [scenario compiler](../../../python/scenario/compiler/), [scenario runtime](../../../python/scenario/runtime/), [loader](../../../gym_envs/scenario_loader/) | [Scenario tests](../../../tests/scenario/); professional field meaning remains in the [scenario guide](../../operations/howto/scenario_configuration_guide.md). |
| Why did an observation or step result reach Python? | [observation view](../../../gym_envs/observation_view.py), [WorldBatch adapter](../../../python/rl/runtime/world_batch/adapter.py), [environment owners](../../../gym_envs/README.md) | [Information-state checks](../../../tests/architecture/information_state/); do not infer current behavior from a dated prose ledger. |
| Where should a frontend capability be added? | [runtime facade](../../../src/runtime/facade/README.md), [Python bindings and build modes](../../../src/interfaces/python/README.md) | [Facade architecture checks](../../../tests/architecture/runtime_facade/), [binding tests](../../../tests/runtime/bindings/); maintained consumers use facade request/results. |
| Which CLI helper may be reused? | [training bootstrap/owners](../../../python/training/README.md), [tool owners](../../../tools/README.md) | [Training tests](../../../tests/training/), [runner tests](../../../tests/runners/); CLI launchers are not helper re-export modules. |
| Why is a batch rollout slow? | [engine](../../../src/core/engine/README.md), [RL runtime](../../../python/rl/runtime/), [diagnostics](../../../tools/diagnostics/README.md) | Use a measured workload and report source/build/host identity; GPU helpers do not replace CPU truth. |
| How do I install, build, test or lint this change? | [Testing & CI Guide](../../guides/engineering/testing_and_ci.md), [dependency inputs](../../../requirements/README.md) | Select the actual workflow/CTest lane or focused owner; a marker or directory alone does not establish CI coverage. |

Local tree READMEs describe responsibilities close to the code. Update the owning
entry and any affected lookup together when moving an implementation; do not add
parallel API wrappers or prose inventories merely to preserve a historical route.
