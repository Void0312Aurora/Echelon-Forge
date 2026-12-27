<!--
Reviews follow .github/codex/review-boundaries.md (severity ladder,
review dimensions, convergence protocol). A complete description below is
review input: it lets reviewers check the change against its stated intent
instead of guessing, and keeps review rounds convergent.
Keep PRs single-theme; split unrelated work.
-->

## Intent

<!-- What problem does this solve, and why now? Link the task/issue/plan
document if one exists. -->

## Approach

<!-- The shape of the solution and the key decisions. Call out anything a
reviewer would otherwise have to reverse-engineer: new contracts or contract
version bumps, changed invariants, touched governance boundaries
(fail-closed paths, display/adjudication separation, engine authority).
For changes that materially affect module ownership, dependency boundaries,
new abstractions, or generic migrations, note the owning module, reuse check,
and migration closure (routine local changes do not need a design report).
For a user-visible break, say who is affected, what changes and how to migrate
(see CONTRIBUTING.md's compatibility lifecycle). -->

## Validation

<!-- Test evidence: suites run and their results, new tests added and what
they pin, manual/live verification performed. "CI will tell us" is not
validation. -->

## Risks and residual items

<!-- Known limitations shipped on purpose, accepted residual risks (candidates
for the existing review-boundaries register), follow-up work deferred with rationale.
For a compatibility bridge, say when it can be removed.
An empty section means "none known", not "not considered". -->
