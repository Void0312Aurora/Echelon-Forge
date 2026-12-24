"""Qualification-only recursive force-package compiler.

Force packages describe organization and placement references.  The compiler
expands them into deterministic scenario entities but never creates native ECS
entities or grants task authority; those remain owned by existing scenario and
Joint contracts.
"""

from __future__ import annotations

from collections import deque
from dataclasses import asdict, dataclass, replace
from typing import Any, Mapping

from echelon_forge_sdk.composition.byte_facts import raw_sha256
from echelon_forge_sdk.composition.declarations import (
    Declaration, DeclarationError, DeclarationIndex, DeclarationKey, FrozenDeclarations,
)
from echelon_forge_sdk.composition.graph import DependencyEdge, rooted_cycle_witnesses
from echelon_forge_sdk.composition.identity import encode_ascii_escaped_python_json_v1_bytes
from echelon_forge_sdk.composition.references import ExplicitReference, RequiredSlots, bind_references

SCHEMA_VERSION = "echelon_forge.force_package.v1"
_SUPPORTED_FRAMES = frozenset({"local_enu", "geodetic"})
_ALLOWED_RELATIONSHIPS = frozenset({"membership", "task_authority", "communication"})


class ForcePackageError(ValueError):
    """Raised when a package cannot be safely expanded."""


@dataclass(frozen=True)
class PackageMember:
    member_id: str
    ref_kind: str
    ref: str
    role: str
    side: str | None = None

    def __post_init__(self) -> None:
        if not all(
            isinstance(value, str) and value.strip()
            for value in (self.member_id, self.ref_kind, self.ref, self.role)
        ):
            raise ValueError("member_id, ref_kind, ref, and role are required")
        if self.ref_kind not in {"package", "assembly"}:
            raise ValueError("ref_kind must be package or assembly")
        if self.side is not None and not self.side.strip():
            raise ValueError("side must be non-empty when supplied")
        if "/" in self.member_id or self.member_id in {".", ".."}:
            raise ValueError("member_id must be a scoped path segment")


@dataclass(frozen=True)
class PackageRelationship:
    relationship_type: str
    source: str
    target: str

    def __post_init__(self) -> None:
        if self.relationship_type not in _ALLOWED_RELATIONSHIPS:
            raise ValueError(f"unsupported relationship type: {self.relationship_type!r}")
        if not self.source.strip() or not self.target.strip():
            raise ValueError("relationship endpoints are required")


@dataclass(frozen=True)
class ForcePackage:
    package_id: str
    version: str
    side: str
    members: tuple[PackageMember, ...]
    reference_frame: str = "local_enu"
    anchor_ref: str = ""
    relationships: tuple[PackageRelationship, ...] = ()
    provenance_ref: str = ""

    def __post_init__(self) -> None:
        if not self.package_id.strip() or not self.version.strip() or not self.side.strip():
            raise ValueError("package identity and side are required")
        if "/" in self.package_id or self.package_id in {".", ".."}:
            raise ValueError("package_id must be a scoped path segment")
        if self.reference_frame not in _SUPPORTED_FRAMES:
            raise ValueError(f"unsupported reference_frame: {self.reference_frame!r}")
        _member_declarations(self)

    @property
    def ref(self) -> str:
        return f"{self.package_id}@{self.version}"


def _member_declarations(package: ForcePackage) -> FrozenDeclarations:
    """Declare scoped members; retain the owner's sorted duplicate diagnostic."""
    index = DeclarationIndex()
    index.register(Declaration(_package_key(package), "package", package.ref))
    duplicates = []
    for ordinal, member in enumerate(package.members):
        try:
            index.register(Declaration(
                DeclarationKey("force.member", member.member_id),
                "member", package.ref, ordinal,
            ))
        except DeclarationError:
            duplicates.append(member.member_id)
    if duplicates:
        raise ForcePackageError(
            f"force.member_id_duplicate:packages.{package.ref}.members.{min(duplicates)}.member_id"
        )
    return index.snapshot()


