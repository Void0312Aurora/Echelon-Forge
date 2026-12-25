"""Real neutral prefab imports with independent exact pins and no file fallback."""

from __future__ import annotations

from collections import Counter
from dataclasses import FrozenInstanceError, replace
import json

import pytest

from python.runtime_bootstrap import ensure_repo_imports

ensure_repo_imports()

from echelon_forge_sdk.client.transport import EmbeddedConsumerTransport  # noqa: E402
from echelon_forge_sdk.composition.byte_facts import raw_sha256  # noqa: E402
from echelon_forge_sdk.composition.declarations import ContentPin  # noqa: E402
from echelon_forge_sdk.composition.identity import encode_codepoint_finite_json_bytes  # noqa: E402
from echelon_forge_sdk.contracts.consumer_authoring import (  # noqa: E402
    INLINE_SCENARIO_INSPECTION,
    PREBOUND_PREFAB_SCENARIO_INSPECTION,
    InlineScenarioSelection,
    PreboundPrefabScenarioSelection,
    PrefabSourceSelection,
)
from echelon_forge_sdk.contracts.consumer_bytes import PinnedByteSelection  # noqa: E402
from echelon_forge_sdk.contracts.consumer_host import (  # noqa: E402
    ConsumerRefusal,
    ConsumerRefusalReason,
    SelectedReadService,
)
from python.scenario.compiler import ScenarioCompiler  # noqa: E402
from python.scenario.compiler import merge as merger, service as compiler_owner  # noqa: E402
from python.simulation.consumer_authoring import (  # noqa: E402
    InlineScenarioInspectionService,
    PreboundPrefabScenarioInspectionService,
)
from python.simulation.consumer_host import EmbeddedReadBinding, EmbeddedReadHost  # noqa: E402


from tests.runtime.bindings.consumer_passive_owner_fixtures import (  # noqa: E402
    _BLANK, _GREEN, _json, _pin, selected_prefab_sources,
)


@pytest.fixture
def neutral_sources():
    return selected_prefab_sources()

def _reader(inputs, **overrides):
    kwargs = {
        "contract_ref": PREBOUND_PREFAB_SCENARIO_INSPECTION.contract_ref,
        "contract_version": PREBOUND_PREFAB_SCENARIO_INSPECTION.contract_version,
        "max_input_bytes": 4096,
        "max_product_bytes": 4096,
        "max_import_occurrences": 8,
    }
    kwargs.update(overrides)
    return PreboundPrefabScenarioInspectionService(*inputs, **kwargs)


def _route(session, selection):
    reader = session.service(
        selection.family, contract_ref=selection.contract_ref, contract_version=selection.contract_version,
    )
    assert isinstance(reader, SelectedReadService)
    return reader


def _refuses(reason, operation, detail=None):
    with pytest.raises(ConsumerRefusal) as exc:
        operation()
    assert exc.value.reason is reason
    if detail is not None:
        assert detail in exc.value.diagnostic


def _forbid_path_access(monkeypatch):
    def unexpected(*args, **kwargs):
        pytest.fail("selected prebound compiler attempted filesystem/group path access")

    # Restrict only the relevant actual owner module references, not process
    # globals; import/bootstrap and the existing neutral native layout remain.
    monkeypatch.setattr(merger, "os", object())
    monkeypatch.setattr(merger, "open", unexpected, raising=False)
    monkeypatch.setattr(compiler_owner, "_mtime_ns", unexpected)
    monkeypatch.setattr(compiler_owner, "_expand_scenario_groups", unexpected)


