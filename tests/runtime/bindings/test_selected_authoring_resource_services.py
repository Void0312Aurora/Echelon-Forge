"""Actual prebound inline authoring and immutable Content reads via one Host."""
from __future__ import annotations

import json
from dataclasses import FrozenInstanceError, replace

import pytest

from python.runtime_bootstrap import ensure_repo_imports

ensure_repo_imports()

from echelon_forge_sdk.client.transport import EmbeddedConsumerTransport  # noqa: E402
from echelon_forge_sdk.composition.byte_facts import raw_sha256  # noqa: E402
from echelon_forge_sdk.composition.declarations import ContentPin, DeclarationKey  # noqa: E402
from echelon_forge_sdk.composition.identity import encode_codepoint_finite_json_bytes  # noqa: E402
from echelon_forge_sdk.contracts.consumer_authoring import (  # noqa: E402
    INLINE_SCENARIO_INSPECTION,
    InlineScenarioSelection,
)
from echelon_forge_sdk.contracts.consumer_bytes import PinnedByteSelection  # noqa: E402
from echelon_forge_sdk.contracts.consumer_host import (  # noqa: E402
    ConsumerRefusal,
    ConsumerRefusalReason,
    SelectedReadService,
)
from echelon_forge_sdk.contracts.consumer_resources import (  # noqa: E402
    PRESENTATION_RESOURCE_READ,
    PresentationResourceSelection,
)
from python.content.presentation_resource import (  # noqa: E402
    create_presentation_resource,
    encode_presentation_resource,
)
from python.scenario.compiler import ScenarioCompiler  # noqa: E402
from python.simulation.consumer_authoring import InlineScenarioInspectionService  # noqa: E402
from python.simulation.consumer_host import EmbeddedReadBinding, EmbeddedReadHost  # noqa: E402
from python.simulation.consumer_resources import PresentationResourceConsumerService  # noqa: E402


def _pin(data):
    return PinnedByteSelection(ContentPin("raw-file-sha256.v1", raw_sha256(data)), len(data))


@pytest.fixture
def source():
    return json.dumps({
        "scenario_name": "Neutral empty landscape",
        "environment": {
            "time_step": 0.05,
            "terrain_type": "flat",
            "zones": [
                {"name": "park", "surface": "SoftDirt", "x": 0.0, "y": 0.0, "width": 10.0, "length": 10.0},
            ],
        },
        "entities": [],
    }, indent=2).encode("utf-8")


@pytest.fixture
def resource():
    # Independently selected exact identity/compatibility and body facts, not
    # assertions extracted from an untrusted descriptor at read time.
    key = DeclarationKey("neutral.assets", "swatch", "1")
    owner, media, version = "neutral.art", "image/x-portable-pixmap", "P3"
    body = b"P3\n1 1\n255\n0 128 0\n"
    descriptor = encode_presentation_resource(create_presentation_resource(
        body, key=key, owner_ref=owner, media_type=media, format_version=version,
        source_ref="owner-selected-swatch", license="CC0-1.0",
    ))
    selected = PresentationResourceSelection(key, owner, media, version, _pin(descriptor), _pin(body))
    return selected, descriptor, body


def _resource_reader(resource, **overrides):
    selected, descriptor, body = resource
    kwargs = {
        "contract_ref": PRESENTATION_RESOURCE_READ.contract_ref,
        "contract_version": PRESENTATION_RESOURCE_READ.contract_version,
        "max_descriptor_bytes": 4096,
        "max_content_bytes": 1024,
    }
    kwargs.update(overrides)
    return PresentationResourceConsumerService(selected, descriptor, body, **kwargs)


def _authoring_reader(source, *, selection=None, **overrides):
    kwargs = {
        "contract_ref": INLINE_SCENARIO_INSPECTION.contract_ref,
        "contract_version": INLINE_SCENARIO_INSPECTION.contract_version,
        "max_source_bytes": 4096,
        "max_product_bytes": 4096,
    }
    kwargs.update(overrides)
    return InlineScenarioInspectionService(
        selection if selection is not None else InlineScenarioSelection(_pin(source)),
        source, **kwargs,
    )


def _route(session, selection):
    result = session.service(
        selection.family, contract_ref=selection.contract_ref, contract_version=selection.contract_version,
    )
    assert isinstance(result, SelectedReadService)
    return result


