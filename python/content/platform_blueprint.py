"""Qualification-only platform blueprint and assembly resolver.

The resolver lowers a versioned platform assembly into a deterministic plan
for the existing native factory.  It does not create ECS entities, replace
UnitDefinition, or admit a new production content path.
"""

from __future__ import annotations

import json
import math
from dataclasses import asdict, dataclass, field, fields
from typing import Any, Mapping, Sequence

from python.composition.byte_facts import raw_sha256
from python.composition.declarations import (
    Declaration, DeclarationKey, DeclarationUnionConflict, FrozenDeclarations, union_owned_declarations,
)
from python.composition.identity import encode_content_finite_json_bytes, require_unicode_scalar
from python.composition.paths import ExistingPathError, lookup_mapping_path, replace_mapping_path
from python.composition.references import ExplicitReference, bind_references
from python.composition.values import freeze_json_mapping, freeze_json_value, thaw_json_value
from python.mechanisms.ports import MechanismBindingReference, MechanismGraphError

SCHEMA_VERSION = "echelon_forge.platform_assembly.v1"
LEGACY_UNIT_PROJECTION_VERSION = "echelon_forge.legacy_unit_projection.v1"


class PlatformAssemblyError(ValueError):
    """Raised for malformed authoring documents."""


def _json_digest(value: Any) -> str:
    return raw_sha256(encode_content_finite_json_bytes(value))


def _optional_nonnegative_number(value: Any, label: str) -> float | None:
    if value is None:
        return None
    try:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError
        normalized = float(value)
        if not math.isfinite(normalized) or normalized < 0.0:
            raise ValueError
    except (ValueError, OverflowError) as exc:
        raise ValueError(f"{label} must be finite and non-negative") from exc
    return normalized if normalized else 0.0


def _physical_total(values: Sequence[float]) -> float:
    try:
        return math.fsum(values)
    except OverflowError:
        # Every declared budget is finite, so overflow must fail its bound.
        return math.inf


@dataclass(frozen=True)
class ModuleRecord:
    module_id: str
    kind: str
    capabilities: frozenset[str] = frozenset()
    version: str = "1"
    evidence_refs: tuple[str, ...] = ()
    content_digest: str = ""
    native_ref: str = ""
    mass_kg: float | None = None
    power_draw_kw: float | None = None
    mount_classes: frozenset[str] = frozenset()

    def __post_init__(self) -> None:
        if not self.module_id.strip() or not self.kind.strip() or not self.version.strip():
            raise ValueError("module_id, kind, and version are required")
        if not isinstance(self.evidence_refs, (tuple, list)) or not self.evidence_refs:
            raise ValueError("module evidence_refs must be a nonempty ordered sequence")
        refs = tuple(self.evidence_refs)
        for ref in refs:
            if not isinstance(ref, str) or not ref or ref.strip() != ref or "\0" in ref:
                raise ValueError("module evidence_refs must contain exact nonempty text")
            require_unicode_scalar(ref, "module.evidence_refs")
        object.__setattr__(self, "evidence_refs", refs)
        for label, value in (("mass_kg", self.mass_kg), ("power_draw_kw", self.power_draw_kw)):
            object.__setattr__(self, label, _optional_nonnegative_number(value, f"module {label}"))
        object.__setattr__(self, "mount_classes", frozenset(self.mount_classes))
        if any(not isinstance(mount, str) or not mount.strip() for mount in self.mount_classes):
            raise ValueError("module mount classes must be non-empty")


@dataclass(frozen=True)
class HardpointContract:
    """Qualification contract for one loadout station."""

    hardpoint_id: str
    mount_class: str
    capacity_kg: float | None = None
    allowed_kinds: frozenset[str] = frozenset()

    def __post_init__(self) -> None:
        if not self.hardpoint_id.strip() or not self.mount_class.strip():
            raise ValueError("hardpoint identity and mount_class are required")
        object.__setattr__(
            self,
            "capacity_kg",
            _optional_nonnegative_number(self.capacity_kg, "hardpoint capacity_kg"),
        )
        object.__setattr__(self, "allowed_kinds", frozenset(self.allowed_kinds))
        if any(not isinstance(kind, str) or not kind.strip() for kind in self.allowed_kinds):
            raise ValueError("hardpoint allowed_kinds must be non-empty strings")


@dataclass(frozen=True)
class LoadoutSelection:
    """One explicit module assignment to a declared hardpoint."""

    hardpoint_id: str
    module_ref: str
    quantity: int = 1

    def __post_init__(self) -> None:
        if not self.hardpoint_id.strip() or not self.module_ref.strip():
            raise ValueError("loadout hardpoint_id and module_ref are required")
        if (
            isinstance(self.quantity, bool)
            or not isinstance(self.quantity, int)
            or self.quantity <= 0
        ):
            raise ValueError("loadout quantity must be a positive integer")


