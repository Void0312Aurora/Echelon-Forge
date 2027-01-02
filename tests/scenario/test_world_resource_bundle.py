"""Exact reusable Environment products consumed by the existing Scenario owner."""
from __future__ import annotations

from dataclasses import replace
import json
from pathlib import Path

import pytest

from python.runtime_bootstrap import ensure_repo_imports

ensure_repo_imports()

from python.composition.byte_facts import RawFileSnapshot
from python.composition.declarations import ContentPin, Declaration, DeclarationError, DeclarationKey
from python.composition.identity import encode_codepoint_finite_json_bytes
from python.composition.references import ExplicitReference
from python.scenario.compiler import compile_world_bundle_scenario
from python.scenario.compiler.world_resource import scenario_data_from_world_bundle
from python.scenario.environment_substrate import (
    EnvironmentGeneratorEvidenceRef, EnvironmentGeneratorRequest, EnvironmentRegionExtent,
    EnvironmentTileScheme, build_deterministic_environment_fixture, default_environment_catalog_descriptors,
)
from python.scenario.world_resources import (
    RAW_PROFILE, WorldDefinition, WorldResourceInput, _pin, _recipe_pin, compile_world_resources,
    read_compiled_world_bundle,
)


def _resource(name, kind, value):
    data = value if isinstance(value, bytes) else encode_codepoint_finite_json_bytes(value)
    snapshot = RawFileSnapshot(Path(name + ".json"), data)
    return WorldResourceInput(Declaration(
        DeclarationKey("world.tests", name, "1"), kind, "tests.world",
        content_pin=ContentPin(RAW_PROFILE, snapshot.sha256),
    ), snapshot)


def _resources(seed=101, prefab=True):
    request = EnvironmentGeneratorRequest(
        request_id="world-test", generator_id="deterministic_fixture_generator",
        generator_version="g0-k.20260606", deterministic_seed=seed,
        coordinate_frame="local_enu_m", region_extent=EnvironmentRegionExtent(0, 0, 1000, 1000),
        tile_scheme=EnvironmentTileScheme("one", 0, 0, 1000, 1000, 1, 1),
        catalog_refs=("catalog:deterministic_hardstand_surface", "catalog:deterministic_village_house"),
        evidence_refs=(EnvironmentGeneratorEvidenceRef("authored-evidence", "engineering", "test-input"),),
        source_inputs=("authored-source",), output_manifest_id="envmanifest:world-test",
    )
    resources = [_resource("environment", "environment.generator_request", request.to_metadata())]
    profile = build_deterministic_environment_fixture().projection_profiles[0]
    resources.append(_resource("profile", "environment.projection_profile", profile.to_metadata()))
    for catalog in default_environment_catalog_descriptors():
        if catalog.catalog_id in request.catalog_refs:
            if catalog.catalog_id == "catalog:deterministic_hardstand_surface":
                catalog = replace(catalog, projection_profile_refs=(profile.profile_id,))
            resources.append(_resource(catalog.catalog_id, "environment.catalog", catalog.to_metadata()))
    for label in ("authored-source", "authored-evidence"):
        resources.append(_resource(label, "world.source_evidence", {"evidence": label}))
    if prefab:
        resources.append(_resource("aircraft", "scenario.prefab", {"entities": [{
            "name": "Lead", "type": "Aircraft", "side": "Blue", "is_agent": True,
            "pos": [0, 0, 1200], "vel": [0, 180, 0], "heading": 0,
        }]}))
    return tuple(resources)


def _definition(resources):
    key = DeclarationKey("world.tests", "reusable-region", "1")
    refs = []
    for resource in resources:
        declaration = resource.declaration
        value = json.loads(resource.snapshot.data)
        slot = {
            "environment.generator_request": "environment", "environment.manifest": "environment",
            "environment.composed_manifest": "environment", "environment.composition_lineage": "environment_lineage",
            "environment.projection_profile": "profile:" + value.get("profile_id", ""),
            "environment.catalog": "catalog:" + value.get("catalog_id", ""),
            "world.source_evidence": "source:" + declaration.key.local_id,
            "scenario.prefab": "prefab:" + declaration.key.local_id,
            "content.unit_catalog_manifest": "unit_catalog",
            "content.unit_definitions": "unit_member:" + declaration.key.local_id,
            "content.vulnerability_evidence": "unit_member:" + declaration.key.local_id,
        }[declaration.kind]
        refs.append(ExplicitReference(key, slot, declaration.key, declaration.kind, declaration.content_pin))
    return WorldDefinition(key, tuple(refs), "terrain-rect-surface-v1")


def _bundle(resources=None, previous=None):
    resources = _resources() if resources is None else resources
    return compile_world_resources(_definition(resources), resources, previous=previous)


def _replace_input(resources, kind, change):
    result = []
    for row in resources:
        if row.declaration.kind == kind:
            value = json.loads(row.snapshot.data)
            change(value)
            row = _resource(row.declaration.key.local_id, kind, value)
        result.append(row)
    return tuple(result)


def test_world_definition_reuses_owners_and_detaches_scenario_instances():
    bundle = _bundle()
    scenario_a = compile_world_bundle_scenario(bundle, scenario_data={"scenario_name": "a"})
    scenario_b = compile_world_bundle_scenario(bundle, scenario_data={"scenario_name": "b"})
    assert scenario_a.is_fresh() and scenario_b.is_fresh()
    assert scenario_a.zone_count == scenario_b.zone_count == 1
    assert scenario_a.entity_count == scenario_b.entity_count == 1
    assert scenario_a.source_path == "<inline>"
    scenario_a.merged_scenario_data["environment"]["zones"][0]["name"] = "mutated"
    assert scenario_b.merged_scenario_data["environment"]["zones"][0]["name"] != "mutated"
    assert not scenario_a.is_fresh() and scenario_b.is_fresh()
    assert bundle.product("prefab:aircraft").snapshot.data == _resources()[-1].snapshot.data


def test_incremental_clean_parity_and_unchanged_products_are_actually_reused():
    resources = _resources()
    first = _bundle(resources)
    second = _bundle(resources, first)
    assert first.manifest.data == second.manifest.data
    assert all(a is b for a, b in zip(first.products, second.products))
    assert json.loads(second.build_receipt.data)["reused_products"] == [
        "environment_manifest", "zone_projection", "derived_products",
    ]