def _refuses(reason, operation, detail=None):
    with pytest.raises(ConsumerRefusal) as exc:
        operation()
    assert exc.value.reason is reason
    if detail is not None:
        assert detail in str(exc.value)


def test_actual_owner_products_through_same_host_and_transport(source, resource):
    _, descriptor, body = resource
    built_authoring, built_resources = [], []

    def open_authoring():
        adapter = _authoring_reader(source)
        built_authoring.append(adapter)
        return adapter

    def open_resource():
        adapter = _resource_reader(resource)
        built_resources.append(adapter)
        return adapter

    host = EmbeddedReadHost(bindings=(
        EmbeddedReadBinding(INLINE_SCENARIO_INSPECTION, open_authoring),
        EmbeddedReadBinding(PRESENTATION_RESOURCE_READ, open_resource),
    ))
    transport = EmbeddedConsumerTransport()
    connection = transport.connect(host)
    independent = transport.connect(host)
    for selected in (INLINE_SCENARIO_INSPECTION, PRESENTATION_RESOURCE_READ):
        wrong_version = replace(selected, contract_version="latest")
        _refuses(ConsumerRefusalReason.UNSUPPORTED_CONTRACT, lambda: connection.host.attach(wrong_version))
    assert not built_authoring and not built_resources

    authoring_session = connection.host.attach(INLINE_SCENARIO_INSPECTION)
    resource_session = connection.host.attach(PRESENTATION_RESOURCE_READ)
    authoring_reader = _route(authoring_session, INLINE_SCENARIO_INSPECTION)
    resource_reader = _route(resource_session, PRESENTATION_RESOURCE_READ)
    authoring = authoring_reader.read()
    presentation = resource_reader.read()

    # Compare the exact product/digest and counts to the existing compiler,
    # not a handwritten expected product or a mocked compiler.
    compiled = ScenarioCompiler.compile_data(json.loads(source))
    assert compiled.source_path == "<inline>" and compiled.dependencies == ()
    assert compiled.is_fresh()
    assert authoring.selection == InlineScenarioSelection(_pin(source))
    assert authoring.compiled_semantic_sha256 == compiled.semantic_digest == raw_sha256(authoring.compiled_bytes)
    assert authoring.compiled_bytes == encode_codepoint_finite_json_bytes(compiled.instantiate())
    assert json.loads(authoring.compiled_bytes) == compiled.instantiate()
    assert authoring.scenario_name == compiled.scenario_name == "Neutral empty landscape"
    assert (authoring.zone_count, authoring.entity_count) == (compiled.zone_count, compiled.entity_count) == (1, 0)
    assert authoring.warnings == tuple(compiled.warnings)
    assert authoring.selection.source.pin.digest != authoring.compiled_semantic_sha256

    assert presentation.selection == resource[0]
    assert presentation.descriptor_bytes is descriptor
    assert presentation.data is body
    assert presentation.selection.descriptor.matches(presentation.descriptor_bytes)
    assert presentation.selection.content.matches(presentation.data)
    assert presentation.declared_source_ref == "owner-selected-swatch"
    assert presentation.declared_license == "CC0-1.0"
    # Owner/consumer values are detached immutable bytes, no live objects.
    with pytest.raises(FrozenInstanceError):
        presentation.data = b"not selected"
    with pytest.raises(FrozenInstanceError):
        authoring.compiled_bytes = b"not selected"
    detached = json.loads(authoring.compiled_bytes)
    detached["scenario_name"] = "local consumer copy"
    assert authoring_reader.read() == authoring
    assert resource_reader.read() == presentation

    # A different family or contract must not be reached through this route.
    _refuses(
        ConsumerRefusalReason.UNSUPPORTED_CONTRACT,
        lambda: _route(authoring_session, PRESENTATION_RESOURCE_READ),
    )
    _refuses(
        ConsumerRefusalReason.UNSUPPORTED_CONTRACT,
        lambda: _route(resource_session, INLINE_SCENARIO_INSPECTION),
    )
    independent_session = independent.host.attach(PRESENTATION_RESOURCE_READ)
    independent_reader = _route(independent_session, PRESENTATION_RESOURCE_READ)
    authoring_reader.close()
    assert authoring_session.closed and built_authoring[0].closed
    assert not resource_session.closed and not built_resources[0].closed
    _refuses(ConsumerRefusalReason.LOCAL_ACCESS_CLOSED, authoring_reader.read)
    assert resource_reader.read() == presentation
    assert independent_reader.read() == presentation
    connection.close()
    assert resource_session.closed and built_resources[0].closed
    assert not independent_session.closed and independent_reader.read() == presentation
    host.close()
    assert independent_session.closed and built_resources[1].closed
    _refuses(ConsumerRefusalReason.LOCAL_ACCESS_CLOSED, independent_reader.read)
    assert presentation.data is body and json.loads(authoring.compiled_bytes) == compiled.instantiate()
    independent.close()