@dataclass(frozen=True)
class PlatformBlueprint:
    blueprint_id: str
    version: str
    platform_family: str
    slots: tuple[tuple[str, str], ...]
    required_capabilities: frozenset[str] = frozenset()
    override_types: tuple[tuple[str, str], ...] = ()
    override_ranges: tuple[tuple[str, float, float], ...] = ()
    mass_limit_kg: float | None = None
    power_budget_kw: float | None = None
    slot_mount_requirements: tuple[tuple[str, str], ...] = ()
    hardpoints: tuple[HardpointContract, ...] = ()

    def __post_init__(self) -> None:
        if (
            not self.blueprint_id.strip()
            or not self.version.strip()
            or not self.platform_family.strip()
        ):
            raise ValueError("blueprint identity and platform_family are required")
        slot_names = [name for name, _ in self.slots]
        if len(slot_names) != len(set(slot_names)):
            raise ValueError("blueprint slots must be unique")
        if any(not name.strip() or not kind.strip() for name, kind in self.slots):
            raise ValueError("blueprint slot names and kinds are required")
        override_names = [name for name, _ in self.override_types]
        if len(override_names) != len(set(override_names)):
            raise ValueError("blueprint override fields must be unique")
        if any(
            kind not in {"float", "int", "string", "boolean"} for _, kind in self.override_types
        ):
            raise ValueError("unsupported blueprint override type")
        range_names = [name for name, _, _ in self.override_ranges]
        if len(range_names) != len(set(range_names)):
            raise ValueError("blueprint override ranges must be unique")
        for name, low, high in self.override_ranges:
            if (
                dict(self.override_types).get(name) not in {"float", "int"}
                or not math.isfinite(low)
                or not math.isfinite(high)
                or low > high
            ):
                raise ValueError(
                    "override range must name an allowlisted field with finite ordered bounds"
                )
        for label, value in (("mass_limit_kg", self.mass_limit_kg), ("power_budget_kw", self.power_budget_kw)):
            object.__setattr__(self, label, _optional_nonnegative_number(value, label))
        object.__setattr__(self, "slot_mount_requirements", tuple((slot, mount) for slot, mount in self.slot_mount_requirements))
        mount_slots = [slot for slot, _ in self.slot_mount_requirements]
        if len(mount_slots) != len(set(mount_slots)):
            raise ValueError("slot mount requirements must be unique")
        if any(slot not in dict(self.slots) or not isinstance(mount, str) or not mount.strip() for slot, mount in self.slot_mount_requirements):
            raise ValueError("slot mount requirements must reference known slots")
        hardpoints = tuple(self.hardpoints)
        if any(not isinstance(item, HardpointContract) for item in hardpoints):
            raise TypeError("hardpoints must contain HardpointContract values")
        if len({item.hardpoint_id for item in hardpoints}) != len(hardpoints):
            raise ValueError("blueprint hardpoints must be unique")
        object.__setattr__(self, "hardpoints", hardpoints)

    def expected_kind(self, slot: str) -> str | None:
        return dict(self.slots).get(slot)

    def override_type(self, name: str) -> str | None:
        return dict(self.override_types).get(name)


@dataclass(frozen=True)
class ModuleSelection:
    slot: str
    module_ref: str


@dataclass(frozen=True)
class ResolvedPlatformSpawnPlan:
    schema_version: str
    assembly_id: str
    blueprint_ref: str
    platform_family: str
    modules: tuple[tuple[str, str], ...]
    parameter_overrides: tuple[tuple[str, Any], ...]
    capabilities: tuple[str, ...]
    identity_digest: str
    module_digests: tuple[tuple[str, str], ...] = ()
    native_module_refs: tuple[tuple[str, str], ...] = ()
    module_physical_parameters: tuple[tuple[str, float | None, float | None, tuple[str, ...]], ...] = ()
    loadout: tuple[tuple[str, str, int], ...] = ()
    loadout_module_digests: tuple[tuple[str, str], ...] = ()
    loadout_native_refs: tuple[tuple[str, str], ...] = ()
    loadout_physical_parameters: tuple[
        tuple[str, float | None, float | None, tuple[str, ...], int], ...
    ] = ()
    mechanism_bindings: tuple[MechanismBindingReference, ...] = ()
    # Process-local resolver provenance. Construction/replace/import cannot
    # claim it; it is excluded from public identity and serialized documents.
    _resolution_digest: str = field(default="", init=False, repr=False, compare=False)

    def as_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "assembly_id": self.assembly_id,
            "blueprint_ref": self.blueprint_ref,
            "platform_family": self.platform_family,
            "modules": [{"slot": slot, "module_ref": module} for slot, module in self.modules],
            "parameter_overrides": dict(self.parameter_overrides),
            "capabilities": list(self.capabilities),
            "identity_digest": self.identity_digest,
            "module_digests": dict(self.module_digests),
            "native_module_refs": dict(self.native_module_refs),
            "module_physical_parameters": [
                {
                    "slot": slot,
                    "mass_kg": mass,
                    "power_draw_kw": power,
                    "mount_classes": list(mounts),
                }
                for slot, mass, power, mounts in self.module_physical_parameters
            ],
            "loadout": [
                {"hardpoint_id": hardpoint, "module_ref": module, "quantity": quantity}
                for hardpoint, module, quantity in self.loadout
            ],
            "loadout_module_digests": dict(self.loadout_module_digests),
            "loadout_native_refs": dict(self.loadout_native_refs),
            "loadout_physical_parameters": [
                {
                    "hardpoint_id": hardpoint,
                    "mass_kg": mass,
                    "power_draw_kw": power,
                    "mount_classes": list(mounts),
                    "quantity": quantity,
                }
                for hardpoint, mass, power, mounts, quantity in self.loadout_physical_parameters
            ],
            **({"mechanism_bindings": [binding.as_dict() for binding in self.mechanism_bindings]}
               if self.mechanism_bindings else {}),
        }


