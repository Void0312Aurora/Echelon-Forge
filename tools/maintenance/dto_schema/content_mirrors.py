"""Render the existing plain Content DTO projection from the runtime schemas.

Content is not the runtime DTO owner: required constructor arguments,
immutable tuple fields, placement grouping, and a few defaults intentionally
differ. Keep those historical choices explicit without growing the surface
when a new runtime field is introduced.
"""

from __future__ import annotations

from tools.maintenance.dto_schema.model import DtoSchema, Field
from tools.maintenance.generated_file_checks import encode_generated_text, uniform_line_ending


OUTPUT_PATH = "python/content/capability_bundles/registry.py"
BEGIN = "# BEGIN GENERATED CONTENT DTO MIRRORS (tools/maintenance/dto_schema/generate.py)"
END = "# END GENERATED CONTENT DTO MIRRORS"
SCHEMA_NAMES = (
    "typed_platform_spawn_request", "platform_capability", "capability_bundle",
    "resolved_platform_spawn_plan",
)
CLASS_NAMES = (
    "SpawnPlacement", "ExpandedCapability", "ExpandedCapabilityBundle",
    "ExpandedResolvedSpawnPlan", "ExpandedTypedPlatformRequest",
)

_TYPES = {
    "std::string": "str",
    "std::uint64_t": "int",
    "Side": "str",
    "bool": "bool",
    "double": "float",
    "std::vector<std::string>": "Tuple[str, ...]",
    "std::vector<Capability>": "Tuple[ExpandedCapability, ...]",
    "std::vector<MechanismBindingDescriptor>": "Tuple[Mapping[str, Any], ...]",
    "runtime::platform_capabilities::CapabilityBundle": "ExpandedCapabilityBundle",
    "runtime::platform_capabilities::ResolvedPlatformSpawnPlan": "ExpandedResolvedSpawnPlan",
}
_DEFAULTS = {"true": "True", "false": "False", "0": "0", "0.0": "0.0"}


def _field_index(schema: DtoSchema, names: tuple[str, ...]) -> dict[str, Field]:
    index = {field.name: field for field in schema.fields}
    if set(index) != set(names) or len(index) != len(names):
        raise ValueError(f"runtime schema {schema.name} changed; review the plain Content field projection")
    return index


def _field(field: Field, *, defaulted: bool = False, owner_default: str | None = None) -> str:
    annotation = _TYPES.get(field.cpp_type)
    if annotation is None:
        raise ValueError(f"unmapped plain Content field type: {field.name}: {field.cpp_type}")
    default = ""
    if defaulted:
        if owner_default is not None:
            value = owner_default
        elif field.default == "{}" and annotation == "str":
            value = '""'
        elif field.default == "{}" and annotation.startswith("Tuple["):
            value = "()"
        elif field.default in _DEFAULTS:
            value = _DEFAULTS[field.default]
        else:
            raise ValueError(f"unmapped plain Content default: {field.name}: {field.default}")
        default = f" = {value}"
    return f"    {field.name}: {annotation}{default}\n"


def _class(name: str, fields: list[str], *, doc: str = "") -> str:
    header = f"@dataclass(frozen=True)\nclass {name}:\n"
    if doc:
        header += f'    """{doc}"""\n\n'
    return header + "".join(fields) + "\n\n"


