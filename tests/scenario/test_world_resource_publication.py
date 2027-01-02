"""Explicit local World builds, detached read consumers and immutable publication."""
from __future__ import annotations

from dataclasses import replace
import json

import pytest

from python.runtime_bootstrap import ensure_repo_imports

ensure_repo_imports()

from python.scenario.compiler import compile_world_bundle_scenario
from python.scenario.world_resources import compile_world_resources, read_compiled_world_bundle
from tests.scenario.test_world_prefab_assembly import _reissue, _relabel
from tests.scenario.test_world_resource_bundle import _definition, _resources


@pytest.mark.parametrize("change", ["surface-rect", "evidence", "runtime", "held", "occlusion", "version"])
def test_resealed_derived_views_must_match_retained_projection_and_capability_boundaries(change):
    resources = _resources()
    definition = replace(_definition(resources), derived_product_kinds=("surface_zone_index", "occlusion_candidate_index"))
    source = compile_world_resources(definition, resources)
    row = source.product("derived_products")
    payload = json.loads(row.snapshot.data)
    views = {item["product_kind"]: item for item in payload["products"]}
    surface = views["surface_zone_index"]
    if change == "surface-rect":
        surface["entries"][0]["rect"]["x"] += 10
    elif change == "evidence":
        surface["evidence"]["source_object_ids"] = []
    elif change == "runtime":
        surface["entries"][0]["runtime_consumer_release"] = True
    elif change == "held":
        payload["no_held_capability_release"] = False
    elif change == "occlusion":
        views["occlusion_candidate_index"]["entries"][0]["bounds"]["x"] = 99
    else:
        payload["contract_version"] = "future"
    changed = _reissue(source, {row.role: _relabel(row, payload)})
    with pytest.raises(ValueError, match="derived_product_mismatch"):
        read_compiled_world_bundle(changed.manifest, [r.snapshot for r in changed.products], expected=changed.declaration)
    with pytest.raises(ValueError, match="derived_product_mismatch"):
        compile_world_bundle_scenario(changed)
    with pytest.raises(ValueError, match="derived_product_mismatch"):
        compile_world_resources(definition, resources, previous=changed)


@pytest.mark.parametrize("part", ["paired-geometry", "paired-surface", "dropped", "provenance", "held", "missing-zone"])
def test_projection_and_index_cannot_jointly_disagree_with_retained_objects(part):
    resources = _resources()
    source = compile_world_resources(_definition(resources), resources)
    setup = source.product("zone_projection")
    index = source.product("derived_products")
    payload = json.loads(setup.snapshot.data)
    derived = json.loads(index.snapshot.data)
    entry = derived["products"][0]["entries"][0]
    if part == "paired-geometry":
        entry["rect"]["x"] = payload["zones"][0]["x"] = entry["rect"]["x"] + 10
    elif part == "paired-surface":
        assert entry["surface"] != "Water"
        entry["surface"] = payload["zones"][0]["surface"] = "Water"
    elif part == "dropped":
        payload["projection_evidence"]["dropped_attributes"] = ["structure"]
    elif part == "provenance":
        payload["zone_evidence"][0]["object_provenance"] = {}
    elif part == "held":
        payload["zone_evidence"][0]["no_held_capability_release"] = 1
    else:
        payload["zones"] = []
        payload["zone_evidence"] = []
        derived["products"][0]["entries"] = []
    changed = _reissue(source, {setup.role: _relabel(setup, payload), index.role: _relabel(index, derived)})
    with pytest.raises(ValueError, match="environment_substrate.retained_"):
        read_compiled_world_bundle(changed.manifest, [r.snapshot for r in changed.products], expected=changed.declaration)
    with pytest.raises(ValueError, match="environment_substrate.retained_"):
        compile_world_bundle_scenario(changed)
    with pytest.raises(ValueError, match="environment_substrate.retained_"):
        compile_world_resources(source.definition, resources, previous=changed)
