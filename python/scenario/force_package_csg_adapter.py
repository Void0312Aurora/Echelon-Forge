"""Qualification bridge from generic force packages to the maintained CSG compiler.

The bridge compares organization identity with an existing scenario expansion.
CSG remains the owner of geometry, embarked inventory and native scenario
materialization; this module never creates entities or installs relationships.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, fields, replace
from typing import Any, Iterable, Mapping, Protocol, Sequence
from weakref import WeakKeyDictionary, WeakValueDictionary

from echelon_forge_sdk.composition.byte_facts import raw_sha256
from echelon_forge_sdk.composition.declarations import (
    Declaration, DeclarationError, DeclarationIndex, DeclarationKey, FrozenDeclarations, _insert_unique,
)
from echelon_forge_sdk.composition.identity import encode_codepoint_finite_json_text
from echelon_forge_sdk.composition.references import BindingReport, ExplicitReference, RequiredSlots, bind_references
from echelon_forge_sdk.composition.values import freeze_json_mapping
from python.scenario.compiler import CompiledScenario

from .force_package import (
    AssemblyReference,
    CompiledForcePackage,
    ForcePackage,
    ForcePackageError,
    compile_force_package,
)


class CsgScenarioSnapshot:
    """Sealed JSON surface; only the issuing owner can admit it to the loader.

    Compiler runtime DTOs stay behind the owner boundary. Instantiation exports
    detached, ordinary dictionaries/lists for the existing CSG consumers.
    """

    __slots__ = ("__weakref__",)

    @property
    def scenario_digest(self) -> str:
        return _SNAPSHOT_OWNERS[self].scenario_digest

    @property
    def merged_scenario_data(self) -> Mapping[str, Any]:
        return freeze_json_mapping(self.instantiate())

    def instantiate(self) -> dict[str, Any]:
        return json.loads(_SNAPSHOT_OWNERS[self].scenario_json)

    def is_fresh(self) -> bool:
        owner = _SNAPSHOT_OWNERS.get(self)
        if owner is None:
            return False
        try:
            _validated_csg_metadata(owner.source)
            return _fresh_scenario_digest(owner.source) == self.scenario_digest
        except ForcePackageError:
            return False


@dataclass(frozen=True)
class CsgForcePackageQualification:
    """Public evidence and between-phase guards; digest ownership is in the ADR."""

    package_ref: str
    package_identity_digest: str
    csg_schema: str
    group_id: str
    entity_bindings: tuple[tuple[str, str], ...]
    entity_bindings_digest: str
    entity_binding_projection: tuple[tuple[str, str, str, str, str, str], ...]
    scenario_digest: str
    embarked_inventory_digest: str
    geometry_digest: str
    compiled_relationships_digest: str
    relationship_edges: tuple[tuple[str, str, str], ...]
    evidence_refs: tuple[str, ...]
    snapshot: CsgScenarioSnapshot


@dataclass(frozen=True)
class _SnapshotOwner:
    source: CompiledScenario
    scenario_json: str
    scenario_digest: str
    geometry_digest: str
    receipts: set[tuple[Any, ...]]


# Weak ownership lasts exactly as long as callers retain the issued snapshot.
# Receipts contain only immutable evidence, never a reference back to the key.
_SNAPSHOT_OWNERS: WeakKeyDictionary[CsgScenarioSnapshot, _SnapshotOwner] = WeakKeyDictionary()
_SCENARIO_SNAPSHOTS: WeakValueDictionary[int, CsgScenarioSnapshot] = WeakValueDictionary()


def _qualification_evidence(qualification: CsgForcePackageQualification) -> tuple[Any, ...]:
    return tuple(
        getattr(qualification, field.name)
        for field in fields(qualification)
        if field.name != "snapshot"
    )


def _issue_snapshot(scenario: CompiledScenario, csg_meta: Mapping[str, Any]) -> CsgScenarioSnapshot:
    digest = _fresh_scenario_digest(scenario)
    snapshot = _SCENARIO_SNAPSHOTS.get(id(scenario))
    if snapshot is None:
        snapshot = CsgScenarioSnapshot()
        _SNAPSHOT_OWNERS[snapshot] = _SnapshotOwner(
            scenario, encode_codepoint_finite_json_text(scenario.merged_scenario_data), digest,
            _digest(csg_meta.get("geometry", {})), set(),
        )
        _SCENARIO_SNAPSHOTS[id(scenario)] = snapshot
    elif snapshot.scenario_digest != digest:
        raise ForcePackageError("force.csg_qualification_snapshot_mismatch")
    return snapshot


class _CompiledScenarioLoader(Protocol):
    def load_compiled_scenario(self, compiled_scenario: CompiledScenario, seed: int = 42) -> Any: ...


def _digest(value: Any) -> str:
    return raw_sha256(encode_codepoint_finite_json_text(value).encode())


@dataclass(frozen=True)
class _CsgRows:
    """Common metadata declarations beside the owner's opaque row ordinals."""

    namespace: str
    consumer: DeclarationKey
    declarations: FrozenDeclarations
    payloads: tuple[Any, ...]

    @property
    def names(self) -> tuple[str, ...]:
        return tuple(record.key.local_id for record in self.declarations.records if record.kind == "row")

    def lookup(self, name: str) -> Any:
        if not isinstance(name, str):
            return None
        target = self.declarations.find(DeclarationKey(self.namespace, name))
        return None if target is None else self.payloads[target.payload_index]

    def bind(self, pairs: Iterable[tuple[str, Any]], slots: tuple[str, ...]) -> BindingReport:
        return bind_references(
            self.declarations,
            (
                ExplicitReference(
                    self.consumer, slot,
                    DeclarationKey(self.namespace, name)
                    if isinstance(name, str) else DeclarationKey("force.csg.invalid", ""),
                    "row",
                )
                for slot, name in pairs
            ),
            (RequiredSlots(self.consumer, slots),),
        )


