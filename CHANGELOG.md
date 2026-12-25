# Echelon Forge Change Log

This is the canonical change-note entry point for owner-selected external
software snapshots and releases. The [release policy](docs/specifications/engineering/release_and_dependency_policy.md)
defines publication requirements; the [release preparation checklist](docs/guides/engineering/release_preparation.md)
describes how to prepare and verify a candidate. Project direction belongs to
the [domain maturity and roadmap](docs/domains/status_and_roadmap.md) and its
owning architecture decisions, not this change log.

Routine PRs do not require a change-log entry. When the owner selects a release
candidate, assemble a concise note from the existing PR/issue and contract
records. Record the proposed delivery channel and identifier, comparison base,
notable user-visible changes, dependency policy changes, compatibility breaks
and affected consumers, migration or unsupported transitions, known
limitations, intended artifact/platform scope and exclusions. Review the note
against actual code and evidence; do not copy a generated commit list as a
substitute for review.

For a publication candidate, freeze its reviewed note before qualifying its
exact Git revision. A dry-run-only note can remain in the candidate's packet
without adding a software-release entry here. Record the actual revision/tree,
artifact checksums, validation and approval in the packet and, if published,
its release record. Link this
change log at that revision rather than maintaining a second long-form change
log in GitHub Releases. An entry here is not itself a publication, qualification
result, or support promise.

There is no software-release entry recorded in this change log yet. The
existing [historical review evidence](https://github.com/Void0312Aurora/Echelon-Forge/releases)
retains its original evidence-only classification; it is not reclassified as
software distribution. The version declared by the source tree alone is not a
release or compatibility guarantee.
