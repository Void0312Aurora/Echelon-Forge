"""Pinned World authoring products; no runtime owner, store or second resolver.

This owner composes the existing Environment Substrate producer with explicitly
selected scenario prefabs and retained native unit-catalog transport. Instance-specific Scenario compilation lives
in ``compiler.world_resource``. All retained payloads are immutable snapshots.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Iterable

from python.composition.byte_facts import RawFileSnapshot, matches_raw_bytes, raw_sha256, read_raw_file_snapshot
from python.composition.declarations import ContentPin, Declaration, DeclarationError, DeclarationIndex, DeclarationKey
from python.composition.graph import DependencyEdge, order_dependencies
from python.composition.identity import encode_codepoint_finite_json_bytes, reject_duplicate_json_pairs
from python.composition.references import ExplicitReference, RequiredSlots, bind_references
from python.scenario.environment_substrate import _eastern_plain_fixture_data as frozen
from python.scenario.environment_substrate.catalog import (
    ENVIRONMENT_SUBSTRATE_CATALOG_CONTRACT_VERSION, EnvironmentCatalogDescriptor,
    validate_environment_catalog_admission,
)
from python.scenario.environment_substrate.composition import (
    COMPOSED_MANIFEST_KIND, COMPOSITION_OWNER, LINEAGE_KIND, CompiledEnvironmentComposition,
    publish_composition_lineage, verify_composition_lineage,
)
from python.scenario.environment_substrate.derived_products import (
    EnvironmentDerivedProductRequest, build_environment_derived_products, retained_indexes_match,
)
from python.scenario.environment_substrate.generator import (
    EnvironmentGeneratorRequest, build_deterministic_generated_environment_manifest,
)
from python.scenario.environment_substrate.manifest import EnvironmentManifest, EnvironmentProjectionProfile
from python.scenario.environment_substrate.projection_setup import (
    build_world_zone_projection_setup_payload, read_retained_zone_projection,
)
from python.scenario.environment_substrate.validation import validate_environment_manifest
from python.scenario.environment_substrate.terrain_resource import (
    OVERLAY_KIND, TERRAIN_KIND, TERRAIN_MEMBER_KIND, SelectedTerrainResource,
)
from python.scenario.resource_paths import portable_resource_path, resolve_resource_child
from python.scenario.unit_catalog_resource import CATALOG_KIND, MEMBER_KINDS, SelectedUnitCatalog, UnitCatalogMember
from python.scenario.world_prefabs import ASSEMBLY_KIND, PrefabStep, assemble_prefab, prefab_steps

RAW_PROFILE = "raw-file-sha256.v1"
GROUND_ACCEPTANCE_KIND = "ground.field_acceptance"
GROUND_ACCEPTANCE_PATH = "field_acceptance.json"
WORLD_BUNDLE_SCHEMA = "ef.world-resource-bundle.v1"
WORLD_DEFINITION_SCHEMA = "ef.world-definition.v1"
_OWNER = "python.scenario.world_resources"
_ENV_KINDS = ("environment.manifest", "environment.generator_request", COMPOSED_MANIFEST_KIND)
_RETAINED_SELECTIONS = frozenset({"unit_catalog", "terrain", "terrain_overlay", "ground_acceptance", "environment_lineage"})
_PHASES = (
    ("Resolve", "python.composition.references.bind_references"),
    ("Import", "python.composition.byte_facts.RawFileSnapshot"),
    ("Normalize", "python.scenario.environment_substrate.manifest"),
    ("Validate", "python.scenario.environment_substrate.validation.validate_environment_manifest"),
    ("Compose", "python.scenario.environment_substrate.projection_setup.build_world_zone_projection_setup_payload"),
    ("Derive", "python.scenario.environment_substrate.derived_products.build_environment_derived_products"),
    ("Package", _OWNER),
)


def _key(value: DeclarationKey) -> dict[str, Any]:
    return {"namespace": value.namespace, "local_id": value.local_id, "exact_version": value.exact_version}


def _pin(value: ContentPin) -> dict[str, str]:
    return {"profile": value.profile, "digest": value.digest}


def _snapshot(name: str, data: Any) -> RawFileSnapshot:
    return RawFileSnapshot(Path(name), encode_codepoint_finite_json_bytes(data))


def _json(snapshot: RawFileSnapshot) -> dict[str, Any]:
    value = json.loads(snapshot.data, object_pairs_hook=reject_duplicate_json_pairs)
    if not isinstance(value, dict):
        raise ValueError("world_resource.payload_object_required")
    # Reject nonfinite values before any owner normalization/coercion.
    encode_codepoint_finite_json_bytes(value)
    return value


def _require_pin(snapshot: RawFileSnapshot, pin: ContentPin) -> None:
    if not isinstance(pin, ContentPin) or pin.profile != RAW_PROFILE or not matches_raw_bytes(snapshot.data, sha256=pin.digest):
        raise ValueError("world_resource.content_pin_mismatch")


def _source_inventory(value: dict[str, Any], *, manifest: bool) -> set[str]:
    """Check generation inventory against retained object-level evidence."""
    generation = value.get("generation", {}) if manifest else value
    declared = set(generation.get("source_inputs", ()))
    if not manifest:
        declared.update(row["ref_id"] for row in value.get("evidence_refs", ()))
        return declared
    observed: set[str] = set()
    has_inventory = False
    for obj in value.get("objects", ()):
        provenance = obj.get("provenance", {})
        if "source_inputs" in provenance or "evidence_refs" in provenance:
            has_inventory = True
            observed.update(provenance.get("source_inputs", ()))
            observed.update(row["ref_id"] for row in provenance.get("evidence_refs", ()))
            for name in ("generator_id", "generator_version"):
                if name in provenance and provenance[name] != generation.get(name):
                    raise ValueError("world_resource.source_provenance_mismatch")
    if has_inventory and observed != declared:
        raise ValueError("world_resource.source_provenance_mismatch")
    return declared


def _catalog_inventory(value: dict[str, Any], *, manifest: bool) -> set[str]:
    """Bind declared catalogs and retained object lineage, not mutable sources."""
    declared = set(value.get("catalogs" if manifest else "catalog_refs", ()))
    if manifest:
        for obj in value.get("objects", ()):
            catalog = obj.get("catalog_ref")
            provenance = obj.get("provenance", {})
            if catalog not in declared or provenance.get("catalog_id") != catalog:
                raise ValueError("world_resource.catalog_provenance_mismatch")
    return declared


_LEGACY_BUILD = "ef.world-build-record.v1"
_SCOPED_BUILD = "ef.world-build-record.v2"
_ENV_PATH = "scenario/environment_substrate/"
_SHARED_PRODUCERS = frozenset({
    "scenario/world_resources.py", "scenario/normalization.py",
    *(f"composition/{name}.py" for name in ("byte_facts", "declarations", "diagnostics", "graph",
                                            "identity", "references")),
})


def _product_producers(role: str, generated: bool) -> frozenset[str]:
    """Versioned recipe dependencies, independent of the current checkout on read.

    Downstream consumers see verified product bytes, not the code that made
    their inputs. A generator edit with identical output need not re-project.
    """
    if role.startswith("assembled:"):
        return _SHARED_PRODUCERS | {"scenario/world_prefabs.py"}
    modules = {"_resource_index", "components", "manifest", "validation"}
    if role == "environment_manifest":
        modules.add("catalog")
        if generated:
            modules.add("generator")
    elif role in ("zone_projection", "derived_products"):
        modules.update(("projection", "projection_setup" if role == "zone_projection" else "derived_products"))
    else:
        raise ValueError("world_bundle.unknown_recipe_owner")
    return _SHARED_PRODUCERS | {f"{_ENV_PATH}{name}.py" for name in modules}


def _producer_inventory(selections) -> set[str]:
    generated = selections["environment"]["kind"] == "environment.generator_request"
    paths = set().union(*(_product_producers(role, generated) for role in (
        "environment_manifest", "zone_projection", "derived_products")))
    if any(slot.startswith("assembly:") for slot in selections):
        paths.add("scenario/world_prefabs.py")
    if "environment_lineage" in selections:
        paths.add(_ENV_PATH + "composition.py")
    if "unit_catalog" in selections:
        paths.update(("scenario/unit_catalog_resource.py", "scenario/resource_paths.py"))
    if "terrain" in selections:
        paths.update(("scenario/resource_paths.py", _ENV_PATH + "terrain_resource.py",
                      _ENV_PATH + "_eastern_plain_fixture_data.py"))
    return paths


def _recipe_pin(role, inputs, options, producer_sources, selections, *, build_profile=_SCOPED_BUILD) -> ContentPin:
    if build_profile == _SCOPED_BUILD:
        generated = selections["environment"]["kind"] == "environment.generator_request"
        paths = _product_producers(role, generated)
        if role == "environment_manifest" and "environment_lineage" in selections:
            paths = paths | {_ENV_PATH + "composition.py"}
        producer_sources = {path: producer_sources[path] for path in paths}
    recipe = _snapshot("recipe.json", {
        "owner": _OWNER, "profile": WORLD_BUNDLE_SCHEMA,
        **({"build_profile": build_profile} if build_profile == _SCOPED_BUILD else {}),
        "producer_sources": producer_sources, "role": role,
        "inputs": [{"slot": slot, "pin": _pin(pin),
                    "selection": selections.get(slot)} for slot, pin in inputs],
        "options": options,
    })
    return ContentPin(RAW_PROFILE, recipe.sha256)


@dataclass(frozen=True)
class WorldResourceInput:
    """An explicitly selected declaration and its read-once consuming bytes."""

    declaration: Declaration
    snapshot: RawFileSnapshot

    def __post_init__(self) -> None:
        if not isinstance(self.declaration, Declaration) or not isinstance(self.snapshot, RawFileSnapshot):
            raise TypeError("world resource requires a Declaration and RawFileSnapshot")
        if self.declaration.content_pin is None:
            raise ValueError("world_resource.exact_pin_required")
        _require_pin(self.snapshot, self.declaration.content_pin)


def publish_composed_environment(
    compiled: CompiledEnvironmentComposition, *, key: DeclarationKey,
) -> tuple[WorldResourceInput, WorldResourceInput]:
    """Explicitly select an authored result and its lineage for World publication.

    This issues immutable inputs, not a file installation or runtime admission.
    """
    evidence = publish_composition_lineage(compiled, key)
    lineage_key = DeclarationKey(key.namespace, key.local_id + "/lineage", key.exact_version)

    def resource(identity, kind, snapshot):
        pin = ContentPin(RAW_PROFILE, snapshot.sha256)
        return WorldResourceInput(Declaration(identity, kind, COMPOSITION_OWNER, content_pin=pin), snapshot)

    return (resource(key, COMPOSED_MANIFEST_KIND, compiled.manifest),
            resource(lineage_key, LINEAGE_KIND, evidence))


@dataclass(frozen=True)
class WorldDefinition:
    """Reusable authoring selection, not a Scenario or a live World.

    Exact references use finite owner slots: environment, prefab:ID, catalog:ID,
    profile:ID, source:ID, optional assembly:ID steps and native unit_catalog/unit_member:PATH.
    Source prerequisites are evidence, not execution.
    A separate optional terrain/terrain_member:PATH closure selects only the
    existing native exact-population metric terrain owner, not arbitrary rasters.
    """

    key: DeclarationKey
    references: tuple[ExplicitReference, ...]
    projection_profile_id: str
    coordinate_frame: str = "local_enu_m"
    length_unit: str = "m"
    angle_unit: str = "deg"
    derived_product_kinds: tuple[str, ...] = ("surface_zone_index",)

    def __post_init__(self) -> None:
        if not isinstance(self.key, DeclarationKey) or not self.key.exact_version:
            raise ValueError("world_definition.exact_version_required")
        refs = tuple(self.references)
        if any(not isinstance(ref, ExplicitReference) or ref.consumer != self.key for ref in refs):
            raise ValueError("world_definition.reference_consumer_mismatch")
        if any(ref.expected_content_pin is None or ref.target.exact_version is None for ref in refs):
            raise ValueError("world_definition.exact_pin_required")
        if any(ref.expected_content_pin.profile != RAW_PROFILE for ref in refs):
            raise ValueError("world_definition.pin_profile_unsupported")
        if self.coordinate_frame != "local_enu_m":
            raise ValueError("world_definition.coordinate_frame_unsupported")
        if self.length_unit != "m" or self.angle_unit != "deg":
            raise ValueError("world_definition.units_unsupported")
        if not isinstance(self.projection_profile_id, str) or not self.projection_profile_id.strip():
            raise ValueError("world_definition.projection_profile_required")
        for ref in refs:
            if ref.slot == "environment":
                allowed = _ENV_KINDS
            elif ref.slot == "environment_lineage":
                allowed = (LINEAGE_KIND,)
            elif ref.slot.startswith("prefab:") and ref.slot != "prefab:":
                allowed = ("scenario.prefab",)
            elif ref.slot.startswith("assembly:") and ref.slot != "assembly:":
                allowed = (ASSEMBLY_KIND,)
            elif ref.slot.startswith("catalog:"):
                allowed = ("environment.catalog",)
            elif ref.slot.startswith("profile:"):
                allowed = ("environment.projection_profile",)
            elif ref.slot.startswith("source:"):
                allowed = ("world.source_evidence",)
            elif ref.slot == "unit_catalog":
                allowed = (CATALOG_KIND,)
            elif ref.slot.startswith("unit_member:"):
                allowed = tuple(MEMBER_KINDS.values())
            elif ref.slot == "ground_acceptance":
                allowed = (GROUND_ACCEPTANCE_KIND,)
            elif ref.slot == "terrain_overlay":
                allowed = (OVERLAY_KIND,)
            elif ref.slot == "terrain":
                allowed = (TERRAIN_KIND,)
            elif ref.slot.startswith("terrain_member:"):
                allowed = (TERRAIN_MEMBER_KIND,)
            else:
                raise ValueError("world_definition.slot_unsupported")
            if ref.expected_kind not in allowed:
                raise ValueError("world_definition.slot_kind_mismatch")
        composed = next((ref for ref in refs if ref.expected_kind == COMPOSED_MANIFEST_KIND), None)
        lineage = next((ref for ref in refs if ref.slot == "environment_lineage"), None)
        if (composed is None) != (lineage is None) or (composed and lineage.target != DeclarationKey(
                composed.target.namespace, composed.target.local_id + "/lineage", composed.target.exact_version)):
            raise ValueError("world_definition.composition_lineage_mismatch")
        object.__setattr__(self, "references", tuple(sorted(refs, key=lambda ref: ref.slot)))
        kinds = tuple(self.derived_product_kinds)
        if (not kinds or any(not isinstance(kind, str) or not kind or kind != kind.strip() for kind in kinds)
                or len(set(kinds)) != len(kinds)):
            raise ValueError("world_definition.invalid_derived_product_selection")
        object.__setattr__(self, "derived_product_kinds", kinds)

    def to_metadata(self) -> dict[str, Any]:
        return {
            "schema_version": WORLD_DEFINITION_SCHEMA,
            "key": _key(self.key),
            "coordinate_frame": self.coordinate_frame,
            "length_unit": self.length_unit,
            "angle_unit": self.angle_unit,
            "projection_profile_id": self.projection_profile_id,
            "derived_product_kinds": list(self.derived_product_kinds),
            "references": [
                {"slot": ref.slot, "target": _key(ref.target), "expected_kind": ref.expected_kind,
                 "expected_content_pin": _pin(ref.expected_content_pin)}
                for ref in self.references
            ],
        }

    @property
    def content_pin(self) -> ContentPin:
        return ContentPin(RAW_PROFILE, _snapshot("world-definition.json", self.to_metadata()).sha256)


def read_world_definition(value: dict[str, Any]) -> WorldDefinition:
    """Decode the same closed definition for a fresh build and a retained bundle."""
    if not isinstance(value, dict) or value.get("schema_version") != WORLD_DEFINITION_SCHEMA:
        raise ValueError("world_definition.schema_unsupported")
    try:
        key = DeclarationKey(**value["key"])
        definition = WorldDefinition(
            key=key,
            references=tuple(ExplicitReference(
                key, row["slot"], DeclarationKey(**row["target"]), row["expected_kind"],
                ContentPin(**row["expected_content_pin"]),
            ) for row in value["references"]),
            projection_profile_id=value["projection_profile_id"],
            coordinate_frame=value["coordinate_frame"], length_unit=value["length_unit"], angle_unit=value["angle_unit"],
            derived_product_kinds=tuple(value["derived_product_kinds"]),
        )
    except (KeyError, TypeError) as exc:
        raise ValueError("world_definition.closed_shape_required") from exc
    if definition.to_metadata() != value:
        raise ValueError("world_definition.closed_shape_required")
    return definition


@dataclass(frozen=True)
class WorldResourceProduct:
    role: str
    declaration: Declaration
    snapshot: RawFileSnapshot
    recipe_pin: ContentPin
    input_pins: tuple[tuple[str, ContentPin], ...]

    def __post_init__(self) -> None:
        WorldResourceInput(self.declaration, self.snapshot)
        if not isinstance(self.recipe_pin, ContentPin) or self.recipe_pin.profile != RAW_PROFILE:
            raise ValueError("world_resource.recipe_profile_unsupported")
        object.__setattr__(self, "input_pins", tuple(self.input_pins))

    def to_metadata(self) -> dict[str, Any]:
        return {
            "role": self.role, "key": _key(self.declaration.key), "kind": self.declaration.kind,
            "owner_ref": self.declaration.owner_ref, "content_pin": _pin(self.declaration.content_pin),
            "size_bytes": self.snapshot.size, "recipe_pin": _pin(self.recipe_pin),
            "input_pins": [{"slot": slot, "pin": _pin(pin)} for slot, pin in self.input_pins],
        }


@dataclass(frozen=True)
class CompiledWorldBundle:
    """Exact reusable products plus build evidence, never mutable World state."""

    definition: WorldDefinition
    declaration: Declaration
    manifest: RawFileSnapshot
    products: tuple[WorldResourceProduct, ...]
    build_receipt: RawFileSnapshot
    # Immutable views of this product tuple. A replaced bundle rebuilds them.
    terrain: SelectedTerrainResource | None = field(init=False, compare=False, repr=False)
    unit_catalog: SelectedUnitCatalog | None = field(init=False, compare=False, repr=False)

    def __post_init__(self) -> None:
        WorldResourceInput(self.declaration, self.manifest)
        object.__setattr__(self, "products", tuple(self.products))
        selected = {row.role: row for row in self.products}
        object.__setattr__(self, "terrain", _terrain_from_resources(selected))
        object.__setattr__(self, "unit_catalog", _unit_catalog_from_resources(selected))

    def product(self, role: str) -> WorldResourceProduct:
        matches = [row for row in self.products if row.role == role]
        if len(matches) != 1:
            raise ValueError(f"world_bundle.required_product_missing_or_duplicate:{role}")
        return matches[0]

    def verify(self, expected: ContentPin) -> None:
        _require_pin(self.manifest, expected)
        if self.declaration.content_pin != expected:
            raise ValueError("world_resource.content_pin_mismatch")
        metadata = _json(self.manifest)
        if (
            metadata.get("schema_version") != WORLD_BUNDLE_SCHEMA
            or set(metadata) != {"schema_version", "definition", "definition_pin", "sources", "products", "build_record"}
            or metadata.get("definition") != self.definition.to_metadata()
            or metadata.get("definition_pin") != _pin(self.definition.content_pin)
            or metadata.get("products") != [row.to_metadata() for row in self.products]
            or self.declaration.key != self.definition.key
            or self.declaration.kind != "world.compiled_bundle"
            or self.declaration.owner_ref != _OWNER
        ):
            raise ValueError("world_bundle.metadata_mismatch")
        for product in self.products:
            _require_pin(product.snapshot, product.declaration.content_pin)
        build_record = metadata["build_record"]
        if (not isinstance(build_record, dict)
                or set(build_record) != {"profile", "producer_sources", "phases", "no_runtime_admission"}
                or build_record["profile"] not in (_LEGACY_BUILD, _SCOPED_BUILD)
                or build_record["no_runtime_admission"] is not True):
            raise ValueError("world_bundle.build_record_invalid")
        by_role = {product.role: product for product in self.products}
        prefab_slots = {ref.slot for ref in self.definition.references if ref.slot.startswith("prefab:")}
        recipes = {ref.slot: _json(self.product(ref.slot).snapshot) for ref in self.definition.references
                   if ref.slot.startswith("assembly:")}
        steps = prefab_steps(recipes, prefab_slots)
        expected_roles = {
            "environment_manifest": "environment.manifest", "zone_projection": "environment.projection_setup",
            "derived_products": "environment.derived_products",
            **{slot: "scenario.prefab" for slot in prefab_slots},
            **{slot: ASSEMBLY_KIND for slot in recipes},
            **{step.role: "scenario.prefab" for step in steps},
            **{ref.slot: ref.expected_kind for ref in self.definition.references
               if ref.slot in _RETAINED_SELECTIONS or ref.slot.startswith(("unit_member:", "terrain_member:"))},
        }
        if {row.role for row in self.products} != set(expected_roles) or len(self.products) != len(expected_roles):
            raise ValueError("world_bundle.product_roles_mismatch")
        for role, kind in expected_roles.items():
            if by_role[role].declaration.kind != kind:
                raise ValueError("world_bundle.product_kind_mismatch")
        sources = metadata["sources"]
        if not isinstance(sources, list) or any(
            not isinstance(row, dict) or not isinstance(row.get("slot"), str)
            or not isinstance(row.get("owner_ref"), str) or not row["owner_ref"].strip()
            or type(row.get("size_bytes")) is not int or row["size_bytes"] < 0 for row in sources
        ):
            raise ValueError("world_bundle.source_records_invalid")
        source_by_slot = {row["slot"]: row for row in sources}
        if ("environment" not in source_by_slot or len(source_by_slot) != len(sources)
                or len(sources) != len(self.definition.references)
                or set(source_by_slot) != {ref.slot for ref in self.definition.references}):
            raise ValueError("world_bundle.source_records_mismatch")
        for ref in self.definition.references:
            row = source_by_slot[ref.slot]
            if (
                set(row) != {"slot", "key", "kind", "owner_ref", "pin", "size_bytes"}
                or row["key"] != _key(ref.target) or row["kind"] != ref.expected_kind
                or row["pin"] != _pin(ref.expected_content_pin)
            ):
                raise ValueError("world_bundle.source_selection_mismatch")
        manifest_value = _json(self.product("environment_manifest").snapshot)
        source_labels = {slot.removeprefix("source:") for slot in source_by_slot if slot.startswith("source:")}
        if _source_inventory(manifest_value, manifest=True) != source_labels:
            raise ValueError("world_resource.source_prerequisite_missing")
        # The retained manifest, not the publication's own bookkeeping, says which
        # catalogs and profiles the products were built from.
        catalog_ids = {slot.removeprefix("catalog:") for slot in source_by_slot if slot.startswith("catalog:")}
        if _catalog_inventory(manifest_value, manifest=True) != catalog_ids:
            raise ValueError("world_resource.catalog_prerequisite_mismatch")
        profile_ids = {slot.removeprefix("profile:") for slot in source_by_slot if slot.startswith("profile:")}
        retained_profiles = {row["profile_id"] for row in manifest_value.get("projection_profiles", ())}
        # A generated manifest carries exactly the selected profiles; a stored one may bring its own.
        generated = source_by_slot["environment"]["kind"] == "environment.generator_request"
        if ((generated and retained_profiles != profile_ids)
                or self.definition.projection_profile_id not in retained_profiles | profile_ids):
            raise ValueError("world_resource.profile_prerequisite_mismatch")
        producers = build_record["producer_sources"]
        if not isinstance(producers, dict) or not producers or any(
            not isinstance(key, str) or not isinstance(pin, str) or len(pin) != 64
            or any(c not in "0123456789abcdef" for c in pin) for key, pin in producers.items()
        ):
            raise ValueError("world_bundle.producer_sources_invalid")
        if build_record["profile"] == _SCOPED_BUILD and set(producers) != _producer_inventory(source_by_slot):
            raise ValueError("world_bundle.producer_inventory_mismatch")
        if build_record["phases"] != [{"phase": phase, "owner": owner} for phase, owner in _PHASES]:
            raise ValueError("world_bundle.producer_phases_mismatch")
        if "environment_lineage" in by_role:
            if (build_record["profile"] != _SCOPED_BUILD
                    or by_role["environment_lineage"].declaration.owner_ref != COMPOSITION_OWNER):
                raise ValueError("world_bundle.composition_owner_mismatch")
            source = source_by_slot["environment"]
            verify_composition_lineage(
                _json(by_role["environment_lineage"].snapshot),
                selection=Declaration(DeclarationKey(**source["key"]), source["kind"], source["owner_ref"],
                                      content_pin=ContentPin(**source["pin"])),
                manifest=by_role["environment_manifest"].snapshot,
            )
        manifest_inputs = tuple(sorted((ref.slot, ref.expected_content_pin) for ref in self.definition.references
                                if ref.slot in ("environment", "environment_lineage") or ref.slot.startswith(("source:", "catalog:"))
                                or (source_by_slot["environment"]["kind"] == "environment.generator_request"
                                    and ref.slot.startswith("profile:"))))
        projected_inputs = (("manifest", self.product("environment_manifest").declaration.content_pin), *(
            (ref.slot, ref.expected_content_pin) for ref in self.definition.references if ref.slot.startswith("profile:")
        ))
        inventories = {"environment_manifest": manifest_inputs, "zone_projection": projected_inputs,
                       "derived_products": projected_inputs}
        options = {"environment_manifest": {}, "zone_projection": {"profile_id": self.definition.projection_profile_id},
                   "derived_products": {"profile_id": self.definition.projection_profile_id,
                                        "kinds": list(self.definition.derived_product_kinds)}}
        for step in steps:
            inventories[step.role] = tuple(
                (slot, by_role["environment_manifest" if slot == "manifest" else slot].declaration.content_pin)
                for slot in step.dependencies
            )
            options[step.role] = {"operation": step.operation}
        nodes = [*source_by_slot, *expected_roles]
        # A passthrough prefab is the source node itself, not a self dependency.
        nodes = list(dict.fromkeys(nodes))
        edges = []
        for product in self.products:
            if product.role in source_by_slot:
                source = source_by_slot[product.role]
                if (product.declaration.key != DeclarationKey(**source["key"])
                        or product.declaration.owner_ref != source["owner_ref"]
                        or product.declaration.content_pin != ContentPin(**source["pin"])
                        or product.snapshot.size != source["size_bytes"]):
                    raise ValueError("world_bundle.prefab_selection_mismatch")
                if product.input_pins != ((product.role, product.declaration.content_pin),) or product.recipe_pin != product.declaration.content_pin:
                    raise ValueError("world_bundle.product_input_inventory_mismatch")
                continue
            expected_key = DeclarationKey(self.definition.key.namespace,
                                          self.definition.key.local_id + "/" + product.role,
                                          self.definition.key.exact_version)
            if product.declaration.key != expected_key or product.declaration.owner_ref != _OWNER:
                raise ValueError("world_bundle.product_owner_mismatch")
            if product.input_pins != inventories[product.role]:
                raise ValueError("world_bundle.product_input_inventory_mismatch")
            if product.recipe_pin != _recipe_pin(product.role, product.input_pins, options[product.role],
                                                  producers, source_by_slot, build_profile=build_record["profile"]):
                raise ValueError("world_bundle.product_recipe_mismatch")
            seen = set()
            for slot, pin in product.input_pins:
                if slot in seen:
                    raise ValueError("world_bundle.duplicate_product_input")
                seen.add(slot)
                if slot == "manifest":
                    prerequisite = "environment_manifest"
                    wanted = self.product(prerequisite).declaration.content_pin
                elif slot.startswith("assembled:"):
                    prerequisite = slot
                    wanted = by_role[slot].declaration.content_pin
                else:
                    prerequisite = slot
                    wanted = ContentPin(**source_by_slot[slot]["pin"]) if slot in source_by_slot else None
                if pin != wanted:
                    raise ValueError("world_bundle.product_input_mismatch")
                edges.append(DependencyEdge(prerequisite, product.role))
        if not order_dependencies(nodes, edges).valid:
            raise ValueError("world_bundle.product_dependency_invalid")

        # The pinned recipe describes inputs, not what the producer actually
        # emitted. Check the retained cross-domain identities before expanding
        # any roots. No generator or present-day source files are required.
        projection = _json(by_role["zone_projection"].snapshot)
        derived = _json(by_role["derived_products"].snapshot)
        manifest_id = manifest_value.get("manifest_id")
        if (not isinstance(manifest_id, str) or not manifest_id
                or manifest_value.get("coordinate_frame") != self.definition.coordinate_frame
                or projection.get("manifest_id") != manifest_id
                or projection.get("profile_id") != self.definition.projection_profile_id):
            raise ValueError("world_bundle.projection_source_mismatch")
        request = _derived_request(self.definition)
        rows = derived.get("products")
        if (derived.get("source_manifest_id") != manifest_id
                or encode_codepoint_finite_json_bytes(derived.get("request"))
                != encode_codepoint_finite_json_bytes(request.to_metadata())
                or not isinstance(rows, list) or len(rows) != len(request.product_kinds)
                or any(not isinstance(row, dict) or row.get("source_manifest_id") != manifest_id
                       or not isinstance(row.get("product_kind"), str) for row in rows)
                or {row["product_kind"] for row in rows} != set(request.product_kinds)):
            raise ValueError("world_bundle.derived_source_mismatch")

        manifest = EnvironmentManifest(**manifest_value)
        zones = read_retained_zone_projection(manifest, self.definition.projection_profile_id, projection)
        if not retained_indexes_match(manifest, request, zones, derived):
            raise ValueError("world_bundle.derived_product_mismatch")

        # Assembly v1 is a closed, pure transform of retained JSON. Verify all
        # nodes, even an intermediate later superseded by an explicit overlay.
        # A republished, internally consistent pin is not proof of this relation.
        for step in steps:
            value = _assemble_step(step, recipes, by_role)
            if encode_codepoint_finite_json_bytes(value) != by_role[step.role].snapshot.data:
                raise ValueError(f"world_bundle.assembled_prefab_mismatch:{step.role}")


def _derived_request(definition: WorldDefinition) -> EnvironmentDerivedProductRequest:
    return EnvironmentDerivedProductRequest(
        request_id=definition.key.local_id + "/derived", product_kinds=definition.derived_product_kinds,
        source_projection_profile_id=definition.projection_profile_id,
    )


def _assemble_step(
    step: PrefabStep, recipes: dict[str, dict], products: dict[str, WorldResourceProduct],
) -> dict[str, Any]:
    # Each edge decodes fresh values: a branch must not retain a sibling's edits.
    return assemble_prefab(
        recipes[step.source], [_json(products[role].snapshot) for role in step.inputs],
        _json(products["environment_manifest"].snapshot) if step.operation == "derive" else None,
    )


def _resolve(definition: WorldDefinition, resources: tuple[WorldResourceInput, ...]) -> dict[str, WorldResourceInput]:
    index = DeclarationIndex()
    index.register(Declaration(definition.key, "world.definition", _OWNER))
    by_key = {}
    for resource in resources:
        if not isinstance(resource, WorldResourceInput):
            raise TypeError("resource must be a WorldResourceInput")
        index.register(resource.declaration)
        by_key[resource.declaration.key] = resource
    slots = [ref.slot for ref in definition.references]
    required = tuple(dict.fromkeys(["environment", *slots]))
    report = bind_references(index.snapshot(), definition.references, (RequiredSlots(definition.key, required),))
    if not report.valid:
        raise DeclarationError(report.issues[0].diagnostic)
    return {row.slot: by_key[row.target.key] for row in report.bindings.references}


def _terrain_from_resources(selected: dict) -> SelectedTerrainResource | None:
    descriptor = selected.get("terrain")
    members = tuple((slot.removeprefix("terrain_member:"), resource.snapshot)
                    for slot, resource in selected.items() if slot.startswith("terrain_member:"))
    overlay = selected.get("terrain_overlay")
    # Retain the independent Ground evidence only for the precise fixture it
    # describes. It is neither a terrain member nor a native execution input.
    acceptance = selected.get("ground_acceptance")
    if acceptance is not None:
        if overlay is None:
            raise ValueError("world_resource.ground_acceptance_requires_overlay")
        declaration = acceptance.declaration
        if (declaration.owner_ref != "ground.fixture" or declaration.kind != GROUND_ACCEPTANCE_KIND
                or declaration.key.local_id != "eastern_plain.field_acceptance"
                or declaration.key.exact_version != "1"
                or (acceptance.snapshot.size, acceptance.snapshot.sha256) != frozen.FIXED_FILES[GROUND_ACCEPTANCE_PATH]):
            raise ValueError("world_resource.ground_acceptance_selection_unsupported")
    if descriptor is None:
        if members or overlay is not None:
            raise ValueError("world_resource.terrain_descriptor_required")
        return None
    if overlay is not None:
        declaration = overlay.declaration
        if (declaration.owner_ref != "native.environment" or declaration.kind != OVERLAY_KIND
                or declaration.key.local_id != "eastern_plain.field_overlay" or declaration.key.exact_version != "1"):
            raise ValueError("world_resource.terrain_overlay_selection_unsupported")
    return SelectedTerrainResource(descriptor.declaration, descriptor.snapshot, members,
                                   overlay.snapshot if overlay is not None else None)


def _unit_catalog_from_resources(selected: dict) -> SelectedUnitCatalog | None:
    manifest = selected.get("unit_catalog")
    members = [(slot.removeprefix("unit_member:"), resource) for slot, resource in selected.items()
               if slot.startswith("unit_member:")]
    if manifest is None:
        if members:
            raise ValueError("world_resource.unit_catalog_required")
        return None
    result = SelectedUnitCatalog(manifest.declaration, manifest.snapshot, tuple(
        UnitCatalogMember(path, next((kind for kind, value in MEMBER_KINDS.items() if value == resource.declaration.kind), ""),
                          resource.snapshot) for path, resource in members
    ))
    return result


def _producer_sources(selections) -> dict[str, str]:
    """Hash only selected owners; historical readers never reopen these paths."""
    root = Path(__file__).resolve().parent.parent
    return {name: raw_sha256((root / name).read_bytes()) for name in sorted(_producer_inventory(selections))}


def compile_world_resources(
    definition: WorldDefinition,
    resources: Iterable[WorldResourceInput],
    *,
    previous: CompiledWorldBundle | None = None,
) -> CompiledWorldBundle:
    """Run the finite Environment owners and package exact typed outputs.

    Pure Environment and prefab assembly products support incremental reuse;
    prefab sources and catalog/member bytes are exact passthrough selections. Recipe pins include
    owner profile, exact inputs and relevant options. Nothing executes callbacks
    from resources. Build dependencies are not domain relationship edges.
    """
    selected = _resolve(definition, tuple(resources))
    recipes = {slot: _json(resource.snapshot) for slot, resource in selected.items() if slot.startswith("assembly:")}
    steps = prefab_steps(recipes, {slot for slot in selected if slot.startswith("prefab:")})
    _unit_catalog_from_resources(selected)
    _terrain_from_resources(selected)
    if previous is not None:
        previous.verify(previous.declaration.content_pin)
    reused: list[str] = []
    products: list[WorldResourceProduct] = []
    prior = {item.role: item for item in previous.products} if previous else {}
    selections = {slot: {"slot": slot, "key": _key(resource.declaration.key),
                         "kind": resource.declaration.kind, "owner_ref": resource.declaration.owner_ref,
                         "pin": _pin(resource.declaration.content_pin), "size_bytes": resource.snapshot.size}
                  for slot, resource in selected.items()}
    producer_sources = _producer_sources(selections)

    def product(role: str, kind: str, inputs: tuple[tuple[str, ContentPin], ...], options: Any, make) -> WorldResourceProduct:
        inputs = tuple(sorted(inputs))
        recipe_pin = _recipe_pin(role, inputs, options, producer_sources, selections)
        old = prior.get(role)
        key = DeclarationKey(definition.key.namespace, definition.key.local_id + "/" + role, definition.key.exact_version)
        if old is not None and old.recipe_pin == recipe_pin and old.declaration.key == key:
            reused.append(role)
            result = old
        else:
            snapshot = _snapshot(role + ".json", make())
            result = WorldResourceProduct(role, Declaration(key, kind, _OWNER, content_pin=ContentPin(RAW_PROFILE, snapshot.sha256)),
                                          snapshot, recipe_pin, inputs)
        products.append(result)
        return result

    environment = selected["environment"]
    raw_environment = _json(environment.snapshot)
    catalogs = []
    profiles = []
    for slot, resource in selected.items():
        if slot.startswith("catalog:"):
            value = _json(resource.snapshot)
            if value.pop("contract_version", None) != ENVIRONMENT_SUBSTRATE_CATALOG_CONTRACT_VERSION:
                raise ValueError("world_resource.catalog_contract_unsupported")
            catalog = EnvironmentCatalogDescriptor(**value)
            if slot != "catalog:" + catalog.catalog_id:
                raise ValueError("world_resource.catalog_identity_mismatch")
            catalogs.append(catalog)
        elif slot.startswith("profile:"):
            profile = EnvironmentProjectionProfile(**_json(resource.snapshot))
            if slot != "profile:" + profile.profile_id:
                raise ValueError("world_resource.profile_identity_mismatch")
            profiles.append(profile)
    # A strict reusable publication binds every declared evidence reference.
    # The older direct Environment owner remains available for unpinned labels.
    sources = {slot.removeprefix("source:") for slot in selected if slot.startswith("source:")}
    source_inputs = _source_inventory(raw_environment, manifest=environment.declaration.kind != "environment.generator_request")
    if source_inputs != sources:
        raise ValueError("world_resource.source_prerequisite_missing")
    if raw_environment.get("coordinate_frame") != definition.coordinate_frame:
        raise ValueError("world_resource.coordinate_frame_mismatch")
    manifest_inputs = tuple((slot, resource.declaration.content_pin) for slot, resource in selected.items()
                             if slot in ("environment", "environment_lineage") or slot.startswith(("source:", "catalog:")))
    if environment.declaration.kind == "environment.generator_request":
        # The generator validates object profile references before publication.
        manifest_inputs += tuple((slot, resource.declaration.content_pin) for slot, resource in selected.items()
                                 if slot.startswith("profile:"))
    requested_catalogs = _catalog_inventory(
        raw_environment, manifest=environment.declaration.kind != "environment.generator_request",
    )
    if requested_catalogs != {catalog.catalog_id for catalog in catalogs}:
        raise ValueError("world_resource.catalog_prerequisite_mismatch")

    def make_manifest() -> dict[str, Any]:
        if environment.declaration.kind == "environment.generator_request":
            request_data = dict(raw_environment)
            tile = dict(request_data["tile_scheme"])
            tile.pop("tile_ids", None)
            request_data["tile_scheme"] = tile
            request = EnvironmentGeneratorRequest(**request_data)
            if (request.generator_id, request.generator_version) != ("deterministic_fixture_generator", "g0-k.20260606"):
                raise ValueError("world_resource.generator_unsupported")
            if set(request.catalog_refs) != {catalog.catalog_id for catalog in catalogs}:
                raise ValueError("world_resource.catalog_prerequisite_mismatch")
            manifest = build_deterministic_generated_environment_manifest(request, catalogs, projection_profiles=profiles)
        else:
            manifest = EnvironmentManifest(**raw_environment)
        result = validate_environment_manifest(manifest)
        if not result.valid:
            raise ValueError(result.rejection_reason)
        result = validate_environment_catalog_admission(manifest, catalogs)
        if not result.valid:
            raise ValueError(result.rejection_reason)
        return manifest.to_metadata()

    manifest_product = product("environment_manifest", "environment.manifest", manifest_inputs, {}, make_manifest)
    manifest = EnvironmentManifest(**_json(manifest_product.snapshot))
    if profiles:
        # A manifest may already carry the selected profile. Reuse it only when
        # the exact owner declaration agrees; a same-ID different profile fails.
        existing = {profile.profile_id: profile for profile in manifest.projection_profiles}
        additions = []
        for profile in profiles:
            existing_profile = existing.get(profile.profile_id)
            if existing_profile is not None:
                if existing_profile.to_metadata() != profile.to_metadata():
                    raise ValueError("world_resource.profile_conflict")
            else:
                additions.append(profile)
        if additions:
            manifest = replace(manifest, projection_profiles=manifest.projection_profiles + tuple(additions))
    profile_inputs = tuple((slot, resource.declaration.content_pin) for slot, resource in selected.items() if slot.startswith("profile:"))
    projected_inputs = (("manifest", manifest_product.declaration.content_pin), *profile_inputs)

    def make_projection() -> dict[str, Any]:
        result = build_world_zone_projection_setup_payload(manifest, profile_id=definition.projection_profile_id)
        if not result.valid:
            raise ValueError(result.rejection_reason)
        if not result.payload.zones:
            raise ValueError("world_resource.projection_zones_required")
        return result.payload.to_metadata()

    projection = product("zone_projection", "environment.projection_setup", projected_inputs,
                         {"profile_id": definition.projection_profile_id}, make_projection)

    def make_derived() -> dict[str, Any]:
        result = build_environment_derived_products(manifest, _derived_request(definition))
        if not result.valid:
            raise ValueError(result.rejection_reason)
        return result.bundle.to_metadata()

    product("derived_products", "environment.derived_products", projected_inputs,
            {"profile_id": definition.projection_profile_id, "kinds": list(definition.derived_product_kinds)}, make_derived)
    for slot, resource in selected.items():
        if slot.startswith(("prefab:", "assembly:", "unit_member:", "terrain_member:")) or slot in _RETAINED_SELECTIONS:
            # Preserve selected bytes; ScenarioCompiler/native Content own interpretation.
            old = prior.get(slot)
            if old is not None and old.declaration == resource.declaration and old.snapshot.data == resource.snapshot.data:
                products.append(old)
            else:
                products.append(WorldResourceProduct(slot, resource.declaration, resource.snapshot,
                                                     resource.declaration.content_pin,
                                                     ((slot, resource.declaration.content_pin),)))
    available = {row.role: row for row in products}
    available["manifest"] = manifest_product
    for step in steps:
        available[step.role] = product(
            step.role, "scenario.prefab",
            tuple((slot, available[slot].declaration.content_pin) for slot in step.dependencies),
            {"operation": step.operation}, lambda step=step: _assemble_step(step, recipes, available),
        )
    metadata = {
        "schema_version": WORLD_BUNDLE_SCHEMA, "definition": definition.to_metadata(),
        "definition_pin": _pin(definition.content_pin),
        "sources": list(selections.values()),
        "products": [row.to_metadata() for row in products],
        "build_record": {
            "profile": _SCOPED_BUILD, "producer_sources": producer_sources,
            "phases": [{"phase": phase, "owner": owner} for phase, owner in _PHASES],
            "no_runtime_admission": True,
        },
    }
    bundle_manifest = _snapshot("world-resource-bundle.json", metadata)
    declaration = Declaration(definition.key, "world.compiled_bundle", _OWNER,
                              content_pin=ContentPin(RAW_PROFILE, bundle_manifest.sha256))
    receipt = _snapshot("world-build-receipt.json", {
        "schema_version": "ef.world-build-receipt.v1", "bundle_pin": _pin(declaration.content_pin),
        "definition_pin": _pin(definition.content_pin),
        "phases": [{"phase": phase, "owner": owner} for phase, owner in _PHASES],
        "reused_products": reused,
        "generation": manifest.generation.to_metadata(), "coordinate_frame": manifest.coordinate_frame,
        "producer_sources": producer_sources,
        "units": {"length": definition.length_unit, "angle": definition.angle_unit},
        "projection_pin": _pin(projection.declaration.content_pin),
        "no_runtime_admission": True,
    })
    bundle = CompiledWorldBundle(definition, declaration, bundle_manifest, tuple(products), receipt)
    bundle.verify(declaration.content_pin)
    return bundle


def read_compiled_world_bundle(
    manifest: RawFileSnapshot,
    payloads: Iterable[RawFileSnapshot],
    *,
    expected: Declaration,
) -> CompiledWorldBundle:
    """Consume a separately pinned bundle without reopening mutable sources.

    Locators are caller-owned hints. Required payloads are matched by exact pin;
    historical resources need no current-source regeneration. Native and Scenario
    admission are still required by their existing owners.
    """
    WorldResourceInput(expected, manifest)
    if expected.kind != "world.compiled_bundle" or expected.owner_ref != _OWNER:
        raise ValueError("world_bundle.expected_contract_mismatch")
    metadata = _json(manifest)
    if metadata.get("schema_version") != WORLD_BUNDLE_SCHEMA:
        raise ValueError("world_bundle.schema_unsupported")
    if not isinstance(metadata.get("products"), list):
        raise ValueError("world_bundle.product_record_invalid")
    definition = read_world_definition(metadata.get("definition"))
    if metadata.get("definition_pin") != _pin(definition.content_pin):
        raise ValueError("world_bundle.definition_pin_mismatch")
    snapshots = {snapshot.sha256: snapshot for snapshot in payloads}
    products = []
    for row in metadata["products"]:
        if not isinstance(row, dict) or set(row) != {"role", "key", "kind", "owner_ref", "content_pin", "size_bytes", "recipe_pin", "input_pins"}:
            raise ValueError("world_bundle.product_record_invalid")
        if (not isinstance(row["role"], str) or not isinstance(row["input_pins"], list)
                or type(row["size_bytes"]) is not int or row["size_bytes"] < 0):
            raise ValueError("world_bundle.product_record_invalid")
        try:
            pin = ContentPin(**row["content_pin"])
            declaration = Declaration(DeclarationKey(**row["key"]), row["kind"], row["owner_ref"], content_pin=pin)
            recipe = ContentPin(**row["recipe_pin"])
            inputs = tuple((item["slot"], ContentPin(**item["pin"])) for item in row["input_pins"])
        except (KeyError, TypeError) as exc:
            raise ValueError("world_bundle.product_record_invalid") from exc
        snapshot = snapshots.get(pin.digest)
        if snapshot is None or snapshot.size != row["size_bytes"]:
            raise ValueError("world_bundle.payload_prerequisite_missing")
        products.append(WorldResourceProduct(row["role"], declaration, snapshot, recipe, inputs))
    if set(snapshots) != {product.snapshot.sha256 for product in products}:
        raise ValueError("world_bundle.unselected_payload")
    receipt = _snapshot("world-read-receipt.json", {"schema_version": "ef.world-read-receipt.v1",
                        "bundle_pin": _pin(expected.content_pin), "no_runtime_admission": True})
    bundle = CompiledWorldBundle(definition, expected, manifest, tuple(products), receipt)
    bundle.verify(expected.content_pin)
    return bundle


def read_pinned_world_document(path: Path, digest: str) -> dict[str, Any]:
    """Read one independently selected request or selection; never interpret paths from it here."""
    if not path.is_file():
        raise ValueError("world_publication.regular_file_required")
    snapshot = read_raw_file_snapshot(path)
    if snapshot.sha256 != digest:
        raise ValueError("world_publication.pin_mismatch")
    value = json.loads(snapshot.data, object_pairs_hook=reject_duplicate_json_pairs)
    if not isinstance(value, dict):
        raise ValueError("world_publication.object_required")
    encode_codepoint_finite_json_bytes(value)
    return value


def read_world_publication(
    root: Path, file: str, sha256: str,
) -> tuple[CompiledWorldBundle, dict[str, Any]]:
    """Open one pinned selection and its historical products without consulting sources."""
    portable_resource_path(file)
    selection = read_pinned_world_document(resolve_resource_child(root, file, strict=True), sha256)
    bundle, _ = read_world_bundle_selection(selection, project_root=root)
    return bundle, selection


def read_world_bundle_selection(
    selection: dict[str, Any], *, project_root: str | Path,
) -> tuple[CompiledWorldBundle, tuple[tuple[str, RawFileSnapshot], ...]]:
    """Resolve a file selection for Scenario, offline inspection or incremental reuse.

    Preserve each invoked locator alongside its actual read. This does not
    select a newer publication or reopen any authoring sources.
    """
    if not isinstance(selection, dict) or set(selection) != {"manifest_file", "manifest_pin", "key", "payload_files"}:
        raise ValueError("scenario.world_bundle.invalid_selection")
    if not isinstance(selection["payload_files"], list):
        raise ValueError("scenario.world_bundle.invalid_payload_files")
    reads = []
    for label in [selection["manifest_file"], *selection["payload_files"]]:
        if not isinstance(label, str) or not label:
            raise ValueError("scenario.world_bundle.invalid_locator")
        portable_resource_path(label)
        resolved = resolve_resource_child(Path(project_root), label, strict=True)
        if not resolved.is_file():
            raise ValueError("scenario.world_bundle.invalid_locator")
        reads.append((str(Path(project_root) / label), read_raw_file_snapshot(resolved)))
    pin = selection["manifest_pin"]
    key = selection["key"]
    if not isinstance(pin, dict) or set(pin) != {"profile", "digest"}:
        raise ValueError("scenario.world_bundle.invalid_pin")
    if not isinstance(key, dict) or set(key) != {"namespace", "local_id", "exact_version"}:
        raise ValueError("scenario.world_bundle.invalid_key")
    expected = Declaration(DeclarationKey(**key), "world.compiled_bundle", _OWNER,
                           content_pin=ContentPin(**pin))
    snapshots = tuple(snapshot for _path, snapshot in reads)
    bundle = read_compiled_world_bundle(snapshots[0], snapshots[1:], expected=expected)
    return bundle, tuple(reads)