def test_prefab_change_does_not_rebuild_unaffected_environment_products():
    resources = _resources()
    first = _bundle(resources)
    changed = _replace_input(resources, "scenario.prefab", lambda value: value["entities"][0].update(name="Wing"))
    incremental = _bundle(changed, first)
    clean = _bundle(changed)
    assert incremental.manifest.data == clean.manifest.data
    assert incremental.declaration.content_pin != first.declaration.content_pin
    for role in ("environment_manifest", "zone_projection", "derived_products"):
        assert incremental.product(role) is first.product(role)
    assert incremental.product("prefab:aircraft").snapshot.data != first.product("prefab:aircraft").snapshot.data


def test_changed_generator_seed_invalidates_transitive_products_with_clean_parity():
    first = _bundle(_resources(101))
    incremental = _bundle(_resources(202), first)
    clean = _bundle(_resources(202))
    assert incremental.manifest.data == clean.manifest.data
    assert json.loads(incremental.build_receipt.data)["reused_products"] == []
    for role in ("environment_manifest", "zone_projection", "derived_products"):
        assert incremental.product(role).snapshot.data != first.product(role).snapshot.data


def test_generated_profile_change_rebuilds_its_manifest_and_dependents():
    resources = _resources()
    first = _bundle(resources)
    changed = _replace_input(resources, "environment.projection_profile", lambda value: value["surface_code_mapping"].update(Concrete="Asphalt"))
    incremental = _bundle(changed, first)
    assert incremental.manifest.data == _bundle(changed).manifest.data
    assert incremental.product("environment_manifest") is not first.product("environment_manifest")
    assert incremental.product("zone_projection") is not first.product("zone_projection")
    assert compile_world_bundle_scenario(incremental).merged_scenario_data["environment"]["zones"][0]["surface"] == "Asphalt"


def test_old_selection_rejects_reissued_inputs_until_explicit_reselection():
    original = _resources()
    changed = _resources(202)
    with pytest.raises(DeclarationError):
        compile_world_resources(_definition(original), changed)
    assert _bundle(changed).declaration.content_pin != _bundle(original).declaration.content_pin


def test_separately_pinned_historical_bundle_reads_without_current_sources(tmp_path):
    bundle = _bundle()
    relocated = [RawFileSnapshot(tmp_path / str(i), row.snapshot.data) for i, row in enumerate(bundle.products)]
    loaded = read_compiled_world_bundle(
        RawFileSnapshot(tmp_path / "missing-manifest", bundle.manifest.data), relocated, expected=bundle.declaration,
    )
    assert loaded.manifest.data == bundle.manifest.data
    assert compile_world_bundle_scenario(loaded).zone_count == 1
    assert not (tmp_path / "missing-manifest").exists()


@pytest.mark.parametrize("change", ["missing", "corrupt", "profile", "kind", "version"])
def test_historical_reader_rejects_inexact_selection(change):
    bundle = _bundle()
    payloads = [row.snapshot for row in bundle.products]
    expected = bundle.declaration
    if change == "missing":
        payloads = payloads[1:]
    elif change == "corrupt":
        payloads[0] = RawFileSnapshot(Path("corrupt"), payloads[0].data + b" ")
    elif change == "profile":
        expected = replace(expected, content_pin=ContentPin("semantic-json", expected.content_pin.digest))
    elif change == "kind":
        expected = replace(expected, kind="world.definition")
    else:
        expected = replace(expected, key=replace(expected.key, exact_version="2"))
    with pytest.raises(ValueError):
        read_compiled_world_bundle(bundle.manifest, payloads, expected=expected)


@pytest.mark.parametrize("role", ["environment_manifest", "zone_projection", "derived_products", "prefab:aircraft"])
def test_independently_pinned_historical_manifest_requires_complete_product_edges(role):
    bundle = _bundle()
    metadata = json.loads(bundle.manifest.data)
    row = next(row for row in metadata["products"] if row["role"] == role)
    row["input_pins"] = []
    manifest = RawFileSnapshot(Path("malformed-publication.json"), encode_codepoint_finite_json_bytes(metadata))
    expected = replace(bundle.declaration, content_pin=ContentPin(RAW_PROFILE, manifest.sha256))
    with pytest.raises(ValueError, match="product_input_inventory_mismatch"):
        read_compiled_world_bundle(manifest, [row.snapshot for row in bundle.products], expected=expected)


def _republish_without(bundle, prefix, dropped):
    """Consistently omit selections from every record while keeping the product bytes."""
    kept = tuple(ref for ref in bundle.definition.references
                 if not (ref.slot.startswith(prefix) and (dropped == "all" or ref.slot == dropped)))
    assert len(kept) < len(bundle.definition.references)
    definition = replace(bundle.definition, references=kept)
    metadata = json.loads(bundle.manifest.data)
    slots = {ref.slot for ref in kept}
    metadata["definition"] = definition.to_metadata()
    metadata["definition_pin"] = _pin(definition.content_pin)
    metadata["sources"] = [row for row in metadata["sources"] if row["slot"] in slots]
    selections = {row["slot"]: row for row in metadata["sources"]}
    options = {"environment_manifest": {}, "zone_projection": {"profile_id": definition.projection_profile_id},
               "derived_products": {"profile_id": definition.projection_profile_id,
                                    "kinds": list(definition.derived_product_kinds)}}
    for row in metadata["products"]:
        if row["role"].startswith("prefab:"):
            continue
        row["input_pins"] = [item for item in row["input_pins"] if item["slot"] == "manifest" or item["slot"] in slots]
        inputs = tuple((item["slot"], ContentPin(**item["pin"])) for item in row["input_pins"])
        row["recipe_pin"] = _pin(_recipe_pin(row["role"], inputs, options[row["role"]],
                                             metadata["build_record"]["producer_sources"], selections))
    manifest = RawFileSnapshot(Path("incomplete-publication.json"), encode_codepoint_finite_json_bytes(metadata))
    return manifest, replace(bundle.declaration, content_pin=ContentPin(RAW_PROFILE, manifest.sha256))


