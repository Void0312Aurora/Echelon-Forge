from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Iterable

from examples.viz.app.presentation_assets import LoadedAssetRegistry, asset_url, select_visual_resource
from python.composition.byte_facts import read_raw_file_snapshot
from python.composition.declarations import ContentPin
from python.composition.identity import reject_duplicate_json_pairs

REPO_ROOT = Path(__file__).resolve().parents[3]

DEFAULT_ASSET_REGISTRY_PATH = "examples/viz/assets/registry/default.json"
DEFAULT_ASSET_REGISTRY_ROOTS = ("examples/viz/assets/registry",)
# The shipped selection belongs to the application, not the candidate registry.
DEFAULT_ASSET_REGISTRY_PIN = ContentPin(
    "raw-file-sha256.v1", "86c78150ff72cc83bfc8a09b5a047d2163cc86607f551f310a51927a77de8c15",
)


def parse_registry_pin(value: object) -> ContentPin:
    if (not isinstance(value, dict) or set(value) != {"profile", "digest"}
            or value["profile"] != "raw-file-sha256.v1"
            or not isinstance(value["digest"], str) or not re.fullmatch("[0-9a-f]{64}", value["digest"])):
        raise ValueError("viz.presentation.invalid_registry_pin")
    return ContentPin(**value)


def _to_rel_if_possible(path: str) -> str:
    abs_path = os.path.abspath(path)
    cwd = os.path.abspath(os.getcwd())
    try:
        rel = os.path.relpath(abs_path, cwd)
    except ValueError:
        return abs_path
    if rel.startswith(".."):
        return abs_path
    return rel


def _registry_locator(abs_path: str) -> str:
    """Return the one spelling of a registry that lists, loads and selects it.

    Shipped registries keep their repository-relative name, which the loader
    resolves from the repository. Every other registry is named by its absolute
    path, so the working directory never decides which file a locator means.
    """
    path = Path(os.path.abspath(abs_path))
    for root in DEFAULT_ASSET_REGISTRY_ROOTS:
        if path.is_relative_to(REPO_ROOT / root):
            return path.relative_to(REPO_ROOT).as_posix()
    return str(path)


def _resolve_registry_path(path: str | None = None, *, owner_root: Path | None = None) -> str:
    ref = str(path or DEFAULT_ASSET_REGISTRY_PATH).strip()
    if not ref:
        ref = DEFAULT_ASSET_REGISTRY_PATH
    if os.path.isabs(ref):
        return ref
    if owner_root is not None:
        # A profile-selected locator has an explicit owner; never fall back to
        # CWD and silently substitute a different registry/resource mode.
        return str((owner_root / ref).resolve())
    if path is None or ref.startswith("examples/viz/assets/registry/"):
        return str(REPO_ROOT / ref)
    direct = os.path.abspath(ref)
    if os.path.isfile(direct):
        return direct
    for root in DEFAULT_ASSET_REGISTRY_ROOTS:
        abs_root = str(REPO_ROOT / root)
        candidate = os.path.join(abs_root, ref)
        if os.path.isfile(candidate):
            return candidate
        if not ref.endswith(".json"):
            candidate_json = os.path.join(abs_root, f"{ref}.json")
            if os.path.isfile(candidate_json):
                return candidate_json
    return direct


