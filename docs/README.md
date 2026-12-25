# Echelon Forge Documentation

Language: English (`docs/README.md`) | [简体中文](README.zh.md)

Use living documentation to understand the current software, its accepted
contracts, and maintained developer tasks. Git history is the archive for retired
generic reports and work logs. Specialized technical records and required
evidence remain where their owners and real consumers need them.

## Start Here (2026-12 Living Core Docs)

1. **[Architecture Overview](architecture/overview.md)** — C++/Python runtime topology, build targets, live architecture invariants, layer ownership, and [availability and support boundaries](architecture/overview.md#5-availability-and-support-boundaries).
2. **[Domain Maturity & Roadmap](domains/status_and_roadmap.md)** — Honest capability matrix across Air, Naval/CSG, Ground, Joint, Viz, and GPU, plus next engineering directions.
3. **[Testing & CI Guide](guides/engineering/testing_and_ci.md)** — Dependency setup, complete Windows Qualification, focused checks, and coverage boundaries.
4. **[Code Navigation](reference/architecture/code_navigation.md)** — Developer question to implementation owner and existing verification.
5. **[Source evaluation](../README.md#quick-start-build--test)** — A bounded first-run path without optional training dependencies; [change notes](../CHANGELOG.md) and [release preparation](guides/engineering/release_preparation.md) distinguish candidate verification and actual distribution.
6. **[Contribution policy](../CONTRIBUTING.md)** — Existing issue-first participation model; use the [public feedback routes](../README.md) or [security policy](../SECURITY.md) as appropriate.

## Project Direction and RFCs

The following links provide a project-level entry point to the cross-cutting
architecture and engineering work; the domain-specific capability matrix above
remains the domain owner. These directions can progress in parallel and are not
release milestones, delivery dates, or evidence of implementation. Read each
issue for its live scope, disposition and acceptance evidence rather than treating
this index as another issue-status register.

- **World and runtime architecture:** [World and Dynamics (#545)](https://github.com/Void0312Aurora/Echelon-Forge/issues/545), [Agency, Command, Communication and Information (#549)](https://github.com/Void0312Aurora/Echelon-Forge/issues/549), and [Asset Architecture (#564)](https://github.com/Void0312Aurora/Echelon-Forge/issues/564).
- **Composition foundation and developer access:** [Kernel composition (#558)](https://github.com/Void0312Aurora/Echelon-Forge/issues/558), [Kernel usage example (#611)](https://github.com/Void0312Aurora/Echelon-Forge/issues/611), and [general-purpose Consumer SDK (#636)](https://github.com/Void0312Aurora/Echelon-Forge/issues/636). The SDK design is not equivalent to the current documented same-build interfaces.
- **Engineering assurance:** [CI change-impact scheduling (#606)](https://github.com/Void0312Aurora/Echelon-Forge/issues/606), [external component adoption (#631)](https://github.com/Void0312Aurora/Echelon-Forge/issues/631), and [community readiness (#647)](https://github.com/Void0312Aurora/Echelon-Forge/issues/647). These engineering workstreams do not narrow the underlying architecture goals.

## General Engineering by Document Type

| Type | Maintained documents |
| --- | --- |
| Architecture | [System topology and live gates](architecture/overview.md) |
| Specifications | [Release and dependencies](specifications/engineering/release_and_dependency_policy.md) ([中文](specifications/engineering/release_and_dependency_policy.zh.md)), [worktree and path policy](specifications/engineering/worktree_and_path_policy.md) ([中文](specifications/engineering/worktree_and_path_policy.zh.md)), [binding registration order](specifications/python/binding_registration_order.md) ([中文](specifications/python/binding_registration_order.zh.md); proposed) |
| Decisions | [Policy observation/action admission (#238)](decisions/policy_observation_action_contract_adr.md) ([中文](decisions/policy_observation_action_contract_adr.zh.md); accepted) |
| Reference | [Code navigation by developer task](reference/architecture/code_navigation.md) ([中文](reference/architecture/code_navigation.zh.md)), [composition implementation reference](reference/architecture/composition_migration.md) ([中文](reference/architecture/composition_migration.zh.md)) |
| Guides | [Testing and CI](guides/engineering/testing_and_ci.md), [release preparation](guides/engineering/release_preparation.md) ([中文](guides/engineering/release_preparation.zh.md)), [worktree setup and repair](guides/engineering/worktree_setup_and_repair.md) ([中文](guides/engineering/worktree_setup_and_repair.zh.md)) |

Types come first and topics second. Add tutorials or explanations only for an
independent reader task; do not create empty categories, duplicate standards, or
old-path forwarding pages. A directory does not approve a proposed contract.
Source-tree READMEs remain concise local responsibility and implementation routes,
not a second copy of the general specifications.

## Specialized Material and Retained Paths

These are owner-maintained simulation, domain, training, presentation, or research
materials, not a parallel general-engineering classification. Their technical
meaning, data, and necessary provenance are outside a generic directory cleanup.

| Owner area | Contents and reason to retain its path |
| --- | --- |
| [architecture/](architecture/README.md) | [Specialized contracts/proposals](architecture/standards/README.md), information-state census, and bounded native reference evidence; preserve technical adjudications and frozen identities. |
| [domains/](domains/README.md) | [Status & Roadmap](domains/status_and_roadmap.md), [Air](domains/air/README.md), [Naval](domains/naval/README.md), [Ground](domains/ground/README.md), [Joint](domains/joint/README.md) |
| [operations/](operations/README.md) | [Scenario configuration](operations/howto/scenario_configuration_guide.md) maps professional tasking/mission fields; [spectator operation](operations/howto/visualization_guide.md) is an end-to-end native/replay and source-capability task, including its setup. [Engine capabilities](operations/reference/engine_capabilities.md) and [physics inventory](operations/reference/physics_engine_inventory.md) describe bounded simulation behavior. |
| Fixed-physics contract | [Native environment registry](engineering/reference/native_environment_registry.md) ([中文](engineering/reference/native_environment_registry.zh.md)) owns refused physics overrides and replay limits, not a general environment-variable registry. |
| [learning/](learning/README.md) | [Policy Execution Architecture](learning/standards/policy_execution_architecture.md) |
| [systems/](systems/README.md) | [Gradient Realism Principles](systems/standards/gradient_realism_principles.md), [Environment](systems/environment/README.md) |
| [research/](research/README.md) | [Book/PDF Sources](research/sources/README.md), [Public Data Admission](research/standards/public_data_source_admission.md) |

In particular, OOB provenance files, EW fixtures, fixed-physics parameters, and the
RFC458 manifest/retrieval records retain their paths and ownership. Do not delete
a dated record solely because it looks historical: check scenario/test/tool and
human readback consumers first. Splitting or moving specialized conclusions or
required evidence needs a separate owner decision. Proposals retained in the
specialized index do not become accepted ADRs through this reorganization.

## Authority Rule

Distinguish three kinds of authority rather than treating all documents and
code as one flat hierarchy:

- **Descriptive authority:** Current source code, scenarios, configurations,
  and actual execution evidence establish what the software *currently does*.
- **Normative authority:** Accepted architecture decisions, approved technical
  standards, and maintained contracts establish what implementations are
  *expected to satisfy*.
- **Historical evidence:** Dated task reports, acceptance records, and past CI
  results describe a specific revision or run, not current status.

When descriptive and normative sources disagree, investigate whether
implementation drift, obsolete documentation, or an approved design change
caused the mismatch and resolve it through maintainer review. Do not silently
edit a normative standard to bless drift, do not treat retired prose as current
merely because it is documented, and do not treat passing tests alone as proof
of full architectural conformance. Historical review packets retired in 2026-12
remain recoverable via `git log` / `git show <commit>:<path>`.
