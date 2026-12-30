"""Static room definition identity product and its repository source receipt.

Only the existing room authoring/compilation identity is published. This
maintenance boundary does not interpret or execute a graph and is not a
native admission or source-attestation mechanism.
"""
from __future__ import annotations

from dataclasses import dataclass
import json
import re
from pathlib import Path

from python.composition.byte_facts import (
    matches_raw_bytes,
    raw_sha256,
    read_raw_file_snapshot,
)
from python.composition.declarations import ContentPin, Declaration, DeclarationKey
from python.composition.identity import encode_codepoint_finite_json_bytes, reject_duplicate_json_pairs
from python.mechanisms.ports import SCHEMA_VERSION as PORTS_SCHEMA
from python.mechanisms.reference_physics import graph_identity_json, room_temperature_graph
from tools.maintenance.artifact_publication import publish_products, require_independent_outputs


PRODUCT = "room-temperature.graph.json"
RECEIPT = "room-temperature.graph.receipt.json"
_SCHEMA = "ef.room-temperature-definition-artifact.v1"
_PROFILE = "raw-file-sha256.v1"
_KEY = DeclarationKey("reference_physics", "room_temperature", "1")
_OWNER = "python.mechanisms.reference_physics.room_temperature_graph"
_MEDIA_TYPE = "application/json"
_FORMAT_VERSION = "reference-physics-graph-identity.v1"
_GRAPH_ID = "reference_physics.room_temperature.v1"
_SOURCE_ROOT = Path(__file__).resolve().parents[2]

# Explicit repository files participating in the selected authoring, compiler,
# and identity serialization. Whole-file pins (including shared code) are
# intentional: a maintenance check must not pretend a code slice is a file.
# This is a repository source inventory, not a complete build/environment lock.
_SOURCE_PATHS = (
    "python/__init__.py",
    "python/composition/__init__.py",
    "python/composition/byte_facts.py",
    "python/composition/declarations.py",
    "python/composition/diagnostics.py",
    "python/composition/graph.py",
    "python/composition/identity.py",
    "python/composition/references.py",
    "python/composition/values.py",
    "python/mechanisms/__init__.py",
    "python/mechanisms/ports.py",
    "python/mechanisms/reference_physics.py",
)


def _sources() -> dict[str, dict[str, str | int]]:
    inventory = {}
    for name in _SOURCE_PATHS:
        snapshot = read_raw_file_snapshot(_SOURCE_ROOT / name)
        inventory[name] = {
            "profile": _PROFILE,
            "digest": snapshot.sha256,
            "size_bytes": snapshot.size,
        }
    return inventory


def _compile() -> tuple[Declaration, bytes]:
    graph = room_temperature_graph()
    if graph.graph_id != _GRAPH_ID:
        raise ValueError("unexpected selected room definition identity")
    body = graph_identity_json(graph).encode("utf-8")
    declaration = Declaration(
        _KEY, "static.compiled_definition", _OWNER,
        content_pin=ContentPin(_PROFILE, graph.identity_digest),
    )
    # graph_identity_json already independently checks the compiler digest.
    return declaration, body


def _receipt(declaration: Declaration, body: bytes, sources: dict) -> bytes:
    pin = declaration.content_pin
    assert pin is not None
    return encode_codepoint_finite_json_bytes({
        "schema_version": _SCHEMA,
        "key": {
            "namespace": declaration.key.namespace,
            "local_id": declaration.key.local_id,
            "exact_version": declaration.key.exact_version,
        },
        "kind": declaration.kind,
        "owner_ref": declaration.owner_ref,
        "compatibility": {"media_type": _MEDIA_TYPE, "format_version": _FORMAT_VERSION},
        "sources": sources,
        "product": {
            "file": PRODUCT,
            "graph_id": _GRAPH_ID,
            "profile": pin.profile,
            "digest": pin.digest,
            "size_bytes": len(body),
        },
    })


def publish_room_artifact(out: Path) -> str:
    """Publish the ordinary static definition product and source receipt."""
    require_independent_outputs(
        (_SOURCE_ROOT / name for name in _SOURCE_PATHS), (out / PRODUCT, out / RECEIPT),
        label="room definition artifact",
    )
    source_facts = _sources()
    declaration, body = _compile()
    if _sources() != source_facts:
        raise ValueError("room definition sources changed during generation")
    receipt = _receipt(declaration, body, source_facts)
    publish_products(out, {PRODUCT: body, RECEIPT: receipt})
    return raw_sha256(receipt)


