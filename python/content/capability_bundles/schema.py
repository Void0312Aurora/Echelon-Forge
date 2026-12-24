"""Versioned schema and fail-closed validation for content capability bundles.

This module owns the ``t11.content_capability_bundle.v1`` document contract:
a content-side JSON document that declares one platform's capability bundle
as a truth source (T11 pilot, this iteration). Validation is fail-closed and
mirrors the native capability-bundle rejection vocabulary of
``src/runtime/contracts/platform_capability_contracts.h`` where the checks
coincide, and adds content-level rejection reasons (schema version, platform
family, reference definition) that only exist on the content face.

Every diagnostics object carries the schema version token so consumers can
tell which contract revision produced a rejection.

Standard library only; no ``ef_py`` import.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, List, Mapping, Optional, Sequence, Tuple

from echelon_forge_sdk.composition.byte_facts import raw_sha256
from echelon_forge_sdk.composition.declarations import Declaration, DeclarationError, DeclarationIndex, DeclarationKey
from echelon_forge_sdk.composition.identity import encode_content_finite_json_bytes

CONTENT_CAPABILITY_BUNDLE_SCHEMA_VERSION = "t11.content_capability_bundle.v1"

# The maintained native capability family vocabulary
# (platform_capability_contracts.h, platform_capability_family_vocabulary()).
PLATFORM_CAPABILITY_FAMILY_VOCABULARY: Tuple[str, ...] = (
    "mobility",
    "sensing",
    "communication",
    "launching",
    "survivability",
    "command",
    "doctrine",
)


@dataclass(frozen=True)
class PlatformCapabilityKeyVocabularyEntry:
    """One authored capability key and its native family owner."""

    key: str
    native_family: str
    owner_ref: str

    def __post_init__(self) -> None:
        for field_name in ("key", "native_family", "owner_ref"):
            value = getattr(self, field_name)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{field_name} must be a non-empty string")
        if self.native_family not in PLATFORM_CAPABILITY_FAMILY_VOCABULARY:
            raise ValueError(f"native_family is not maintained: {self.native_family!r}")


@dataclass(frozen=True)
class PlatformCapabilityKeyVocabulary:
    """Versioned qualification mapping from authored keys to native families."""

    vocabulary_id: str
    version: str
    entries: Tuple[PlatformCapabilityKeyVocabularyEntry, ...]

    def __post_init__(self) -> None:
        for field_name in ("vocabulary_id", "version"):
            value = getattr(self, field_name)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{field_name} must be a non-empty string")
        entries = tuple(self.entries)
        if not entries:
            raise ValueError("entries must not be empty")
        if any(not isinstance(entry, PlatformCapabilityKeyVocabularyEntry) for entry in entries):
            raise TypeError("entries must contain PlatformCapabilityKeyVocabularyEntry values")
        object.__setattr__(self, "entries", entries)
        try:
            self._entry_index()
        except DeclarationError as error:
            raise ValueError("capability vocabulary keys must be unique") from error

    def _entry_index(self) -> DeclarationIndex:
        index = DeclarationIndex()
        for ordinal, entry in enumerate(self.entries):
            key = DeclarationKey(self.vocabulary_id, entry.key, self.version)
            index.register(Declaration(key, "capability_key", entry.owner_ref, ordinal))
        return index

    def _find_entry(self, key: str) -> Optional[PlatformCapabilityKeyVocabularyEntry]:
        if not isinstance(key, str):
            # Preserve ordinary dict lookup's unhashable-input error.
            hash(key)
            return None
        record = self._entry_index().find(DeclarationKey(self.vocabulary_id, key, self.version))
        return None if record is None else self.entries[record.payload_index]

    @property
    def key_map(self) -> Mapping[str, PlatformCapabilityKeyVocabularyEntry]:
        # Public snapshot retains its historical ordinary dict representation;
        # actual lookup and uniqueness both use common declaration metadata.
        return {
            record.key.local_id: self.entries[record.payload_index]
            for record in self._entry_index().records
        }

    def as_dict(self) -> dict[str, Any]:
        return {
            "vocabulary_id": self.vocabulary_id,
            "version": self.version,
            "entries": [
                {
                    "key": entry.key,
                    "native_family": entry.native_family,
                    "owner_ref": entry.owner_ref,
                }
                for entry in sorted(self.entries, key=lambda item: item.key)
            ],
        }

    @property
    def identity_digest(self) -> str:
        encoded = encode_content_finite_json_bytes(self.as_dict())
        return raw_sha256(encoded)


PLATFORM_CAPABILITY_KEY_VOCABULARY = PlatformCapabilityKeyVocabulary(
    vocabulary_id="echelon_forge.platform_capability_keys",
    version="1",
    entries=tuple(
        PlatformCapabilityKeyVocabularyEntry(
            key=family,
            native_family=family,
            owner_ref="runtime::platform_capabilities::platform_capability_family_vocabulary",
        )
        for family in PLATFORM_CAPABILITY_FAMILY_VOCABULARY
    ),
)

# Content-level rejection reasons (new in this contract).
REJECTION_SCHEMA_VERSION_UNSUPPORTED = "content_capability_bundle_schema_version_unsupported"
REJECTION_DOCUMENT_NOT_OBJECT = "content_capability_bundle_document_must_be_object"
REJECTION_PLATFORM_FAMILY_REQUIRED = "content_capability_bundle_platform_family_required"
REJECTION_REFERENCE_DEFINITION_REQUIRED = (
    "content_capability_bundle_reference_definition_required"
)
REJECTION_DEFINITION_REF_REQUIRED = "content_capability_bundle_definition_ref_required"

# Bundle-shape rejection reasons reused verbatim from the native vocabulary
# so content-face diagnostics stay aligned with the runtime validators.
REJECTION_MISSING_BUNDLE_ID = "platform_capability_bundle_id_required"
REJECTION_MISSING_SOURCE_TYPE_NAME = "platform_capability_bundle_source_type_name_required"
REJECTION_MISSING_CAPABILITIES = "platform_capability_bundle_requires_capabilities"
REJECTION_DUPLICATE_CAPABILITY_ID = "platform_capability_bundle_duplicate_capability_id"
REJECTION_MISSING_TEMPLATE_EVIDENCE = "platform_capability_bundle_template_evidence_required"
REJECTION_MISSING_BUNDLE_EVIDENCE = "platform_capability_bundle_evidence_required"
REJECTION_MISSING_CAPABILITY_ID = "platform_capability_id_required"
REJECTION_MISSING_CAPABILITY_FAMILY = "platform_capability_family_required"
REJECTION_UNSUPPORTED_CAPABILITY_FAMILY = "platform_capability_family_not_maintained"
REJECTION_MISSING_CAPABILITY_TYPE = "platform_capability_type_required"
REJECTION_MISSING_CAPABILITY_EVIDENCE = "platform_capability_evidence_required"
REJECTION_REQUIRED_TYPE = "content_capability_bundle_required_must_be_boolean"
REJECTION_SUPPORTED_TYPE = "content_capability_bundle_supported_must_be_boolean"
REJECTION_UNSUPPORTED_REASON_TYPE = "content_capability_bundle_unsupported_reason_must_be_string"
REJECTION_MISSING_UNSUPPORTED_REASON = "unsupported_platform_capability_reason_required"


@dataclass
class CapabilityBundleValidationDiagnostics:
    """Fail-closed, versioned validation diagnostics for a bundle document."""

    schema_version: str = CONTENT_CAPABILITY_BUNDLE_SCHEMA_VERSION
    valid: bool = False
    fail_closed: bool = False
    rejection_reason: str = ""
    errors: List[str] = field(default_factory=list)

    def reject(self, reason: str) -> None:
        self.valid = False
        self.fail_closed = True
        if not self.rejection_reason:
            self.rejection_reason = reason

    def add_error(self, error: str) -> None:
        self.errors.append(error)


def _is_blank(value: Any) -> bool:
    return not isinstance(value, str) or not value.strip()


def _is_string_list(value: Any) -> bool:
    return isinstance(value, list) and all(isinstance(item, str) for item in value)


def _contains_blank(values: Sequence[str]) -> bool:
    return any(not item.strip() for item in values)


def _reject(
    diagnostics: CapabilityBundleValidationDiagnostics, reason: str, error: str
) -> CapabilityBundleValidationDiagnostics:
    diagnostics.reject(reason)
    diagnostics.add_error(error)
    return diagnostics


def _validate_capability_entry(
    diagnostics: CapabilityBundleValidationDiagnostics,
    index: int,
    capability: Any,
) -> Optional[CapabilityBundleValidationDiagnostics]:
    label = f"capabilities[{index}]"
    if not isinstance(capability, Mapping):
        return _reject(
            diagnostics,
            REJECTION_MISSING_CAPABILITY_ID,
            f"{label} must be an object",
        )
    if _is_blank(capability.get("capability_id")):
        return _reject(
            diagnostics,
            REJECTION_MISSING_CAPABILITY_ID,
            f"{label}: capability_id is required",
        )
    if _is_blank(capability.get("family")):
        return _reject(
            diagnostics,
            REJECTION_MISSING_CAPABILITY_FAMILY,
            f"{label}: family is required",
        )
    if capability["family"] not in PLATFORM_CAPABILITY_FAMILY_VOCABULARY:
        return _reject(
            diagnostics,
            REJECTION_UNSUPPORTED_CAPABILITY_FAMILY,
            f"{label}: family must be one of the maintained platform capability families",
        )
    if _is_blank(capability.get("capability_type")):
        return _reject(
            diagnostics,
            REJECTION_MISSING_CAPABILITY_TYPE,
            f"{label}: capability_type is required",
        )
    evidence_refs = capability.get("evidence_refs")
    if not _is_string_list(evidence_refs) or not evidence_refs or _contains_blank(evidence_refs):
        return _reject(
            diagnostics,
            REJECTION_MISSING_CAPABILITY_EVIDENCE,
            f"{label}: evidence_refs is required and cannot contain blank entries",
        )
    required = capability.get("required", True)
    if type(required) is not bool:
        return _reject(
            diagnostics,
            REJECTION_REQUIRED_TYPE,
            f"{label}: required must be a JSON boolean when present",
        )
    supported = capability.get("supported", True)
    if type(supported) is not bool:
        return _reject(
            diagnostics,
            REJECTION_SUPPORTED_TYPE,
            f"{label}: supported must be a JSON boolean when present",
        )
    unsupported_reason = capability.get("unsupported_reason", "")
    if not isinstance(unsupported_reason, str):
        return _reject(
            diagnostics,
            REJECTION_UNSUPPORTED_REASON_TYPE,
            f"{label}: unsupported_reason must be a string when present",
        )
    if not supported and not unsupported_reason.strip():
        return _reject(
            diagnostics,
            REJECTION_MISSING_UNSUPPORTED_REASON,
            f"{label}: unsupported capabilities must declare unsupported_reason",
        )
    return None


def validate_capability_bundle_document(
    document: Any,
) -> CapabilityBundleValidationDiagnostics:
    """Validate one content capability-bundle document, fail-closed.

    The rejection order mirrors ``validate_capability_bundle`` in
    ``platform_capability_contracts.h`` for the shared checks; content-level
    checks (schema version, platform family, reference definition) run first
    because they gate which contract the rest of the document is read under.
    """

    diagnostics = CapabilityBundleValidationDiagnostics()

    if not isinstance(document, Mapping):
        return _reject(
            diagnostics,
            REJECTION_DOCUMENT_NOT_OBJECT,
            "capability bundle document must be a JSON object",
        )
    if document.get("schema_version") != CONTENT_CAPABILITY_BUNDLE_SCHEMA_VERSION:
        return _reject(
            diagnostics,
            REJECTION_SCHEMA_VERSION_UNSUPPORTED,
            "schema_version must be "
            f"{CONTENT_CAPABILITY_BUNDLE_SCHEMA_VERSION!r}, "
            f"got {document.get('schema_version')!r}",
        )
    if _is_blank(document.get("platform_family")):
        return _reject(
            diagnostics,
            REJECTION_PLATFORM_FAMILY_REQUIRED,
            "platform_family is required",
        )
    if _is_blank(document.get("reference_definition_path")):
        return _reject(
            diagnostics,
            REJECTION_REFERENCE_DEFINITION_REQUIRED,
            "reference_definition_path is required",
        )
    if _is_blank(document.get("definition_ref")):
        return _reject(
            diagnostics,
            REJECTION_DEFINITION_REF_REQUIRED,
            "definition_ref is required",
        )
    if _is_blank(document.get("bundle_id")):
        return _reject(diagnostics, REJECTION_MISSING_BUNDLE_ID, "bundle_id is required")
    if _is_blank(document.get("source_type_name")):
        return _reject(
            diagnostics,
            REJECTION_MISSING_SOURCE_TYPE_NAME,
            "source_type_name is required",
        )

    capabilities = document.get("capabilities")
    if not isinstance(capabilities, list) or not capabilities:
        return _reject(
            diagnostics,
            REJECTION_MISSING_CAPABILITIES,
            "capabilities cannot be empty",
        )
    capability_index = DeclarationIndex()
    for ordinal, capability in enumerate(capabilities):
        # This preflight considers precisely the v1 nonblank string IDs before
        # the subsequent per-entry admission, preserving its rejection order.
        if not isinstance(capability, Mapping):
            continue
        capability_id = capability.get("capability_id")
        if _is_blank(capability_id):
            continue
        key = DeclarationKey("content.capability_bundle", capability_id)
        try:
            capability_index.register(Declaration(key, "capability", f"capabilities[{ordinal}]", ordinal))
        except DeclarationError:
            return _reject(
                diagnostics,
                REJECTION_DUPLICATE_CAPABILITY_ID,
                "capability identifiers must be unique within a bundle",
            )
    if _is_blank(document.get("template_evidence_ref")):
        return _reject(
            diagnostics,
            REJECTION_MISSING_TEMPLATE_EVIDENCE,
            "template_evidence_ref is required",
        )
    evidence_refs = document.get("evidence_refs")
    if not _is_string_list(evidence_refs) or not evidence_refs or _contains_blank(evidence_refs):
        return _reject(
            diagnostics,
            REJECTION_MISSING_BUNDLE_EVIDENCE,
            "evidence_refs is required and cannot contain blank entries",
        )

    for index, capability in enumerate(capabilities):
        rejected = _validate_capability_entry(diagnostics, index, capability)
        if rejected is not None:
            return rejected

    diagnostics.valid = True
    return diagnostics
