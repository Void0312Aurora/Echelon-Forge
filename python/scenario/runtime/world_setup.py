from __future__ import annotations

from typing import Any

import ef_py

from python.scenario.compiler import (
    DEFAULT_TERRAIN_TYPE,
    TERRAIN_TYPE_SOURCE_COMPATIBILITY,
    TERRAIN_TYPE_SOURCE_DEFAULT,
    TERRAIN_TYPE_SOURCE_EXPLICIT,
    _normalize_terrain_type_value,
)


def admit_compiled_unit_catalog(facade: Any, selected_catalog: Any) -> None:
    """One native factory per facade. Never fall back to an ambient database."""
    with selected_catalog.materialized_manifest() as manifest:
        request = ef_py.UnitCatalogRequest()
        request.manifest_path = str(manifest)
        request.catalog_id = selected_catalog.declaration.key.local_id
        request.exact_version = selected_catalog.declaration.key.exact_version
        pin = ef_py.ResourceContentPin()
        pin.profile = selected_catalog.declaration.content_pin.profile
        pin.digest = selected_catalog.declaration.content_pin.digest
        request.manifest_pin = pin
        admitted = facade.admit_unit_catalog(request)
        if not admitted.admitted():
            raise ValueError(f"facade batch compiled catalog rejected: {admitted.diagnostic}")


def admit_compiled_terrain(facade: Any, terrain: Any, world_indices: range | tuple[int, ...]) -> None:
    """Re-admit retained bytes only for Worlds actually reset by this operation."""
    from python.scenario.environment_substrate import _eastern_plain_fixture_data as frozen

    with terrain.materialized_root() as root:
        request = ef_py.TerrainResourceRequest()
        request.resource_id = terrain.declaration.key.local_id
        request.exact_version = terrain.declaration.key.exact_version
        pin = ef_py.ResourceContentPin()
        pin.profile = terrain.declaration.content_pin.profile
        pin.digest = terrain.declaration.content_pin.digest
        request.descriptor_pin = pin
        if terrain.overlay is not None:
            overlay = ef_py.ResourceContentPin()
            overlay.profile = "raw-file-sha256.v1"
            overlay.digest = terrain.overlay.sha256
            request.field_overlay_pin = overlay
        request.resource_root = str(root)
        request.horizontal_frame = frozen.HORIZONTAL_FRAME
        request.vertical_datum = frozen.ELEVATION_METADATA["vertical_datum"]
        request.elevation_unit = "metre"
        request.coverage_id = frozen.TILE_ID
        for world in world_indices:
            expected = facade.read_terrain_elevation(world, 0.0, 0.0)
            admitted = facade.admit_terrain_resource(request, expected)
            if admitted != ef_py.TerrainResourceAdmission.Admitted:
                raise ValueError(f"compiled metric terrain rejected by native Environment: {admitted}")


def normalize_world_setup_seeds(seeds: Any, world_count: int) -> list[int]:
    """Resolve the same empty/base/per-world uint32 modes as native setup."""
    values = [int(seed) & 0xFFFFFFFF for seed in seeds]
    if not values:
        return [(42 + index) & 0xFFFFFFFF for index in range(world_count)]
    if len(values) == 1:
        return [(values[0] + index) & 0xFFFFFFFF for index in range(world_count)]
    if len(values) != world_count:
        raise ValueError(f"seeds must have size 0, 1, or world_count ({world_count}); got {len(values)}")
    return values