def test_actual_prefab_owner_compiles_exact_source_set_with_legacy_semantic_parity(
    neutral_sources, tmp_path, monkeypatch,
):
    selected, source, prefabs = neutral_sources
    # Real legacy compile_path consumes a distinct physically present neutral
    # source set with the same content and occurrence order. No special
    # hand-written expanded product or mocked compiler.
    relocated = {}
    for index, (ref, data) in enumerate(prefabs.items()):
        path = tmp_path / f"{index}.json"
        path.write_bytes(data)
        relocated[ref] = str(path)
    legacy_raw = json.loads(source)
    legacy_raw["imports"] = [{"file": relocated[item["file"]]} for item in legacy_raw["imports"]]
    legacy_path = tmp_path / "scenario.json"
    legacy_path.write_bytes(_json(legacy_raw))
    legacy = ScenarioCompiler.compile_path(str(legacy_path))
    assert ScenarioCompiler.compile_path(str(legacy_path)) is legacy
    assert legacy.is_fresh()
    assert legacy.imported_files == tuple(item["file"] for item in legacy_raw["imports"])
    assert [row.role for row in legacy.dependencies] == ["source", "import", "import", "import"]
    assert legacy.zone_count == 2

    # The selected owner must neither open/map paths nor consult timestamp
    # provenance. Its source labels are not paths to the legacy fixture.
    _forbid_path_access(monkeypatch)
    with_pins = {item.file_ref: (item.content, prefabs[item.file_ref]) for item in selected.prefabs}
    owner = ScenarioCompiler.compile_prebound_sources(
        source, source_selection=selected.source, prefabs=with_pins, max_import_occurrences=3,
    )
    assert owner.source_selection == selected.source
    assert owner.product.source_path == "<inline>" and owner.product.dependencies == ()
    assert owner.product.semantic_digest == legacy.semantic_digest
    assert owner.product.instantiate() == legacy.instantiate()
    assert [(row.target.key.local_id, row.target.content_pin) for row in owner.import_occurrences] == [
        (_BLANK, _pin(prefabs[_BLANK]).pin),
        (_GREEN, _pin(prefabs[_GREEN]).pin),
        (_BLANK, _pin(prefabs[_BLANK]).pin),
    ]
    assert [row.consumer.local_id for row in owner.import_occurrences] == ["0", "1", "2"]

    supplied = dict(prefabs)
    reader = _reader((selected, source, supplied))
    supplied.clear()  # Trusted binding copied the immutable payload map.
    reading = reader.read()
    assert reading.selection == selected
    assert reading.import_occurrences == (selected.prefabs[1], selected.prefabs[0], selected.prefabs[1])
    assert reading.compiled_bytes == encode_codepoint_finite_json_bytes(legacy.instantiate())
    assert reading.compiled_semantic_sha256 == legacy.semantic_digest == raw_sha256(reading.compiled_bytes)
    assert reading.selection.source.pin.digest != reading.compiled_semantic_sha256
    assert (reading.scenario_name, reading.zone_count, reading.entity_count) == ("Selected public garden", 2, 0)
    assert "imports" not in json.loads(reading.compiled_bytes)
    assert [zone["name"] for zone in json.loads(reading.compiled_bytes)["environment"]["zones"]] == ["entry", "garden"]
    with pytest.raises(FrozenInstanceError):
        reading.import_occurrences = ()
    reader.close()
    _refuses(ConsumerRefusalReason.LOCAL_ACCESS_CLOSED, reader.read)
    assert reading.compiled_bytes == encode_codepoint_finite_json_bytes(legacy.instantiate())


