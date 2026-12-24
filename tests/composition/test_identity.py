"""Literal contracts plus an independent, builtin-only Node identity oracle.

Only the Node-dependent tests skip when Node is absent. CI can require that gate
with EF_REQUIRE_NODE_IDENTITY_ORACLE=1. Binary64 transport uses exact bit patterns,
not decimal JSON numbers that could round before reaching the oracle.
"""

from __future__ import annotations

from collections import UserDict
from collections.abc import Mapping
import json
import os
from pathlib import Path
import random
import shutil
import struct
import subprocess
import sys
from types import MappingProxyType

import pytest

from echelon_forge_sdk.composition.identity import (
    AUTHORITY_DOMAIN_SEPARATOR,
    CANONICAL_JSON_V2,
    MAX_SAFE_INTEGER,
    IdentityEncodingError,
    authority_digest_sha256,
    canonical_v2_bytes,
    encode_float_free_v2_bytes,
    normalize_canonical_v2,
    require_unicode_scalar,
)
from python.experiment.contracts import ContractError, canonical_bytes, content_digest


ROOT = Path(__file__).resolve().parents[2]
ORACLE = Path(__file__).with_name("identity_oracle.mjs")

CANONICAL_CASES = (
    (None, b"null"),
    (True, b"true"),
    (False, b"false"),
    ([None, True, False, 0, -1, 9007199254740991], b"[null,true,false,0,-1,9007199254740991]"),
    ({"2": "two", "10": "ten", "02": "zero two", "": 0}, b'{"":0,"02":"zero two","10":"ten","2":"two"}'),
    (
        {"z": [3, {"é": None, "a": True}], "中": "x", "A": -9007199254740991},
        '{"A":-9007199254740991,"z":[3,{"a":true,"é":null}],"中":"x"}'.encode("utf-8"),
    ),
    (
        {"\uffff": 1, "\U00010000": 2, "\ue000": [{"\U0001f600": 0, "\uffef": None}]},
        '{"\U00010000":2,"\ue000":[{"\U0001f600":0,"\uffef":null}],"\uffff":1}'.encode("utf-8"),
    ),
    ({"é": 2, "e\u0301": 1}, '{"e\u0301":1,"é":2}'.encode("utf-8")),
    (
        "\x00\x01\b\t\n\f\r\"\\/\u2028\u2029\ufeff\U0001f600",
        '"\\u0000\\u0001\\b\\t\\n\\f\\r\\"\\\\/\u2028\u2029\ufeff\U0001f600"'.encode("utf-8"),
    ),
    ({"\U0010ffff": "\ufffe\uffff", "\x00": "\x7f"}, '{"\\u0000":"\x7f","\U0010ffff":"\ufffe\uffff"}'.encode("utf-8")),
)

# Frozen independently with Node DataView + JSON.stringify, not the Python
# renderer. Large finite binary64 numbers can be integral and therefore rejected;
# this profile does not admit every finite double merely because JSON can print it.
BINARY64_CASES = (
    ("0000000000000000", "ok", "0"),
    ("8000000000000000", "ok", "0"),
    ("0000000000000001", "ok", "5e-324"),
    ("8000000000000001", "ok", "-5e-324"),
    ("000fffffffffffff", "ok", "2.225073858507201e-308"),
    ("0010000000000000", "ok", "2.2250738585072014e-308"),
    ("3eb0c6f7a0b5ed8c", "ok", "9.999999999999997e-7"),
    ("3eb0c6f7a0b5ed8d", "ok", "0.000001"),
    ("3eb0c6f7a0b5ed8e", "ok", "0.0000010000000000000002"),
    ("3fb999999999999a", "ok", "0.1"),
    ("3fd3333333333333", "ok", "0.3"),
    ("3fd5555555555555", "ok", "0.3333333333333333"),
    ("3ff0000000000000", "ok", "1"),
    ("432fffffffffffff", "ok", "4503599627370495.5"),
    ("4330000000000000", "ok", "4503599627370496"),
    ("433fffffffffffff", "ok", "9007199254740991"),
    ("c33fffffffffffff", "ok", "-9007199254740991"),
    ("4340000000000000", "unsafe_integer", None),
    ("c340000000000000", "unsafe_integer", None),
    ("4415af1d78b58c40", "unsafe_integer", None),  # 1e20.
    ("444b1ae4d6e2ef50", "unsafe_integer", None),  # 1e21: no admitted e+21 branch.
    ("7fefffffffffffff", "unsafe_integer", None),
    ("ffefffffffffffff", "unsafe_integer", None),
    ("7ff0000000000000", "nonfinite", None),
    ("fff0000000000000", "nonfinite", None),
    ("7ff8000000000000", "nonfinite", None),
)

