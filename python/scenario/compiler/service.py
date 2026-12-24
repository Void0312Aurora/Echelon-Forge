from __future__ import annotations

import atexit
import hashlib
import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, Mapping

from echelon_forge_sdk.composition.identity import encode_codepoint_finite_json_bytes
from echelon_forge_sdk.composition.references import BoundReference
from echelon_forge_sdk.contracts.consumer_bytes import PinnedByteSelection

from .clone import (
    _clone_runtime_context_scenario_data,
    _clone_runtime_scenario_data,
    _clone_scenario_value,
)
from .common import _mtime_ns, REPO_ROOT
from .group_composition import expand_group_composition
from .layout_template import _compile_world_layout_template, _extract_ils_beacons
from .merge import _compile_merged_scenario_data
from .prebound import decode_prebound_json
from .reward_metadata import (
    _build_approach_reward_config,
    _build_lnav_runtime_config,
    _build_objective_shaping_config,
    _build_safety_reward_config,
    _build_waypoint_mode_reward_config,
    _compile_conditional_objectives,
    ApproachRewardConfig,
    CompiledScenarioRuntimeMetadata,
    CompiledWorldLayoutTemplate,
    LNavRuntimeConfig,
    SafetyRewardConfig,
    WaypointModeRewardConfig,
)
from .validation import validate_scenario_compiler_shape
from .waypoint_cache import (
    _compile_normalized_waypoint_templates,
    _compile_waypoint_template_route_ref_ids,
    _normalize_runtime_mission_command,
    materialize_runtime_waypoint_cache,
)
from ..environment_substrate.scenario_ingestion import (
    ingest_projection_setup_payloads_into_scenario,
)


@dataclass(frozen=True)
class ScenarioDependency:
    """Owner observation of one source occurrence or existence prerequisite."""

    path: str
    role: Literal["source", "import", "existence"]
    mtime_ns: int | None = None

    def __post_init__(self) -> None:
        if self.role not in ("source", "import", "existence"):
            raise ValueError("unknown scenario dependency role")
        if self.role == "existence":
            if self.mtime_ns is not None:
                raise ValueError("existence prerequisites must not carry a timestamp")
        elif isinstance(self.mtime_ns, bool) or not isinstance(self.mtime_ns, int):
            raise ValueError("semantic dependency observations require an integer timestamp")


@dataclass(frozen=True)
class CompiledScenario:
    source_path: str
    scenario_name: str
    merged_scenario_data: dict[str, Any]
    runtime_metadata: CompiledScenarioRuntimeMetadata
    dependencies: tuple[ScenarioDependency, ...]
    warnings: tuple[str, ...]
    zone_count: int
    entity_count: int
    semantic_digest: str = ""

    @property
    def imported_files(self) -> tuple[str, ...]:
        return tuple(row.path for row in self.dependencies if row.role == "import")

    @property
    def dependency_mtimes_ns(self) -> tuple[tuple[str, int], ...]:
        return tuple(
            (row.path, row.mtime_ns)
            for row in self.dependencies
            if row.mtime_ns is not None
        )

    @property
    def dependency_existence_paths(self) -> tuple[str, ...]:
        return tuple(row.path for row in self.dependencies if row.role == "existence")

    def instantiate(self) -> dict[str, Any]:
        return _clone_scenario_value(self.merged_scenario_data)

    def instantiate_runtime(self) -> dict[str, Any]:
        return _clone_runtime_scenario_data(self.merged_scenario_data)

    def instantiate_runtime_context(self) -> dict[str, Any]:
        return _clone_runtime_context_scenario_data(self.merged_scenario_data)

    def is_fresh(self) -> bool:
        if self.semantic_digest:
            try:
                if _scenario_semantic_digest(self.merged_scenario_data) != self.semantic_digest:
                    return False
            except (TypeError, ValueError):
                return False
        # Group OOB references are provenance prerequisites, not imported
        # semantic content. Revalidate existence without hashing their contents.
        if any(not Path(path).is_file() for path in self.dependency_existence_paths):
            return False
        for path, expected_mtime_ns in self.dependency_mtimes_ns:
            try:
                if _mtime_ns(path) != int(expected_mtime_ns):
                    return False
            except OSError:
                return False
        return True


@dataclass(frozen=True)
class PreboundScenarioCompilation:
    """Actual selected compile product and each bound authored prefab occurrence.

    Occurrences are literal selected source references, not filesystem paths,
    mtime observations, general dependency closure or runtime authority.
    """

    product: CompiledScenario
    source_selection: PinnedByteSelection
    import_occurrences: tuple[BoundReference, ...]


def _scenario_semantic_digest(data: dict[str, Any]) -> str:
    return hashlib.sha256(
        encode_codepoint_finite_json_bytes(data)
    ).hexdigest()


