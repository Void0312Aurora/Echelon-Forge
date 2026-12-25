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

- [AGENTS.md](AGENTS.md) for the concise architecture and ownership routing entry point
- [README.md](README.md) for project layout, build flow, and validation entrypoints
- [docs/README.md](docs/README.md) for maintained documentation navigation and authority rules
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

## Architecture conformance, ownership, reuse-first, and migration closure

Before a nontrivial generic engineering change, locate the relevant accepted
architecture decision, owning module, public/internal boundary, and existing
implementation that may already satisfy the need. Start from
[AGENTS.md](AGENTS.md), [docs/architecture/overview.md](docs/architecture/overview.md),
and the owning tree README, then inspect the actual code rather than relying
only on document headings.

- **Reuse before reimplementation:** Use existing maintained facilities where
  their contracts fit. Do not duplicate maintained helpers, force reuse across
  semantically different functions, or introduce speculative abstractions
  without a second real consumer.
- **Respect accepted architectural decisions:** If a task conflicts with an
  accepted decision or boundary, do not silently bypass it or build a parallel
  subsystem. Explain the mismatch and obtain a scoped decision through the
  existing issue/ADR review process first.
- **Resolve authority conflicts honestly:** Distinguish descriptive authority
  (what current code and execution do), normative authority (what accepted
  architecture/standards require), and historical evidence (dated reports/runs).
  See [docs/README.md](docs/README.md#authority-rule). Do not silently edit a
  specification to bless drift or treat retired prose as current.
- **Close generic migrations:** A migration is not complete merely because the
  replacement landed. Reconcile affected callers, references, CI/test selectors,
  and living documentation together; retire superseded internal generic
  facilities when no legitimate consumer remains, and preserve real external
  contracts and meaningful historical records. Do not leave permanent
  re-export shells solely for internal historical continuity.
- **Proportionate evidence without bureaucracy:** For changes that materially
  affect ownership, dependency boundaries, new abstractions, or architecture,
  state the owner, reuse decision, and migration closure in the PR description.
  Routine local changes do not require a design report, per-task ADR, or
  permanent exception ledger. A passing CI run does not override a demonstrated
  architectural inconsistency.

## Compatibility lifecycle

Internal module paths, private helpers/classes, historical task interfaces,
redundant re-exports, and test-only entry points do not acquire an indefinite
backward-compatibility promise merely by existing. The default for obsolete
internal generic infrastructure is coordinated migration and deletion, not
preservation through forwarding shims.

EF is in active pre-release development. Availability in a checkout, a CMake
target, an exported native symbol, an installed module, a version string or a
passing test does not by itself grant source/API, ABI, wire, persistent-format
or semantic compatibility across revisions. Read the
[availability and support boundaries](docs/architecture/overview.md#5-availability-and-support-boundaries)
and the owning contract:

- Internal and diagnostic interfaces have their documented purpose and
  consumers, not an indefinite external support promise.
- Maintained same-build interfaces (for example, the
  [Kernel source targets](native/kernel/README.md) and
  [RuntimeFacade production boundary](src/runtime/facade/README.md)) support
  their selected build and owner contracts, not arbitrary independently built
  or cross-version consumers.
- Experimental/preview interfaces and artifacts may change, within their
  declared scope and any actual commitments. A preview does not freeze
  unrelated internals.
- Explicitly versioned external or persisted contracts retain their stated
  compatibility obligations. For example, preserve the selected
  [detached identity artifact reader](python/runtime_contracts/README.md#public-identity-projection-p3-b-maintained-detached-v1-contract)
  and the [spectator frame reader contract](docs/architecture/standards/spectator_presentation_boundary_adr.md)
  within the support ranges those owners document; neither establishes a
  general public SDK. [#636](https://github.com/Void0312Aurora/Echelon-Forge/issues/636)
  owns the broader public contract design and qualification.

- **Retain compatibility only for concrete obligations:** Preserve supported
  public or external contracts, persisted-data/checkpoint readers, intentional
  interface adapters/facades, explicit optional-dependency support, and bounded
  approved transitions. Do not mistake an active adapter, optional-dependency
  fallback, or versioned contract for a dead shim merely because its name
  contains `compat` or `legacy`.
- **Check reachability and close the full export surface before removal:** Check
  callers, dynamic import strings, package `__all__` and lazy `__getattr__`
  exports, CMake/wheel install rules, workflows, documented commands, and tests.
  A spelling-only or identity-only test does not make an internal path a
  supported contract; preserve tests of real behavior and supported contracts.
  Where public status or external obligations are unclear, obtain a scoped
  maintainer decision before breaking them.
- **Bound any required transition without new bureaucracy:** When a temporary
  compatibility bridge is genuinely required, record its supported consumer,
  reason, and concrete retirement condition (for example, migration complete or
  supported format retired) in the existing issue, PR, or maintained interface
  documentation, and delete it once the condition is met. Do not add a
  permanent compatibility ledger, automated deprecation framework, or numerical
  deletion quota.

For a user-visible break, use the existing PR Intent/Approach/Risks sections
(and an existing issue or owner contract where needed): identify the concrete
affected maintained/public consumers, documented command or artifact contract;
what changes and which version/format is affected where applicable; migration
or explicitly unsupported transition; and a retirement condition for a
required bridge. Explain breaks to experimental consumers without inventing an
indefinite compatibility obligation. Retain the applicable existing verification
and [release-note policy](docs/specifications/engineering/release_and_dependency_policy.md).
This is change-specific review information, not an additional routine PR gate;
coordinated internal migrations continue under the existing policy.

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

Use the repository-local environment and the maintained commands in the
[Testing & CI Guide](docs/guides/engineering/testing_and_ci.md), including explicit
interpreter selection and the complete build targets for the selected lane.
The root [Quick Start](README.md#quick-start-build--test) is a bounded native
check, not full Qualification. Run narrower targeted tests when your change only
touches a maintained slice and report that scope.

## Documentation Rules

- English `.md` files are the canonical maintained documents
- Chinese `.zh.md` files are companion documents where maintained; keep living
  companion documents factually aligned with their English canonical pages
- keep one language per file body whenever practical
- preserve repository paths, command lines, identifiers, and code fences
- organize general engineering documents by type, then topic; use the
  [documentation map](docs/README.md#general-engineering-by-document-type) for
  placement and protected specialized material, rather than duplicating guidance
- retire obsolete living documents (both English and Chinese companions) rather
  than maintaining dead prose; Git history is the archive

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
