# Repository Agent & Developer Entry Point

This file is a concise routing entry point for developers and coding agents.
It does not duplicate specifications or define a separate agent-only policy;
follow the authoritative documents linked below.

## Authoritative Sources

- **Contribution & engineering governance:** [CONTRIBUTING.md](CONTRIBUTING.md)
  — defensive boundaries, architecture conformance, ownership, reuse-first
  development, migration closure, compatibility lifecycle, semantic naming,
  validation, and documentation rules.
- **Review contract & severity ladder:**
  [.github/codex/review-boundaries.md](.github/codex/review-boundaries.md) —
  blocking vs. non-blocking criteria, complexity/reuse audit, and convergence rules.
- **Documentation map & authority rule:** [docs/README.md](docs/README.md) —
  distinguishes descriptive authority (live code/execution), normative authority
  (accepted architecture/standards), and historical evidence.
- **Architecture topology & live gates:**
  [docs/architecture/overview.md](docs/architecture/overview.md),
  [specialized contracts/proposals](docs/architecture/standards/README.md), and the
  accepted [policy observation/action decision](docs/decisions/policy_observation_action_contract_adr.md).

## Ownership Maps by Tree

- C++ engine, systems, models, and runtime layers: [src/README.md](src/README.md),
  [src/runtime/README.md](src/runtime/README.md)
- Python runtime substrate, RL, training, and testing support:
  [python/README.md](python/README.md), [python/training/README.md](python/training/README.md)
- Gym environments and observation/scenario wrappers: [gym_envs/README.md](gym_envs/README.md)
- Operational evaluators, diagnostics, runners, and architecture checkers:
  [tools/README.md](tools/README.md), [scripts/README.md](scripts/README.md)
- Test suites and architecture verification:
  [tests/README.md](tests/README.md), [tests/architecture/README.md](tests/architecture/README.md)

## Before Making a Nontrivial Change

1. **Locate authority and owner:** Read the relevant architecture overview/ADR
   and the owning module's actual code (not only document headings) to confirm
   public vs. internal boundaries and dependency direction.
2. **Reuse before reimplementation:** Search the repository for existing
   helpers, contracts, and entry points that match the intended semantics. Do
   not duplicate maintained functionality, force reuse across mismatched
   contracts, or add speculative abstractions.
3. **Never silently bypass accepted decisions:** If a task conflicts with an
   accepted architectural decision or reveals contradictory documentation,
   surface the mismatch and obtain a scoped decision instead of adding a
   parallel subsystem.
4. **Close migrations:** When replacing an internal generic interface or moving
   ownership, update callers, references, CI/tests, and living documentation
   together, and retire superseded internal facilities with no legitimate
   remaining consumer.
5. **Validate with existing tools:** Work inside the repository `.venv` and run
   proportionate existing checks (for example
   `python -m tools.architecture.dependency_policy`, relevant `static_check` /
   behavioral pytest selections, and `ruff`). Report actual commands, results,
   and limitations; a green CI run does not override a demonstrated
   architectural inconsistency.