def _check_override(value: Any, expected: str) -> bool:
    if expected == "float":
        return (
            isinstance(value, (int, float))
            and not isinstance(value, bool)
            and math.isfinite(float(value))
        )
    if expected == "int":
        return isinstance(value, int) and not isinstance(value, bool)
    if expected == "string":
        return isinstance(value, str)
    if expected == "boolean":
        return isinstance(value, bool)
    return False


def _bind_assembly_module(
    modules: Mapping[str, ModuleRecord],
    module_ref: str,
    consumer: Declaration,
    *,
    expected_kind: str | None = None,
) -> tuple[ModuleRecord | None, str]:
    """Bind one actual owner mapping occurrence, retaining the owner's phase order.

    The mapping retains its supplied keys and reads only the requested payload.
    The common binder decides exact target presence and (for blueprint slots)
    the declared kind. Multi-kind loadout admission remains an owner constraint.
    """
    module = modules.get(module_ref)
    if not isinstance(module_ref, str):
        # The historical caller did not type-check ModuleSelection fields.
        # Preserve its owner mapping semantics for malformed, non-wire keys;
        # never coerce them into common logical string identities.
        if module is None:
            return None, "unknown"
        return module, "kind" if expected_kind is not None and module.kind != expected_kind else ""

    key = DeclarationKey("platform.assembly_module", module_ref)
    declarations = [consumer]
    if module is not None:
        declarations.append(Declaration(
            key, module.kind if expected_kind is not None else "module", module_ref, 0,
        ))
    binding = bind_references(
        FrozenDeclarations(tuple(declarations)),
        (ExplicitReference(consumer.key, "module_ref", key, expected_kind or "module"),),
    )
    if not binding.valid:
        code = binding.issues[0].diagnostic.code
        if code == "kernel.binding.kind_mismatch":
            return module, "kind"
        if code == "kernel.binding.missing_reference":
            return None, "unknown"
        raise RuntimeError(f"unexpected assembly binding diagnostic: {code}")
    # Owner storage holds only one actual occurrence, indexed by its returned
    # common token. No unresolved or partial reference is consumed.
    assert module is not None and binding.bindings is not None
    return (module,)[binding.bindings.references[0].target.payload_index], ""