def _index_csg_rows(
    namespace: str, rows: Iterable[tuple[str, Any]], duplicate_detail: str,
) -> _CsgRows:
    consumer = DeclarationKey("force.csg.scope", namespace)
    index = DeclarationIndex()
    index.register(Declaration(consumer, "scope", namespace))
    payloads = []
    for name, row in rows:
        try:
            index.register(Declaration(DeclarationKey(namespace, name), "row", namespace, len(payloads)))
        except DeclarationError as exc:
            raise ForcePackageError(duplicate_detail) from exc
        payloads.append(row)
    return _CsgRows(namespace, consumer, index.snapshot(), tuple(payloads))


def _csg_entities(compiled_scenario: CompiledScenario, group_id: str) -> _CsgRows:
    def selected_rows():
        for entity in compiled_scenario.merged_scenario_data.get("entities", []):
            if not isinstance(entity, dict) or not isinstance(entity.get("csg_member"), dict) or entity["csg_member"].get("group_id") != group_id:
                continue
            name = str(entity.get("name", "")).strip()
            if not name:
                raise ForcePackageError("force.csg_entity_name_duplicate")
            yield name, entity

    result = _index_csg_rows("force.csg.entity", selected_rows(), "force.csg_entity_name_duplicate")
    if not result.payloads:
        raise ForcePackageError("force.csg_entities_required")
    return result


def _csg_groups(csg_meta: Mapping[str, Any]) -> _CsgRows:
    groups = csg_meta.get("groups")
    if not isinstance(groups, list) or not groups:
        raise ForcePackageError("force.csg_groups_required")

    def selected_rows():
        for group in groups:
            if not isinstance(group, dict):
                raise ForcePackageError("force.csg_group_metadata_invalid")
            group_id = group.get("group_id")
            if not isinstance(group_id, str) or not group_id.strip():
                raise ForcePackageError("force.csg_group_metadata_invalid")
            yield group_id, group

    return _index_csg_rows(
        "force.csg.group", selected_rows(), "force.csg_group_unknown_or_duplicate:groups",
    )


