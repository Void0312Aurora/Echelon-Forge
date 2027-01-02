"""Retained unit-catalog transport for World authoring and native setup.

Only the finite manifest/member envelope is interpreted here. Native Content
remains the sole interpreter and admission owner for unit definitions/evidence.
"""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Iterator

from python.composition.byte_facts import RawFileSnapshot, matches_raw_bytes
from python.composition.declarations import ContentPin, Declaration, DeclarationKey
from python.composition.identity import encode_codepoint_finite_json_bytes, reject_duplicate_json_pairs
from python.scenario.resource_paths import portable_resource_path

CATALOG_KIND = "content.unit_catalog_manifest"
MEMBER_KINDS = {"unit_definitions": "content.unit_definitions", "vulnerability_evidence": "content.vulnerability_evidence"}
_RAW = "raw-file-sha256.v1"
_LIMIT = 16 * 1024 * 1024


def _object(value: bytes) -> dict:
    result = json.loads(value, object_pairs_hook=reject_duplicate_json_pairs)
    if not isinstance(result, dict):
        raise ValueError("unit_catalog_resource.object_required")
    encode_codepoint_finite_json_bytes(result)
    return result


@dataclass(frozen=True)
class UnitCatalogMember:
    path: str
    kind: str
    snapshot: RawFileSnapshot


@dataclass(frozen=True)
class SelectedUnitCatalog:
    """Exact selected bytes, not native semantic admission or live factory state."""

    declaration: Declaration
    manifest: RawFileSnapshot
    members: tuple[UnitCatalogMember, ...]

    def __post_init__(self) -> None:
        declaration = self.declaration
        if (not isinstance(declaration, Declaration) or declaration.kind != CATALOG_KIND
                or not declaration.key.exact_version or not isinstance(self.manifest, RawFileSnapshot)):
            raise ValueError("unit_catalog_resource.selection_required")
        pin = declaration.content_pin
        if (pin is None or pin.profile != _RAW or not matches_raw_bytes(self.manifest.data, sha256=pin.digest)
                or not 0 < self.manifest.size <= _LIMIT):
            raise ValueError("unit_catalog_resource.manifest_pin_mismatch")
        manifest = _object(self.manifest.data)
        if (set(manifest) != {"schema_version", "catalog_id", "exact_version", "members"}
                or manifest["schema_version"] != "echelon_forge.unit_catalog.v1"
                or manifest["catalog_id"] != declaration.key.local_id
                or manifest["exact_version"] != declaration.key.exact_version):
            raise ValueError("unit_catalog_resource.manifest_identity_mismatch")
        rows = manifest["members"]
        if not isinstance(rows, list) or not 0 < len(rows) <= 4096:
            raise ValueError("unit_catalog_resource.members_required")
        members = tuple(self.members)
        if any(not isinstance(member, UnitCatalogMember) for member in members):
            raise TypeError("unit catalog members must be UnitCatalogMember snapshots")
        by_path = {member.path: member for member in members}
        if len(by_path) != len(members) or len(members) != len(rows):
            raise ValueError("unit_catalog_resource.member_inventory_mismatch")
        seen = set()
        for row in rows:
            if not isinstance(row, dict) or set(row) != {"path", "kind", "content_pin"}:
                raise ValueError("unit_catalog_resource.member_record_invalid")
            label = row["path"]
            if (not isinstance(label, str) or not label or portable_resource_path(label).as_posix() != label
                    or label == "." or label.casefold() in seen):
                raise ValueError("unit_catalog_resource.member_path_invalid")
            seen.add(label.casefold())
            member = by_path.get(label)
            if (row["kind"] not in MEMBER_KINDS or member is None or member.kind != row["kind"]
                    or not isinstance(member.snapshot, RawFileSnapshot)):
                raise ValueError("unit_catalog_resource.member_inventory_mismatch")
            content_pin = row["content_pin"]
            if (not isinstance(content_pin, dict) or set(content_pin) != {"profile", "digest"}
                    or content_pin["profile"] != _RAW
                    or not 0 < member.snapshot.size <= _LIMIT
                    or not matches_raw_bytes(member.snapshot.data, sha256=content_pin["digest"])):
                raise ValueError("unit_catalog_resource.member_pin_mismatch")
        if any(parent.as_posix().casefold() in seen for label in by_path for parent in Path(label).parents if str(parent) != "."):
            raise ValueError("unit_catalog_resource.member_path_conflict")
        object.__setattr__(self, "members", tuple(by_path[row["path"]] for row in rows))

    def to_metadata(self) -> dict:
        declaration, pin = self.declaration, self.declaration.content_pin
        return {
            "schema_version": "ef.selected-unit-catalog.v1",
            "key": {"namespace": declaration.key.namespace, "local_id": declaration.key.local_id,
                    "exact_version": declaration.key.exact_version},
            "owner_ref": declaration.owner_ref,
            "manifest_pin": {"profile": pin.profile, "digest": pin.digest},
            "manifest_utf8": self.manifest.data.decode("utf-8"),
            "members": [{"path": member.path, "kind": member.kind,
                         "utf8": member.snapshot.data.decode("utf-8")} for member in self.members],
        }

    @classmethod
    def from_metadata(cls, value: dict) -> SelectedUnitCatalog:
        if (not isinstance(value, dict) or set(value) != {"schema_version", "key", "owner_ref", "manifest_pin", "manifest_utf8", "members"}
                or value["schema_version"] != "ef.selected-unit-catalog.v1"
                or not isinstance(value["members"], list)):
            raise ValueError("unit_catalog_resource.transport_invalid")
        members = []
        for row in value["members"]:
            if (not isinstance(row, dict) or set(row) != {"path", "kind", "utf8"}
                    or any(not isinstance(row[name], str) for name in ("path", "kind", "utf8"))):
                raise ValueError("unit_catalog_resource.transport_member_invalid")
            members.append(UnitCatalogMember(row["path"], row["kind"], RawFileSnapshot(Path(row["path"]), row["utf8"].encode("utf-8"))))
        if (not isinstance(value["key"], dict) or set(value["key"]) != {"namespace", "local_id", "exact_version"}
                or not isinstance(value["manifest_pin"], dict) or set(value["manifest_pin"]) != {"profile", "digest"}
                or not isinstance(value["manifest_utf8"], str)):
            raise ValueError("unit_catalog_resource.transport_selection_invalid")
        declaration = Declaration(DeclarationKey(**value["key"]), CATALOG_KIND, value["owner_ref"],
                                  content_pin=ContentPin(**value["manifest_pin"]))
        return cls(declaration, RawFileSnapshot(Path("manifest.json"), value["manifest_utf8"].encode("utf-8")), tuple(members))

    @contextmanager
    def materialized_manifest(self) -> Iterator[Path]:
        """Private, operation-scoped locator for the existing native file ingress.

        Independent calls use different directories. All bytes are retained here;
        no authored locator is reopened. Native admission retains its own closure
        before this context removes the temporary files, including on failure.
        """
        with TemporaryDirectory(prefix="ef-selected-unit-catalog-") as directory:
            root = Path(directory)
            for member in self.members:
                path = root / member.path
                path.parent.mkdir(parents=True, exist_ok=True)
                with path.open("xb") as stream:
                    stream.write(member.snapshot.data)
            name = "manifest.json"
            first_components = {member.path.split("/", 1)[0].casefold() for member in self.members}
            while name.casefold() in first_components:
                name = "_" + name
            manifest = root / name
            with manifest.open("xb") as stream:
                stream.write(self.manifest.data)
            yield manifest