def resolve_platform_assembly(
    *,
    assembly_id: str,
    blueprint: PlatformBlueprint,
    selections: Sequence[ModuleSelection],
    modules: Mapping[str, ModuleRecord],
    parameter_overrides: Mapping[str, Any] | None = None,
    loadout: Sequence[LoadoutSelection] = (),
    mechanism_bindings: Sequence[MechanismBindingReference] = (),
) -> ResolvedPlatformSpawnPlan:
    """Resolve an assembly before publication to the native factory."""

    if not assembly_id.strip():
        raise PlatformAssemblyError("assembly_id is required")
    slot_namespace = "platform.assembly_slot"
    hardpoint_namespace = "platform.assembly_hardpoint"
    metadata = FrozenDeclarations((
        *(Declaration(DeclarationKey(slot_namespace, slot), kind, f"slots[{i}]", i)
          for i, (slot, kind) in enumerate(blueprint.slots)),
        *(Declaration(DeclarationKey(hardpoint_namespace, item.hardpoint_id), "hardpoint",
                      f"hardpoints[{i}]", i)
          for i, item in enumerate(blueprint.hardpoints)),
    ))
    selected: dict[str, ModuleRecord] = {}
    errors: list[str] = []
    for index, selection in enumerate(selections):
        path = f"modules[{index}]"
        if selection.slot in selected:
            errors.append(f"platform.duplicate_slot:{path}.slot:{selection.slot}")
            continue
        slot = (metadata.find(DeclarationKey(slot_namespace, selection.slot))
                if isinstance(selection.slot, str) else None)
        if slot is None:
            errors.append(f"platform.unknown_slot:{path}.slot:{selection.slot}")
            continue
        expected_kind = slot.kind
        module, failure = _bind_assembly_module(
            modules, selection.module_ref, slot, expected_kind=expected_kind,
        )
        if failure == "unknown":
            errors.append(f"platform.module_unknown:{path}.module_ref:{selection.module_ref}")
            continue
        assert module is not None
        if failure == "kind":
            errors.append(
                f"platform.module_kind_mismatch:{path}.module_ref:{selection.module_ref}:{module.kind}!={expected_kind}"
            )
            continue
        selected[selection.slot] = module
    # Required slots count only successfully bound occurrences, unlike a raw
    # reference list (an invalid first attempt must not claim a slot).
    missing_slots = sorted(
        record.key.local_id for record in metadata.records
        if record.key.namespace == slot_namespace and record.key.local_id not in selected
    )
    errors.extend(f"platform.required_slot_missing:modules.{slot}" for slot in missing_slots)
    selected_loadout: dict[str, tuple[ModuleRecord, int]] = {}
    if loadout and not blueprint.hardpoints:
        errors.append("platform.loadout_hardpoints_undeclared")
    for index, selection in enumerate(loadout):
        path = f"loadout[{index}]"
        if selection.hardpoint_id in selected_loadout:
            errors.append(
                f"platform.duplicate_hardpoint:{path}.hardpoint_id:{selection.hardpoint_id}"
            )
            continue
        hardpoint_record = metadata.find(DeclarationKey(hardpoint_namespace, selection.hardpoint_id))
        if hardpoint_record is None:
            errors.append(
                f"platform.unknown_hardpoint:{path}.hardpoint_id:{selection.hardpoint_id}"
            )
            continue
        hardpoint = blueprint.hardpoints[hardpoint_record.payload_index]
        module, failure = _bind_assembly_module(modules, selection.module_ref, hardpoint_record)
        if failure == "unknown":
            errors.append(
                f"platform.loadout_module_unknown:{path}.module_ref:{selection.module_ref}"
            )
            continue
        assert module is not None
        if hardpoint.allowed_kinds and module.kind not in hardpoint.allowed_kinds:
            errors.append(
                f"platform.loadout_kind_mismatch:{path}.module_ref:{selection.module_ref}:{module.kind}"
            )
        if hardpoint.mount_class not in module.mount_classes:
            errors.append(
                f"platform.loadout_mount_class_mismatch:{path}:{hardpoint.mount_class}"
            )
        if hardpoint.capacity_kg is not None:
            if module.mass_kg is None:
                errors.append(f"platform.loadout_physical_metadata_missing:{path}:mass_kg")
            elif module.mass_kg * selection.quantity > hardpoint.capacity_kg:
                errors.append(
                    f"platform.loadout_capacity_exceeded:{path}:"
                    f"{module.mass_kg * selection.quantity}>{hardpoint.capacity_kg}"
                )
        selected_loadout[selection.hardpoint_id] = (module, selection.quantity)
    all_capabilities = frozenset().union(
        *(module.capabilities for module in selected.values()),
        *(module.capabilities for module, _ in selected_loadout.values()),
    )
    missing_capabilities = sorted(blueprint.required_capabilities - all_capabilities)
    errors.extend(
        f"platform.required_capability_missing:capabilities.{capability}"
        for capability in missing_capabilities
    )
    mount_requirements = dict(blueprint.slot_mount_requirements)
    if blueprint.mass_limit_kg is not None:
        missing_mass = sorted(slot for slot, module in selected.items() if module.mass_kg is None)
        errors.extend(f"platform.physical_metadata_missing:modules.{slot}:physical.mass_kg" for slot in missing_mass)
        loadout_missing_mass = sorted(
            hardpoint
            for hardpoint, (module, _) in selected_loadout.items()
            if module.mass_kg is None
        )
        errors.extend(
            f"platform.physical_metadata_missing:loadout.{hardpoint}:physical.mass_kg"
            for hardpoint in loadout_missing_mass
        )
        if not missing_mass and not loadout_missing_mass:
            total_mass_kg = _physical_total(
                [module.mass_kg for _, module in sorted(selected.items())]
                + [module.mass_kg * quantity for module, quantity in selected_loadout.values()]
            )
            if total_mass_kg > blueprint.mass_limit_kg:
                errors.append(
                    f"platform.mass_limit_exceeded:physical.mass_kg:{total_mass_kg}>{blueprint.mass_limit_kg}"
                )
    if blueprint.power_budget_kw is not None:
        missing_power = sorted(slot for slot, module in selected.items() if module.power_draw_kw is None)
        errors.extend(f"platform.physical_metadata_missing:modules.{slot}:physical.power_draw_kw" for slot in missing_power)
        loadout_missing_power = sorted(
            hardpoint
            for hardpoint, (module, _) in selected_loadout.items()
            if module.power_draw_kw is None
        )
        errors.extend(
            f"platform.physical_metadata_missing:loadout.{hardpoint}:physical.power_draw_kw"
            for hardpoint in loadout_missing_power
        )
        if not missing_power and not loadout_missing_power:
            total_power_draw_kw = _physical_total(
                [module.power_draw_kw for _, module in sorted(selected.items())]
                + [module.power_draw_kw * quantity for module, quantity in selected_loadout.values()]
            )
            if total_power_draw_kw > blueprint.power_budget_kw:
                errors.append(
                    f"platform.power_budget_exceeded:physical.power_draw_kw:{total_power_draw_kw}>{blueprint.power_budget_kw}"
                )
    for slot, required_mount in mount_requirements.items():
        module = selected.get(slot)
        if module is not None and required_mount not in module.mount_classes:
            errors.append(
                f"platform.mount_class_mismatch:modules.{slot}:{required_mount}"
            )

    overrides = dict(parameter_overrides or {})
    ranges = {name: (low, high) for name, low, high in blueprint.override_ranges}
    for name, value in overrides.items():
        expected_type = blueprint.override_type(name)
        if expected_type is None:
            errors.append(f"platform.override_not_allowlisted:parameter_overrides.{name}")
        elif not _check_override(value, expected_type):
            errors.append(
                f"platform.override_type_mismatch:parameter_overrides.{name}:{expected_type}"
            )
        elif name in ranges and not ranges[name][0] <= value <= ranges[name][1]:
            errors.append(f"platform.override_out_of_bounds:parameter_overrides.{name}")
    normalized_bindings = tuple(sorted(tuple(mechanism_bindings), key=lambda item: getattr(item, "binding_id", "")))
    binding_ids = [binding.binding_id for binding in normalized_bindings if isinstance(binding, MechanismBindingReference)]
    if len(binding_ids) != len(set(binding_ids)):
        errors.append("platform.mechanism_binding_duplicate_id")
    for binding in normalized_bindings:
        if not isinstance(binding, MechanismBindingReference):
            errors.append("platform.mechanism_binding_type_invalid")
            continue
        try:
            binding.__post_init__()
        except (MechanismGraphError, TypeError, ValueError) as error:
            errors.append(f"platform.mechanism_binding_invalid:{error}")

    if errors:
        raise PlatformAssemblyError("; ".join(errors))

    normalized_modules = tuple(
        sorted((slot, selected[slot].module_id + "@" + selected[slot].version) for slot in selected)
    )
    normalized_overrides = tuple(sorted(overrides.items()))
    capabilities = tuple(sorted(all_capabilities))
    module_digests = tuple(
        sorted((slot, module.content_digest) for slot, module in selected.items())
    )
    native_module_refs = tuple(
        sorted((slot, module.native_ref) for slot, module in selected.items())
    )
    module_physical_parameters = tuple(
        sorted(
            (
                slot,
                module.mass_kg,
                module.power_draw_kw,
                tuple(sorted(module.mount_classes)),
            )
            for slot, module in selected.items()
        )
    )
    normalized_loadout = tuple(
        sorted(
            (hardpoint, module.module_id + "@" + module.version, quantity)
            for hardpoint, (module, quantity) in selected_loadout.items()
        )
    )
    loadout_module_digests = tuple(
        sorted(
            (hardpoint, module.content_digest)
            for hardpoint, (module, _) in selected_loadout.items()
        )
    )
    loadout_native_refs = tuple(
        sorted(
            (hardpoint, module.native_ref)
            for hardpoint, (module, _) in selected_loadout.items()
        )
    )
    loadout_physical_parameters = tuple(
        sorted(
            (
                hardpoint,
                module.mass_kg,
                module.power_draw_kw,
                tuple(sorted(module.mount_classes)),
                quantity,
            )
            for hardpoint, (module, quantity) in selected_loadout.items()
        )
    )
    identity_payload = {
        "schema_version": SCHEMA_VERSION,
        "assembly_id": assembly_id,
        "blueprint_ref": f"{blueprint.blueprint_id}@{blueprint.version}",
        "platform_family": blueprint.platform_family,
        "modules": normalized_modules,
        "parameter_overrides": normalized_overrides,
        "capabilities": capabilities,
        "module_digests": module_digests,
        "native_module_refs": native_module_refs,
        "module_physical_parameters": module_physical_parameters,
        "loadout": normalized_loadout,
        "loadout_module_digests": loadout_module_digests,
        "loadout_native_refs": loadout_native_refs,
        "loadout_physical_parameters": loadout_physical_parameters,
        "blueprint_contract": {
            "slots": sorted(blueprint.slots),
            "override_types": sorted(blueprint.override_types),
            "override_ranges": sorted(blueprint.override_ranges),
            "required_capabilities": sorted(blueprint.required_capabilities),
            "mass_limit_kg": blueprint.mass_limit_kg,
            "power_budget_kw": blueprint.power_budget_kw,
            "slot_mount_requirements": sorted(blueprint.slot_mount_requirements),
            "hardpoints": [
                {
                    "hardpoint_id": item.hardpoint_id,
                    "mount_class": item.mount_class,
                    "capacity_kg": item.capacity_kg,
                    "allowed_kinds": sorted(item.allowed_kinds),
                }
                for item in sorted(blueprint.hardpoints, key=lambda value: value.hardpoint_id)
            ],
        },
    }
    # Preserve the pre-P2 v1 identity for plans without mechanism bindings.
    if normalized_bindings:
        identity_payload["mechanism_bindings"] = [binding.as_dict() for binding in normalized_bindings]
    digest = _json_digest(identity_payload)
    plan = ResolvedPlatformSpawnPlan(
        schema_version=SCHEMA_VERSION,
        assembly_id=assembly_id,
        blueprint_ref=f"{blueprint.blueprint_id}@{blueprint.version}",
        platform_family=blueprint.platform_family,
        modules=normalized_modules,
        parameter_overrides=normalized_overrides,
        capabilities=capabilities,
        identity_digest=digest,
        module_digests=module_digests,
        native_module_refs=native_module_refs,
        module_physical_parameters=module_physical_parameters,
        loadout=normalized_loadout,
        loadout_module_digests=loadout_module_digests,
        loadout_native_refs=loadout_native_refs,
        loadout_physical_parameters=loadout_physical_parameters,
        mechanism_bindings=normalized_bindings,
    )
    # Only the selected occurrences belong to this resolution. A dict keyed
    # by the wire spelling would silently replace an earlier evidence record.
    indexed = _index_module_occurrences(
        (*selected.values(), *(module for module, _ in selected_loadout.values())),
        include_conflicting_ref=True,
    )
    object.__setattr__(plan, "_resolution_digest", _resolution_digest(plan, blueprint, indexed))
    return plan


