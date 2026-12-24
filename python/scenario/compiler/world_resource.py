"""ScenarioCompiler handoff for a pinned compiled World bundle.

This is a thin consumer adapter. It does not compile or store resources and does
not admit native state. The existing EnvironmentSubstrate ingestion and
ScenarioCompiler remain the owners of scenario realization.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any, TYPE_CHECKING

from python.composition.byte_facts import read_raw_file_snapshot
from python.composition.declarations import ContentPin, Declaration, DeclarationKey
from python.composition.identity import reject_duplicate_json_pairs
from python.scenario.resource_paths import portable_resource_path, resolve_resource_child

if TYPE_CHECKING:
    from .service import CompiledScenario

from ..world_resources import CompiledWorldBundle, read_compiled_world_bundle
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
    payload = _projection_payload(bundle)
    base = {} if scenario_data is None else scenario_data
    if not isinstance(base, dict):
        raise TypeError("scenario_data must be a dict")
    result = copy.deepcopy(base)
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
    for product in bundle.products:
        if product.role.startswith("prefab:"):
            prefab = json.loads(product.snapshot.data, object_pairs_hook=reject_duplicate_json_pairs)
            if not isinstance(prefab, dict) or not prefab or set(prefab) - {"entities", "zones"}:
                raise ValueError("world_bundle.prefab_shape_unsupported")
            validate_scenario_compiler_shape(prefab, source_path=str(product.snapshot.path))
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


def compile_world_bundle_scenario(
    bundle: CompiledWorldBundle,
    *,
    scenario_data: dict[str, Any] | None = None,
    source_path: str | None = None,
) -> CompiledScenario:
    """Run ordinary ScenarioCompiler admission for one exact bundle instance."""
    from .service import ScenarioCompiler

    data = scenario_data_from_world_bundle(bundle, scenario_data=scenario_data)
    return ScenarioCompiler.compile_data(data, source_path=source_path)


def ingest_selected_world_bundle(scenario_data: dict, *, project_root: str):
    """Read an explicit ordinary Scenario selection once, with no discovery.

    Return both detached compiler input and the actual selected read snapshots;
    the Scenario owner records their timestamp and historical lock digest facts.
    """
    if "world_bundle" not in scenario_data:
        return scenario_data, ()
    selection = scenario_data["world_bundle"]
    if not isinstance(selection, dict) or set(selection) != {"manifest_file", "manifest_pin", "key", "payload_files"}:
        raise ValueError("scenario.world_bundle.invalid_selection")
    if not isinstance(selection["payload_files"], list):
        raise ValueError("scenario.world_bundle.invalid_payload_files")
    snapshots = []
    for label in [selection["manifest_file"], *selection["payload_files"]]:
        if not isinstance(label, str) or not label:
            raise ValueError("scenario.world_bundle.invalid_locator")
        portable_resource_path(label)
        snapshots.append(read_raw_file_snapshot(resolve_resource_child(Path(project_root), label, strict=True)))
    pin = selection["manifest_pin"]
    key = selection["key"]
    if not isinstance(pin, dict) or set(pin) != {"profile", "digest"}:
        raise ValueError("scenario.world_bundle.invalid_pin")
    if not isinstance(key, dict) or set(key) != {"namespace", "local_id", "exact_version"}:
        raise ValueError("scenario.world_bundle.invalid_key")
    expected = Declaration(DeclarationKey(**key), "world.compiled_bundle", "python.scenario.world_resources",
                           content_pin=ContentPin(**pin))
    bundle = read_compiled_world_bundle(snapshots[0], snapshots[1:], expected=expected)
    base = {name: value for name, value in scenario_data.items() if name != "world_bundle"}
    result = scenario_data_from_world_bundle(bundle, scenario_data=base)
    return result, tuple(snapshots)


__all__ = ["compile_world_bundle_scenario", "scenario_data_from_world_bundle"]