def list_asset_registries(roots: Iterable[str] | None = None) -> list[dict]:
    found: list[dict] = []
    # Shipped roots belong to the repository; only explicit custom roots may be
    # given relative to the working directory.
    search_roots = (REPO_ROOT / root for root in DEFAULT_ASSET_REGISTRY_ROOTS) if roots is None else roots
    for root in search_roots:
        abs_root = os.path.abspath(root)
        if not os.path.isdir(abs_root):
            continue
        for current_root, _dirs, files in os.walk(abs_root):
            for filename in sorted(files):
                if not filename.endswith(".json"):
                    continue
                if filename.endswith(".presentation-resource.json"):
                    continue
                abs_path = os.path.join(current_root, filename)
                try:
                    with open(abs_path, "r", encoding="utf-8") as handle:
                        data = json.load(handle, object_pairs_hook=reject_duplicate_json_pairs)
                    if not isinstance(data, dict):
                        raise ValueError("registry root is not a JSON object")
                    found.append(
                        {
                            "path": _registry_locator(abs_path),
                            "name": str(data.get("name") or os.path.splitext(filename)[0]).strip(),
                            "description": str(data.get("description") or "").strip(),
                            "valid": True,
                        }
                    )
                except Exception as exc:
                    found.append(
                        {
                            "path": _registry_locator(abs_path),
                            "name": os.path.splitext(filename)[0],
                            "description": f"INVALID REGISTRY: {exc}",
                            "valid": False,
                        }
                    )
    found.sort(key=lambda item: (not bool(item.get("valid", True)), str(item.get("name", "")).lower(), str(item.get("path", ""))))
    return found


def _resolve_asset_path(value: str | None, *, registry_dir: str) -> str | None:
    text = str(value or "").strip()
    if not text:
        return None
    if text.startswith("/static/"):
        return text
    if os.path.isabs(text):
        return _to_rel_if_possible(text) if os.path.exists(text) else text

    direct = os.path.abspath(text)
    if os.path.exists(direct):
        return _to_rel_if_possible(direct)

    via_registry = os.path.abspath(os.path.join(registry_dir, text))
    if os.path.exists(via_registry):
        return _to_rel_if_possible(via_registry)

    return text


def _normalize_entry(raw: dict, *, registry_dir: str, preview: bool) -> dict:
    match = raw.get("match", {}) if isinstance(raw.get("match"), dict) else {}
    visual = raw.get("visual", {}) if isinstance(raw.get("visual"), dict) else {}

    chase_offset = visual.get("chase_offset", [0.0, 30.0, 80.0])
    if not isinstance(chase_offset, list) or len(chase_offset) != 3:
        chase_offset = [0.0, 30.0, 80.0]

    return {
        "id": str(raw.get("id") or "").strip(),
        "label": str(raw.get("label") or "").strip(),
        "match": {
            "unit_type": str(match.get("unit_type") or "").strip(),
            "platform_type_patterns": [str(x).strip() for x in list(match.get("platform_type_patterns", []) or []) if str(x).strip()],
            "name_patterns": [str(x).strip() for x in list(match.get("name_patterns", []) or []) if str(x).strip()],
            "service_profiles": [str(x).strip() for x in list(match.get("service_profiles", []) or []) if str(x).strip()],
        },
        "visual": {
            "asset_path": _resolve_asset_path(visual.get("asset_path"), registry_dir=registry_dir) if preview else None,
            "scale": float(visual.get("scale", 1.0) or 1.0),
            "yaw_correction_deg": float(visual.get("yaw_correction_deg", 0.0) or 0.0),
            "waterline_offset_m": float(visual.get("waterline_offset_m", 0.0) or 0.0),
            "chase_offset": [float(chase_offset[0]), float(chase_offset[1]), float(chase_offset[2])],
            "fallback_hull_length_m": float(visual.get("fallback_hull_length_m", 160.0) or 160.0),
            "fallback_hull_beam_m": float(visual.get("fallback_hull_beam_m", 24.0) or 24.0),
            "fallback_hull_height_m": float(visual.get("fallback_hull_height_m", 12.0) or 12.0),
            "fallback_super_length_m": float(visual.get("fallback_super_length_m", 56.0) or 56.0),
            "fallback_super_beam_m": float(visual.get("fallback_super_beam_m", 16.0) or 16.0),
            "fallback_super_height_m": float(visual.get("fallback_super_height_m", 18.0) or 18.0),
            "fallback_super_offset_x_m": float(visual.get("fallback_super_offset_x_m", -8.0) or -8.0),
            "fallback_super_offset_y_m": float(visual.get("fallback_super_offset_y_m", 18.0) or 18.0),
        },
        "realism": {
            "substitute_for": str(raw.get("substitute_for") or "").strip(),
            "realism_note": str(raw.get("realism_note") or "").strip(),
        },
        "show_in_2d_as": str(raw.get("show_in_2d_as") or "").strip(),
        "show_sensor_ring": bool(raw.get("show_sensor_ring", False)),
        "render_priority": int(raw.get("render_priority", 100)),
    }


