# Release And Dependency Policy

Language: English canonical; [Chinese companion](release_and_dependency_policy.zh.md).

Document kind: `standard`
Lifecycle: `maintained`
Canonical: `docs/specifications/engineering/release_and_dependency_policy.md`
Owner: `engineering/release`
Last verified: `2026-08-07`

Status: verified baseline for dependency and release governance. The date above
records the historical baseline, not qualification of a later candidate.

This policy defines the minimum release governance surface for Echelon Forge.
Release engineering owns the cross-repository gate; individual content owners
supply their version semantics, scoped claims, and acceptance evidence. This
policy does not assert that a particular checkout is release-ready.
It is intentionally lightweight because the repository does not currently carry
a repository-wide or training-environment lockfile. Scoped lock artifacts may
exist for individual tools or imported resources; they do not establish a fully
resolved project environment.

## Scope

This policy applies to:

- dependency declarations and smoke constraints;
- release candidate preparation;
- source, wheel, binary, documentation, scenario, model, and retained-artifact
  bundles prepared for external consumption;
- third-party source, package, and asset license checks.

It does not make optional dependency groups into reproducible environment locks,
and it does not authorize hard-pinning the full training stack in the smoke
constraints file.

## Dependency Governance

`pyproject.toml` optional dependency groups are capability declarations. They
state which packages are needed for a workflow capability, such as test, RL,
training, world-model, or dev convenience. They do not prove an exact resolved
environment.

`requirements/constraints-smoke.txt` is the CI/smoke reproducibility entry
point. The constraints file and the CI workflows that consume it are the
authoritative package inventory; prose must not maintain a narrower duplicate
list. As verified on `2026-08-07`, the constrained surface covers direct
smoke/lint/coverage dependencies such as `pytest`, `numpy`, `ruff`, `gymnasium`,
`coverage`, and `gcovr`, plus Python build frontend/backend packages used when
package build/install smoke is deliberately exercised.

It must not grow into a hidden training lockfile. Do not add hard pins for
`torch`, `stable-baselines3`, `tensorboard`, or similar optional
training/experiment packages unless a consuming CI lane requires them or a
separate training lock policy is approved. Constraining `gymnasium` for current
smoke and coverage lanes proves only that interface dependency boundary; it does
not resolve or lock a training environment.

Training and experiment reproducibility must record the resolved environment
with the run artifact until a dedicated lockfile exists. At minimum, record:

- Python version and platform;
- `python -m pip freeze --all` output;
- CUDA, accelerator, driver, or compiler details when relevant;
- scenario/config identifiers and run artifact checksums.

## Version Governance

Release candidates must review both project version surfaces:

- CMake: `project(EchelonForge VERSION ...)` in `CMakeLists.txt`;
- Python distribution: `[project].version` in `pyproject.toml`.

For a release tag, the CMake project version and Python distribution version
must either match or carry an explicit release-note exception explaining why the
native and Python artifacts are intentionally versioned differently.

As verified on `2026-08-07`, `CMakeLists.txt` and `pyproject.toml` both declare
`0.2.0`. This observation is not a permanent waiver: every release checklist
must re-read both files and either confirm synchronization or record an approved
exception before a release tag is cut.

## Release Gate

A release candidate must not be published until the release owner records:

- version synchronization or an approved version mismatch exception;
- smoke validation using the maintained smoke dependency entry point;
- CHANGELOG or release-note coverage for user-visible changes, dependency
  policy changes, compatibility breaks, and known residuals;
- a release checklist result that names the exact commit, artifact set,
  validation commands, and unresolved risks;
- third-party package, source, model, media, scenario, and retained-artifact
  license review;
- asset provenance review for redistributed files, including generated,
  downloaded, converted, or extracted assets.

The [release preparation checklist](../../guides/engineering/release_preparation.md)
gives the steps. A missing or failed required check stops publication.

## Delivery Channels

- `main` is the development line. It honors the
  [compatibility lifecycle](../../../CONTRIBUTING.md#compatibility-lifecycle) and
  promises nothing more.
- A development snapshot or preview passes the gate above, with its files,
  platforms and limits stated. It is not a stable or long-term-support release.
- A stable release or support period needs a separate maintainer decision.
- Existing GitHub Releases are historical review evidence, not software releases.

Only the owner publishes. Merging, tagging or passing CI does not.

## Third-Party And Asset Gate

Before release, check the license and redistribution status for:

- repository license and `THIRD_PARTY_NOTICES.md`;
- CMake `FetchContent` dependencies and any vendored source;
- Python dependencies used by the released artifact or smoke/install path;
- model, media, scenario, data, calibration, and retained evidence artifacts;
- generated or converted assets whose original source license may still apply.

Release artifacts must not include assets with unknown provenance, incompatible
redistribution terms, missing attribution, or unclear generated/converted
ownership. If an asset is needed for local research but not release-safe, keep
it out of the release bundle and document the exclusion.

## Maintenance Rules

- Keep smoke constraints small and scoped to the smoke lane.
- Treat every lockfile as a separately scoped governance artifact with explicit
  ownership; do not infer repository-wide reproducibility from a tool-local lock.
- Update this policy when CI dependency installation, release packaging, or
  third-party asset handling changes.
- Do not treat a passing local training run as release dependency evidence
  unless its resolved environment and artifact provenance were recorded.