AUTHORITY_DIGEST_CASES = (
    ("test.domain", "application/json", b'{"a":1}', "46260bc9eb3a094c064ca41de5208142f1c768a7ed78e389144a37bd581de335"),
    ("test.domain", "application/json", b"", "c6a9d5fb6e1193a5bcde1d2499eb71219043b9c837cdd500fc8500dd629f5d14"),
    ("test.domain", "application/json", b"\x00\xff", "e433c429686bc365fe2e5616935272252cd681dff4ea7bfb978a0aa2e6c71dd4"),
    ("test.domain.changed", "application/json", b'{"a":1}', "69f6762dbf470a47e66735e22a31c028fcea95ef17ae2a8995cfb7494557a721"),
    ("test.domain", "application/octet-stream", b'{"a":1}', "f2e64eb89c33c02efb9b4ae43e4f8b98433474a87d71825d0976fc00f9a9703e"),
)

PARSE_CASES = (
    (b'{"a":1}', "ok"),
    ('{"\U00010000":2,"\ue000":1}'.encode("utf-8"), "ok"),
    (b'{"10":1,"2":2}', "ok"),
    (b'{"a":{"x":1},"b":{"x":2}}', "ok"),
    (b'{"text":"\\\"key\\\":{},[]"}', "ok"),
    (b'\xef\xbb\xbf{}', "bom"),
    (b'{"x":"\xff"}', "invalid_utf8"),
    (b'{"x":"\xed\xa0\x80"}', "invalid_utf8"),
    (b'{"x":}', "invalid_json"),
    (b'{"x":NaN}', "invalid_json"),
    (b'{"a":1,"a":1}', "duplicate"),
    (b'{"a":1,"\\u0061":2}', "duplicate"),
    (b'{"x":[{"a":1,"\\u0061":2}]}', "duplicate"),
    (b'{"\\ud83d\\ude00":1,"\xf0\x9f\x98\x80":2}', "duplicate"),
    (b'[]', "root_object"),
    (b'null', "root_object"),
    (b'{ "a":1}', "noncanonical"),
    (b'{"a":1}\n', "noncanonical"),
    (b'{"x":-0}', "noncanonical"),
    (b'{"x":1.0}', "noncanonical"),
    (b'{"x":1e0}', "noncanonical"),
    (b'{"x":"\\u00e9"}', "noncanonical"),
    (b'{"x":"\\ud800"}', "surrogate"),
    (b'{"\\udfff":0}', "surrogate"),
    (b'{"x":9007199254740992}', "unsafe_integer"),
    (b'{"x":1e400}', "nonfinite"),
)


def _binary64(bits: str) -> float:
    return struct.unpack(">d", bytes.fromhex(bits))[0]


def _binary64_corpus() -> tuple[str, ...]:
    bits = {int(row[0], 16) for row in BINARY64_CASES}
    generator = random.Random(0x5EEDC0DE)
    bits.update(generator.getrandbits(64) for _ in range(12000))
    for exponent in range(0x7FF):
        for mantissa in (0, 1, 0xFFFFFFFFFFFFF):
            bits.add((exponent << 52) | mantissa)
            bits.add(0x8000000000000000 | (exponent << 52) | mantissa)
    return tuple(f"{value:016x}" for value in sorted(bits))