def _package_key(package: ForcePackage) -> DeclarationKey:
    return DeclarationKey("force.package", package.package_id, package.version)


def _relationship_is_bound(
    package: ForcePackage, declarations: FrozenDeclarations, relationship: PackageRelationship,
) -> bool:
    consumer = _package_key(package)
    return bind_references(
        declarations,
        (
            ExplicitReference(consumer, "source", DeclarationKey("force.member", relationship.source), "member"),
            ExplicitReference(consumer, "target", DeclarationKey("force.member", relationship.target), "member"),
        ),
        (RequiredSlots(consumer, ("source", "target")),),
    ).valid


@dataclass(frozen=True)
class AssemblyReference:
    assembly_id: str
    side: str
    capabilities: frozenset[str]


@dataclass(frozen=True)
class FlattenedEntity:
    entity_id: str
    package_ref: str
    member_ref: str
    role: str
    side: str
    provenance: tuple[str, ...]


@dataclass(frozen=True)
class CompiledRelationship:
    relationship_type: str
    source: str
    target: str
    package_ref: str


@dataclass(frozen=True)
class CompiledPackageInstance:
    instance_id: str
    package_ref: str
    reference_frame: str
    anchor_ref: str
    provenance_ref: str


@dataclass(frozen=True)
class CompiledForcePackage:
    schema_version: str
    package_ref: str
    entities: tuple[FlattenedEntity, ...]
    identity_digest: str
    relationships: tuple[CompiledRelationship, ...] = ()
    package_instances: tuple[CompiledPackageInstance, ...] = ()
    assembly_type_bindings: tuple[tuple[str, str], ...] = ()

    def _identity_payload(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "package_ref": self.package_ref,
            "entities": [asdict(entity) for entity in self.entities],
            "relationships": [asdict(relationship) for relationship in self.relationships],
            "package_instances": [asdict(instance) for instance in self.package_instances],
            "assembly_type_bindings": [
                {"assembly_id": assembly_id, "native_type": native_type}
                for assembly_id, native_type in self.assembly_type_bindings
            ],
        }

    def _calculate_identity_digest(self) -> str:
        # Preserve the v1 serialization, including JSON's default ASCII escaping.
        return raw_sha256(encode_ascii_escaped_python_json_v1_bytes(self._identity_payload()))

    def is_fresh(self) -> bool:
        """Check all compiled content, including the package graph and type bindings."""
        return self.identity_digest == self._calculate_identity_digest()

    def as_dict(self) -> dict[str, Any]:
        """Export detached evidence without exposing frozen records' mutable dictionaries."""
        return {**self._identity_payload(), "identity_digest": self.identity_digest}


@dataclass(frozen=True)
class _BoundPackage:
    members: tuple[Declaration | None, ...]
    relationship_endpoints: tuple[bool, ...]