def _resolution_digest(
    plan: ResolvedPlatformSpawnPlan,
    blueprint: PlatformBlueprint,
    indexed_modules: Mapping[str, ModuleRecord],
) -> str:
    # Keep ordered pairs intact: converting them to dicts would hide duplicate
    # entries in a mutated plan. Bind complete owner records, including evidence
    # and per-module capabilities that the public aggregate digest omits.
    refs = {ref for _, ref in plan.modules} | {ref for _, ref, _ in plan.loadout}
    blueprint_data = asdict(blueprint)
    blueprint_data["slots"] = sorted(blueprint_data["slots"])
    blueprint_data["override_types"] = sorted(blueprint_data["override_types"])
    blueprint_data["override_ranges"] = sorted(blueprint_data["override_ranges"])
    blueprint_data["slot_mount_requirements"] = sorted(blueprint_data["slot_mount_requirements"])
    blueprint_data["hardpoints"] = sorted(
        blueprint_data["hardpoints"],
        key=lambda item: (item["hardpoint_id"], item["mount_class"]),
    )
    plan_fields = {item.name: getattr(plan, item.name) for item in fields(plan) if item.init}
    plan_fields["mechanism_bindings"] = tuple(binding.as_dict() for binding in plan.mechanism_bindings)
    return _json_digest({
        "plan": plan_fields,
        "blueprint": blueprint_data,
        "modules": [(ref, asdict(indexed_modules[ref])) for ref in sorted(refs)],
    })