@dataclass(frozen=True)
class VerifiedRoomArtifact:
    """Selected immutable static identity bytes, not native/import authority."""

    graph_id: str
    digest: str
    data: bytes

    def to_native_artifact(self, ef_py):
        """Copy the selected immutable bytes into the existing native binding DTO.

        This is transport, not admission; the selected native owner independently
        checks the exact key/kind/compatibility/pin and bytes at spawn preflight.
        The caller supplies the bindings module, keeping maintenance import-clean.
        """
        if self.graph_id != _GRAPH_ID:
            raise ValueError("room artifact graph identity mismatch")
        artifact = ef_py.CompiledDefinitionArtifact()
        artifact.key_namespace = _KEY.namespace
        artifact.local_id = _KEY.local_id
        artifact.exact_version = _KEY.exact_version
        artifact.kind = "static.compiled_definition"
        artifact.owner_ref = _OWNER
        artifact.media_type = _MEDIA_TYPE
        artifact.format_version = _FORMAT_VERSION
        artifact.digest_profile = _PROFILE
        artifact.digest = self.digest
        artifact.data = self.data
        return artifact


def read_pinned_room_artifact(out: Path, *, expected_receipt_sha256: str) -> VerifiedRoomArtifact:
    """Read historical static identity, not proof of a current compiler run.

    The independent pin selects the complete canonical receipt, including the
    original source inventory. Never open paths supplied by a publication.
    Native materialization and header compatibility remain separate checks.
    """
    if not isinstance(expected_receipt_sha256, str) or not re.fullmatch("[0-9a-f]{64}", expected_receipt_sha256):
        raise ValueError("room definition requires an independent lowercase receipt SHA-256")
    receipt = read_raw_file_snapshot(out / RECEIPT)
    if receipt.sha256 != expected_receipt_sha256:
        raise ValueError("room definition receipt pin mismatch")
    record = json.loads(receipt.data.decode("utf-8"), object_pairs_hook=reject_duplicate_json_pairs)
    sources = record.get("sources") if isinstance(record, dict) else None
    if not isinstance(sources, dict) or set(sources) != set(_SOURCE_PATHS):
        raise ValueError("room definition historical source inventory mismatch")
    for facts in sources.values():
        if (not isinstance(facts, dict) or set(facts) != {"profile", "digest", "size_bytes"}
                or facts["profile"] != _PROFILE or type(facts["size_bytes"]) is not int or facts["size_bytes"] < 0
                or not isinstance(facts["digest"], str) or not re.fullmatch("[0-9a-f]{64}", facts["digest"])):
            raise ValueError("room definition historical source fact mismatch")
    product = read_raw_file_snapshot(out / PRODUCT)
    selection = Declaration(_KEY, "static.compiled_definition", _OWNER,
                            content_pin=ContentPin(_PROFILE, product.sha256))
    if _receipt(selection, product.data, sources) != receipt.data:
        raise ValueError("room definition historical product or compatibility mismatch")
    graph = json.loads(product.data.decode("utf-8"), object_pairs_hook=reject_duplicate_json_pairs)
    if (not isinstance(graph, dict) or graph.get("graph_id") != _GRAPH_ID
            or graph.get("schema_version") != PORTS_SCHEMA
            or encode_codepoint_finite_json_bytes(graph) != product.data):
        raise ValueError("room definition historical graph identity mismatch")
    return VerifiedRoomArtifact(graph_id=_GRAPH_ID, digest=product.sha256, data=product.data)


def read_verified_room_artifact(out: Path) -> VerifiedRoomArtifact:
    """Read the selected static files and refuse stale or incompatible products.

    Recompile independently of the published files using the existing owner.
    All selection metadata, source paths, compatibility and expected bytes
    come from this maintenance reader, never from an artifact-provided path.
    The receipt and body are read once; the checked immutable body is the
    bytes compared against the freshly generated identity product and returned
    to the selected subsequent consumer, without reopening the path. Native
    admission, if requested, remains the selected native owner's responsibility.
    """
    source_facts = _sources()
    actual_receipt = (out / RECEIPT).read_bytes()
    actual_body = (out / PRODUCT).read_bytes()
    declaration, expected_body = _compile()
    if _sources() != source_facts:
        raise ValueError("room definition sources changed during verification")
    expected_receipt = _receipt(declaration, expected_body, source_facts)
    # Exact canonical bytes reject malformed JSON, alternate layouts, stale
    # inventory and any unexpected key/owner/profile/version without a second
    # JSON codec or trusting fields parsed from the published receipt.
    if actual_receipt != expected_receipt:
        raise ValueError("room definition source, selection or compatibility receipt mismatch")
    pin = declaration.content_pin
    assert pin is not None
    if not matches_raw_bytes(actual_body, sha256=pin.digest, size=len(expected_body)):
        raise ValueError("room definition product byte identity mismatch")
    if actual_body != expected_body:
        raise ValueError("room definition product is not the current compiler identity")
    return VerifiedRoomArtifact(graph_id=_GRAPH_ID, digest=pin.digest, data=actual_body)


def check_room_artifact(out: Path) -> None:
    """Compatibility check-only entry point for the existing maintenance mode."""
    read_verified_room_artifact(out)