def normalize_world_setup_terrain_assignments(
    terrain_assignments: list[Any],
    *,
    world_count: int | None = None,
    default: str = DEFAULT_TERRAIN_TYPE,
) -> tuple[list[Any], list[str]]:
    normalized = list(terrain_assignments)
    provided_count = len(normalized)
    normalized_world_count = max(0, int(world_count)) if world_count is not None else None
    if normalized_world_count is not None and len(normalized) < normalized_world_count:
        normalized.extend(ef_py.WorldTerrainAssignment() for _ in range(normalized_world_count - len(normalized)))

    source_by_world: dict[int, str] = {}
    for item_index, item in enumerate(normalized):
        raw_terrain_type = getattr(item, "terrain_type", None)
        terrain_type = _normalize_terrain_type_value(raw_terrain_type, default=default)
        item.terrain_type = terrain_type
        world_index = int(getattr(item, "world_index", 0))
        if item_index >= provided_count or not str(raw_terrain_type).strip():
            source = TERRAIN_TYPE_SOURCE_DEFAULT
        elif str(terrain_type).strip().lower() in {"legacy", "hill", "gaussian_hill", "mountain"}:
            source = TERRAIN_TYPE_SOURCE_COMPATIBILITY
        else:
            source = TERRAIN_TYPE_SOURCE_EXPLICIT
        if source == TERRAIN_TYPE_SOURCE_COMPATIBILITY:
            source_by_world[world_index] = TERRAIN_TYPE_SOURCE_COMPATIBILITY
        elif world_index not in source_by_world:
            source_by_world[world_index] = source

    if normalized_world_count is None:
        normalized_world_count = max(source_by_world.keys(), default=-1) + 1
    sources = []
    for world_index in range(normalized_world_count):
        source = source_by_world.get(world_index)
        if source is None:
            source = TERRAIN_TYPE_SOURCE_DEFAULT
        sources.append(source)
    return normalized, sources


def build_batch_world_setup_request(
    *,
    seeds: list[int],
    terrain_assignments: list[Any],
    wind_assignments: list[Any],
    zones: list[Any],
    spawn_requests: list[Any],
    time_steps: list[float],
    sun_assignments: list[Any] | None = None,
    geodetic_anchor_assignments: list[Any] | None = None,
    maritime_assignments: list[Any] | None = None,
):
    if not hasattr(ef_py, "BatchWorldSetupRequest"):
        raise RuntimeError(
            "build_batch_world_setup_request requires maintained BatchWorldSetupRequest bindings"
        )
    normalized_terrain_assignments, _ = normalize_world_setup_terrain_assignments(
        terrain_assignments,
        world_count=len(seeds),
    )
    request = ef_py.BatchWorldSetupRequest()
    request.seeds = [int(seed) & 0xFFFFFFFF for seed in seeds]
    request.terrain_assignments = normalized_terrain_assignments
    request.wind_assignments = list(wind_assignments)
    if sun_assignments is not None and hasattr(request, "sun_assignments"):
        request.sun_assignments = list(sun_assignments)
    if geodetic_anchor_assignments is not None:
        request.geodetic_anchor_assignments = list(geodetic_anchor_assignments)
    request.zones = list(zones)
    request.spawn_requests = list(spawn_requests)
    request.time_steps = [float(value) for value in time_steps]
    if maritime_assignments is not None:
        request.maritime_assignments = list(maritime_assignments)
    return request


def extract_batch_world_setup_entity_ids(result: Any) -> list[int]:
    if not hasattr(result, "entity_ids"):
        raise RuntimeError("batch world setup requires maintained BatchWorldSetupResult bindings")
    entity_ids = result.entity_ids
    return [int(entity_id) for entity_id in list(entity_ids)]


def build_runtime_world_layout_request(
    *,
    world_index: int,
    seed: int,
    terrain_type: str,
    wind_speed_mps: float,
    wind_dir_from_deg: float,
    wind_shear_mps_per_km: float,
    maritime_configured: bool,
    sea_state: float,
    wave_heading_deg: float,
    wave_period_s: float,
    zones: list[Any],
    spawn_requests: list[Any],
    time_steps: list[float],
    sun_azimuth_deg: float = 0.0,
    sun_elevation_deg: float = 45.0,
    geodetic_anchor: tuple[float, float, float] | None = None,
):
    if not hasattr(ef_py, "RuntimeWorldLayoutRequest"):
        raise RuntimeError(
            "build_runtime_world_layout_request requires maintained RuntimeWorldLayoutRequest bindings"
        )
    request = ef_py.RuntimeWorldLayoutRequest()
    request.world_index = int(world_index)
    request.seed = int(seed) & 0xFFFFFFFF
    request.terrain_type = str(terrain_type)
    request.wind_speed_mps = float(wind_speed_mps)
    request.wind_dir_from_deg = float(wind_dir_from_deg)
    request.wind_shear_mps_per_km = float(wind_shear_mps_per_km)
    if hasattr(request, "sun_azimuth_deg"):
        request.sun_azimuth_deg = float(sun_azimuth_deg)
        request.sun_elevation_deg = float(sun_elevation_deg)
    request.maritime_configured = bool(maritime_configured)
    request.sea_state = float(sea_state)
    request.wave_heading_deg = float(wave_heading_deg)
    request.wave_period_s = float(wave_period_s)
    request.zones = list(zones)
    request.spawn_requests = list(spawn_requests)
    request.time_steps = [float(value) for value in list(time_steps)]
    if geodetic_anchor is not None:
        request.anchor_latitude_deg = float(geodetic_anchor[0])
        request.anchor_longitude_deg = float(geodetic_anchor[1])
        request.anchor_height_m = float(geodetic_anchor[2])
    return request