@pytest.mark.parametrize("change", [
    "source_pin", "source_bytes", "prefab_pin", "prefab_count", "prefab_bytes",
    "missing_payload", "extra_payload", "unused_selection", "unbound_ref", "duplicate_ref_alias",
    "absolute_ref", "traversal_ref", "backslash_ref", "incomplete_import", "unknown_import_fields",
    "no_imports", "source_groups", "nested_imports", "prefab_groups", "invalid_source",
    "invalid_prefab", "duplicate_prefab_keys", "nonfinite_prefab", "malformed_prefab_shape",
    "input_budget", "product_budget", "occurrence_budget", "prefab_count_budget",
])
def test_prebound_owner_refuses_inexact_incomplete_or_unqualified_sources_without_fallback(
    neutral_sources, monkeypatch, change,
):
    selected, source, prefabs = neutral_sources
    raw = json.loads(source)
    kwargs = {}
    detail = None

    def new_source(document):
        data = _json(document)
        return replace(selected, source=_pin(data)), data

    def new_prefab(ref, data):
        prefabs[ref] = data
        return replace(
            selected,
            prefabs=tuple(replace(item, content=_pin(data)) if item.file_ref == ref else item
                          for item in selected.prefabs),
        )

    if change == "source_pin":
        selected = replace(selected, source=replace(selected.source, pin=_pin(b"wrong").pin))
    elif change == "source_bytes":
        source = source.replace(b"entry", b"grass")
    elif change == "prefab_pin":
        selected = replace(selected, prefabs=(
            replace(selected.prefabs[0], content=_pin(b"wrong")), selected.prefabs[1],
        ))
    elif change == "prefab_count":
        item = selected.prefabs[0]
        selected = replace(selected, prefabs=(
            replace(item, content=replace(item.content, size_bytes=item.content.size_bytes + 1)),
            selected.prefabs[1],
        ))
    elif change == "prefab_bytes":
        prefabs[_GREEN] = prefabs[_GREEN].replace(b"garden", b"forest")
    elif change == "missing_payload":
        del prefabs[_GREEN]
    elif change == "extra_payload":
        prefabs["more.json"] = b"{}"
    elif change == "unused_selection":
        prefabs["more.json"] = b"{}"
        selected = replace(selected, prefabs=(*selected.prefabs, PrefabSourceSelection("more.json", _pin(b"{}"))))
        detail = "unused selected prefab reference"
    elif change == "unbound_ref":
        raw["imports"][1]["file"] = "some/other.json"
        selected, source = new_source(raw)
        detail = "unbound selected prefab reference"
    elif change in {"duplicate_ref_alias", "absolute_ref", "traversal_ref", "backslash_ref"}:
        alias = {
            "duplicate_ref_alias": "./" + _GREEN,
            "absolute_ref": "/" + _GREEN,
            "traversal_ref": "parent/../" + _GREEN,
            "backslash_ref": _GREEN.replace("/", "\\"),
        }[change]
        raw["imports"][1]["file"] = alias
        selected, source = new_source(raw)
        # Even a trusted assembly's explicit pin cannot make an aliased
        # reference enter this profile or become a location to open.
        prefabs[alias] = prefabs.pop(_GREEN)
        selected = replace(selected, prefabs=(
            replace(selected.prefabs[0], file_ref=alias), selected.prefabs[1],
        ))
        detail = "without aliases"
    elif change == "incomplete_import":
        raw["imports"][1] = {}
        selected, source = new_source(raw)
        detail = "exactly one file reference"
    elif change == "unknown_import_fields":
        raw["imports"][1]["extra"] = "unsupported"
        selected, source = new_source(raw)
        detail = "exactly one file reference"
    elif change == "no_imports":
        raw.pop("imports")
        selected, source = new_source(raw)
        detail = "explicit nonempty imports"
    elif change == "source_groups":
        raw["groups"] = []
        selected, source = new_source(raw)
        detail = "group dependencies"
    elif change == "nested_imports":
        selected = new_prefab(_GREEN, b'{"imports":[]}')
        detail = "nested imports or groups"
    elif change == "prefab_groups":
        selected = new_prefab(_GREEN, b'{"groups":[]}')
        detail = "nested imports or groups"
    elif change == "invalid_source":
        source = b"\xff"
        selected = replace(selected, source=_pin(source))
    elif change == "invalid_prefab":
        selected = new_prefab(_GREEN, b"[]")
    elif change == "duplicate_prefab_keys":
        selected = new_prefab(_GREEN, b'{"zones":[],"zones":[]}')
    elif change == "nonfinite_prefab":
        selected = new_prefab(_GREEN, b'{"unused":1e999}')
    elif change == "malformed_prefab_shape":
        selected = new_prefab(_GREEN, b'{"zones":"not zones"}')
    elif change == "input_budget":
        kwargs["max_input_bytes"] = len(source) + sum(map(len, prefabs.values())) - 1
    elif change == "product_budget":
        kwargs["max_product_bytes"] = 1
    elif change == "occurrence_budget":
        kwargs["max_import_occurrences"] = 2
    elif change == "prefab_count_budget":
        kwargs["max_import_occurrences"] = 3
        for extra in ("more1.json", "more2.json"):
            prefabs[extra] = b"{}"
            selected = replace(selected, prefabs=(*selected.prefabs, PrefabSourceSelection(extra, _pin(b"{}"))))
        detail = "input count exceeds local occurrence limit"
    _forbid_path_access(monkeypatch)
    adapter = _reader((selected, source, prefabs), **kwargs)
    _refuses(ConsumerRefusalReason.OWNER_REFUSED, adapter.read, detail)
    host = EmbeddedReadHost(PREBOUND_PREFAB_SCENARIO_INSPECTION, lambda: adapter)
    _refuses(
        ConsumerRefusalReason.OWNER_REFUSED,
        lambda: host.attach(PREBOUND_PREFAB_SCENARIO_INSPECTION),
        detail,
    )
    assert adapter.closed and not host.closed
    host.close()


def test_same_family_exact_contract_routing_and_failed_preflight_isolation(neutral_sources):
    selected, source, prefabs = neutral_sources
    raw = json.loads(source)
    raw.pop("imports")
    inline_bytes = _json(raw)
    built = []

    def open_inline():
        return InlineScenarioInspectionService(
            InlineScenarioSelection(_pin(inline_bytes)), inline_bytes,
            contract_ref=INLINE_SCENARIO_INSPECTION.contract_ref,
            contract_version=INLINE_SCENARIO_INSPECTION.contract_version,
            max_source_bytes=4096, max_product_bytes=4096,
        )

    def open_prefabs():
        reader = _reader((selected, source, prefabs))
        built.append(reader)
        return reader

    host = EmbeddedReadHost(bindings=(
        EmbeddedReadBinding(INLINE_SCENARIO_INSPECTION, open_inline),
        EmbeddedReadBinding(PREBOUND_PREFAB_SCENARIO_INSPECTION, open_prefabs),
    ))
    connection = EmbeddedConsumerTransport().connect(host)
    inline_session = connection.host.attach(INLINE_SCENARIO_INSPECTION)
    selected_session = connection.host.attach(PREBOUND_PREFAB_SCENARIO_INSPECTION)
    inline_reader = _route(inline_session, INLINE_SCENARIO_INSPECTION)
    prefab_reader = _route(selected_session, PREBOUND_PREFAB_SCENARIO_INSPECTION)
    assert inline_reader.read().zone_count == 1
    first = prefab_reader.read()
    assert first.zone_count == 2
    assert INLINE_SCENARIO_INSPECTION.family is PREBOUND_PREFAB_SCENARIO_INSPECTION.family
    _refuses(ConsumerRefusalReason.UNSUPPORTED_CONTRACT, lambda: _route(inline_session, PREBOUND_PREFAB_SCENARIO_INSPECTION))
    _refuses(ConsumerRefusalReason.UNSUPPORTED_CONTRACT, lambda: _route(selected_session, INLINE_SCENARIO_INSPECTION))
    # Only a fresh bad assembly loses preflight; existing copied inputs are unchanged.
    prefabs[_GREEN] = b"{}"
    _refuses(ConsumerRefusalReason.OWNER_REFUSED, lambda: connection.host.attach(PREBOUND_PREFAB_SCENARIO_INSPECTION))
    assert built[1].closed and not built[0].closed
    assert prefab_reader.read() == first and inline_reader.read().zone_count == 1
    prefab_reader.close()
    assert selected_session.closed and not inline_session.closed
    _refuses(ConsumerRefusalReason.LOCAL_ACCESS_CLOSED, prefab_reader.read)
    assert inline_reader.read().zone_count == 1
    connection.close()
    assert inline_session.closed and not host.closed
    host.close()


