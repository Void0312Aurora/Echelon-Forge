from __future__ import annotations

from typing import Any

from echelon_forge_sdk.composition.declarations import Declaration, DeclarationIndex, DeclarationKey
from python.scenario.normalization import normalized_text

from .common import (
    require_scenario_side_name,
    require_scenario_time_step,
    resolve_environment_geodetic_anchor,
    resolve_scenario_surface_type,
)


def _format_source(source_path: str) -> str:
    return source_path or "<unknown>"


def _require_optional_dict(
    scenario_data: dict[str, Any],
    field_name: str,
    *,
    context: str,
    source_path: str,
) -> None:
    if field_name in scenario_data and not isinstance(scenario_data[field_name], dict):
        raise ValueError(
            f"{context} {field_name!r} must be an object: {_format_source(source_path)}"
        )


def _require_optional_list(
    scenario_data: dict[str, Any],
    field_name: str,
    *,
    context: str,
    source_path: str,
) -> None:
    if field_name in scenario_data and not isinstance(scenario_data[field_name], list):
        raise ValueError(
            f"{context} {field_name!r} must be a list: {_format_source(source_path)}"
        )


def _require_object_entries(
    values: list[Any],
    field_name: str,
    *,
    context: str,
    source_path: str,
) -> None:
    for index, value in enumerate(values):
        if not isinstance(value, dict):
            raise ValueError(
                f"{context} {field_name}[{index}] must be an object: "
                f"{_format_source(source_path)}"
            )


def _require_unique_entity_names(
    entities: list[Any],
    *,
    context: str,
    source_path: str,
) -> None:
    declarations = DeclarationIndex()
    for index, value in enumerate(entities):
        if not isinstance(value, dict):
            continue
        name = normalized_text(value.get("name", ""))
        if not name:
            continue
        key = DeclarationKey("scenario.entity", name)
        previous = declarations.find(key)
        if previous is not None:
            previous_index = previous.payload_index
            raise ValueError(
                f"{context} contains duplicate entity name {name!r} at "
                f"entities[{previous_index}] and entities[{index}]: "
                f"{_format_source(source_path)}"
            )
        declarations.register(Declaration(key, "entity", source_path, index))


def validate_scenario_compiler_shape(
    scenario_data: dict[str, Any],
    *,
    source_path: str,
    context: str = "scenario",
) -> None:
    """Validate only the shapes the compiler consumes directly."""
    if not isinstance(scenario_data, dict):
        raise ValueError(
            f"{context} must be a JSON object: {_format_source(source_path)}"
        )

    for field_name in ("environment", "mission_command", "rewards", "task_order", "meta"):
        _require_optional_dict(
            scenario_data,
            field_name,
            context=context,
            source_path=source_path,
        )

    for field_name in ("imports", "entities", "objectives", "zones", "groups"):
        _require_optional_list(
            scenario_data,
            field_name,
            context=context,
            source_path=source_path,
        )

    entities = scenario_data.get("entities", [])
    if isinstance(entities, list):
        _require_object_entries(
            entities,
            "entities",
            context=context,
            source_path=source_path,
        )
        _require_unique_entity_names(
            entities,
            context=context,
            source_path=source_path,
        )
        for index, entity in enumerate(entities):
            if "side" in entity:
                require_scenario_side_name(
                    entity["side"],
                    field=f"{context} entities[{index}].side ({_format_source(source_path)})",
                )

    imports = scenario_data.get("imports", [])
    if isinstance(imports, list):
        _require_object_entries(
            imports,
            "imports",
            context=context,
            source_path=source_path,
        )

    zones = scenario_data.get("zones", [])
    if isinstance(zones, list):
        _require_object_entries(
            zones,
            "zones",
            context=context,
            source_path=source_path,
        )
        _validate_zone_surfaces(zones, "zones", context=context, source_path=source_path)

    env_cfg = scenario_data.get("environment", {})
    if isinstance(env_cfg, dict):
        if "time_step" in env_cfg:
            try:
                require_scenario_time_step(env_cfg["time_step"])
            except ValueError as exc:
                raise ValueError(f"{context} {exc}: {_format_source(source_path)}") from exc
        if "geodetic_anchor" in env_cfg:
            try:
                resolve_environment_geodetic_anchor(env_cfg)
            except ValueError as exc:
                raise ValueError(f"{context} {exc}: {_format_source(source_path)}") from exc
        env_zones = env_cfg.get("zones", [])
        if "zones" in env_cfg and not isinstance(env_zones, list):
            raise ValueError(
                f"{context} 'environment.zones' must be a list: "
                f"{_format_source(source_path)}"
            )
        if isinstance(env_zones, list):
            _require_object_entries(
                env_zones,
                "environment.zones",
                context=context,
                source_path=source_path,
            )
            _validate_zone_surfaces(env_zones, "environment.zones", context=context, source_path=source_path)


def _validate_zone_surfaces(zones, field_name, *, context, source_path):
    for index, zone in enumerate(zones):
        if "surface" in zone:
            resolve_scenario_surface_type(
                zone["surface"],
                field=f"{context} {field_name}[{index}].surface ({_format_source(source_path)})",
            )


__all__ = [
    "validate_scenario_compiler_shape",
]