@pytest.mark.parametrize("change", [
    "key", "owner", "media_type", "format_version", "content_pin", "content_size",
    "descriptor_pin", "descriptor_size", "descriptor_substitution", "body_substitution", "malformed_descriptor",
    "repinned_descriptor_alternative_body",
    "descriptor_budget", "body_budget",
])
def test_resource_only_returns_independently_selected_owner_verified_bytes(resource, change):
    selected, descriptor, body = resource
    kwargs = {}
    if change == "key":
        selected = replace(selected, key=replace(selected.key, exact_version="2"))
    elif change == "owner":
        selected = replace(selected, owner_ref="other.owner")
    elif change == "media_type":
        selected = replace(selected, media_type="image/png")
    elif change == "format_version":
        selected = replace(selected, format_version="P6")
    elif change == "content_pin":
        selected = replace(selected, content=replace(selected.content, pin=_pin(b"wrong").pin))
    elif change == "content_size":
        selected = replace(selected, content=replace(selected.content, size_bytes=len(body) + 1))
    elif change == "descriptor_pin":
        selected = replace(selected, descriptor=replace(selected.descriptor, pin=_pin(b"wrong").pin))
    elif change == "descriptor_size":
        selected = replace(selected, descriptor=replace(selected.descriptor, size_bytes=len(descriptor) + 1))
    elif change == "descriptor_substitution":
        # The owner can issue alternative metadata, but this exact independent
        # descriptor expectation does not admit that alternative.
        descriptor = encode_presentation_resource(create_presentation_resource(
            body, key=selected.key, owner_ref=selected.owner_ref, media_type=selected.media_type,
            format_version=selected.format_version, source_ref="different-source", license="CC0-1.0",
        ))
    elif change == "repinned_descriptor_alternative_body":
        # A new exact descriptor for another valid owner-issued body still
        # cannot silently replace the independently selected body expectation.
        body = body.replace(b"128", b"127")
        descriptor = encode_presentation_resource(create_presentation_resource(
            body, key=selected.key, owner_ref=selected.owner_ref, media_type=selected.media_type,
            format_version=selected.format_version, source_ref="new-source", license="CC0-1.0",
        ))
        selected = replace(selected, descriptor=_pin(descriptor))
    elif change == "body_substitution":
        body = body.replace(b"128", b"127")  # Same byte size, changed content pin.
    elif change == "malformed_descriptor":
        descriptor = b"not a descriptor"
        selected = replace(selected, descriptor=_pin(descriptor))
    elif change == "descriptor_budget":
        kwargs["max_descriptor_bytes"] = len(descriptor) - 1
    elif change == "body_budget":
        kwargs["max_content_bytes"] = len(body) - 1
    adapter = _resource_reader((selected, descriptor, body), **kwargs)
    _refuses(ConsumerRefusalReason.OWNER_REFUSED, adapter.read)
    host = EmbeddedReadHost(PRESENTATION_RESOURCE_READ, lambda: adapter)
    _refuses(ConsumerRefusalReason.OWNER_REFUSED, lambda: host.attach(PRESENTATION_RESOURCE_READ))
    assert adapter.closed and not host.closed
    _refuses(ConsumerRefusalReason.LOCAL_ACCESS_CLOSED, adapter.read)
    host.close()


@pytest.mark.parametrize("invalid_source", [
    b"\xff",
    b'{"environment":{},"environment":{}}',
    b'{"environment":{"time_step":NaN}}',
    b'{"environment":{"time_step":1e999}}',
    b'{"scenario_name":"\\ud800"}',
    b"[]",
    b'{"environment":[]}',
])
def test_authoring_invalid_input_refuses_even_if_its_raw_pin_matches(invalid_source):
    adapter = _authoring_reader(invalid_source)
    _refuses(ConsumerRefusalReason.OWNER_REFUSED, adapter.read)
    host = EmbeddedReadHost(INLINE_SCENARIO_INSPECTION, lambda: adapter)
    _refuses(ConsumerRefusalReason.OWNER_REFUSED, lambda: host.attach(INLINE_SCENARIO_INSPECTION))
    assert adapter.closed and not host.closed
    host.close()


