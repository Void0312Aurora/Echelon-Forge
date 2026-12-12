# Contributing

## Current Collaboration Model

This repository is currently maintained in a conservative, owner-led mode.

This is partly a maintainer-capacity boundary. Large parts of the project have
been built through rapid, AI-assisted exploratory engineering, and the owner is
still consolidating implementation knowledge, validation boundaries, and
GitHub collaboration workflow. The contribution process is therefore kept
deliberately narrow until the maintained surfaces are easier to review.

- The default assumption is that planning, implementation, and release
  decisions stay with the repository owner.
- External pull requests are not the primary development path for the project
  at this stage.
- Small bug reports, factual corrections, and scoped clarifications are more
  useful than broad unsolicited redesign proposals.

If you want to suggest a non-trivial change, open an issue first and wait for
scope confirmation before investing in a pull request.

## Before Opening Work

Please check the following first:

- [README.md](README.md) for project layout, build flow, and validation entrypoints
- [docs/README.md](docs/README.md) for maintained documentation navigation
- [SECURITY.md](SECURITY.md) before reporting anything security-sensitive

For changes that affect architecture, runtime contracts, or maintained
documentation, include the relevant document or test references in your issue
or proposal.

## Pull Request Expectations

Unsolicited pull requests may be closed when they:

- change architecture without prior discussion
- introduce large dependency, packaging, or build-policy shifts
- add generated artifacts, datasets, or bulky experiment outputs
- bypass existing naming, layering, or documentation conventions

If a pull request is invited or clearly in-scope, keep it focused:

- prefer small diffs over bundled refactors
- update documentation when behavior or operator workflow changes
- add or adjust tests when contracts or maintained behavior change
- avoid mixing unrelated cleanup into the same change

## Maintenance and defensive boundaries

- Validate required external inputs at their owning ingress boundary. Use an
  explicit error for invalid required data and documented defaults only for
  optional inputs. Do not repeat the same validation in downstream helpers.
- Catch only the failures a fallback is meant to handle, in the smallest
  practical scope. Unexpected implementation failures must remain observable.
  A top-level CLI that reports failures and exits unsuccessfully is a separate
  error-reporting boundary, not a silent fallback.
- Validate raw values before lossy formatting, clipping, or sanitization. Tests
  should assert observable contracts and invariants rather than duplicate an
  implementation or pin incidental internal structure.
- Retire obsolete maintenance tools after checking imports, direct CLI use,
  documented runbooks, tests, and workflows. Prefer Git history over in-tree
  archives for retired scripts. Preserve active and intentionally supported
  standalone tools.
- Keep temporary worktree logs, review-recovery reports, local paths, and
  transient audit output out of commits. Record validation evidence in the
  corresponding issue/PR; keep reusable tests and maintained documentation
  in the repository. Review the staged diff before committing.

## Compatibility lifecycle

Obsolete internal module paths, aliases, forwarding exports, private helpers,
and test-only entry points have no default compatibility guarantee. When their
maintained generic callers can migrate together, use the authoritative owner
and remove the obsolete path in the same change. Delete unused historical
routes rather than replacing them with another alias.

Before removal, check callers, dynamic import strings, package exports,
documented commands, workflows, and tests. A test of a spelling alone does
not make it a supported interface; preserve tests of actual contracts. Keep
supported public or external interfaces, persisted-data readers, intentional
adapters, and promised optional-dependency support. If the obligation is
unclear, verify it before breaking the interface.

A necessary transition must identify the supported consumer, reason, and
retirement condition in the existing issue, pull request, or maintained
interface documentation. No separate register is needed.

## Semantic naming

Maintained files, functions, types, fixtures, scripts, build targets, options,
and CI identifiers must describe their stable purpose or responsibility.
Do not embed historical issue/work-package numbers, delivery phases, batches,
temporary gates, or task priorities, even beside a descriptive suffix.
Use semantic names from initial implementation; delete temporary assets when
their task ends, or rename justified survivors after obsolete assets retire.

Protocol/API/schema versions, standards, mathematical indices, runtime stages,
and real experiment identities may retain meaningful numbers. Verify ambiguous
names and their consumers before changing them. Historical reports, provenance
comments, issue links, and Git history retain their original identifiers.

Update callers, selectors, imports, build/CI dependencies, and living links
together. Check external compatibility before renaming public identities; do
not add permanent aliases merely to preserve a task number. Apply this policy
through ordinary review and existing tools, without a naming registry or a
regex-based meta-test. Confirmed new/renamed violations must be corrected before
merge; subjective naming preferences remain non-blocking.

## Local Validation

Use the repository-local environment and maintained helpers described in
[README.md](README.md).

Typical Linux/macOS validation flow:

```bash
source .venv/bin/activate
cmake -S . -B build-workshop -DCMAKE_BUILD_TYPE=Release
cmake --build build-workshop --target ef_core ef_py -j2
source tools/maintenance/cmo_env.sh
cmo_env_validate
cmo_python tools/runners/run_pytest_suite.py --suite tests/smoke/ci_smoke_suite.json
```

Run narrower targeted tests when your change only touches a maintained slice. For standalone formatting and lint commands, see [check changed source files](docs/guides/engineering/check_changed_source.md).

## Documentation Rules

- English `.md` is canonical; maintain Chinese `.zh.md` companions where supported. Keep each prose body in one language where practical, with matching semantics rather than literal translation.
- Use the [documentation index](docs/README.md) for type-first placement and its [authority rule](docs/README.md#authority-rule) for normative, descriptive, and historical sources.
- Use source-local READMEs for orientation and links, not duplicate standards or long procedures.
- Update affected living docs in the same change or migration stack. For moves and removals, follow the [documentation changes guide](docs/guides/engineering/documentation_changes.md).

## Licensing Status

The project is licensed under the Apache License, Version 2.0. See
[LICENSE](LICENSE).

Unless explicitly stated otherwise, any contribution intentionally submitted
for inclusion in this repository is submitted under the same Apache-2.0 terms.

Third-party assets, datasets, generated artifacts, and copied upstream code
must include their own source and license information. Do not add material with
unclear redistribution rights. See [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)
for the current local notice inventory.

## Communication Style

When opening issues or proposed changes:

- state the observed problem first
- point to the file, command, scenario, or test involved
- separate confirmed facts from proposed interpretation
- keep screenshots and logs trimmed to the relevant failure surface
