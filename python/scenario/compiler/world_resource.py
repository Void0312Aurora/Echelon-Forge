"""ScenarioCompiler handoff for a pinned compiled World bundle.

This is a thin consumer adapter. It does not compile or store resources and does
not admit native state. The existing EnvironmentSubstrate ingestion and
ScenarioCompiler remain the owners of scenario realization.
"""
from __future__ import annotations

import copy
import json
from typing import Any

from python.composition.identity import reject_duplicate_json_pairs
from python.scenario.world_prefabs import OUTPUT_ROOT

from ..world_resources import CompiledWorldBundle, read_world_bundle_selection
from .merge import _merge_prefab_data
from .validation import validate_scenario_compiler_shape


def _projection_payload(bundle: CompiledWorldBundle) -> dict[str, Any]:
    product = bundle.product("zone_projection")
    metadata = product.snapshot.data

    payload = json.loads(metadata)
    if not isinstance(payload, dict) or payload.get("contract_version") != "environment_substrate.g0_l.projection_setup.v1":
        raise ValueError("world_bundle.zone_projection_contract_mismatch")
    return payload


def scenario_data_from_world_bundle(
    bundle: CompiledWorldBundle,
    *,
    scenario_data: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Project the exact bundle product into existing scenario ingestion.

    The returned data owns a detached copy. A bundle can therefore be consumed
    by multiple ScenarioCompiler calls without sharing mutable scenario state.
    """
    if not isinstance(bundle, CompiledWorldBundle):
        raise TypeError("bundle must be a CompiledWorldBundle")
    bundle.verify(bundle.declaration.content_pin)
    return _scenario_from_verified_bundle(bundle, scenario_data)


def _scenario_from_verified_bundle(bundle: CompiledWorldBundle, scenario_data: dict[str, Any] | None) -> dict[str, Any]:
    payload = _projection_payload(bundle)
    base = {} if scenario_data is None else scenario_data
    if not isinstance(base, dict):
        raise TypeError("scenario_data must be a dict")
    result = copy.deepcopy(base)
    terrain = bundle.terrain
    if terrain is not None:
        if "terrain_resource" in result:
            raise ValueError("scenario.world_bundle.terrain_conflict")
        result["terrain_resource"] = terrain.to_metadata()
    catalog = bundle.unit_catalog
    if catalog is not None:
        if "unit_catalog_resource" in result:
            raise ValueError("scenario.world_bundle.unit_catalog_conflict")
        result["unit_catalog_resource"] = catalog.to_metadata()
    meta = result.setdefault("meta", {})
    if not isinstance(meta, dict) or "world_bundle" in meta:
        raise ValueError("scenario.world_bundle.provenance_conflict")
    declaration = bundle.declaration
    meta["world_bundle"] = {
        "key": {"namespace": declaration.key.namespace, "local_id": declaration.key.local_id,
                "exact_version": declaration.key.exact_version},
        "manifest_pin": {"profile": declaration.content_pin.profile, "digest": declaration.content_pin.digest},
        "products": [product.to_metadata() for product in bundle.products],
    }
    assembled = any(product.role == OUTPUT_ROOT for product in bundle.products)
    for product in bundle.products:
        if product.role.startswith("prefab:") or product.role == OUTPUT_ROOT:
            prefab = json.loads(product.snapshot.data, object_pairs_hook=reject_duplicate_json_pairs)
            if not isinstance(prefab, dict) or not prefab or set(prefab) - {"entities", "zones", "groups"}:
                raise ValueError("world_bundle.prefab_shape_unsupported")
            validate_scenario_compiler_shape(prefab, source_path=str(product.snapshot.path))
            # Validate even a replaced source, but expand only the selected root.
            if not assembled or product.role == OUTPUT_ROOT:
                _merge_prefab_data(result, prefab)
    environment = result.setdefault("environment", {})
    if not isinstance(environment, dict):
        raise ValueError("scenario.environment must be an object")
    substrate = environment.setdefault("environment_substrate", {})
    if not isinstance(substrate, dict):
        raise ValueError("scenario.environment.environment_substrate must be an object")
    existing = substrate.setdefault("projection_setup_payloads", [])
    if not isinstance(existing, list):
        raise ValueError("scenario.environment.environment_substrate.projection_setup_payloads must be a list")
    existing.append(payload)
    return result


def ingest_selected_world_bundle(scenario_data: dict, *, project_root: str):
    """Read an explicit ordinary Scenario selection once, with no discovery.

    Return detached input plus each occurrence locator and resolved read snapshot.
    The Scenario owner records both identities, timestamp and historical lock
    digest facts; keeping only the resolved target would lose retarget detection.
    """
    if "world_bundle" not in scenario_data:
        return scenario_data, ()
    selection = scenario_data["world_bundle"]
    bundle, reads = read_world_bundle_selection(selection, project_root=project_root)
    base = {name: value for name, value in scenario_data.items() if name != "world_bundle"}
    # The file reader has just verified this exact immutable snapshot.
    result = _scenario_from_verified_bundle(bundle, base)
    return result, reads


__all__ = ["ingest_selected_world_bundle", "scenario_data_from_world_bundle"]