@pytest.fixture(scope="module")
def node_oracle():
    node = shutil.which("node")
    if node is None:
        if os.environ.get("EF_REQUIRE_NODE_IDENTITY_ORACLE") == "1":
            pytest.fail("EF_REQUIRE_NODE_IDENTITY_ORACLE=1 requires an available Node builtin oracle")
        pytest.skip("Node is absent; independent Node conformance was not executed")
    corpus = _binary64_corpus()
    sections = {
        "canonical": [{"op": "canonical", "value": value} for value, _ in CANONICAL_CASES],
        "binary64": [{"op": "binary64", "bits": bits} for bits in corpus],
        "parse": [{"op": "parse", "hex": raw.hex()} for raw, _ in PARSE_CASES],
        "digest": [
            {"op": "digest", "domain": domain, "media_type": media, "payload_hex": payload.hex()}
            for domain, media, payload, _ in AUTHORITY_DIGEST_CASES
        ],
        "scalar_rejection": [
            {"op": "canonical", "value": value}
            for value in ({"x": "\ud800"}, {"\udfff": 1}, {"x": 9007199254740992})
        ],
    }
    requests = [request for section in sections.values() for request in section]
    result = subprocess.run(
        [node, str(ORACLE)],
        input="".join(json.dumps(request, ensure_ascii=True) + "\n" for request in requests),
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
        timeout=30,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    replies = [json.loads(line) for line in result.stdout.splitlines()]
    assert len(replies) == len(requests)
    offset = 0
    answers = {}
    for name, section in sections.items():
        answers[name] = replies[offset:offset + len(section)]
        offset += len(section)
    answers["corpus"] = corpus
    return answers


def test_identity_profile_constants_are_exact_and_distinct_from_experiment_framing() -> None:
    from python.experiment.contracts import DIGEST_DOMAIN_PREFIX, MAX_EXACT_INTEGER

    assert CANONICAL_JSON_V2 == "echelon_forge.canonical_json.v2"
    assert MAX_SAFE_INTEGER == MAX_EXACT_INTEGER == 9007199254740991
    assert AUTHORITY_DOMAIN_SEPARATOR == b"echelon-forge-authority-v1\0"
    assert DIGEST_DOMAIN_PREFIX == b"echelon-forge-experiment-v1\0"


@pytest.mark.parametrize("value,expected", CANONICAL_CASES)
def test_full_and_experiment_profiles_match_literal_canonical_bytes(value, expected) -> None:
    assert canonical_v2_bytes(value) == expected
    assert canonical_bytes(value) == expected
    assert encode_float_free_v2_bytes(value) == expected


@pytest.mark.parametrize("bits,category,expected", BINARY64_CASES)
def test_binary64_has_literal_spelling_or_explicit_admission_rejection(bits, category, expected) -> None:
    value = _binary64(bits)
    if category == "ok":
        assert canonical_v2_bytes({"n": value}) == b'{"n":' + expected.encode("ascii") + b"}"
    else:
        detail = (
            "non-finite number is forbidden" if category == "nonfinite" else
            "integer-valued float outside exact cross-language range must be a decimal string"
        )
        with pytest.raises(IdentityEncodingError) as raised:
            canonical_v2_bytes({"n": value})
        assert raised.value.args == ("$.n: " + detail,)


@pytest.mark.parametrize("value", [9007199254740992, -9007199254740992, 2**100, -(2**100)])
def test_python_integer_admission_never_rounds_into_binary64(value) -> None:
    with pytest.raises(IdentityEncodingError) as raised:
        canonical_v2_bytes({"n": value})
    assert str(raised.value) == "$.n: integer outside exact cross-language range must be a decimal string"
    with pytest.raises(ContractError) as raised:
        canonical_bytes({"n": value})
    assert str(raised.value) == "$.n: integer outside the exact cross-language range"


def test_normalization_detaches_and_utf16_orders_containers_without_normalizing_text() -> None:
    shared = [1, {"é": "e\u0301"}]
    source = UserDict({"\ue000": shared, "\U00010000": shared, "": True})
    normalized = normalize_canonical_v2(source)
    assert type(normalized) is dict and list(normalized) == ["", "\U00010000", "\ue000"]
    assert normalized["\U00010000"] is not normalized["\ue000"]
    assert type(normalized["\ue000"]) is list
    shared[1]["é"] = "é"
    shared.append(2)
    assert normalized["\ue000"] == [1, {"é": "e\u0301"}]
    assert canonical_v2_bytes("é") != canonical_v2_bytes("e\u0301")
    value = "\U0010ffff\ufffe\uffff\x00"
    assert require_unicode_scalar(value, "owner") is value


def test_empty_keys_and_tuple_arrays_remain_experiment_policy_not_snapshot_admission() -> None:
    value = {"": (1, {"": (True, None)})}
    assert canonical_bytes(value) == b'{"":[1,{"":[true,null]}]}'
    with pytest.raises(IdentityEncodingError) as raised:
        canonical_v2_bytes(value)
    assert str(raised.value) == "$.: unsupported JSON value tuple"
    mapping = MappingProxyType({"x": [1]})
    assert canonical_v2_bytes(mapping) == b'{"x":[1]}'
    with pytest.raises(ContractError) as raised:
        canonical_bytes(mapping)
    assert str(raised.value) == "$: objects must be plain dicts"


@pytest.mark.parametrize("value", [0.0, -0.0, 1.0, 0.1, float("nan"), float("inf"), float("-inf")])
def test_experiment_always_rejects_floats_before_common_emission(value) -> None:
    with pytest.raises(ContractError) as raised:
        canonical_bytes({"x": [value]})
    assert raised.value.args == ("$.x[0]: floats are outside the experiment digest profile",)


@pytest.mark.parametrize(
    "value,full_message,experiment_message",
    [
        ({1: "x"}, "$: object keys must be strings", "$: object keys must be strings"),
        ({"x": object()}, "$.x: unsupported JSON value object", "$.x: unsupported value object"),
        ({"x": {1}}, "$.x: unsupported JSON value set", "$.x: unsupported value set"),
        ({"x": b"x"}, "$.x: unsupported JSON value bytes", "$.x: unsupported value bytes"),
        ({"x": "\ud800"}, "$.x: lone UTF-16 surrogate is forbidden", "$.x: lone UTF-16 surrogate"),
        ({"\udfff": 0}, "$.<key>: lone UTF-16 surrogate is forbidden", "$.<key>: lone UTF-16 surrogate"),
        ({"x": "\ud800\udc00"}, "$.x: lone UTF-16 surrogate is forbidden", "$.x: lone UTF-16 surrogate"),
        ({"x": MappingProxyType({})}, None, "$.x: objects must be plain dicts"),
    ],
)
def test_owner_error_classes_messages_and_paths_remain_explicit(value, full_message, experiment_message) -> None:
    if full_message is not None:
        with pytest.raises(IdentityEncodingError) as raised:
            canonical_v2_bytes(value)
        assert raised.value.args == (full_message,)
    else:
        assert canonical_v2_bytes(value) == b'{"x":{}}'
    with pytest.raises(ContractError) as raised:
        canonical_bytes(value)
    assert raised.value.args == (experiment_message,)


def test_full_key_preflight_and_sorted_values_do_not_replace_experiment_input_order_errors() -> None:
    value = {"z": object(), "a": float("nan")}
    with pytest.raises(IdentityEncodingError) as raised:
        canonical_v2_bytes(value)
    assert str(raised.value) == "$.a: non-finite number is forbidden"
    with pytest.raises(ContractError) as raised:
        canonical_bytes(value)
    assert str(raised.value) == "$.z: unsupported value object"
    value[1] = "bad key"
    with pytest.raises(IdentityEncodingError) as raised:
        normalize_canonical_v2(value, "owner")
    assert str(raised.value) == "owner: object keys must be strings"
    with pytest.raises(ContractError) as raised:
        canonical_bytes(value)
    assert str(raised.value) == "$.z: unsupported value object"


def test_normalization_rejects_repeated_mapping_iteration_before_a_second_value_read() -> None:
    reads = []

    class RepeatedKey(UserDict):
        def __iter__(self):
            return iter(("x", "x"))

        def __getitem__(self, key):
            reads.append(key)
            return 1

    with pytest.raises(IdentityEncodingError) as raised:
        normalize_canonical_v2(RepeatedKey({"x": 1}), "owner")
    assert raised.value.args == ("owner: duplicate object key 'x'",)
    assert reads == ["x"]


def test_scalar_and_container_subclasses_are_not_narrowed_to_exact_builtin_types() -> None:
    class Integer(int):
        pass

    class Fraction(float):
        pass

    class Text(str):
        pass

    class Array(list):
        def __deepcopy__(self, memo):
            raise AssertionError("canonical encoding does not deepcopy")

    class Object(dict):
        def __deepcopy__(self, memo):
            raise AssertionError("canonical encoding does not deepcopy")

    number, text = Integer(7), Text("é")
    value = Object({Text(""): Array([number, text, True])})
    assert normalize_canonical_v2(value)[""][0] is number
    assert normalize_canonical_v2(value)[""][1] is text
    assert canonical_v2_bytes(value) == canonical_bytes(value) == '{"":[7,"é",true]}'.encode("utf-8")
    assert canonical_v2_bytes(Fraction(0.125)) == b"0.125"
    with pytest.raises(ContractError, match="floats are outside"):
        canonical_bytes(Fraction(0.125))


def test_numeric_subclass_hooks_retain_owner_specific_behavior_outside_node_vectors() -> None:
    class Integer(int):
        def __str__(self):
            return "custom-int"

    class Fraction(float):
        def __repr__(self):
            return "custom-float"

    # Historical Python hook behavior is preserved, not claimed as ECMAScript
    # conformance for arbitrary user-defined numeric formatting methods.
    assert canonical_v2_bytes(Integer(7)) == b"custom-int"
    assert canonical_bytes(Integer(7)) == b"7"
    assert canonical_v2_bytes(Fraction(0.125)) == b"custom-float"


def test_scalar_mapping_keeps_each_owner_profile_dispatch_without_a_new_profile() -> None:
    class ScalarMapping(str, Mapping):
        def __iter__(self):
            return iter(("x",))

        def __getitem__(self, key):
            return 1

        def __len__(self):
            return 1

    value = ScalarMapping("scalar")
    assert canonical_v2_bytes(value) == b'"scalar"'
    assert canonical_bytes(value) == b'{"x":1}'


def test_experiment_does_not_repeat_its_range_prevalidation_inside_common_emission() -> None:
    calls = []

    class Integer(int):
        def __abs__(self):
            calls.append("range")
            return 7

    assert canonical_bytes({"n": Integer(7)}) == b'{"n":7}'
    assert calls == ["range"]


def test_mapping_access_and_numeric_hook_errors_are_not_remapped_as_profile_errors() -> None:
    class BrokenMapping(UserDict):
        def __getitem__(self, key):
            raise LookupError("mapping read")

    class BrokenInteger(int):
        def __str__(self):
            raise LookupError("number format")

    for value, expected in ((BrokenMapping({"x": 1}), "mapping read"), (BrokenInteger(1), "number format")):
        with pytest.raises(LookupError) as raised:
            canonical_v2_bytes(value)
        assert raised.value.args == (expected,)


def test_identity_has_no_owner_depth_64_cap_and_retains_recursion_failure_class() -> None:
    value = 1
    for _ in range(65):
        value = [value]
    expected = b"[" * 65 + b"1" + b"]" * 65
    assert canonical_v2_bytes(value) == canonical_bytes(value) == expected
    cyclic = []
    cyclic.append(cyclic)
    for encode in (normalize_canonical_v2, canonical_v2_bytes, canonical_bytes):
        with pytest.raises(RecursionError):
            encode(cyclic)


@pytest.mark.parametrize("domain,media,payload,expected", AUTHORITY_DIGEST_CASES)
def test_authority_digest_has_literal_framing_and_does_not_reparse_raw_bytes(domain, media, payload, expected) -> None:
    assert authority_digest_sha256(domain, media, payload) == expected


@pytest.mark.parametrize(
    "domain,media,payload,message",
    [
        (None, "application/json", b"", "domain must be a non-empty UTF-8 string without NUL"),
        ("", "application/json", b"", "domain must be a non-empty UTF-8 string without NUL"),
        ("a\0b", "application/json", b"", "domain must be a non-empty UTF-8 string without NUL"),
        ("a", "", b"", "media_type must be a non-empty UTF-8 string without NUL"),
        ("a", "x\0y", b"", "media_type must be a non-empty UTF-8 string without NUL"),
        ("\ud800", "application/json", b"", "domain: lone UTF-16 surrogate is forbidden"),
        ("a", "\udfff", b"", "media_type: lone UTF-16 surrogate is forbidden"),
        ("a", "application/json", bytearray(), "payload_bytes must be bytes"),
        ("a", "application/json", "{}", "payload_bytes must be bytes"),
    ],
)
def test_digest_frame_admission_has_exact_errors(domain, media, payload, message) -> None:
    with pytest.raises(IdentityEncodingError) as raised:
        authority_digest_sha256(domain, media, payload)
    assert raised.value.args == (message,)


def test_experiment_keeps_literal_digest_prefix_and_domain_errors() -> None:
    assert content_digest("experiment.snapshot-ref", {"a": 1}) == "a69297f7b958d3053cd59596af4320f63939083f15f2337bd1f9dc283d195c0d"
    assert content_digest("experiment.branch-ref", {"a": 1}) == "e4ea65d2915132d6be1e81fa48adcf91cd584b4ad767117c5185db156e6a9da4"
    for domain in (None, "", "x\0y"):
        with pytest.raises(ContractError) as raised:
            content_digest(domain, {"a": 1})
        assert raised.value.args == ("digest domain must be a non-empty string without NUL",)
    with pytest.raises(UnicodeEncodeError):
        content_digest("\ud800", {"a": 1})
    with pytest.raises(TypeError):
        content_digest(1, {"a": 1})


def test_authority_adapter_retains_owner_class_and_parser_duplicate_constant_context() -> None:
    from python.runtime_contracts.authority_identity import (
        AuthorityContractError,
        canonical_json_bytes,
        parse_canonical_json_bytes,
    )

    with pytest.raises(AuthorityContractError) as raised:
        canonical_json_bytes({"x": object()})
    assert raised.value.args == ("$.x: unsupported JSON value object",)
    assert not isinstance(raised.value, IdentityEncodingError)
    assert raised.value.__cause__ is None
    for raw, detail in (
        (b'{"a":1,"\\u0061":2}', "duplicate object key: 'a'"),
        (b'{"x":NaN}', "non-finite JSON constant: NaN"),
    ):
        with pytest.raises(AuthorityContractError) as raised:
            parse_canonical_json_bytes(raw)
        assert raised.value.args == ("invalid UTF-8/JSON authority payload: " + detail,)
        assert type(raised.value.__cause__) is AuthorityContractError
        assert raised.value.__cause__.args == (detail,)


@pytest.mark.parametrize("raw,category", PARSE_CASES)
def test_authority_parser_has_independent_literal_acceptance_and_rejection(raw, category) -> None:
    from python.runtime_contracts.authority_identity import AuthorityContractError, parse_canonical_json_bytes

    if category == "ok":
        assert type(parse_canonical_json_bytes(raw)) is dict
    else:
        with pytest.raises(AuthorityContractError):
            parse_canonical_json_bytes(raw)


def test_node_scalar_bytes_and_digest_frames_match_independent_literals(node_oracle) -> None:
    for (_, expected), reply in zip(CANONICAL_CASES, node_oracle["canonical"], strict=True):
        assert reply == {"status": "ok", "hex": expected.hex()}
    for (*_, expected), reply in zip(AUTHORITY_DIGEST_CASES, node_oracle["digest"], strict=True):
        assert reply == {"status": "ok", "digest": expected}
    assert node_oracle["scalar_rejection"] == [
        {"status": "error", "code": "surrogate"},
        {"status": "error", "code": "surrogate"},
        {"status": "error", "code": "unsafe_integer"},
    ]


def test_node_parser_has_its_own_decoded_duplicate_and_canonical_byte_gate(node_oracle) -> None:
    for (raw, category), reply in zip(PARSE_CASES, node_oracle["parse"], strict=True):
        expected = {"status": "ok", "hex": raw.hex()} if category == "ok" else {"status": "error", "code": category}
        assert reply == expected, raw


def test_binary64_corpus_matches_independent_node_admission_and_spelling(node_oracle) -> None:
    corpus = node_oracle["corpus"]
    assert len(corpus) >= 24000
    counts = {"ok": 0, "unsafe_integer": 0, "nonfinite": 0}
    for bits, reply in zip(corpus, node_oracle["binary64"], strict=True):
        value = _binary64(bits)
        category = "ok" if reply["status"] == "ok" else reply["code"]
        counts[category] += 1
        if category == "ok":
            assert canonical_v2_bytes(value) == reply["text"].encode("ascii"), bits
        else:
            with pytest.raises(IdentityEncodingError) as raised:
                canonical_v2_bytes(value)
            expected = (
                "$: non-finite number is forbidden" if category == "nonfinite" else
                "$: integer-valued float outside exact cross-language range must be a decimal string"
            )
            assert raised.value.args == (expected,), bits
    assert counts["ok"] > 12000 and counts["unsafe_integer"] > 11000 and counts["nonfinite"] >= 3
    replies = dict(zip(corpus, node_oracle["binary64"], strict=True))
    for bits, category, text in BINARY64_CASES:
        expected = {"status": "ok", "text": text} if category == "ok" else {"status": "error", "code": category}
        assert replies[bits] == expected


def test_identity_and_experiment_import_and_emit_without_runtime_tools_or_node() -> None:
    code = """
import importlib.abc, sys
sys.path.insert(0, sys.argv[1])
class Block(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname.split('.')[0] in {'ef_py','numpy','gymnasium','torch','stable_baselines3','jsonschema','tools'} or fullname == 'python.runtime_bootstrap':
            raise AssertionError('unexpected dependency: ' + fullname)
sys.meta_path.insert(0, Block())
import subprocess
def no_process(*args, **kwargs):
    raise AssertionError('identity must not start Node or another process')
subprocess.Popen = no_process
from echelon_forge_sdk.composition.identity import canonical_v2_bytes
from python.experiment.contracts import canonical_bytes
assert canonical_v2_bytes({'n':.125}) == b'{"n":0.125}'
assert canonical_bytes({'':(True,None,7)}) == b'{"":[true,null,7]}'
"""
    result = subprocess.run([sys.executable, "-I", "-B", "-c", code, str(ROOT)], capture_output=True, text=True, check=False)
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize("value", [
    {"\U00010000": -0.0, "\ue000": 1.0, "empty": "", "nested": [42, True, None]},
    {"text": "é中", "exponent": 1e-7, "n": 9007199254740992},
])
def test_distinct_python_number_profiles_preserve_legacy_bytes(value):
    from echelon_forge_sdk.composition.identity import (
        encode_ascii_escaped_python_json_v1_bytes,
        encode_codepoint_finite_json_bytes,
    )
    assert encode_codepoint_finite_json_bytes(value) == json.dumps(
        value, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",", ":")
    ).encode("utf-8")
    assert encode_ascii_escaped_python_json_v1_bytes(value) == json.dumps(
        value, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")


def test_finite_profile_does_not_reseal_nonfinite_value():
    from echelon_forge_sdk.composition.identity import encode_codepoint_finite_json_bytes
    with pytest.raises(ValueError):
        encode_codepoint_finite_json_bytes({"invalid": float("inf")})


def test_runtime_v1_nfc_int64_profile_is_distinct_and_detached():
    from echelon_forge_sdk.composition.identity import canonical_v1_bytes, normalize_v1_value
    value = {"z": [-(2**63), 2**63 - 1], "e\u0301": "e\u0301", "a": True}
    expected = '{"a":true,"z":[-9223372036854775808,9223372036854775807],"é":"é"}'.encode("utf-8")
    assert canonical_v1_bytes(value) == expected
    detached = normalize_v1_value(value)
    value["z"][0] = 0
    assert detached["z"][0] == -(2**63)
    with pytest.raises(ValueError, match="signed 64-bit"):
        canonical_v1_bytes(2**63)
    with pytest.raises(ValueError, match="floating-point"):
        canonical_v1_bytes(1.0)
    with pytest.raises(ValueError, match="NFC object-key collision"):
        canonical_v1_bytes({"e\u0301": 1, "é": 2})
    assert canonical_v1_bytes({"\ue000": 1, "\U00010000": 2}) == '{"\ue000":1,"\U00010000":2}'.encode("utf-8")


def test_duplicate_decoded_json_keys_rejected():
    from echelon_forge_sdk.composition.identity import reject_duplicate_json_pairs
    with pytest.raises(ValueError, match="duplicate decoded object key"):
        json.loads(r'{"x": 1, "\u0078": 2}', object_pairs_hook=reject_duplicate_json_pairs)
