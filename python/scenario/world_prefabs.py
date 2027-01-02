"""Pure, local-ENU assembly of pinned World prefabs, before Scenario admission.

An assembly references WorldDefinition slots, never files. Named entities are
the only replaceable rows. Groups and zones remain opaque append-only inputs
to the existing Scenario owners; no group or native resource is instantiated.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from python.composition.graph import DependencyEdge, order_dependencies
from python.composition.identity import encode_codepoint_finite_json_bytes
from python.scenario.normalization import normalized_text

ASSEMBLY_KIND = "scenario.prefab_assembly.v1"
ASSEMBLY_ROOT = "assembly:root"
OUTPUT_ROOT = "assembled:root"
_FIELDS = {
    "include": set(),
    "compose": set(),
    "overlay": {"replace_entities"},
    "patch": {"entity", "property", "expected", "replacement", "unit"},
    "derive": {"entity", "object_id", "expected", "unit"},
}


def _output(slot: str) -> str:
    return "assembled:" + slot.removeprefix("assembly:") if slot.startswith("assembly:") else slot


@dataclass(frozen=True)
class PrefabStep:
    source: str
    inputs: tuple[str, ...]
    operation: str

    @property
    def role(self) -> str:
        return _output(self.source)

    @property
    def dependencies(self) -> tuple[str, ...]:
        # The existing World product recipe uses 'manifest' for the retained
        # Environment manifest. Order of inputs lives in the pinned source.
        extra = ("manifest",) if self.operation == "derive" else ()
        return tuple(sorted((self.source, *self.inputs, *extra)))


def prefab_steps(recipes: dict[str, dict], leaves: set[str]) -> tuple[PrefabStep, ...]:
    """One explicit root, no implicit emission of unreferenced leaves."""
    if not recipes:
        return ()
    if ASSEMBLY_ROOT not in recipes:
        raise ValueError("world_prefab.root_required")
    steps, edges = {}, []
    referenced = set()
    for slot, recipe in recipes.items():
        op = recipe.get("operation")
        if not isinstance(op, str) or op not in _FIELDS or set(recipe) != {"operation", "inputs"} | _FIELDS[op]:
            raise ValueError("world_prefab.closed_operation_required")
        inputs = recipe["inputs"]
        if (not isinstance(inputs, list) or not all(isinstance(k, str) for k in inputs)
                or len(set(inputs)) != len(inputs)
                or (len(inputs) < 2 if op == "compose" else len(inputs) != (2 if op == "overlay" else 1))):
            raise ValueError("world_prefab.invalid_inputs")
        for key in inputs:
            if key not in recipes and key not in leaves:
                raise ValueError(f"world_prefab.unknown_input:{key}")
            referenced.add(key)
            if key in recipes:
                edges.append(DependencyEdge(key, slot))
        steps[slot] = PrefabStep(slot, tuple(_output(key) for key in inputs), op)
    order = order_dependencies(steps, edges)
    if not order.valid:
        raise ValueError("world_prefab.invalid_dependency_graph")
    if referenced != (set(steps) | leaves) - {ASSEMBLY_ROOT}:
        raise ValueError("world_prefab.unconsumed_selection")
    return tuple(steps[key] for key in order.order)


def _entities(prefab: dict) -> dict[str, dict]:
    if not prefab or set(prefab) - {"entities", "groups", "zones"}:
        raise ValueError("world_bundle.prefab_shape_unsupported")
    for values in prefab.values():
        if not isinstance(values, list) or any(not isinstance(row, dict) for row in values):
            raise ValueError("world_prefab.invalid_rows")
    entities = {}
    for row in prefab.get("entities", ()):
        name = row.get("name")
        if not isinstance(name, str) or not name or name != normalized_text(name):
            raise ValueError("world_prefab.exact_entity_name_required")
        if name in entities:
            raise ValueError("world_prefab.entity_conflict")
        entities[name] = row
    return entities


def _vector(value: Any) -> bool:
    # JSON input has already passed the World owner's finite-number check.
    return isinstance(value, list) and len(value) == 3 and all(type(v) in (int, float) for v in value)


def assemble_prefab(recipe: dict, inputs: list[dict], manifest: dict | None) -> dict:
    """Consume fresh decoded copies. Neither retained bytes nor previous products are mutated."""
    op = recipe["operation"]
    result = inputs[0]
    entities = _entities(result)
    if op == "include":
        return result
    if op in ("compose", "overlay"):
        for incoming in inputs[1:]:
            additions = _entities(incoming)
            conflicts = entities.keys() & additions.keys()
            if op == "compose" and conflicts:
                raise ValueError("world_prefab.entity_conflict")
            if op == "overlay":
                targets = recipe["replace_entities"]
                if (not isinstance(targets, list) or not all(isinstance(v, str) for v in targets)
                        or len(targets) != len(conflicts) or set(targets) != conflicts):
                    raise ValueError("world_prefab.explicit_conflict_targets_required")
            # Replacement preserves the base position. Other rows retain the
            # authored input order, never the dependency sort order.
            entities.update(additions)
            for field in ("groups", "zones"):
                if field in incoming:
                    result.setdefault(field, []).extend(incoming[field])
        if entities:
            result["entities"] = list(entities.values())
        return result

    name = recipe["entity"]
    if not isinstance(name, str) or name not in entities:
        raise ValueError("world_prefab.entity_missing")
    entity = entities[name]
    field = recipe["property"] if op == "patch" else "pos"
    if field not in ("pos", "heading") or recipe["unit"] != ("m" if field == "pos" else "deg"):
        raise ValueError("world_prefab.property_or_unit_mismatch")
    if (field not in entity or encode_codepoint_finite_json_bytes(entity[field])
            != encode_codepoint_finite_json_bytes(recipe["expected"])):
        raise ValueError("world_prefab.precondition_failed")
    if field == "pos" and (not _vector(entity[field]) or "geo" in entity):
        raise ValueError("world_prefab.local_position_required")
    if op == "derive":
        # Anchor x/y to one selected rectangle. Height remains authored; this
        # is not a terrain sample, reprojection or runtime attachment.
        if manifest is None or manifest.get("coordinate_frame") != "local_enu_m":
            raise ValueError("world_prefab.frame_mismatch")
        matches = [row for row in manifest["objects"] if row["object_id"] == recipe["object_id"]]
        if len(matches) != 1 or matches[0]["geometry"]["geometry_type"] != "rect":
            raise ValueError("world_prefab.rectangle_required")
        xy = matches[0]["geometry"]["coordinates"]
        value = [xy["x"], xy["y"], entity[field][2]]
    else:
        value = recipe["replacement"]
    if (field == "pos" and not _vector(value)) or (field == "heading" and any(
            type(v) not in (float, int) for v in (entity[field], value))):
        raise ValueError("world_prefab.invalid_value")
    entity[field] = value
    return result
