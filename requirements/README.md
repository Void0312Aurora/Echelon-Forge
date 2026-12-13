# Requirements Governance

Language:
- English canonical: `README.md`

This directory records dependency inputs that are narrower than a full release
or experiment lockfile.

## Files

- `test.txt`: direct dependencies shared by source, contract, and native Python
  tests, including JSON Schema validation. Install this file without installing
  the project or invoking its CMake build backend.
- `constraints-smoke.txt`: lightweight version constraints for test, lint, build,
  and coverage resolution. Constraints restrict installed packages; they do not
  install those packages themselves.

## How To Use

For the maintained test loop, use the shared installation input and constraints:

```bash
python -m pip install --upgrade pip -c requirements/constraints-smoke.txt
python -m pip install -r requirements/test.txt -c requirements/constraints-smoke.txt
# Add the tools needed by the selected lane:
python -m pip install -c requirements/constraints-smoke.txt ruff
# Instrumented coverage adds gcovr; coverage is already in test.txt.
```

Source-only tests do not need a native build. Native tests still need the local
C++/Python extension, built separately with CMake; dependency installation does
not satisfy that requirement. Expose the build with `tools/maintenance/cmo_env.sh` or
`tools/maintenance/cmo_env.ps1`, and run the selected suite from the repository
virtual environment.

## Scope Rules

Optional dependency groups in `pyproject.toml` are capability declarations.
They describe what a workflow may need, such as smoke tests, linting, RL
imports, training, world-model utilities, or local development convenience.
They are not reproducible environment locks. The `lint` group declares the
`ruff` gate that CI installs directly; `dev` stays the superset that also
covers it.

The `test` extra exposes the same core dependencies to package consumers, but
installing the package may invoke its native build backend. Keep `test.txt` as
the direct source-only/CI installation input instead of using `pip install .[test]`
for tooling that does not need that build. The two interfaces have distinct
consumers; neither needs a synchronization meta-test.

`test.txt` is the shared direct installation input; `constraints-smoke.txt`
bounds dependency resolution but is not a full reproducible lockfile. Both
should stay small and should not
hard-pin the full training or experiment stack, including `torch`,
`stable-baselines3`, or `tensorboard`. The current `gymnasium` constraint serves
the smoke and coverage interface boundary; it is not a training-environment
lock.

Training and experiment runs still need their own environment evidence. Until a
dedicated lockfile policy exists, record the resolved environment with the run
artifact, for example:

```bash
python -m pip freeze --all > run_pip_freeze.txt
```

When a future lockfile is introduced, it should be documented as a separate
release or experiment contract rather than being inferred from the smoke
constraints.

## Update Rules

- Update `constraints-smoke.txt` when CI Python support, direct
  smoke/lint/coverage installs, or `pyproject.toml` build-system requirements
  change.
- Keep environment markers only where they can still select a branch. The
  project declares `requires-python = ">=3.10"`, so a `python_version < "3.9"`
  branch is unreachable and must not be carried as pseudo-compatibility.
- Keep constraints broad enough for patch-level updates, but narrow enough to
  prevent surprising major-version changes in the smoke lane.
- Do not add optional training, RL, or world-model packages merely because they
  appear in `pyproject.toml` optional dependency groups.
- Validate changes with every consuming smoke or coverage workflow before
  treating them as release evidence.

See the [release and dependency policy](../docs/specifications/engineering/release_and_dependency_policy.md)
for release gates and the release-owner/content-owner boundary.
