"""Neutral Runtime package admission, pinned profile bundle and overlay resolution.

All filesystem I/O belongs to the caller. Resolution consumes exact supplied
bytes, not paths that this owner may open. Descriptor and overlay definition
snapshots and resolved handoff are immutable; thaw explicitly for JSON export. No npm
lock, host services, dynamic plugin admission or execution authority is implied.
"""
from __future__ import annotations

import json
import math
import re
from collections.abc import Iterator, Set
from dataclasses import dataclass
from typing import Any, Mapping

from echelon_forge_sdk.composition.byte_facts import raw_sha256 as _raw_sha256
from echelon_forge_sdk.composition.declarations import (
    ContentPin, Declaration, DeclarationError, DeclarationIndex, DeclarationKey,
)
from echelon_forge_sdk.composition.references import ExplicitReference, RequiredSlots, bind_references
from echelon_forge_sdk.composition.graph import DependencyEdge, order_dependencies
from echelon_forge_sdk.composition.identity import MAX_SAFE_INTEGER, reject_duplicate_json_pairs
from echelon_forge_sdk.composition.paths import replace_mapping_path
from echelon_forge_sdk.composition.values import freeze_json_value, thaw_json_value
from python.simulation.composition import manifest, projection
from python.simulation.composition.contract_shapes import (
    duplicate_ordinals, inspect_closed_object, object_schema, string_schema,
)

PACKAGE_SCHEMA_VERSION = "echelon_forge.runtime_package.v1"
OVERLAY_SCHEMA_VERSION = "echelon_forge.runtime_configuration_overlay.v1"
RESOLVED_PACKAGE_SCHEMA_VERSION = "echelon_forge.runtime_resolved_package.v1"
DIAGNOSTICS_SCHEMA_VERSION = "echelon_forge.runtime_package_diagnostics.v1"

# Schema ``pattern`` searches rather than performing a Python fullmatch. A
# terminal ``$`` can match before a trailing newline in schema validators;
# this explicit end-of-input assertion works in both ECMAScript and Python.
SEMVER_PATTERN = r"^[0-9]+\.[0-9]+\.[0-9]+(?:[-+][0-9A-Za-z.-]+)?(?![\s\S])"
SHA256_PATTERN = r"^[0-9a-f]{64}(?![\s\S])"
# Lexical, unambiguous package paths: no drive prefix, backslash, absolute,
# dot, traversal, empty segment or characters outside the admitted grammar.
RELATIVE_PATH_PATTERN = r"^(?!/)(?![A-Za-z]:)(?!.*(?:^|/)\.{1,2}(?:/|$))[0-9A-Za-z._-]+(?:/[0-9A-Za-z._-]+)*(?![\s\S])"
SEMVER = re.compile(SEMVER_PATTERN)
SHA256 = re.compile(SHA256_PATTERN)
RELATIVE_PATH = re.compile(RELATIVE_PATH_PATTERN)
DEFAULT_DESCRIPTOR_PATH = "packages/default-compatibility.package.json"
PROFILE_DEFINITION_PATH = "profiles/default-compatibility.definition.json"
PROFILE_BUNDLE_PATH = "profiles/default-compatibility.bundle.json"
DEFAULT_OVERLAY_PATH = "overlays/default-compatibility.default.v1.json"
PACKAGE_SCHEMA_PATH = "contracts/runtime_package.v1.schema.json"
OVERLAY_SCHEMA_PATH = "contracts/runtime_configuration_overlay.v1.schema.json"

ARTIFACT_SOURCE = "repository_fixture_bundle"
RAW_PIN_PROFILE = "raw.sha256"
_INPUT_NAMESPACE = "runtime.package.input"
BUNDLE_ARTIFACT_PATHS = {
    "catalog_lock": "tests/architecture/composition/fixtures/default_admitted_catalog_lock.v1.json",
    "authority_registry": "tests/architecture/composition/fixtures/owner_authority_registry.v1.json",
    "profile_projection": "tests/architecture/composition/fixtures/default_runtime_profile_projection.v1.json",
    "requested_manifest": "tests/architecture/composition/fixtures/default_compatibility_manifest.requested.json",
    "resolved_manifest": "tests/architecture/composition/fixtures/default_compatibility_manifest.resolved.json",
}


def _ref(name: str) -> dict[str, str]:
    return {"$ref": f"#/$defs/{name}"}