def revalidate_resolved_platform_plan(
    plan: ResolvedPlatformSpawnPlan,
    blueprint: PlatformBlueprint,
    indexed_modules: Mapping[str, ModuleRecord],
) -> str:
    """Verify resolver ownership, or fully validate an external/copy plan.

    A frozen dataclass alone is not provenance. Recompute the private seal over
    current values so stale owners and even object.__setattr__ mutation fail.
    The versioned public plan fields and identity digest remain unchanged.
    """
    if any(ref not in indexed_modules for _, ref in plan.modules) or any(
        ref not in indexed_modules for _, ref, _ in plan.loadout
    ):
        raise PlatformAssemblyError("platform.native_module_unknown")
    if plan._resolution_digest:
        current = _resolution_digest(plan, blueprint, indexed_modules)
        if plan._resolution_digest != current:
            raise PlatformAssemblyError("platform.native_plan_identity_mismatch")
        return current
    canonical = resolve_platform_assembly(
        assembly_id=plan.assembly_id,
        blueprint=blueprint,
        selections=tuple(ModuleSelection(slot, ref) for slot, ref in plan.modules),
        modules=indexed_modules,
        parameter_overrides=dict(plan.parameter_overrides),
        loadout=tuple(LoadoutSelection(hp, ref, qty) for hp, ref, qty in plan.loadout),
        mechanism_bindings=plan.mechanism_bindings,
    )
    if canonical != plan or canonical._resolution_digest != _resolution_digest(plan, blueprint, indexed_modules):
        raise PlatformAssemblyError("platform.native_plan_identity_mismatch")
    return canonical._resolution_digest


@dataclass(frozen=True)
class LegacyUnitProjection:
    """Versioned legacy JSON import/export converter; paths stay at this boundary."""

    blueprint_ref: str
    definition: Mapping[str, Any]
    slot_paths: tuple[tuple[str, str], ...] = ()
    override_paths: tuple[tuple[str, str], ...] = ()
    loadout_paths: tuple[tuple[str, str], ...] = ()
    schema_version: str = LEGACY_UNIT_PROJECTION_VERSION
    _snapshot_identity: tuple[Mapping[str, Any], str] = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        if self.schema_version != LEGACY_UNIT_PROJECTION_VERSION:
            raise PlatformAssemblyError("platform.legacy_projection_version_unsupported")
        object.__setattr__(self, "definition", freeze_json_mapping(self.definition))
        for name in ("slot_paths", "override_paths", "loadout_paths"):
            paths = tuple(tuple(pair) for pair in getattr(self, name))
            object.__setattr__(self, name, paths)
            if len(dict(paths)) != len(paths) or len({path for _, path in paths}) != len(paths):
                raise ValueError("projection paths must be unique")
        object.__setattr__(self, "_snapshot_identity", (self.definition, _json_digest(self.definition)))


