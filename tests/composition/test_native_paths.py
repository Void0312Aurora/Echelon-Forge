"""Independent lookup vectors for Python paths and the native JSON cursor.

Set EF_COMPOSITION_JSON_PATH_PROBE to an explicitly built source-consumer probe.
This suite never discovers an unrelated binary or starts a native build. Only the
native gate skips without that explicit executable; the Python vectors still run.

The shared domain is existing-only, read-only traversal of parsed JSON with str
members and non-negative int indexes. Integer value reads stay within int64;
floating values have kind-only native observations. Native signedness, paths and
four diagnostic fields are independently pinned, not invented as Python metadata.
Opaque values, cycles, updates, Mapping-only traversal, owner bool admission and
negative-index behavior have Python/owner tests, not claimed native parity here.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
import os
from pathlib import Path
import subprocess
from typing import Any

import pytest

from echelon_forge_sdk.composition.paths import ExistingPathError, lookup_dict_list_path


Step = str | int
Fact = tuple[str, ...]


def _hex(value: str) -> str:
    return value.encode("utf-8").hex() or "_"


def _ok(kind: str, path: str, size: int = 0, reader: str = "none", value: str | None = None) -> Fact:
    return "ok", kind, _hex(path), str(size), reader, "-" if value is None else _hex(value)


def _error(code: str, path: str, subject: str, detail: str) -> Fact:
    return "err", *(_hex(field) for field in (code, path, subject, detail))


@dataclass(frozen=True)
class PathCase:
    name: str
    source: str
    path: tuple[Step, ...]
    expected_type: type | None
    expected_value: Any
    native: Fact


ROWS = '{"rows":[{"name":"alpha","enabled":true,"count":-2},null,[]]}'

# These are literal expectations, not results obtained from either implementation.
# Python int deliberately covers both native integer kinds without conflating bool.
CASES = (
    PathCase("empty-object-root", "{}", (), dict, {}, _ok("object", "$", 0)),
    PathCase("empty-array-root", "[]", (), list, [], _ok("array", "$", 0)),
    PathCase("null-root", "null", (), type(None), None, _ok("null", "$", reader="null", value="null")),
    PathCase("true-root", "true", (), bool, True, _ok("boolean", "$", reader="boolean", value="true")),
    PathCase("false-root", "false", (), bool, False, _ok("boolean", "$", reader="boolean", value="false")),
    PathCase("positive-int-root", "7", (), int, 7, _ok("unsigned_integer", "$", reader="int64", value="7")),
    PathCase("negative-int-root", "-7", (), int, -7, _ok("signed_integer", "$", reader="int64", value="-7")),
    PathCase("zero-root", "0", (), int, 0, _ok("unsigned_integer", "$", reader="int64", value="0")),
    PathCase("negative-zero-int-kind", "-0", (), int, 0, _ok("signed_integer", "$", reader="int64", value="0")),
    PathCase("floating-literal-kind", "1.0", (), float, 1.0, _ok("floating", "$")),
    PathCase("floating-exponent-kind", "1e0", (), float, 1.0, _ok("floating", "$")),
    PathCase("empty-string-root", '""', (), str, "", _ok("string", "$", reader="string", value="")),
    PathCase("nested-string", ROWS, ("rows", 0, "name"), str, "alpha",
             _ok("string", "$.rows[0].name", reader="string", value="alpha")),
    PathCase("nested-bool", ROWS, ("rows", 0, "enabled"), bool, True,
             _ok("boolean", "$.rows[0].enabled", reader="boolean", value="true")),
    PathCase("nested-signed-int", ROWS, ("rows", 0, "count"), int, -2,
             _ok("signed_integer", "$.rows[0].count", reader="int64", value="-2")),
    PathCase("nested-null", ROWS, ("rows", 1), type(None), None,
             _ok("null", "$.rows[1]", reader="null", value="null")),
    PathCase("nested-array", ROWS, ("rows", 2), list, [], _ok("array", "$.rows[2]", 0)),
    PathCase("nonempty-array-lookup", ROWS, ("rows",), list,
             [{"name": "alpha", "enabled": True, "count": -2}, None, []], _ok("array", "$.rows", 3)),
    PathCase("nested-object", ROWS, ("rows", 0), dict,
             {"name": "alpha", "enabled": True, "count": -2}, _ok("object", "$.rows[0]", 3)),
    PathCase("array-root-combined-steps", '[{"items":[false,{"x":4}]}]', (0, "items", 1, "x"), int, 4,
             _ok("unsigned_integer", "$[0].items[1].x", reader="int64", value="4")),
    PathCase("numeric-string-member", '{"0":"member","rows":["element"]}', ("0",), str, "member",
             _ok("string", '$["0"]', reader="string", value="member")),
    PathCase("integer-step-is-not-object-key", '{"0":"member"}', (0,), None, None,
             _error("kernel.json.invalid_type", "$", "", "expected array")),
    PathCase("string-step-is-not-array-index", '["element"]', ("0",), None, None,
             _error("kernel.json.invalid_type", "$", "", "expected object")),
    PathCase("escaped-member-path", r'{"a.b":[{"x y":{"quote\"\\\n":false}}]}',
             ("a.b", 0, "x y", 'quote"\\\n'), bool, False,
             _ok("boolean", r'$["a.b"][0]["x y"]["quote\"\\\n"]', reader="boolean", value="false")),
    PathCase("empty-member", '{"":0}', ("",), int, 0,
             _ok("unsigned_integer", '$[""]', reader="int64", value="0")),
    PathCase("unicode-decoded-member-and-value", r'{"\u00e9":"\u96ea"}', ("é",), str, "雪",
             _ok("string", '$["é"]', reader="string", value="雪")),
    PathCase("decomposed-member-stays-distinct", r'{"e\u0301":-1,"\u00e9":2}', ("e\u0301",), int, -1,
             _ok("signed_integer", '$["e\u0301"]', reader="int64", value="-1")),
    PathCase("composed-member-stays-distinct", r'{"e\u0301":-1,"\u00e9":2}', ("é",), int, 2,
             _ok("unsigned_integer", '$["é"]', reader="int64", value="2")),
    PathCase("supplementary-unicode-member", r'{"\ud800\udc00":true}', ("\U00010000",), bool, True,
             _ok("boolean", '$["\U00010000"]', reader="boolean", value="true")),
    PathCase("nul-member-and-value", r'{"a\u0000b":"x\u0000y"}', ("a\0b",), str, "x\0y",
             _ok("string", r'$["a\u0000b"]', reader="string", value="x\0y")),
    PathCase("missing-root-member", "{}", ("missing",), None, None,
             _error("kernel.json.missing_field", "$.missing", "missing", "field is required")),
    PathCase("missing-nested-member", '{"rows":[{}]}', ("rows", 0, "missing"), None, None,
             _error("kernel.json.missing_field", "$.rows[0].missing", "missing", "field is required")),
    PathCase("missing-dotted-member", '{"nested":{}}', ("nested", "a.b"), None, None,
             _error("kernel.json.missing_field", '$.nested["a.b"]', "a.b", "field is required")),
    PathCase("missing-empty-member", "{}", ("",), None, None,
             _error("kernel.json.missing_field", '$[""]', "", "field is required")),
    PathCase("missing-nul-member", "{}", ("a\0b",), None, None,
             _error("kernel.json.missing_field", r'$["a\u0000b"]', "a\0b", "field is required")),
    PathCase("member-on-scalar", '{"x":1}', ("x", "child"), None, None,
             _error("kernel.json.invalid_type", "$.x", "", "expected object")),
    PathCase("element-on-scalar", '{"x":1}', ("x", 0), None, None,
             _error("kernel.json.invalid_type", "$.x", "", "expected array")),
    PathCase("element-on-object", '{"x":{}}', ("x", 0), None, None,
             _error("kernel.json.invalid_type", "$.x", "", "expected array")),
    PathCase("member-on-array", '{"rows":[]}', ("rows", "child"), None, None,
             _error("kernel.json.invalid_type", "$.rows", "", "expected object")),
    PathCase("empty-array-index", "[]", (0,), None, None,
             _error("kernel.json.index_out_of_range", "$[0]", "0", "array index is outside the document")),
    PathCase("array-index-at-size", "[null]", (1,), None, None,
             _error("kernel.json.index_out_of_range", "$[1]", "1", "array index is outside the document")),
    PathCase("nested-array-index", '{"rows":[[]]}', ("rows", 0, 1), None, None,
             _error("kernel.json.index_out_of_range", "$.rows[0][1]", "1", "array index is outside the document")),
    PathCase("first-error-stops-traversal", '{"rows":[{}]}', ("rows", 0, "missing", 0), None, None,
             _error("kernel.json.missing_field", "$.rows[0].missing", "missing", "field is required")),
    PathCase("max-readable-int64", "9223372036854775807", (), int, 9223372036854775807,
             _ok("unsigned_integer", "$", reader="int64", value="9223372036854775807")),
    PathCase("min-readable-int64", "-9223372036854775808", (), int, -9223372036854775808,
             _ok("signed_integer", "$", reader="int64", value="-9223372036854775808")),
    PathCase("member-on-null-root", "null", ("anything",), None, None,
             _error("kernel.json.invalid_type", "$", "", "expected object")),
)


def _command(case: PathCase) -> str:
    tokens = ["lookup", _hex(case.source), str(len(case.path))]
    for step in case.path:
        if isinstance(step, str):
            tokens.extend(("M", _hex(step)))
        elif type(step) is int and step >= 0:
            tokens.extend(("I", str(step)))
        else:
            raise ValueError("native lookup vectors require str members or non-negative int indexes")
    return " ".join(tokens)


def _check_python(case: PathCase) -> bool:
    root = json.loads(case.source)
    before = json.dumps(root, ensure_ascii=True, separators=(",", ":"))
    if case.expected_type is None:
        with pytest.raises(ExistingPathError) as raised:
            lookup_dict_list_path(root, case.path)
        assert raised.value.args == (case.path,)
        accepted = False
    else:
        value = lookup_dict_list_path(root, case.path)
        assert type(value) is case.expected_type
        assert value == case.expected_value
        if not case.path:
            assert value is root
        accepted = True
    assert json.dumps(root, ensure_ascii=True, separators=(",", ":")) == before
    return accepted


@pytest.mark.parametrize("case", CASES, ids=lambda case: case.name)
def test_python_lookup_matches_independent_values_and_missing_paths(case: PathCase) -> None:
    _check_python(case)


@pytest.fixture(scope="module")
def native_json_path_probe() -> Path:
    configured = os.environ.get("EF_COMPOSITION_JSON_PATH_PROBE")
    if not configured:
        pytest.skip("native JSON path gate not executed: set EF_COMPOSITION_JSON_PATH_PROBE to its explicit source-consumer executable")
    probe = Path(configured)
    assert probe.is_file(), f"explicit EF_COMPOSITION_JSON_PATH_PROBE is not a file: {probe}"
    return probe.resolve()


def test_native_cursor_and_python_paths_each_match_independent_full_facts(native_json_path_probe: Path) -> None:
    python_accepted = tuple(_check_python(case) for case in CASES)
    commands = "\n".join(_command(case) for case in CASES) + "\n"
    result = subprocess.run([str(native_json_path_probe)], input=commands, text=True, encoding="ascii",
                            capture_output=True, cwd=native_json_path_probe.parent, timeout=20, check=False)
    assert result.returncode == 0, (result.returncode, result.stdout, result.stderr)
    assert not result.stderr, result.stderr
    facts = tuple(tuple(line.split()) for line in result.stdout.splitlines())
    assert len(facts) == len(CASES), (len(facts), len(CASES), result.stdout)
    for case, native, accepted in zip(CASES, facts, python_accepted):
        assert native == case.native, (case.name, "native versus literal expected", native, case.native)
        assert (native[0] == "ok") is accepted, (case.name, "shared lookup acceptance")