def test_prebound_assembly_rejects_contract_substitution_and_mutable_input(neutral_sources):
    selected, source, prefabs = neutral_sources
    _refuses(
        ConsumerRefusalReason.UNSUPPORTED_CONTRACT,
        lambda: _reader(neutral_sources, contract_ref=INLINE_SCENARIO_INSPECTION.contract_ref),
    )
    with pytest.raises(TypeError):
        _reader((selected, bytearray(source), prefabs))
    with pytest.raises(TypeError):
        _reader((selected, source, {_GREEN: bytearray(prefabs[_GREEN])}))
    with pytest.raises(ValueError):
        _reader(neutral_sources, max_import_occurrences=True)


@pytest.mark.parametrize("profile", ["inline", "prefab"])
@pytest.mark.parametrize("contract_version,explicit_anchor,explicit_ambient", [
    ("1", False, False), ("2", False, False), ("2", True, False),
    ("3", False, False), ("3", True, True),
])
def test_selected_static_source_to_actual_fresh_native_worlds(
    profile, contract_version, explicit_anchor, explicit_ambient, neutral_sources, monkeypatch,
):
    import ef_py
    from echelon_forge_sdk.contracts.consumer_authoring import (
        StaticScenarioEnvironmentSettings, StaticScenarioFrameAnchor, StaticScenarioMaritimeSettings,
        StaticScenarioMaterializationSelection, StaticScenarioZoneEvidence,
    )
    from python.scenario.runtime import load_compiled_scenario_for_setup_target
    from python.scenario.compiler.common import DEFAULT_GEODETIC_ANCHOR
    from python.simulation.consumer_authoring import materialize_selected_static_scenario
    from python.simulation.native_identity_projection import project_native_world_ref
    from tests.runtime.bindings.consumer_passive_owner_fixtures import selected_inline_source

    expected_anchor = None
    if contract_version in ("2", "3"):
        expected_anchor = StaticScenarioFrameAnchor(
            *((12.5, 123.0, 6.0) if explicit_anchor else DEFAULT_GEODETIC_ANCHOR),
        )

    expected_ambient = None
    if contract_version == "3":
        expected_ambient = (
            StaticScenarioEnvironmentSettings(
                7.5, 55.0, -1.5, 123.0, 18.0, StaticScenarioMaritimeSettings(0.0, 28.0, 6.0),
            ) if explicit_ambient else StaticScenarioEnvironmentSettings(10.0, 270.0, 4.0, 0.0, 45.0)
        )

    def selected_source_with_environment(source):
        if not explicit_anchor and not explicit_ambient:
            return source
        raw = json.loads(source)
        if explicit_anchor:
            raw["environment"]["geodetic_anchor"] = {
                "latitude_deg": expected_anchor.latitude_deg,
                "longitude_deg": expected_anchor.longitude_deg,
                "height_m": expected_anchor.height_m,
            }
        if explicit_ambient:
            raw["environment"].update(
                wind={"speed_mps": 7.5, "dir_from_deg": 55.0, "shear_mps_per_km": -1.5},
                illumination={"sun_azimuth_deg": 123.0, "sun_elevation_deg": 18.0},
                maritime={"sea_state": 0.0, "wave_heading_deg": 28.0, "wave_period_s": 6.0},
            )
        return _json(raw)

    if profile == "inline":
        source = selected_source_with_environment(selected_inline_source())
        selected = InlineScenarioSelection(_pin(source))
        authoring = InlineScenarioInspectionService(
            selected, source, contract_ref=INLINE_SCENARIO_INSPECTION.contract_ref,
            contract_version=INLINE_SCENARIO_INSPECTION.contract_version,
            max_source_bytes=4096, max_product_bytes=4096,
        )
        expected_compiled = ScenarioCompiler.compile_data(json.loads(source))
    else:
        selected, source, prefabs = neutral_sources
        source = selected_source_with_environment(source)
        selected = replace(selected, source=_pin(source))
        authoring = _reader((selected, source, prefabs))
        expected_compiled = ScenarioCompiler.compile_prebound_sources(
            source, source_selection=selected.source,
            prefabs={item.file_ref: (item.content, prefabs[item.file_ref]) for item in selected.prefabs},
            max_import_occurrences=8,
        ).product
    product_bytes = encode_codepoint_finite_json_bytes(expected_compiled.instantiate())
    # Independent assembly compiles its expected product via the maintained
    # owner in a separate call, not by trusting the materializer output.
    selection = StaticScenarioMaterializationSelection(
        selected, _pin(product_bytes), (123, 456), contract_version, expected_anchor, expected_ambient,
    )
    comparison = ef_py.RuntimeFacade(2)
    load_compiled_scenario_for_setup_target(comparison, expected_compiled, seeds=selection.seeds)
    # Observe, then call the actual Native setup owner with exactly the
    # maintained materializer's request. No fake setup result or callback.
    actual_apply = ef_py.RuntimeFacade.apply_world_setup
    requests = []
    def observe_actual_apply(target, request):
        requests.append(tuple(
            (zone.world_index, zone.name, zone.x, zone.y, zone.width, zone.length, zone.heading, zone.surface_type)
            for zone in request.zones
        ))
        return actual_apply(target, request)
    with monkeypatch.context() as patch:
        patch.setattr(ef_py.RuntimeFacade, "apply_world_setup", observe_actual_apply)
        native, result = materialize_selected_static_scenario(authoring, selection=selection)
    assert requests == [tuple(
        (slot, zone.name, zone.x, zone.y, zone.width, zone.length, zone.heading, zone.surface_type)
        for slot in range(2) for zone in expected_compiled.runtime_metadata.layout_template.zones
    )]
    assert result.selection == selection
    assert result.inspection == authoring.read()
    assert result.inspection.compiled_bytes == product_bytes
    assert native.world_count() == comparison.world_count() == 2
    for slot, row in enumerate(result.worlds):
        actual_ref = native.runtime_world_ref(slot)
        assert native.runtime_world_ref_is_current(actual_ref)
        assert not comparison.runtime_world_ref_is_current(actual_ref)
        assert row.world_identity == project_native_world_ref(actual_ref)[0]
        assert row.episode_seed == native.native_snapshot_facts(slot).episode_seed == selection.seeds[slot]
        assert row.configured_time_step_s == native.world_time_step(slot) == 0.05
        assert row.native_world_payload_sha256 == native.native_snapshot_facts(slot).state_digest
        assert row.native_world_payload_sha256 == comparison.native_snapshot_facts(slot).state_digest
        own = native.read_world_geometry(actual_ref)
        separate = comparison.read_world_geometry(comparison.runtime_world_ref(slot))
        assert own.flat_terrain and separate.flat_terrain and row.native_geometry is not None
        assert row.native_geometry.flat_terrain
        expected_frame = expected_compiled.runtime_metadata.layout_template.geodetic_anchor
        assert own.frame_anchor == separate.frame_anchor == expected_frame
        assert row.native_geometry.frame_anchor == StaticScenarioFrameAnchor(*expected_frame)
        assert row.native_environment == expected_ambient
        if expected_ambient is not None:
            for actual in (own, separate):
                assert actual.wind_speed_mps == expected_ambient.wind_speed_mps
                assert actual.wind_dir_from_deg == expected_ambient.wind_dir_from_deg
                assert actual.wind_shear_mps_per_km == expected_ambient.wind_shear_mps_per_km
                assert actual.sun_azimuth_deg == expected_ambient.sun_azimuth_deg
                assert actual.sun_elevation_deg == expected_ambient.sun_elevation_deg
                assert not actual.thermocline_configured
                assert actual.maritime_configured is (expected_ambient.maritime is not None)
                if expected_ambient.maritime is not None:
                    assert actual.sea_state == expected_ambient.maritime.sea_state
                    assert actual.wave_heading_deg == expected_ambient.maritime.wave_heading_deg
                    assert actual.wave_period_s == expected_ambient.maritime.wave_period_s
        def zone_value(zone):
            return StaticScenarioZoneEvidence(
                zone.name, zone.x, zone.y, zone.width, zone.length, zone.heading, zone.surface_type,
            )
        assert row.native_geometry.zones == tuple(zone_value(zone) for zone in own.zones)
        assert row.native_geometry.zones == tuple(zone_value(zone) for zone in separate.zones)
        assert Counter(row.native_geometry.zones) == Counter(
            zone_value(zone) for zone in expected_compiled.runtime_metadata.layout_template.zones
        )
        with pytest.raises(ValueError, match="exact selected owner"):
            comparison.read_world_geometry(actual_ref)
    # The legacy detached World-payload digest excludes separately serialized
    # scenario settings. Exercise a distinct actual layout without using its
    # digest to certify zone or complete closure.
    changed = expected_compiled.instantiate()
    changed["environment"]["zones"][0]["width"] += 5
    old_comparison_ref = comparison.runtime_world_ref(0)
    old_geometry = result.worlds[0].native_geometry
    load_compiled_scenario_for_setup_target(
        comparison, ScenarioCompiler.compile_data(changed), seeds=selection.seeds,
    )
    assert _pin(encode_codepoint_finite_json_bytes(changed)) != selection.expected_product
    with pytest.raises(ValueError, match="exact current World generation"):
        comparison.read_world_geometry(old_comparison_ref)
    changed_geometry = comparison.read_world_geometry(comparison.runtime_world_ref(0))
    assert Counter(old_geometry.zones) != Counter(zone_value(zone) for zone in changed_geometry.zones)
    # Reconfiguration changed only separately owned geometry, not the legacy
    # payload; this is why the actual provider readback is essential.
    assert comparison.native_snapshot_facts(0).state_digest == result.worlds[0].native_world_payload_sha256
    old_refs = tuple(native.runtime_world_ref(i) for i in range(2))
    native.resize(0)
    assert all(not native.runtime_world_ref_is_current(ref) for ref in old_refs)
    with pytest.raises((ValueError, IndexError, RuntimeError)):
        native.read_world_geometry(old_refs[0])
    # Evidence remains historical and carries no owner/reference authority.
    assert result.worlds[0].world_identity == project_native_world_ref(old_refs[0])[0]
    authoring.close()
    comparison.resize(0)