@dataclass(frozen=True)
class NativePlatformDefinition:
    """Exact loader snapshot bound once to a fully checked assembly.

    Direct construction and dataclasses.replace do not carry a binding seal.
    No legacy field paths survive in the maintained typed bridge input.
    """

    definition: Mapping[str, Any]
    _binding: tuple[Mapping[str, Any], str, str] | None = field(
        default=None, init=False, repr=False, compare=False,
    )

    def __post_init__(self) -> None:
        object.__setattr__(self, "definition", freeze_json_mapping(self.definition))


def _index_modules_by_ref(
    modules: Mapping[str, ModuleRecord], *, include_conflicting_ref: bool = False,
) -> dict[str, ModuleRecord]:
    return _index_module_occurrences(tuple(modules.values()), include_conflicting_ref=include_conflicting_ref)


def _index_module_occurrences(
    payloads: tuple[ModuleRecord, ...], *, include_conflicting_ref: bool,
) -> dict[str, ModuleRecord]:
    """Coalesce explicitly equal owner declarations at the serialized reference.

    The existing wire spelling is an opaque owner key, not parsed at '@'.
    Preserve first-key order and the later equivalent typed record. The
    common union retains metadata/ordinal facts only.
    """
    sources = []
    for ordinal, module in enumerate(payloads):
        ref = f"{module.module_id}@{module.version}"
        sources.append(FrozenDeclarations((
            Declaration(DeclarationKey("platform.module_ref", ref), "module", ref, ordinal),
        )))
    try:
        groups = union_owned_declarations(
            sources,
            payloads_equivalent=lambda left, right: payloads[left] == payloads[right],
        )
    except DeclarationUnionConflict as error:
        suffix = f":{error.attempted.key.local_id}" if include_conflicting_ref else ""
        raise PlatformAssemblyError(f"platform.native_module_reference_ambiguous{suffix}") from None
    return {
        group[-1].key.local_id: payloads[group[-1].payload_index]
        for group in groups
    }


def bind_native_platform_definition(
    *,
    plan: ResolvedPlatformSpawnPlan,
    blueprint: PlatformBlueprint,
    modules: Mapping[str, ModuleRecord],
    projection: LegacyUnitProjection,
) -> NativePlatformDefinition:
    """Import an unchanged v1 legacy snapshot once, before per-world setup.

    Changed assemblies must explicitly export and load their new definition
    first. Equal int/float values with different JSON encodings use the exact
    lowered snapshot, preserving the compatibility converter's digest.
    """
    indexed = _index_modules_by_ref(modules)
    seal = revalidate_resolved_platform_plan(plan, blueprint, indexed)
    digest = validate_legacy_unit_projection(plan, projection, modules=modules)
    snapshot = projection.definition
    if digest != projection._snapshot_identity[1]:
        snapshot = lower_to_legacy_unit_definition(plan, projection, modules=modules)
    bound = NativePlatformDefinition(snapshot)
    object.__setattr__(bound, "_binding", (bound.definition, digest, seal))
    return bound


def validate_native_platform_definition(binding: NativePlatformDefinition, resolution_digest: str) -> str:
    """Check the frozen loader snapshot and its current resolver ownership."""
    if binding._binding is None:
        raise PlatformAssemblyError("platform.native_definition_unsealed")
    snapshot, digest, seal = binding._binding
    if binding.definition is not snapshot:
        raise PlatformAssemblyError("platform.native_definition_projection_mismatch")
    if seal != resolution_digest:
        raise PlatformAssemblyError("platform.native_definition_plan_mismatch")
    return digest


def lower_to_legacy_unit_definition(
    plan: ResolvedPlatformSpawnPlan,
    projection: LegacyUnitProjection,
    *,
    modules: Mapping[str, ModuleRecord],
) -> dict[str, Any]:
    """Validate all mappings, then return JSON for the existing native loader.

    This is a qualification authoring adapter. Native parsing, capability
    validation and DefaultUnitFactory still decide whether the unit may spawn.
    """
    if plan.mechanism_bindings:
        raise PlatformAssemblyError("platform.mechanism_binding_legacy_projection_unsupported")
    document = thaw_json_value(projection.definition)
    _project_legacy_unit_definition(plan, projection, modules, document, check_only=False)
    return document


def validate_legacy_unit_projection(
    plan: ResolvedPlatformSpawnPlan,
    projection: LegacyUnitProjection,
    *,
    modules: Mapping[str, ModuleRecord],
) -> str:
    """Check mapped fields in a frozen source snapshot without lowering a copy."""
    snapshot, digest = projection._snapshot_identity
    if projection.definition is not snapshot:
        raise PlatformAssemblyError("platform.native_definition_projection_mismatch")
    if _project_legacy_unit_definition(plan, projection, modules, snapshot, check_only=True):
        return _json_digest(lower_to_legacy_unit_definition(plan, projection, modules=modules))
    return digest