def _validated_csg_metadata(
    scenario: CompiledScenario,
) -> tuple[dict[str, Any], _CsgRows]:
    # These checks must run in both phases: compiler freshness also covers
    # dependencies, while runtime metadata is separate mutable compiler output.
    if not scenario.is_fresh():
        raise ForcePackageError("force.csg_scenario_stale")
    meta = scenario.merged_scenario_data.get("meta", {})
    csg_meta = meta.get("csg", {}) if isinstance(meta, dict) else {}
    if not isinstance(csg_meta, dict) or csg_meta.get("schema") != "csg.group_composition.v2":
        raise ForcePackageError("force.csg_schema_not_maintained")
    if scenario.runtime_metadata.meta_config.get("csg") != csg_meta:
        raise ForcePackageError("force.csg_runtime_metadata_mismatch")
    return csg_meta, _csg_groups(csg_meta)


def _fresh_scenario_digest(scenario: CompiledScenario) -> str:
    # Only use after _validated_csg_metadata: is_fresh() has recomputed the
    # compiler's identical canonical digest. Legacy snapshots may omit it.
    return scenario.semantic_digest or _digest(scenario.merged_scenario_data)


def _csg_guide_frame(guide: Mapping[str, Any]) -> str:
    # The compiler preserves the source ``geo`` guide and adds the derived
    # local ``pos`` for replay.  ``geo`` therefore takes precedence when both
    # are present; a snapshot with neither frame is malformed.
    if "geo" in guide:
        return "geodetic"
    if "pos" in guide:
        return "local_enu"
    if not guide:
        raise ForcePackageError("force.csg_guide_frame_ambiguous")
    raise ForcePackageError("force.csg_guide_frame_ambiguous")


def _compiled_relationships_digest(compiled: CompiledForcePackage) -> str:
    return _digest([relationship.__dict__ for relationship in compiled.relationships])


def _compiled_relationship_edges(
    compiled: CompiledForcePackage,
) -> tuple[tuple[str, str, str], ...]:
    """Expose scoped relationship evidence without granting runtime authority."""
    return tuple(
        (relationship.relationship_type, relationship.source, relationship.target)
        for relationship in compiled.relationships
    )