def render_plain_mirrors(schemas: tuple[DtoSchema, ...]) -> str:
    """Stable owner constructor order; every runtime field is accounted for."""
    by_name = {}
    for name in SCHEMA_NAMES:
        matches = [schema for schema in schemas if schema.name == name]
        if len(matches) != 1:
            raise ValueError(
                f"plain Content mirror requires exactly one schema registration for {name!r}; found {len(matches)}"
            )
        by_name[name] = matches[0]

    placement_fields = (
        "world_index", "side", "entity_name", "is_agent", "x", "y", "z",
        "heading", "pitch", "roll", "vx", "vy", "vz",
    )
    request_required = ("request_id", "source_type_name", "capability_bundle", "resolved_spawn_plan", "facade_evidence_refs")
    request = _field_index(
        by_name["typed_platform_spawn_request"], placement_fields + request_required + ("type_name_projection_preserved",),
    )
    capability_required = ("capability_id", "family", "capability_type", "implementation_ref", "evidence_refs")
    capability_defaulted = ("required", "supported", "unsupported_reason")
    # requires_capability_ids is not part of the existing Content plain face.
    capability = _field_index(
        by_name["platform_capability"], capability_required + capability_defaulted + ("requires_capability_ids",),
    )
    bundle_required = ("bundle_id", "source_type_name", "capabilities", "template_evidence_ref", "evidence_refs")
    bundle = _field_index(by_name["capability_bundle"], bundle_required + ("type_name_projection_preserved", "diagnostics_reason"))
    plan_required = (
        "plan_id", "source_request_kind", "source_type_name", "capability_bundle_id",
        "resolved_platform_definition_ref", "materialization_strategy", "template_evidence_ref",
        "resolution_evidence_ref", "materialization_evidence_ref", "evidence_refs", "resolved_capabilities",
    )
    # The existing owner constructor has mechanism_bindings last and does not
    # expose the separate runtime rejection-ID collection.
    plan = _field_index(by_name["resolved_platform_spawn_plan"], plan_required + (
        "mechanism_bindings", "rejected_capability_ids", "type_name_projection_preserved", "admitted",
        "rejection_reason", "diagnostics_reason",
    ))

    return "\n" + "".join((
        _class("SpawnPlacement", [
            _field(request[name], defaulted=True, owner_default='"blue"' if name == "side" else None)
            for name in placement_fields
        ], doc="Kinematic placement for one expansion request (site-provided)."),
        _class("ExpandedCapability", [
            *(_field(capability[name]) for name in capability_required),
            *(_field(capability[name], defaulted=True) for name in capability_defaulted),
        ]),
        _class("ExpandedCapabilityBundle", [
            *(_field(bundle[name]) for name in bundle_required),
            _field(bundle["type_name_projection_preserved"], defaulted=True, owner_default="False"),
            _field(bundle["diagnostics_reason"], defaulted=True),
        ]),
        _class("ExpandedResolvedSpawnPlan", [
            *(_field(plan[name]) for name in plan_required),
            _field(plan["type_name_projection_preserved"], defaulted=True, owner_default="False"),
            _field(plan["admitted"], defaulted=True, owner_default="True"),
            *(_field(plan[name], defaulted=True) for name in ("rejection_reason", "diagnostics_reason", "mechanism_bindings")),
        ]),
        _class("ExpandedTypedPlatformRequest", [
            *(_field(request[name]) for name in request_required[:2]),
            "    placement: SpawnPlacement\n",
            *(_field(request[name]) for name in request_required[2:]),
            _field(request["type_name_projection_preserved"], defaulted=True, owner_default="False"),
        ], doc="Plain mirror of the runtime ``TypedPlatformSpawnRequest`` DTO."),
    ))


def render_owner_bytes(schemas: tuple[DtoSchema, ...], actual: bytes) -> bytes:
    """Replace only the marked block, never reconstruct the whole owner file."""
    line_ending = uniform_line_ending(actual)
    if line_ending is None:
        raise ValueError("mixed line endings in Content mirror owner file")
    lines = actual.splitlines(keepends=True)
    beginnings = [i for i, line in enumerate(lines) if line == encode_generated_text(BEGIN + "\n", line_ending)]
    endings = [i for i, line in enumerate(lines) if line == encode_generated_text(END + "\n", line_ending)]
    if len(beginnings) != 1 or len(endings) != 1 or beginnings[0] >= endings[0]:
        raise ValueError("Content DTO mirror owner requires one ordered BEGIN/END block; refusing to rewrite owner code")
    return b"".join(lines[:beginnings[0] + 1]) + encode_generated_text(
        render_plain_mirrors(schemas), line_ending,
    ) + b"".join(lines[endings[0]:])
