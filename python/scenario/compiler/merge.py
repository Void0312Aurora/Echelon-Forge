from __future__ import annotations

import json
import os
from typing import Any, Mapping

from echelon_forge_sdk.composition.declarations import ContentPin, Declaration, DeclarationIndex, DeclarationKey
from echelon_forge_sdk.composition.references import BoundReference, ExplicitReference, register_bound

from .clone import _clone_scenario_value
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

    if "entities" in prefab:
        current_entities = target.get("entities", [])
        if not isinstance(current_entities, list):
            current_entities = []
        current_entities.extend(_clone_scenario_value(prefab["entities"]))
        target["entities"] = current_entities


def _require_prebound_prefab_ref(value: object) -> str:
    """Selected profile uses literal relative reference labels, never paths."""
    if (
        type(value) is not str or not value or value.strip() != value
        or "\\" in value or "\0" in value or ":" in value
        or any(part in ("", ".", "..") for part in value.split("/"))
    ):
        raise ValueError("selected prefab requires an exact relative reference without aliases")
    try:
        value.encode("utf-8")
    except UnicodeEncodeError as error:
        raise ValueError("selected prefab reference must be valid UTF-8 text") from error
    return value


def _compile_merged_scenario_data(
    raw_scenario_data: dict[str, Any],
    *,
    project_root: str,
    prebound_prefabs: Mapping[str, tuple[ContentPin, dict[str, Any]]] | None = None,
) -> tuple[dict[str, Any], tuple[BoundReference, ...], tuple[str, ...]]:
    merged = _clone_scenario_value(raw_scenario_data)
    # Expanded output is valid compiler input. Keep provenance in the compiled
    # dependency list, while consuming the directives that materialized it.
    imports = merged.pop("imports", None)
    sources = DeclarationIndex()
    imported_occurrences: list[BoundReference] = []
    warnings: list[str] = []
    if prebound_prefabs is not None:
        # This is a separate exact selected ingress, not a filesystem search,
        # loader callback or an alias-normalizing variant of legacy paths.
        for ref in prebound_prefabs:
            _require_prebound_prefab_ref(ref)
        if not isinstance(imports, list) or not imports or not prebound_prefabs:
            raise ValueError("selected prefab compile requires explicit nonempty imports")

    if isinstance(imports, list):
        for ordinal, imp in enumerate(imports):
            if prebound_prefabs is None:
                if not isinstance(imp, dict):
                    continue
                rel_path = imp.get("file")
                if not rel_path:
                    continue
                source_ref = os.path.abspath(os.path.join(project_root, str(rel_path)))
                content_pin = None
                if not os.path.exists(source_ref):
                    raise FileNotFoundError(f"Scenario import file not found: {source_ref}")
            else:
                if not isinstance(imp, dict) or set(imp) != {"file"}:
                    raise ValueError("selected prefab import requires exactly one file reference")
                source_ref = _require_prebound_prefab_ref(imp["file"])
                if source_ref not in prebound_prefabs:
                    raise ValueError(f"unbound selected prefab reference: {source_ref}")
                content_pin, _ = prebound_prefabs[source_ref]
            source_key = DeclarationKey("scenario.prefab-source", source_ref)

            # Source identity and occurrence identity differ. The legacy path
            # loads each occurrence; selected occurrences bind the same explicit
            # source pin instead. Both validate and merge each occurrence.
            if sources.find(source_key) is None:
                sources.register(Declaration(source_key, "prefab", source_ref, content_pin=content_pin))
            occurrence = DeclarationKey("scenario.prefab-occurrence", str(ordinal))
            bound = register_bound(
                sources,
                Declaration(occurrence, "import", source_ref, ordinal),
                (ExplicitReference(occurrence, "source", source_key, "prefab", expected_content_pin=content_pin),),
            ).references[0]
            source_ref = bound.target.key.local_id

            if prebound_prefabs is None:
                with open(source_ref, "r", encoding="utf-8") as handle:
                    prefab = json.load(handle)
            else:
                _, prefab = prebound_prefabs[source_ref]
            if not isinstance(prefab, dict):
                raise ValueError(
                    f"Imported scenario prefab must contain a JSON object: {source_ref}"
                )
            if prebound_prefabs is not None and ("imports" in prefab or "groups" in prefab):
                raise ValueError("selected prefab must not contain nested imports or groups")
            validate_scenario_compiler_shape(
                prefab,
                source_path=source_ref,
                context="imported scenario prefab",
            )

            _merge_prefab_data(merged, prefab)
            imported_occurrences.append(bound)

    if prebound_prefabs is not None:
        used = {occurrence.target.key.local_id for occurrence in imported_occurrences}
        if used != set(prebound_prefabs):
            raise ValueError("unused selected prefab reference")
    return merged, tuple(imported_occurrences), tuple(warnings)


__all__ = [
    "_merge_prefab_data",
    "_compile_merged_scenario_data",
]
