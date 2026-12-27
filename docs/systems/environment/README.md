# Environment Systems

Language: English (`README.md`) | [简体中文](README.zh.md)

Retained historical fixture evidence (not a live generator) is documented in [Frozen Arnis fixture evidence](frozen_arnis_fixture_evidence.md), and Python environment-substrate schemas/contracts live in `python/scenario/environment_substrate/` and `tests/scenario/test_environment_substrate_contracts.py`.

Historical environment-substrate closure reviews were retired in 2026-12 and remain recoverable via `git log`.

The maintained [selected World resource bundle](world_resource_bundles.md) path
reuses these producers for exact reusable products and ordinary Scenario input;
it does not broaden the frozen raster population or native state-transfer support.

## Active Work

- [Terrain Line Of Sight v1](work/active/terrain_line_of_sight_v1/README.md):
  a domain-neutral terrain line-of-sight query on `IEnvironmentModel`, sampled
  at the loaded Arnis raster's cell size and fail-closed (`unknown`) without a
  measured elevation surface. The bounded Ground rifle gate is its first
  consumer. It is a bare-earth geometric answer, not cover, concealment, or a
  sensor model.
