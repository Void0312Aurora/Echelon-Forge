"""Normal compiler's generic document and resource bookkeeping."""
from __future__ import annotations

from dataclasses import replace
import hashlib
import io
import json
import os
from pathlib import Path

import pytest

from python.runtime_bootstrap import ensure_repo_imports

ensure_repo_imports()

from python.experiment.resolved_input_lock import InputLockError, project_compiled_scenario_dependencies  # noqa: E402
from python.scenario.compiler import ScenarioCompiler, ScenarioDependency  # noqa: E402
from python.scenario.compiler import merge, service  # noqa: E402


@pytest.fixture(autouse=True)
def isolated_root(tmp_path, monkeypatch):
    monkeypatch.setattr(service, "REPO_ROOT", str(tmp_path))
    ScenarioCompiler.clear_cache()
    yield
    ScenarioCompiler.clear_cache()


def _write(path: Path, data) -> Path:
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def test_repeated_occurrences_keep_order_reads_and_observations(tmp_path, monkeypatch):
    prefab = _write(tmp_path / "prefab.json", {"entities": [{"name": ""}], "zones": [{"name": "garden"}]})
    source = _write(tmp_path / "source.json", {
        "entities": [{"name": "display"}],
        "environment": {"zones": [{"name": "base"}]},
        "imports": [{"file": "sub/../prefab.json"}, {"file": ""}, {"file": "prefab.json"}],
    })
    reads = []
    timestamps = []
    original_open = open
    original_mtime = service._mtime_ns

    def read(path, *args, **kwargs):
        reads.append(path)
        return original_open(path, *args, **kwargs)

    def observe(path):
        timestamps.append(path)
        return original_mtime(path)

    monkeypatch.setattr(merge, "open", read, raising=False)
    monkeypatch.setattr(service, "_mtime_ns", observe)
    compiled = ScenarioCompiler.compile_path(str(source))
    assert reads == [str(prefab), str(prefab)]
    assert timestamps == [str(source), str(prefab), str(prefab)]
    assert compiled.imported_files == (str(prefab), str(prefab))
    assert compiled.dependencies == (
        ScenarioDependency(str(source), "source", source.stat().st_mtime_ns),
        ScenarioDependency(str(prefab), "import", prefab.stat().st_mtime_ns),
        ScenarioDependency(str(prefab), "import", prefab.stat().st_mtime_ns),
    )
    assert [fact.path for fact in compiled.semantic_dependency_facts] == [
        str(source), str(prefab), str(prefab),
    ]
    assert len({fact.content_digest for fact in compiled.semantic_dependency_facts[1:]}) == 1
    assert [v["name"] for v in compiled.instantiate()["entities"]] == ["display", "", ""]
    assert [v["name"] for v in compiled.instantiate()["environment"]["zones"]] == [
        "base", "garden", "garden",
    ]
    assert list(project_compiled_scenario_dependencies(compiled, repo_root=tmp_path)) == [
        "prefab.json", "source.json",
    ]
    assert ScenarioCompiler.compile_path(str(source)) is compiled
    assert reads == [str(prefab), str(prefab)]
    before = prefab.stat()
    _write(prefab, {"entities": [{"name": ""}], "zones": [{"name": "orchard"}]})
    os.utime(prefab, ns=(before.st_atime_ns, before.st_mtime_ns))
    # This is still the historical timestamp cache, not pinned content.
    assert compiled.is_fresh()
    assert ScenarioCompiler.compile_path(str(source)) is compiled
    os.utime(prefab, ns=(before.st_atime_ns, before.st_mtime_ns + 1_000_000_000))
    assert not compiled.is_fresh()
    assert ScenarioCompiler.compile_path(str(source)) is not compiled


