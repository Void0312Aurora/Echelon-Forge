"""Closed canonical identity profiles, independent of domain authority admission.

Canonical JSON v2 uses Unicode scalars, UTF-16 key ordering, exact safe integers
and finite binary64 ECMAScript spelling. Experiment admits its own float-free
subset before using the same emission walk. Code-point/Python-number, ASCII and
Runtime v1 identities are different profiles; they are not silently re-encoded.
"""

from __future__ import annotations

import hashlib
import json
import math
import unicodedata
from typing import Any, Mapping


SORTED_UTF8_JSON_V1 = "echelon_forge.sorted_utf8_json.v1"
INT64_MIN = -(2**63)
INT64_MAX = 2**63 - 1

CANONICAL_JSON_V2 = "echelon_forge.canonical_json.v2"
MAX_SAFE_INTEGER = 9_007_199_254_740_991
AUTHORITY_DOMAIN_SEPARATOR = b"echelon-forge-authority-v1\x00"


class IdentityEncodingError(ValueError):
    """A value is outside the selected canonical identity profile."""


def _error(path: str, detail: str) -> IdentityEncodingError:
    return IdentityEncodingError(f"{path}: {detail}")


def _number(value: int | float, path: str) -> str:
    if isinstance(value, bool):
        raise _error(path, "boolean is not a number")
    if isinstance(value, int):
        if abs(value) > MAX_SAFE_INTEGER:
            raise _error(path, "integer outside exact cross-language range must be a decimal string")
        return str(value)
    if not math.isfinite(value):
        raise _error(path, "non-finite number is forbidden")
    if value.is_integer() and abs(value) > MAX_SAFE_INTEGER:
        raise _error(path, "integer-valued float outside exact cross-language range must be a decimal string")
    if value == 0:
        return "0"
    text = repr(value).lower()
    negative = text.startswith("-")
    unsigned = text[1:] if negative else text
    if "e" not in unsigned:
        if unsigned.endswith(".0"):
            unsigned = unsigned[:-2]
        return ("-" if negative else "") + unsigned
    significand, exponent_text = unsigned.split("e", 1)
    exponent = int(exponent_text)
    digits = significand.replace(".", "")
    decimal_index = (significand.find(".") if "." in significand else len(significand)) + exponent
    if 1e-6 <= abs(value) < 1e21:
        if decimal_index <= 0:
            fixed = "0." + ("0" * -decimal_index) + digits
        elif decimal_index >= len(digits):
            fixed = digits + ("0" * (decimal_index - len(digits)))
        else:
            fixed = digits[:decimal_index] + "." + digits[decimal_index:]
        if "." in fixed:
            fixed = fixed.rstrip("0").rstrip(".")
        return ("-" if negative else "") + fixed
    mantissa = digits[0] + (("." + digits[1:].rstrip("0")) if digits[1:].rstrip("0") else "")
    sign = "+" if exponent >= 0 else "-"
    return ("-" if negative else "") + mantissa + "e" + sign + str(abs(exponent))


def require_unicode_scalar(value: str, path: str) -> str:
    """Retain exact spelling, rejecting lone surrogates without normalization."""
    if any(0xD800 <= ord(char) <= 0xDFFF for char in value):
        raise _error(path, "lone UTF-16 surrogate is forbidden")
    return value


def normalize_canonical_v2(value: Any, path: str = "$") -> Any:
    """Validate and detach full v2 values in UTF-16 key order, without domain admission."""
    if value is None or isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        _number(value, path)
        return value
    if isinstance(value, str):
        return require_unicode_scalar(value, path)
    if isinstance(value, list):
        return [normalize_canonical_v2(item, f"{path}[{index}]") for index, item in enumerate(value)]
    if isinstance(value, Mapping):
        normalized: dict[str, Any] = {}
        keys: list[str] = []
        for key in value:
            if not isinstance(key, str):
                raise _error(path, "object keys must be strings")
            require_unicode_scalar(key, f"{path}.<key>")
            keys.append(key)
        for key in sorted(keys, key=lambda item: item.encode("utf-16-be")):
            if key in normalized:
                raise _error(path, f"duplicate object key {key!r}")
            normalized[key] = normalize_canonical_v2(value[key], f"{path}.{key}")
        return normalized
    raise _error(path, f"unsupported JSON value {type(value).__name__}")


def _encode(value: Any, path: str = "$", *, float_free: bool = False) -> str:
    if not float_free:
        # Preserve Authority's scalar-before-container dispatch, including
        # subclasses that also register a Mapping protocol. Experiment's
        # already-admitted profile retains its original container-first walk.
        if value is None:
            return "null"
        if isinstance(value, bool):
            return "true" if value else "false"
        if isinstance(value, (int, float)):
            return _number(value, path)
        if isinstance(value, str):
            return json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    if isinstance(value, Mapping):
        keys = sorted(value, key=lambda item: item.encode("utf-16-be"))
        return "{" + ",".join(
            json.dumps(key, ensure_ascii=False) + ":" + _encode(value[key], f"{path}.{key}", float_free=float_free)
            for key in keys
        ) + "}"
    if isinstance(value, (list, tuple) if float_free else list):
        return "[" + ",".join(
            _encode(item, f"{path}[{index}]", float_free=float_free) for index, item in enumerate(value)
        ) + "]"
    if float_free:
        # Owner validation has already excluded floats/unsupported values. Keep
        # its original json.dumps scalar behavior, including integer subclasses.
        return json.dumps(value, ensure_ascii=False, allow_nan=False)
    raise _error(path, f"unsupported JSON value {type(value).__name__}")