@pytest.mark.parametrize("corruption", ["width", "drop_duplicate", "extra", "terrain", "anchor"])
def test_static_geometry_parity_refuses_changed_actual_setup(monkeypatch, corruption):
    import ef_py
    from echelon_forge_sdk.contracts.consumer_authoring import (
        StaticScenarioFrameAnchor, StaticScenarioMaterializationSelection,
    )
    from python.simulation.consumer_authoring import materialize_selected_static_scenario
    from tests.runtime.bindings.consumer_passive_owner_fixtures import selected_inline_source

    authored = json.loads(selected_inline_source())
    # Equal geometry occurrences are separate facts; terrain/zone provider
    # priority may reorder distinct surfaces. Compare exact multiplicity.
    original = authored["environment"]["zones"][0]
    authored["environment"]["zones"] = [
        dict(original),
        {**original, "name": "path", "surface": "Concrete", "heading": 17.0},
        dict(original),
    ]
    expected_anchor = None
    if corruption == "anchor":
        expected_anchor = StaticScenarioFrameAnchor(12.5, 123.0, 6.0)
        authored["environment"]["geodetic_anchor"] = {
            "latitude_deg": 12.5, "longitude_deg": 123.0, "height_m": 6.0,
        }
    source = _json(authored)
    selection = InlineScenarioSelection(_pin(source))
    reader = InlineScenarioInspectionService(
        selection, source, contract_ref=INLINE_SCENARIO_INSPECTION.contract_ref,
        contract_version=INLINE_SCENARIO_INSPECTION.contract_version,
        max_source_bytes=4096, max_product_bytes=4096,
    )
    compiled = ScenarioCompiler.compile_data(authored)
    request = StaticScenarioMaterializationSelection(
        selection, _pin(encode_codepoint_finite_json_bytes(compiled.instantiate())), (37,),
        "2" if expected_anchor is not None else "1", expected_anchor,
    )
    owner, evidence = materialize_selected_static_scenario(reader, selection=request)
    assert evidence.worlds[0].native_geometry.flat_terrain
    assert [zone.name for zone in evidence.worlds[0].native_geometry.zones] == [
        "path", original["name"], original["name"],
    ]
    owner.resize(0)
    actual_apply = ef_py.RuntimeFacade.apply_world_setup

    def apply_changed(target, setup):
        zones = setup.zones
        if corruption == "width":
            zones[0].width += 1.0
        elif corruption == "drop_duplicate":
            zones.pop()
        elif corruption == "extra":
            zones.append(zones[-1])
        elif corruption == "terrain":
            assignments = setup.terrain_assignments
            assignments[0].terrain_type = "hill"
            setup.terrain_assignments = assignments
        elif corruption == "anchor":
            assignments = setup.geodetic_anchor_assignments
            assert len(assignments) == 1
            assignments[0].height_m += 1.0
            setup.geodetic_anchor_assignments = assignments
        setup.zones = zones
        # The genuine owner commits the changed geometry successfully. The
        # returned layout still describes the selected compiler input.
        return actual_apply(target, setup)

    monkeypatch.setattr(ef_py.RuntimeFacade, "apply_world_setup", apply_changed)
    mismatch = "local-frame anchor does not match" if corruption == "anchor" else "geometry does not match"
    with pytest.raises(RuntimeError, match=mismatch):
        materialize_selected_static_scenario(reader, selection=request)