def load_asset_registry(path: str | None = None, *, expected_pin: ContentPin | None = None) -> LoadedAssetRegistry:
    abs_path = _resolve_registry_path(path)
    snapshot = read_raw_file_snapshot(Path(abs_path))
    actual_pin = ContentPin("raw-file-sha256.v1", snapshot.sha256)
    shipped = snapshot.path.resolve() == (REPO_ROOT / DEFAULT_ASSET_REGISTRY_PATH).resolve()
    if ((shipped and actual_pin != DEFAULT_ASSET_REGISTRY_PIN)
            or (expected_pin is not None and actual_pin != expected_pin)):
        raise ValueError("viz.presentation.registry_pin_mismatch")
    pinned = shipped or expected_pin is not None
    data = json.loads(snapshot.data.decode("utf-8"), object_pairs_hook=reject_duplicate_json_pairs)
    if not isinstance(data, dict):
        raise ValueError(f"Asset registry must be a JSON object: {abs_path}")

    registry_dir = os.path.dirname(abs_path)
    mode = data.get("resource_mode", "developer_preview")
    if mode not in ("strict", "developer_preview"):
        raise ValueError("viz.presentation.unsupported_resource_mode")
    if pinned and mode != "strict":
        raise ValueError("viz.presentation.pinned_registry_requires_strict")
    raw_entries = data.get("entries")
    if mode == "strict" and (not isinstance(raw_entries, list) or any(not isinstance(raw, dict) for raw in raw_entries)):
        raise ValueError("viz.presentation.invalid_entries")
    entries = [
        _normalize_entry(raw, registry_dir=registry_dir, preview=mode == "developer_preview")
        for raw in raw_entries or [] if isinstance(raw, dict)
    ]
    assets = {}
    if mode == "strict":
        descriptors = {}
        identifiers = [entry["id"] for entry in entries]
        if any(not value for value in identifiers) or len(set(identifiers)) != len(identifiers):
            raise ValueError("viz.presentation.duplicate_or_empty_entry_id")
        for raw, entry in zip(raw_entries, entries):
            visual = raw.get("visual")
            if not isinstance(visual, dict) or "asset_path" not in visual:
                raise ValueError("viz.presentation.invalid_visual")
            if visual["asset_path"] is None:
                if "resource" in visual:
                    raise ValueError("viz.presentation.procedural_resource_conflict")
                continue
            selected = select_visual_resource(visual.get("resource"), registry_dir=Path(registry_dir))
            resource = selected.resource
            declaration = resource.declaration
            descriptor_pin = dict(visual["resource"]["descriptor_pin"])
            if descriptors.setdefault(declaration.key, descriptor_pin) != descriptor_pin:
                raise ValueError("viz.presentation.conflicting_resource_key")
            entry["visual"].update(
                asset_path=asset_url(selected), resource_key=dict(visual["resource"]["key"]),
                descriptor_pin=descriptor_pin, resource_owner_ref=declaration.owner_ref,
                provenance={"source_ref": resource.source_ref, "license": resource.license},
            )
            # Transport shares immutable bytes only. Attribution belongs to each selection.
            assets.setdefault(declaration.content_pin.digest, selected)

    loaded = LoadedAssetRegistry({
        "path": _registry_locator(abs_path),
        "name": str(data.get("name") or "default").strip(),
        "description": str(data.get("description") or "").strip(),
        "resource_mode": mode,
        "entries": entries,
    }, assets)
    # Raw receipt and trust are not the semantic renderer snapshot (e.g. whitespace).
    loaded["registry_pin"] = {"profile": actual_pin.profile, "digest": actual_pin.digest}
    loaded["registry_pin_verified"] = pinned
    return loaded
