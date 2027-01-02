from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from python.composition.declarations import Declaration, DeclarationIndex, DeclarationKey
from python.composition.references import BoundReference, ExplicitReference, register_bound

from .clone import _clone_scenario_value
from .dependency_facts import ScenarioDependencyFact, dependency_digest
from .validation import validate_scenario_compiler_shape


def _merge_prefab_data(target: dict[str, Any], prefab: dict[str, Any]) -> None:
    if "zones" in prefab:
        if "environment" not in target or not isinstance(target.get("environment"), dict):
            target["environment"] = {}
        current_zones = target["environment"].get("zones", [])
        if not isinstance(current_zones, list):
            current_zones = []
        current_zones.extend(_clone_scenario_value(prefab["zones"]))
        target["environment"]["zones"] = current_zones

    # Keep authored groups intact until the existing group owner expands the
    # complete selection. Its duplicate/frame/source and generated-name checks
    # must see root, imported and retained World-prefab occurrences together.
    for field in ("entities", "groups"):
        if field in prefab:
            current = target.get(field, [])
            if not isinstance(current, list):
                current = []
            current.extend(_clone_scenario_value(prefab[field]))
            target[field] = current


def _compile_merged_scenario_data(
    raw_scenario_data: dict[str, Any],
    *,
    project_root: str,
    source_canonical_path: str | None = None,
) -> tuple[
    dict[str, Any],
    tuple[BoundReference, ...],
    tuple[str, ...],
    tuple[ScenarioDependencyFact, ...],
]:
    merged = _clone_scenario_value(raw_scenario_data)
    # Expanded output is valid compiler input. Keep provenance in the compiled
    # dependency list, while consuming the directives that materialized it.
    imports = merged.pop("imports", None)
    sources = DeclarationIndex()
    imported_occurrences: list[BoundReference] = []
    semantic_dependency_facts: list[ScenarioDependencyFact] = []
    warnings: list[str] = []

    # Iterative preorder expansion preserves each declared occurrence, including
    # shared leaves. Only an active canonical ancestor is a cycle. Locators at
    # every level keep the existing project-root-relative interpretation.
    active_paths = {os.path.normcase(source_canonical_path)} if source_canonical_path else set()
    frames = [(iter(enumerate(imports or ())), source_canonical_path, ())]
    while frames:
        entries, parent_path, parent_occurrence = frames[-1]
        try:
            ordinal, imp = next(entries)
        except StopIteration:
            frames.pop()
            if parent_path:
                active_paths.remove(os.path.normcase(parent_path))
        else:
            if not isinstance(imp, dict):
                continue
            rel_path = imp.get("file")
            if not rel_path:
                continue

            full_path = os.path.abspath(os.path.join(project_root, str(rel_path)))
            source_key = DeclarationKey("scenario.prefab-source", full_path)
            if not os.path.exists(full_path):
                raise FileNotFoundError(f"Scenario import file not found: {full_path}")

            # Source identity and occurrence identity differ. Reuse source
            # metadata, never its payload: every occurrence reads and validates.
            if sources.find(source_key) is None:
                sources.register(Declaration(source_key, "prefab", full_path))
            occurrence_path = (*parent_occurrence, ordinal)
            occurrence = DeclarationKey("scenario.prefab-occurrence", ".".join(map(str, occurrence_path)))
            bound = register_bound(
                sources,
                Declaration(occurrence, "import", full_path, ordinal),
                (ExplicitReference(occurrence, "source", source_key, "prefab"),),
            ).references[0]
            full_path = bound.target.key.local_id

            canonical_path = str(Path(full_path).resolve())
            canonical_key = os.path.normcase(canonical_path)
            if canonical_key in active_paths:
                chain = [path for _entries, path, _occurrence in frames if path]
                raise ValueError("scenario.prefab.import_cycle: " + " -> ".join([*chain, canonical_path]))
            with open(canonical_path, "rb") as handle:
                raw_prefab = handle.read()
            prefab = json.loads(raw_prefab.decode("utf-8"))
            if not isinstance(prefab, dict):
                raise ValueError(
                    f"Imported scenario prefab must contain a JSON object: {full_path}"
                )
            validate_scenario_compiler_shape(
                prefab,
                source_path=full_path,
                context="imported scenario prefab",
            )

            _merge_prefab_data(merged, prefab)
            imported_occurrences.append(bound)
            content_digest, digest_profile = dependency_digest(canonical_path, raw_prefab, prefab)
            semantic_dependency_facts.append(
                ScenarioDependencyFact(
                    full_path,
                    "import",
                    content_digest,
                    digest_profile,
                    canonical_path,
                )
            )
            active_paths.add(canonical_key)
            frames.append((iter(enumerate(prefab.get("imports", ()))), canonical_path, occurrence_path))

    return (
        merged,
        tuple(imported_occurrences),
        tuple(warnings),
        tuple(semantic_dependency_facts),
    )


__all__ = [
    "_merge_prefab_data",
    "_compile_merged_scenario_data",
]
