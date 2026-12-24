"""Actual integer UTF-16 native bytes versus literals and full Python v2.

The explicit JSON probe uses a parsed cursor, not raw Authority admission. Thus
integer -0 can become zero here; Authority's existing lexical screening remains
separately tested. Native floating kinds, including 1.0, are rejected rather than
pretending this source consumer implements the full binary64 writer.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess

import pytest

from echelon_forge_sdk.composition.identity import canonical_v2_bytes


CASES = (
    ("null", b"null"), ("true", b"true"), ("false", b"false"),
    ("0", b"0"), ("-0", b"0"), ("-9007199254740991", b"-9007199254740991"),
    ("9007199254740991", b"9007199254740991"),
    ('{"z":[null,true,false,1],"a":{}}', b'{"a":{},"z":[null,true,false,1]}'),
    ('{"2":2,"10":10,"":0}', b'{"":0,"10":10,"2":2}'),
    ('{"\\ue000":1,"\\ud800\\udc00":2}', '{"\U00010000":2,"\ue000":1}'.encode()),
    ('{"\\u0001":1,"\\u0000":0,"a":2}', b'{"\\u0000":0,"\\u0001":1,"a":2}'),
    ('{"e\\u0301":"é","é":"e\\u0301"}', '{"e\u0301":"é","é":"e\u0301"}'.encode()),
    ('"\\\"\\\\/\\b\\f\\n\\r\\t\\u0001\\u2028\\u2029"', '"\\\"\\\\/\\b\\f\\n\\r\\t\\u0001\u2028\u2029"'.encode()),
)


@pytest.mark.parametrize("source,expected", CASES)
def test_python_integer_identity_vectors_are_literal(source, expected) -> None:
    assert canonical_v2_bytes(json.loads(source)) == expected


def test_explicit_native_integer_encoder_matches_literal_bytes_and_declared_rejections() -> None:
    path = os.environ.get("EF_COMPOSITION_JSON_PATH_PROBE")
    if not path:
        pytest.skip("native integer identity gate not executed: set EF_COMPOSITION_JSON_PATH_PROBE")
    probe = Path(path).resolve()
    assert probe.is_file(), "configured JSON probe is missing: " + str(probe)
    rejected = (
        ('{"x":[9007199254740992]}', "kernel.identity.number_out_of_range", "$.x[0]"),
        ('{"x":-9007199254740992}', "kernel.identity.number_out_of_range", "$.x"),
        ("18446744073709551615", "kernel.identity.number_out_of_range", "$"),
        ("1.0", "kernel.identity.noninteger_number", "$"),
        ("1e0", "kernel.identity.noninteger_number", "$"),
        ('{"x":1.5}', "kernel.identity.noninteger_number", "$.x"),
        ('{"a":1,"\\u0061":2}', "kernel.json.duplicate_key", "$.a"),
    )
    sources = [source for source, _ in CASES] + [source for source, *_ in rejected]
    commands = "".join("identity " + source.encode().hex() + "\n" for source in sources)
    result = subprocess.run([str(probe)], input=commands, capture_output=True, text=True, encoding="ascii", timeout=15)
    assert result.returncode == 0, result.stderr
    facts = [line.split() for line in result.stdout.splitlines()]
    assert len(facts) == len(sources)
    for (source, expected), fact in zip(CASES, facts[:len(CASES)], strict=True):
        assert fact == ["canonical", expected.hex()], source
    for (source, code, path), fact in zip(rejected, facts[len(CASES):], strict=True):
        assert fact[0] == "err", (source, fact)
        assert bytes.fromhex(fact[1]).decode() == code, (source, fact)
        assert bytes.fromhex(fact[2]).decode() == path, (source, fact)