# Closed-object field declarations are shared by admission and schema emission.
# Their constraints describe the wire shape; Runtime policy below still decides
# whether a structurally valid descriptor or overlay is admitted.
_REQUIRES_SCHEMA = {"type": "array", "items": _ref("ascii"), "uniqueItems": True}
_DEPENDENCY_FIELDS = freeze_json_value({
    "dependency_id": _ref("ascii"), "kind": {"const": "repository_artifact"},
    "path": _ref("relative_path"), "sha256": _ref("sha256"), "requires": _REQUIRES_SCHEMA,
})
_PROFILE_REFERENCE_FIELDS = freeze_json_value({
    "profile_id": _ref("ascii"), "profile_version": _ref("semver"),
    "definition_dependency_id": _ref("ascii"), "bundle_dependency_id": _ref("ascii"),
})
_OVERLAY_REFERENCE_FIELDS = freeze_json_value({
    "overlay_id": _ref("ascii"), "path": _ref("relative_path"),
    "sha256": _ref("sha256"), "required": {"const": True}, "requires": _REQUIRES_SCHEMA,
})
_PROVENANCE_POLICY_FIELDS = freeze_json_value({"require_artifact_hashes": {"const": True}})
_DIAGNOSTICS_POLICY_FIELDS = freeze_json_value({
    "schema_version": {"const": DIAGNOSTICS_SCHEMA_VERSION}, "redact_absolute_paths": {"const": True},
})
_PACKAGE_FIELDS = freeze_json_value({
    "schema_version": {"const": PACKAGE_SCHEMA_VERSION}, "package_id": _ref("ascii"),
    "package_version": _ref("semver"),
    "profile": object_schema(thaw_json_value(_PROFILE_REFERENCE_FIELDS)),
    "dependencies": {"type": "array", "items": _ref("dependency"), "minItems": 2, "maxItems": 2},
    "overlays": {"type": "array", "items": object_schema(thaw_json_value(_OVERLAY_REFERENCE_FIELDS))},
    "provenance_policy": object_schema(thaw_json_value(_PROVENANCE_POLICY_FIELDS)),
    "diagnostics_policy": object_schema(thaw_json_value(_DIAGNOSTICS_POLICY_FIELDS)),
})
_TARGET_PROFILE_FIELDS = freeze_json_value({
    "profile_id": string_schema(), "profile_version": string_schema(SEMVER_PATTERN, min_length=None),
})


def overlay_precedence_schema() -> dict[str, Any]:
    """The same safe integer wire constraint for overlays and their receipts."""
    return {"type": "integer", "minimum": 0, "maximum": MAX_SAFE_INTEGER}


_OVERLAY_FIELDS = freeze_json_value({
    "schema_version": {"const": OVERLAY_SCHEMA_VERSION}, "overlay_id": string_schema(),
    "overlay_version": string_schema(SEMVER_PATTERN, min_length=None),
    "target_profile": object_schema(thaw_json_value(_TARGET_PROFILE_FIELDS)),
    "precedence": overlay_precedence_schema(),
    "configuration_patch": {
        "type": "object", "minProperties": 1, "propertyNames": string_schema(),
        "additionalProperties": {"oneOf": [
            {"type": "boolean"},
            {"type": "integer", "minimum": -MAX_SAFE_INTEGER, "maximum": MAX_SAFE_INTEGER},
            {"type": "number", "not": {"type": "integer"}},
            {"type": "string"},
        ]},
    },
})


