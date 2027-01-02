from __future__ import annotations

import atexit
import hashlib
import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

from python.composition.identity import encode_codepoint_finite_json_bytes

from .clone import (
    _clone_runtime_context_scenario_data,
    _clone_runtime_scenario_data,
    _clone_scenario_value,
)
from .common import _mtime_ns, REPO_ROOT
from .dependency_facts import (
    ScenarioDependencyFact,
    dependency_digest,
    dependency_fact_matches_current_bytes,
    semantic_json_digest,
)
from .group_composition import expand_group_composition
from .layout_template import _compile_world_layout_template, _extract_ils_beacons
from .merge import _compile_merged_scenario_data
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
from .world_resource import ingest_selected_world_bundle, scenario_data_from_world_bundle
from .waypoint_cache import (
    _compile_normalized_waypoint_templates,
    _compile_waypoint_template_route_ref_ids,
    _normalize_runtime_mission_command,
    materialize_runtime_waypoint_cache,
)
from ..environment_substrate.scenario_ingestion import (
    ingest_projection_setup_payloads_into_scenario,
)
from ..world_resources import CompiledWorldBundle
from ..unit_catalog_resource import SelectedUnitCatalog
from ..environment_substrate.terrain_resource import SelectedTerrainResource, validate_terrain_scenario_context


