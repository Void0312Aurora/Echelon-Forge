"""Real neutral prefab imports with independent exact pins and no file fallback."""

from __future__ import annotations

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


_GREEN = "selected/garden.prefab.json"
_BLANK = "selected/empty.prefab.json"


def _pin(data):
    return PinnedByteSelection(ContentPin("raw-file-sha256.v1", raw_sha256(data)), len(data))


def _json(value):
    return json.dumps(value, indent=2).encode("utf-8")


def _zone(name, x):
    return {"name": name, "surface": "SoftDirt", "x": x, "y": 0.0, "width": 10.0, "length": 10.0}


@pytest.fixture
def neutral_sources():
    source = _json({
        "scenario_name": "Selected public garden",
        "environment": {
            "time_step": 0.05,
            "terrain_type": "flat",
            "zones": [_zone("entry", 0.0)],
        },
        "entities": [],
        "imports": [{"file": _BLANK}, {"file": _GREEN}, {"file": _BLANK}],
    })
    prefabs = {_GREEN: _json({"zones": [_zone("garden", 20.0)]}), _BLANK: b"{}\n"}
    selected = PreboundPrefabScenarioSelection(
        _pin(source), tuple(PrefabSourceSelection(ref, _pin(data)) for ref, data in prefabs.items()),
    )
    return selected, source, prefabs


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