def _object(value: Any, label: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise ValueError(f"{label} must be an object")
    return value


def _exact_keys(value: Any, expected: Set[str], label: str) -> Mapping[str, Any]:
    obj = _object(value, label)
    if not inspect_closed_object(dict(obj), expected).exact:
        raise ValueError(f"{label} has unsupported fields")
    return obj


def _array(value: Any, label: str) -> list[Any] | tuple[Any, ...]:
    if not isinstance(value, (list, tuple)):
        raise ValueError(f"{label} must be an array")
    return value


def _ascii(value: Any, label: str) -> None:
    if not isinstance(value, str) or not value or not value.isascii():
        raise ValueError(f"{label} must be a non-empty ASCII string")


def _semver(value: Any, label: str) -> None:
    if not isinstance(value, str) or SEMVER.fullmatch(value) is None:
        raise ValueError(f"{label} must be semantic version text")


def _sha256(value: Any, label: str) -> None:
    if not isinstance(value, str) or SHA256.fullmatch(value) is None:
        raise ValueError(f"{label} must be a lowercase SHA-256 identity")


def _relative_path(value: Any, label: str) -> None:
    _ascii(value, label)
    if RELATIVE_PATH.fullmatch(value) is None:
        raise ValueError(f"{label} must remain a literal relative path to the package root")


def _unique_ascii(values: Any, label: str) -> None:
    values = _array(values, label)
    invalid: ValueError | None = None
    for ordinal, value in enumerate(values):
        try:
            _ascii(value, f"{label} entry")
        except ValueError as error:
            # The old package boundary reports the first bad occurrence.
            # Compare duplicates only in the admitted prefix so a later type
            # error cannot hide an earlier duplicate (or vice versa).
            invalid = error
            values = values[:ordinal]
            break
    duplicates = duplicate_ordinals(values)
    if duplicates:
        raise ValueError(f"{label} contains a duplicate: {values[duplicates[0]]}")
    if invalid is not None:
        raise invalid


def _raw(value: Any, label: str) -> bytes:
    if not isinstance(value, bytes) or not value:
        raise ValueError(f"{label} must contain non-empty bytes")
    return value


def raw_sha256(value: bytes) -> str:
    return _raw_sha256(_raw(value, "raw artifact"))


def parse_runtime_package_json(value: bytes, label: str = "runtime package input") -> Any:
    """Parse strict UTF-8 JSON with duplicate decoded member rejection."""
    def bad_constant(token: str) -> Any:
        raise ValueError(f"non-finite JSON number {token}")

    def finite_number(token: str) -> float:
        number = float(token)
        if not math.isfinite(number):
            raise ValueError("non-finite JSON number")
        return number

    try:
        return json.loads(
            _raw(value, label).decode("utf-8", errors="strict"),
            object_pairs_hook=reject_duplicate_json_pairs,
            parse_constant=bad_constant,
            parse_float=finite_number,
        )
    except (UnicodeError, ValueError, RecursionError) as error:
        raise ValueError(f"{label} is not valid UTF-8 JSON: {error}") from error


def _numeric(value: Any) -> bool:
    return type(value) in (int, float)


def _integer(value: Any) -> bool:
    return type(value) is int or type(value) is float and value.is_integer()


def _safe_integer(value: Any) -> bool:
    return _integer(value) and abs(value) <= MAX_SAFE_INTEGER


def _same_json(left: Any, right: Any) -> bool:
    """Compare values, not digest profiles; retain bool vs JS Number distinction."""
    if isinstance(left, Mapping) and isinstance(right, Mapping):
        return set(left) == set(right) and all(
            _same_json(left[key], right[key]) for key in left
        )
    if isinstance(left, (list, tuple)) and isinstance(right, (list, tuple)):
        return len(left) == len(right) and all(_same_json(a, b) for a, b in zip(left, right))
    if _numeric(left) and _numeric(right):
        return left == right
    return type(left) is type(right) and left == right


def _match_bytes(raw: bytes, candidate: Any, label: str) -> None:
    if not _same_json(parse_runtime_package_json(raw, label), candidate):
        raise ValueError(f"{label} bytes do not match the supplied object")


def _input_key(dependency_id: str) -> DeclarationKey:
    # Descriptor dependency IDs are exact unversioned keys. Profile and package
    # version constraints remain in their respective owner contracts.
    return DeclarationKey(_INPUT_NAMESPACE, dependency_id)


def _raw_pin(digest: str) -> ContentPin:
    return ContentPin(RAW_PIN_PROFILE, digest)


def _register_input(
    index: DeclarationIndex, dependency_id: str, kind: str, owner_token: str,
    ordinal: int, digest: str, duplicate_error: str,
) -> None:
    try:
        index.register(Declaration(_input_key(dependency_id), kind, owner_token, ordinal, _raw_pin(digest)))
    except DeclarationError as error:
        raise ValueError(duplicate_error) from error


def define_runtime_package(candidate: Any) -> Mapping[str, Any]:
    """Admit a descriptor and freeze its metadata, without loading any files."""
    label = "runtime package"
    obj = _exact_keys(candidate, _PACKAGE_FIELDS.keys(), label)
    if obj["schema_version"] != PACKAGE_SCHEMA_VERSION:
        raise ValueError("runtime package schema version is unsupported")
    _ascii(obj["package_id"], f"{label}.package_id")
    _semver(obj["package_version"], f"{label}.package_version")
    profile = _exact_keys(obj["profile"], _PROFILE_REFERENCE_FIELDS.keys(), f"{label}.profile")
    for field in ("profile_id", "definition_dependency_id", "bundle_dependency_id"):
        _ascii(profile[field], f"{label}.profile.{field}")
    _semver(profile["profile_version"], f"{label}.profile.profile_version")
    dependencies = _array(obj["dependencies"], f"{label}.dependencies")
    if not dependencies:
        raise ValueError(f"{label}.dependencies must not be empty")
    declarations = DeclarationIndex()
    duplicate_error = f"{label} dependency node identities contains a duplicate"
    for index, item in enumerate(dependencies):
        dep_label = f"dependencies[{index}]"
        dependency = _exact_keys(item, _DEPENDENCY_FIELDS.keys(), dep_label)
        if dependency["kind"] != "repository_artifact":
            raise ValueError(f"{dep_label}.kind is unsupported")
        _ascii(dependency["dependency_id"], f"{dep_label}.dependency_id")
        _relative_path(dependency["path"], f"{dep_label}.path")
        _sha256(dependency["sha256"], f"{dep_label}.sha256")
        _unique_ascii(dependency["requires"], f"{dep_label}.requires")
        _register_input(declarations, dependency["dependency_id"], dependency["kind"],
                        dep_label, index, dependency["sha256"], duplicate_error)
    overlays = _array(obj["overlays"], f"{label}.overlays")
    for index, item in enumerate(overlays):
        ref_label = f"overlays[{index}]"
        reference = _exact_keys(item, _OVERLAY_REFERENCE_FIELDS.keys(), ref_label)
        _ascii(reference["overlay_id"], f"{ref_label}.overlay_id")
        _relative_path(reference["path"], f"{ref_label}.path")
        _sha256(reference["sha256"], f"{ref_label}.sha256")
        if reference["required"] is not True:
            raise ValueError(f"{ref_label}.required must be true")
        _unique_ascii(reference["requires"], f"{ref_label}.requires")
        _register_input(declarations, reference["overlay_id"], "configuration_overlay",
                        ref_label, index, reference["sha256"], duplicate_error)
    provenance = _exact_keys(obj["provenance_policy"], _PROVENANCE_POLICY_FIELDS.keys(), f"{label}.provenance_policy")
    if provenance["require_artifact_hashes"] is not True:
        raise ValueError("runtime package provenance policy must require artifact hashes")
    diagnostics = _exact_keys(obj["diagnostics_policy"], _DIAGNOSTICS_POLICY_FIELDS.keys(), f"{label}.diagnostics_policy")
    if diagnostics["schema_version"] != DIAGNOSTICS_SCHEMA_VERSION or diagnostics["redact_absolute_paths"] is not True:
        raise ValueError("runtime package diagnostics policy is unsupported")
    required_ids = {profile["definition_dependency_id"], profile["bundle_dependency_id"]}
    if len(required_ids) != 2:
        raise ValueError("runtime package must name distinct profile artifact dependencies")
    actual_ids = {record.key.local_id for record in declarations.records if record.kind == "repository_artifact"}
    if not required_ids <= actual_ids:
        raise ValueError("runtime package profile dependency is missing")
    if required_ids != actual_ids:
        raise ValueError("runtime package includes unverified artifact dependencies")
    # Every admitted dependency has a corresponding exact byte input in resolution.
    return freeze_json_value(obj)


def define_configuration_overlay(candidate: Any) -> Mapping[str, Any]:
    label = "configuration overlay"
    obj = _exact_keys(candidate, _OVERLAY_FIELDS.keys(), label)
    if obj["schema_version"] != OVERLAY_SCHEMA_VERSION:
        raise ValueError(f"{label} schema version is unsupported")
    _ascii(obj["overlay_id"], f"{label}.overlay_id")
    _semver(obj["overlay_version"], f"{label}.overlay_version")
    target = _exact_keys(obj["target_profile"], _TARGET_PROFILE_FIELDS.keys(), f"{label}.target_profile")
    _ascii(target["profile_id"], f"{label} target profile id")
    _semver(target["profile_version"], f"{label} target profile version")
    if not _safe_integer(obj["precedence"]) or obj["precedence"] < 0:
        raise ValueError(f"{label}.precedence must be a non-negative safe integer")
    patch = _object(obj["configuration_patch"], f"{label}.configuration_patch")
    if not patch:
        raise ValueError(f"{label} patch must not be empty")
    for key, value in patch.items():
        _ascii(key, f"{label} patch key")
        if (type(value) not in (bool, int, float, str)
                or type(value) is float and not math.isfinite(value)
                or _integer(value) and not _safe_integer(value)):
            raise ValueError(f"{label} patch value is unsupported: {key}")
    snapshot = thaw_json_value(obj)
    snapshot["precedence"] = int(snapshot["precedence"])
    for key, value in snapshot["configuration_patch"].items():
        if _integer(value):
            snapshot["configuration_patch"][key] = int(value)
    return freeze_json_value(snapshot)


def apply_configuration_overlays(profile: Any, overlays: Any) -> Mapping[str, Any]:
    """Apply only owned scalar slots in precedence and UTF-8 identity order."""
    profile = _object(profile, "profile")
    admitted = sorted(
        (define_configuration_overlay(overlay) for overlay in _array(overlays, "overlays")),
        key=lambda overlay: (overlay["precedence"], overlay["overlay_id"].encode("utf-8")),
    )
    effective = thaw_json_value(profile)
    configuration = _object(effective.get("configuration"), "profile.configuration")
    writes: dict[str, int] = {}
    for overlay in admitted:
        target = overlay["target_profile"]
        if target["profile_id"] != profile.get("profile_id") or target["profile_version"] != profile.get("profile_version"):
            raise ValueError(f"configuration overlay targets another profile: {overlay['overlay_id']}")
        for key, value in overlay["configuration_patch"].items():
            if key not in configuration:
                raise ValueError(f"configuration overlay introduces an unowned key: {key}")
            if writes.get(key) == overlay["precedence"]:
                raise ValueError(f"configuration overlay precedence conflict for key: {key}")
            old = configuration[key]
            same_type = _numeric(old) and _numeric(value) or type(old) is type(value)
            if not same_type or _integer(old) and not _safe_integer(value):
                raise ValueError(f"configuration overlay changes the type of key: {key}")
            replace_mapping_path(configuration, (key,), value)
            writes[key] = overlay["precedence"]
    return freeze_json_value(effective)


def default_profile_definition() -> dict[str, Any]:
    """Project the existing request author's admitted default to profile form."""
    request = projection.normalize_request(projection.default_request())
    return {
        **request["requested_profile"],
        **{key: value for key, value in request.items() if key not in {"schema_version", "requested_profile"}},
    }


def lower_default_profile(profile: Any) -> dict[str, Any]:
    """Only the previously admitted complete profile may lower a request."""
    profile = _object(profile, "profile")
    expected = default_profile_definition()
    if profile.get("profile_id") != expected["profile_id"] or profile.get("profile_version") != expected["profile_version"]:
        raise ValueError("unsupported profile")
    if not _same_json(profile, expected):
        raise ValueError("unsupported profile bundle contents")
    return projection.normalize_request(projection.default_request())


def _profile_bundle(candidate: Any) -> dict[str, Any]:
    label = "profile bundle"
    bundle = _exact_keys(candidate, {"profile_id", "profile_version", "artifact_source", "artifacts"}, label)
    _ascii(bundle["profile_id"], f"{label}.profile_id")
    _semver(bundle["profile_version"], f"{label}.profile_version")
    if bundle["artifact_source"] != ARTIFACT_SOURCE:
        raise ValueError("profile bundle artifact source is unsupported")
    artifacts = _exact_keys(bundle["artifacts"], set(BUNDLE_ARTIFACT_PATHS), f"{label}.artifacts")
    for name, artifact in artifacts.items():
        _exact_keys(artifact, {"path", "sha256"}, f"{label} artifact {name}")
        _relative_path(artifact["path"], f"{label} artifact path {name}")
        _sha256(artifact["sha256"], f"{label} artifact hash {name}")
    return thaw_json_value(bundle)


def bind_bundle_artifacts(
    bundle: Mapping[str, Any], raw_artifacts: Mapping[str, bytes],
) -> dict[str, Any]:
    """Bind declared artifact slots to the actual owner-supplied raw byte pins."""
    pins = bundle["artifacts"]
    if set(raw_artifacts) != set(pins):
        raise ValueError("bundle artifact inputs differ from the declared artifact set")
    index = DeclarationIndex()
    consumer = DeclarationKey("runtime.package.profile_bundle", bundle["profile_id"], bundle["profile_version"])
    index.register(Declaration(consumer, "runtime.package.profile_bundle", "profile.bundle"))
    rows = tuple(raw_artifacts.items())
    for ordinal, (name, raw) in enumerate(rows):
        if not isinstance(raw, bytes):
            raise ValueError(f"bundle artifact hash mismatch: {name}")
        target = DeclarationKey("runtime.package.bundle_artifact", name)
        index.register(Declaration(
            target, "runtime.package.bundle_artifact", f"bundle.artifact:{name}", ordinal,
            ContentPin("raw.sha256", raw_sha256(raw)),
        ))
    report = bind_references(
        index.snapshot(),
        tuple(ExplicitReference(
            consumer, name, DeclarationKey("runtime.package.bundle_artifact", name),
            "runtime.package.bundle_artifact", ContentPin("raw.sha256", pin["sha256"]),
        ) for name, pin in pins.items()),
        (RequiredSlots(consumer, tuple(pins)),),
    )
    if not report.valid:
        raise ValueError(f"bundle artifact hash mismatch: {report.issues[0].slot}")
    return {
        item.slot: parse_runtime_package_json(
            rows[item.target.payload_index][1], f"bundle artifact {item.slot}",
        ) for item in report.bindings.references
    }



def dependency_graph(runtime_package: Mapping[str, Any]) -> dict[str, Any]:
    """Resolve the selected DAG using shared prerequisite-first UTF-8 ordering."""
    package = define_runtime_package(runtime_package)
    nodes = [
        {
            "node_id": dep["dependency_id"], "kind": dep["kind"],
            "requires": sorted(dep["requires"], key=lambda value: value.encode("utf-8")),
            "path": dep["path"], "sha256": dep["sha256"],
        }
        for dep in package["dependencies"]
    ] + [
        {
            "node_id": overlay["overlay_id"], "kind": "configuration_overlay",
            "requires": sorted(overlay["requires"], key=lambda value: value.encode("utf-8")),
            "path": overlay["path"], "sha256": overlay["sha256"],
        }
        for overlay in package["overlays"]
    ]
    nodes.sort(key=lambda node: node["node_id"].encode("utf-8"))
    identities = {node["node_id"] for node in nodes}
    edges: list[DependencyEdge] = []
    for node in nodes:
        for required in node["requires"]:
            if required not in identities:
                raise ValueError(f"runtime package dependency is missing: {node['node_id']} requires {required}")
            edges.append(DependencyEdge(required, node["node_id"]))
    report = order_dependencies((node["node_id"] for node in nodes), edges)
    if report.residual:
        raise ValueError(f"runtime package dependency cycle: {', '.join(report.residual)}")
    if not report.valid:
        raise ValueError(f"runtime package dependency graph is invalid: {report.issues}")
    # All graph keys/values are admitted ASCII strings/arrays, the existing sorted
    # UTF-8 v1 payload profile. It is not Authority v2 or an npm graph seal.
    return {
        "nodes": nodes,
        "order": list(report.order),
        "graph_sha256": manifest.canonical_sha256({"nodes": nodes}),
    }


@dataclass(frozen=True, slots=True, eq=False)
class _ResolvedRuntimePackage(Mapping[str, Any]):
    """Runtime-owned detached resolution plus the exact admitted byte inputs.

    The Mapping is the existing inspectable/serializable value, not a proof by
    itself. Retain the octets outside that export so evidence-producing callers
    can recheck the resolution; no trust in a type marker or caller-provided
    hash is required.
    """

    _snapshot: Mapping[str, Any]
    _descriptor_bytes: bytes
    _profile_definition_bytes: bytes
    _profile_bundle_bytes: bytes
    _overlay_bytes: tuple[bytes, ...]

    def __getitem__(self, key: str) -> Any:
        return self._snapshot[key]

    def __iter__(self) -> Iterator[str]:
        return iter(self._snapshot)

    def __len__(self) -> int:
        return len(self._snapshot)


def resolve_runtime_package(
    *, descriptor: Any, descriptor_bytes: bytes,
    profile: Any, profile_definition_bytes: bytes,
    profile_bundle: Any, profile_bundle_bytes: bytes, overlays: Any,
) -> Mapping[str, Any]:
    """Resolve exact inputs as an immutable snapshot; never trust a caller's pin."""
    runtime_package = define_runtime_package(descriptor)
    _match_bytes(descriptor_bytes, runtime_package, "runtime package descriptor")
    graph = dependency_graph(runtime_package)
    profile_ref = runtime_package["profile"]
    definition_dep, bundle_dep = (
        next(row for row in runtime_package["dependencies"] if row["dependency_id"] == profile_ref[field])
        for field in ("definition_dependency_id", "bundle_dependency_id")
    )
    lower_default_profile(profile)
    _match_bytes(profile_definition_bytes, profile, "profile definition")
    bundle = _profile_bundle(profile_bundle)
    _match_bytes(profile_bundle_bytes, bundle, "profile bundle")
    for field in ("profile_id", "profile_version"):
        if profile[field] != profile_ref[field] or bundle[field] != profile_ref[field]:
            raise ValueError("runtime package profile identity mismatch")

    consumer = DeclarationKey("runtime.package", runtime_package["package_id"], runtime_package["package_version"])
    observed = DeclarationIndex()
    observed.register(Declaration(consumer, "runtime_package", "runtime package descriptor"))
    references: list[ExplicitReference] = []
    for ordinal, (dependency, raw, token) in enumerate((
        (definition_dep, profile_definition_bytes, "profile definition"),
        (bundle_dep, profile_bundle_bytes, "profile bundle"),
    )):
        dependency_id = dependency["dependency_id"]
        _register_input(observed, dependency_id, "repository_artifact", token, ordinal,
                        raw_sha256(raw), "runtime package profile dependency is duplicated")
        references.append(ExplicitReference(
            consumer, token, _input_key(dependency_id), "repository_artifact", _raw_pin(dependency["sha256"]),
        ))

    # Payloads remain owner-local. Binding returns metadata/ordinal tokens,
    # never the profile or overlay data itself. Raw pins are computed here from
    # supplied bytes, and are distinct from canonical semantic identities.
    supplied: list[tuple[Mapping[str, Any], bytes]] = []
    for ordinal, item in enumerate(_array(overlays, "resolved overlays")):
        row = _exact_keys(item, {"overlay", "bytes"}, "resolved overlay item")
        overlay = define_configuration_overlay(row["overlay"])
        overlay_id = overlay["overlay_id"]
        raw = _raw(row["bytes"], "overlay bytes")
        _register_input(observed, overlay_id, "configuration_overlay", f"configuration overlay {overlay_id}",
                        ordinal, raw_sha256(raw), f"resolved overlay is duplicated: {overlay_id}")
        supplied.append((overlay, raw))
    for reference in runtime_package["overlays"]:
        overlay_id = reference["overlay_id"]
        key = _input_key(overlay_id)
        record = observed.find(key)
        if record is not None and record.kind == "configuration_overlay":
            overlay, raw = supplied[record.payload_index]
            _match_bytes(raw, overlay, record.owner_ref)
        references.append(ExplicitReference(
            consumer, f"overlay:{overlay_id}", key, "configuration_overlay", _raw_pin(reference["sha256"]),
        ))
    report = bind_references(observed.snapshot(), references, [
        RequiredSlots(consumer, ("profile definition", "profile bundle",
                                  *(f"overlay:{row['overlay_id']}" for row in runtime_package["overlays"]))),
    ])
    if not report.valid:
        issue = report.issues[0]
        if issue.diagnostic.code == "kernel.binding.missing_reference":
            raise ValueError(f"required configuration overlay is missing: {issue.target.local_id}")
        if issue.diagnostic.code == "kernel.binding.content_mismatch":
            raise ValueError(f"{observed.find(issue.target).owner_ref} hash mismatch")
        raise ValueError(f"runtime package input binding failed: {issue.diagnostic.code}")
    bound = report.bindings.references
    admitted = []
    summaries = []
    for binding in bound[2:]:
        declaration = binding.target
        overlay, _ = supplied[declaration.payload_index]
        admitted.append(overlay)
        summaries.append({
            "overlay_id": overlay["overlay_id"],
            "overlay_version": overlay["overlay_version"],
            "precedence": overlay["precedence"],
            "sha256": declaration.content_pin.digest,
        })
    if len(supplied) != len(admitted):
        raise ValueError("runtime package received an undeclared configuration overlay")
    effective = apply_configuration_overlays(profile, admitted)
    lower_default_profile(effective)
    snapshot = freeze_json_value({
        "schema_version": RESOLVED_PACKAGE_SCHEMA_VERSION,
        "descriptor": runtime_package,
        "descriptor_sha256": raw_sha256(descriptor_bytes),
        "profile_definition_sha256": bound[0].target.content_pin.digest,
        "profile_bundle": bundle,
        "profile_bundle_sha256": bound[1].target.content_pin.digest,
        "effective_profile": effective,
        "dependency_graph": graph,
        "configuration_overlays": summaries,
    })
    return _ResolvedRuntimePackage(
        snapshot, descriptor_bytes, profile_definition_bytes, profile_bundle_bytes,
        tuple(raw for _, raw in supplied),
    )


def require_raw_package_resolution(candidate: Any) -> Mapping[str, Any]:
    """Re-admit the original bytes before emitting any producer evidence.

    An arbitrary mapping (even a truthful serialized export or independently
    frozen copy) lacks the descriptor and overlay octets needed to prove its
    raw pins. Replaying the same resolver also prevents forged summaries even
    when an internal record is constructed with a different snapshot.
    """
    if type(candidate) is not _ResolvedRuntimePackage:
        raise ValueError("runtime package producer requires a raw-input resolution, not an exported mapping")
    actual = resolve_runtime_package(
        descriptor=parse_runtime_package_json(candidate._descriptor_bytes, "runtime package descriptor"),
        descriptor_bytes=candidate._descriptor_bytes,
        profile=parse_runtime_package_json(candidate._profile_definition_bytes, "profile definition"),
        profile_definition_bytes=candidate._profile_definition_bytes,
        profile_bundle=parse_runtime_package_json(candidate._profile_bundle_bytes, "profile bundle"),
        profile_bundle_bytes=candidate._profile_bundle_bytes,
        overlays=[
            {"overlay": parse_runtime_package_json(raw, "configuration overlay"), "bytes": raw}
            for raw in candidate._overlay_bytes
        ],
    )
    if not _same_json(actual, candidate):
        raise ValueError("runtime package resolution does not match its raw inputs")
    return actual


def package_schema() -> dict[str, Any]:
    """Neutral descriptor schema, deliberately with no npm dependency alternative."""
    return {
        "$id": PACKAGE_SCHEMA_VERSION, "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$defs": {
            "ascii": string_schema(), "dependency": object_schema(thaw_json_value(_DEPENDENCY_FIELDS)),
            "relative_path": {"type": "string", "minLength": 1, "pattern": RELATIVE_PATH_PATTERN},
            "semver": string_schema(SEMVER_PATTERN, min_length=None), "sha256": {"type": "string", "pattern": SHA256_PATTERN},
        },
        **object_schema(thaw_json_value(_PACKAGE_FIELDS)),
    }


def configuration_overlay_schema() -> dict[str, Any]:
    return {
        "$id": OVERLAY_SCHEMA_VERSION, "$schema": "https://json-schema.org/draft/2020-12/schema",
        **object_schema(thaw_json_value(_OVERLAY_FIELDS)),
    }


def _pretty_bytes(value: Any) -> bytes:
    return (json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False, indent=2) + "\n").encode("utf-8")


