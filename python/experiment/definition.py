"""Typed Experiment definitions: the Experiment-face vocabulary owner.

This module freezes the typed Experiment definition from
``docs/architecture/standards/simulation_system_architecture_design.md`` §1.5:

    Experiment = ScenarioRef x ConfigComposition x Seeds x EvaluationProtocol

Design rules implemented here:

1. Experiment definitions are declarative data, not imperative code: every
   type is a frozen dataclass whose payload is deep-frozen and validated at
   construction (fail fast on illegal combinations).
2. Extension is registration (G5): scenarios, config bases, evaluation
   protocols, and experiments attach through ``ExperimentRegistry``; nothing
   here special-cases a concrete matrix.
3. Zero bootstrap side effects: standard library only, no IO, and no
   ``ef_py``/gym/SB3 imports. Run configurations are *projections* of these
   definitions; rendering them to files is owned by the generator tool
   (``tools/maintenance/experiment_matrix/generate.py``).

Curriculum stage and comparability constraints are named by the §1.5
amendment but are not yet used by any registered matrix; per the program's
"registry content follows actual usage" rule they are deliberately not
fields yet.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Iterable, Mapping, cast

from echelon_forge_sdk.composition.declarations import (
    Declaration, DeclarationError, DeclarationIndex, DeclarationKey, FrozenDeclarations,
)
from echelon_forge_sdk.composition.references import ExplicitReference, RequiredSlots, bind_references, register_bound
from echelon_forge_sdk.composition.values import freeze_json_mapping
from python.experiment.composition import compose_config

_IDENTIFIER = re.compile(r"[a-z0-9][a-z0-9_]*\Z")


def _require_identifier(value: str, description: str) -> None:
    if not isinstance(value, str) or _IDENTIFIER.fullmatch(value) is None:
        raise ValueError(
            f"{description} must match [a-z0-9][a-z0-9_]*, got {value!r}"
        )


@dataclass(frozen=True)
class ScenarioRef:
    """Repository-relative reference to one scenario JSON document."""

    path: str

    def __post_init__(self) -> None:
        if not isinstance(self.path, str) or not self.path:
            raise ValueError(f"scenario path must be a non-empty string, got {self.path!r}")
        if "\\" in self.path:
            raise ValueError(f"scenario path must use posix separators: {self.path!r}")
        parts = self.path.split("/")
        if self.path.startswith("/") or ":" in parts[0]:
            raise ValueError(f"scenario path must be repository-relative: {self.path!r}")
        if ".." in parts or "" in parts:
            raise ValueError(f"scenario path must not contain empty or '..' segments: {self.path!r}")
        if not self.path.endswith(".json"):
            raise ValueError(f"scenario path must reference a .json document: {self.path!r}")


@dataclass(frozen=True)
class SeedSpec:
    """Normalized seed set: strictly increasing, unique, non-negative ints.

    Direct construction fails fast on unnormalized input; ``normalize`` is
    the sanctioned constructor for arbitrary iterables. An empty tuple means
    the experiment delegates seeding to the training bootstrap default.
    """

    values: tuple[int, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.values, tuple):
            raise TypeError(f"seed values must be a tuple, got {type(self.values).__name__}")
        for value in self.values:
            if isinstance(value, bool) or not isinstance(value, int):
                raise TypeError(f"seed values must be ints, got {value!r}")
            if value < 0:
                raise ValueError(f"seed values must be non-negative, got {value!r}")
        if list(self.values) != sorted(set(self.values)):
            raise ValueError(
                f"seed values must be strictly increasing and unique: {self.values!r}; "
                "use SeedSpec.normalize() for arbitrary iterables"
            )

    @classmethod
    def normalize(cls, values: Iterable[int]) -> "SeedSpec":
        collected: list[int] = []
        for value in values:
            if isinstance(value, bool) or not isinstance(value, int):
                raise TypeError(f"seed values must be ints, got {value!r}")
            collected.append(value)
        return cls(tuple(sorted(set(collected))))


@dataclass(frozen=True)
class EvaluationProtocol:
    """One registered evaluation protocol name plus its intent description."""

    name: str
    description: str = ""

    def __post_init__(self) -> None:
        _require_identifier(self.name, "evaluation protocol name")
        if not isinstance(self.description, str):
            raise TypeError("evaluation protocol description must be a string")


@dataclass(frozen=True)
class ConfigComposition:
    """base + delta configuration composition.

    ``base_id`` names a registered config base; ``delta`` is the per-run
    override mapping. The delta is validated as strict JSON and deep-frozen
    at construction; its key order is semantic (novel keys append in delta
    order during composition).
    """

    base_id: str
    delta: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        _require_identifier(self.base_id, "config base id")
        object.__setattr__(self, "delta", freeze_json_mapping(self.delta))


@dataclass(frozen=True)
class Experiment:
    """Typed Experiment definition aligned with the §1.5 Experiment face."""

    experiment_id: str
    scenario: ScenarioRef
    config: ConfigComposition
    seeds: SeedSpec
    evaluation_protocol: str

    def __post_init__(self) -> None:
        _require_identifier(self.experiment_id, "experiment id")
        if not isinstance(self.scenario, ScenarioRef):
            raise TypeError(f"scenario must be a ScenarioRef, got {type(self.scenario).__name__}")
        if not isinstance(self.config, ConfigComposition):
            raise TypeError(
                f"config must be a ConfigComposition, got {type(self.config).__name__}"
            )
        if not isinstance(self.seeds, SeedSpec):
            raise TypeError(f"seeds must be a SeedSpec, got {type(self.seeds).__name__}")
        _require_identifier(self.evaluation_protocol, "evaluation protocol reference")


@dataclass(frozen=True)
class ResolvedExperiment:
    """Detached Experiment owner projection, not a run or receipt.

    The common binder has resolved both exact input references against the
    current registry. Payloads remain here, not in common declarations.
    """

    experiment: Experiment
    config: Mapping[str, Any]
    protocol: EvaluationProtocol


def _key(kind: str, identifier: str) -> DeclarationKey:
    # Experiment namespaces are role-specific and unversioned: suffixes in
    # authored identifiers are literal text, not a version selector.
    return DeclarationKey(f"experiment.{kind}", identifier)


def _input_references(experiment: Experiment, consumer: DeclarationKey) -> tuple[ExplicitReference, ...]:
    return (
        ExplicitReference(consumer, "config_base", _key("config_base", experiment.config.base_id), "config_base"),
        ExplicitReference(consumer, "evaluation_protocol",
                          _key("evaluation_protocol", experiment.evaluation_protocol), "evaluation_protocol"),
    )


def _input_slots(consumer: DeclarationKey) -> tuple[RequiredSlots, ...]:
    return (RequiredSlots(consumer, ("config_base", "evaluation_protocol")),)


class ExperimentRegistry:
    """Registration socket for config bases, protocols, and experiments (G5).

    The common index owns structural metadata and binding, while the owner
    keeps detached frozen base snapshots and immutable typed payloads by
    ordinal. Registration binds immediately and fails before appending data.
    """

    def __init__(self) -> None:
        self._index = DeclarationIndex()
        self._payloads: list[Mapping[str, Any] | EvaluationProtocol | Experiment] = []

    def _declaration(self, kind: str, identifier: str) -> Declaration:
        return Declaration(_key(kind, identifier), kind, "experiment.registry", len(self._payloads))

    def _registered(self, kind: str, identifier: str, label: str) -> Declaration:
        record = self._index.find(_key(kind, identifier))
        if record is None:
            raise KeyError(f"unknown {label}: {identifier}")
        return record

    def _append(self, record: Declaration, payload: Mapping[str, Any] | EvaluationProtocol | Experiment) -> None:
        self._index.register(record)
        self._payloads.append(payload)

    def register_config_base(self, base_id: str, config: Mapping[str, Any]) -> None:
        _require_identifier(base_id, "config base id")
        record = self._declaration("config_base", base_id)
        # Preserve duplicate-before-payload-validation ordering.
        if self._index.find(record.key) is not None:
            raise ValueError(f"duplicate config base registration: {base_id}")
        self._append(record, freeze_json_mapping(config))

    def register_evaluation_protocol(self, protocol: EvaluationProtocol) -> None:
        if not isinstance(protocol, EvaluationProtocol):
            raise TypeError(
                f"expected an EvaluationProtocol, got {type(protocol).__name__}"
            )
        record = self._declaration("evaluation_protocol", protocol.name)
        if self._index.find(record.key) is not None:
            raise ValueError(f"duplicate evaluation protocol registration: {protocol.name}")
        self._append(record, protocol)

    def register_experiment(self, experiment: Experiment) -> None:
        if not isinstance(experiment, Experiment):
            raise TypeError(f"expected an Experiment, got {type(experiment).__name__}")
        record = self._declaration("definition", experiment.experiment_id)
        try:
            register_bound(self._index, record, _input_references(experiment, record.key), _input_slots(record.key))
        except DeclarationError as exc:
            # register_bound reports the first failure in authored order and
            # does not commit its record; the owner preserves its existing
            # duplicate-before-dangling diagnostic vocabulary.
            if exc.diagnostic.code == "kernel.declaration.duplicate":
                raise ValueError(f"duplicate experiment registration: {experiment.experiment_id}") from exc
            if exc.diagnostic.path == "$.references[0].target":
                raise ValueError(
                    f"experiment {experiment.experiment_id} references unregistered "
                    f"config base: {experiment.config.base_id}"
                ) from exc
            if exc.diagnostic.path == "$.references[1].target":
                raise ValueError(
                    f"experiment {experiment.experiment_id} references unregistered "
                    f"evaluation protocol: {experiment.evaluation_protocol}"
                ) from exc
            raise
        self._payloads.append(experiment)

    def config_base(self, base_id: str) -> Mapping[str, Any]:
        record = self._registered("config_base", base_id, "config base")
        return cast(Mapping[str, Any], self._payloads[record.payload_index])

    def evaluation_protocol(self, name: str) -> EvaluationProtocol:
        record = self._registered("evaluation_protocol", name, "evaluation protocol")
        return cast(EvaluationProtocol, self._payloads[record.payload_index])

    def experiment(self, experiment_id: str) -> Experiment:
        record = self._registered("definition", experiment_id, "experiment")
        return cast(Experiment, self._payloads[record.payload_index])

    @property
    def config_base_ids(self) -> tuple[str, ...]:
        return tuple(row.key.local_id for row in self._index.records if row.kind == "config_base")

    @property
    def evaluation_protocol_names(self) -> tuple[str, ...]:
        return tuple(row.key.local_id for row in self._index.records if row.kind == "evaluation_protocol")

    @property
    def experiments(self) -> tuple[Experiment, ...]:
        return tuple(
            cast(Experiment, self._payloads[row.payload_index])
            for row in self._index.records if row.kind == "definition"
        )


def resolve_experiment(experiment: Experiment, registry: ExperimentRegistry) -> ResolvedExperiment:
    """Resolve the authored config/protocol slots and compose a detached plan.

    A qualification candidate need not be registered. Binding uses a local
    metadata-only consumer in an immutable snapshot and never registers or
    changes the candidate in the owner's registry.
    """
    if not isinstance(experiment, Experiment):
        raise TypeError("experiment must be an Experiment")
    if not isinstance(registry, ExperimentRegistry):
        raise TypeError("registry must be an ExperimentRegistry")

    consumer = _key("input", experiment.experiment_id)
    declarations = FrozenDeclarations((
        *registry._index.records, Declaration(consumer, "input", "experiment.candidate", len(registry._payloads)),
    ))
    report = bind_references(declarations, _input_references(experiment, consumer), _input_slots(consumer))
    if report.bindings is None:
        issue = report.issues[0]
        if issue.slot == "config_base":
            raise KeyError(f"unknown config base: {experiment.config.base_id}")
        if issue.slot == "evaluation_protocol":
            raise KeyError(f"unknown evaluation protocol: {experiment.evaluation_protocol}")
        raise DeclarationError(issue.diagnostic)

    base_ref, protocol_ref = report.bindings.references
    base = cast(Mapping[str, Any], registry._payloads[base_ref.target.payload_index])
    protocol = cast(EvaluationProtocol, registry._payloads[protocol_ref.target.payload_index])
    return ResolvedExperiment(experiment, freeze_json_mapping(compose_config(base, experiment.config.delta)), protocol)
