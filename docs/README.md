# Echelon Forge Documentation

Language: English (`docs/README.md`) | [简体中文](README.zh.md)

Use this index to find maintained material. Git history and the original issue or PR preserve dated records. Keep required evidence, fixtures, and machine-consumed files in their supported locations.

## Start here

1. **[Architecture Overview](architecture/overview.md)** — C++/Python runtime topology, build targets, live architecture invariants, and layer ownership.
2. **[Domain Maturity & Roadmap](domains/status_and_roadmap.md)** — Honest capability matrix across Air, Naval/CSG, Ground, Joint, Viz, and GPU, plus next engineering directions.
3. **[Change maintained documentation](guides/engineering/documentation_changes.md)**, **[work with linked checkouts](guides/engineering/linked_worktrees.md)**, or **[check changed source files](guides/engineering/check_changed_source.md)**.
4. **[Architecture Standards & ADRs](architecture/standards/README.md)** — Categorized index of retained technical contracts and ADRs (`#229`, `#236`, `#237`, `#238`, `#239`, `#251`).

## Where generic engineering prose belongs

Use one primary purpose and one canonical home. Keep maintained language companions together, and do not add forwarding pages just to preserve retired paths.

| Purpose | Canonical home | Current examples |
| --- | --- | --- |
| System structure, ownership, boundaries | `architecture/` | [Architecture overview](architecture/overview.md) |
| Normative standards and contracts | `specifications/` | [Release and dependency policy](specifications/engineering/release_and_dependency_policy.md), [worktree and path policy](specifications/engineering/worktree_and_path_policy.md) |
| Accepted decisions and rationale | `decisions/` | |
| Descriptive material for lookup | `reference/` | |
| Steps for accomplishing a task | `guides/` | [Documentation changes](guides/engineering/documentation_changes.md), [linked checkouts](guides/engineering/linked_worktrees.md) |
| Sequenced learning | `tutorials/` | |
| Concepts and background | `explanations/` | |

Add a subject subdirectory only when needed. Do not create empty categories. Standard root files such as `CONTRIBUTING.md` stay at their established paths.

## Retained topic-first navigation

Specialized material and machine-consumed records still use their existing paths. The table is navigation for retained content, not the placement rule for new generic prose.

| Area | Contents |
| --- | --- |
| [architecture/](architecture/README.md) | [Overview](architecture/overview.md), [Standards & ADRs](architecture/standards/README.md), [Information-State Truth-Leak Inventory](architecture/reference/information_state_truth_leak_inventory.md) |
| [domains/](domains/README.md) | [Status & Roadmap](domains/status_and_roadmap.md), [Air](domains/air/README.md), [Naval](domains/naval/README.md), [Ground](domains/ground/README.md), [Joint](domains/joint/README.md) |
| [operations/](operations/README.md) | [Scenario Configuration Guide](operations/howto/scenario_configuration_guide.md), [Visualization Guide](operations/howto/visualization_guide.md), [Engine Capabilities](operations/reference/engine_capabilities.md), [Physics Inventory](operations/reference/physics_engine_inventory.md), [Code Layer Map](operations/reference/src_layer_map.md) |
| Engineering material retained at existing paths | [Mixed Testing & CI Guide](engineering/testing_and_ci.md), [Native Environment Registry](engineering/reference/native_environment_registry.md) |
| [learning/](learning/README.md) | [Policy Execution Architecture](learning/standards/policy_execution_architecture.md) |
| [systems/](systems/README.md) | [Gradient Realism Principles](systems/standards/gradient_realism_principles.md), [Environment](systems/environment/README.md) |
| [research/](research/README.md) | [Book/PDF Sources](research/sources/README.md), [Public Data Admission](research/standards/public_data_source_admission.md) |

## Authority rule

- **Descriptive:** current code, configuration, and directly observed results describe what the software does.
- **Normative:** accepted decisions, maintained standards, and supported contracts describe what the software should do.
- **Historical:** dated task reports, acceptance records, and CI runs describe their recorded revision, not current status.

When implementation and a maintained requirement disagree, establish whether the code drifted, the documentation is obsolete, or an approved change superseded the requirement. Take unresolved discrepancies to the existing owner and maintainer review process. Do not revise a standard merely to match drift or treat retired guidance as current because it is still in Git. A passing check does not supersede an accepted requirement.

Use `git log -- <old-path>` to find revisions of retired prose and `git show <commit>:<old-path>` to inspect a specific version. This history is evidence of what was recorded then, not where new guidance belongs.
