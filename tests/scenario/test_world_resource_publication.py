"""Explicit local World builds, detached read consumers and immutable publication."""
from __future__ import annotations

from dataclasses import replace
import json
from pathlib import Path
import subprocess
import sys

import pytest

from python.runtime_bootstrap import ensure_repo_imports

ensure_repo_imports()

from python.composition.byte_facts import raw_sha256
from python.composition.identity import encode_codepoint_finite_json_bytes
from python.experiment.resolved_input_lock import project_compiled_scenario_dependencies
from python.scenario.compiler import ScenarioCompiler, compile_world_bundle_scenario, service
from python.scenario.world_resources import compile_world_resources, read_compiled_world_bundle
from tests.scenario.test_world_prefab_assembly import _anchor, _compile, _reissue, _relabel
from tests.scenario.test_world_resource_bundle import _catalog_resources, _definition, _replace_input, _resources


def _save(path, value):
    data = encode_codepoint_finite_json_bytes(value)
    path.write_bytes(data)
    return raw_sha256(data)


def _request(root, resources, *, previous=None, plan=None):
    from python.scenario.world_prefabs import ASSEMBLY_KIND
    from tests.scenario.test_world_resource_bundle import _resource

    if plan:
        definition = _compile(resources, plan).definition
        resources = (*resources, *(_resource(name, ASSEMBLY_KIND, node) for name, node in plan.items()))
    else:
        definition = _definition(resources)
    by_key = {r.declaration.key: r for r in resources}
    inputs = {}
    for index, ref in enumerate(definition.references):
        item = by_key[ref.target]
        path = root / f"source-{index}.json"
        path.write_bytes(item.snapshot.data)
        inputs[ref.slot] = {"path": path.name, "owner_ref": item.declaration.owner_ref}
    value = {"definition": definition.to_metadata(), "inputs": inputs}
    if previous is not None:
        value["previous"] = previous
    return value