def qualify_force_package_against_csg(
    *,
    package: ForcePackage,
    packages: Mapping[str, ForcePackage],
    assemblies: Mapping[str, AssemblyReference],
    role_capabilities: Mapping[str, frozenset[str]],
    scenario: CompiledScenario,
    group_id: str,
    entity_bindings: Mapping[str, str],
    assembly_type_names: Mapping[str, str],
) -> CsgForcePackageQualification:
    """Compare one compiled package with the existing CSG expansion.

    The caller supplies explicit links from scoped organization IDs to existing
    scenario names, and from assembly IDs to native type names. No domain naming
    or capability inference is introduced into the generic package compiler.
    """

    compiled: CompiledForcePackage = compile_force_package(
        package,
        packages=packages,
        assemblies=assemblies,
        role_capabilities=role_capabilities,
        assembly_type_names=assembly_type_names,
    )
    # Organization evidence cannot authorize a Joint command. This bridge has
    # no Joint admission receipt, so authority claims must stop before sealing.
    for relationship in compiled.relationships:
        if relationship.relationship_type == "task_authority":
            raise ForcePackageError(
                "force.command_authority_unauthorized:relationships."
                f"{relationship.source}->{relationship.target}"
            )
    csg_meta, groups = _validated_csg_metadata(scenario)
    group = groups.lookup(group_id)
    if group is None:
        raise ForcePackageError(f"force.csg_group_unknown_or_duplicate:groups.{group_id}")
    if group.get("side") != package.side:
        raise ForcePackageError("force.csg_group_side_mismatch")
    guide = group.get("guide")
    ships = group.get("ships")
    inventory = group.get("embarked_inventory")
    if not isinstance(guide, dict) or not isinstance(ships, list) or not isinstance(inventory, list):
        raise ForcePackageError("force.csg_group_metadata_incomplete")
    declared_entity_names = {
        name
        for row in ships
        if isinstance(row, dict)
        for name in row.get("entity_names", [])
        if isinstance(name, str) and name.strip()
    }
    frame = _csg_guide_frame(guide)
    for instance in compiled.package_instances:
        if instance.reference_frame != frame or instance.anchor_ref != group_id:
            raise ForcePackageError(f"force.csg_frame_anchor_mismatch:packages.{instance.instance_id}")
    csg_entities = _csg_entities(scenario, group_id)
    if not csg_entities.bind(((name, name) for name in declared_entity_names), csg_entities.names).valid:
        raise ForcePackageError("force.csg_group_entity_metadata_mismatch")
    ship_member_ids = {row.get("member_id") for row in ships if isinstance(row, dict)}
    for row in inventory:
        if not isinstance(row, dict) or row.get("embarked_on") not in ship_member_ids:
            raise ForcePackageError("force.csg_inventory_host_unknown")
        if not isinstance(row.get("count"), int) or isinstance(row["count"], bool) or row["count"] < 0:
            raise ForcePackageError("force.csg_inventory_count_invalid")
    if any(not isinstance(slot, str) for slot in entity_bindings):
        raise ForcePackageError("force.csg_binding_scope_mismatch:entity_bindings")
    bindings = csg_entities.bind(
        entity_bindings.items(), tuple(entity.entity_id for entity in compiled.entities),
    )
    if any(
        issue.diagnostic.code in {
            "kernel.binding.missing_slot", "kernel.binding.extra_slot", "kernel.binding.duplicate_slot",
        }
        for issue in bindings.issues
    ):
        raise ForcePackageError("force.csg_binding_scope_mismatch:entity_bindings")
    names = tuple(entity_bindings.values())
    if any(not isinstance(name, str) for name in names):
        # Preserve the former error order for malformed hashable values too:
        # duplicate target is reported before unknown/missing target.
        seen: dict[Any, None] = {}
        duplicate = False
        for name in names:
            if not _insert_unique(seen, name, None):
                duplicate = True
        if duplicate:
            raise ForcePackageError("force.csg_binding_duplicate:entity_bindings")
        raise ForcePackageError("force.csg_entity_set_mismatch:entity_bindings")
    inverse = csg_entities.bind(((name, name) for name in names), csg_entities.names)
    if any(issue.diagnostic.code == "kernel.binding.duplicate_slot" for issue in inverse.issues):
        raise ForcePackageError("force.csg_binding_duplicate:entity_bindings")
    if not inverse.valid or not bindings.valid:
        raise ForcePackageError("force.csg_entity_set_mismatch:entity_bindings")
    entity_binding_projection = []
    for generic in compiled.entities:
        target = bindings.bindings.find(csg_entities.consumer, generic.entity_id).target
        name = target.key.local_id
        csg_entity = csg_entities.payloads[target.payload_index]
        member = csg_entity.get("csg_member")
        if not isinstance(member, dict) or not isinstance(csg_entity.get("pos"), list) or len(csg_entity["pos"]) != 3:
            raise ForcePackageError(f"force.csg_entity_metadata_incomplete:{name}")
        if generic.member_ref not in assembly_type_names:
            raise ForcePackageError(f"force.csg_assembly_type_unknown:members.{generic.entity_id}")
        if (
            assembly_type_names[generic.member_ref] != csg_entity.get("type")
            or generic.role != member.get("role")
            or generic.side != csg_entity.get("side")
        ):
            raise ForcePackageError(f"force.csg_entity_projection_mismatch:{name}")
        entity_binding_projection.append(
            (
                generic.entity_id,
                name,
                assembly_type_names[generic.member_ref],
                generic.role,
                generic.side,
                generic.member_ref,
            )
        )

    snapshot = _issue_snapshot(scenario, csg_meta)
    owner = _SNAPSHOT_OWNERS[snapshot]
    scenario_digest = snapshot.scenario_digest
    geometry_digest = owner.geometry_digest
    relationships_digest = _compiled_relationships_digest(compiled)
    relationship_edges = _compiled_relationship_edges(compiled)
    sorted_bindings = tuple(sorted(entity_bindings.items()))
    qualification = CsgForcePackageQualification(
        package_ref=compiled.package_ref,
        package_identity_digest=compiled.identity_digest,
        csg_schema=csg_meta["schema"],
        group_id=group_id,
        entity_bindings=sorted_bindings,
        entity_bindings_digest=_digest(sorted_bindings),
        entity_binding_projection=tuple(sorted(entity_binding_projection)),
        scenario_digest=scenario_digest,
        embarked_inventory_digest=_digest(group.get("embarked_inventory", [])),
        geometry_digest=geometry_digest,
        compiled_relationships_digest=relationships_digest,
        relationship_edges=relationship_edges,
        evidence_refs=(
            f"force.package:{compiled.package_ref}",
            f"force.identity:{compiled.identity_digest}",
            f"force.relationships:{relationships_digest}",
            "scenario.csg.group_composition.v2",
            f"scenario.identity:{scenario_digest}",
            f"scenario.csg.geometry:{geometry_digest}",
        ),
        snapshot=snapshot,
    )
    owner.receipts.add(_qualification_evidence(qualification))
    return qualification