def _expand_scenario_groups(
    merged: dict[str, Any], *, dependency_existence_paths: list[str]
) -> dict[str, Any]:
    """Expand a ``groups`` block into plain entities and ``meta.csg`` (CSG S0-D).

    ``groups`` is popped so a recompile of ``instantiate()`` output cannot expand
    twice; the merged shape check that follows catches name collisions between
    hand-written and generated entities.
    """
    if "groups" not in merged:
        return merged
    entities, csg_meta = expand_group_composition(merged, project_root=REPO_ROOT)
    dependency_existence_paths.extend(
        str((Path(REPO_ROOT) / group["oob_ref"].split("#", 1)[0]).resolve())
        for group in merged.get("groups") or []
    )
    expanded = dict(merged)
    expanded.pop("groups")
    expanded["entities"] = list(expanded.get("entities", [])) + entities
    meta = dict(expanded.get("meta", {})) if isinstance(expanded.get("meta"), dict) else {}
    reserved = meta.get("csg", {}).get("reserved") if isinstance(meta.get("csg"), dict) else None
    if reserved is not None:
        csg_meta["reserved"] = reserved
    meta["csg"] = csg_meta
    expanded["meta"] = meta
    return expanded


class ScenarioCompiler:
    _path_cache: dict[str, CompiledScenario] = {}

    @classmethod
    def clear_cache(cls) -> None:
        cls._path_cache.clear()

    @classmethod
    def compile_path(cls, source_path: str) -> CompiledScenario:
        abs_path = os.path.abspath(source_path)
        cached = cls._path_cache.get(abs_path)
        if cached is not None and cached.is_fresh():
            return cached

        compiled = cls._compile_from_path(abs_path)
        cls._path_cache[abs_path] = compiled
        return compiled

    @classmethod
    def compile_data(cls, scenario_data: dict[str, Any], *, source_path: str | None = None) -> CompiledScenario:
        if not isinstance(scenario_data, dict):
            raise TypeError("scenario_data must be a dict")
        return cls._compile_from_data(
            scenario_data,
            source_path=os.path.abspath(source_path) if source_path else "<inline>",
        )

    @classmethod
    def compile_prebound_sources(
        cls,
        source: bytes,
        *,
        source_selection: PinnedByteSelection,
        prefabs: Mapping[str, tuple[PinnedByteSelection, bytes]],
        max_import_occurrences: int,
    ) -> PreboundScenarioCompilation:
        """Compile selected exact prefab bytes without any path loading.

        The owner verifies source and prefab pin/size before decoding, admits a
        complete explicit set of currently supported top-level prefab refs and
        reports actual bound occurrences with their independent raw content pins.
        There is no fallback, alias resolution, path cache, recursive import or
        group expansion. Legacy file paths retain their original mtime semantics.
        Trusted callers separately bound input byte sizes before invoking this
        method; occurrence count bounds repeated merging, not compiler CPU/memory.
        """
        if type(max_import_occurrences) is not int or max_import_occurrences <= 0:
            raise ValueError("positive selected import occurrence limit required")
        raw = decode_prebound_json(source, source_selection, label="selected scenario source")
        validate_scenario_compiler_shape(raw, source_path="<inline>")
        if "groups" in raw:
            raise ValueError("prebound prefab compile does not admit group dependencies")
        if len(raw.get("imports", [])) > max_import_occurrences:
            raise ValueError("selected prefab import occurrence limit exceeded")
        if not isinstance(prefabs, Mapping):
            raise TypeError("prebound prefabs require an exact reference map")
        if len(prefabs) > max_import_occurrences:
            raise ValueError("selected prefab input count exceeds local occurrence limit")
        decoded = {}
        for ref, (selection, data) in prefabs.items():
            prefab = decode_prebound_json(data, selection, label="selected prefab")
            decoded[ref] = (selection.pin, prefab)
        merged, occurrences, warnings = _compile_merged_scenario_data(
            raw, project_root=REPO_ROOT, prebound_prefabs=decoded,
        )
        product = cls._compile_merged_product(
            merged,
            source_path="<inline>",
            imported_occurrences=(),
            warnings=warnings,
            allow_group_dependencies=False,
        )
        return PreboundScenarioCompilation(product, source_selection, occurrences)

    @classmethod
    def _compile_from_path(cls, abs_path: str) -> CompiledScenario:
        with open(abs_path, "r", encoding="utf-8") as handle:
            raw = json.load(handle)
        if not isinstance(raw, dict):
            raise ValueError(f"Scenario file must contain a JSON object: {abs_path}")
        return cls._compile_from_data(raw, source_path=abs_path)

    @classmethod
    def _compile_from_data(cls, raw_scenario_data: dict[str, Any], *, source_path: str) -> CompiledScenario:
        validate_scenario_compiler_shape(
            raw_scenario_data,
            source_path=source_path,
        )
        merged, imported_occurrences, warnings = _compile_merged_scenario_data(
            raw_scenario_data,
            project_root=REPO_ROOT,
        )
        return cls._compile_merged_product(
            merged, source_path=source_path, imported_occurrences=imported_occurrences,
            warnings=warnings,
        )

    @classmethod
    def _compile_merged_product(
        cls,
        merged: dict[str, Any],
        *,
        source_path: str,
        imported_occurrences: tuple[BoundReference, ...],
        warnings: tuple[str, ...],
        allow_group_dependencies: bool = True,
    ) -> CompiledScenario:
        ingestion = ingest_projection_setup_payloads_into_scenario(merged)
        if not ingestion.valid:
            message = ingestion.errors[0] if ingestion.errors else ingestion.rejection_reason
            raise ValueError(
                f"environment substrate projection ingestion failed "
                f"({ingestion.rejection_reason}): {message}"
            )
        if ingestion.scenario_data is not None:
            merged = ingestion.scenario_data
        dependency_existence_paths: list[str] = []
        if allow_group_dependencies:
            merged = _expand_scenario_groups(merged, dependency_existence_paths=dependency_existence_paths)
        elif "groups" in merged:
            raise ValueError("prebound prefab compile does not admit group dependencies")
        validate_scenario_compiler_shape(
            merged,
            source_path=source_path,
            context="merged scenario",
        )
        for line in warnings:
            print(line)

        env_cfg = merged.get("environment", {})
        zones = env_cfg.get("zones", [])
        entities = merged.get("entities", [])
        rewards_cfg = merged.get("rewards", {})
        task_cfg = merged.get("task_order", {})
        mission_cmd_template = _normalize_runtime_mission_command(merged.get("mission_command", {}), task_cfg)
        normalized_route_waypoints = materialize_runtime_waypoint_cache(mission_cmd_template)
        normalized_waypoint_templates = _compile_normalized_waypoint_templates(mission_cmd_template)
        compiled_conditional_objectives = _compile_conditional_objectives(merged.get("objectives", []))
        runtime_metadata = CompiledScenarioRuntimeMetadata(
            mission_command_template=mission_cmd_template,
            rewards_config=_clone_scenario_value(rewards_cfg),
            meta_config=_clone_scenario_value(merged.get("meta", {})) if isinstance(merged.get("meta", {}), dict) else {},
            normalized_route_waypoints=tuple(_clone_scenario_value(normalized_route_waypoints)),
            normalized_waypoint_templates=normalized_waypoint_templates,
            waypoint_template_route_ref_ids=_compile_waypoint_template_route_ref_ids(normalized_waypoint_templates),
            compiled_conditional_objectives=compiled_conditional_objectives,
            objective_shaping_cfg=_build_objective_shaping_config(
                rewards_cfg,
                required=bool(compiled_conditional_objectives),
            ),
            ils_beacon_templates=tuple(_clone_scenario_value(_extract_ils_beacons(env_cfg))),
            waypoint_mode_configs={
                "flyby": _build_waypoint_mode_reward_config(rewards_cfg, mode="flyby"),
                "flyover": _build_waypoint_mode_reward_config(rewards_cfg, mode="flyover"),
            },
            approach_reward_config=_build_approach_reward_config(rewards_cfg),
            safety_reward_config=_build_safety_reward_config(rewards_cfg),
            lnav_config=_build_lnav_runtime_config(mission_cmd_template),
            layout_template=_compile_world_layout_template(merged),
        )

        # Timestamp observation stays in the original post-compilation phase,
        # independently for every occurrence, including repeated source paths.
        dependencies: list[ScenarioDependency] = []
        if source_path != "<inline>":
            dependencies.append(ScenarioDependency(source_path, "source", _mtime_ns(source_path)))
        for occurrence in imported_occurrences:
            path = occurrence.target.key.local_id
            dependencies.append(ScenarioDependency(path, "import", _mtime_ns(path)))
        dependencies.extend(
            ScenarioDependency(path, "existence")
            for path in dict.fromkeys(dependency_existence_paths)
        )

        scenario_name = str(merged.get("scenario_name", os.path.basename(source_path))).strip() or os.path.basename(source_path)
        return CompiledScenario(
            source_path=source_path,
            scenario_name=scenario_name,
            merged_scenario_data=merged,
            runtime_metadata=runtime_metadata,
            dependencies=tuple(dependencies),
            warnings=warnings,
            zone_count=len(zones),
            entity_count=len(entities),
            semantic_digest=_scenario_semantic_digest(merged),
        )


# Cached compiled metadata may own nanobind-backed runtime DTOs.  Release the
# cache while extension types are still alive instead of relying on arbitrary
# interpreter module-destruction order.
atexit.register(ScenarioCompiler.clear_cache)


__all__ = [
    "WaypointModeRewardConfig",
    "ApproachRewardConfig",
    "SafetyRewardConfig",
    "LNavRuntimeConfig",
    "CompiledWorldLayoutTemplate",
    "CompiledScenarioRuntimeMetadata",
    "CompiledScenario",
    "PreboundScenarioCompilation",
    "ScenarioDependency",
    "ScenarioCompiler",
]
