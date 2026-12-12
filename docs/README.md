# Echelon Forge Documentation

Language: English (`docs/README.md`) | [简体中文](README.zh.md)

Git history is the archive for historical reviews, dated work packages, and retired governance logs. `docs/` keeps only **living architecture references, technical standards, operational guides, and exact fixture files read by active tests/scenarios**.

## Start Here (2026-12 Living Core Docs)

1. **[Architecture Overview](architecture/overview.md)** — C++/Python runtime topology, build targets, live architecture invariants, and layer ownership.
2. **[Domain Maturity & Roadmap](domains/status_and_roadmap.md)** — Honest capability matrix across Air, Naval/CSG, Ground, Joint, Viz, and GPU, plus next engineering directions.
3. **[Testing & CI Guide](engineering/testing_and_ci.md)** — The five CI lanes (`fast`, `qualification`, `release`, `nightly`, `research`), CTest labels, smoke/contract suites, and local Linux/Windows verification commands.
4. **[Architecture Standards & ADRs](architecture/standards/README.md)** — Categorized index of retained technical contracts and ADRs (`#229`, `#236`, `#237`, `#238`, `#239`, `#251`).

## Documentation Map

| Area | Contents |
| --- | --- |
| [architecture/](architecture/README.md) | [Overview](architecture/overview.md), [Standards & ADRs](architecture/standards/README.md), [Information-State Truth-Leak Inventory](architecture/reference/information_state_truth_leak_inventory.md) |
| [domains/](domains/README.md) | [Status & Roadmap](domains/status_and_roadmap.md), [Air](domains/air/README.md), [Naval](domains/naval/README.md), [Ground](domains/ground/README.md), [Joint](domains/joint/README.md) |
| [operations/](operations/README.md) | [Scenario Configuration Guide](operations/howto/scenario_configuration_guide.md), [Visualization Guide](operations/howto/visualization_guide.md), [Engine Capabilities](operations/reference/engine_capabilities.md), [Physics Inventory](operations/reference/physics_engine_inventory.md), [Code Layer Map](operations/reference/src_layer_map.md) |
| [engineering/](engineering/README.md) | [Testing & CI](engineering/testing_and_ci.md), [Native Environment Registry](engineering/reference/native_environment_registry.md), [Release Policy](engineering/release/README.md), [Workspace Policy](engineering/workspace/README.md) |
| [learning/](learning/README.md) | [Policy Execution Architecture](learning/standards/policy_execution_architecture.md) |
| [systems/](systems/README.md) | [Gradient Realism Principles](systems/standards/gradient_realism_principles.md), [Environment](systems/environment/README.md) |
| [research/](research/README.md) | [Book/PDF Sources](research/sources/README.md), [Public Data Admission](research/standards/public_data_source_admission.md) |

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
