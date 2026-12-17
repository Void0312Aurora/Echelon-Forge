"""The tolerant authored-document query is not an admission registry."""
from pathlib import Path
import json

import pytest

from python.content.unit_loadout import find_unit_record


@pytest.mark.parametrize("shape", ["one", "array", "wrapped"])
def test_authored_query_accepts_existing_document_shapes(tmp_path: Path, shape: str):
    item = {"name": "sample", "metadata": {"note": "doc"}}
    doc = item if shape == "one" else [None, item] if shape == "array" else {"units": [None, item]}
    target = tmp_path / "b.json"
    target.write_text(json.dumps(doc), encoding="utf-8")
    # Unreadable/malformed other documents have never been native admission.
    (tmp_path / "a.json").write_bytes(b"{")
    assert find_unit_record("sample", root=tmp_path) == (target, item)
    with pytest.raises(LookupError, match="found 0"):
        find_unit_record("absent", root=tmp_path)


def test_authored_query_rejects_multiple_occurrences_independently_of_file(tmp_path):
    item = {"name": "sample"}
    (tmp_path / "a.json").write_text(json.dumps([item, item]), encoding="utf-8")
    with pytest.raises(LookupError, match="found 2"):
        find_unit_record("sample", root=tmp_path)
    (tmp_path / "a.json").write_text(json.dumps(item), encoding="utf-8")
    (tmp_path / "b.json").write_text(json.dumps({"units": [item]}), encoding="utf-8")
    with pytest.raises(LookupError, match="found 2"):
        find_unit_record("sample", root=tmp_path)