def extract_runtime_world_layout_entity_ids(result: Any) -> list[int]:
    if not hasattr(result, "entity_ids"):
        raise RuntimeError("runtime world layout requires maintained RuntimeWorldLayoutResult bindings")
    entity_ids = result.entity_ids
    return [int(entity_id) for entity_id in list(entity_ids)]


def _maintained_setup_target_required_message(surface: str) -> str:
    return f"{surface} requires a maintained facade setup target; raw runtime setup is outside this contract."


def apply_runtime_world_layout_request_maintained(setup_target: Any, request: Any) -> Any:
    if (
        hasattr(setup_target, "world_raw_quarantine")
        or hasattr(setup_target, "world")
        or not hasattr(setup_target, "apply_world_layout")
    ):
        raise RuntimeError(
            _maintained_setup_target_required_message(
                "apply_runtime_world_layout_request_maintained"
            )
        )
    result = setup_target.apply_world_layout(request)
    if hasattr(result, "entity_ids") and hasattr(result, "world_index"):
        return result
    raise RuntimeError(
        "apply_runtime_world_layout_request_maintained requires maintained RuntimeWorldLayoutResult bindings"
    )


def apply_world_setup_request_maintained(setup_target: Any, request: Any) -> list[int]:
    raw_runtime_shaped = (
        hasattr(setup_target, "world_raw_quarantine")
        or hasattr(setup_target, "world")
    ) and not hasattr(setup_target, "facade")
    if request is None or raw_runtime_shaped or not hasattr(setup_target, "apply_world_setup"):
        raise RuntimeError(
            _maintained_setup_target_required_message("apply_world_setup_request_maintained")
        )
    return extract_batch_world_setup_entity_ids(setup_target.apply_world_setup(request))


def apply_world_setup_payload_maintained(
    setup_target: Any,
    *,
    seeds: list[int],
    terrain_assignments: list[Any],
    wind_assignments: list[Any],
    zones: list[Any],
    spawn_requests: list[Any],
    time_steps: list[float],
    sun_assignments: list[Any] | None = None,
    geodetic_anchor_assignments: list[Any] | None = None,
    maritime_assignments: list[Any] | None = None,
) -> list[int]:
    normalized_terrain_assignments, _ = normalize_world_setup_terrain_assignments(
        terrain_assignments,
        world_count=len(seeds),
    )
    request = build_batch_world_setup_request(
        seeds=seeds,
        terrain_assignments=normalized_terrain_assignments,
        wind_assignments=wind_assignments,
        zones=zones,
        spawn_requests=spawn_requests,
        time_steps=time_steps,
        sun_assignments=sun_assignments,
        geodetic_anchor_assignments=geodetic_anchor_assignments,
        maritime_assignments=maritime_assignments,
    )
    return apply_world_setup_request_maintained(setup_target, request)


__all__ = [
    "admit_compiled_unit_catalog",
    "admit_compiled_terrain",
    "apply_runtime_world_layout_request_maintained",
    "apply_world_setup_payload_maintained",
    "apply_world_setup_request_maintained",
    "build_batch_world_setup_request",
    "build_runtime_world_layout_request",
    "extract_batch_world_setup_entity_ids",
    "extract_runtime_world_layout_entity_ids",
    "normalize_world_setup_terrain_assignments",
]
