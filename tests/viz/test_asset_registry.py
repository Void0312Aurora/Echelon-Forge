"""Exercise registry selection without a server, native runtime or model download."""
from __future__ import annotations

import json
from pathlib import Path
import shutil
import subprocess

import pytest

from examples.viz.app.asset_registry import load_asset_registry


ROOT = Path(__file__).resolve().parents[2]
REGISTRY = ROOT / "examples/viz/assets/registry/default.json"


def test_auxiliary_registry_selects_existing_procedural_dimensions() -> None:
    registry = load_asset_registry(str(REGISTRY))
    auxiliary = next(entry for entry in registry["entries"] if entry["id"] == "naval_take1_procedural")
    assert auxiliary["visual"]["asset_path"] is None
    assert auxiliary["visual"]["fallback_hull_length_m"] == 215.0
    assert auxiliary["visual"]["fallback_hull_beam_m"] == 32.0
    assert auxiliary["visual"]["fallback_super_length_m"] == 90.0
    assert auxiliary["visual"]["chase_offset"] == [0.0, 95.0, 310.0]
    assert "not a detailed T-AKE model or simulation geometry" in auxiliary["realism"]["realism_note"]


def test_client_registry_keeps_auxiliary_procedural_and_ddg_attributed(tmp_path: Path) -> None:
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node is absent; frontend registry execution was not performed")
    js = ROOT / "examples/viz/web_viz/static/js"
    # Execute actual module bodies with only their import specifier relocated.
    # No DOM, native runtime, three.js mock or replacement matching code is used.
    (tmp_path / "store.mjs").write_text((js / "store.js").read_text(encoding="utf-8"), encoding="utf-8")
    source = (js / "asset-registry.js").read_text(encoding="utf-8")
    assert source.count("from './store.js'") == 1
    (tmp_path / "registry.mjs").write_text(
        source.replace("from './store.js'", "from './store.mjs'"), encoding="utf-8",
    )
    (tmp_path / "registry.json").write_text(json.dumps(load_asset_registry(str(REGISTRY))), encoding="utf-8")
    script = tmp_path / "check.mjs"
    script.write_text("""
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
globalThis.window = { innerWidth: 1280 };
const { vizState } = await import('./store.mjs');
const { normalizeRegistryEntry, resolveAssetEntry, unitSymbolSpec,
        shouldShowSensorRingForUnit } = await import('./registry.mjs');
const registry = JSON.parse(readFileSync(new URL('./registry.json', import.meta.url), 'utf8'));
vizState.currentAssetRegistry = { ...registry, entries: registry.entries.map(normalizeRegistryEntry) };
for (const platform of ['T-AKE-1_USNS_Lewis_and_Clark', 'TAKE', 'LEWIS_AND_CLARK']) {
    const unit = { type: 'Ship', platform_type: platform, service_profile: 'Navy' };
    const entry = resolveAssetEntry(unit);
    assert.equal(entry.id, 'naval_take1_procedural');
    assert.equal(entry.visual.asset_path, '');
    assert.equal(entry.visual.scale, 1);
    assert.equal(entry.visual.fallback_hull_length_m, 215);
    assert.equal(entry.visual.fallback_super_length_m, 90);
    assert.match(entry.realism.realism_note, /procedural|Procedural/);
    assert.equal(unitSymbolSpec(unit).kind, 'ship');
    assert.equal(shouldShowSensorRingForUnit(unit), true);
}
const ddg = resolveAssetEntry({ type: 'Ship', platform_type: 'DDG-51', service_profile: 'Navy' });
assert.equal(ddg.id, 'naval_ddg51_flight_i');
assert.equal(ddg.visual.asset_path, '/api/viz/presentation/3c145961043ecae949818ab30fcf3973ec9f01e0bac045305d8a7d5e1094bab7.glb');
assert.equal(ddg.visual.yaw_correction_deg, 180);
assert.equal(ddg.visual.waterline_offset_m, 0.5);
assert.equal(resolveAssetEntry({ type: 'Ship', platform_type: 'unmatched' }), null);
console.log('Actual registry normalization and matching passed');
""", encoding="utf-8")
    result = subprocess.run(
        [node, str(script)], cwd=tmp_path, capture_output=True, text=True, check=False, timeout=30,
    )
    assert result.returncode == 0, result.stdout + result.stderr
