"""Normal matrix authoring binds both input roles on benign owner data."""

from dataclasses import replace
import json
from pathlib import Path

import pytest

from python.experiment import air_combat_matrix, cooperative_flight_matrix
from python.experiment.definition import (
    ConfigComposition,
    EvaluationProtocol,
    Experiment,
    ExperimentRegistry,
    ScenarioRef,
    SeedSpec,
)
from python.experiment.matrix_projection import RenderStyle
from tools.maintenance.experiment_matrix import generate


@pytest.fixture(params=[
    ("air_combat", air_combat_matrix),
    ("cooperative_flight", cooperative_flight_matrix),
], ids=["single-base-matrix", "multi-base-matrix"])
def authoring_matrix(request, monkeypatch):
    name, owner = request.param
    registry = ExperimentRegistry()
    registry.register_config_base("example_base", {
        "display": {"label": "sample", "enabled": False},
        "items": [1, 2],
        "count": 1,
    })
    registry.register_evaluation_protocol(EvaluationProtocol("example_protocol", "Benign fixture"))
    experiment = Experiment(
        "example_entry",
        ScenarioRef("fixtures/example.json"),
        ConfigComposition("example_base", {"display": {"enabled": True}, "items": [3], "ratio": 1.0}),
        SeedSpec(),
        "example_protocol",
    )
    registry.register_experiment(experiment)
    entry = owner.MatrixEntry(
        experiment=experiment,
        output_path=f"{owner.MATRIX_DIR}/example_entry.json",
        render=RenderStyle(),
    )
    monkeypatch.setattr(owner, "REGISTRY", registry)
    spec = replace(
        generate.MATRIX_SPECS[name],
        config_base_ids=registry.config_base_ids,
        entries=lambda: (entry,),
    )
    monkeypatch.setitem(generate.MATRIX_SPECS, name, spec)
    return name, owner, registry, entry


def test_manifest_check_write_share_bound_owner_projection(authoring_matrix, tmp_path: Path):
    name, owner, registry, entry = authoring_matrix
    before = registry.experiments
    plan = owner.resolve_entry(entry)
    assert plan.protocol.name == "example_protocol"
    assert plan.experiment is entry.experiment

    manifest = generate.manifest_payload(name)
    item = manifest["entries"][0]
    assert item["config_base"] == "example_base"
    assert item["evaluation_protocol"] == "example_protocol"
    assert item["output"] == entry.output_path

    target = tmp_path / entry.output_path
    assert generate.check_outputs(tmp_path, name) == 1
    assert not target.exists()
    assert generate.write_outputs(tmp_path, name) == 0
    initial = target.read_bytes()
    parsed = json.loads(initial)
    assert parsed == {
        "display": {"label": "sample", "enabled": True},
        "items": [3],
        "count": 1,
        "ratio": 1.0,
    }
    assert type(parsed["count"]) is int
    assert type(parsed["ratio"]) is float
    assert list(parsed) == ["display", "items", "count", "ratio"]
    assert generate.write_outputs(tmp_path, name) == 0
    assert target.read_bytes() == initial
    assert generate.check_outputs(tmp_path, name) == 0

    detached = owner.composed_config(entry)
    detached["display"]["label"] = "changed"
    detached["items"].append(9)
    assert json.loads(target.read_bytes())["display"]["label"] == "sample"
    assert owner.composed_config(entry)["items"] == [3]
    assert registry.experiments == before


@pytest.mark.parametrize("role", ["config_base", "evaluation_protocol"])
def test_all_actions_reject_dangling_input_before_entry_write(
    authoring_matrix, tmp_path: Path, monkeypatch, role,
):
    name, _, registry, entry = authoring_matrix
    before = registry.experiments
    if role == "config_base":
        invalid = replace(entry.experiment, config=ConfigComposition("missing_base", {}))
        diagnostic = "unknown config base"
    else:
        invalid = replace(entry.experiment, evaluation_protocol="missing_protocol")
        diagnostic = "unknown evaluation protocol"
    invalid_entry = replace(entry, experiment=invalid)
    spec = replace(generate.MATRIX_SPECS[name], entries=lambda: (invalid_entry,))
    monkeypatch.setitem(generate.MATRIX_SPECS, name, spec)
    with pytest.raises(KeyError, match=diagnostic):
        generate.manifest_payload(name)
    with pytest.raises(KeyError, match=diagnostic):
        generate.check_outputs(tmp_path, name)
    with pytest.raises(KeyError, match=diagnostic):
        generate.write_outputs(tmp_path, name)
    assert not (tmp_path / invalid_entry.output_path).exists()
    assert registry.experiments == before


@pytest.mark.parametrize("path,literal", [
    (("display",), '{"label":"sample","enabled":1}'),
    (("items",), "[3.0]"),
    (("count",), "1.0"),
    (("ratio",), "1"),
])
def test_matrix_literal_rejects_nested_or_scalar_type_drift(authoring_matrix, tmp_path, monkeypatch, path, literal):
    name, _, _, entry = authoring_matrix
    entry = replace(entry, render=RenderStyle(literal_overrides={path: literal}))
    spec = replace(generate.MATRIX_SPECS[name], entries=lambda: (entry,))
    monkeypatch.setitem(generate.MATRIX_SPECS, name, spec)
    with pytest.raises(ValueError, match="literal override"):
        generate.check_outputs(tmp_path, name)
    with pytest.raises(ValueError, match="literal override"):
        generate.write_outputs(tmp_path, name)
    assert not (tmp_path / entry.output_path).exists()