def _bind_force_references(
    root: ForcePackage,
    packages: Mapping[str, ForcePackage],
    assemblies: Mapping[str, AssemblyReference],
) -> tuple[int, tuple[ForcePackage | AssemblyReference, ...], dict[int, _BoundPackage], set[tuple[str, ...]]]:
    """Bind logical owner declarations once; expand scoped occurrences later.

    Wire labels are matched to the actual supplied declaration, never split on
    '@' or resolved by version fallback. Noncanonical explicit mapping labels
    stay literal. Unreachable payloads are not walked or admitted.
    """
    registry = dict(packages)
    if root.ref in registry and registry[root.ref] != root:
        raise ForcePackageError("force.root_reference_conflict")
    registry.setdefault(root.ref, root)

    index = DeclarationIndex()
    payloads: list[ForcePackage | AssemblyReference] = []
    package_labels: dict[str, DeclarationKey] = {}
    for label, payload in registry.items():
        if not isinstance(label, str) or payload is None:
            # These entries were never resolvable by an authored string ref.
            continue
        key = DeclarationKey("force.package.wire", label)
        if (
            isinstance(payload, ForcePackage)
            and isinstance(payload.package_id, str)
            and isinstance(payload.version, str)
            and payload.ref == label
        ):
            key = _package_key(payload)
        index.register(Declaration(key, "package", label, len(payloads)))
        package_labels[label] = key
        payloads.append(payload)
    for label, payload in assemblies.items():
        if not isinstance(label, str) or payload is None:
            continue
        index.register(Declaration(
            DeclarationKey("force.assembly", label), "assembly", label, len(payloads),
        ))
        payloads.append(payload)
    declarations = index.snapshot()
    root_record = declarations.find(package_labels[root.ref])
    assert root_record is not None

    bound_packages: dict[int, _BoundPackage] = {}
    logical_nodes: dict[str, None] = {}
    edges: list[DependencyEdge] = []
    pending = deque([root_record])
    while pending:
        record = pending.popleft()
        if record.payload_index in bound_packages:
            continue
        package = payloads[record.payload_index]
        logical_nodes[package.ref] = None
        member_declarations = _member_declarations(package)
        bound_members: list[Declaration | None] = []
        for member in package.members:
            if member.ref_kind == "package":
                target = package_labels.get(member.ref, DeclarationKey("force.package.wire", member.ref))
            else:
                target = DeclarationKey("force.assembly", member.ref)
            # Bind individually so an unrelated missing target cannot suppress
            # independent domain diagnostics from valid sibling references.
            report = bind_references(
                declarations,
                (ExplicitReference(record.key, member.member_id, target, member.ref_kind),),
            )
            target_record = report.bindings.references[0].target if report.valid else None
            bound_members.append(target_record)
            if target_record is not None and member.ref_kind == "package":
                child = payloads[target_record.payload_index]
                logical_nodes[child.ref] = None
                edges.append(DependencyEdge(package.ref, child.ref))
                pending.append(target_record)
        bound_packages[record.payload_index] = _BoundPackage(
            tuple(bound_members), tuple(
                _relationship_is_bound(package, member_declarations, relationship)
                for relationship in package.relationships
            ),
        )

    # Identical logical edges have the same cycle path fact even if separate
    # member slots (or explicit wire labels) refer to that edge. Occurrence
    # multiplicity is retained in bound_members and the domain visit below.
    cycle_paths = set(rooted_cycle_witnesses(logical_nodes, dict.fromkeys(edges), root.ref))
    return root_record.payload_index, tuple(payloads), bound_packages, cycle_paths