@pytest.mark.parametrize("filename", ["prefab.payload", "prefab.JSON", ".json"])
def test_non_json_import_retains_raw_dependency_digest(tmp_path, filename):
    raw_prefab = b'{ "entities": [] }\n'
    prefab = tmp_path / filename
    prefab.write_bytes(raw_prefab)
    source = _write(tmp_path / "source.json", {"imports": [{"file": prefab.name}]})

    compiled = ScenarioCompiler.compile_path(str(source))
    imported_fact = compiled.semantic_dependency_facts[1]
    assert imported_fact.digest_profile == "raw_bytes"
    assert imported_fact.content_digest == hashlib.sha256(raw_prefab).hexdigest()

    projection = project_compiled_scenario_dependencies(compiled, repo_root=tmp_path)
    assert projection[filename]["content_digest"] == imported_fact.content_digest
    stamp = prefab.stat()
    prefab.write_bytes(b'{"entities":[]}')
    os.utime(prefab, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
    assert project_compiled_scenario_dependencies(compiled, repo_root=tmp_path) == projection
    ScenarioCompiler.clear_cache()
    replacement = ScenarioCompiler.compile_path(str(source))
    assert project_compiled_scenario_dependencies(replacement, repo_root=tmp_path) != projection


def _alias(link, target):
    try:
        link.symlink_to(target.name)
    except OSError as exc:
        pytest.skip(f"file symlinks unavailable: {exc}")


@pytest.mark.parametrize("target_name", ["actual.json", "actual.payload"])
def test_alias_occurrences_keep_roles_and_canonical_historical_profile(tmp_path, target_name):
    raw = b'{ "entities": [] }\n'
    target = tmp_path / target_name
    target.write_bytes(raw)
    alias = tmp_path / "alias.json"
    _alias(alias, target)
    source = _write(tmp_path / "source.json", {
        "imports": [{"file": alias.name}, {"file": target.name}],
    })
    compiled = ScenarioCompiler.compile_path(str(source))
    facts = compiled.semantic_dependency_facts[1:]
    assert [fact.path for fact in facts] == [str(alias), str(target)]
    assert [fact.role for fact in facts] == ["import", "import"]
    assert {fact.canonical_path for fact in facts} == {str(target.resolve())}
    expected = "semantic_json" if target.suffix == ".json" else "raw_bytes"
    assert {fact.digest_profile for fact in facts} == {expected}
    projection = project_compiled_scenario_dependencies(compiled, repo_root=tmp_path)
    assert set(projection) == {source.name, target.name}
    if expected == "raw_bytes":
        assert projection[target.name]["content_digest"] == hashlib.sha256(raw).hexdigest()


def test_alias_conflicting_canonical_reads_reject_instead_of_last_write_wins(tmp_path, monkeypatch):
    target = _write(tmp_path / "actual.json", {"entities": []})
    alias = tmp_path / "alias.json"
    _alias(alias, target)
    source = _write(tmp_path / "source.json", {
        "imports": [{"file": alias.name}, {"file": target.name}],
    })
    payloads = iter([{}, {"zones": [{"name": "changed"}]}])
    monkeypatch.setattr(merge, "open", lambda *args, **kwargs: io.BytesIO(
        json.dumps(next(payloads)).encode("utf-8")
    ), raising=False)
    compiled = ScenarioCompiler.compile_path(str(source))
    with pytest.raises(InputLockError, match="dependency_identity_conflict"):
        project_compiled_scenario_dependencies(compiled, repo_root=tmp_path)


def test_duplicate_canonical_identity_with_conflicting_profiles_rejects(tmp_path):
    source = _write(tmp_path / "source.json", {"imports": [{"file": "prefab.json"}] * 2})
    _write(tmp_path / "prefab.json", {"entities": []})
    compiled = ScenarioCompiler.compile_path(str(source))
    facts = compiled.semantic_dependency_facts
    altered = (*facts[:-1], replace(facts[-1], digest_profile="raw_bytes"))
    with pytest.raises(InputLockError, match="dependency_identity_conflict"):
        project_compiled_scenario_dependencies(
            replace(compiled, semantic_dependency_facts=altered), repo_root=tmp_path,
        )


@pytest.mark.parametrize("change", ["missing", "role", "order"])
def test_dependency_facts_preserve_repeated_occurrences_and_roles(tmp_path, change):
    _write(tmp_path / "prefab.json", {"entities": []})
    source = _write(tmp_path / "source.json", {"imports": [{"file": "prefab.json"}] * 2})
    compiled = ScenarioCompiler.compile_path(str(source))
    facts = compiled.semantic_dependency_facts
    if change == "missing":
        altered = facts[:-1]
    elif change == "role":
        altered = (*facts[:-1], replace(facts[-1], role="source"))
    else:
        altered = (facts[1], facts[0], facts[2])
    with pytest.raises(InputLockError, match="dependency_facts_incomplete"):
        project_compiled_scenario_dependencies(
            replace(compiled, semantic_dependency_facts=altered), repo_root=tmp_path
        )


@pytest.mark.parametrize("second", [[], {"entities": [False]}])
def test_repeated_import_revalidates_each_read(tmp_path, monkeypatch, second):
    prefab = _write(tmp_path / "prefab.json", {})
    payloads = iter([{}, second])
    reads = []

    def read(path, *args, **kwargs):
        reads.append(path)
        return io.BytesIO(json.dumps(next(payloads)).encode("utf-8"))

    monkeypatch.setattr(merge, "open", read, raising=False)
    with pytest.raises(ValueError, match="(Imported scenario prefab|imported scenario prefab)"):
        ScenarioCompiler.compile_data({"imports": [{"file": "prefab.json"}] * 2})
    assert reads == [str(prefab), str(prefab)]


@pytest.mark.parametrize("local", [True, False])
def test_duplicate_name_error_keeps_phase_and_original_indices(tmp_path, local):
    root = _write(tmp_path / "root.json", {
        "entities": [{"name": "item"}],
        "imports": [{"file": "prefab.json"}],
    })
    prefab = _write(tmp_path / "prefab.json", {
        "entities": [{"name": "item"}, {"name": " item "}] if local else [{"name": "item"}],
    })
    scope = "imported scenario prefab" if local else "merged scenario"
    expected_path = prefab if local else root
    with pytest.raises(ValueError) as error:
        ScenarioCompiler.compile_path(str(root))
    assert str(error.value) == (
        f"{scope} contains duplicate entity name 'item' at entities[0] and "
        f"entities[1]: {expected_path}"
    )


def test_missing_import_remains_source_path_error(tmp_path):
    with pytest.raises(FileNotFoundError) as error:
        ScenarioCompiler.compile_data({"imports": [{"file": "missing.json"}]})
    assert str(error.value) == f"Scenario import file not found: {tmp_path / 'missing.json'}"


def test_inline_compile_not_cached_semantic_mutation_detected(tmp_path):
    prefab = _write(tmp_path / "prefab.json", {"zones": [{"name": "garden"}]})
    raw = {"imports": [{"file": "prefab.json"}]}
    first = ScenarioCompiler.compile_data(raw)
    second = ScenarioCompiler.compile_data(raw)
    assert first is not second
    assert first.dependencies == (
        ScenarioDependency(str(prefab), "import", prefab.stat().st_mtime_ns),
    )
    assert first.is_fresh()
    first.merged_scenario_data["environment"]["zones"][0]["name"] = "changed"
    assert not first.is_fresh()
    assert second.is_fresh()


@pytest.mark.parametrize("role,stamp", [
    ("source", None), ("import", None), ("import", True),
    ("existence", 1), ("unknown", None),
])
def test_dependency_role_cannot_silently_omit_or_add_timestamp(role, stamp):
    with pytest.raises(ValueError):
        ScenarioDependency("fixture.json", role, stamp)


def test_existence_observation_remains_distinct_from_semantic_input(tmp_path):
    source = _write(tmp_path / "source.json", {"entities": []})
    marker = tmp_path / "attribution.txt"
    marker.write_text("original", encoding="utf-8")
    compiled = ScenarioCompiler.compile_path(str(source))
    compiled = replace(compiled, dependencies=(
        *compiled.dependencies, ScenarioDependency(str(marker), "existence"),
    ))
    assert compiled.is_fresh()
    projection = project_compiled_scenario_dependencies(compiled, repo_root=tmp_path)
    assert projection["attribution.txt"] == {"role": "existence_prerequisite", "exists": True}
    assert projection["source.json"]["role"] == "semantic_input"
    marker.write_text("changed", encoding="utf-8")
    assert compiled.is_fresh()
    assert project_compiled_scenario_dependencies(compiled, repo_root=tmp_path) == projection
    marker.unlink()
    assert not compiled.is_fresh()