@pytest.mark.parametrize("dropped", [
    "all", "catalog:catalog:deterministic_hardstand_surface", "catalog:catalog:deterministic_village_house",
])
def test_historical_reader_rejects_consistently_omitted_catalogs_like_a_clean_build(dropped):
    bundle = _bundle()
    manifest, expected = _republish_without(bundle, "catalog:", dropped)
    with pytest.raises(ValueError, match="catalog_prerequisite_mismatch"):
        read_compiled_world_bundle(manifest, [row.snapshot for row in bundle.products], expected=expected)
    selected = tuple(row for row in _resources() if not (row.declaration.kind == "environment.catalog" and (
        dropped == "all" or dropped == "catalog:" + row.declaration.key.local_id)))
    with pytest.raises(ValueError, match="catalog_prerequisite_mismatch"):
        _bundle(selected)


def test_historical_reader_rejects_consistently_omitted_profile():
    bundle = _bundle()
    manifest, expected = _republish_without(bundle, "profile:", "all")
    with pytest.raises(ValueError, match="profile_prerequisite_mismatch"):
        read_compiled_world_bundle(manifest, [row.snapshot for row in bundle.products], expected=expected)
    with pytest.raises(ValueError, match="unknown_projection_profile"):
        _bundle(tuple(row for row in _resources() if row.declaration.kind != "environment.projection_profile"))


@pytest.mark.parametrize("change", ["missing-declaration", "wrong-provenance", "missing-provenance"])
def test_stored_manifest_rejects_catalog_object_lineage_mismatch(change):
    resources = _resources()
    manifest = json.loads(_bundle(resources).product("environment_manifest").snapshot.data)
    if change == "missing-declaration":
        manifest["objects"][0]["catalog_ref"] = "catalog:not-selected"
    elif change == "missing-provenance":
        del manifest["objects"][0]["provenance"]["catalog_id"]
    else:
        manifest["objects"][0]["provenance"]["catalog_id"] = "catalog:other"
    selected = (_resource("environment", "environment.manifest", manifest), *(
        row for row in resources if row.declaration.kind != "environment.generator_request"
    ))
    with pytest.raises(ValueError, match="catalog_provenance_mismatch"):
        _bundle(selected)


@pytest.mark.parametrize("change", ["unknown-ref", "wrong-provenance", "missing-provenance"])
def test_historical_reader_checks_retained_object_catalog_lineage(change):
    bundle = _bundle()
    metadata = json.loads(bundle.manifest.data)
    manifest = json.loads(bundle.product("environment_manifest").snapshot.data)
    obj = manifest["objects"][0]
    if change == "unknown-ref":
        obj["catalog_ref"] = "catalog:not-selected"
    elif change == "wrong-provenance":
        obj["provenance"]["catalog_id"] = "catalog:other"
    else:
        del obj["provenance"]["catalog_id"]
    payload = RawFileSnapshot(Path("changed-manifest.json"), encode_codepoint_finite_json_bytes(manifest))
    row = next(row for row in metadata["products"] if row["role"] == "environment_manifest")
    row["content_pin"] = {"profile": RAW_PROFILE, "digest": payload.sha256}
    row["size_bytes"] = payload.size
    publication = RawFileSnapshot(Path("changed-bundle.json"), encode_codepoint_finite_json_bytes(metadata))
    expected = replace(bundle.declaration, content_pin=ContentPin(RAW_PROFILE, publication.sha256))
    payloads = [payload if product.role == "environment_manifest" else product.snapshot
                for product in bundle.products]
    with pytest.raises(ValueError, match="catalog_provenance_mismatch"):
        read_compiled_world_bundle(publication, payloads, expected=expected)


def test_manifest_generation_cannot_omit_object_source_evidence():
    resources = _resources()
    bundle = _bundle(resources)
    value = json.loads(bundle.product("environment_manifest").snapshot.data)
    value["generation"]["source_inputs"] = []
    manifest = _resource("environment", "environment.manifest", value)
    selected = (manifest, *(row for row in resources if row.declaration.kind not in (
        "environment.generator_request", "world.source_evidence",
    )))
    with pytest.raises(ValueError, match="source_provenance_mismatch"):
        _bundle(selected)


def test_wrong_typed_environment_has_same_rejection_clean_and_incremental():
    resources = _resources()
    generated = _bundle(resources)
    stored = _resource("environment", "environment.manifest", generated.product("environment_manifest").snapshot.data)
    selected = (stored, *(row for row in resources if row.declaration.kind != "environment.generator_request"))
    previous = _bundle(selected)
    wrong = replace(stored, declaration=replace(stored.declaration, kind="environment.generator_request"))
    relabelled = (wrong, *selected[1:])
    for prior in (None, previous):
        with pytest.raises((KeyError, TypeError, ValueError)):
            _bundle(relabelled, prior)


def test_direct_and_file_consumption_keep_same_selection_not_diagnostic_file_facts(tmp_path, monkeypatch):
    from python.scenario.compiler import ScenarioCompiler, service

    bundle = _bundle()
    diagnostic = tmp_path / "diagnostic.json"
    diagnostic.write_text('{"not": "the consumed input"}', encoding="utf-8")
    direct = compile_world_bundle_scenario(bundle, source_path=str(diagnostic))
    assert direct.semantic_dependency_facts == ()
    selection = _publish(tmp_path, bundle)
    monkeypatch.setattr(service, "REPO_ROOT", str(tmp_path))
    path = tmp_path / "scenario.json"
    path.write_text(json.dumps({"world_bundle": selection}), encoding="utf-8")
    file_backed = ScenarioCompiler.compile_path(str(path))
    provenance = direct.instantiate()["meta"]["world_bundle"]
    assert provenance == file_backed.instantiate()["meta"]["world_bundle"]
    assert provenance["manifest_pin"] == selection["manifest_pin"]
    assert len(file_backed.semantic_dependency_facts) == len(bundle.products) + 2
    with pytest.raises(ValueError, match="provenance_conflict"):
        compile_world_bundle_scenario(bundle, scenario_data={"meta": {"world_bundle": provenance}})