@pytest.mark.parametrize("corruption", ["wind", "sun", "maritime_value", "maritime_unconfigured"])
def test_static_ambient_parity_refuses_changed_actual_setup(monkeypatch, corruption):
    import ef_py
    from echelon_forge_sdk.contracts.consumer_authoring import (
        StaticScenarioEnvironmentSettings, StaticScenarioFrameAnchor, StaticScenarioMaritimeSettings,
        StaticScenarioMaterializationSelection,
    )
    from python.scenario.compiler.common import DEFAULT_GEODETIC_ANCHOR
    from python.simulation.consumer_authoring import materialize_selected_static_scenario
    from tests.runtime.bindings.consumer_passive_owner_fixtures import selected_inline_source

    raw = json.loads(selected_inline_source())
    raw["environment"].update(
        wind={"speed_mps": 6.0, "dir_from_deg": 40.0, "shear_mps_per_km": -1.0},
        illumination={"sun_azimuth_deg": 17.0, "sun_elevation_deg": -12.0},
        maritime={"sea_state": 0.0, "wave_heading_deg": 43.0, "wave_period_s": 6.0},
    )
    source = _json(raw)
    selected = InlineScenarioSelection(_pin(source))
    product = _pin(encode_codepoint_finite_json_bytes(ScenarioCompiler.compile_data(raw).instantiate()))
    reader = InlineScenarioInspectionService(
        selected, source, contract_ref=INLINE_SCENARIO_INSPECTION.contract_ref,
        contract_version=INLINE_SCENARIO_INSPECTION.contract_version,
        max_source_bytes=4096, max_product_bytes=4096,
    )
    expected = StaticScenarioEnvironmentSettings(
        6.0, 40.0, -1.0, 17.0, -12.0, StaticScenarioMaritimeSettings(0.0, 43.0, 6.0),
    )
    selection = StaticScenarioMaterializationSelection(
        selected, product, (17,), "3", StaticScenarioFrameAnchor(*DEFAULT_GEODETIC_ANCHOR), expected,
    )
    native, evidence = materialize_selected_static_scenario(reader, selection=selection)
    assert evidence.worlds[0].native_environment == expected
    native.resize(0)

    actual_apply = ef_py.RuntimeFacade.apply_world_setup
    committed = []

    def apply_changed(target, setup):
        if corruption == "wind":
            assignments = setup.wind_assignments
            assignments[0].speed_mps += 1.0
            setup.wind_assignments = assignments
        elif corruption == "sun":
            assignments = setup.sun_assignments
            assignments[0].azimuth_deg += 1.0
            setup.sun_assignments = assignments
        else:
            assignments = setup.maritime_assignments
            if corruption == "maritime_value":
                assignments[0].sea_state = 1.0
            else:
                assignments[0].configured = False
            setup.maritime_assignments = assignments
        result = actual_apply(target, setup)
        # A real successful Native setup, not a fabricated readout or owner.
        committed.append(target.batch_failure_status().healthy)
        return result

    monkeypatch.setattr(ef_py.RuntimeFacade, "apply_world_setup", apply_changed)
    with pytest.raises(RuntimeError, match="World ambient settings do not match"):
        materialize_selected_static_scenario(reader, selection=selection)
    assert committed == [True]


