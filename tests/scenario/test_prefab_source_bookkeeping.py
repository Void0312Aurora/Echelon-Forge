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
    # Timestamp observations remain historical metadata, not content identity.
    # The old product retains what it consumed, but it is not current admission.
    assert not compiled.is_fresh()
    replacement = ScenarioCompiler.compile_path(str(source))
    assert replacement is not compiled
    assert replacement.is_fresh()
    assert compiled.instantiate()["environment"]["zones"][-1]["name"] == "garden"
    assert replacement.instantiate()["environment"]["zones"][-1]["name"] == "orchard"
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
    assert not compiled.is_fresh()
    assert imported_fact.content_digest == hashlib.sha256(raw_prefab).hexdigest()
    with pytest.raises(InputLockError, match="scenario_dependencies_stale"):
        project_compiled_scenario_dependencies(compiled, repo_root=tmp_path)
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


@pytest.mark.parametrize("same_bytes", [False, True])
@pytest.mark.parametrize("nested", [False, True])
@pytest.mark.parametrize("new_suffix", [".json", ".payload"])
def test_retargeted_prefab_locator_is_not_current_old_canonical_input(tmp_path, same_bytes, nested, new_suffix):
    old = _write(tmp_path / "old.json", {"zones": [{"name": "original"}]})
    new = _write(tmp_path / ("new" + new_suffix), {
        "zones": [{"name": "original" if same_bytes else "replacement"}],
    })
    stamp = old.stat()
    os.utime(new, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
    alias = tmp_path / "selected.json"
    _alias(alias, old)
    branch = _write(tmp_path / "branch.json", {"imports": [{"file": alias.name}]})
    source = _write(tmp_path / "source.json", {"imports": [{"file": branch.name if nested else alias.name}]})
    compiled = ScenarioCompiler.compile_path(str(source))
    before = project_compiled_scenario_dependencies(compiled, repo_root=tmp_path)
    prior_facts = compiled.semantic_dependency_facts
    # This test only replaces its exact owned symlink, never either target.
    assert alias.is_symlink() and alias.resolve() == old
    alias.unlink()
    _alias(alias, new)
    assert alias.stat().st_mtime_ns == stamp.st_mtime_ns
    assert not compiled.is_fresh()
    with pytest.raises(InputLockError, match="scenario_dependencies_stale"):
        project_compiled_scenario_dependencies(compiled, repo_root=tmp_path)
    assert compiled.semantic_dependency_facts == prior_facts
    assert compiled.instantiate()["environment"]["zones"][0]["name"] == "original"
    replacement = ScenarioCompiler.compile_path(str(source))
    assert replacement is not compiled and replacement.is_fresh()
    after = project_compiled_scenario_dependencies(replacement, repo_root=tmp_path)
    assert "old.json" in before and "old.json" not in after and new.name in after
    fact = replacement.semantic_dependency_facts[-1]
    assert fact.path == str(alias) and fact.canonical_path == str(new)
    assert fact.digest_profile == ("semantic_json" if new_suffix == ".json" else "raw_bytes")


@pytest.mark.parametrize("same_bytes", [False, True])
def test_retargeted_root_source_requires_fresh_compilation(tmp_path, same_bytes):
    old = _write(tmp_path / "old.json", {"meta": {"input": "original"}})
    new = _write(tmp_path / "new.json", {"meta": {"input": "original" if same_bytes else "replacement"}})
    stamp = old.stat()
    os.utime(new, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
    alias = tmp_path / "scenario.json"
    _alias(alias, old)
    compiled = ScenarioCompiler.compile_path(str(alias))
    assert compiled.is_fresh()
    assert alias.is_symlink() and alias.resolve() == old
    alias.unlink()
    _alias(alias, new)
    assert not compiled.is_fresh()
    with pytest.raises(InputLockError, match="scenario_dependencies_stale"):
        project_compiled_scenario_dependencies(compiled, repo_root=tmp_path)
    replacement = ScenarioCompiler.compile_path(str(alias))
    assert replacement is not compiled and replacement.is_fresh()
    assert replacement.semantic_dependency_facts[0].canonical_path == str(new)
    assert compiled.semantic_dependency_facts[0].canonical_path == str(old)


@pytest.mark.parametrize("broken", ["missing", "self-loop"])
def test_broken_import_locator_is_stale_while_old_target_remains(tmp_path, broken):
    old = _write(tmp_path / "old.json", {"zones": [{"name": "original"}]})
    alias = tmp_path / "selected.json"
    _alias(alias, old)
    source = _write(tmp_path / "source.json", {"imports": [{"file": alias.name}]})
    compiled = ScenarioCompiler.compile_path(str(source))
    assert alias.is_symlink() and alias.resolve() == old
    alias.unlink()
    _alias(alias, tmp_path / "missing.json" if broken == "missing" else alias)
    assert not compiled.is_fresh() and old.is_file()


def test_repointing_locator_to_same_canonical_target_keeps_selection(tmp_path):
    old = _write(tmp_path / "actual.json", {"zones": [{"name": "original"}]})
    alias = tmp_path / "selected.json"
    _alias(alias, old)
    source = _write(tmp_path / "source.json", {"imports": [{"file": alias.name}]})
    compiled = ScenarioCompiler.compile_path(str(source))
    before = project_compiled_scenario_dependencies(compiled, repo_root=tmp_path)
    assert alias.is_symlink() and alias.resolve() == old
    alias.unlink()
    alias.symlink_to(os.path.join(os.curdir, old.name))
    assert alias.resolve(strict=True) == old.resolve(strict=True)
    assert compiled.is_fresh() and ScenarioCompiler.compile_path(str(source)) is compiled
    assert project_compiled_scenario_dependencies(compiled, repo_root=tmp_path) == before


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
    # Current file validation fails before projection's canonical conflict
    # diagnostic; neither occurrence may be laundered into current admission.
    assert not compiled.is_fresh()
    assert len({fact.content_digest for fact in compiled.semantic_dependency_facts[1:]}) == 2
    with pytest.raises(InputLockError, match="scenario_dependencies_stale"):
        project_compiled_scenario_dependencies(compiled, repo_root=tmp_path)


def test_duplicate_canonical_identity_with_conflicting_profiles_rejects(tmp_path):
    source = _write(tmp_path / "source.json", {"imports": [{"file": "prefab.json"}] * 2})
    _write(tmp_path / "prefab.json", {"entities": []})
    compiled = ScenarioCompiler.compile_path(str(source))
    facts = compiled.semantic_dependency_facts
    altered = (*facts[:-1], replace(facts[-1], digest_profile="raw_bytes"))
    # The altered raw profile does not describe the currently selected bytes.
    # Freshness rejects it before any projection or last-write-wins behavior.
    with pytest.raises(InputLockError, match="scenario_dependencies_stale"):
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


def test_recursive_imports_preserve_preorder_occurrences_and_project_root(tmp_path, monkeypatch):
    directory = tmp_path / "prefabs"
    directory.mkdir()
    leaf = _write(tmp_path / "leaf.json", {"zones": [{"name": "leaf"}]})
    _write(directory / "leaf.json", {"zones": [{"name": "wrong-relative-root"}]})
    branch = _write(directory / "branch.json", {
        "zones": [{"name": "branch"}], "imports": [{"file": "leaf.json"}],
    })
    sibling = _write(tmp_path / "sibling.json", {"zones": [{"name": "sibling"}]})
    source = _write(tmp_path / "source.json", {
        "environment": {"zones": [{"name": "root"}]},
        "imports": [{"file": "prefabs/branch.json"}, {"file": sibling.name}],
    })
    reads, original_open = [], open

    def read(path, *args, **kwargs):
        reads.append(path)
        return original_open(path, *args, **kwargs)

    monkeypatch.setattr(merge, "open", read, raising=False)
    compiled = ScenarioCompiler.compile_path(str(source))
    assert reads == [str(branch), str(leaf), str(sibling)]
    assert compiled.imported_files == tuple(reads)
    assert [fact.path for fact in compiled.semantic_dependency_facts] == [str(source), *reads]
    assert [row["name"] for row in compiled.instantiate()["environment"]["zones"]] == [
        "root", "branch", "leaf", "sibling",
    ]
    assert set(project_compiled_scenario_dependencies(compiled, repo_root=tmp_path)) == {
        "source.json", "prefabs/branch.json", "leaf.json", "sibling.json",
    }
    # Expanded data contains no replayable imports, including nested directives.
    assert "imports" not in compiled.instantiate()
    assert ScenarioCompiler.compile_data(compiled.instantiate()).instantiate() == compiled.instantiate()


def test_shared_recursive_leaf_is_read_per_occurrence_not_treated_as_cycle(tmp_path, monkeypatch):
    leaf = _write(tmp_path / "leaf.json", {"zones": [{"name": "shared"}]})
    left = _write(tmp_path / "left.json", {"imports": [{"file": leaf.name}]})
    right = _write(tmp_path / "right.json", {"imports": [{"file": leaf.name}]})
    source = _write(tmp_path / "source.json", {"imports": [{"file": left.name}, {"file": right.name}]})
    reads, original_open = [], open

    def read(path, *args, **kwargs):
        reads.append(path)
        return original_open(path, *args, **kwargs)

    monkeypatch.setattr(merge, "open", read, raising=False)
    compiled = ScenarioCompiler.compile_path(str(source))
    assert reads == [str(left), str(leaf), str(right), str(leaf)]
    assert compiled.imported_files == tuple(reads)
    assert len(compiled.semantic_dependency_facts) == 5
    assert [row["name"] for row in compiled.instantiate()["environment"]["zones"]] == ["shared", "shared"]
    assert len(project_compiled_scenario_dependencies(compiled, repo_root=tmp_path)) == 4


@pytest.mark.parametrize("alias", [False, True])
@pytest.mark.parametrize("file_backed", [False, True])
def test_recursive_cycle_rejects_canonical_ancestor_not_recursion_limit(tmp_path, alias, file_backed):
    source = tmp_path / "source.json"
    back = tmp_path / "back.json"
    branch = _write(tmp_path / "branch.json", {"imports": [{"file": back.name if alias else source.name}]})
    _write(source, {"imports": [{"file": branch.name}]})
    if alias:
        _alias(back, source)
    with pytest.raises(ValueError, match="scenario.prefab.import_cycle") as error:
        if file_backed:
            ScenarioCompiler.compile_path(str(source))
        else:
            ScenarioCompiler.compile_data({"imports": [{"file": branch.name}]})
    assert str(source.resolve()) in str(error.value)
    assert str(branch.resolve()) in str(error.value)
    assert str(source) not in ScenarioCompiler._path_cache


def test_repeated_recursive_leaf_revalidates_second_occurrence(tmp_path, monkeypatch):
    leaf = _write(tmp_path / "leaf.json", {})
    branch = _write(tmp_path / "branch.json", {"imports": [{"file": leaf.name}, {"file": leaf.name}]})
    original_open = open
    payloads = iter([b'{}', b'{"entities":[false]}'])

    def read(path, *args, **kwargs):
        return io.BytesIO(next(payloads)) if path == str(leaf) else original_open(path, *args, **kwargs)

    monkeypatch.setattr(merge, "open", read, raising=False)
    with pytest.raises(ValueError, match="imported scenario prefab"):
        ScenarioCompiler.compile_data({"imports": [{"file": branch.name}]})


def test_inline_diagnostic_path_does_not_create_a_source_cycle(tmp_path):
    prefab = _write(tmp_path / "prefab.json", {"zones": [{"name": "actual-file"}]})
    compiled = ScenarioCompiler.compile_data({"imports": [{"file": prefab.name}]}, source_path=str(prefab))
    assert [row["name"] for row in compiled.instantiate()["environment"]["zones"]] == ["actual-file"]
    assert [fact.role for fact in compiled.semantic_dependency_facts] == ["import"]


@pytest.mark.parametrize("invalid", [[], {"entities": [False]}, {"imports": "not-a-list"}])
def test_recursive_leaf_is_validated_before_publication(tmp_path, invalid):
    leaf = _write(tmp_path / "leaf.json", invalid)
    branch = _write(tmp_path / "branch.json", {"imports": [{"file": leaf.name}]})
    source = _write(tmp_path / "source.json", {"imports": [{"file": branch.name}]})
    with pytest.raises(ValueError, match="(Imported scenario prefab|imported scenario prefab)"):
        ScenarioCompiler.compile_path(str(source))
    assert str(source) not in ScenarioCompiler._path_cache


def test_recursive_duplicate_named_entity_keeps_existing_conflict_rule(tmp_path):
    leaf = _write(tmp_path / "leaf.json", {"entities": [{"name": "same"}]})
    branch = _write(tmp_path / "branch.json", {
        "entities": [{"name": "same"}], "imports": [{"file": leaf.name}],
    })
    with pytest.raises(ValueError, match="merged scenario contains duplicate entity name"):
        ScenarioCompiler.compile_data({"imports": [{"file": branch.name}]})


def test_nested_same_mtime_edit_and_failed_rebuild_preserve_old_product(tmp_path):
    leaf = _write(tmp_path / "leaf.json", {"zones": [{"name": "before"}]})
    branch = _write(tmp_path / "branch.json", {"imports": [{"file": leaf.name}]})
    source = _write(tmp_path / "source.json", {"imports": [{"file": branch.name}]})
    before = ScenarioCompiler.compile_path(str(source))
    assert ScenarioCompiler.compile_path(str(source)) is before
    stamp = leaf.stat()
    _write(leaf, {"zones": [{"name": "after"}]})
    os.utime(leaf, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
    assert not before.is_fresh()
    after = ScenarioCompiler.compile_path(str(source))
    assert after is not before and after.is_fresh()
    leaf.unlink()
    with pytest.raises(FileNotFoundError, match="Scenario import file not found"):
        ScenarioCompiler.compile_path(str(source))
    assert ScenarioCompiler._path_cache[str(source)] is after
    assert before.instantiate()["environment"]["zones"][0]["name"] == "before"
    assert after.instantiate()["environment"]["zones"][0]["name"] == "after"
    _write(leaf, {"zones": [{"name": "repaired"}]})
    repaired = ScenarioCompiler.compile_path(str(source))
    assert repaired.is_fresh() and repaired.instantiate()["environment"]["zones"][0]["name"] == "repaired"


def test_deep_prefab_chain_does_not_depend_on_python_recursion_limit(tmp_path):
    import sys

    depth = sys.getrecursionlimit() + 5
    for index in range(depth):
        _write(tmp_path / f"node-{index}.json", {"imports": [{"file": f"node-{index + 1}.json"}]}
               if index + 1 < depth else {"zones": [{"name": "deep-leaf"}]})
    compiled = ScenarioCompiler.compile_data({"imports": [{"file": "node-0.json"}]})
    assert len(compiled.imported_files) == depth
    assert compiled.instantiate()["environment"]["zones"][0]["name"] == "deep-leaf"


def test_recursive_native_prefab_reaches_independent_real_worlds(tmp_path):
    import ef_py
    from python.simulation.facade_batch import FacadeBatchBackend

    leaf = _write(tmp_path / "aircraft.json", {"entities": [{
        "name": "NestedAircraft", "type": "Aircraft", "side": "Blue", "is_agent": True,
        "pos": [0, 0, 1200], "vel": [0, 180, 0], "heading": 0,
    }]})
    branch = _write(tmp_path / "branch.json", {"imports": [{"file": leaf.name}]})
    compiled = ScenarioCompiler.compile_data({"imports": [{"file": branch.name}]})
    database = str(Path(__file__).resolve().parents[2] / "examples/config/database")
    a = FacadeBatchBackend(database_path=database, compiled_scenario=compiled)
    b = FacadeBatchBackend(database_path=database, compiled_scenario=compiled)
    try:
        left, right = a.reset(), b.reset()
        assert len(left.entity_keys) == len(right.entity_keys) == 1
        assert left.observations[0].z == pytest.approx(1200)
        after = a.step({left.entity_keys[0]: ef_py.PilotAction()})
        assert after.observations[0].sim_time > left.observations[0].sim_time
        assert b.snapshot().observations[0].sim_time == right.observations[0].sim_time
        assert not a.facade.runtime_world_ref_is_current(b.facade.runtime_world_ref(0))
    finally:
        a.close()
        b.close()


def test_retargeted_prefab_changes_new_native_setup_not_retained_execution(tmp_path):
    import ef_py
    from python.simulation.facade_batch import FacadeBatchBackend

    def aircraft(altitude):
        return {"entities": [{"name": "SelectedAircraft", "type": "Aircraft", "side": "Blue",
                              "is_agent": True, "pos": [0, 0, altitude], "vel": [0, 180, 0]}]}

    old = _write(tmp_path / "old.json", aircraft(1200))
    new = _write(tmp_path / "new.json", aircraft(2400))
    stamp = old.stat()
    os.utime(new, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
    alias = tmp_path / "selected.json"
    _alias(alias, old)
    branch = _write(tmp_path / "branch.json", {"imports": [{"file": alias.name}]})
    source = _write(tmp_path / "source.json", {"imports": [{"file": branch.name}]})
    compiled = ScenarioCompiler.compile_path(str(source))
    database = str(Path(__file__).resolve().parents[2] / "examples/config/database")
    retained = FacadeBatchBackend(database_path=database, compiled_scenario=compiled)
    try:
        initial = retained.reset()
        assert initial.observations[0].z == pytest.approx(1200)
        assert alias.is_symlink() and alias.resolve() == old
        alias.unlink()
        _alias(alias, new)
        assert not compiled.is_fresh()
        replacement = ScenarioCompiler.compile_path(str(source))
        candidate = FacadeBatchBackend(database_path=database, compiled_scenario=replacement)
        try:
            changed = candidate.reset()
            assert changed.observations[0].z == pytest.approx(2400)
            assert retained.snapshot().observations[0].z == pytest.approx(1200)
            continued = retained.step({initial.entity_keys[0]: ef_py.PilotAction()})
            assert continued.observations[0].sim_time > initial.observations[0].sim_time
            assert candidate.snapshot().observations[0].sim_time == changed.observations[0].sim_time
        finally:
            candidate.close()
    finally:
        retained.close()