def compile_force_package(
    root: ForcePackage,
    *,
    packages: Mapping[str, ForcePackage],
    assemblies: Mapping[str, AssemblyReference],
    role_capabilities: Mapping[str, frozenset[str]],
    assembly_type_names: Mapping[str, str] | None = None,
) -> CompiledForcePackage:
    """Expand a finite package DAG before scenario/native publication."""

    root_ordinal, payloads, bound_packages, cycle_paths = _bind_force_references(root, packages, assemblies)
    errors: list[str] = []
    entities: list[FlattenedEntity] = []
    relationships: list[CompiledRelationship] = []
    instances: list[CompiledPackageInstance] = []
    type_bindings: dict[str, str] = {}

    def visit(
        ordinal: int, path: tuple[str, ...], logical_path: tuple[str, ...]
    ) -> frozenset[str]:
        package = payloads[ordinal]
        if logical_path in cycle_paths:
            errors.append(f"force.membership_cycle:packages.{package.ref}")
            return frozenset()
        capabilities: set[str] = set()
        instances.append(
            CompiledPackageInstance(
                "/".join(path),
                package.ref,
                package.reference_frame,
                package.anchor_ref,
                package.provenance_ref,
            )
        )
        bound = bound_packages[ordinal]
        for relationship, endpoints_bound in zip(package.relationships, bound.relationship_endpoints, strict=True):
            if not endpoints_bound:
                errors.append(
                    f"force.relationship_endpoint_unknown:packages.{package.ref}.{relationship.source}->{relationship.target}"
                )
                continue
            relationships.append(
                CompiledRelationship(
                    relationship.relationship_type,
                    "/".join(path + (relationship.source,)),
                    "/".join(path + (relationship.target,)),
                    package.ref,
                )
            )
        for member, target in zip(package.members, bound.members, strict=True):
            member_path = path + (member.member_id,)
            if member.ref_kind == "package":
                if target is None:
                    errors.append(f"force.package_unknown:members.{'.'.join(member_path)}")
                    continue
                child = payloads[target.payload_index]
                if member.side is not None and member.side != package.side:
                    errors.append(f"force.side_conflict:members.{'.'.join(member_path)}")
                if child.side != package.side:
                    errors.append(
                        f"force.side_conflict:members.{'.'.join(member_path)}:child_side={child.side}"
                    )
                if child.reference_frame != package.reference_frame or child.anchor_ref != package.anchor_ref:
                    errors.append(f"force.frame_anchor_conflict:members.{'.'.join(member_path)}")
                required = role_capabilities.get(member.role)
                if required is None:
                    errors.append(f"force.role_unknown:members.{'.'.join(member_path)}")
                child_capabilities = visit(target.payload_index, member_path, logical_path + (child.ref,))
                if required is not None and not required.issubset(child_capabilities):
                    errors.append(f"force.role_capability_missing:members.{'.'.join(member_path)}")
                capabilities.update(child_capabilities)
                continue
            if target is None:
                errors.append(f"force.assembly_unknown:members.{'.'.join(member_path)}")
                continue
            assembly = payloads[target.payload_index]
            if assembly_type_names is not None:
                native_type = assembly_type_names.get(assembly.assembly_id)
                if not isinstance(native_type, str) or not native_type.strip():
                    errors.append(f"force.assembly_type_unknown:members.{'.'.join(member_path)}")
                else:
                    type_bindings[assembly.assembly_id] = native_type
            if assembly.side != package.side or (
                member.side is not None and member.side != assembly.side
            ):
                errors.append(f"force.side_conflict:members.{'.'.join(member_path)}")
            required = role_capabilities.get(member.role)
            if required is None:
                errors.append(f"force.role_unknown:members.{'.'.join(member_path)}")
            elif not required.issubset(assembly.capabilities):
                errors.append(f"force.role_capability_missing:members.{'.'.join(member_path)}")
            entities.append(
                FlattenedEntity(
                    entity_id="/".join(member_path),
                    package_ref=package.ref,
                    member_ref=assembly.assembly_id,
                    role=member.role,
                    side=assembly.side,
                    provenance=member_path,
                )
            )
            capabilities.update(assembly.capabilities)
        return frozenset(capabilities)

    visit(root_ordinal, (root.package_id,), (root.ref,))
    if errors:
        raise ForcePackageError("; ".join(sorted(set(errors))))
    entities.sort(key=lambda entity: entity.entity_id)
    relationships.sort(
        key=lambda item: (item.source, item.target, item.relationship_type, item.package_ref)
    )
    instances.sort(key=lambda item: item.instance_id)
    sorted_type_bindings = tuple(sorted(type_bindings.items()))
    compiled = CompiledForcePackage(
        SCHEMA_VERSION,
        root.ref,
        tuple(entities),
        "",
        tuple(relationships),
        tuple(instances),
        sorted_type_bindings,
    )
    return replace(compiled, identity_digest=compiled._calculate_identity_digest())


__all__ = [
    "AssemblyReference",
    "CompiledForcePackage",
    "CompiledRelationship",
    "CompiledPackageInstance",
    "FlattenedEntity",
    "ForcePackage",
    "ForcePackageError",
    "PackageMember",
    "PackageRelationship",
    "SCHEMA_VERSION",
    "compile_force_package",
]