@pytest.mark.parametrize("problem", [
    "wrong_independent_wind", "wrong_maritime_presence", "v1_explicit_wind", "v2_explicit_illumination",
    "unknown_maritime_field", "malformed_wind", "negative_speed", "wrap_direction", "clamp_sun",
    "wrap_maritime_heading", "short_wave_period", "out_of_range_sea", "nonfinite_wind",
])
def test_static_ambient_checks_exact_selection_before_native_setup(problem, monkeypatch):
    import ef_py
    from echelon_forge_sdk.contracts.consumer_authoring import (
        StaticScenarioEnvironmentSettings, StaticScenarioFrameAnchor, StaticScenarioMaritimeSettings,
        StaticScenarioMaterializationSelection,
    )
    from python.scenario.compiler.common import DEFAULT_GEODETIC_ANCHOR
    from python.simulation.consumer_authoring import materialize_selected_static_scenario
    from tests.runtime.bindings.consumer_passive_owner_fixtures import selected_inline_source

    raw = json.loads(selected_inline_source())
    environment = raw["environment"]
    changes = {
        "v1_explicit_wind": {"wind": {}},
        "v2_explicit_illumination": {"illumination": {}},
        "unknown_maritime_field": {"maritime": {"unselected_layer": 1.0}},
        "malformed_wind": {"wind": []},
        "negative_speed": {"wind": {"speed_mps": -1.0}},
        "wrap_direction": {"wind": {"dir_from_deg": 360.0}},
        "clamp_sun": {"illumination": {"sun_elevation_deg": 100.0}},
        "wrap_maritime_heading": {"maritime": {"wave_heading_deg": -1.0}},
        "short_wave_period": {"maritime": {"wave_period_s": 1.0}},
        "out_of_range_sea": {"maritime": {"sea_state": 13.0}},
        "nonfinite_wind": {"wind": {"speed_mps": "nan"}},
    }
    environment.update(changes.get(problem, {}))
    source = _json(raw)
    selected = InlineScenarioSelection(_pin(source))
    product = _pin(encode_codepoint_finite_json_bytes(ScenarioCompiler.compile_data(raw).instantiate()))
    reader = InlineScenarioInspectionService(
        selected, source, contract_ref=INLINE_SCENARIO_INSPECTION.contract_ref,
        contract_version=INLINE_SCENARIO_INSPECTION.contract_version,
        max_source_bytes=4096, max_product_bytes=4096,
    )
    version = "1" if problem == "v1_explicit_wind" else "2" if problem == "v2_explicit_illumination" else "3"
    anchor = StaticScenarioFrameAnchor(*DEFAULT_GEODETIC_ANCHOR) if version != "1" else None
    expected = None
    if version == "3":
        expected = StaticScenarioEnvironmentSettings(10.0, 270.0, 4.0, 0.0, 45.0)
        if problem == "wrong_independent_wind":
            expected = replace(expected, wind_speed_mps=11.0)
        if problem == "wrong_maritime_presence":
            expected = replace(expected, maritime=StaticScenarioMaritimeSettings(0.0, 0.0, 8.0))
    selection = StaticScenarioMaterializationSelection(selected, product, (17,), version, anchor, expected)

    def forbidden(*args, **kwargs):
        pytest.fail("Native owner must not be created before exact ambient admission")

    monkeypatch.setattr(ef_py, "RuntimeFacade", forbidden)
    with pytest.raises(ConsumerRefusal) as error:
        materialize_selected_static_scenario(reader, selection=selection)
    assert error.value.reason is ConsumerRefusalReason.OWNER_REFUSED


