# Test Suites

`tests/suites/` previously stored advisory suite/matrix metadata. The draft
`test_system_matrix.json`, `contract_system_matrix.json`, and
`focused_runtime_suite.json` files have been removed: they were not wired into
any runner or CI step, and the meta-tests policing their cross-file consistency
were enforcing documentation rather than behavior.

## Current CI Wiring

The maintained Python smoke inputs are executed through `tools/runners/`:

- `tests/smoke/ci_smoke_suite.json` — the maintained pytest smoke gate.
- `tests/smoke/ci_contract_suite.json` — the maintained JSON contract smoke gate.

These live under `tests/smoke/`, not `tests/suites/`. Native tests are selected
directly with CTest lane labels and the `ef_test_all` target; workflows also
execute focused checks explicitly.

The five CI lanes are mirrored in `tests/suites/ci_lane_manifest.json` and
checked by `tools/runners/audit_ci_lanes.py`. The manifest maps each lane to an
existing workflow job, runner, timeout, build/test parallelism, and native CTest
label; it is metadata, not an execution router or a pytest registration list,
and does not change branch protection. The current mapping is:

| Lane | Workflow job | GitHub check display name | Primary audience |
| --- | --- | --- | --- |
| `fast` | `ci-smoke.yml / fast` | `fast / native labels and runner metadata` | low-cost native and runner metadata feedback |
| `qualification` | `ci-smoke.yml / p5b-windows-qualification` | `qualification / Windows native` | supported Windows native qualification |
| `nightly` | `coverage-baseline.yml / coverage-baseline` | `nightly / coverage baseline` | scheduled coverage baseline and retained artifacts |
| `release` | `ci-smoke.yml / build-and-test` | `release / Linux facade and wheel` | facade-only wheel, composition, native, and contract release checks |
| `research` | `ci-cuda-compile.yml / cuda-compile` | `research / CUDA compile` | CUDA compile/link surface; GPU runtime remains separate |

The lane audit verifies the referenced workflow/job, trigger, budget, declared
parallelism, and CTest selector. Repeated-run feedback, resource, and flake
budgets remain evidence obligations rather than assumptions in this manifest.

The configured CTest inventory is checked separately by
`tests/architecture/build_system/test_ctest_lane_labels.py`; manifest consistency
alone is not evidence that native lane labels select real tests.

## Focused Architecture Checks

Run architecture checks directly from their owning semantic directory, without
an architecture-wide manifest or registration chain:

```bash
cmo_python -m pytest tests/architecture/information_state -q
```

Use the setup required by that selection; see
[docs/engineering/testing_and_ci.md](../../docs/engineering/testing_and_ci.md).
The full architecture tree is not implicitly covered by CI.

## Explicit Smoke Selection and Parser Support

Native CTest entries carry `fast`, `qualification`, `nightly`, `release`, or
`research` labels in `CMakeLists.txt` and are selected with `ctest -L`.
Promotion of Python tests into smoke happens by editing
`tests/smoke/ci_smoke_suite.json` or `tests/smoke/ci_contract_suite.json`
directly.

Pytest suite manifests may list directories, files, or pytest node IDs. The CI
smoke suite is intentionally explicit (files and node IDs only, no directory
entries) so new tests are promoted deliberately rather than auto-discovered.
The shared parser in `python/testing/suite_manifest.py` resolves each base path
and preserves node-ID suffixes for pytest. Missing paths fail before execution;
generic parser/runner tests remain under `tests/runners/`. This support does not
require each architecture test to register in a second list.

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
