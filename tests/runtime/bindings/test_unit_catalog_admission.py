"""Strict catalog selection consumed by real native factory/facade owners."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import shutil

import pytest

from python.runtime_bootstrap import ensure_repo_imports

ensure_repo_imports()

import ef_py  # noqa: E402


def _catalog(root, units=None):
    root.mkdir(exist_ok=True)
    if units is None:
        units = [{"name": "SelectedAircraft", "type": "Aircraft", "sensor_ref": "SelectedSensor"},
                 {"name": "SelectedSensor", "type": "Sensor", "sensor": {"max_range": 12345}}]
    data = json.dumps({"units": units}).encode()
    (root / "selected.json").write_bytes(data)
    manifest = {
        "schema_version": "echelon_forge.unit_catalog.v1", "catalog_id": "engineering.catalog",
        "exact_version": "1", "members": [{"path": "selected.json", "kind": "unit_definitions",
            "content_pin": {"profile": "raw-file-sha256.v1", "digest": hashlib.sha256(data).hexdigest()}}],
    }
    return _request(root, manifest), manifest


def _request(root, manifest):
    data = json.dumps(manifest).encode()
    (root / "manifest.json").write_bytes(data)
    request = ef_py.UnitCatalogRequest()
    request.manifest_path = str(root / "manifest.json")
    request.catalog_id, request.exact_version = "engineering.catalog", "1"
    pin = ef_py.ResourceContentPin()
    pin.profile, pin.digest = "raw-file-sha256.v1", hashlib.sha256(data).hexdigest()
    request.manifest_pin = pin
    return request


def _setup(world_count, name="SelectedAircraft"):
    setup = ef_py.BatchWorldSetupRequest()
    setup.seeds = [31 + i for i in range(world_count)]
    setup.time_steps = [0.05] * world_count
    spawns = []
    for index in range(world_count):
        spawn = ef_py.WorldSpawnRequest()
        spawn.world_index, spawn.type_name = index, name
        spawn.z, spawn.vy = 1000, 170
        spawns.append(spawn)
    setup.spawn_requests = spawns
    return setup


def test_selected_catalog_survives_source_changes_reset_growth_and_isolated_consumer(tmp_path):
    request, _ = _catalog(tmp_path / "source")
    facade = ef_py.RuntimeFacade(2)
    before = [facade.runtime_world_ref(i) for i in range(2)]
    result = facade.admit_unit_catalog(request)
    assert result.admitted(), result.diagnostic
    assert result.definition_count == 2
    assert result.manifest_sha256 == request.manifest_pin.digest
    assert all(facade.runtime_world_ref_is_current(ref) for ref in before)
    (tmp_path / "source/selected.json").write_text("removed after admission")
    (tmp_path / "source/shadow.json").write_text("unselected directory poison")
    facade.resize(3)
    ids = facade.apply_world_setup(_setup(3)).entity_ids
    assert len(ids) == 3 and all(ids)
    facade.step_batch()
    assert not facade.load_database(str(tmp_path / "source"))
    assert not facade.admit_unit_catalog(request).admitted()
    # Only the actual admitted immutable closure, not an ambient path, reaches
    # independent process-local native receivers.
    expected = facade.native_snapshot_expectation(0)
    fork = facade.fork_native_branch_if_current(0, expected, "a" * 64, 8)
    assert fork.status == ef_py.RuntimeNativeBranchForkStatus.Forked, fork.diagnostic
    child = fork.take_branch()
    assert child.snapshot_facts().state_digest == facade.native_snapshot_facts(0).state_digest
    assert child.step_pilot_actions([])
    assert facade.validate_native_snapshot_expectation(0, expected).current()
    facade.reset_batch()
    assert all(facade.apply_world_setup(_setup(3)).entity_ids)
    sibling = ef_py.RuntimeFacade(1)
    assert all(sibling.apply_world_setup(_setup(1, "Aircraft")).entity_ids)


@pytest.mark.parametrize("change", ["manifest_pin", "member_pin", "missing", "version", "kind",
                                    "duplicate", "traversal", "profile", "source_reseal"])
def test_rejected_selection_keeps_native_source_and_builtin_factory(tmp_path, change):
    request, manifest = _catalog(tmp_path)
    facade = ef_py.RuntimeFacade(1)
    expected = facade.native_snapshot_expectation(0)
    if change == "manifest_pin":
        request.manifest_pin.digest = "0" * 64
    elif change == "member_pin":
        (tmp_path / "selected.json").write_text("replacement")
    elif change == "missing":
        (tmp_path / "selected.json").unlink()
    elif change == "version":
        request.exact_version = "2"
    elif change == "source_reseal":
        # Coordinated candidate+metadata edits do not select a new trusted manifest.
        (tmp_path / "selected.json").write_text("{}")
        manifest["members"][0]["content_pin"]["digest"] = hashlib.sha256(b"{}").hexdigest()
        _request(tmp_path, manifest)
    else:
        if change == "kind":
            manifest["members"][0]["kind"] = "research"
        elif change == "duplicate":
            manifest["members"].append(manifest["members"][0].copy())
        elif change == "traversal":
            manifest["members"][0]["path"] = "../selected.json"
        elif change == "profile":
            manifest["members"][0]["content_pin"]["profile"] = "canonical-json.v1"
        request = _request(tmp_path, manifest)
    result = facade.admit_unit_catalog(request)
    assert not result.admitted()
    assert result.diagnostic
    assert facade.validate_native_snapshot_expectation(0, expected).current()
    assert all(facade.apply_world_setup(_setup(1, "Aircraft")).entity_ids)


@pytest.mark.parametrize("units", [
    [{"name": "A", "type": "Aircraft", "engine_ref": "Engine"}],
    [{"name": "A", "type": "Aircraft", "engine_ref": "B"}, {"name": "B", "type": "Sensor"}],
    [{"name": "A", "type": "Aircraft"}, {"name": "A", "type": "Facility"}],
    [{"name": "A", "type": "Aircraft", "sensor_refs": [17]}],
    [{"name": "A", "type": "Aircraft", "sensor_refs": [], "sensor": {"max_range": 42}}],
    [{"name": "A", "type": "Aircraft", "default_loadout": {"01": "Store"}}],
    [{"name": "A", "type": "Aircraft", "default_loadout": {"1x": "Store"}}],
    [{"name": "A", "type": "Aircraft", "default_loadout": {"1": []}}],
    [{"name": "A", "type": "Aircraft", "embarked_air_ops": []}],
    [{"name": "A", "type": "Aircraft", "rcs_profile_ref": "currently_unread"}],
    [{"name": "A", "type": "Aircraft", "embarked_air_ops": {"helo_unit_name": "A"}}],
])
def test_required_dependency_and_interpretation_closure_is_not_ambient(tmp_path, units):
    request, _ = _catalog(tmp_path, units)
    facade = ef_py.RuntimeFacade(2)
    result = facade.admit_unit_catalog(request)
    assert not result.admitted()
    assert result.diagnostic
    assert all(facade.apply_world_setup(_setup(2, "Aircraft")).entity_ids)


@pytest.mark.parametrize("payload", [
    {"name": "A", "type": "Facility", "units": {}},
    {"name": "A", "type": "Facility", "units": []},
    {"name": "A", "type": "Facility", "units": [{"name": "B", "type": "Facility"}]},
    {"units": []},
])
def test_invalid_or_ambiguous_document_does_not_drop_authored_records(tmp_path, payload):
    request, manifest = _catalog(tmp_path)
    member = tmp_path / "selected.json"
    member.write_text(json.dumps(payload))
    manifest["members"][0]["content_pin"]["digest"] = hashlib.sha256(member.read_bytes()).hexdigest()
    path = Path(request.manifest_path)
    path.write_text(json.dumps(manifest))
    pin = ef_py.ResourceContentPin()
    pin.profile, pin.digest = "raw-file-sha256.v1", hashlib.sha256(path.read_bytes()).hexdigest()
    request.manifest_pin = pin
    facade = ef_py.RuntimeFacade(1)
    result = facade.admit_unit_catalog(request)
    assert not result.admitted()
    assert "definition_document_invalid" in result.diagnostic
    assert all(facade.apply_world_setup(_setup(1, "Aircraft")).entity_ids)


@pytest.mark.parametrize("source", [
    b'{"units":[{"name":"A","na\\u006de":"B","type":"Facility"}]}',
    b'{"name":"A","type":"Facility","bad":"\xff"}',
])
def test_structural_reader_rejects_decoded_duplicate_keys_and_invalid_utf8(tmp_path, source):
    _, manifest = _catalog(tmp_path)
    (tmp_path / "selected.json").write_bytes(source)
    manifest["members"][0]["content_pin"]["digest"] = hashlib.sha256(source).hexdigest()
    request = _request(tmp_path, manifest)
    facade = ef_py.RuntimeFacade(1)
    result = facade.admit_unit_catalog(request)
    assert not result.admitted()
    assert "json_invalid" in result.diagnostic
    assert all(facade.apply_world_setup(_setup(1, "Aircraft")).entity_ids)


@pytest.mark.parametrize("cycle", [False, True])
def test_recursive_embarked_materialization_distinguishes_selected_child_from_cycle(tmp_path, cycle):
    units = [{"name": "A", "type": "Aircraft", "embarked_air_ops": {"helo_unit_name": "B"}},
             {"name": "B", "type": "Aircraft"}]
    if cycle:
        units[1]["embarked_air_ops"] = {"helo_unit_name": "A"}
    request, _ = _catalog(tmp_path, units)
    facade = ef_py.RuntimeFacade(1)
    result = facade.admit_unit_catalog(request)
    assert result.admitted() is not cycle
    if cycle:
        assert "materialization_cycle" in result.diagnostic
    else:
        assert all(facade.apply_world_setup(_setup(1, "A")).entity_ids)


@pytest.mark.parametrize("evidence", ["selected", "missing", "wrong_target", "duplicate"])
def test_vulnerability_descriptor_closure_uses_only_selected_role_and_target(tmp_path, evidence):
    _, manifest = _catalog(tmp_path, [{"name": "A", "type": "Aircraft", "damage_model": {
        "vulnerability": {"synthetic": True, "evidence_dataset_ref": "selected.evidence"}}}])
    descriptor = {"dataset_id": "selected.evidence", "target_type": "Other" if evidence == "wrong_target" else "A",
                  "source_kind": "synthetic", "source_ref": "selected-source"}
    source = json.dumps(descriptor).encode()
    (tmp_path / "evidence.json").write_bytes(source)
    if evidence != "missing":
        manifest["members"].append({"path": "evidence.json", "kind": "vulnerability_evidence",
            "content_pin": {"profile": "raw-file-sha256.v1", "digest": hashlib.sha256(source).hexdigest()}})
    if evidence == "duplicate":
        (tmp_path / "other-evidence.json").write_bytes(source)
        manifest["members"].append({**manifest["members"][-1], "path": "other-evidence.json"})
    request = _request(tmp_path, manifest)
    facade = ef_py.RuntimeFacade(1)
    result = facade.admit_unit_catalog(request)
    assert result.admitted() is (evidence == "selected"), result.diagnostic
    assert all(facade.apply_world_setup(_setup(1, "A" if result.admitted() else "Aircraft")).entity_ids)


def test_exact_selected_catalog_relocates_without_source_tree_or_directory_scan(tmp_path):
    request, _ = _catalog(tmp_path / "source")
    shutil.copytree(tmp_path / "source", tmp_path / "relocated")
    request.manifest_path = str(tmp_path / "relocated/manifest.json")
    (tmp_path / "source/selected.json").unlink()
    (tmp_path / "relocated/not_selected.json").write_text("not JSON")
    facade = ef_py.RuntimeFacade(1)
    assert facade.admit_unit_catalog(request).admitted()
    assert all(facade.apply_world_setup(_setup(1)).entity_ids)


def test_neutral_facade_batch_provider_consumes_selected_native_catalog(tmp_path):
    from python.simulation.facade_batch import FacadeBatchBackend

    request, _ = _catalog(tmp_path)
    backend = FacadeBatchBackend(catalog_request=request, setup_factory=lambda _: _setup(1))
    try:
        (tmp_path / "selected.json").unlink()
        assert len(backend.reset().entity_keys) == 1
        assert backend.facade.world_count() == 1
    finally:
        backend.close()
    with pytest.raises(ValueError, match="exactly one"):
        FacadeBatchBackend(database_path="ambient", catalog_request=request, setup_factory=lambda _: _setup(1))


def test_shipped_exact_airbase_catalog_uses_existing_domain_definition():
    root = Path(__file__).resolve().parents[3]
    path = root / "examples/config/native_airbase_catalog.v1.json"
    request = ef_py.UnitCatalogRequest()
    request.manifest_path = str(path)
    request.catalog_id, request.exact_version = "native.generic_airbase", "1"
    pin = ef_py.ResourceContentPin()
    pin.profile = "raw-file-sha256.v1"
    pin.digest = "8e1463dc0530299475bfc3fb232196bfbfb04bfceecf9fb62107c629f7d6123c"
    request.manifest_pin = pin
    assert hashlib.sha256(path.read_bytes()).hexdigest() == pin.digest
    facade = ef_py.RuntimeFacade(2)
    result = facade.admit_unit_catalog(request)
    assert result.admitted(), result.diagnostic
    assert result.definition_count == 1
    assert all(facade.apply_world_setup(_setup(2, "Generic_Airbase")).entity_ids)


def test_loadout_station_uses_retained_native_owner_not_source_or_ambient_names(tmp_path):
    from python.simulation.facade_batch import FacadeBatchBackend

    request, _ = _catalog(tmp_path, [
        {"name": "SelectedAircraft", "type": "Aircraft",
         "ammo": {"missiles_remaining": 0, "max_missiles": 3},
         "hardpoints": [{"station_id": station, "capacity_kg": 50} for station in (8, 3)],
         "default_loadout": {"8": "SelectedStore", "3": ["OtherStore", "SelectedStore"]}},
        {"name": "SelectedStore", "type": "Missile", "mass_kg": 10},
        {"name": "OtherStore", "type": "Missile", "mass_kg": 10},
    ])
    backend = FacadeBatchBackend(catalog_request=request, setup_factory=lambda _: _setup(1))
    try:
        (tmp_path / "selected.json").write_text("source no longer contains definitions")
        facade = backend.facade
        assert facade.resolve_default_loadout_station(0, "SelectedAircraft", "SelectedStore") == 3
        assert facade.resolve_default_loadout_station(0, "SelectedAircraft", "OtherStore") == 3
        with pytest.raises(ValueError, match="unknown_platform"):
            facade.resolve_default_loadout_station(0, "F-16C_Block50", "AIM-120C-7")
        with pytest.raises(ValueError, match="store_not_loaded"):
            facade.resolve_default_loadout_station(0, "SelectedAircraft", "missing")
        with pytest.raises(IndexError, match="world index"):
            facade.resolve_default_loadout_station(1, "SelectedAircraft", "SelectedStore")
        for platform, store in (("", "SelectedStore"), ("SelectedAircraft", "")):
            with pytest.raises(ValueError, match="nonempty"):
                facade.resolve_default_loadout_station(0, platform, store)
        initial = backend.reset()
        assert initial.instruments[0].missiles_remaining == 0
        # A valid authored station does not promise live rounds or release rights.
        assert facade.resolve_default_loadout_station(0, "SelectedAircraft", "SelectedStore") == 3
        backend.reset()
        assert facade.resolve_default_loadout_station(0, "SelectedAircraft", "SelectedStore") == 3
    finally:
        backend.close()


def test_legacy_loadout_projection_read_is_not_native_mutation():
    facade = ef_py.RuntimeFacade(1)
    expected = facade.native_snapshot_expectation(0)
    with pytest.raises(ValueError, match="store_not_loaded"):
        facade.resolve_default_loadout_station(0, "Aircraft", "missing")
    assert facade.validate_native_snapshot_expectation(0, expected).current()
    # The failed read must not consume pristine catalog admission.
    path = Path(__file__).resolve().parents[3] / "examples/config/database"
    assert facade.load_database(str(path))
    assert facade.resolve_default_loadout_station(0, "F-16C_Block50", "AIM-120C-7") == 2


def test_retained_catalog_branch_owns_future_state_after_source_shutdown(tmp_path):
    request, _ = _catalog(tmp_path)
    source = ef_py.RuntimeFacade(1)
    old = source.native_snapshot_expectation(0)
    assert source.admit_unit_catalog(request).admitted()
    assert not source.validate_native_snapshot_expectation(0, old).current()
    entity_id, = source.apply_world_setup(_setup(1)).entity_ids
    source.step_batch()
    before = source.native_snapshot_facts(0)
    expected = source.native_snapshot_expectation(0)
    ref = ef_py.WorldEntityRef()
    ref.world_index, ref.entity_id = 0, entity_id
    observation = ef_py.ObservationBatchRequest()
    observation.refs = [ref]
    observation.include_agent_observations = observation.include_instrument_states = True
    publication = source.publish_observation_packet(observation)
    assert source.observation_publication_is_current(publication)
    fork = source.fork_native_branch_if_current(0, expected, "a" * 64, 32)
    assert fork.status == ef_py.RuntimeNativeBranchForkStatus.Forked, fork.diagnostic
    left = fork.take_branch()
    right = left.checkpoint()
    assert right is not None
    assert left.runtime_world_ref() != right.runtime_world_ref()
    assert not right.validate_snapshot_expectation(left.snapshot_expectation()).current()
    assert source.validate_native_snapshot_expectation(0, expected).current()
    assert source.native_snapshot_facts(0).state_digest == before.state_digest
    (tmp_path / "selected.json").unlink()
    (tmp_path / "manifest.json").unlink()
    del source
    for _ in range(8):
        assert left.step_pilot_actions([]) and right.step_pilot_actions([])
        a, b = left.snapshot_facts(), right.snapshot_facts()
        assert (a.step, a.state_digest, a.rng_digest) == (b.step, b.state_digest, b.rng_digest)
        assert len(left.read_observation_packet([ref]).agent_observations) == 1
    retained = right.snapshot_expectation()
    assert left.step_pilot_actions([])
    assert right.validate_snapshot_expectation(retained).current()
    saved = right.checkpoint()
    assert saved is not None
    assert saved.snapshot_facts().state_digest == right.snapshot_facts().state_digest


def test_legacy_mutable_catalog_does_not_gain_branch_closure(tmp_path):
    request, _ = _catalog(tmp_path)
    source = ef_py.RuntimeFacade(1)
    assert source.load_unit_definitions(str(tmp_path / "selected.json"))
    assert source.apply_world_setup(_setup(1)).entity_ids
    with pytest.raises(RuntimeError, match="built-in or retained selected unit catalog"):
        source.native_snapshot_expectation(0)
    assert source.fork_native_branch(0, "a" * 64, 4) is None
    # A later strict selection cannot relabel the legacy owner's mutable table.
    assert not source.admit_unit_catalog(request).admitted()


def test_catalog_identity_is_bound_even_when_native_state_values_match(tmp_path):
    facade = ef_py.RuntimeFacade(1)
    expected = facade.native_snapshot_expectation(0)
    before = facade.native_snapshot_facts(0)
    request, _ = _catalog(tmp_path)
    assert facade.admit_unit_catalog(request).admitted()
    after = facade.native_snapshot_facts(0)
    assert (before.state_digest, before.rng_digest) == (after.state_digest, after.rng_digest)
    rejected = facade.fork_native_branch_if_current(0, expected, "a" * 64, 4)
    assert rejected.status == ef_py.RuntimeNativeBranchForkStatus.StaleState
    assert rejected.take_branch() is None
    admitted = facade.fork_native_branch_if_current(0, facade.native_snapshot_expectation(0), "a" * 64, 4)
    assert admitted.status == ef_py.RuntimeNativeBranchForkStatus.Forked
    assert admitted.take_branch() is not None
