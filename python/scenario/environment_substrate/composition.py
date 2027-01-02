"""Typed, offline composition of selected Environment manifests.

These operations produce the existing manifest/derived-product contracts. They
do not execute resource code, admit native state, merge arbitrary dictionaries,
or interpret domain relationships as build dependencies.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import json
from pathlib import Path
import re

from python.composition.byte_facts import RawFileSnapshot, raw_sha256
from python.composition.declarations import ContentPin, Declaration, DeclarationKey
from python.composition.graph import DependencyEdge, order_dependencies
from python.composition.identity import encode_codepoint_finite_json_bytes, reject_duplicate_json_pairs

from .derived_products import EnvironmentDerivedProductRequest, build_environment_derived_products
from .components import ENVIRONMENT_SUBSTRATE_CONTRACT_VERSION
from .manifest import EnvironmentManifest
from .validation import validate_environment_manifest


COMPOSITION_OWNER = "python.scenario.environment_substrate.composition"
COMPOSED_MANIFEST_KIND = "environment.composed_manifest"
LINEAGE_KIND = "environment.composition_lineage"
_LINEAGE_PROFILE = "ef.environment-composition-lineage.v1"
# V1 requires the composition, validation and derivation owners, not a
# directory listing from the checkout that happens to read a retained record.
_LINEAGE_V1_PRODUCERS = frozenset({
    "scenario/normalization.py",
    *(f"composition/{name}.py" for name in (
        "byte_facts", "declarations", "diagnostics", "graph", "identity", "references")),
    *(f"scenario/environment_substrate/{name}.py" for name in (
        "_resource_index", "components", "composition", "derived_products", "manifest", "projection", "validation")),
})


def _snapshot(name, value):
    return RawFileSnapshot(Path(name + ".json"), encode_codepoint_finite_json_bytes(value))


def _manifest(snapshot):
    value = json.loads(snapshot.data, object_pairs_hook=reject_duplicate_json_pairs)
    encode_codepoint_finite_json_bytes(value)
    if not isinstance(value, dict):
        raise ValueError("environment_composition.manifest_object_required")
    manifest = EnvironmentManifest(**value)
    if manifest.contract_version != ENVIRONMENT_SUBSTRATE_CONTRACT_VERSION:
        raise ValueError("environment_composition.manifest_contract_unsupported")
    if manifest.to_metadata() != value:
        raise ValueError("environment_composition.normalized_manifest_required")
    validation = validate_environment_manifest(manifest)
    if not validation.valid:
        raise ValueError(validation.rejection_reason)
    return manifest


@dataclass(frozen=True)
class EnvironmentManifestSource:
    declaration: Declaration
    snapshot: RawFileSnapshot

    def __post_init__(self):
        if not isinstance(self.declaration, Declaration) or not isinstance(self.snapshot, RawFileSnapshot):
            raise TypeError("environment composition requires selected immutable source bytes")
        pin = self.declaration.content_pin
        if (self.declaration.kind != "environment.manifest" or not self.declaration.key.exact_version
                or pin != ContentPin("raw-file-sha256.v1", self.snapshot.sha256)):
            raise ValueError("environment_composition.source_selection_mismatch")


@dataclass(frozen=True)
class EnvironmentPropertyPatch:
    """One existing typed property; expected/replacement are immutable JSON bytes.

    Geometry coordinates use metre/degree units in the existing local ENU frame.
    Surface material changes use the component attribute, never loose properties.
    """

    object_id: str
    property_path: tuple[str, ...]
    expected_json: bytes
    replacement_json: bytes
    unit: str

    def __post_init__(self):
        object.__setattr__(self, "property_path", tuple(self.property_path))
        if not isinstance(self.object_id, str) or not self.object_id:
            raise ValueError("environment_composition.patch_target_required")
        for value in (self.expected_json, self.replacement_json):
            if type(value) is not bytes:
                raise TypeError("environment patch values must be immutable JSON bytes")
            encode_codepoint_finite_json_bytes(json.loads(value, object_pairs_hook=reject_duplicate_json_pairs))


@dataclass(frozen=True)
class EnvironmentCompositionNode:
    node_id: str
    operation: str
    inputs: tuple[EnvironmentManifestSource | EnvironmentCompositionNode, ...]
    manifest_id: str = ""
    replace_object_ids: tuple[str, ...] = ()
    patches: tuple[EnvironmentPropertyPatch, ...] = ()
    projection_profile_id: str = ""
    product_kinds: tuple[str, ...] = ()

    def __post_init__(self):
        for name in ("inputs", "replace_object_ids", "patches", "product_kinds"):
            object.__setattr__(self, name, tuple(getattr(self, name)))
        if not isinstance(self.node_id, str) or not self.node_id:
            raise ValueError("environment_composition.node_identity_required")
        if any(not isinstance(item, (EnvironmentManifestSource, EnvironmentCompositionNode)) for item in self.inputs):
            raise TypeError("environment composition inputs must be typed sources or nodes")
        if any(not isinstance(item, EnvironmentPropertyPatch) for item in self.patches):
            raise ValueError("environment_composition.patch_selection_mismatch")
        _validate_operation(self.operation, len(self.inputs), self.manifest_id, self.replace_object_ids,
                            self.patches, self.projection_profile_id, self.product_kinds)


def _validate_operation(operation, count, manifest_id, replace_object_ids, patches, projection_profile_id, product_kinds):
    if operation not in {"reference", "include", "compose", "overlay", "patch", "derive"}:
        raise ValueError("environment_composition.operation_unsupported")
    if (operation == "compose" and count < 2
            or operation == "overlay" and count != 2
            or operation not in {"compose", "overlay"} and count != 1):
        raise ValueError("environment_composition.input_count_mismatch")
    if bool(manifest_id) != (operation in {"compose", "overlay", "patch"}):
        raise ValueError("environment_composition.output_identity_mismatch")
    if replace_object_ids and operation != "overlay":
        raise ValueError("environment_composition.unused_conflict_selection")
    if len(set(replace_object_ids)) != len(replace_object_ids):
        raise ValueError("environment_composition.duplicate_conflict_target")
    if bool(patches) != (operation == "patch"):
        raise ValueError("environment_composition.patch_selection_mismatch")
    if operation == "derive":
        if not projection_profile_id or not product_kinds:
            raise ValueError("environment_composition.derivation_selection_required")
    elif projection_profile_id or product_kinds:
        raise ValueError("environment_composition.unused_derivation_selection")


@dataclass(frozen=True)
class EnvironmentCompositionProduct:
    node_id: str
    recipe: RawFileSnapshot
    manifest: RawFileSnapshot
    derived_products: RawFileSnapshot | None = None


@dataclass(frozen=True)
class CompiledEnvironmentComposition:
    manifest: RawFileSnapshot
    products: tuple[EnvironmentCompositionProduct, ...]
    build_record: RawFileSnapshot
    reused_nodes: tuple[str, ...]
    # Only the in-process producer issues cache entries. A rebuilt public
    # inventory supplied via construction/replace must not authorize reuse.
    _issued_record: str | None = field(default=None, init=False, repr=False, compare=False)

    def checked_record(self) -> dict:
        if (self._issued_record != self.build_record.sha256 or not self.products
                or len({item.node_id for item in self.products}) != len(self.products)
                or self.manifest.data != self.products[-1].manifest.data
                or self.build_record.data != _build_record(self.products).data):
            raise ValueError("environment_composition.previous_product_inventory_mismatch")
        return json.loads(self.build_record.data)


def _build_record(products):
    root = products[-1].node_id
    return _snapshot(root + ".build", {
        "owner": COMPOSITION_OWNER, "root": root,
        "nodes": [{"id": item.node_id, "recipe_sha256": item.recipe.sha256,
                   "manifest_sha256": item.manifest.sha256,
                   "derived_sha256": item.derived_products.sha256 if item.derived_products else None}
                  for item in products],
        "no_runtime_admission": True,
    })


def _combine(manifests, node):
    # Composition is lossless only within this explicitly compatible population.
    # Different generators/seeds/frames/extents require an independently chosen
    # reconciliation, not last-input precedence or rewritten source provenance.
    values = [manifest.to_metadata() for manifest in manifests]
    merged = values[0]
    changing = {"manifest_id", "objects", "catalogs", "relationships", "validation_evidence"}
    for incoming in values[1:]:
        if any(incoming[key] != merged[key] for key in merged.keys() - changing):
            raise ValueError("environment_composition.incompatible_manifest_semantics")
        objects = {item["object_id"]: item for item in merged["objects"]}
        additions = {item["object_id"]: item for item in incoming["objects"]}
        overlap = objects.keys() & additions.keys()
        if node.operation == "compose" and overlap:
            raise ValueError("environment_composition.object_conflict")
        if node.operation == "overlay" and overlap != set(node.replace_object_ids):
            raise ValueError("environment_composition.explicit_conflict_targets_required")
        objects.update(additions)
        merged["objects"] = [objects[key] for key in sorted(objects)]
        merged["catalogs"] = sorted(set(merged["catalogs"]) | set(incoming["catalogs"]))
        for key in ("relationships", "validation_evidence"):
            entries = {encode_codepoint_finite_json_bytes(row): row for row in merged[key] + incoming[key]}
            merged[key] = [entries[key] for key in sorted(entries)]
    merged["manifest_id"] = node.manifest_id
    return _snapshot(node.node_id, merged)


def _validate_patch_records(patches):
    """Check what a patch can express without consulting an input manifest."""
    selected = set()
    for patch in patches:
        if (not isinstance(patch, dict) or set(patch) != {"object_id", "path", "expected", "replacement", "unit"}
                or not isinstance(patch["object_id"], str) or not patch["object_id"]
                or not isinstance(patch["path"], list) or not all(isinstance(part, str) and part for part in patch["path"])):
            raise ValueError("environment_composition.patch_selection_mismatch")
        path = patch["path"]
        target = (patch["object_id"], tuple(path))
        if target in selected:
            raise ValueError("environment_composition.overlapping_patch")
        selected.add(target)
        replacement = patch["replacement"]
        if len(path) == 2 and path[0] == "geometry" and path[1] in {"x", "y", "width", "length", "heading"}:
            if patch["unit"] != ("deg" if path[1] == "heading" else "m"):
                raise ValueError("environment_composition.patch_unit_or_geometry_mismatch")
            if type(replacement) not in (int, float) or (path[1] in {"width", "length"} and replacement <= 0):
                raise ValueError("environment_composition.patch_value_invalid")
        elif len(path) == 3 and path[0] == "component" and path[2] == "surface":
            if patch["unit"] != "surface_code":
                raise ValueError("environment_composition.patch_component_mismatch")
            if not isinstance(replacement, str) or replacement not in {"Asphalt", "Concrete", "HardPacked", "SoftDirt", "Water"}:
                raise ValueError("environment_composition.patch_value_invalid")
        else:
            raise ValueError("environment_composition.patch_property_unsupported")


def _patch(manifest, node, patches):
    _validate_patch_records(patches)
    value = manifest.to_metadata()
    objects = {item["object_id"]: item for item in value["objects"]}
    writes = []
    for patch in patches:
        item = objects.get(patch["object_id"])
        if item is None:
            raise ValueError("environment_composition.patch_target_missing")
        path = patch["path"]
        if path[0] == "geometry":
            if item["geometry"]["geometry_type"] != "rect":
                raise ValueError("environment_composition.patch_unit_or_geometry_mismatch")
            parent, key = item["geometry"]["coordinates"], path[1]
        else:
            components = [row for row in item["components"] if row["component_id"] == path[1]
                          and row["family"] == "surface_material"]
            if len(components) != 1:
                raise ValueError("environment_composition.patch_component_mismatch")
            parent, key = components[0]["attributes"], path[2]
        if key not in parent or encode_codepoint_finite_json_bytes(parent[key]) != encode_codepoint_finite_json_bytes(patch["expected"]):
            raise ValueError("environment_composition.patch_precondition_failed")
        writes.append((parent, key, patch["replacement"]))
    # Every precondition passes before any detached candidate write. Neither
    # failures nor successful publication mutate an input or a previous product.
    for parent, key, replacement in writes:
        parent[key] = replacement
    value["manifest_id"] = node.manifest_id
    return _snapshot(node.node_id, value)


def compile_environment_composition(root, *, previous=None):
    """Compile a finite typed DAG; reuse verified immutable per-node products.

    The in-process plan is internal authoring, not an executable/persisted ABI.
    Domain relationships remain manifest payload and are never traversed here.
    """
    if not isinstance(root, EnvironmentCompositionNode):
        raise TypeError("environment composition root must be a typed node")
    nodes, sources, edges = {}, {}, []
    pending = [root]
    while pending:
        node = pending.pop()
        if node.node_id in nodes:
            if nodes[node.node_id] is not node:
                raise ValueError("environment_composition.duplicate_node_identity")
            continue
        nodes[node.node_id] = node
        for item in node.inputs:
            if isinstance(item, EnvironmentCompositionNode):
                edges.append(DependencyEdge(item.node_id, node.node_id))
                pending.append(item)
            else:
                key = item.declaration.key
                prior = sources.get(key)
                if prior is not None and (prior.declaration != item.declaration or prior.snapshot.data != item.snapshot.data):
                    raise ValueError("environment_composition.source_identity_conflict")
                sources[key] = item
                _manifest(item.snapshot)
    order = order_dependencies(nodes, edges)
    if not order.valid:
        raise ValueError("environment_composition.build_cycle")
    python_root = Path(__file__).resolve().parents[2]
    source_pins = {name: raw_sha256((python_root / name).read_bytes()) for name in sorted(_LINEAGE_V1_PRODUCERS)}
    if previous is not None:
        if not isinstance(previous, CompiledEnvironmentComposition):
            raise TypeError("previous environment composition must be an owned compiled product")
        previous.checked_record()
    prior = {item.node_id: item for item in previous.products} if previous is not None else {}
    products, reused = {}, []
    for name in order.order:
        node = nodes[name]
        inputs = [products[item.node_id].manifest if isinstance(item, EnvironmentCompositionNode)
                  else item.snapshot for item in node.inputs]
        selections = [{"node": item.node_id} if isinstance(item, EnvironmentCompositionNode) else {
            "key": {"namespace": item.declaration.key.namespace, "local_id": item.declaration.key.local_id,
                    "exact_version": item.declaration.key.exact_version}, "owner": item.declaration.owner_ref,
        } for item in node.inputs]
        patches = [{"object_id": patch.object_id, "path": list(patch.property_path),
                    "expected": json.loads(patch.expected_json), "replacement": json.loads(patch.replacement_json),
                    "unit": patch.unit} for patch in node.patches]
        recipe = _snapshot(name + ".recipe", {
            "owner": COMPOSITION_OWNER, "node": name,
            "operation": node.operation, "manifest_id": node.manifest_id, "producer_sources": source_pins,
            "inputs": [{"selection": selection, "sha256": item.sha256} for selection, item in zip(selections, inputs)],
            "replace_object_ids": list(node.replace_object_ids),
            "patches": patches,
            "profile": node.projection_profile_id, "product_kinds": list(node.product_kinds),
        })
        old = prior.get(name)
        if old is not None and old.recipe.data == recipe.data:
            _manifest(old.manifest)
            products[name] = old
            reused.append(name)
            continue
        manifests = [_manifest(item) for item in inputs]
        derived = None
        if node.operation in {"reference", "include", "derive"}:
            output = inputs[0]
            if node.operation == "derive":
                result = build_environment_derived_products(manifests[0], EnvironmentDerivedProductRequest(
                    request_id=name, product_kinds=node.product_kinds,
                    source_projection_profile_id=node.projection_profile_id,
                ))
                if not result.valid:
                    raise ValueError(result.rejection_reason)
                derived = _snapshot(name + ".derived", result.bundle.to_metadata())
        elif node.operation == "patch":
            output = _patch(manifests[0], node, patches)
        else:
            output = _combine(manifests, node)
        _manifest(output)
        products[name] = EnvironmentCompositionProduct(name, recipe, output, derived)
    ordered = tuple(products[name] for name in order.order)
    result = CompiledEnvironmentComposition(products[root.node_id].manifest, ordered, _build_record(ordered),
                                            tuple(reused))
    object.__setattr__(result, "_issued_record", result.build_record.sha256)
    return result


def publish_composition_lineage(compiled: CompiledEnvironmentComposition, key: DeclarationKey) -> RawFileSnapshot:
    """Issue inert provenance for a selected manifest, not an executable graph.

    Intermediate bodies stay with the author. Factor the common producer
    inventory out of recipes while retaining their original exact digests.
    """
    if not isinstance(compiled, CompiledEnvironmentComposition) or not isinstance(key, DeclarationKey) or not key.exact_version:
        raise ValueError("environment_composition.explicit_publication_required")
    build = compiled.checked_record()
    recipes = [json.loads(item.recipe.data) for item in compiled.products]
    producers = recipes[0]["producer_sources"]
    if any(row.pop("producer_sources") != producers for row in recipes):
        raise ValueError("environment_composition.mixed_producer_inventory")
    normalized = _snapshot("normalized", _manifest(compiled.manifest).to_metadata())
    return _snapshot("environment-composition-lineage", {
        "profile": _LINEAGE_PROFILE,
        "key": {"namespace": key.namespace, "local_id": key.local_id, "exact_version": key.exact_version},
        "build": build, "recipes": recipes, "producer_sources": producers,
        "normalized_manifest_sha256": normalized.sha256,
    })


def _require(condition):
    if not condition:
        raise ValueError("environment_composition.invalid_lineage")


def _digest(value):
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) is not None


def verify_composition_lineage(evidence: dict, *, selection: Declaration, manifest: RawFileSnapshot) -> None:
    """Check retained selections and edges, never regenerate missing inputs.

    The enclosing World selection pins this evidence. Its internal checks do
    not authenticate the publisher or reconstruct unretained authoring bytes.
    """
    _require(set(evidence) == {"profile", "key", "build", "recipes", "producer_sources", "normalized_manifest_sha256"}
             and evidence["profile"] == _LINEAGE_PROFILE and selection.kind == COMPOSED_MANIFEST_KIND
             and selection.owner_ref == COMPOSITION_OWNER and selection.key.exact_version
             and evidence["key"] == {"namespace": selection.key.namespace, "local_id": selection.key.local_id,
                                     "exact_version": selection.key.exact_version}
             and evidence["normalized_manifest_sha256"] == manifest.sha256)
    build, recipes, producers = evidence["build"], evidence["recipes"], evidence["producer_sources"]
    _require(isinstance(build, dict) and set(build) == {"owner", "root", "nodes", "no_runtime_admission"}
             and build["owner"] == COMPOSITION_OWNER and build["no_runtime_admission"] is True
             and isinstance(recipes, list) and recipes and isinstance(build["nodes"], list)
             and len(build["nodes"]) == len(recipes) and isinstance(producers, dict)
             and _LINEAGE_V1_PRODUCERS <= producers.keys()
             and all(name and _digest(pin) for name, pin in producers.items()))
    outputs, leaves, referenced = {}, {}, set()
    for row, recipe in zip(build["nodes"], recipes):
        _require(isinstance(row, dict) and set(row) == {"id", "recipe_sha256", "manifest_sha256", "derived_sha256"}
                 and isinstance(row["id"], str) and row["id"] and row["id"] not in outputs
                 and _digest(row["manifest_sha256"]) and isinstance(recipe, dict)
                 and set(recipe) == {"owner", "node", "operation", "manifest_id", "inputs", "replace_object_ids",
                                     "patches", "profile", "product_kinds"}
                 and recipe["owner"] == COMPOSITION_OWNER and recipe["node"] == row["id"]
                 and _snapshot("recipe", {**recipe, "producer_sources": producers}).sha256 == row["recipe_sha256"])
        op = recipe["operation"]
        _require(all(isinstance(recipe[name], list) for name in ("inputs", "replace_object_ids", "patches", "product_kinds"))
                 and all(isinstance(item, str) for item in recipe["replace_object_ids"])
                 and isinstance(op, str) and (_digest(row["derived_sha256"]) if op == "derive" else row["derived_sha256"] is None))
        _validate_operation(op, len(recipe["inputs"]), recipe["manifest_id"], recipe["replace_object_ids"],
                            recipe["patches"], recipe["profile"], recipe["product_kinds"])
        try:
            _validate_patch_records(recipe["patches"])
        except ValueError as exc:
            raise ValueError("environment_composition.invalid_lineage") from exc
        for item in recipe["inputs"]:
            _require(isinstance(item, dict) and set(item) == {"selection", "sha256"} and _digest(item["sha256"])
                     and isinstance(item["selection"], dict))
            ref = item["selection"]
            if set(ref) == {"node"}:
                # Producer order is prerequisite-first; this rejects cycles and dangling edges.
                _require(isinstance(ref["node"], str) and outputs.get(ref["node"]) == item["sha256"])
                referenced.add(ref["node"])
            else:
                _require(set(ref) == {"key", "owner"} and isinstance(ref["owner"], str) and ref["owner"]
                         and isinstance(ref["key"], dict) and set(ref["key"]) == {"namespace", "local_id", "exact_version"}
                         and all(isinstance(v, str) and v for v in ref["key"].values()))
                leaf = DeclarationKey(**ref["key"])
                binding = (ref["owner"], item["sha256"])
                _require(leaves.setdefault(leaf, binding) == binding)
        if op in ("reference", "include", "derive"):
            _require(row["manifest_sha256"] == recipe["inputs"][0]["sha256"])
        outputs[row["id"]] = row["manifest_sha256"]
    _require(build["root"] == row["id"] and referenced == outputs.keys() - {build["root"]}
             and selection.content_pin == ContentPin("raw-file-sha256.v1", row["manifest_sha256"]))
