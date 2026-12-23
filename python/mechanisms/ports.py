"""Qualification-only typed mechanism port graph prototype.

The compiler validates a small semantic graph before any native/provider
publication.  It does not execute mechanisms or admit plugins; production
composition and scheduler evidence remain owned by the native contracts.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Mapping, Sequence

from python.composition.byte_facts import matches_raw_bytes, raw_sha256
from python.composition.declarations import (
    ContentPin, Declaration, DeclarationError, DeclarationIndex, DeclarationKey,
    DeclarationUnionConflict, FrozenDeclarations, union_owned_declarations,
)
from python.composition.graph import DependencyEdge, cycle_witnesses
from python.composition.identity import encode_codepoint_finite_json_bytes
from python.composition.references import ExplicitReference, RequiredSlots, bind_references
from python.composition.values import (
    freeze_json_mapping, freeze_json_value, inspect_field_keys, thaw_json_value,
)

SCHEMA_VERSION = "echelon_forge.mechanism_ports.v1"


@dataclass(frozen=True)
class PortSpec:
    name: str
    schema: str
    unit: str | None = None
    frame: str | None = None
    visibility: str = "belief"
    required: bool = True
    freshness: str | None = None

    def __post_init__(self) -> None:
        for field_name in ("name", "schema", "visibility"):
            value = getattr(self, field_name)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{field_name} must be a non-empty string")
        if self.unit is not None and (not isinstance(self.unit, str) or not self.unit.strip()):
            raise ValueError("unit must be a non-empty string when supplied")
        if self.frame is not None and (not isinstance(self.frame, str) or not self.frame.strip()):
            raise ValueError("frame must be a non-empty string when supplied")
        if self.freshness is not None and (
            not isinstance(self.freshness, str) or not self.freshness.strip()
        ):
            raise ValueError("freshness must be a non-empty string when supplied")
        if type(self.required) is not bool:
            raise TypeError("required must be a bool")
        if self.visibility not in {"belief", "truth", "agent_observation", "effect"}:
            raise ValueError(f"unsupported visibility: {self.visibility!r}")


@dataclass(frozen=True)
class MechanismSpec:
    mechanism_id: str
    version: str
    inputs: tuple[PortSpec, ...] = ()
    outputs: tuple[PortSpec, ...] = ()
    stateful: bool = False
    clock: str = "window"
    delay_windows: int = 0
    implementation_ref: str = "qualification.stub"
    required_capabilities: tuple[str, ...] = ()
    parameters: Mapping[str, Any] = field(default_factory=dict)
    backend_ref: str = "qualification.unspecified"
    clock_policy: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.mechanism_id.strip() or not self.version.strip():
            raise ValueError("mechanism_id and version are required")
        if self.clock not in {"window", "per_second", "per_tick"}:
            raise ValueError(f"unsupported mechanism clock: {self.clock!r}")
        if (
            isinstance(self.delay_windows, bool)
            or not isinstance(self.delay_windows, int)
            or self.delay_windows < 0
        ):
            raise ValueError("delay_windows must be a non-negative integer")
        if not isinstance(self.stateful, bool):
            raise TypeError("stateful must be a bool")
        for ports, side in ((self.inputs, "input"), (self.outputs, "output")):
            if len({port.name for port in ports}) != len(ports):
                raise ValueError(f"duplicate {side} port name")
        # Numerical cadence does not imply future-affecting private state.
        # A per-second sampler/algebra may be stateless; delayed edges still
        # require their explicitly declared source-owned retained state below.
        for name in ("implementation_ref", "backend_ref"):
            value = getattr(self, name)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{name} must be a non-empty string")
        object.__setattr__(self, "parameters", freeze_json_mapping(self.parameters))
        object.__setattr__(self, "clock_policy", freeze_json_mapping(self.clock_policy))

@dataclass(frozen=True)
class GraphEdge:
    source_node: str
    source_port: str
    target_node: str
    target_port: str
    delayed: bool = False
    delay_windows: int = 0
    state_owner: str | None = None

    def __post_init__(self) -> None:
        if not all(
            isinstance(value, str) and value.strip()
            for value in (self.source_node, self.source_port, self.target_node, self.target_port)
        ):
            raise ValueError("graph edge node and port names are required")
        if not isinstance(self.delayed, bool):
            raise TypeError("delayed must be a bool")
        if (
            isinstance(self.delay_windows, bool)
            or not isinstance(self.delay_windows, int)
            or self.delay_windows < 0
        ):
            raise ValueError("edge delay_windows must be a non-negative integer")
        if self.state_owner is not None and (
            not isinstance(self.state_owner, str) or not self.state_owner.strip()
        ):
            raise ValueError("state_owner must be a non-empty string when supplied")
        if not self.delayed and (self.delay_windows or self.state_owner is not None):
            raise ValueError("non-delayed edges cannot declare delay or state ownership")


@dataclass(frozen=True)
class GraphDiagnostic:
    code: str
    path: str
    message: str


@dataclass(frozen=True)
class NativeStageContractProjection:
    """One authored node mapped to an immutable owner manifest snapshot.

    The projection is evidence for qualification only.  It contains no
    callable, scheduler handle or provider installation request.
    """

    node_id: str
    authored_node: Mapping[str, Any]
    owner_contract: Mapping[str, Any]

    def __post_init__(self) -> None:
        object.__setattr__(self, "authored_node", freeze_json_mapping(self.authored_node))
        object.__setattr__(self, "owner_contract", freeze_json_mapping(self.owner_contract))

    @property
    def stage_node_id(self) -> str:
        return self.owner_contract["node_id"]

    @property
    def owner_module(self) -> str:
        return self.owner_contract["owner_module"]

    def _identity_payload(self) -> dict[str, Any]:
        return {
            "node_id": self.node_id,
            "stage_node_id": self.stage_node_id,
            "owner_module": self.owner_module,
            "authored_node": thaw_json_value(self.authored_node),
            "owner_contract": thaw_json_value(self.owner_contract),
        }

    @property
    def identity_digest(self) -> str:
        return _digest(self._identity_payload())

    def as_dict(self) -> dict[str, Any]:
        payload = self._identity_payload()
        return {**payload, "identity_digest": _digest(payload)}


@dataclass(frozen=True)
class StageManifestQualificationProjection:
    """Static graph-to-native contract evidence with a stable identity.

    ``qualification_only`` and ``executable`` are deliberately explicit so a
    downstream consumer cannot mistake this artifact for an executable native
    graph or a scheduler installation plan.
    """

    graph_identity_digest: str
    manifest_registry_digest: str
    node_contracts: tuple[NativeStageContractProjection, ...]
    edge_bindings: tuple[GraphEdge, ...]
    identity_digest: str
    qualification_only: bool = True
    executable: bool = False

    def as_dict(self) -> dict[str, Any]:
        return {
            "graph_identity_digest": self.graph_identity_digest,
            "manifest_registry_digest": self.manifest_registry_digest,
            "node_contracts": [contract.as_dict() for contract in self.node_contracts],
            "edge_bindings": [edge.__dict__ for edge in self.edge_bindings],
            "identity_digest": self.identity_digest,
            "qualification_only": self.qualification_only,
            "executable": self.executable,
        }


@dataclass(frozen=True)
class SchemaVocabularyEntry:
    """One owner-declared schema and the native contract that owns it."""

    schema: str
    owner_ref: str

    def __post_init__(self) -> None:
        for field_name in ("schema", "owner_ref"):
            value = getattr(self, field_name)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{field_name} must be a non-empty string")


@dataclass(frozen=True)
class MechanismSchemaVocabulary:
    """Immutable owner vocabulary used to qualify mechanism port schemas.

    Schema labels and owner references are compiler input evidence. Runtime
    catalog locks own descriptor admission, implementation versions and trust;
    StageNodeManifest owns packet/shard/publication contracts. Neither owner
    defines the finer port units, frames or freshness labels in this view.
    """

    vocabulary_id: str
    version: str
    entries: tuple[SchemaVocabularyEntry, ...]

    def __post_init__(self) -> None:
        for field_name in ("vocabulary_id", "version"):
            value = getattr(self, field_name)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{field_name} must be a non-empty string")
        entries = tuple(self.entries)
        if not entries:
            raise ValueError("entries must not be empty")
        if any(not isinstance(entry, SchemaVocabularyEntry) for entry in entries):
            raise TypeError("entries must contain SchemaVocabularyEntry values")
        try:
            self._entry_declarations(entries)
        except DeclarationError as error:
            raise ValueError("schema vocabulary entries must use unique schema names") from error
        object.__setattr__(self, "entries", entries)

    @staticmethod
    def _entry_declarations(
        entries: tuple[SchemaVocabularyEntry, ...], *, offset: int = 0,
    ) -> FrozenDeclarations:
        return FrozenDeclarations(tuple(
            Declaration(DeclarationKey("mechanism.schema", entry.schema),
                        "schema", entry.owner_ref, offset + ordinal)
            for ordinal, entry in enumerate(entries)
        ))

    @property
    def schema_names(self) -> frozenset[str]:
        return frozenset(entry.schema for entry in self.entries)

    def as_dict(self) -> dict[str, Any]:
        return {
            "vocabulary_id": self.vocabulary_id,
            "version": self.version,
            "entries": [
                {"schema": entry.schema, "owner_ref": entry.owner_ref}
                for entry in sorted(self.entries, key=lambda item: item.schema)
            ],
        }

    @property
    def identity_digest(self) -> str:
        return _digest(self.as_dict())


@dataclass(frozen=True)
class MechanismSchemaVocabularyRegistry:
    """Merge owner-supplied schema vocabularies without inventing ownership.

    This is a compiler input view, not a separately persisted catalog lock.
    Entries are derived from the owner vocabularies; the existing serialized
    view and digest remain stable for qualification identity compatibility.
    """

    registry_id: str
    version: str
    vocabularies: tuple[MechanismSchemaVocabulary, ...]

    def __post_init__(self) -> None:
        for field_name in ("registry_id", "version"):
            value = getattr(self, field_name)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{field_name} must be a non-empty string")
        vocabularies = tuple(self.vocabularies)
        if not vocabularies:
            raise ValueError("vocabularies must not be empty")
        if any(not isinstance(item, MechanismSchemaVocabulary) for item in vocabularies):
            raise TypeError("vocabularies must contain MechanismSchemaVocabulary values")
        sources = DeclarationIndex()
        for ordinal, item in enumerate(vocabularies):
            # The source registry admits exactly one version per vocabulary
            # ID, so the key is unversioned; the owner payload carries version.
            try:
                sources.register(Declaration(
                    DeclarationKey("mechanism.schema_vocabulary", item.vocabulary_id),
                    "schema_vocabulary", item.vocabulary_id, ordinal,
                ))
            except DeclarationError as error:
                raise ValueError("schema vocabulary registry ids must be unique") from error
        object.__setattr__(
            self,
            "vocabularies",
            tuple(sorted(vocabularies, key=lambda item: item.vocabulary_id)),
        )
        _ = self.entries  # Validate ownership at construction, before compilation.

    @property
    def entries(self) -> tuple[SchemaVocabularyEntry, ...]:
        sources: list[FrozenDeclarations] = []
        owned_entries: list[SchemaVocabularyEntry] = []
        for vocabulary in self.vocabularies:
            sources.append(vocabulary._entry_declarations(vocabulary.entries, offset=len(owned_entries)))
            owned_entries.extend(vocabulary.entries)
        try:
            groups = union_owned_declarations(
                sources, payloads_equivalent=lambda left, right: owned_entries[left] == owned_entries[right],
            )
        except DeclarationUnionConflict as error:
            raise ValueError(
                f"schema registry owner conflict for {error.attempted.key.local_id!r}: "
                f"{error.previous.owner_ref!r} versus {error.attempted.owner_ref!r}"
            ) from error
        # Select the later equivalent owner entry, as before, without storing
        # a merged shadow catalog or dropping the original source vocabularies.
        return tuple(owned_entries[group[-1].payload_index] for group in sorted(
            groups, key=lambda group: group[0].key.local_id,
        ))

    @property
    def vocabulary_id(self) -> str:
        return self.registry_id

    @property
    def schema_names(self) -> frozenset[str]:
        return frozenset(entry.schema for entry in self.entries)

    def as_dict(self) -> dict[str, Any]:
        return {
            "registry_id": self.registry_id,
            "version": self.version,
            "vocabularies": [item.as_dict() for item in self.vocabularies],
            "entries": [
                {"schema": entry.schema, "owner_ref": entry.owner_ref}
                for entry in self.entries
            ],
        }

    @property
    def identity_digest(self) -> str:
        return _digest(self.as_dict())


SchemaVocabulary = MechanismSchemaVocabulary | MechanismSchemaVocabularyRegistry


@dataclass(frozen=True)
class FreshnessVocabularyEntry:
    """One owner-declared sampling/freshness label."""

    freshness: str
    owner_ref: str

    def __post_init__(self) -> None:
        for field_name in ("freshness", "owner_ref"):
            value = getattr(self, field_name)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{field_name} must be a non-empty string")


@dataclass(frozen=True)
class FreshnessVocabulary:
    """Immutable owner vocabulary for port sampling/freshness semantics."""

    vocabulary_id: str
    version: str
    entries: tuple[FreshnessVocabularyEntry, ...]

    def __post_init__(self) -> None:
        for field_name in ("vocabulary_id", "version"):
            value = getattr(self, field_name)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{field_name} must be a non-empty string")
        entries = tuple(self.entries)
        if not entries:
            raise ValueError("entries must not be empty")
        if any(not isinstance(entry, FreshnessVocabularyEntry) for entry in entries):
            raise TypeError("entries must contain FreshnessVocabularyEntry values")
        try:
            FrozenDeclarations(tuple(
                Declaration(DeclarationKey("mechanism.freshness", entry.freshness),
                            "freshness", entry.owner_ref, ordinal)
                for ordinal, entry in enumerate(entries)
            ))
        except DeclarationError as error:
            raise ValueError("freshness vocabulary entries must use unique labels") from error
        object.__setattr__(self, "entries", entries)

    @property
    def freshness_names(self) -> frozenset[str]:
        return frozenset(entry.freshness for entry in self.entries)

    def as_dict(self) -> dict[str, Any]:
        return {
            "vocabulary_id": self.vocabulary_id,
            "version": self.version,
            "entries": [
                {"freshness": entry.freshness, "owner_ref": entry.owner_ref}
                for entry in sorted(self.entries, key=lambda item: item.freshness)
            ],
        }

    @property
    def identity_digest(self) -> str:
        return _digest(self.as_dict())


@dataclass(frozen=True)
class CompiledMechanismGraph:
    graph_id: str
    nodes: tuple[tuple[str, MechanismSpec], ...]
    edges: tuple[GraphEdge, ...]
    diagnostics: tuple[GraphDiagnostic, ...]
    identity_digest: str
    external_inputs: frozenset[str] = frozenset()
    schema_version: str = SCHEMA_VERSION
    schema_vocabulary_ref: str | None = None
    schema_vocabulary_version: str | None = None
    schema_vocabulary_digest: str | None = None
    freshness_vocabulary_ref: str | None = None
    freshness_vocabulary_version: str | None = None
    freshness_vocabulary_digest: str | None = None

    @property
    def valid(self) -> bool:
        return not self.diagnostics

    def as_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "graph_id": self.graph_id,
            "nodes": [
                {
                    "id": node_id,
                    "mechanism_id": spec.mechanism_id,
                    "version": spec.version,
                    "inputs": [_port_dict(port) for port in spec.inputs],
                    "outputs": [_port_dict(port) for port in spec.outputs],
                    "stateful": spec.stateful,
                    "clock": spec.clock,
                    "delay_windows": spec.delay_windows,
                    "implementation_ref": spec.implementation_ref,
                    "required_capabilities": list(spec.required_capabilities),
                    "parameters": thaw_json_value(spec.parameters),
                    "backend_ref": spec.backend_ref,
                    "clock_policy": thaw_json_value(spec.clock_policy),
                }
                for node_id, spec in self.nodes
            ],
            "edges": [edge.__dict__ for edge in self.edges],
            "external_inputs": sorted(self.external_inputs),
            "schema_vocabulary": (
                None
                if self.schema_vocabulary_ref is None
                else {
                    "vocabulary_id": self.schema_vocabulary_ref,
                    "version": self.schema_vocabulary_version,
                    "identity_digest": self.schema_vocabulary_digest,
                }
            ),
            "freshness_vocabulary": (
                None
                if self.freshness_vocabulary_ref is None
                else {
                    "vocabulary_id": self.freshness_vocabulary_ref,
                    "version": self.freshness_vocabulary_version,
                    "identity_digest": self.freshness_vocabulary_digest,
                }
            ),
            "diagnostics": [diagnostic.__dict__ for diagnostic in self.diagnostics],
            "identity_digest": self.identity_digest,
        }


class MechanismGraphError(ValueError):
    """Raised only when graph construction inputs are malformed."""


def _port_dict(port: PortSpec) -> dict[str, Any]:
    return {
        "name": port.name,
        "schema": port.schema,
        "unit": port.unit,
        "frame": port.frame,
        "visibility": port.visibility,
        "required": port.required,
        "freshness": port.freshness,
    }


def _identity_payload(
    graph_id: str,
    nodes: Mapping[str, MechanismSpec],
    edges: Sequence[GraphEdge],
    *,
    external_inputs: frozenset[str],
    schema_vocabulary: SchemaVocabulary | None = None,
    freshness_vocabulary: FreshnessVocabulary | None = None,
) -> dict[str, Any]:
    payload = {
        "schema_version": SCHEMA_VERSION,
        "graph_id": graph_id,
        "nodes": {
            node_id: {
                "mechanism_id": spec.mechanism_id,
                "version": spec.version,
                "inputs": [_port_dict(port) for port in spec.inputs],
                "outputs": [_port_dict(port) for port in spec.outputs],
                "stateful": spec.stateful,
                "clock": spec.clock,
                "delay_windows": spec.delay_windows,
                "implementation_ref": spec.implementation_ref,
                "required_capabilities": sorted(spec.required_capabilities),
                "parameters": thaw_json_value(spec.parameters),
                "backend_ref": spec.backend_ref,
                "clock_policy": thaw_json_value(spec.clock_policy),
            }
            for node_id, spec in sorted(nodes.items())
        },
        "edges": [
            edge.__dict__
            for edge in sorted(
                edges,
                key=lambda item: (
                    item.source_node,
                    item.source_port,
                    item.target_node,
                    item.target_port,
                    item.delayed,
                    item.delay_windows,
                    item.state_owner or "",
                ),
            )
        ],
        "external_inputs": sorted(external_inputs),
    }
    if schema_vocabulary is not None:
        payload["schema_vocabulary"] = {
            "vocabulary_id": schema_vocabulary.vocabulary_id,
            "version": schema_vocabulary.version,
            "identity_digest": schema_vocabulary.identity_digest,
        }
    if freshness_vocabulary is not None:
        payload["freshness_vocabulary"] = {
            "vocabulary_id": freshness_vocabulary.vocabulary_id,
            "version": freshness_vocabulary.version,
            "identity_digest": freshness_vocabulary.identity_digest,
        }
    return payload


def _digest(payload: Mapping[str, Any]) -> str:
    encoded = encode_codepoint_finite_json_bytes(payload)
    return raw_sha256(encoded)


def _parameter_kind(value: Any) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, int):
        return "integer"
    if isinstance(value, float):
        return "number"
    if isinstance(value, str):
        return "string"
    if isinstance(value, Mapping):
        return "object"
    if isinstance(value, (tuple, list)):
        return "array"
    return "unsupported"


class _MechanismIndex:
    """Graph-instance metadata over owner-held mechanism and port objects."""

    def __init__(self, nodes: Sequence[tuple[str, MechanismSpec]]) -> None:
        builder = DeclarationIndex()
        self.payloads: list[MechanismSpec | PortSpec] = []
        for node_id, spec in nodes:
            builder.register(Declaration(
                self.node_key(node_id), "node", spec.mechanism_id, len(self.payloads)
            ))
            self.payloads.append(spec)
            for kind, ports in (("input", spec.inputs), ("output", spec.outputs)):
                for port in ports:
                    builder.register(Declaration(
                        self.port_key(node_id, port.name, kind), kind,
                        spec.mechanism_id, len(self.payloads),
                    ))
                    self.payloads.append(port)
        self.declarations = builder.snapshot()

    @staticmethod
    def node_key(node_id: str) -> DeclarationKey:
        return DeclarationKey("mechanism.node", node_id)

    @staticmethod
    def port_key(node_id: str, port_name: str, kind: str) -> DeclarationKey:
        # Namespace includes the instance and direction, not a flattened
        # node.port wire label (names can themselves contain punctuation).
        return DeclarationKey(f"mechanism.{kind}:{node_id}", port_name)

    def node(self, node_id: str) -> MechanismSpec | None:
        # Source override/binding ingress has historically treated unknown
        # non-string references as misses rather than metadata declarations.
        if not isinstance(node_id, str):
            return None
        row = self.declarations.find(self.node_key(node_id))
        return None if row is None else self.payloads[row.payload_index]

    def port(self, node_id: str, port_name: str, kind: str) -> PortSpec | None:
        report = bind_references(self.declarations, (
            ExplicitReference(self.node_key(node_id), kind,
                              self.port_key(node_id, port_name, kind), kind),
        ))
        if not report.valid:
            return None
        return self.payloads[report.bindings.references[0].target.payload_index]

    def boundary_has_coverage(
        self, bindings: Mapping[str, str], public: Sequence[PortSpec], kind: str,
    ) -> bool:
        consumer = DeclarationKey("mechanism.composite", kind)
        declarations = FrozenDeclarations((
            *self.declarations.records, Declaration(consumer, "public_boundary", "composite"),
        ))
        refs = []
        for slot, label in bindings.items():
            if not isinstance(slot, str):
                return False
            if isinstance(label, str) and label.count(".") == 1:
                node_id, port_name = label.split(".", 1)
                target = self.port_key(node_id, port_name, kind)
            else:
                # Retain the owner phase order: coverage is checked before
                # malformed or missing target diagnostics at the binding path.
                target = DeclarationKey("mechanism.malformed_binding", slot)
            refs.append(ExplicitReference(consumer, slot, target, kind))
        report = bind_references(declarations, refs, [
            RequiredSlots(consumer, tuple(dict.fromkeys(port.name for port in public)))
        ])
        return not any(issue.diagnostic.code in {
            "kernel.binding.missing_slot", "kernel.binding.extra_slot",
            "kernel.binding.duplicate_slot",
        } for issue in report.issues)

    def composite_port(self, ref: str, kind: str) -> PortSpec:
        """Translate owner wire syntax and binding failure to existing errors."""
        if not isinstance(ref, str) or ref.count(".") != 1:
            raise MechanismGraphError(f"composite {kind} binding must be a node.port reference")
        node_id, port_name = ref.split(".", 1)
        if self.node(node_id) is None:
            raise MechanismGraphError(f"composite {kind} binding references unknown node: {ref}")
        port = self.port(node_id, port_name, kind)
        if port is None:
            raise MechanismGraphError(f"composite {kind} binding references unknown port: {ref}")
        return port


def _binding_graph_facts(
    binding_id: str, graph_id: str, graph_identity_digest: str,
) -> tuple[DeclarationKey, ContentPin]:
    """Map the existing graph identity claim into common reference facts.

    The authored graph's v1 schema identifies its existing code-point finite
    JSON/SHA-256 content identity; neither its pin nor its unversioned logical
    key establishes native admission or resolves an implementation.
    """
    if not isinstance(binding_id, str) or not binding_id.strip():
        raise MechanismGraphError("mechanism.binding_id_required")
    if not isinstance(graph_id, str) or not graph_id.strip():
        raise MechanismGraphError("mechanism.binding_graph_id_required")
    if not isinstance(graph_identity_digest, str) or len(graph_identity_digest) != 64 or any(
        character not in "0123456789abcdef" for character in graph_identity_digest
    ):
        raise MechanismGraphError("mechanism.binding_graph_digest_invalid")
    return DeclarationKey("mechanism.graph", graph_id), ContentPin(SCHEMA_VERSION, graph_identity_digest)


@dataclass(frozen=True)
class MechanismBindingReference:
    """Immutable authoring reference to a mechanism graph and parameter set.

    The graph implementation/structure can be shared by many entities. Each
    binding owns its own canonical parameter overrides and identity. Serialized
    references and diagnostic-free graphs are untrusted authoring data; hashes
    establish self-consistency, not owner qualification. Before native admission,
    the owner must resolve the actual graph, implementation versions, dependency
    closure and effective parameters using the existing compiler/resolver.
    P2 does not grant native mechanism execution admission.
    """

    binding_id: str
    graph_id: str
    graph_identity_digest: str
    parameter_overrides_json: str
    parameter_overrides_sha256: str
    identity_digest: str

    def __post_init__(self) -> None:
        graph_key, graph_pin = _binding_graph_facts(self.binding_id, self.graph_id, self.graph_identity_digest)
        try:
            parameters = json.loads(self.parameter_overrides_json)
        except (TypeError, json.JSONDecodeError) as error:
            raise MechanismGraphError("mechanism.binding_parameter_json_invalid") from error
        if not isinstance(parameters, dict):
            raise MechanismGraphError("mechanism.binding_parameter_object_required")
        canonical_parameters = encode_codepoint_finite_json_bytes(parameters).decode("utf-8")
        if canonical_parameters != self.parameter_overrides_json:
            raise MechanismGraphError("mechanism.binding_parameter_json_noncanonical")
        if not matches_raw_bytes(canonical_parameters.encode("utf-8"), sha256=self.parameter_overrides_sha256):
            raise MechanismGraphError("mechanism.binding_parameter_digest_mismatch")
        identity_payload = {
            "binding_id": self.binding_id,
            "graph_id": graph_key.local_id,
            "graph_identity_digest": graph_pin.digest,
            "parameter_overrides_sha256": self.parameter_overrides_sha256,
        }
        if self.identity_digest != _digest(identity_payload):
            raise MechanismGraphError("mechanism.binding_identity_mismatch")

    @classmethod
    def from_graph(
        cls,
        binding_id: str,
        graph: CompiledMechanismGraph,
        parameter_overrides: Mapping[str, Mapping[str, Any]] | None = None,
    ) -> "MechanismBindingReference":
        if not isinstance(graph, CompiledMechanismGraph) or not graph.valid:
            raise MechanismGraphError("mechanism.binding_graph_not_qualified")
        overrides = parameter_overrides or {}
        if not isinstance(overrides, Mapping):
            raise MechanismGraphError("mechanism.binding_parameter_object_required")
        index = _MechanismIndex(graph.nodes)
        normalized: dict[str, dict[str, Any]] = {}
        for node_id, values in sorted(overrides.items()):
            spec = index.node(node_id)
            if spec is None:
                raise MechanismGraphError(f"mechanism.binding_node_unknown:{node_id}")
            if not isinstance(values, Mapping):
                raise MechanismGraphError(f"mechanism.binding_node_parameters_invalid:{node_id}")
            defaults = thaw_json_value(spec.parameters)
            node_values: dict[str, Any] = {}
            for name, value in sorted(values.items()):
                if name not in defaults:
                    raise MechanismGraphError(f"mechanism.binding_parameter_unknown:{node_id}.{name}")
                default_kind = _parameter_kind(defaults[name])
                override_kind = _parameter_kind(value)
                compatible = default_kind == override_kind or (
                    default_kind == "number" and override_kind == "integer"
                )
                if not compatible or override_kind == "unsupported":
                    raise MechanismGraphError(f"mechanism.binding_parameter_type_mismatch:{node_id}.{name}")
                node_values[name] = thaw_json_value(freeze_json_value(value))
            normalized[node_id] = node_values
        parameter_json = encode_codepoint_finite_json_bytes(normalized).decode("utf-8")
        parameter_digest = raw_sha256(parameter_json.encode("utf-8"))
        # The graph is already an explicit input, so adapt its logical and
        # content identities directly, not by creating a self-binding registry.
        identity_payload = {
            "binding_id": binding_id,
            "graph_id": graph.graph_id,
            "graph_identity_digest": graph.identity_digest,
            "parameter_overrides_sha256": parameter_digest,
        }
        try:
            graph_key, graph_pin = _binding_graph_facts(binding_id, graph.graph_id, graph.identity_digest)
        except MechanismGraphError:
            # Before the DTO's identity checks, this authoring boundary
            # historically encoded the raw claim. Preserve its diagnostic
            # precedence for non-JSON, nonfinite or non-UTF-8 values. Never
            # publish the result of encoding an invalid claim.
            _digest(identity_payload)
            raise
        identity_payload["graph_id"] = graph_key.local_id
        identity_payload["graph_identity_digest"] = graph_pin.digest
        return cls(
            binding_id=binding_id,
            graph_id=graph_key.local_id,
            graph_identity_digest=graph_pin.digest,
            parameter_overrides_json=parameter_json,
            parameter_overrides_sha256=parameter_digest,
            identity_digest=_digest(identity_payload),
        )

    def as_dict(self) -> dict[str, Any]:
        return {
            "binding_id": self.binding_id,
            "graph_id": self.graph_id,
            "graph_identity_digest": self.graph_identity_digest,
            "parameter_overrides_json": self.parameter_overrides_json,
            "parameter_overrides_sha256": self.parameter_overrides_sha256,
            "identity_digest": self.identity_digest,
        }


def compile_mechanism_graph(
    graph_id: str,
    nodes: Mapping[str, MechanismSpec],
    edges: Sequence[GraphEdge],
    *,
    external_inputs: frozenset[str] = frozenset(),
    known_schemas: frozenset[str] | None = None,
    schema_vocabulary: SchemaVocabulary | None = None,
    freshness_vocabulary: FreshnessVocabulary | None = None,
) -> CompiledMechanismGraph:
    """Validate a graph and return a non-published qualification artifact."""

    if not graph_id.strip():
        raise MechanismGraphError("graph_id is required")
    if not nodes:
        raise MechanismGraphError("at least one mechanism node is required")
    if known_schemas is not None and schema_vocabulary is not None:
        raise MechanismGraphError("known_schemas and schema_vocabulary are mutually exclusive")
    if freshness_vocabulary is not None and not isinstance(
        freshness_vocabulary, FreshnessVocabulary
    ):
        raise TypeError("freshness_vocabulary must be a FreshnessVocabulary")
    diagnostics: list[GraphDiagnostic] = []
    index = _MechanismIndex(tuple(nodes.items()))
    normalized_external_inputs = frozenset(external_inputs)
    effective_schemas = (
        schema_vocabulary.schema_names if schema_vocabulary is not None else known_schemas
    )
    if effective_schemas is not None:
        for node_id, spec in nodes.items():
            for side, ports in (("inputs", spec.inputs), ("outputs", spec.outputs)):
                for port in ports:
                    if port.schema not in effective_schemas:
                        diagnostics.append(
                            GraphDiagnostic(
                                "mechanism.schema_unknown",
                                f"nodes.{node_id}.{side}.{port.name}",
                                f"schema is not present in the owner vocabulary: {port.schema}",
                            )
                        )
    if freshness_vocabulary is not None:
        for node_id, spec in nodes.items():
            for side, ports in (("inputs", spec.inputs), ("outputs", spec.outputs)):
                for port in ports:
                    if (
                        port.freshness is not None
                        and port.freshness not in freshness_vocabulary.freshness_names
                    ):
                        diagnostics.append(
                            GraphDiagnostic(
                                "mechanism.freshness_unknown",
                                f"nodes.{node_id}.{side}.{port.name}",
                                "freshness is not present in the owner vocabulary: "
                                + port.freshness,
                            )
                        )
    for external_ref in sorted(normalized_external_inputs):
        if not isinstance(external_ref, str) or external_ref.count(".") != 1:
            diagnostics.append(
                GraphDiagnostic(
                    "mechanism.external_input_unknown", "external_inputs", str(external_ref)
                )
            )
            continue
        node_id, port_name = external_ref.split(".", 1)
        if index.port(node_id, port_name, "input") is None:
            diagnostics.append(
                GraphDiagnostic("mechanism.external_input_unknown", "external_inputs", external_ref)
            )
    producer_refs: list[ExplicitReference] = []
    produced: set[tuple[str, str]] = set()
    instantaneous_edges: list[DependencyEdge] = []
    for edge_index, edge in enumerate(edges):
        path = f"edges[{edge_index}]"
        source = index.node(edge.source_node)
        target = index.node(edge.target_node)
        if source is None:
            diagnostics.append(
                GraphDiagnostic("mechanism.node_unknown", f"{path}.source_node", edge.source_node)
            )
            continue
        if target is None:
            diagnostics.append(
                GraphDiagnostic("mechanism.node_unknown", f"{path}.target_node", edge.target_node)
            )
            continue
        source_port = index.port(edge.source_node, edge.source_port, "output")
        target_port = index.port(edge.target_node, edge.target_port, "input")
        if source_port is None:
            diagnostics.append(
                GraphDiagnostic("mechanism.output_unknown", f"{path}.source_port", edge.source_port)
            )
        if target_port is None:
            diagnostics.append(
                GraphDiagnostic("mechanism.input_unknown", f"{path}.target_port", edge.target_port)
            )
        if source_port is None or target_port is None:
            continue
        if source_port.schema != target_port.schema:
            diagnostics.append(
                GraphDiagnostic(
                    "mechanism.schema_incompatible",
                    path,
                    f"{source_port.schema} -> {target_port.schema}",
                )
            )
        if source_port.unit != target_port.unit:
            diagnostics.append(
                GraphDiagnostic(
                    "mechanism.unit_incompatible",
                    path,
                    f"{source_port.unit!r} -> {target_port.unit!r}",
                )
            )
        if source_port.frame != target_port.frame:
            diagnostics.append(
                GraphDiagnostic(
                    "mechanism.frame_incompatible",
                    path,
                    f"{source_port.frame!r} -> {target_port.frame!r}",
                )
            )
        if source_port.freshness != target_port.freshness and (
            source_port.freshness is not None or target_port.freshness is not None
        ):
            diagnostics.append(
                GraphDiagnostic(
                    "mechanism.freshness_incompatible",
                    path,
                    f"{source_port.freshness!r} -> {target_port.freshness!r}",
                )
            )
        if source_port.visibility == "truth" and target_port.visibility == "agent_observation":
            diagnostics.append(
                GraphDiagnostic(
                    "mechanism.truth_boundary_violation",
                    path,
                    "truth output cannot directly feed agent observation",
                )
            )
        elif source_port.visibility != target_port.visibility:
            diagnostics.append(
                GraphDiagnostic(
                    "mechanism.visibility_incompatible",
                    path,
                    "information-layer conversion requires an explicit adapter",
                )
            )
        if source.clock != target.clock:
            diagnostics.append(
                GraphDiagnostic(
                    "mechanism.clock_incompatible",
                    path,
                    f"{source.clock} -> {target.clock}: explicit temporal adapter required",
                )
            )
        producer_refs.append(ExplicitReference(
            index.node_key(edge.target_node), edge.target_port,
            index.port_key(edge.source_node, edge.source_port, "output"), "output",
        ))
        produced.add((edge.target_node, edge.target_port))
        if edge.delayed:
            if edge.delay_windows <= 0:
                diagnostics.append(
                    GraphDiagnostic(
                        "mechanism.delayed_edge_window_missing",
                        f"{path}.delay_windows",
                        "delayed feedback must declare a positive delay window",
                    )
                )
            if edge.state_owner is None:
                diagnostics.append(
                    GraphDiagnostic(
                        "mechanism.delayed_edge_state_owner_missing",
                        f"{path}.state_owner",
                        "delayed feedback must name its state owner",
                    )
                )
            elif edge.state_owner != edge.source_node:
                diagnostics.append(
                    GraphDiagnostic(
                        "mechanism.delayed_edge_state_owner_mismatch",
                        f"{path}.state_owner",
                        "the delayed edge state owner must be its source node",
                    )
                )
            elif not source.stateful:
                diagnostics.append(
                    GraphDiagnostic(
                        "mechanism.delayed_edge_state_owner_not_stateful",
                        f"{path}.state_owner",
                        "the delayed edge source must declare stateful=True",
                    )
                )
            elif source.delay_windows < edge.delay_windows:
                diagnostics.append(
                    GraphDiagnostic(
                        "mechanism.delayed_edge_window_exceeds_owner",
                        f"{path}.delay_windows",
                        "delay window exceeds the source state owner's declared window",
                    )
                )
        if not edge.delayed:
            instantaneous_edges.append(DependencyEdge(edge.source_node, edge.target_node))

    # Each input is an explicit slot. A graph external-input declaration is
    # an owner-supplied producer claim, separate from graph output edges. Extra
    # optional ports need not be produced; the owner selects required slots and
    # the binder diagnoses duplicate or missing coverage.
    required_slots: list[RequiredSlots] = []
    for node_id, spec in nodes.items():
        key = index.node_key(node_id)
        slots: list[str] = []
        for port in spec.inputs:
            external = f"{node_id}.{port.name}" in external_inputs
            if external:
                producer_refs.append(ExplicitReference(
                    key, port.name, index.port_key(node_id, port.name, "input"), "input"
                ))
            if port.required or external or (node_id, port.name) in produced:
                slots.append(port.name)
        required_slots.append(RequiredSlots(key, tuple(slots)))
    coverage = bind_references(index.declarations, producer_refs, required_slots)
    # Mechanism's published phase order is node/port order, not edge order.
    coverage_codes = {
        (issue.consumer, issue.slot, issue.diagnostic.code) for issue in coverage.issues
    }
    for node_id, spec in nodes.items():
        key = index.node_key(node_id)
        for port in spec.inputs:
            if (key, port.name, "kernel.binding.missing_slot") in coverage_codes:
                diagnostics.append(
                    GraphDiagnostic(
                        "mechanism.required_input_missing",
                        f"nodes.{node_id}.inputs.{port.name}",
                        "no producer or declared external input",
                    )
                )
            if (key, port.name, "kernel.binding.duplicate_slot") in coverage_codes:
                diagnostics.append(
                    GraphDiagnostic(
                        "mechanism.input_multiple_producers",
                        f"nodes.{node_id}.inputs.{port.name}",
                        "an explicit fusion mechanism is required",
                    )
                )

    # Delayed edges are intentionally excluded from the shared witness walk.
    for witness in cycle_witnesses(nodes, instantaneous_edges):
        diagnostics.append(GraphDiagnostic(
            "mechanism.instantaneous_cycle", "graph", " -> ".join(witness)
        ))

    payload = _identity_payload(
        graph_id,
        nodes,
        edges,
        external_inputs=normalized_external_inputs,
        schema_vocabulary=schema_vocabulary,
        freshness_vocabulary=freshness_vocabulary,
    )
    return CompiledMechanismGraph(
        graph_id=graph_id,
        nodes=tuple(sorted(nodes.items())),
        edges=tuple(edges),
        diagnostics=tuple(diagnostics),
        identity_digest=_digest(payload),
        external_inputs=normalized_external_inputs,
        schema_vocabulary_ref=(schema_vocabulary.vocabulary_id if schema_vocabulary else None),
        schema_vocabulary_version=(schema_vocabulary.version if schema_vocabulary else None),
        schema_vocabulary_digest=(schema_vocabulary.identity_digest if schema_vocabulary else None),
        freshness_vocabulary_ref=(
            freshness_vocabulary.vocabulary_id if freshness_vocabulary else None
        ),
        freshness_vocabulary_version=(
            freshness_vocabulary.version if freshness_vocabulary else None
        ),
        freshness_vocabulary_digest=(
            freshness_vocabulary.identity_digest if freshness_vocabulary else None
        ),
    )


def compose_graph_as_mechanism(
    graph: CompiledMechanismGraph,
    *,
    mechanism_id: str,
    version: str,
    inputs: tuple[PortSpec, ...],
    outputs: tuple[PortSpec, ...],
    input_bindings: Mapping[str, str] | None = None,
    output_bindings: Mapping[str, str] | None = None,
) -> MechanismSpec:
    """Export a valid graph as a reusable, non-executing composite node."""

    if not graph.valid:
        raise MechanismGraphError("cannot compose an invalid mechanism graph")
    if not mechanism_id.strip() or not version.strip():
        raise MechanismGraphError("composite mechanism identity is required")
    clocks = {spec.clock for _, spec in graph.nodes}
    if len(clocks) != 1:
        raise MechanismGraphError("composite clock policy requires an explicit temporal boundary")
    backends = {spec.backend_ref for _, spec in graph.nodes}
    if len(backends) != 1:
        raise MechanismGraphError("composite backend policy requires an explicit native boundary")
    input_bindings = dict(input_bindings or {})
    output_bindings = dict(output_bindings or {})
    index = _MechanismIndex(graph.nodes)
    if not index.boundary_has_coverage(input_bindings, inputs, "input"):
        raise MechanismGraphError("composite input bindings must cover every declared public input")
    if not index.boundary_has_coverage(output_bindings, outputs, "output"):
        raise MechanismGraphError(
            "composite output bindings must cover every declared public output"
        )

    def compatible(public: PortSpec, internal: PortSpec) -> bool:
        return (
            public.schema == internal.schema
            and public.unit == internal.unit
            and public.frame == internal.frame
            and public.visibility == internal.visibility
            and public.freshness == internal.freshness
        )

    for public in inputs:
        internal_ref = input_bindings[public.name]
        if internal_ref not in graph.external_inputs:
            raise MechanismGraphError(
                f"composite input {public.name!r} is not bound to a declared graph external input: {internal_ref}"
            )
        internal = index.composite_port(internal_ref, "input")
        if not compatible(public, internal):
            raise MechanismGraphError(
                f"composite input type mismatch: {public.name} -> {internal_ref}"
            )
    if set(input_bindings.values()) != set(graph.external_inputs):
        raise MechanismGraphError(
            "composite external input closure must cover every graph external input"
        )
    for public in outputs:
        internal_ref = output_bindings[public.name]
        internal = index.composite_port(internal_ref, "output")
        if not compatible(public, internal):
            raise MechanismGraphError(
                f"composite output type mismatch: {public.name} -> {internal_ref}"
            )
    composite_identity = _digest(
        {
            "graph": graph.identity_digest,
            "mechanism_id": mechanism_id,
            "version": version,
            "inputs": [_port_dict(port) for port in inputs],
            "outputs": [_port_dict(port) for port in outputs],
            "input_bindings": sorted(input_bindings.items()),
            "output_bindings": sorted(output_bindings.items()),
        }
    )
    return MechanismSpec(
        mechanism_id=mechanism_id,
        version=version,
        inputs=inputs,
        outputs=outputs,
        stateful=any(spec.stateful for _, spec in graph.nodes),
        clock=next(iter(clocks)),
        delay_windows=max(
            [
                *(spec.delay_windows for _, spec in graph.nodes),
                *(edge.delay_windows for edge in graph.edges),
            ],
            default=0,
        ),
        implementation_ref=f"composite:{composite_identity}",
        required_capabilities=tuple(
            sorted({cap for _, spec in graph.nodes for cap in spec.required_capabilities})
        ),
        backend_ref=next(iter(backends)),
        clock_policy={
            "derived_from_graph": graph.identity_digest,
            "delay_windows": max(
                [
                    *(spec.delay_windows for _, spec in graph.nodes),
                    *(edge.delay_windows for edge in graph.edges),
                ],
                default=0,
            ),
        },
    )


_STAGE_MANIFEST_PROJECTION_FIELDS = (
    "node_id",
    "semantic_stage",
    "owner_module",
    "input_packets",
    "output_packets",
    "read_state_shards",
    "write_state_shards",
    "read_snapshot_policy",
    "write_commit_policy",
    "clock_domain",
    "latency_policy",
    "sync_policy",
    "allowed_same_window_edges",
    "required_barriers",
    "event_families_emitted",
    "diagnostic_trace_obligations",
    "facade_visibility",
    "adapter_projection_allowed",
    # Legacy evidence fixtures may carry an explicit realized system name.
    # The native StageNodeManifest itself does not, so this stays optional.
    "native_system",
)


def _manifest_field(manifest: Any, field_name: str, default: Any = None) -> Any:
    if isinstance(manifest, Mapping):
        return manifest.get(field_name, default)
    return getattr(manifest, field_name, default)


def _manifest_contract_payload(manifest: Any) -> Mapping[str, Any]:
    values: dict[str, Any] = {}
    for field_name in _STAGE_MANIFEST_PROJECTION_FIELDS:
        value = _manifest_field(manifest, field_name)
        if value is not None:
            values[field_name] = thaw_json_value(freeze_json_value(value))
    return freeze_json_mapping(values)


def _authored_node_payload(spec: MechanismSpec) -> Mapping[str, Any]:
    return freeze_json_mapping(
        {
            "mechanism_id": spec.mechanism_id,
            "version": spec.version,
            "inputs": [_port_dict(port) for port in spec.inputs],
            "outputs": [_port_dict(port) for port in spec.outputs],
            "stateful": spec.stateful,
            "clock": spec.clock,
            "delay_windows": spec.delay_windows,
            "implementation_ref": spec.implementation_ref,
            "required_capabilities": list(spec.required_capabilities),
            "backend_ref": spec.backend_ref,
            "clock_policy": thaw_json_value(spec.clock_policy),
        }
    )


def project_stage_manifest_qualification(
    graph: CompiledMechanismGraph,
    *,
    node_stage_bindings: Mapping[str, str],
    stage_manifests: Mapping[str, Any],
    pipeline_order: Sequence[str] = (),
    expected_manifest_registry_digest: str | None = None,
) -> StageManifestQualificationProjection:
    """Project an authored graph onto owner StageNodeManifest snapshots.

    This is a deterministic, non-executing qualification artifact.  It fails
    closed on any validation diagnostic and never lowers authored nodes into a
    native scheduler or provider request. A caller reusing prior qualification
    evidence can pin its manifest_registry_digest to reject a stale snapshot.
    This digest covers the selected binding snapshots, not the Runtime catalog lock or
    a native canonicalization/version authority.
    """

    # Validate and hash the same detached owner values, even for mutable native
    # binding objects. Do not infer manifests from authored mechanism ports.
    stage_manifests = {
        stage_id: _manifest_contract_payload(stage_manifests[stage_id])
        for stage_id in set(node_stage_bindings.values())
        if stage_id in stage_manifests and stage_manifests[stage_id] is not None
    }
    diagnostics, bound_manifests = _analyze_stage_manifest_bindings(
        graph,
        node_stage_bindings=node_stage_bindings,
        stage_manifests=stage_manifests,
        pipeline_order=pipeline_order,
        require_native_contract=True,
    )
    if diagnostics:
        summary = "; ".join(f"{item.code} at {item.path}: {item.message}" for item in diagnostics)
        raise MechanismGraphError(f"native stage qualification rejected: {summary}")

    node_contracts: list[NativeStageContractProjection] = []
    for (node_id, spec), manifest in zip(graph.nodes, bound_manifests, strict=True):
        node_contracts.append(
            NativeStageContractProjection(
                node_id=node_id,
                authored_node=_authored_node_payload(spec),
                owner_contract=manifest,
            )
        )

    node_contracts_tuple = tuple(node_contracts)
    registry_payload = {
        "manifests": [
            {
                "stage_node_id": contract.stage_node_id,
                "owner_contract": thaw_json_value(contract.owner_contract),
            }
            for contract in node_contracts_tuple
        ]
    }
    manifest_registry_digest = _digest(registry_payload)
    if (
        expected_manifest_registry_digest is not None
        and manifest_registry_digest != expected_manifest_registry_digest
    ):
        raise MechanismGraphError(
            "native stage qualification rejected: mechanism.native_stage_manifest_stale: "
            "owner snapshot differs from expected manifest_registry_digest"
        )
    identity_payload = {
        "graph_identity_digest": graph.identity_digest,
        "manifest_registry_digest": manifest_registry_digest,
        "node_contracts": [contract.as_dict() for contract in node_contracts_tuple],
        "edge_bindings": [edge.__dict__ for edge in graph.edges],
        "qualification_only": True,
        "executable": False,
    }
    return StageManifestQualificationProjection(
        graph_identity_digest=graph.identity_digest,
        manifest_registry_digest=manifest_registry_digest,
        node_contracts=node_contracts_tuple,
        edge_bindings=tuple(graph.edges),
        identity_digest=_digest(identity_payload),
    )


def validate_realized_order(
    graph: CompiledMechanismGraph,
    *,
    node_systems: Mapping[str, str],
    pipeline_order: Sequence[str],
) -> tuple[GraphDiagnostic, ...]:
    """Check an explicit owner adapter against an exported Flecs projection.

    This does not realize a graph or enforce StageNodeManifest clock domains.
    It is evidence about same-window order in the supplied exact snapshot.
    """
    if not graph.valid:
        raise MechanismGraphError("cannot qualify an invalid mechanism graph")
    diagnostics: list[GraphDiagnostic] = []
    positions = {system: index for index, system in enumerate(pipeline_order)}
    for index, edge in enumerate(graph.edges):
        if edge.delayed:
            continue
        source = node_systems.get(edge.source_node)
        target = node_systems.get(edge.target_node)
        if source not in positions or target not in positions:
            diagnostics.append(
                GraphDiagnostic(
                    "mechanism.realized_order_unresolved",
                    f"edges[{index}]",
                    "owned native system mapping is missing from the realized projection",
                )
            )
        elif positions[source] >= positions[target]:
            diagnostics.append(
                GraphDiagnostic(
                    "mechanism.realized_order_mismatch",
                    f"edges[{index}]",
                    f"claimed {source} before {target} is not realized",
                )
            )
    return tuple(diagnostics)


def validate_stage_manifest_bindings(
    graph: CompiledMechanismGraph,
    *,
    node_stage_bindings: Mapping[str, str],
    stage_manifests: Mapping[str, Any],
    pipeline_order: Sequence[str] = (),
    require_native_contract: bool = False,
) -> tuple[GraphDiagnostic, ...]:
    """Qualify a graph against an owner-provided native stage snapshot.

    The snapshot is consumed as evidence. This adapter does not construct a
    provider, install a scheduler node or infer a native manifest from Python.
    """
    diagnostics, _ = _analyze_stage_manifest_bindings(
        graph, node_stage_bindings=node_stage_bindings, stage_manifests=stage_manifests,
        pipeline_order=pipeline_order, require_native_contract=require_native_contract,
    )
    return diagnostics


def _analyze_stage_manifest_bindings(
    graph: CompiledMechanismGraph,
    *,
    node_stage_bindings: Mapping[str, str],
    stage_manifests: Mapping[str, Any],
    pipeline_order: Sequence[str],
    require_native_contract: bool,
) -> tuple[tuple[GraphDiagnostic, ...], tuple[Any, ...]]:
    """One admission and selected-payload result for both owner entry points."""

    if not graph.valid:
        raise MechanismGraphError("cannot qualify an invalid mechanism graph")
    index = DeclarationIndex()
    manifests: list[Any] = []
    required_slots: list[RequiredSlots] = []
    bound_manifests: list[Any] = []
    for node_id, spec in graph.nodes:
        key = DeclarationKey("mechanism.stage_consumer", node_id)
        index.register(Declaration(key, "node", spec.mechanism_id))
        required_slots.append(RequiredSlots(key, ("native_stage",)))
    # Only the selected snapshots enter the qualification join. Irrelevant
    # owner manifests need not conform to this graph's binding contract.
    refs = []
    for node_id, stage_id in node_stage_bindings.items():
        if not isinstance(node_id, str):
            raise MechanismGraphError("native stage bindings must cover every graph node exactly")
        target_key = DeclarationKey("mechanism.native_stage", stage_id)
        manifest = stage_manifests.get(stage_id)
        if manifest is not None and index.find(target_key) is None:
            index.register(Declaration(target_key, "native_stage", stage_id, len(manifests)))
            manifests.append(manifest)
        refs.append(ExplicitReference(
            DeclarationKey("mechanism.stage_consumer", node_id),
            "native_stage", target_key, "native_stage",
        ))
    declarations = index.snapshot()
    report = bind_references(declarations, refs, required_slots)
    if any(issue.diagnostic.code in {
        "kernel.binding.unknown_consumer", "kernel.binding.missing_slot",
        "kernel.binding.extra_slot", "kernel.binding.duplicate_slot",
    } for issue in report.issues):
        raise MechanismGraphError("native stage bindings must cover every graph node exactly")
    if len(set(node_stage_bindings.values())) != len(node_stage_bindings):
        raise MechanismGraphError("native stage bindings must be one-to-one")

    diagnostics: list[GraphDiagnostic] = []
    node_systems: dict[str, str] = {}
    write_shard_owners: dict[str, str] = {}
    required_native_fields = (
        "input_packets",
        "output_packets",
        "read_state_shards",
        "write_state_shards",
        "read_snapshot_policy",
        "write_commit_policy",
        "clock_domain",
        "latency_policy",
        "sync_policy",
        "required_barriers",
        "diagnostic_trace_obligations",
        "facade_visibility",
    )
    required_nonempty_sequences = frozenset(
        {
            "input_packets",
            "output_packets",
            "read_state_shards",
            "required_barriers",
            "diagnostic_trace_obligations",
        }
    )
    sequence_fields = frozenset(
        {
            "semantic_stage",
            "input_packets",
            "output_packets",
            "read_state_shards",
            "write_state_shards",
            "allowed_same_window_edges",
            "required_barriers",
            "event_families_emitted",
            "diagnostic_trace_obligations",
        }
    )
    string_fields = frozenset(
        {
            "node_id",
            "owner_module",
            "read_snapshot_policy",
            "write_commit_policy",
            "clock_domain",
            "latency_policy",
            "sync_policy",
            "facade_visibility",
        }
    )
    for node_id, spec in graph.nodes:
        stage_id = node_stage_bindings[node_id]
        if report.valid:
            bound = report.bindings.find(DeclarationKey("mechanism.stage_consumer", node_id), "native_stage")
            assert bound is not None  # Valid exact required slots guarantee this binding.
            selected = bound.target
        else:
            # Only collect independent semantic diagnostics from declarations
            # on an invalid join; never publish a partial binding result.
            selected = declarations.find(DeclarationKey("mechanism.native_stage", stage_id))
        manifest = None if selected is None else manifests[selected.payload_index]
        path = f"nodes.{node_id}"
        if manifest is None:
            diagnostics.append(
                GraphDiagnostic("mechanism.native_stage_manifest_missing", path, stage_id)
            )
            continue
        if report.valid:
            bound_manifests.append(manifest)
        if _manifest_field(manifest, "node_id") != stage_id:
            diagnostics.append(
                GraphDiagnostic("mechanism.native_stage_manifest_identity_mismatch", path, stage_id)
            )
        if not _manifest_field(manifest, "semantic_stage") or not _manifest_field(
            manifest, "owner_module"
        ):
            diagnostics.append(
                GraphDiagnostic("mechanism.native_stage_manifest_incomplete", path, stage_id)
            )
        if require_native_contract:
            field_values = {
                field_name: _manifest_field(manifest, field_name)
                for field_name in required_native_fields
            }
            field_facts = inspect_field_keys(
                (name for name, value in field_values.items() if value is not None),
                required_native_fields,
            )
            missing = []
            for field_name in required_native_fields:
                value = field_values[field_name]
                if field_name in field_facts.missing:
                    missing.append(field_name)
                    continue
                if field_name in string_fields and (
                    not isinstance(value, str) or not value.strip()
                ):
                    diagnostics.append(
                        GraphDiagnostic(
                            "mechanism.native_stage_contract_field_invalid",
                            f"{path}.{field_name}",
                            "owner field must be a non-empty string",
                        )
                    )
                    continue
                if field_name in sequence_fields:
                    if not isinstance(value, (list, tuple)) or any(
                        not isinstance(item, str) or not item.strip() for item in value
                    ):
                        diagnostics.append(
                            GraphDiagnostic(
                                "mechanism.native_stage_contract_field_invalid",
                                f"{path}.{field_name}",
                                "owner field must be a sequence of non-empty strings",
                            )
                        )
                        continue
                    if field_name in required_nonempty_sequences and not value:
                        missing.append(field_name)
            adapter_projection_allowed = _manifest_field(manifest, "adapter_projection_allowed")
            if adapter_projection_allowed is not None and type(adapter_projection_allowed) is not bool:
                diagnostics.append(
                    GraphDiagnostic(
                        "mechanism.native_stage_contract_field_invalid",
                        f"{path}.adapter_projection_allowed",
                        "owner field must be a bool",
                    )
                )
            if missing:
                diagnostics.append(
                    GraphDiagnostic(
                        "mechanism.native_stage_contract_incomplete",
                        path,
                        "missing owner fields: " + ", ".join(missing),
                    )
                )
            write_policy = _manifest_field(manifest, "write_commit_policy")
            latency_policy = _manifest_field(manifest, "latency_policy")
            required_barriers = _manifest_field(manifest, "required_barriers", ())
            if (
                isinstance(write_policy, str)
                and isinstance(latency_policy, str)
                and isinstance(required_barriers, (list, tuple))
                and (
                    write_policy == "stage_publish"
                    or "same_window" in latency_policy
                    or "stage_publish" in required_barriers
                )
                and not _manifest_field(manifest, "allowed_same_window_edges")
            ):
                diagnostics.append(
                    GraphDiagnostic(
                        "mechanism.native_stage_same_window_edges_missing",
                        path,
                        "same-window publish claims require allowed_same_window_edges",
                    )
                )
            if (
                write_policy == "stage_publish"
                and isinstance(required_barriers, (list, tuple))
                and "stage_publish" not in required_barriers
            ):
                diagnostics.append(
                    GraphDiagnostic(
                        "mechanism.native_stage_publish_barrier_missing",
                        path,
                        "stage_publish manifests must declare the stage_publish barrier",
                    )
                )
            if (
                _manifest_field(manifest, "facade_visibility") == "adapter_projection"
                and adapter_projection_allowed is not True
            ):
                diagnostics.append(
                    GraphDiagnostic(
                        "mechanism.native_stage_projection_not_allowed",
                        path,
                        "adapter_projection visibility requires adapter_projection_allowed",
                    )
                )
            output_packets = _manifest_field(manifest, "output_packets", ())
            if (
                isinstance(output_packets, (list, tuple))
                and any(
                    isinstance(packet, str)
                    and (packet.endswith("Event") or packet.endswith("Report"))
                    for packet in output_packets
                )
                and not _manifest_field(manifest, "event_families_emitted")
            ):
                diagnostics.append(
                    GraphDiagnostic(
                        "mechanism.native_stage_event_families_missing",
                        path,
                        "event-emitting manifests must declare event_families_emitted",
                    )
                )
        if _manifest_field(manifest, "facade_visibility") in {
            "adapter_projection",
            "diagnostics_only",
        }:
            diagnostics.append(
                GraphDiagnostic("mechanism.native_stage_not_scheduler_truth", path, stage_id)
            )
        native_system = _manifest_field(manifest, "native_system")
        if native_system is None:
            native_system = _manifest_field(manifest, "owner_module")
        if not isinstance(native_system, str) or not native_system.strip():
            diagnostics.append(
                GraphDiagnostic("mechanism.native_stage_system_missing", path, stage_id)
            )
        else:
            node_systems[node_id] = native_system
        write_shards = _manifest_field(manifest, "write_state_shards", ())
        if not isinstance(write_shards, (list, tuple)) or any(
            not isinstance(shard, str) or not shard.strip() for shard in write_shards
        ):
            diagnostics.append(
                GraphDiagnostic(
                    "mechanism.native_stage_write_shards_invalid",
                    path,
                    "write_state_shards must be a sequence of non-empty strings",
                )
            )
        else:
            for shard in write_shards:
                previous = write_shard_owners.get(shard)
                if previous is not None and previous != node_id:
                    diagnostics.append(
                        GraphDiagnostic(
                            "mechanism.native_stage_write_shard_conflict",
                            path,
                            f"state shard {shard!r} is written by both {previous} and {node_id}",
                        )
                    )
                else:
                    write_shard_owners[shard] = node_id
        if spec.implementation_ref.startswith("qualification."):
            diagnostics.append(
                GraphDiagnostic(
                    "mechanism.native_implementation_qualification_only",
                    path,
                    spec.implementation_ref,
                )
            )

    if pipeline_order and len(node_systems) == len(required_slots):
        diagnostics.extend(
            validate_realized_order(graph, node_systems=node_systems, pipeline_order=pipeline_order)
        )
    if not report.valid and not diagnostics:
        raise MechanismGraphError("native stage bindings did not produce a complete binding result")
    return tuple(diagnostics), tuple(bound_manifests) if report.valid and not diagnostics else ()


__all__ = [
    "CompiledMechanismGraph",
    "FreshnessVocabulary",
    "FreshnessVocabularyEntry",
    "GraphDiagnostic",
    "GraphEdge",
    "MechanismGraphError",
    "MechanismSchemaVocabularyRegistry",
    "MechanismSpec",
    "NativeStageContractProjection",
    "PortSpec",
    "SCHEMA_VERSION",
    "StageManifestQualificationProjection",
    "compile_mechanism_graph",
    "compose_graph_as_mechanism",
    "project_stage_manifest_qualification",
    "validate_realized_order",
    "validate_stage_manifest_bindings",
]