@dataclass(frozen=True)
class ScenarioDependency:
    """Owner observation of one source occurrence or existence prerequisite."""

    path: str
    role: Literal["source", "import", "resource", "existence"]
    mtime_ns: int | None = None

    def __post_init__(self) -> None:
        if self.role not in ("source", "import", "resource", "existence"):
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
    semantic_dependency_facts: tuple[ScenarioDependencyFact, ...] = ()
    unit_catalog: SelectedUnitCatalog | None = None
    terrain_resource: SelectedTerrainResource | None = None
    _template_digest: str = field(default="", repr=False, compare=False)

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

    def is_fresh(self, *, require_exact_resources: bool = False) -> bool:
        """Check v1 dependency freshness, plus exact World pins for new selections."""
        if self.semantic_digest:
            try:
                if _scenario_semantic_digest(self.merged_scenario_data) != self.semantic_digest:
                    return False
                if self.runtime_metadata.template_digest() != self._template_digest:
                    return False
            except (AttributeError, TypeError, ValueError, RecursionError):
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
        # Mtime is an invalidation hint, not the retained product's content
        # identity.  Verify every owner-read occurrence against its captured
        # semantic/raw fact so a same-mtime replacement cannot be projected as
        # the previously compiled product.  Repeated imports are intentionally
        # checked independently at the fact list above, even when they point
        # at the same canonical source path.
        if any(
            not dependency_fact_matches_current_bytes(fact, require_exact_resources=require_exact_resources)
            for fact in self.semantic_dependency_facts
        ):
            return False
        return True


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
        if cached is not None and cached.is_fresh(require_exact_resources=True):
            return cached

        compiled = cls._compile_from_path(abs_path)
        cls._path_cache[abs_path] = compiled
        return compiled

    @classmethod
    def compile_data(cls, scenario_data: dict[str, Any], *, source_path: str | None = None) -> CompiledScenario:
        if not isinstance(scenario_data, dict):
            raise TypeError("scenario_data must be a dict")
        # Detach caller-owned data before validation and compilation. A
        # diagnostic source_path is retained for existing callers, but it is
        # not treated as proof that this in-memory payload came from that file.
        snapshot = _clone_scenario_value(scenario_data)
        return cls._compile_from_data(
            snapshot,
            source_path=os.path.abspath(source_path) if source_path else "<inline>",
        )

    @classmethod
    def _compile_from_path(cls, abs_path: str) -> CompiledScenario:
        canonical_path = str(Path(abs_path).resolve())
        with open(canonical_path, "rb") as handle:
            raw_bytes = handle.read()
        raw = json.loads(raw_bytes.decode("utf-8"))
        if not isinstance(raw, dict):
            raise ValueError(f"Scenario file must contain a JSON object: {abs_path}")
        content_digest, digest_profile = dependency_digest(canonical_path, raw_bytes, raw)
        return cls._compile_from_data(
            raw,
            source_path=abs_path,
            source_dependency_fact=ScenarioDependencyFact(
                abs_path,
                "source",
                content_digest,
                digest_profile,
                canonical_path,
                semantic_json_digest(raw),
            ),
        )

    @classmethod
    def _compile_from_data(
        cls,
        raw_scenario_data: dict[str, Any],
        *,
        source_path: str,
        source_dependency_fact: ScenarioDependencyFact | None = None,
    ) -> CompiledScenario:
        validate_scenario_compiler_shape(
            raw_scenario_data,
            source_path=source_path,
        )
        (
            merged,
            imported_occurrences,
            warnings,
            imported_dependency_facts,
        ) = _compile_merged_scenario_data(
            raw_scenario_data,
            project_root=REPO_ROOT,
            source_canonical_path=(source_dependency_fact.canonical_path if source_dependency_fact else None),
        )
        merged, resource_reads = ingest_selected_world_bundle(merged, project_root=REPO_ROOT)
        unit_catalog = (SelectedUnitCatalog.from_metadata(merged["unit_catalog_resource"])
                         if "unit_catalog_resource" in merged else None)
        terrain_resource = (SelectedTerrainResource.from_metadata(merged["terrain_resource"])
                            if "terrain_resource" in merged else None)
        if terrain_resource is not None:
            validate_terrain_scenario_context(merged.get("environment", {}))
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
        merged = _expand_scenario_groups(merged, dependency_existence_paths=dependency_existence_paths)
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
        semantic_dependency_facts: list[ScenarioDependencyFact] = list(imported_dependency_facts)
        if source_path != "<inline>":
            dependencies.append(ScenarioDependency(source_path, "source", _mtime_ns(source_path)))
            if source_dependency_fact is not None:
                if source_dependency_fact.path != source_path or source_dependency_fact.role != "source":
                    raise ValueError("source dependency fact does not match compiled source")
                semantic_dependency_facts.insert(0, source_dependency_fact)
        for occurrence in imported_occurrences:
            path = occurrence.target.key.local_id
            dependencies.append(ScenarioDependency(path, "import", _mtime_ns(path)))
        for path, snapshot in resource_reads:
            dependencies.append(ScenarioDependency(path, "resource", _mtime_ns(path)))
            # World payloads may now be opaque raster bytes, even under a .json
            # locator. Retain existing semantic JSON facts for actual JSON and
            # exact raw facts for binary; never decode a raster as a descriptor.
            try:
                value = json.loads(snapshot.data)
            except (ValueError, UnicodeDecodeError):
                digest, profile = snapshot.sha256, "raw_bytes"
            else:
                digest, profile = dependency_digest(str(snapshot.path), snapshot.data, value)
            semantic_dependency_facts.append(ScenarioDependencyFact(
                path, "resource", digest, profile, str(snapshot.path),
                resource_sha256=snapshot.sha256,
            ))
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
            _template_digest=runtime_metadata.template_digest(),
            dependencies=tuple(dependencies),
            warnings=warnings,
            zone_count=len(zones),
            entity_count=len(entities),
            semantic_digest=_scenario_semantic_digest(merged),
            semantic_dependency_facts=tuple(semantic_dependency_facts),
            unit_catalog=unit_catalog,
            terrain_resource=terrain_resource,
        )


def compile_world_bundle_scenario(
    bundle: CompiledWorldBundle,
    *,
    scenario_data: dict[str, Any] | None = None,
    source_path: str | None = None,
) -> CompiledScenario:
    """Run ordinary ScenarioCompiler admission for one exact bundle instance."""
    data = scenario_data_from_world_bundle(bundle, scenario_data=scenario_data)
    return ScenarioCompiler.compile_data(data, source_path=source_path)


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
    "ScenarioDependency",
    "ScenarioDependencyFact",
    "ScenarioCompiler",
    "compile_world_bundle_scenario",
]
