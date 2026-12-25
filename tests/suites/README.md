# Test Suites

`tests/suites/` previously stored advisory suite/matrix metadata. The draft
`test_system_matrix.json`, `contract_system_matrix.json`, and
`focused_runtime_suite.json` files have been removed: they were not wired into
any runner or CI step, and the meta-tests policing their cross-file consistency
were enforcing documentation rather than behavior.

## Current CI Wiring

The maintained Python smoke inputs are executed through `tools/runners/`:

- `tests/smoke/ci_smoke_suite.json` — the maintained pytest smoke gate.
- `tests/smoke/ci_authoring_qualification_suite.json` — focused maintained authoring-owner regression shared by Linux release and Windows native qualification; case-level JUnit results are separate from smoke. This includes the actual Native public owner identity cases (cross-owner currentness, exact publication, retirement/resize, and failed-step recovery) in `tests/runtime/bindings/test_runtime_public_owner_identity.py`; the existing reference-physics behavior file remains selected by smoke alone.
- `tests/smoke/ci_contract_suite.json` — the maintained JSON contract smoke gate.

These live under `tests/smoke/`, not `tests/suites/`. Native tests are selected
directly with CTest lane labels and the `ef_test_all` target; workflows also
execute focused checks explicitly.

The workflows own CI commands; configured CTest labels own native test selection.
Inspect them directly rather than maintain a second workflow/job manifest.
`tests/architecture/build_system/test_ctest_lane_labels.py` checks that focused
qualification entries do not repeat the release aggregate. It is not a mirrored
inventory of every test or CI job.
See the [testing and CI guide](../../docs/guides/engineering/testing_and_ci.md) for
the lane audiences, compatibility check names, and local commands.

## Focused Architecture Checks

Run architecture checks directly from their owning semantic directory, without
an architecture-wide manifest or registration chain:

```bash
cmo_python -m pytest tests/architecture/information_state -q
```

Use the setup required by that selection; see
[Testing & CI Guide](../../docs/guides/engineering/testing_and_ci.md).
Release CI discovers marked source checks across `tests/architecture`, except
the configured CTest-label invariant which runs against its configured build.
This does not promote all architecture behavior into CI.

## Explicit Smoke Selection and Parser Support

Native CTest entries carry `fast`, `qualification`, `nightly`, `release`, or
`research` labels in `CMakeLists.txt` and are selected with `ctest -L`.
Promotion of Python tests into smoke happens by editing
`tests/smoke/ci_smoke_suite.json` or `tests/smoke/ci_contract_suite.json`
directly.

Pytest suite manifests may list directories, files, or pytest node IDs. The CI
smoke suite deliberately selects files and node IDs; directory support is for
focused local runs, not automatic CI promotion. The smoke runner receives
`--pytest-args -m 'not static_check'`: listed mixed files contribute behavior
only. Workflows select static checks separately with `-m static_check`.
The shared parser in `python/testing/suite_manifest.py` resolves each base path
and preserves node-ID suffixes for pytest. Missing paths fail before execution;
generic parser/runner tests remain under `tests/runners/`. This support does not
require each architecture test to register in a second list.

Behavior promotion should add files or node IDs to
`tests/smoke/ci_smoke_suite.json` directly, not copy static-check registration
into the behavior manifest. Broad source scans,
release-package generation, retained-artifact verification, and source-admission
workflows are local/manual by default until a cheap smoke-safe subset is split
out and listed explicitly.

## Current Local Residuals

`tests/runtime/air_combat/weapon_guidance_realism/` is a documented local/focused
runtime-realism surface. It uses wrapper modules around capability mixins and is
not listed in the smoke suite. Do not promote the directory wholesale while its
package-level pytest run is failing; split smoke-safe node IDs only after the
runtime expectations are reconciled.
