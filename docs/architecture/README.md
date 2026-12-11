# Architecture Documentation

Language: English (`README.md`) | [简体中文](README.zh.md)

Start with the living single-page **[Architecture Overview](overview.md)** for the current 2026-12 runtime topology, CMake targets, pure state codec, and live engineering gates.

## Contents

- **[Architecture Overview](overview.md)** — Current C++/Python layering, execution routes (`facade_batch` and `world_batch`), and enforced invariants.
- **[Standards & ADRs Index](standards/README.md)** — Active technical contracts and Architecture Decision Records (`#229`, `#236`, `#237`, `#238`, `#239`, `#251`).
- **[Information-State Truth-Leak Inventory](reference/information_state_truth_leak_inventory.md)** ([中文](reference/information_state_truth_leak_inventory.zh.md)) — Reference inventory documentation, not a live gate; code-only observation-view export checks live in `tests/architecture/information_state/test_observation_view_exports.py`.

Historical architecture work logs (`work/`), dated review packets (`reviews/`), and dark-host/ledger scaffolding were retired in 2026-12 (PRs `#355`–`#358`) and remain recoverable via `git log`.