def _invoke(root, action, path, pin, *args):
    result = subprocess.run(
        [sys.executable, "-B", "-m", "tools.maintenance.world_resource_bundle", action,
         "--root", str(root), "--file", path, "--sha256", pin, *args],
        cwd=Path(__file__).resolve().parents[2], text=True, capture_output=True,
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def _build(root, request, **kwargs):
    from tools.maintenance.world_resource_bundle import build_from_request

    pin = _save(root / "request.json", request)
    return build_from_request(root, "request.json", pin, output="published", **kwargs)


def _published(root):
    return {p.relative_to(root): (p.stat().st_mtime_ns, p.read_bytes())
            for p in (root / "published").rglob("*") if p.is_file()}


def test_cli_publication_reopens_without_sources_and_drives_two_native_instances(tmp_path, monkeypatch):
    import ef_py
    from python.simulation.facade_batch import FacadeBatchBackend

    _, rectangle, plan = _anchor()
    request = _request(tmp_path, _catalog_resources(), plan=plan)
    pin = _save(tmp_path / "request.json", request)
    result = _invoke(tmp_path, "build", "request.json", pin, "--output", "published")
    selection = result["world_bundle"]
    assert json.loads((tmp_path / result["selection_file"]).read_bytes()) == selection
    assert json.loads((tmp_path / result["receipt_file"]).read_bytes())["bundle_pin"] == selection["manifest_pin"]
    for name in ["request.json", *(v["path"] for v in request["inputs"].values())]:
        (tmp_path / name).unlink()
    view = _invoke(tmp_path, "inspect", result["selection_file"], result["selection_sha256"])
    assert view["manifest_pin"] == selection["manifest_pin"] and view["no_runtime_admission"] is True
    entry, = view["indexes"]["surface_zone_index"]
    assert entry["source_object_id"] == rectangle["object_id"] and entry["runtime_consumer_release"] is False
    monkeypatch.setattr(service, "REPO_ROOT", str(tmp_path))
    instances = []
    try:
        for seed, speed in ((17, 180), (38, 210)):
            source = tmp_path / f"scenario-{seed}.json"
            _save(source, {"world_bundle": selection, "scenario_name": str(seed),
                           "mission_command": {"command_code": 3, "target_speed": speed}})
            compiled = ScenarioCompiler.compile_path(str(source))
            assert compiled.instantiate()["mission_command"]["target_speed"] == speed
            facts = project_compiled_scenario_dependencies(compiled, repo_root=tmp_path, require_exact_resources=True)
            assert set(facts) == {source.name, selection["manifest_file"], *selection["payload_files"]}
            backend = FacadeBatchBackend(compiled_scenario=compiled)
            instances.append(backend)
            backend.seed(seed)
            observed = backend.reset()
            assert observed.observations[0].x == pytest.approx(entry["rect"]["x"])
            assert observed.observations[0].health == 73
        left, right = instances
        before = right.snapshot().observations[0].sim_time
        stepped = left.step({left.snapshot().entity_keys[0]: ef_py.PilotAction()})
        assert stepped.observations[0].sim_time > before == right.snapshot().observations[0].sim_time
    finally:
        for backend in instances:
            backend.close()


def test_retained_incremental_publication_avoids_rewriting_or_restaging_unchanged_payloads(tmp_path, monkeypatch):
    from python.scenario import world_resources

    original = _resources()
    first = _build(tmp_path, _request(tmp_path, original))
    old = _published(tmp_path)
    changed = _replace_input(original, "scenario.prefab", lambda row: row["entities"][0].update(heading=75))
    clean = compile_world_resources(_definition(changed), changed)
    request = _request(tmp_path, changed, previous=first["world_bundle"])
    stable = {data for path, (_, data) in old.items() if "payloads" in path.parts}
    write = Path.write_bytes

    def track(path, data):
        if "stage" in path.parts:
            assert data not in stable, "unchanged retained bytes were restaged"
        return write(path, data)

    def unexpected(*args, **kwargs):
        pytest.fail("an unaffected environment producer ran")

    monkeypatch.setattr(Path, "write_bytes", track)
    for name in ("build_deterministic_generated_environment_manifest", "build_world_zone_projection_setup_payload",
                 "build_environment_derived_products"):
        monkeypatch.setattr(world_resources, name, unexpected)
    second = _build(tmp_path, request)
    assert second["world_bundle"]["manifest_pin"]["digest"] == clean.manifest.sha256
    assert second["world_bundle"] != first["world_bundle"]
    assert _build(tmp_path, request) == second
    assert old.items() <= _published(tmp_path).items()
    assert json.loads((tmp_path / second["receipt_file"]).read_bytes())["reused_products"] == [
        "environment_manifest", "zone_projection", "derived_products",
    ]
    monkeypatch.setattr(service, "REPO_ROOT", str(tmp_path))
    for item, heading in ((first, 0), (second, 75)):
        data = ScenarioCompiler.compile_data({"world_bundle": item["world_bundle"]}).instantiate()
        assert data["entities"][0]["heading"] == heading


def test_reference_mode_keeps_external_bytes_required_and_never_falls_back(tmp_path, monkeypatch):
    from tools.maintenance.world_resource_bundle import inspect_publication

    request = _request(tmp_path, _resources())
    result = _build(tmp_path, request, reference_inputs=True)
    external = request["inputs"]["prefab:aircraft"]["path"]
    assert external in result["world_bundle"]["payload_files"]
    path = tmp_path / external
    assert not any(body == path.read_bytes() for _, body in _published(tmp_path).values())
    monkeypatch.setattr(service, "REPO_ROOT", str(tmp_path))
    retained = ScenarioCompiler.compile_data({"world_bundle": result["world_bundle"]})
    path.write_bytes(b"{}")
    with pytest.raises(ValueError, match="payload_prerequisite_missing"):
        inspect_publication(tmp_path, result["selection_file"], result["selection_sha256"])
    with pytest.raises(ValueError, match="payload_prerequisite_missing"):
        ScenarioCompiler.compile_data({"world_bundle": result["world_bundle"]})
    assert retained.instantiate()["entities"][0]["name"] == "Lead"


@pytest.mark.parametrize("fault", ["extra", "missing", "wrong-pin", "source-replaced", "source-escape",
                                    "unknown-field", "bad-owner", "bad-definition", "bad-profile", "bad-output",
                                    "previous-corrupt", "collision", "install"])
def test_world_publication_failure_never_replaces_an_old_selection(tmp_path, monkeypatch, fault):
    from tools.maintenance import artifact_publication as publication
    from tools.maintenance.world_resource_bundle import build_from_request

    first = _build(tmp_path, _request(tmp_path, _resources()))
    selected = first["world_bundle"]
    request = _request(tmp_path, _resources(seed=205), previous=selected)
    inputs = request["inputs"]
    if fault == "missing":
        del inputs["environment"]
    elif fault == "extra":
        inputs["extra"] = inputs["environment"]
    elif fault == "source-replaced":
        (tmp_path / inputs["environment"]["path"]).write_bytes(b"{}")
    elif fault == "source-escape":
        inputs["environment"]["path"] = "../escape.json"
    elif fault == "unknown-field":
        request["allow_rebuild"] = True
    elif fault == "bad-owner":
        inputs["environment"]["owner_ref"] = " "
    elif fault == "bad-definition":
        del request["definition"]["references"][0]["expected_content_pin"]
    elif fault == "bad-profile":
        request["definition"]["references"][0]["expected_content_pin"]["profile"] = "semantic-json"
    elif fault == "previous-corrupt":
        (tmp_path / selected["manifest_file"]).write_bytes(b"{}")
    elif fault == "collision":
        del request["previous"]
        (tmp_path / selected["payload_files"][-1]).write_bytes(b"corrupt")
    elif fault == "install":
        install = publication.os.replace

        def fail_last(source, target):
            if "selections" in target.parts:
                raise OSError("selection installation refused")
            install(source, target)

        monkeypatch.setattr(publication.os, "replace", fail_last)
    before = _published(tmp_path)
    pin = _save(tmp_path / "request.json", request)
    if fault == "wrong-pin":
        pin = "0" * 64
    with pytest.raises((ValueError, OSError)) as failure:
        build_from_request(tmp_path, "request.json", pin, output="../escape" if fault == "bad-output" else "published")
    if fault == "install":
        assert "selection installation refused" in str(failure.value)
    assert before == _published(tmp_path)
    assert not list(tmp_path.rglob(".runtime-artifacts-*"))


@pytest.mark.parametrize("change", ["surface-rect", "evidence", "runtime", "held", "occlusion", "version"])
def test_resealed_derived_views_must_match_retained_projection_and_capability_boundaries(change):
    resources = _resources()
    definition = replace(_definition(resources), derived_product_kinds=("surface_zone_index", "occlusion_candidate_index"))
    source = compile_world_resources(definition, resources)
    row = source.product("derived_products")
    payload = json.loads(row.snapshot.data)
    views = {item["product_kind"]: item for item in payload["products"]}
    surface = views["surface_zone_index"]
    if change == "surface-rect":
        surface["entries"][0]["rect"]["x"] += 10
    elif change == "evidence":
        surface["evidence"]["source_object_ids"] = []
    elif change == "runtime":
        surface["entries"][0]["runtime_consumer_release"] = True
    elif change == "held":
        payload["no_held_capability_release"] = False
    elif change == "occlusion":
        views["occlusion_candidate_index"]["entries"][0]["bounds"]["x"] = 99
    else:
        payload["contract_version"] = "future"
    changed = _reissue(source, {row.role: _relabel(row, payload)})
    with pytest.raises(ValueError, match="derived_product_mismatch"):
        read_compiled_world_bundle(changed.manifest, [r.snapshot for r in changed.products], expected=changed.declaration)
    with pytest.raises(ValueError, match="derived_product_mismatch"):
        compile_world_bundle_scenario(changed)
    with pytest.raises(ValueError, match="derived_product_mismatch"):
        compile_world_resources(definition, resources, previous=changed)


@pytest.mark.parametrize("part", ["paired-geometry", "paired-surface", "dropped", "provenance", "held", "missing-zone"])
def test_projection_and_index_cannot_jointly_disagree_with_retained_objects(part):
    resources = _resources()
    source = compile_world_resources(_definition(resources), resources)
    setup = source.product("zone_projection")
    index = source.product("derived_products")
    payload = json.loads(setup.snapshot.data)
    derived = json.loads(index.snapshot.data)
    entry = derived["products"][0]["entries"][0]
    if part == "paired-geometry":
        entry["rect"]["x"] = payload["zones"][0]["x"] = entry["rect"]["x"] + 10
    elif part == "paired-surface":
        assert entry["surface"] != "Water"
        entry["surface"] = payload["zones"][0]["surface"] = "Water"
    elif part == "dropped":
        payload["projection_evidence"]["dropped_attributes"] = ["structure"]
    elif part == "provenance":
        payload["zone_evidence"][0]["object_provenance"] = {}
    elif part == "held":
        payload["zone_evidence"][0]["no_held_capability_release"] = 1
    else:
        payload["zones"] = []
        payload["zone_evidence"] = []
        derived["products"][0]["entries"] = []
    changed = _reissue(source, {setup.role: _relabel(setup, payload), index.role: _relabel(index, derived)})
    with pytest.raises(ValueError, match="environment_substrate.retained_"):
        read_compiled_world_bundle(changed.manifest, [r.snapshot for r in changed.products], expected=changed.declaration)
    with pytest.raises(ValueError, match="environment_substrate.retained_"):
        compile_world_bundle_scenario(changed)
    with pytest.raises(ValueError, match="environment_substrate.retained_"):
        compile_world_resources(source.definition, resources, previous=changed)


@pytest.mark.parametrize("kinds", [[], ["surface_zone_index", "surface_zone_index"], ["surface_zone_index", " "],
                                    ["surface_zone_index", None], ["surface_zone_index "]])
def test_explicit_derived_selection_is_not_lossily_normalized(tmp_path, kinds):
    request = _request(tmp_path, _resources())
    request["definition"]["derived_product_kinds"] = kinds
    with pytest.raises(ValueError, match="invalid_derived_product_selection"):
        _build(tmp_path, request)
    assert not (tmp_path / "published").exists()


def test_published_metric_terrain_and_units_drive_native_after_all_original_files_are_removed(tmp_path, monkeypatch):
    import struct
    from python.scenario.environment_substrate import _eastern_plain_fixture_data as frozen
    from python.simulation.facade_batch import FacadeBatchBackend
    from tests.scenario.test_world_resource_bundle import _terrain_resources

    request = _request(tmp_path, _terrain_resources(catalog=True))
    request["definition"]["derived_product_kinds"].append("occlusion_candidate_index")
    result = _build(tmp_path, request)
    selection = result["world_bundle"]
    assert sum(p.endswith(".bin") for p in selection["payload_files"]) == 3
    raster = tmp_path / request["inputs"]["terrain_member:expected/rasters/elevation.f32le"]["path"]
    expected = struct.unpack_from("<f", raster.read_bytes(), 0)[0]
    for item in request["inputs"].values():
        (tmp_path / item["path"]).unlink()
    (tmp_path / "request.json").unlink()
    view = _invoke(tmp_path, "inspect", result["selection_file"], result["selection_sha256"])
    occlusion = view["indexes"]["occlusion_candidate_index"]
    assert occlusion and all(row["runtime_consumer_release"] is False for row in occlusion)
    source = tmp_path / "scenario.json"
    _save(source, {"world_bundle": selection})
    monkeypatch.setattr(service, "REPO_ROOT", str(tmp_path))
    compiled = ScenarioCompiler.compile_path(str(source))
    assert sum(row.digest_profile == "raw_bytes" for row in compiled.semantic_dependency_facts) == 3
    facts = project_compiled_scenario_dependencies(compiled, repo_root=tmp_path, require_exact_resources=True)
    assert set(facts) == {source.name, selection["manifest_file"], *selection["payload_files"]}
    backend = FacadeBatchBackend(compiled_scenario=compiled)
    try:
        assert backend.reset().observations[0].health == 73
        assert backend.facade.read_terrain_elevation(0, *frozen.ORIGIN_XY_M).elevation_m == expected
    finally:
        backend.close()


def test_previous_revision_is_not_a_locator_fallback_or_an_implicit_permission_to_rebuild(tmp_path, monkeypatch):
    from tools.maintenance.world_resource_bundle import inspect_publication

    first = _build(tmp_path, _request(tmp_path, _resources()))
    second = _request(tmp_path, _resources(seed=206), previous=first["world_bundle"])
    second["definition"]["key"]["exact_version"] = "2"
    published = _build(tmp_path, second)
    del second["previous"]
    assert _build(tmp_path, second)["world_bundle"] == published["world_bundle"]
    old, new = [inspect_publication(tmp_path, r["selection_file"], r["selection_sha256"]) for r in (first, published)]
    assert old["key"]["exact_version"] == "1" and new["key"]["exact_version"] == "2"
    assert old["manifest_pin"] != new["manifest_pin"] and old["indexes"] != new["indexes"]
    with pytest.raises(ValueError, match="pin_mismatch"):
        inspect_publication(tmp_path, first["selection_file"], published["selection_sha256"])
    monkeypatch.setattr(service, "REPO_ROOT", str(tmp_path))
    retained = ScenarioCompiler.compile_data({"world_bundle": first["world_bundle"]})
    (tmp_path / published["world_bundle"]["manifest_file"]).unlink()
    with pytest.raises(FileNotFoundError):
        inspect_publication(tmp_path, published["selection_file"], published["selection_sha256"])
    assert retained.instantiate()["meta"]["world_bundle"]["manifest_pin"] == old["manifest_pin"]
    assert inspect_publication(tmp_path, first["selection_file"], first["selection_sha256"]) == old


def test_duplicate_request_fields_are_not_resolved_by_last_write(tmp_path):
    from tools.maintenance.world_resource_bundle import build_from_request

    request = _request(tmp_path, _resources())
    data = encode_codepoint_finite_json_bytes(request)[:-1] + b',"inputs":' + encode_codepoint_finite_json_bytes(request["inputs"]) + b'}'
    (tmp_path / "request.json").write_bytes(data)
    with pytest.raises(ValueError, match="duplicate"):
        build_from_request(tmp_path, "request.json", raw_sha256(data), output="published")
    assert not (tmp_path / "published").exists()


def test_external_publication_binds_current_occurrence_and_checks_replacement_during_build(tmp_path, monkeypatch):
    from tools.maintenance import world_resource_bundle as cli

    first = _build(tmp_path, _request(tmp_path, _resources()))
    request = _request(tmp_path, _resources(), previous=first["world_bundle"])
    external = request["inputs"]["prefab:aircraft"]["path"]
    new = _build(tmp_path, request, reference_inputs=True)
    assert new["world_bundle"]["manifest_pin"] == first["world_bundle"]["manifest_pin"]
    assert external in new["world_bundle"]["payload_files"] and external not in first["world_bundle"]["payload_files"]
    compile_request = cli.compile_world_resources

    def change_after_compile(*args, **kwargs):
        result = compile_request(*args, **kwargs)
        (tmp_path / external).write_bytes(b"{}")
        return result

    monkeypatch.setattr(cli, "compile_world_resources", change_after_compile)
    prior = _published(tmp_path)
    with pytest.raises(ValueError, match="external_input_changed"):
        _build(tmp_path, request, reference_inputs=True)
    assert _published(tmp_path) == prior


@pytest.mark.parametrize("part", ["source-size", "source-owner", "product-size", "input-shape", "product-key"])
def test_reissued_invalid_source_or_product_inventory_is_refused_before_publication(tmp_path, part):
    first = _build(tmp_path, _request(tmp_path, _resources()))
    selected = first["world_bundle"]
    manifest = json.loads((tmp_path / selected["manifest_file"]).read_bytes())
    if part == "source-size":
        manifest["sources"][0]["size_bytes"] = True
    elif part == "source-owner":
        manifest["sources"][0]["owner_ref"] = ""
    elif part == "product-size":
        product = manifest["products"][0]
        product["size_bytes"] = float(product["size_bytes"])
    elif part == "input-shape":
        del manifest["products"][0]["input_pins"][0]["slot"]
    else:
        del manifest["products"][0]["key"]["namespace"]
    selected["manifest_file"] = "reissued.json"
    selected["manifest_pin"]["digest"] = _save(tmp_path / "reissued.json", manifest)
    before = _published(tmp_path)
    with pytest.raises(ValueError, match="(source_records|product_record)_invalid"):
        _build(tmp_path, _request(tmp_path, _resources(seed=207), previous=selected))
    assert _published(tmp_path) == before


def test_unchanged_publication_needs_no_second_staging_directory(tmp_path, monkeypatch):
    from tools.maintenance import artifact_publication

    request = _request(tmp_path, _resources())
    first = _build(tmp_path, request)
    before = _published(tmp_path)
    monkeypatch.setattr(artifact_publication.tempfile, "mkdtemp", lambda **kw: pytest.fail("restaged identical bytes"))
    assert _build(tmp_path, request) == first
    assert _published(tmp_path) == before


def test_native_elevation_preview_grid_is_not_a_new_terrain_or_observation(tmp_path):
    import math
    import xml.etree.ElementTree as xml
    import ef_py
    from python.scenario.environment_substrate import _eastern_plain_fixture_data as frozen
    from python.simulation.facade_batch import FacadeBatchBackend
    from tools.diagnostics.terrain_elevation_preview import main, render_elevation_preview
    from tests.scenario.test_world_resource_bundle import _bundle, _terrain_resources

    resources = _terrain_resources(catalog=True, overlay=True)
    request = _request(tmp_path, resources)
    published = _build(tmp_path, request)
    compiled = compile_world_bundle_scenario(_bundle(resources))
    terrain = compiled.terrain_resource
    for item in request["inputs"].values():
        (tmp_path / item["path"]).unlink()
    args = ["--root", str(tmp_path), "--file", published["selection_file"], "--sha256", published["selection_sha256"],
            "--columns", "9", "--rows", "7", "--output", str(tmp_path / "preview.svg")]
    with pytest.raises(SystemExit):
        main([*args, "--sha256", "0" * 64])
    assert not (tmp_path / "preview.svg").exists()
    main(args)
    output = (tmp_path / "preview.svg").read_bytes()
    with pytest.raises(SystemExit):
        main(args)
    assert (tmp_path / "preview.svg").read_bytes() == output

    def inspect(svg, shape):
        root = xml.fromstring(svg)
        ns = "{http://www.w3.org/2000/svg}"
        facts = json.loads(root.find(ns + "metadata").text)
        assert facts["display_shape"] == list(shape)
        assert facts["grid_shape"] == list(frozen.SHAPE)
        assert facts["source_resolution_m"] is None and facts["uncertainty"] == "not_reported"
        assert facts["descriptor_sha256"] == terrain.descriptor.sha256
        cells = root.find(".//" + ns + "svg").findall(ns + "rect")
        assert len(cells) == shape[0] * shape[1]
        assert sum(int(c.get("width")) * int(c.get("height")) for c in cells) == math.prod(frozen.SHAPE)
        return facts, [c.get("fill") for c in cells]

    offline, colors = inspect(output, (7, 9))
    assert len(set(colors)) > 1
    backend = FacadeBatchBackend(compiled_scenario=compiled)
    try:
        facade = backend.facade
        with pytest.raises(ValueError, match="measured_coverage_required"):
            render_elevation_preview(facade, 0, terrain, columns=9, rows=7)
        snapshot = backend.reset()
        request = ef_py.ObservationBatchRequest()
        ref = ef_py.WorldEntityRef()
        ref.world_index, ref.entity_id = snapshot.entity_keys[0]
        request.refs = [ref]
        request.include_agent_observations = True
        packet = facade.publish_observation_packet(request)
        expected = facade.native_snapshot_expectation(0)
        logical = facade.read_terrain_elevation(0, 0, 0)
        for rows, columns in ((1, 1), (7, 9), (19, 23)):
            data, display = inspect(render_elevation_preview(facade, 0, terrain, columns=columns, rows=rows), (rows, columns))
            assert data["logical_revision"] == logical.source.logical_revision
            assert (data["minimum_m"], data["maximum_m"]) == (offline["minimum_m"], offline["maximum_m"])
            if rows == 7:
                assert display == colors
            assert facade.observation_publication_is_current(packet)
            assert facade.terrain_elevation_readout_is_current(logical)
            assert facade.validate_native_snapshot_expectation(0, expected).current()
        with pytest.raises(ValueError, match="invalid_display_grid"):
            render_elevation_preview(facade, 0, terrain, columns=400, rows=400)
        assert facade.set_terrain_raster_layout(0, ef_py.TerrainRasterLayout.ColumnMajor)
        permuted, display = inspect(render_elevation_preview(facade, 0, terrain, columns=9, rows=7), (7, 9))
        assert display == colors
        assert permuted["logical_revision"] == logical.source.logical_revision
        assert permuted["representation_revision"] != logical.source.representation_revision
    finally:
        backend.close()
