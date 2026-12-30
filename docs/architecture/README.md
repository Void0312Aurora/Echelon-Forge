# Architecture Documentation

Language: English (`README.md`) | [简体中文](README.zh.md)

Start with the living single-page **[Architecture Overview](overview.md)** for the current 2026-12 runtime topology, CMake targets, pure state codec, and live engineering gates.

## Contents

- **[Architecture Overview](overview.md)** — Current C++/Python layering, execution routes (`facade_batch` and `world_batch`), and enforced invariants.
- **[Cross-domain identity, ownership and lifecycle](../decisions/cross_domain_ownership_adr.md)** — Shared decisions for World, Agency and resource governance.
- **[Specialized Contracts & Proposals](standards/README.md)** — Owner-local simulation, domain, and presentation contracts; proposed ADRs retain their status. General engineering belongs in the [typed documentation map](../README.md); the accepted [Policy decision (#238)](../decisions/policy_observation_action_contract_adr.md) is separate.
- **[World state ownership and transfer boundaries](reference/world_state_ownership.md)** — Executable component census, other persistent owners, refusal paths and evidence.
- **[Information-State Truth-Leak Inventory](reference/information_state_truth_leak_inventory.md)** ([中文](reference/information_state_truth_leak_inventory.zh.md)) — Reference inventory documentation, not a live gate; code-only observation-view export checks live in `tests/architecture/information_state/test_observation_view_exports.py`.
- **[Bounded Native Reference Implementation & Evidence Record](work/issues/rfc458_native_reference_implementation.md)** ([中文](work/issues/rfc458_native_reference_implementation.zh.md), [manifest](work/issues/rfc458_native_reference_evidence_manifest.json)) — Protected specialized boundary, `#490` Ground-endurance `native_probe_only` decision, and frozen evidence pinned to release `rfc458-hei-evidence-20261207`. Paths and manifest remain intact under #498; a future split requires a separate owner decision, not a generic directory move.

## Information-State Owner Follow-up

**Open — owner: `architecture/information-state`** (tracked for #498 follow-up,
not repaired by its general documentation migration). Reconcile the inventory's
current I60/I87 facade-export and typed opt-in descriptions with
[`typed_observation_view.py`](../../python/rl/runtime/world_batch/typed_observation_view.py)
and [`RuntimeFacadeAdapter._admit_typed_observation_view`](../../python/rl/runtime/world_batch/adapter.py).
The implementation uses a Python static declaration; its comments identify the
C++ mirror as retired. The owner must separate historical baseline statements
from current producer/consumer claims, align the existing Chinese companion, and
check the existing information-state tests. Preserve technical classifications,
TL verdicts and necessary parity provenance unless separately reviewed. This is
a documentation fact conflict, not evidence of a simulation behavior failure.

Older historical work logs, dated review packets (`reviews/`), and dark-host/ledger scaffolding were retired in 2026-12 (PRs `#355`–`#358`) and remain recoverable via `git log`.