@pytest.mark.parametrize("field,value", [("coordinate_frame", "ecef"), ("length_unit", "km"), ("angle_unit", "rad")])
def test_world_definition_rejects_unsupported_frame_or_units(field, value):
    with pytest.raises(ValueError):
        replace(_definition(_resources()), **{field: value})


@pytest.mark.parametrize("kind", ["world.source_evidence", "environment.catalog", "environment.projection_profile"])
def test_selected_prerequisite_absence_fails_closed(kind):
    resources = _resources()
    with pytest.raises(DeclarationError):
        compile_world_resources(_definition(resources), tuple(row for row in resources if row.declaration.kind != kind))


def test_strict_source_labels_require_exact_evidence_not_just_names():
    resources = tuple(row for row in _resources() if row.declaration.kind != "world.source_evidence")
    with pytest.raises(ValueError, match="source_prerequisite_missing"):
        _bundle(resources)


def test_catalog_contract_version_is_checked_before_owner_parsing():
    resources = _replace_input(_resources(), "environment.catalog", lambda value: value.update(contract_version="unknown"))
    with pytest.raises(ValueError, match="catalog_contract_unsupported"):
        _bundle(resources)


def test_stored_generated_manifest_uses_existing_validation_and_catalog_owner():
    resources = _resources()
    first = _bundle(resources)
    manifest = _resource("environment", "environment.manifest", first.product("environment_manifest").snapshot.data)
    changed = (manifest, *(row for row in resources if row.declaration.kind != "environment.generator_request"))
    assert _bundle(changed).product("zone_projection").snapshot.data == first.product("zone_projection").snapshot.data


def test_unsupported_derived_capability_is_not_released_by_bundle():
    resources = _resources()
    with pytest.raises(ValueError, match="held_capability"):
        compile_world_resources(replace(_definition(resources), derived_product_kinds=("movement_cost_grid",)), resources)


def test_second_ingestion_reports_conflict_instead_of_silent_precedence():
    bundle = _bundle()
    data = scenario_data_from_world_bundle(bundle)
    with pytest.raises(ValueError):
        compile_world_bundle_scenario(bundle, scenario_data=data)


def _publish(tmp_path, bundle):
    manifest = tmp_path / "bundle.json"
    manifest.write_bytes(bundle.manifest.data)
    payloads = []
    for index, product in enumerate(bundle.products):
        path = tmp_path / f"product-{index}.json"
        path.write_bytes(product.snapshot.data)
        payloads.append(path.name)
    key, pin = bundle.declaration.key, bundle.declaration.content_pin
    return {"manifest_file": manifest.name, "payload_files": payloads,
            "manifest_pin": {"profile": pin.profile, "digest": pin.digest},
            "key": {"namespace": key.namespace, "local_id": key.local_id, "exact_version": key.exact_version}}