def default_package_products(artifact_bytes: Mapping[str, bytes]) -> dict[str, bytes]:
    """Generate neutral default resources from the exact new graph artifact bytes."""
    _exact_keys(artifact_bytes, set(BUNDLE_ARTIFACT_PATHS), "default profile bundle artifacts")
    profile = default_profile_definition()
    profile_ref = {field: profile[field] for field in ("profile_id", "profile_version")}
    overlay_id = f"{profile['profile_id']}.overlay.default"
    overlay = {
        "schema_version": OVERLAY_SCHEMA_VERSION, "overlay_id": overlay_id,
        "overlay_version": "1.0.0", "target_profile": profile_ref, "precedence": 0,
        "configuration_patch": thaw_json_value(profile["configuration"]),
    }
    products = {
        PROFILE_DEFINITION_PATH: _pretty_bytes(profile),
        PROFILE_BUNDLE_PATH: _pretty_bytes({
            **profile_ref, "artifact_source": ARTIFACT_SOURCE,
            "artifacts": {
                name: {"path": path, "sha256": raw_sha256(artifact_bytes[name])}
                for name, path in BUNDLE_ARTIFACT_PATHS.items()
            },
        }),
        DEFAULT_OVERLAY_PATH: _pretty_bytes(overlay),
        PACKAGE_SCHEMA_PATH: _pretty_bytes(package_schema()),
        OVERLAY_SCHEMA_PATH: _pretty_bytes(configuration_overlay_schema()),
    }
    descriptor = {
        "schema_version": PACKAGE_SCHEMA_VERSION,
        "package_id": f"{profile['profile_id']}.package", "package_version": "1.0.0",
        "profile": {
            **profile_ref, "definition_dependency_id": "profile.definition",
            "bundle_dependency_id": "profile.bundle",
        },
        "dependencies": [
            {
                "dependency_id": "profile.definition", "kind": "repository_artifact",
                "path": PROFILE_DEFINITION_PATH, "sha256": raw_sha256(products[PROFILE_DEFINITION_PATH]),
                "requires": [],
            },
            {
                "dependency_id": "profile.bundle", "kind": "repository_artifact",
                "path": PROFILE_BUNDLE_PATH, "sha256": raw_sha256(products[PROFILE_BUNDLE_PATH]),
                "requires": ["profile.definition"],
            },
        ],
        "overlays": [{
            "overlay_id": overlay_id, "path": DEFAULT_OVERLAY_PATH,
            "sha256": raw_sha256(products[DEFAULT_OVERLAY_PATH]), "required": True,
            "requires": ["profile.bundle"],
        }],
        "provenance_policy": {"require_artifact_hashes": True},
        "diagnostics_policy": {"schema_version": DIAGNOSTICS_SCHEMA_VERSION, "redact_absolute_paths": True},
    }
    products[DEFAULT_DESCRIPTOR_PATH] = _pretty_bytes(descriptor)
    return products
