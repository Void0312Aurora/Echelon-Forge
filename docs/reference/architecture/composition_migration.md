# Composition Implementation Reference

Language: English canonical | [简体中文](composition_migration.zh.md)

Document kind: `reference`
Lifecycle: `maintained`
Canonical: `docs/reference/architecture/composition_migration.md`
Owner: `architecture/composition`

## Purpose and authority

Locate the maintained composition implementation and its owner boundaries. This
reference is not a second specification or acceptance gate. The
[Runtime Composition Baseline](../../architecture/standards/runtime_composition_baseline.md)
and the accepted decisions in [#558](https://github.com/Void0312Aurora/Echelon-Forge/issues/558)
remain authoritative for their respective scopes; current code and execution evidence
describe actual implementation. Use the [authority rule](../../README.md#authority-rule)
when they disagree.

## Implementation and verification owners

| Responsibility | Maintained implementation or entry point |
| --- | --- |
| Shared structural mechanics and identity | [Python composition](../../../echelon_forge_sdk/composition/README.md) and the [native kernel](../../../native/kernel/README.md) |
| Runtime semantic ownership, authoring and producer | [Runtime composition owner](../../../python/simulation/composition/README.md), [Runtime value contracts](../../../python/runtime_contracts/README.md), [producer](../../../python/simulation/composition/producer.py) and [artifact graph CLI](../../../tools/maintenance/runtime_composition_artifacts.py) |
| Normal consumer ownership | [Experiment](../../../python/experiment/) (including its [InputLock owner](../../../python/experiment/resolved_input_lock.py)), [Scenario compiler](../../../python/scenario/compiler/) and [Scenario runtime](../../../python/scenario/runtime/) |
| Verification of production admission (tests, not authority owners) | [Production Authority test](../../../src/tests/test_runtime_authority_production.cpp), [Authority contract test](../../../src/tests/test_runtime_authority_contract.cpp) and [independent JS oracle](../../../tests/composition/authority_oracle.test.mjs) |
| General developer navigation and verification | [Code Navigation](code_navigation.md) and [Testing & CI](../../guides/engineering/testing_and_ci.md) |

Preserve the documented distinction between shared generic mechanics, owner
admission and independent verification; reuse does not confer production authority.
Named persisted identities retain their separate contracts; do not silently reseal
artifacts. Retain real owner-specific semantics and independent admission oracles,
not duplicate generic implementations. The former production Cordis package is
retired; the independent JS oracle remains test-only. Changes must reconcile
affected consumers, exports, artifacts, packaging, tests and living documentation
under the existing [migration closure policy](../../../CONTRIBUTING.md#architecture-conformance-ownership-reuse-first-and-migration-closure).
The accepted [scope freeze](https://github.com/Void0312Aurora/Echelon-Forge/issues/558#issuecomment-7704666608)
and the owner contracts, not this lookup, control any proposed scope change.

## Migration disposition

**K0–K7 accepted; #558 closed as completed.** The
[final maintainer decision](https://github.com/Void0312Aurora/Echelon-Forge/issues/558#issuecomment-7909900645)
on 2026-12-21 accepts the complete original frozen Kernel scope, including the bounded
residual cost disposition, at exact integrated revision
[`2d8833c7c3dd9a5e8c144f9a02fc1398a017cd94`](https://github.com/Void0312Aurora/Echelon-Forge/commit/2d8833c7c3dd9a5e8c144f9a02fc1398a017cd94).
Its designated [smoke](https://github.com/Void0312Aurora/Echelon-Forge/actions/runs/50781690434),
[coverage](https://github.com/Void0312Aurora/Echelon-Forge/actions/runs/50781690427)
and [CUDA compile/link](https://github.com/Void0312Aurora/Echelon-Forge/actions/runs/50781773337)
jobs passed (10/10, 1/1 and 1/1 respectively). These are historical receipts for
that revision, not an assertion about subsequent CI or CUDA runtime; recorded
skips are not passes. Measured warm empty-workload native initialization/fork
costs and C++ allocation-event counts remain adverse against pre-K3; the
decision accepts those bounded observations, not a general steady-state claim.
Neither a universal performance improvement nor new domain
capabilities, a performance SLA or a product release was accepted. Further
optimization or capability work needs its own scope and review.

The former implementation TODO, detailed intermediate receipts and superseded
checkpoints are retired from this living reference, not rewritten:
[pre-acceptance English snapshot](https://github.com/Void0312Aurora/Echelon-Forge/blob/2d8833c7c3dd9a5e8c144f9a02fc1398a017cd94/docs/reference/architecture/composition_migration.md),
[Chinese snapshot](https://github.com/Void0312Aurora/Echelon-Forge/blob/2d8833c7c3dd9a5e8c144f9a02fc1398a017cd94/docs/reference/architecture/composition_migration.zh.md),
and the [immutable K7 evidence](https://github.com/Void0312Aurora/Echelon-Forge/tree/31e9636f9e07e680842aa47f00544b58017eac23)
retain the detailed records and links. The final decision supersedes the
then-open status in those snapshots; the earlier observations retain their
original revision, outcome and evidence limitations.