@pytest.mark.parametrize("problem", ["wrong_source", "wrong_product", "product_size", "randomized", "unknown_field",
                                     "v1_explicit_anchor", "v2_wrong_anchor",
                                     "legacy_terrain", "unsupported_zone_member", "missing_dt", "closed",
                                     "nan_width", "overflow_x", "negative_width", "zero_length", "infinite_heading"])
def test_static_materialization_checks_selected_product_and_profile_before_native_setup(problem, monkeypatch):
    import ef_py
    from echelon_forge_sdk.contracts.consumer_authoring import (
        StaticScenarioFrameAnchor, StaticScenarioMaterializationSelection,
    )
    from python.simulation.consumer_authoring import materialize_selected_static_scenario
    from tests.runtime.bindings.consumer_passive_owner_fixtures import selected_inline_source

    raw = json.loads(selected_inline_source())
    if problem == "randomized":
        raw["environment"]["randomization"] = {"wind_speed_range": [1.0, 2.0]}
    if problem == "unknown_field":
        raw["unqualified_resource"] = "external"
    if problem == "legacy_terrain":
        raw["environment"]["terrain_type"] = "hill"
    if problem == "unsupported_zone_member":
        raw["environment"]["zones"][0]["unqualified_resource"] = "external"
    if problem == "missing_dt":
        del raw["environment"]["time_step"]
    if problem in ("v1_explicit_anchor", "v2_wrong_anchor"):
        raw["environment"]["geodetic_anchor"] = {
            "latitude_deg": 12.5, "longitude_deg": 123.0, "height_m": 6.0,
        }
    # These values can pass the compiler's existing shape coercion even
    # though the actual compiled normalized world layout is invalid.
    invalid_geometry = {
        "nan_width": ("width", "nan"), "overflow_x": ("x", "1e309"),
        "negative_width": ("width", -1), "zero_length": ("length", 0),
        "infinite_heading": ("heading", "-Infinity"),
    }
    if problem in invalid_geometry:
        field, value = invalid_geometry[problem]
        raw["environment"]["zones"][0][field] = value
    source = _json(raw)
    own = InlineScenarioSelection(_pin(source))
    product = _pin(encode_codepoint_finite_json_bytes(ScenarioCompiler.compile_data(raw).instantiate()))
    selected = own
    if problem == "wrong_product":
        product = _pin(b"unqualified product")
    if problem == "product_size":
        product = replace(product, size_bytes=product.size_bytes + 1)
    if problem == "wrong_source":
        selected = InlineScenarioSelection(_pin(b"other source"))
    reader = InlineScenarioInspectionService(
        own, source, contract_ref=INLINE_SCENARIO_INSPECTION.contract_ref,
        contract_version=INLINE_SCENARIO_INSPECTION.contract_version, max_source_bytes=4096, max_product_bytes=4096,
    )
    selection = StaticScenarioMaterializationSelection(selected, product, (17,))
    if problem == "v2_wrong_anchor":
        selection = replace(selection, contract_version="2", expected_anchor=StaticScenarioFrameAnchor(12.5, 123.0, 7.0))
    if problem == "closed":
        reader.close()
    def forbidden(*args, **kwargs):
        pytest.fail("Native owner must not be created before exact static authoring admission")
    monkeypatch.setattr(ef_py, "RuntimeFacade", forbidden)
    with pytest.raises(ConsumerRefusal) as error:
        materialize_selected_static_scenario(reader, selection=selection)
    expected = ConsumerRefusalReason.LOCAL_ACCESS_CLOSED if problem == "closed" else ConsumerRefusalReason.OWNER_REFUSED
    assert error.value.reason is expected
