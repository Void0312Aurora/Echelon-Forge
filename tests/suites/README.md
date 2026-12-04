# Test Suites

`tests/suites/` previously stored advisory suite/matrix metadata. The draft
`test_system_matrix.json`, `contract_system_matrix.json`, and
`focused_runtime_suite.json` files have been removed: they were not wired into
any runner or CI step, and the meta-tests policing their cross-file consistency
were enforcing documentation rather than behavior.

## Current CI Wiring

CI runs three test surfaces, all gated through `tools/runners/`:

- `tests/smoke/ci_smoke_suite.json` — the maintained pytest smoke gate.
- `tests/smoke/ci_contract_suite.json` — the maintained JSON contract smoke gate.
- The C++ `ctest ef_test_all` smoke target.

These live under `tests/smoke/`, not `tests/suites/`.

The five CI lane authorities are declared in
`tests/suites/ci_lane_manifest.json` and checked by
`tools/runners/audit_ci_lanes.py`. The manifest maps each lane to an existing
workflow job, runner, timeout, build/test parallelism, and native CTest label;
it does not duplicate test names or change branch protection. The current
mapping is:

| Lane | Workflow job | Primary audience |
| --- | --- | --- |
| `fast` | `ci-smoke.yml / fast` | low-cost native and runner metadata feedback |
| `qualification` | `ci-smoke.yml / p5b-windows-qualification` | supported Windows native qualification |
| `nightly` | `coverage-baseline.yml / coverage-baseline` | scheduled broad coverage and retained artifacts |
| `release` | `ci-smoke.yml / build-and-test` | facade-only wheel, composition, native, and contract release checks |
| `research` | `ci-cuda-compile.yml / cuda-compile` | CUDA compile/link surface; GPU runtime remains separate |

The lane audit verifies the referenced workflow/job, trigger, budget, declared
parallelism, and CTest selector. Repeated-run feedback, resource, and flake
budgets remain evidence obligations rather than assumptions in this manifest.

## Architecture Guard Manifest

This directory hosts the checked-in manifest for `tests/architecture/`:

- `architecture_guard_suite.json` — structural and behavioral architecture
  guards an ordinary code change can break.

Run it via `tools/runners/run_pytest_suite.py --suite tests/suites/architecture_guard_suite.json`.
(`governance_audit_suite.json` and the `governance_audit` marker were retired in
PR `#355`; see [docs/engineering/testing_and_ci.md](../../docs/engineering/testing_and_ci.md).)

## Tiers

- `smoke`
  - Fast, high-signal checks allowed to gate CI.
- `focused`
  - Small domain-oriented suites for local pre-merge checks and targeted ownership review.
- `local`
  - Developer-run suites that may be broader or more environment-sensitive than focused suites.
- `manual`
  - Human-invoked checks, diagnostics, or workflows that need judgment or special setup.
- `nightly`
  - Candidate long-running or broad regression coverage for scheduled automation after stabilization.

These Python tiers remain advisory labels for discussing suite intent. Native
CTest entries additionally carry checked-in `fast`, `qualification`,
`nightly`, `release`, or `research` labels in `CMakeLists.txt`; those labels
are the native lane declaration and are selected with `ctest -L`. Promotion
of Python tests into CI happens by editing
`tests/smoke/ci_smoke_suite.json` or `tests/smoke/ci_contract_suite.json`
directly.

Pytest suite manifests may list directories, files, or pytest node IDs. The CI
smoke suite is intentionally explicit (files and node IDs only, no directory
entries) so new tests are promoted deliberately rather than auto-discovered.

Fast meta-tests under `tests/runners/test_pytest_suite_manifests.py` validate
that smoke path entries remain resolvable and that the runtime-facade layering
guard keeps node IDs rather than broad directory entries.

Architecture guard promotion should add files or node IDs to
`tests/smoke/ci_smoke_suite.json` directly. Broad source scans,
release-package generation, retained-artifact verification, and source-admission
workflows are local/manual by default until a cheap smoke-safe subset is split
out and listed explicitly.

## Current Local Residuals

`tests/runtime/air_combat/weapon_guidance_realism/` is a documented local/focused
runtime-realism surface. It uses wrapper modules around capability mixins and is
not listed in the smoke suite. Do not promote the directory wholesale while its
package-level pytest run is failing; split smoke-safe node IDs only after the
runtime expectations are reconciled.
