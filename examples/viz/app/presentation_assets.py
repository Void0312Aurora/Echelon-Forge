"""Viz-owned exact GLB selection and immutable serving, not simulation content."""

from __future__ import annotations

import json
from pathlib import Path
import re
import struct
from types import MappingProxyType

from python.composition.declarations import ContentPin, DeclarationKey
from python.composition.identity import reject_duplicate_json_pairs
from python.composition.identity import encode_codepoint_finite_json_bytes
from python.composition.byte_facts import raw_sha256
from python.content.presentation_resource import (
    VerifiedPresentationResource, verify_selected_presentation_resource,
)

_REPO_ROOT = Path(__file__).resolve().parents[3]


class LoadedAssetRegistry(dict):
    """Serializable display metadata with separately retained immutable bodies."""

    def __init__(self, metadata: dict, assets: dict[str, VerifiedPresentationResource]):
        # Display locators may be CWD-relative; they are not content identity.
        selection = {key: value for key, value in metadata.items() if key != "path"}
        super().__init__(metadata, snapshot_id=raw_sha256(encode_codepoint_finite_json_bytes(selection)))
        self._verified_assets = MappingProxyType(dict(assets))

    @property
    def verified_assets(self):
        return self._verified_assets


def _fields(value: object, expected: set[str], label: str) -> dict:
    if not isinstance(value, dict) or set(value) != expected:
        raise ValueError(f"viz.presentation.invalid_{label}")
    return value


def _selected_file(value: object, *, registry_dir: Path) -> Path:
    if not isinstance(value, str) or not value or "\\" in value or ":" in value or "\0" in value:
        raise ValueError("viz.presentation.invalid_relative_locator")
    relative = Path(value)
    root = registry_dir.resolve()
    allowed_root = _REPO_ROOT if root.is_relative_to(_REPO_ROOT) else root
    candidate = (root / relative).resolve()
    if relative.is_absolute() or not candidate.is_relative_to(allowed_root):
        raise ValueError("viz.presentation.locator_outside_registry")
    return candidate


def _validate_closed_glb(data: bytes) -> None:
    """Support GLB 2 embedded payloads only; the real GLTFLoader decodes meshes.

    No URI-bearing buffer/image or decoder extension may silently expand the
    selected body into an unpinned external dependency closure.
    """
    if len(data) < 20:
        raise ValueError("viz.presentation.invalid_glb")
    magic, version, size, json_size, json_kind = struct.unpack_from("<4sIIII", data)
    if (magic, version, size, json_kind) != (b"glTF", 2, len(data), 0x4E4F534A):
        raise ValueError("viz.presentation.invalid_glb")
    if json_size % 4 or json_size > len(data) - 20:
        raise ValueError("viz.presentation.invalid_glb_json")
    document = json.loads(data[20:20 + json_size], object_pairs_hook=reject_duplicate_json_pairs)
    if not isinstance(document, dict) or not isinstance(document.get("asset"), dict):
        raise ValueError("viz.presentation.invalid_glb_json")
    if document["asset"].get("version") != "2.0":
        raise ValueError("viz.presentation.unsupported_glb_version")
    for group in ("buffers", "images"):
        entries = document.get(group, [])
        if not isinstance(entries, list) or any(not isinstance(item, dict) for item in entries):
            raise ValueError("viz.presentation.invalid_glb_dependencies")
        if any("uri" in item for item in entries):
            raise ValueError("viz.presentation.external_glb_dependency_unsupported")
    supported = {"KHR_materials_transmission"}
    for field in ("extensionsUsed", "extensionsRequired"):
        values = document.get(field, [])
        if not isinstance(values, list) or any(not isinstance(value, str) for value in values):
            raise ValueError("viz.presentation.invalid_glb_extensions")
        if set(values) - supported:
            raise ValueError("viz.presentation.glb_extension_unsupported")
    pending = [document]
    while pending:
        value = pending.pop()
        if isinstance(value, dict):
            extensions = value.get("extensions", {})
            if not isinstance(extensions, dict) or set(extensions) - supported:
                raise ValueError("viz.presentation.glb_extension_unsupported")
            # extras are application annotations, not interpreted glTF data.
            pending.extend(child for name, child in value.items() if name != "extras")
        elif isinstance(value, list):
            pending.extend(value)
    offset = 20 + json_size
    if offset < len(data):
        if offset + 8 > len(data):
            raise ValueError("viz.presentation.invalid_glb_chunk")
        length, kind = struct.unpack_from("<II", data, offset)
        if kind != 0x004E4942 or length % 4 or offset + 8 + length != len(data):
            raise ValueError("viz.presentation.invalid_glb_chunk")


def select_visual_resource(selection: dict, *, registry_dir: Path) -> VerifiedPresentationResource:
    """The trusted registry selects identity independently of candidate metadata."""
    selected = _fields(selection, {
        "descriptor_path", "body_path", "descriptor_pin", "key", "owner_ref",
    }, "resource_selection")
    pin = _fields(selected["descriptor_pin"], {"profile", "digest"}, "descriptor_pin")
    key = _fields(selected["key"], {"namespace", "local_id", "exact_version"}, "key")
    descriptor = _selected_file(selected["descriptor_path"], registry_dir=registry_dir).read_bytes()
    body = _selected_file(selected["body_path"], registry_dir=registry_dir).read_bytes()
    resource = verify_selected_presentation_resource(
        descriptor, body, expected_descriptor_pin=ContentPin(**pin),
        expected_key=DeclarationKey(**key), expected_owner_ref=selected["owner_ref"],
        expected_media_type="model/gltf-binary", expected_format_version="2.0",
    )
    _validate_closed_glb(resource.data)
    return resource


def asset_url(selected: VerifiedPresentationResource) -> str:
    return f"/api/viz/presentation/{selected.resource.declaration.content_pin.digest}.glb"


def register_presentation_route(app, lookup) -> None:
    """The renderer receives the retained verified snapshot, never a reopened path."""
    from flask import Response, abort, request

    @app.get("/api/viz/presentation/<digest>.glb")
    def presentation_asset(digest):
        if re.fullmatch(r"[0-9a-f]{64}", digest) is None:
            abort(404)
        selected = lookup(digest)
        if selected is None:
            abort(404)
        response = Response(selected.data, mimetype=selected.resource.media_type)
        response.set_etag(digest)
        response.cache_control.no_cache = True
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response.make_conditional(request)
