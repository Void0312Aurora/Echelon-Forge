"""Normal compiler's generic document and resource bookkeeping."""
from __future__ import annotations

from dataclasses import replace
import io
import json
import os
from pathlib import Path

import pytest

from python.runtime_bootstrap import ensure_repo_imports

ensure_repo_imports()

from python.experiment.resolved_input_lock import project_compiled_scenario_dependencies  # noqa: E402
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


@pytest.mark.parametrize("second", [[], {"entities": [False]}])
def test_repeated_import_revalidates_each_read(tmp_path, monkeypatch, second):
    prefab = _write(tmp_path / "prefab.json", {})
    payloads = iter([{}, second])
    reads = []

    def read(path, *args, **kwargs):
        reads.append(path)
        return io.StringIO(json.dumps(next(payloads)))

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