def load_qualified_csg_scenario(
    loader: _CompiledScenarioLoader,
    *,
    scenario: CompiledScenario,
    qualifications: Sequence[CsgForcePackageQualification],
    compiled_packages: Mapping[str, CompiledForcePackage],
    seed: int = 42,
) -> Any:
    """Validate the qualified snapshot, then delegate to the maintained loader.

    Every CSG group must have a qualification result bound to the independently
    compiled package identity supplied by the caller. No positions, entities,
    inventories or relationship authority are synthesized by this bridge.
    """
    _, groups = _validated_csg_metadata(scenario)
    qualified_ids = [qualification.group_id for qualification in qualifications]
    if (
        not qualified_ids or any(not isinstance(name, str) for name in qualified_ids)
        or not groups.bind(((name, name) for name in qualified_ids), groups.names).valid
    ):
        raise ForcePackageError("force.csg_qualification_scope_mismatch")
    if not isinstance(compiled_packages, Mapping) or not compiled_packages:
        raise ForcePackageError("force.csg_compiled_package_scope_required")
    # A logical package may be independently qualified against multiple groups.
    # Coverage is exact over package refs, not an occurrence uniqueness rule.
    package_refs = tuple(dict.fromkeys(qualification.package_ref for qualification in qualifications))
    if any(not isinstance(ref, str) for ref in (*package_refs, *compiled_packages)):
        raise ForcePackageError("force.csg_compiled_package_scope_mismatch")
    packages = _index_csg_rows(
        "force.csg.compiled_package", compiled_packages.items(),
        "force.csg_compiled_package_scope_mismatch",
    )
    package_bindings = packages.bind(((ref, ref) for ref in package_refs), packages.names)
    if not package_bindings.valid:
        raise ForcePackageError("force.csg_compiled_package_scope_mismatch")
    scenario_digest = _fresh_scenario_digest(scenario)
    snapshot = qualifications[0].snapshot
    owner = _SNAPSHOT_OWNERS.get(snapshot)
    if owner is None or owner.source is not scenario or snapshot.scenario_digest != scenario_digest:
        raise ForcePackageError("force.csg_qualification_snapshot_mismatch")
    for qualification in qualifications:
        target = package_bindings.bindings.find(packages.consumer, qualification.package_ref).target
        compiled = packages.payloads[target.payload_index]
        if (
            not isinstance(compiled, CompiledForcePackage)
            or compiled.package_ref != qualification.package_ref
            or compiled.identity_digest != qualification.package_identity_digest
            or not compiled.is_fresh()
        ):
            raise ForcePackageError("force.csg_compiled_package_identity_mismatch")
        if (
            qualification.snapshot is not snapshot
            or qualification.scenario_digest != scenario_digest
            or _qualification_evidence(qualification) not in owner.receipts
        ):
            raise ForcePackageError("force.csg_qualification_receipt_mismatch")
    # Publish detached JSON from the seal, preserving the compiler's runtime
    # DTOs and dependency contract. No domain compilation is repeated here.
    data = snapshot.instantiate()
    published = replace(
        scenario,
        merged_scenario_data=data,
        runtime_metadata=replace(scenario.runtime_metadata, meta_config=data.get("meta", {})),
    )
    return loader.load_compiled_scenario(published, seed=seed)


__all__ = ["CsgScenarioSnapshot", "CsgForcePackageQualification", "qualify_force_package_against_csg", "load_qualified_csg_scenario"]