def _project_legacy_unit_definition(
    plan: ResolvedPlatformSpawnPlan,
    projection: LegacyUnitProjection,
    modules: Mapping[str, ModuleRecord],
    document: Mapping[str, Any],
    *,
    check_only: bool,
) -> bool:
    if projection.schema_version != LEGACY_UNIT_PROJECTION_VERSION:
        raise PlatformAssemblyError("platform.legacy_projection_version_unsupported")
    if projection.blueprint_ref != plan.blueprint_ref:
        raise PlatformAssemblyError("platform.blueprint_version_mismatch")
    slots = dict(projection.slot_paths)
    overrides = dict(projection.override_paths)
    loadout_paths = dict(projection.loadout_paths)
    if set(slots) != {slot for slot, _ in plan.modules}:
        raise PlatformAssemblyError("platform.native_slot_projection_incomplete")
    by_ref = _index_modules_by_ref(modules)
    physical_by_slot = {entry[0]: entry[1:] for entry in plan.module_physical_parameters}
    if len(physical_by_slot) != len(plan.module_physical_parameters) or set(physical_by_slot) != set(slots):
        raise PlatformAssemblyError("platform.native_module_physical_projection_incomplete")

    serialization_differs = False

    def assign(path: str, value: Any) -> None:
        nonlocal serialization_differs
        parts = tuple(path.split("."))
        try:
            if check_only:
                existing = lookup_mapping_path(document, parts)
            else:
                replace_mapping_path(document, parts, value)
        except ExistingPathError:
            raise PlatformAssemblyError(f"platform.native_field_unknown:{path}") from None
        if check_only:
            frozen_projected = freeze_json_value(value)
            if existing != frozen_projected or isinstance(existing, bool) != isinstance(frozen_projected, bool):
                raise PlatformAssemblyError("platform.native_definition_projection_mismatch")
            if _json_digest(existing) != _json_digest(frozen_projected):
                serialization_differs = True

    for slot, ref in plan.modules:
        module = by_ref.get(ref)
        if module is None or not module.native_ref or not module.content_digest:
            raise PlatformAssemblyError(
                f"platform.native_module_evidence_missing:modules.{slot}:{ref}"
            )
        if (
            dict(plan.module_digests).get(slot) != module.content_digest
            or dict(plan.native_module_refs).get(slot) != module.native_ref
        ):
            raise PlatformAssemblyError(f"platform.native_module_identity_mismatch:modules.{slot}")
        actual_physical = (module.mass_kg, module.power_draw_kw, tuple(sorted(module.mount_classes)))
        if actual_physical != physical_by_slot[slot]:
            raise PlatformAssemblyError(f"platform.native_module_physical_mismatch:modules.{slot}")
        assign(slots[slot], module.native_ref)
    physical_by_loadout = {
        entry[0]: entry[1:] for entry in plan.loadout_physical_parameters
    }
    if len(physical_by_loadout) != len(plan.loadout_physical_parameters):
        raise PlatformAssemblyError("platform.native_loadout_physical_projection_duplicate")
    for hardpoint, ref, quantity in plan.loadout:
        if hardpoint not in loadout_paths:
            raise PlatformAssemblyError(
                f"platform.native_loadout_projection_missing:{hardpoint}"
            )
        module = by_ref.get(ref)
        if module is None or not module.native_ref or not module.content_digest:
            raise PlatformAssemblyError(
                f"platform.native_loadout_module_evidence_missing:{hardpoint}:{ref}"
            )
        if (
            dict(plan.loadout_module_digests).get(hardpoint) != module.content_digest
            or dict(plan.loadout_native_refs).get(hardpoint) != module.native_ref
        ):
            raise PlatformAssemblyError(
                f"platform.native_loadout_module_identity_mismatch:{hardpoint}"
            )
        expected_physical = physical_by_loadout.get(hardpoint)
        actual_physical = (
            module.mass_kg,
            module.power_draw_kw,
            tuple(sorted(module.mount_classes)),
            quantity,
        )
        if expected_physical != actual_physical:
            raise PlatformAssemblyError(
                f"platform.native_loadout_module_physical_mismatch:{hardpoint}"
            )
        stores = [module.native_ref] * quantity
        assign(loadout_paths[hardpoint], stores[0] if quantity == 1 else stores)
    for name, value in plan.parameter_overrides:
        if name not in overrides:
            raise PlatformAssemblyError(f"platform.native_override_projection_missing:{name}")
        assign(overrides[name], value)
    if not isinstance(document.get("name"), str) or not isinstance(document.get("type"), str):
        raise PlatformAssemblyError("platform.native_unit_identity_missing")
    # Reject invalid JSON before returning anything to a native caller.
    if not check_only:
        json.dumps(document, allow_nan=False)
    return serialization_differs


__all__ = [
    "HardpointContract",
    "LoadoutSelection",
    "ModuleRecord",
    "LegacyUnitProjection",
    "LEGACY_UNIT_PROJECTION_VERSION",
    "NativePlatformDefinition",
    "ModuleSelection",
    "PlatformAssemblyError",
    "PlatformBlueprint",
    "ResolvedPlatformSpawnPlan",
    "SCHEMA_VERSION",
    "resolve_platform_assembly",
    "bind_native_platform_definition",
    "lower_to_legacy_unit_definition",
    "revalidate_resolved_platform_plan",
    "validate_legacy_unit_projection",
    "validate_native_platform_definition",
]