def test_ordinary_file_scenario_and_lock_project_actual_selected_bundle_reads(tmp_path, monkeypatch):
    from python.experiment.resolved_input_lock import project_compiled_scenario_dependencies
    from python.scenario.compiler import ScenarioCompiler
    from python.scenario.compiler import service

    bundle = _bundle()
    selection = _publish(tmp_path, bundle)
    monkeypatch.setattr(service, "REPO_ROOT", str(tmp_path))
    path = tmp_path / "scenario.json"
    path.write_text(json.dumps({"world_bundle": selection, "scenario_name": "ordinary"}), encoding="utf-8")
    compiled = ScenarioCompiler.compile_path(str(path))
    assert compiled.zone_count == compiled.entity_count == 1
    assert "world_bundle" not in compiled.instantiate()
    assert compiled.instantiate()["meta"]["world_bundle"]["manifest_pin"] == selection["manifest_pin"]
    dependencies = project_compiled_scenario_dependencies(compiled, repo_root=tmp_path)
    assert set(dependencies) == {path.name, selection["manifest_file"], *selection["payload_files"]}
    assert sum(row.role == "resource" for row in compiled.semantic_dependency_facts) == 1 + len(bundle.products)
    # A retained semantic v1 projection is distinct from a new exact selection.
    import os

    changed = tmp_path / selection["payload_files"][0]
    stamp = changed.stat()
    changed.write_bytes(changed.read_bytes() + b" ")
    os.utime(changed, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
    assert compiled.is_fresh()
    assert project_compiled_scenario_dependencies(compiled, repo_root=tmp_path) == dependencies
    ScenarioCompiler.clear_cache()
    with pytest.raises(ValueError):
        ScenarioCompiler.compile_path(str(path))
    assert compiled.entity_count == 1


@pytest.mark.parametrize("encoding", ["utf-8-sig", "utf-16"])
def test_pinned_prefab_json_bytes_remain_fresh_for_cache_and_input_lock(tmp_path, monkeypatch, encoding):
    from python.experiment.resolved_input_lock import project_compiled_scenario_dependencies
    from python.scenario.compiler import ScenarioCompiler, service

    *others, prefab = _resources()
    payload = prefab.snapshot.data.decode("utf-8").encode(encoding)
    encoded = _resource("aircraft", "scenario.prefab", payload)
    selection = _publish(tmp_path, _bundle((*others, encoded)))
    monkeypatch.setattr(service, "REPO_ROOT", str(tmp_path))
    source = tmp_path / "scenario.json"
    source.write_text(json.dumps({"world_bundle": selection}), encoding="utf-8")
    compiled = ScenarioCompiler.compile_path(str(source))
    assert compiled.entity_count == compiled.zone_count == 1
    assert compiled.is_fresh() and compiled.is_fresh(require_exact_resources=True)
    assert ScenarioCompiler.compile_path(str(source)) is compiled
    facts = project_compiled_scenario_dependencies(compiled, repo_root=tmp_path)
    assert set(facts) == {source.name, selection["manifest_file"], *selection["payload_files"]}


@pytest.mark.parametrize("member,reason", [
    ("manifest", "content_pin_mismatch"), ("payload", "payload_prerequisite_missing"),
])
def test_cached_world_selection_requires_the_same_bytes_as_a_cold_read(tmp_path, monkeypatch, member, reason):
    import os

    from python.experiment.resolved_input_lock import project_compiled_scenario_dependencies
    from python.scenario.compiler import ScenarioCompiler, service

    selection = _publish(tmp_path, _bundle())
    monkeypatch.setattr(service, "REPO_ROOT", str(tmp_path))
    source = tmp_path / "scenario.json"
    source.write_text(json.dumps({"world_bundle": selection}), encoding="utf-8")
    compiled = ScenarioCompiler.compile_path(str(source))
    before = project_compiled_scenario_dependencies(compiled, repo_root=tmp_path)
    label = selection["manifest_file"] if member == "manifest" else selection["payload_files"][0]
    selected = tmp_path / label
    stamp = selected.stat()
    original = selected.read_bytes()
    selected.write_bytes(original + b" ")
    os.utime(selected, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
    assert selected.stat().st_mtime_ns == stamp.st_mtime_ns
    assert project_compiled_scenario_dependencies(compiled, repo_root=tmp_path) == before
    with pytest.raises(ValueError, match=reason):
        ScenarioCompiler.compile_path(str(source))
    # Failed selection does not evict or relabel the retained product.
    selected.write_bytes(original)
    os.utime(selected, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
    assert ScenarioCompiler.compile_path(str(source)) is compiled
    assert compiled.instantiate()["meta"]["world_bundle"]["manifest_pin"] == selection["manifest_pin"]
    selected.write_bytes(original + b" ")
    ScenarioCompiler.clear_cache()
    with pytest.raises(ValueError, match=reason):
        ScenarioCompiler.compile_path(str(source))


@pytest.mark.parametrize("member", ["manifest", "payload"])
@pytest.mark.parametrize("same_bytes", [False, True])
@pytest.mark.parametrize("suffix", [".json", ".payload"])
def test_world_resource_locator_retarget_invalidates_compiler_not_retained_bundle(tmp_path, monkeypatch, member, same_bytes, suffix):
    import os

    from python.experiment.resolved_input_lock import InputLockError, project_compiled_scenario_dependencies
    from python.scenario.compiler import ScenarioCompiler, service

    bundle = _bundle()
    selection = _publish(tmp_path, bundle)
    label = selection["manifest_file"] if member == "manifest" else selection["payload_files"][0]
    target = tmp_path / label
    alternate = tmp_path / ("alternate" + suffix)
    alternate.write_bytes(target.read_bytes() if same_bytes else b'{}')
    stamp = target.stat()
    os.utime(alternate, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
    alias = tmp_path / "selected-resource.json"
    try:
        alias.symlink_to(target.name)
    except OSError as exc:
        pytest.skip(f"file symlinks unavailable: {exc}")
    if member == "manifest":
        selection["manifest_file"] = alias.name
    else:
        selection["payload_files"][0] = alias.name
    path = tmp_path / "scenario.json"
    path.write_text(json.dumps({"world_bundle": selection}), encoding="utf-8")
    monkeypatch.setattr(service, "REPO_ROOT", str(tmp_path))
    compiled = ScenarioCompiler.compile_path(str(path))
    before = compiled.instantiate()
    fact = next(row for row in compiled.semantic_dependency_facts if row.path == str(alias))
    assert fact.role == "resource" and fact.canonical_path == str(target)
    assert compiled.is_fresh()
    assert alias.is_symlink() and alias.resolve() == target
    alias.unlink()
    alias.symlink_to(alternate.name)
    assert alias.stat().st_mtime_ns == stamp.st_mtime_ns
    assert not compiled.is_fresh()
    with pytest.raises(InputLockError, match="scenario_dependencies_stale"):
        project_compiled_scenario_dependencies(compiled, repo_root=tmp_path)
    assert compiled.instantiate() == before
    # Historical bundles never reopen locators; their selected bytes still work.
    assert compile_world_bundle_scenario(bundle).entity_count == 1
    if same_bytes:
        replacement = ScenarioCompiler.compile_path(str(path))
        assert replacement is not compiled and replacement.is_fresh()
        fact = next(row for row in replacement.semantic_dependency_facts if row.path == str(alias))
        assert fact.canonical_path == str(alternate)
        assert fact.digest_profile == ("semantic_json" if suffix == ".json" else "raw_bytes")
    else:
        with pytest.raises(ValueError):
            ScenarioCompiler.compile_path(str(path))
        assert ScenarioCompiler._path_cache[str(path)] is compiled
    ScenarioCompiler.clear_cache()


@pytest.mark.parametrize("change", ["path", "pin", "version", "absent"])
def test_ordinary_scenario_selection_has_no_discovery_or_version_fallback(tmp_path, monkeypatch, change):
    from python.scenario.compiler import ScenarioCompiler, service

    selection = _publish(tmp_path, _bundle())
    monkeypatch.setattr(service, "REPO_ROOT", str(tmp_path))
    if change == "path":
        selection["manifest_file"] = "../outside.json"
    elif change == "pin":
        selection["manifest_pin"]["digest"] = "0" * 64
    elif change == "version":
        selection["key"]["exact_version"] = "wrong"
    else:
        selection["payload_files"] = selection["payload_files"][1:]
    with pytest.raises(ValueError):
        ScenarioCompiler.compile_data({"world_bundle": selection})


@pytest.mark.parametrize("field", ["generator_id", "generator_version"])
def test_unselected_generator_does_not_relabel_existing_implementation(field):
    resources = _replace_input(_resources(), "environment.generator_request", lambda value: value.update({field: "unselected"}))
    with pytest.raises(ValueError, match="generator_unsupported"):
        _bundle(resources)


def test_selected_bundle_reaches_real_native_setup_observation_and_independent_step():
    import ef_py
    from python.simulation.facade_batch import FacadeBatchBackend

    bundle = _bundle()
    compiled_a = compile_world_bundle_scenario(bundle, scenario_data={"scenario_name": "a"})
    compiled_b = compile_world_bundle_scenario(bundle, scenario_data={"scenario_name": "b"})
    database = str(Path(__file__).resolve().parents[2] / "examples/config/database")
    a = FacadeBatchBackend(database_path=database, compiled_scenario=compiled_a)
    b = FacadeBatchBackend(database_path=database, compiled_scenario=compiled_b)
    try:
        a.seed(101)
        b.seed(202)
        left, right = a.reset(), b.reset()
        assert len(left.entity_keys) == len(right.entity_keys) == 1
        left_ref, right_ref = a.facade.runtime_world_ref(0), b.facade.runtime_world_ref(0)
        assert not a.facade.runtime_world_ref_is_current(right_ref)
        assert not b.facade.runtime_world_ref_is_current(left_ref)
        before_a = float(left.observations[0].sim_time)
        before_b = float(right.observations[0].sim_time)
        after = a.step({left.entity_keys[0]: ef_py.PilotAction()})
        assert float(after.observations[0].sim_time) > before_a
        assert float(b.snapshot().observations[0].sim_time) == before_b
        # A loaded repository database is outside native branch reproduction.
        # This bundle must preserve that existing refusal, not widen its scope.
        with pytest.raises(RuntimeError, match="reproducible built-in"):
            a.facade.native_snapshot_expectation(0)
        assert compiled_a.is_fresh() and compiled_b.is_fresh()
    finally:
        a.close()
        b.close()


def _catalog_resources(*, units=None, name="engineering.catalog", member_path="definitions/selected.json"):
    if units is None:
        units = [{"name": "SelectedAircraft", "type": "Aircraft", "sensor_ref": "SelectedSensor",
                  "health": {"current_hp": 73, "max_hp": 73}},
                 {"name": "SelectedSensor", "type": "Sensor", "sensor": {"max_range": 12345}}]
    member = _resource(member_path, "content.unit_definitions", {"units": units})
    catalog = _resource(name, "content.unit_catalog_manifest", {
        "schema_version": "echelon_forge.unit_catalog.v1", "catalog_id": name, "exact_version": "1",
        "members": [{"path": member_path, "kind": "unit_definitions",
                     "content_pin": {"profile": RAW_PROFILE, "digest": member.snapshot.sha256}}],
    })
    base = _replace_input(_resources(), "scenario.prefab", lambda value: value["entities"][0].update(type="SelectedAircraft"))
    return (*base, catalog, member)


def test_second_domain_catalog_retains_exact_closure_and_reuses_unaffected_environment():
    first = _bundle(_catalog_resources())
    changed = _catalog_resources(units=[{"name": "SelectedAircraft", "type": "Aircraft"}])
    incremental = _bundle(changed, first)
    clean = _bundle(changed)
    assert incremental.manifest.data == clean.manifest.data
    assert incremental.product("unit_catalog").snapshot.data != first.product("unit_catalog").snapshot.data
    for role in ("environment_manifest", "zone_projection", "derived_products", "prefab:aircraft"):
        assert incremental.product(role) is first.product(role)
    unchanged = _bundle(changed, incremental)
    assert all(a is b for a, b in zip(unchanged.products, incremental.products))
    compiled = compile_world_bundle_scenario(incremental)
    assert compiled.unit_catalog.manifest.data == incremental.product("unit_catalog").snapshot.data
    assert compiled.unit_catalog.members[0].snapshot.data == incremental.product("unit_member:definitions/selected.json").snapshot.data
    recompiled = type(compiled)
    from python.scenario.compiler import ScenarioCompiler

    assert isinstance(ScenarioCompiler.compile_data(compiled.instantiate()), recompiled)
    assert ScenarioCompiler.compile_data(compiled.instantiate()).unit_catalog.to_metadata() == compiled.unit_catalog.to_metadata()


@pytest.mark.parametrize("change", ["missing", "extra", "wrong-kind", "wrong-pin", "orphan", "duplicate-path",
                                    "case-alias", "traversal", "dot-alias", "version", "manifest-identity"])
def test_catalog_product_requires_exact_typed_closed_member_selection(change):
    resources = list(_catalog_resources())
    manifest = json.loads(resources[-2].snapshot.data)
    if change == "missing":
        resources.pop()
    elif change == "extra":
        resources.append(_resource("extra.json", "content.unit_definitions", {"units": []}))
    elif change == "wrong-kind":
        resources[-1] = _resource(resources[-1].declaration.key.local_id, "content.vulnerability_evidence", resources[-1].snapshot.data)
    elif change == "orphan":
        resources.pop(-2)
    else:
        if change == "wrong-pin":
            manifest["members"][0]["content_pin"]["digest"] = "0" * 64
        elif change in ("duplicate-path", "case-alias"):
            other = dict(manifest["members"][0])
            if change == "case-alias":
                other["path"] = other["path"].upper()
                resources.append(_resource(other["path"], "content.unit_definitions", resources[-1].snapshot.data))
            manifest["members"].append(other)
        elif change in ("traversal", "dot-alias"):
            path = "../outside.json" if change == "traversal" else "definitions/./selected.json"
            manifest["members"][0]["path"] = path
            resources[-1] = _resource(path, "content.unit_definitions", resources[-1].snapshot.data)
        elif change == "version":
            manifest["exact_version"] = "2"
        else:
            manifest["catalog_id"] = "not-selected"
        index = next(i for i, row in enumerate(resources) if row.declaration.kind == "content.unit_catalog_manifest")
        resources[index] = _resource("engineering.catalog", "content.unit_catalog_manifest", manifest)
    with pytest.raises(ValueError):
        _bundle(resources)


def test_historical_catalog_closure_survives_locator_removal_and_private_materialization(tmp_path):
    bundle = _bundle(_catalog_resources(member_path="manifest.json"))
    loaded = read_compiled_world_bundle(
        RawFileSnapshot(tmp_path / "gone", bundle.manifest.data),
        [RawFileSnapshot(tmp_path / str(i), row.snapshot.data) for i, row in enumerate(bundle.products)],
        expected=bundle.declaration,
    )
    selected = compile_world_bundle_scenario(loaded).unit_catalog
    with selected.materialized_manifest() as left, selected.materialized_manifest() as right:
        assert left != right and left.name != "manifest.json"
        assert left.read_bytes() == selected.manifest.data
        assert (left.parent / "manifest.json").read_bytes() == selected.members[0].snapshot.data
    assert not left.parent.exists() and not right.parent.exists()
    with pytest.raises(RuntimeError, match="intentional"):
        with selected.materialized_manifest() as failed:
            raise RuntimeError("intentional consumer failure")
    assert not failed.parent.exists()


def test_file_backed_catalog_bundle_lock_and_native_instances_consume_retained_population(tmp_path, monkeypatch):
    import ef_py
    from python.experiment.definition import ConfigComposition, EvaluationProtocol, Experiment, ExperimentRegistry, ScenarioRef, SeedSpec
    from python.experiment.resolved_input_lock import build_resolved_input_lock, project_compiled_scenario_dependencies
    from python.scenario.compiler import ScenarioCompiler, service
    from python.simulation.facade_batch import FacadeBatchBackend

    bundle = _bundle(_catalog_resources())
    selection = _publish(tmp_path, bundle)
    monkeypatch.setattr(service, "REPO_ROOT", str(tmp_path))
    scenario = tmp_path / "scenario.json"
    scenario.write_text(json.dumps({"scenario_name": "catalog-world", "world_bundle": selection}))
    compiled = ScenarioCompiler.compile_path(str(scenario))
    lock = project_compiled_scenario_dependencies(compiled, repo_root=tmp_path)
    assert set(lock) == {scenario.name, selection["manifest_file"], *selection["payload_files"]}
    registry = ExperimentRegistry()
    registry.register_config_base("catalog_world", {"n_envs": 2})
    registry.register_evaluation_protocol(EvaluationProtocol("smoke", "bounded native setup"))
    experiment = Experiment("catalog_world", ScenarioRef(scenario.name), ConfigComposition("catalog_world", {}), SeedSpec((101, 202)), "smoke")
    resolved = build_resolved_input_lock(experiment, registry, repo_root=tmp_path, compiled_scenario=compiled)
    assert resolved.as_dict()["input_lock"]["dependencies"] == lock
    a = FacadeBatchBackend(scenario_path=str(scenario), world_count=2)
    # Neither source removal nor constructor sibling creates shared mutable state.
    for label in (selection["manifest_file"], *selection["payload_files"]):
        (tmp_path / label).unlink()
    b = FacadeBatchBackend(compiled_scenario=compiled)
    try:
        left, right = a.reset(), b.reset()
        assert len(left.entity_keys) == 2 and len(right.entity_keys) == 1
        assert all(float(obs.health) == 73 for obs in (*left.observations, *right.observations))
        assert all(float(obs.sim_time) == 0 for obs in (*left.observations, *right.observations))
        assert not a.facade.runtime_world_ref_is_current(b.facade.runtime_world_ref(0))
        advanced = a.step({key: ef_py.PilotAction() for key in left.entity_keys})
        assert all(float(obs.sim_time) > 0 for obs in advanced.observations)
        assert float(b.snapshot().observations[0].sim_time) == 0
        assert all(float(obs.sim_time) == 0 for obs in a.reset().observations)
        # The selected unique aircraft type actually materialized in each World.
        assert all(len(obs.contacts) == 0 for obs in a.snapshot().observations)
        expected = a.facade.native_snapshot_expectation(0)
        fork = a.facade.fork_native_branch_if_current(0, expected, "a" * 64, 8)
        assert fork.status == ef_py.RuntimeNativeBranchForkStatus.Forked, fork.diagnostic
        child = fork.take_branch()
        assert child.step_pilot_actions([])
        assert a.facade.validate_native_snapshot_expectation(0, expected).current()
        a.close()
        assert len(b.reset().entity_keys) == 1
    finally:
        a.close()
        b.close()


@pytest.mark.parametrize("units", [
    [{"name": "SelectedAircraft", "type": "Aircraft", "engine_ref": "MissingEngine"}],
    [{"name": "SelectedAircraft", "type": "Aircraft", "engine_ref": "Sensor"}, {"name": "Sensor", "type": "Sensor"}],
    [{"name": "SelectedAircraft", "type": "Aircraft", "embarked_air_ops": {"helo_unit_name": "SelectedAircraft"}}],
])
def test_second_domain_semantic_admission_stays_native_and_failed_new_instance_keeps_old(units):
    from python.simulation.facade_batch import FacadeBatchBackend

    original = compile_world_bundle_scenario(_bundle(_catalog_resources()))
    backend = FacadeBatchBackend(compiled_scenario=original)
    try:
        before = backend.reset()
        malformed = compile_world_bundle_scenario(_bundle(_catalog_resources(units=units)))
        with pytest.raises(ValueError, match="compiled catalog rejected"):
            FacadeBatchBackend(compiled_scenario=malformed)
        assert backend.snapshot().entity_keys == before.entity_keys
        assert float(backend.snapshot().observations[0].sim_time) == 0
    finally:
        backend.close()


def test_compiled_catalog_conflicts_and_nonadmitting_setup_target_fail_before_mutation():
    from python.scenario.runtime import build_compiled_world_layout, load_compiled_scenario_for_setup_target
    from python.simulation.facade_batch import FacadeBatchBackend

    compiled = compile_world_bundle_scenario(_bundle(_catalog_resources()))
    with pytest.raises(ValueError, match="exactly one"):
        FacadeBatchBackend(database_path="ambient", compiled_scenario=compiled)
    with pytest.raises(ValueError, match="compiled scenario setup"):
        FacadeBatchBackend(compiled_scenario=compiled, setup_factory=lambda _: None)
    with pytest.raises(ValueError, match="does not admit"):
        load_compiled_scenario_for_setup_target(object(), compiled, seeds=[1])
    with pytest.raises(ValueError, match="detached layout"):
        build_compiled_world_layout(compiled, seed=1)
    backend = FacadeBatchBackend(compiled_scenario=compiled)
    try:
        selected = compile_world_bundle_scenario(_bundle(_catalog_resources(name="other.catalog")))
        ref = backend.facade.runtime_world_ref(0)
        with pytest.raises(ValueError, match="selection mismatch"):
            load_compiled_scenario_for_setup_target(backend, selected, seeds=[1])
        assert backend.facade.runtime_world_ref_is_current(ref)
        assert len(backend.reset().entity_keys) == 1
    finally:
        backend.close()


@pytest.mark.parametrize("source", ["bundle-path", "plain-path", "plain-compiled"])
def test_setup_factory_cannot_shadow_an_explicit_scenario(tmp_path, monkeypatch, source):
    from python.scenario.compiler import ScenarioCompiler, service
    from python.simulation.facade_batch import FacadeBatchBackend
    from tests.runtime.bindings.test_unit_catalog_admission import _catalog, _setup

    monkeypatch.setattr(service, "REPO_ROOT", str(tmp_path))
    scenario = tmp_path / "scenario.json"
    data = ({"world_bundle": _publish(tmp_path, _bundle(_catalog_resources()))}
            if source == "bundle-path" else {"entities": []})
    scenario.write_text(json.dumps(data), encoding="utf-8")
    recipe = ({"compiled_scenario": ScenarioCompiler.compile_path(str(scenario))}
              if source == "plain-compiled" else {"scenario_path": str(scenario)})
    # A standalone factory may select its own population. It must not silently
    # replace the authored recipe, even if both catalogs have the same name.
    request, _ = _catalog(tmp_path / "alternative", [{"name": "SelectedAircraft", "type": "Aircraft",
                                                     "health": {"current_hp": 41, "max_hp": 41}}])
    calls = []

    def factory(seeds):
        calls.append(seeds)
        return _setup(len(seeds))

    with pytest.raises(ValueError, match="setup_factory.*scenario"):
        FacadeBatchBackend(catalog_request=request, setup_factory=factory, **recipe)
    assert not calls
    standalone = FacadeBatchBackend(catalog_request=request, setup_factory=factory)
    try:
        assert standalone.reset().observations[0].health == 41
        assert len(calls) == 1
    finally:
        standalone.close()
    if source == "bundle-path":
        selected = FacadeBatchBackend(**recipe)
        try:
            assert selected.reset().observations[0].health == 73
        finally:
            selected.close()


def test_compiled_catalog_setup_rejects_legacy_applier_before_either_world_changes():
    from python.scenario.runtime.batch_apply import _load_compiled_scenario_for_setup_target
    from python.scenario.runtime.world_setup import apply_world_setup_payload_maintained
    from python.simulation.facade_batch import FacadeBatchBackend

    compiled = compile_world_bundle_scenario(_bundle(_catalog_resources()))
    alternate = compile_world_bundle_scenario(_bundle(_catalog_resources(units=[{
        "name": "SelectedAircraft", "type": "Aircraft", "health": {"current_hp": 41, "max_hp": 41},
    }])))
    selected = FacadeBatchBackend(compiled_scenario=compiled)
    sibling = FacadeBatchBackend(compiled_scenario=alternate)
    calls = []

    def legacy_applier(target, **payload):
        calls.append(target)
        return apply_world_setup_payload_maintained(sibling, **payload)

    try:
        assert selected.reset().observations[0].health == 73
        assert sibling.reset().observations[0].health == 41
        refs = [owner.facade.runtime_world_ref(0) for owner in (selected, sibling)]
        with pytest.raises(ValueError, match="compiled unit catalog"):
            _load_compiled_scenario_for_setup_target(selected, compiled, seeds=[7], setup_payload_apply=legacy_applier)
        assert not calls
        assert selected.facade.runtime_world_ref_is_current(refs[0])
        assert sibling.facade.runtime_world_ref_is_current(refs[1])
        assert selected.snapshot().observations[0].health == 73
        assert sibling.snapshot().observations[0].health == 41
    finally:
        sibling.close()
        selected.close()


@pytest.mark.parametrize("part", ["manifest", "member", "pin", "key", "unknown"])
def test_retained_catalog_transport_rejects_malformed_or_resealed_envelope(part):
    from python.scenario.unit_catalog_resource import SelectedUnitCatalog

    data = compile_world_bundle_scenario(_bundle(_catalog_resources())).unit_catalog.to_metadata()
    if part == "manifest":
        data["manifest_utf8"] = 17
    elif part == "member":
        data["members"][0]["utf8"] = 17
    elif part == "pin":
        data["members"][0]["utf8"] += " "
    elif part == "key":
        data["key"]["exact_version"] = "wrong"
    else:
        data["unknown"] = True
    with pytest.raises(ValueError):
        SelectedUnitCatalog.from_metadata(data)


@pytest.mark.parametrize(("producer", "invalidated"), [
    ("_resource_index", {"environment_manifest", "zone_projection", "derived_products"}),
    ("generator", {"environment_manifest"}),
    ("projection_setup", {"zone_projection"}),
    ("projection", {"zone_projection", "derived_products"}),
    ("derived_products", {"derived_products"}),
])
def test_build_recipe_tracks_only_its_actual_owners(monkeypatch, producer, invalidated):
    from python.scenario import world_resources as owner

    first = _bundle()
    old = owner._producer_sources

    def changed(selections):
        pins = old(selections)
        path = f"scenario/environment_substrate/{producer}.py"
        assert path in pins
        pins[path] = "1" * 64
        return pins

    monkeypatch.setattr(owner, "_producer_sources", changed)
    second = _bundle(previous=first)
    assert second.manifest.data == _bundle().manifest.data != first.manifest.data
    assert {row.role for row in second.products if row is not first.product(row.role)} == invalidated
    assert all(row.snapshot.data == first.product(row.role).snapshot.data for row in second.products)


def test_previous_build_record_is_readable_but_not_a_scoped_recipe_cache_hit():
    original = _bundle()
    value = json.loads(original.manifest.data)
    record = value["build_record"]
    record["profile"] = "ef.world-build-record.v1"
    selections = {row["slot"]: row for row in value["sources"]}
    options = {"environment_manifest": {}, "zone_projection": {"profile_id": original.definition.projection_profile_id},
               "derived_products": {"profile_id": original.definition.projection_profile_id,
                                    "kinds": list(original.definition.derived_product_kinds)}}
    for row in value["products"]:
        role = row["role"]
        if role in options:
            row["recipe_pin"] = _pin(_recipe_pin(role, original.product(role).input_pins, options[role],
                                                 record["producer_sources"], selections, build_profile=record["profile"]))
    manifest = RawFileSnapshot(Path("legacy.json"), encode_codepoint_finite_json_bytes(value))
    expected = replace(original.declaration, content_pin=ContentPin(RAW_PROFILE, manifest.sha256))
    legacy = read_compiled_world_bundle(manifest, [p.snapshot for p in original.products], expected=expected)
    migrated = _bundle(previous=legacy)
    assert migrated.manifest.data == original.manifest.data
    assert not json.loads(migrated.build_receipt.data)["reused_products"]