@pytest.mark.parametrize("external", [{"imports": []}, {"groups": []}])
def test_external_dependency_resolution_is_not_attempted(source, external, monkeypatch):
    def should_not_compile(*args, **kwargs):
        pytest.fail("external dependency input reached ScenarioCompiler")

    monkeypatch.setattr(ScenarioCompiler, "compile_data", should_not_compile)
    raw = json.loads(source)
    candidate = json.dumps(raw | external).encode("utf-8")
    adapter = _authoring_reader(candidate)
    _refuses(ConsumerRefusalReason.OWNER_REFUSED, adapter.read, "external scenario inputs")


@pytest.mark.parametrize("change", ["pin", "size", "source_bytes", "source_budget", "product_budget"])
def test_authoring_exact_source_and_byte_limits(source, change):
    selection = InlineScenarioSelection(_pin(source))
    kwargs = {}
    if change == "pin":
        selection = replace(selection, source=replace(selection.source, pin=_pin(b"wrong").pin))
    elif change == "size":
        selection = replace(selection, source=replace(selection.source, size_bytes=len(source) + 1))
    elif change == "source_bytes":
        source = source.replace(b"park", b"yard")
    elif change == "source_budget":
        kwargs["max_source_bytes"] = len(source) - 1
    elif change == "product_budget":
        kwargs["max_product_bytes"] = 1
    adapter = _authoring_reader(source, selection=selection, **kwargs)
    _refuses(ConsumerRefusalReason.OWNER_REFUSED, adapter.read)


def test_inline_semantic_equivalence_never_substitutes_exact_source(source):
    # Two independently selected source byte representations may compile to
    # the same semantic bytes. The compiler's product pin must never replace
    # the original raw source pin.
    compact_source = encode_codepoint_finite_json_bytes(json.loads(source))
    assert compact_source != source
    original = _authoring_reader(source).read()
    compact = _authoring_reader(compact_source).read()
    assert compact.compiled_bytes == original.compiled_bytes
    assert compact.compiled_semantic_sha256 == original.compiled_semantic_sha256
    assert compact.selection.source != original.selection.source
    _refuses(
        ConsumerRefusalReason.OWNER_REFUSED,
        _authoring_reader(compact_source, selection=original.selection).read,
    )


def test_failed_resource_attach_does_not_fall_back_or_close_actual_authoring(source, resource):
    built_failed = []

    def open_failed():
        selection, descriptor, body = resource
        adapter = _resource_reader((selection, descriptor, body + b" "))
        built_failed.append(adapter)
        return adapter

    host = EmbeddedReadHost(bindings=(
        EmbeddedReadBinding(INLINE_SCENARIO_INSPECTION, lambda: _authoring_reader(source)),
        EmbeddedReadBinding(PRESENTATION_RESOURCE_READ, open_failed),
    ))
    session = host.attach(INLINE_SCENARIO_INSPECTION)
    reader = _route(session, INLINE_SCENARIO_INSPECTION)
    expected = reader.read()
    _refuses(ConsumerRefusalReason.OWNER_REFUSED, lambda: host.attach(PRESENTATION_RESOURCE_READ))
    assert built_failed[0].closed and not session.closed and not host.closed
    assert reader.read() == expected
    host.close()


def test_exact_reader_assembly_contract_and_immutable_input_types(source, resource):
    for factory, fixture in ((_authoring_reader, source), (_resource_reader, resource)):
        _refuses(ConsumerRefusalReason.UNSUPPORTED_CONTRACT, lambda: factory(fixture, contract_version="latest"))
    with pytest.raises(TypeError):
        _authoring_reader(bytearray(source), selection=InlineScenarioSelection(_pin(source)))
    selected, descriptor, body = resource
    with pytest.raises(TypeError):
        _resource_reader((selected, descriptor, bytearray(body)))
    with pytest.raises(ValueError):
        _authoring_reader(source, max_source_bytes=True)
    with pytest.raises(ValueError):
        _resource_reader(resource, max_content_bytes=0)