def canonical_v2_bytes(value: Any) -> bytes:
    """Encode full v2 after validation; no newline or Unicode normalization."""
    return _encode(normalize_canonical_v2(value)).encode("utf-8")


def encode_float_free_v2_bytes(value: Any) -> bytes:
    """Emit Experiment-admitted float-free values, including its tuple arrays.

    The owner retains admission, error classes and exact digest domain. This
    closed entry is not an unchecked full-v2 encoder or a configurable profile.
    """
    return _encode(value, float_free=True).encode("utf-8")


class DuplicateJsonKeyError(ValueError):
    def __init__(self, key: str):
        self.key = key
        super().__init__(f"duplicate decoded object key {key!r}")


def reject_duplicate_json_pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    """Build a decoded object without accepting duplicate raw JSON members."""
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise DuplicateJsonKeyError(key)
        result[key] = value
    return result


def normalize_v1_nfc(value: str) -> str:
    """Normalize text using the historical Runtime v1 profile."""
    return unicodedata.normalize("NFC", value)


def normalize_v1_value(value: Any, path: str = "$.") -> Any:
    """Detach a v1 value, preserving signed int64, NFC and collision admission."""
    if value is None or isinstance(value, bool):
        return value
    if isinstance(value, int):
        if not INT64_MIN <= value <= INT64_MAX:
            raise ValueError(f"integer outside signed 64-bit range at {path}")
        return value
    if isinstance(value, float):
        raise ValueError(f"floating-point values are forbidden at {path}")
    if isinstance(value, str):
        return normalize_v1_nfc(value)
    if isinstance(value, list):
        return [normalize_v1_value(item, f"{path}[]") for item in value]
    if isinstance(value, dict):
        normalized: dict[str, Any] = {}
        for key, item in value.items():
            if not isinstance(key, str):
                raise ValueError(f"non-string object key at {path}")
            normalized_key = normalize_v1_nfc(key)
            if normalized_key in normalized:
                raise ValueError(f"Unicode NFC object-key collision at {path}.{key}")
            normalized[normalized_key] = normalize_v1_value(item, f"{path}.{key}")
        return normalized
    raise ValueError(f"unsupported JSON type {type(value).__name__} at {path}")


def canonical_v1_bytes(value: Any) -> bytes:
    """Encode the distinct full NFC/int64 v1 profile, not native ASCII admission."""
    return encode_codepoint_finite_json_bytes(normalize_v1_value(value, "$"))


def canonical_v1_sha256(value: Any) -> str:
    return hashlib.sha256(canonical_v1_bytes(value)).hexdigest()


def encode_codepoint_finite_json_bytes(value: Any) -> bytes:
    """Emit owner-admitted code-point ordered, finite Python JSON.

    Owner validation/snapshots remain separate. This is not the Authority v2
    safe-number/UTF-16 profile and does not decide any domain's key admission.
    """
    return encode_codepoint_finite_json_text(value).encode("utf-8")


def _codepoint_finite_json_text(value: Any, *, default=None) -> str:
    return json.dumps(
        value, ensure_ascii=False, allow_nan=False, sort_keys=True,
        separators=(",", ":"), default=default,
    )


def encode_codepoint_finite_json_text(value: Any) -> str:
    """Text variant of the same owner-admitted finite code-point profile."""
    return _codepoint_finite_json_text(value)


def encode_content_finite_json_bytes(value: Any) -> bytes:
    """Emit content identity/seal bytes with its existing container adaptation.

    Content admits detached Mapping values and represents set metadata by
    sorted elements. This is a fixed profile; ordinary finite JSON or v2
    callers do not inherit those container rules.
    """
    def adapt_content_container(item: Any) -> Any:
        if isinstance(item, Mapping):
            return dict(item)
        if isinstance(item, (set, frozenset)):
            return sorted(item)
        raise TypeError(f"unsupported identity value: {type(item).__name__}")

    return _codepoint_finite_json_text(value, default=adapt_content_container).encode("utf-8")


def encode_ascii_finite_json_bytes(value: Any) -> bytes:
    """Emit finite compact ASCII-escaped Python JSON using code-point order.

    Scenario generation and Environment projection ingestion use this spelling.
    Their own value admission and seed/identity framing remain local.
    """
    return json.dumps(
        value, ensure_ascii=True, allow_nan=False, sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")


def encode_ascii_escaped_python_json_v1_bytes(value: Any) -> bytes:
    """Preserve legacy ASCII identities with their exact Python JSON defaults.

    ASCII escaping and Python number spelling are intentionally distinct from
    v2 and the finite-only profile. This emits already-admitted owner values.
    """
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode("utf-8")


def authority_digest_sha256(domain: str, media_type: str, payload_bytes: bytes) -> str:
    """Frame exact already selected payload bytes with the Authority separator."""
    if not isinstance(domain, str) or not domain or "\x00" in domain:
        raise IdentityEncodingError("domain must be a non-empty UTF-8 string without NUL")
    if not isinstance(media_type, str) or not media_type or "\x00" in media_type:
        raise IdentityEncodingError("media_type must be a non-empty UTF-8 string without NUL")
    require_unicode_scalar(domain, "domain")
    require_unicode_scalar(media_type, "media_type")
    if not isinstance(payload_bytes, bytes):
        raise IdentityEncodingError("payload_bytes must be bytes")
    return hashlib.sha256(
        AUTHORITY_DOMAIN_SEPARATOR + domain.encode("utf-8") + b"\x00" + media_type.encode("utf-8") + b"\x00" + payload_bytes
    ).hexdigest()
