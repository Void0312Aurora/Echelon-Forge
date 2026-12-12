# Architecture Documentation

Language: English (`README.md`) | [简体中文](README.zh.md)

Start with the living single-page **[Architecture Overview](overview.md)** for the current 2026-12 runtime topology, CMake targets, pure state codec, and live engineering gates.

## Contents

- **[Architecture Overview](overview.md)** — Current C++/Python layering, execution routes (`facade_batch` and `world_batch`), and enforced invariants.
- **[Standards & ADRs Index](standards/README.md)** — Active technical contracts and Architecture Decision Records (`#229`, `#236`, `#237`, `#238`, `#239`, `#251`, `#492`).
- **[Information-State Truth-Leak Inventory](reference/information_state_truth_leak_inventory.md)** ([中文](reference/information_state_truth_leak_inventory.zh.md)) — Reference inventory documentation, not a live gate; code-only observation-view export checks live in `tests/architecture/information_state/test_observation_view_exports.py`.
- **[Bounded Native Reference Implementation & Evidence Record](work/issues/rfc458_native_reference_implementation.md)** ([中文](work/issues/rfc458_native_reference_implementation.zh.md), [manifest](work/issues/rfc458_native_reference_evidence_manifest.json)) — Retained mixed record documenting the bounded `builtin.mechanism_reference.v1` native boundary, the `#490` Ground-endurance `native_probe_only` decision, and the portable evidence manifest pinned to release `rfc458-hei-evidence-20261207` (scheduled for final type-first placement under `#498`).

Older historical work logs, dated review packets (`reviews/`), and dark-host/ledger scaffolding were retired in 2026-12 (PRs `#355`–`#358`) and remain recoverable via `git log`.
