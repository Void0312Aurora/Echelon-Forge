"""Qualify actual neutral Embedded owners from independently installed wheels.

Use -I -B outside the checkout. Only the test fixture assembly and maintained
wheel verifier are loaded explicitly by path. They never add the checkout
to sys.path; both SDK and EF owners must resolve to the exact installed
artifact members. The selected plan is read from the exact verified EF sdist.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tarfile
import venv
from tempfile import TemporaryDirectory

_PLAN = "tests/fixtures/mechanisms/mechanism_reference_execution_plan.v1.json"
_ROOT = Path(__file__).resolve().parents[3]


def _load_test_helper(module_name: str, path: Path):
    spec = importlib.util.spec_from_file_location(module_name, path)
    if spec is None or spec.loader is None:
        raise ValueError("explicit test helper is unavailable")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _plan_bytes(source_archive: Path, expected_sha256: str) -> bytes:
    with source_archive.open("rb") as stream:
        digest = hashlib.sha256()
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
        if digest.hexdigest() != expected_sha256:
            raise ValueError("selected EF source archive does not match receipt")
        stream.seek(0)
        with tarfile.open(fileobj=stream, mode="r:*") as archive:
            name = "cmo-0.2.0/" + _PLAN
            selected = [member for member in archive if member.name == name]
            if len(selected) != 1 or not selected[0].isfile() or not 0 < selected[0].size <= 2 * 1024 * 1024:
                raise ValueError("selected neutral plan not uniquely available in source archive")
            body = archive.extractfile(selected[0])
            if body is None:
                raise ValueError("selected neutral plan has no bytes")
            return body.read()


def exercise_owner_adoption(fixtures, plan_path: Path) -> dict:
    """Same actual owner exercise for checkout and exact installed products."""
    import ef_py
    from echelon_forge_sdk.client.transport import EmbeddedConsumerTransport
    from echelon_forge_sdk.contracts.consumer_capabilities import ConsumerCapabilityFamily
    from echelon_forge_sdk.contracts.consumer_host import (
        ConsumerRefusal, ConsumerRefusalReason, ConsumerServiceSelection,
    )
    from python.simulation.consumer_host import EmbeddedReadBinding, EmbeddedReadHost
    from python.simulation.consumer_record import NeutralTextRecordConsumerService
    from python.simulation.consumer_room import RoomTemperatureConsumerService
    from python.simulation.neutral_record_transfer import record_world_text
    from python.simulation.room_temperature_observation import RoomTemperatureObservationOwner

    room_selection = ConsumerServiceSelection(
        ConsumerCapabilityFamily.WORLD_ENTITY_ACCESS, "runtime.ordinary_room_temperature", "1.0",
    )
    record_selection = ConsumerServiceSelection(
        ConsumerCapabilityFamily.INFORMATION_VIEWS, "echelon_forge.neutral_text_record", "1",
    )
    runtime, _, (room_ref,) = fixtures._worlds(plan_path=plan_path)
    identity = runtime.runtime_entity_ref(runtime.read_room_temperature(room_ref))
    room = RoomTemperatureObservationOwner(runtime, identity)
    record_runtime = ef_py.RuntimeFacade(1)
    world = fixtures._selection(record_runtime)
    endpoint, record_owner = fixtures._source(world, "independent consumer neutral record Ω")

    def room_service():
        return RoomTemperatureConsumerService(
            room, contract_ref=room_selection.contract_ref, contract_version=room_selection.contract_version,
        )

    def record_service():
        return NeutralTextRecordConsumerService(
            world, endpoint, contract_ref=record_selection.contract_ref, contract_version=record_selection.contract_version,
        )

    def read(session, selection):
        return session.service(selection.family, contract_ref=selection.contract_ref,
                               contract_version=selection.contract_version)

    def refuse(expected, call):
        try:
            call()
        except ConsumerRefusal as exc:
            assert exc.reason is expected, exc
        else:
            raise AssertionError("unsupported or stale selected read was accepted")

    # Both actual service factories participate in the same selected owner fence.
    from python.simulation.consumer_room import create_room_temperature_read_host
    from python.simulation.consumer_time import create_room_time_facts_host
    room_host, time_host = create_room_temperature_read_host(room), create_room_time_facts_host(room)
    try:
        time_selection, = time_host.available_selections()
        room_session = room_host.attach(room_selection)
        time_session = time_host.attach(time_selection)
        selected_room, selected_time = read(room_session, room_selection), read(time_session, time_selection)
        with room.embedded_read_fence.enter():
            for operation in (selected_room.read, selected_time.read, room_host.close, time_host.close,
                              lambda: time_host.attach(time_selection)):
                refuse(ConsumerRefusalReason.LOCAL_ACCESS_BUSY, operation)
            assert not room_session.closed and not time_session.closed
        assert selected_room.read().source_facts["entity"] == identity
        assert selected_time.read() is not None
    finally:
        room_host.close()
        time_host.close()

    # The opt-in limit belongs to the exact owner, not a Host's independent capacity.
    limited_room = RoomTemperatureObservationOwner(runtime, identity, embedded_read_session_limit=1)
    limited_room_host = create_room_temperature_read_host(limited_room)
    limited_time_host = create_room_time_facts_host(limited_room)
    try:
        limited_time_selection, = limited_time_host.available_selections()
        limited_session = limited_room_host.attach(room_selection)
        refuse(ConsumerRefusalReason.LOCAL_SESSION_CAPACITY_REACHED,
               lambda: limited_time_host.attach(limited_time_selection))
        assert read(limited_session, room_selection).read().source_facts["entity"] == identity
        limited_session.close()
        assert read(limited_time_host.attach(limited_time_selection), limited_time_selection).read() is not None
    finally:
        limited_room_host.close()
        limited_time_host.close()

    host = EmbeddedReadHost(bindings=(
        EmbeddedReadBinding(room_selection, room_service),
        EmbeddedReadBinding(record_selection, record_service),
    ))
    transport = EmbeddedConsumerTransport()
    first, second = transport.connect(host), transport.connect(host)
    try:
        refuse(ConsumerRefusalReason.UNSUPPORTED_CONTRACT,
               lambda: first.host.attach(ConsumerServiceSelection(
                   room_selection.family, room_selection.contract_ref, "unsupported",
               )))
        room_session = first.host.attach(room_selection)
        room_reader = read(room_session, room_selection)
        record_session = second.host.attach(record_selection)
        record_reader = read(record_session, record_selection)
        before = room_reader.read()
        history = record_reader.read()
        assert before.source_facts["entity"] == identity
        assert before.source_facts["publication_index"] == 0
        assert history.text == "independent consumer neutral record Ω"
        assert history.world_ref == world.world_ref

        # Advance solely through trusted assembly, not through a SDK read.
        runtime.step_batch()
        after = room_reader.read()
        assert before.source_facts["publication_index"] == 0
        assert after.source_facts["publication_index"] == 1
        assert after.source_facts["entity"] == identity
        assert after.values["temperature_kelvin"] == runtime.read_room_temperature(room_ref).source_temperature_kelvin
        first.close()
        assert room_session.closed and room_reader.closed and not record_session.closed
        refuse(ConsumerRefusalReason.LOCAL_ACCESS_CLOSED, room_reader.read)
        assert runtime.runtime_entity_ref_is_current(identity)
        assert record_reader.read() == history

        changed = record_world_text(endpoint, world, "new actual owner record")
        assert record_owner.is_current(changed)
        assert history.text == "independent consumer neutral record Ω"
        refuse(ConsumerRefusalReason.OWNER_REFUSED, record_reader.read)
        refuse(ConsumerRefusalReason.OWNER_REFUSED, lambda: second.host.attach(record_selection))

        another = read(second.host.attach(room_selection), room_selection)
        assert another.read() == after
        host.close()
        assert another.closed and record_session.closed
        refuse(ConsumerRefusalReason.LOCAL_ACCESS_CLOSED, another.read)
        assert runtime.runtime_entity_ref_is_current(identity)
        assert record_owner.is_current(changed)
        return {
            "actual_selected_room_read": "passed",
            "actual_cross_host_owner_entry_fence": "passed",
            "actual_cross_host_owner_attachment_capacity": "passed",
            "actual_selected_record_read": "passed",
            "owner_publication_and_stale_refusal": "passed",
            "independent_connection_and_host_cleanup": "passed",
            "scope": "trusted caller-serialized selected local read services",
            "general_host_or_write_authority_qualified": False,
        }
    finally:
        first.close()
        second.close()
        host.close()


def exercise_extended_owner_adoption(fixtures, directory: Path) -> dict:
    """Independent actual portable routes, with no provider passed to the client."""
    from echelon_forge_sdk.client.transport import EmbeddedConsumerTransport
    from echelon_forge_sdk.contracts.consumer_authoring import INLINE_SCENARIO_INSPECTION, InlineScenarioSelection
    from echelon_forge_sdk.contracts.consumer_evidence import INPUT_LOCK_EVIDENCE_SERVICE, TRACE_MANIFEST_EVIDENCE_SERVICE
    from echelon_forge_sdk.contracts.consumer_operations import LocalReadAttemptState, SelectedReadOperationAccess
    from echelon_forge_sdk.contracts.consumer_resources import PRESENTATION_RESOURCE_READ
    from python.experiment.consumer_evidence import InputLockEvidenceConsumerService, RecordedTraceEvidenceConsumerService
    from python.simulation.consumer_authoring import InlineScenarioInspectionService
    from python.simulation.consumer_host import EmbeddedReadBinding, EmbeddedReadHost
    from python.simulation.consumer_resources import PresentationResourceConsumerService

    source = fixtures.selected_inline_source()
    pin = InlineScenarioSelection(fixtures._pin(source))
    resource, descriptor, data = fixtures.selected_presentation_resource()
    lock, lock_selection, projection, native = fixtures._lock_pair(directory / "input")
    _, manifest, _, trace_selection, trace_path = fixtures._trace(directory)
    selections = (INLINE_SCENARIO_INSPECTION, PRESENTATION_RESOURCE_READ,
                  INPUT_LOCK_EVIDENCE_SERVICE, TRACE_MANIFEST_EVIDENCE_SERVICE)

    def open_authoring():
        return InlineScenarioInspectionService(pin, source, contract_ref=selections[0].contract_ref,
                                               contract_version=selections[0].contract_version,
                                               max_source_bytes=4096, max_product_bytes=4096)

    def open_resource():
        return PresentationResourceConsumerService(resource, descriptor, data,
                                                   contract_ref=selections[1].contract_ref,
                                                   contract_version=selections[1].contract_version,
                                                   max_descriptor_bytes=4096, max_content_bytes=1024)

    host = EmbeddedReadHost(bindings=(
        EmbeddedReadBinding(selections[0], open_authoring, retained_read_limit=2),
        EmbeddedReadBinding(selections[1], open_resource),
        EmbeddedReadBinding(selections[2], lambda: InputLockEvidenceConsumerService(
            lock_selection, projection_path=projection, native_input_lock_path=native, contract=selections[2])),
        EmbeddedReadBinding(selections[3], lambda: RecordedTraceEvidenceConsumerService(
            trace_selection, manifest_path=trace_path, contract=selections[3])),
    ))
    connection = EmbeddedConsumerTransport().connect(host)
    try:
        assert connection.available_selections() == selections
        readers = []
        for selection in selections:
            session = connection.host.attach(selection)
            readers.append(session.service(selection.family, contract_ref=selection.contract_ref,
                                           contract_version=selection.contract_version))
        authoring, presentation, input_lock, trace = readers
        assert isinstance(authoring, SelectedReadOperationAccess)
        request = authoring.prepare_read("one", correlation="outside-source")
        outcome = authoring.execute_read(request.reference)
        assert outcome.state is LocalReadAttemptState.READ_RETURNED
        assert authoring.read_status(request.reference) == authoring.execute_read(request.reference) == outcome
        assert outcome.reading.selection == pin and outcome.reading.zone_count == 1
        assert outcome.reading.entity_count == 0 and outcome.reading.scenario_name == "Neutral empty landscape"
        cancelled = authoring.prepare_read("two", correlation="cancel before invocation")
        assert authoring.cancel_read(cancelled.reference).state is LocalReadAttemptState.CANCELLED_BEFORE_READ
        assert authoring.execute_read(cancelled.reference).state is LocalReadAttemptState.CANCELLED_BEFORE_READ
        resource_read = presentation.read()
        assert resource_read.selection == resource and resource_read.descriptor_bytes == descriptor
        assert resource_read.data == data
        (directory / "selected-presentation-descriptor.json").write_bytes(resource_read.descriptor_bytes)
        (directory / "selected-presentation-body.bin").write_bytes(resource_read.data)
        lock_read = input_lock.read()
        assert lock_read.selection == lock_selection and lock_read.declared_status == lock.status
        assert lock_read.projection_bytes == projection.read_bytes() and lock_read.native_input_lock_bytes == native.read_bytes()
        trace_read = trace.read()
        assert trace_read.selection == trace_selection and trace_read.evidence_label == manifest.session.evidence_label == "toy"
        assert trace_read.transition_count == 2 and trace_read.manifest_bytes == trace_path.read_bytes()
        connection.close()
        assert all(reader.closed for reader in readers) and not host.closed
    finally:
        connection.close()
        host.close()
    # Time is deterministic; the read/preflight remains the actual resource owner.
    from unittest.mock import patch
    from echelon_forge_sdk.contracts.consumer_host import ConsumerRefusal, ConsumerRefusalReason
    clock = [100.0]
    observed = []
    lifecycle_host = None

    def open_reentrant_resource():
        owner = open_resource()
        original_read = owner.read

        def actual_read():
            try:
                lifecycle_host.attach(INLINE_SCENARIO_INSPECTION)
            except ConsumerRefusal as error:
                assert error.reason is ConsumerRefusalReason.LOCAL_ACCESS_BUSY
                observed.append("busy")
            else:
                raise AssertionError("overlapping Host route reached owner acquisition")
            return original_read()

        owner.read = actual_read
        return owner

    with patch("python.simulation.consumer_host.monotonic", lambda: clock[0]):
        lifecycle_host = EmbeddedReadHost(bindings=(
            EmbeddedReadBinding(PRESENTATION_RESOURCE_READ, open_reentrant_resource, session_lifetime_seconds=5.0),
            EmbeddedReadBinding(INLINE_SCENARIO_INSPECTION, open_authoring),
        ))
        try:
            session = lifecycle_host.attach(PRESENTATION_RESOURCE_READ)
            reader = session.service(PRESENTATION_RESOURCE_READ.family, contract_ref=PRESENTATION_RESOURCE_READ.contract_ref,
                                     contract_version=PRESENTATION_RESOURCE_READ.contract_version)
            assert reader.read().data == data and observed
            clock[0] = 105.0
            try:
                reader.read()
            except ConsumerRefusal as error:
                assert error.reason is ConsumerRefusalReason.LOCAL_SESSION_EXPIRED
            else:
                raise AssertionError("expired local attachment returned data")
            assert session.closed
            fresh = lifecycle_host.attach(PRESENTATION_RESOURCE_READ)
            assert fresh.service(PRESENTATION_RESOURCE_READ.family, contract_ref=PRESENTATION_RESOURCE_READ.contract_ref,
                                 contract_version=PRESENTATION_RESOURCE_READ.contract_version).read().data == data
        finally:
            lifecycle_host.close()

    from echelon_forge_sdk.contracts.consumer_evidence import (
        INPUT_LOCK_EVIDENCE_V2_SERVICE, TRACE_MANIFEST_EVIDENCE_V2_SERVICE,
        InputLockEvidenceSelectionV2, RecordedTraceSelectionV2,
    )
    from python.experiment.consumer_evidence import (
        InputLockEvidenceConsumerServiceV2, RecordedTraceEvidenceConsumerServiceV2,
    )
    bounded = InputLockEvidenceSelectionV2(
        lock_selection.source_ref, fixtures._pin(projection.read_bytes()), fixtures._pin(native.read_bytes()),
    )
    bounded_trace = RecordedTraceSelectionV2(
        trace_selection.source_ref, fixtures._pin(trace_path.read_bytes()),
        trace_selection.manifest_digest, trace_selection.branch_digest,
    )
    lock_owner = InputLockEvidenceConsumerServiceV2(
        bounded, projection_path=projection, native_input_lock_path=native,
        max_projection_bytes=bounded.projection.size_bytes,
        max_native_bytes=bounded.native_input_lock.size_bytes, contract=INPUT_LOCK_EVIDENCE_V2_SERVICE,
    )
    trace_owner = RecordedTraceEvidenceConsumerServiceV2(
        bounded_trace, manifest_path=trace_path, max_manifest_bytes=bounded_trace.manifest.size_bytes,
        contract=TRACE_MANIFEST_EVIDENCE_V2_SERVICE,
    )
    try:
        lock_evidence, trace_evidence = lock_owner.read(), trace_owner.read()
        assert lock_evidence.declared_status == lock.status
        assert trace_evidence.evidence.transition_count == 2
        (directory / "selected-input-lock-projection.json").write_bytes(lock_evidence.artifacts.projection)
        (directory / "selected-input-lock-native.json").write_bytes(lock_evidence.artifacts.native_input_lock)
        (directory / "selected-trace-manifest.json").write_bytes(trace_evidence.artifacts.manifest)
    finally:
        lock_owner.close()
        trace_owner.close()

    def facts(selection):
        return [selection.pin.digest, selection.size_bytes]
    return {
        "actual_bounded_experiment_evidence": "passed",
        "actual_local_host_lifecycle_fence": "passed",
        "bounded_experiment_evidence_selection": {
            "lock_source": bounded.source_ref, "projection": facts(bounded.projection),
            "native": facts(bounded.native_input_lock), "trace_source": bounded_trace.source_ref,
            "manifest": facts(bounded_trace.manifest), "manifest_digest": bounded_trace.manifest_digest,
            "branch_digest": bounded_trace.branch_digest,
        },
        "exact_prebound_selection_inventory": "passed", "retained_local_read_attempts": "passed",
        "actual_inline_scenario_inspection": "passed", "actual_selected_presentation_resource": "passed",
        "actual_input_lock_artifact_read": "passed", "actual_recorded_trace_manifest_read": "passed",
        "recorded_trace_evidence_label": "toy", "actual_execution_or_materialization_qualified": False,
        "presentation_selection": {
            "key": [resource.key.namespace, resource.key.local_id, resource.key.exact_version],
            "owner": resource.owner_ref, "media": resource.media_type, "version": resource.format_version,
            "descriptor": [resource.descriptor.pin.digest, resource.descriptor.size_bytes],
            "content": [resource.content.pin.digest, resource.content.size_bytes],
        },
    }


def exercise_round6_owner_adoption(fixtures, directory: Path) -> dict:
    """New exact source closure, recorded history and durable local recovery."""
    from dataclasses import replace
    from uuid import uuid4
    from echelon_forge_sdk.client.transport import EmbeddedConsumerTransport
    from echelon_forge_sdk.contracts.consumer_authoring import PREBOUND_PREFAB_SCENARIO_INSPECTION
    from echelon_forge_sdk.contracts.consumer_environment import STATIC_ENVIRONMENT_PROJECTION
    from echelon_forge_sdk.contracts.consumer_history import (
        TRACE_HISTORY_SERVICE, RecordedHistoryKind, compare_recorded_snapshot_references,
    )
    from echelon_forge_sdk.contracts.consumer_operations import LocalReadAttemptState, SelectedReadOperationAccess
    from python.experiment.consumer_history import RecordedTraceHistoryConsumerService
    from python.scenario.environment_substrate.consumer_environment import StaticEnvironmentProjectionConsumerService
    from python.simulation.consumer_authoring import PreboundPrefabScenarioInspectionService
    from python.simulation.consumer_host import EmbeddedReadBinding, EmbeddedReadHost
    from python.simulation.consumer_read_journal import LocalReadAttemptJournal

    directory.mkdir(exist_ok=True)
    source_pin, source, prefabs = fixtures.selected_prefab_sources()
    _, manifest, child, trace_pin, trace_path = fixtures._trace(directory)
    prefab_offer, trace_offer = PREBOUND_PREFAB_SCENARIO_INSPECTION, TRACE_HISTORY_SERVICE
    env_offer = STATIC_ENVIRONMENT_PROJECTION
    _, _, env_pin, env_source, env_product = fixtures.selected_environment_projection()
    journal_id, journal_path = uuid4(), directory / "owner-attempts.db"
    journal = LocalReadAttemptJournal.create(journal_path, journal_id=journal_id, selection=prefab_offer, capacity=3)

    def open_prefab():
        return PreboundPrefabScenarioInspectionService(
            source_pin, source, prefabs, contract_ref=prefab_offer.contract_ref,
            contract_version=prefab_offer.contract_version, max_input_bytes=4096,
            max_product_bytes=4096, max_import_occurrences=8,
        )

    host = EmbeddedReadHost(bindings=(
        EmbeddedReadBinding(prefab_offer, open_prefab, retained_read_limit=2, attempt_journal=journal),
        EmbeddedReadBinding(trace_offer, lambda: RecordedTraceHistoryConsumerService(
            trace_pin, manifest_path=trace_path, contract=trace_offer)),
        EmbeddedReadBinding(env_offer, lambda: StaticEnvironmentProjectionConsumerService(
            env_pin, env_source, contract=env_offer, max_source_bytes=65536, max_product_bytes=65536)),
    ))
    transport = EmbeddedConsumerTransport()
    connection = transport.connect(host)
    try:
        assert connection.available_selections() == (prefab_offer, trace_offer, env_offer)
        environment_session = connection.host.attach(env_offer)
        environment_reader = environment_session.service(env_offer.family, contract_ref=env_offer.contract_ref, contract_version=env_offer.contract_version)
        projected = environment_reader.read()
        assert projected.selection == env_pin and projected.source_bytes == env_source and projected.setup_bytes == env_product
        assert len(projected.zones) == 1 and projected.target == "world_zone_definition"
        session = connection.host.attach(prefab_offer)
        reader = session.service(prefab_offer.family, contract_ref=prefab_offer.contract_ref, contract_version=prefab_offer.contract_version)
        assert isinstance(reader, SelectedReadOperationAccess)
        attempt = reader.prepare_read("prefab", correlation="exact installed producer")
        outcome = reader.execute_read(attempt.reference)
        assert outcome.state is LocalReadAttemptState.READ_RETURNED
        assert reader.execute_read(attempt.reference) == outcome
        assert outcome.reading.selection == source_pin and outcome.reading.scenario_name == "Selected public garden"
        assert outcome.reading.zone_count == 2 and outcome.reading.entity_count == 0
        assert tuple(item.file_ref for item in outcome.reading.import_occurrences) == (fixtures._BLANK, fixtures._GREEN, fixtures._BLANK)
        cancelled = reader.prepare_read("cancel", correlation="before owner")
        assert reader.cancel_read(cancelled.reference).state is LocalReadAttemptState.CANCELLED_BEFORE_READ
        history_session = connection.host.attach(trace_offer)
        history_reader = history_session.service(trace_offer.family, contract_ref=trace_offer.contract_ref, contract_version=trace_offer.contract_version)
        history = history_reader.read()
        assert history.selection == trace_pin and history.evidence_label == manifest.session.evidence_label == "toy"
        page = history.page(RecordedHistoryKind.SNAPSHOT_REFERENCES, limit=2)
        assert len(page.rows) == 2 and page.next_cursor is not None
        final = history.page(RecordedHistoryKind.SNAPSHOT_REFERENCES, limit=2, cursor=page.next_cursor)
        assert len(final.rows) == 1 and final.next_cursor is None
        child_reader = RecordedTraceHistoryConsumerService(replace(trace_pin, branch_digest=child.digest), manifest_path=trace_path, contract=trace_offer)
        try:
            comparison = compare_recorded_snapshot_references(history, child_reader.read(), limit=10)
            assert len(comparison.rows) == 1 and comparison.rows[0].same_reference
        finally:
            child_reader.close()
    finally:
        connection.close()
        host.close()
        journal.close()
    reopened = LocalReadAttemptJournal.open(journal_path, journal_id=journal_id, selection=prefab_offer, capacity=3)
    try:
        recovery = reopened.recovery_access()
        recovered = recovery.recover_read_metadata(attempt.reference)
        assert recovered.state is LocalReadAttemptState.READ_RETURNED and recovered.correlation == "exact installed producer"
        assert not hasattr(recovered, "reading") and not hasattr(recovered, "refusal_diagnostic")
        assert recovery.recover_read_metadata(cancelled.reference).state is LocalReadAttemptState.CANCELLED_BEFORE_READ
        recovery.close()
    finally:
        reopened.close()
    return {
        "actual_prebound_prefab_source_closure": "passed", "actual_recorded_reference_history": "passed",
        "actual_static_environment_projection": "passed",
        "durable_local_read_metadata_reopen": "passed", "historical_result_or_live_owner_reopened": False,
        "read_metadata_recovery_selection": {
            "journal": journal_id.hex, "capacity": 3, "family": prefab_offer.family.value,
            "contract_ref": prefab_offer.contract_ref, "contract_version": prefab_offer.contract_version,
            "scope": attempt.reference.session_scope.hex, "key": attempt.reference.idempotency_key,
            "correlation": "exact installed producer",
        },
    }


def exercise_round7_owner_adoption(fixtures, plan_path: Path) -> dict:
    """Actual same-contract scope, latest publication and checkpoint owner routes."""
    from uuid import uuid4
    import ef_py

    from echelon_forge_sdk.client.transport import EmbeddedConsumerTransport
    from echelon_forge_sdk.composition.byte_facts import raw_sha256
    from echelon_forge_sdk.composition.declarations import ContentPin
    from echelon_forge_sdk.contracts.consumer_bytes import PinnedByteSelection
    from echelon_forge_sdk.contracts.consumer_capabilities import ConsumerCapabilityFamily
    from echelon_forge_sdk.contracts.consumer_checkpoint import NEUTRAL_RECORD_CHECKPOINT_EVIDENCE
    from echelon_forge_sdk.contracts.consumer_host import ConsumerRefusal, ConsumerRefusalReason, ConsumerServiceSelection
    from echelon_forge_sdk.contracts.consumer_publication import ROOM_TEMPERATURE_PUBLICATION_SERVICE, PublicationProgress
    from python.simulation.consumer_checkpoint import NeutralRecordCheckpointConsumerService
    from python.simulation.consumer_host import EmbeddedReadBinding, EmbeddedReadHost, LocalReadHostLimits
    from python.simulation.consumer_publication import RoomTemperatureLatestPublicationAccess
    from python.simulation.consumer_record import NeutralTextRecordConsumerService
    from python.simulation.neutral_record_transfer import capture_world_record_checkpoint, describe_world_record_checkpoint
    from python.simulation.room_temperature_observation import RoomTemperatureObservationOwner

    def route(session, contract):
        return session.service(contract.family, contract_ref=contract.contract_ref,
                               contract_version=contract.contract_version)

    def closed(call):
        try:
            call()
        except ConsumerRefusal as error:
            assert error.reason is ConsumerRefusalReason.LOCAL_ACCESS_CLOSED
        else:
            raise AssertionError("revoked selected route reopened")

    record_contract = ConsumerServiceSelection(ConsumerCapabilityFamily.INFORMATION_VIEWS,
                                              "echelon_forge.neutral_text_record", "1")
    worlds = tuple(fixtures._selection(ef_py.RuntimeFacade(1)) for _ in range(2))
    endpoints = tuple(fixtures._source(world, f"selected independent scope {i}") for i, world in enumerate(worlds))
    assert worlds[0].world_ref != worlds[1].world_ref

    def binding(i):
        return EmbeddedReadBinding(record_contract, lambda: NeutralTextRecordConsumerService(
            worlds[i], endpoints[i][0], contract_ref=record_contract.contract_ref,
            contract_version=record_contract.contract_version,
        ), owner_scope_id=uuid4())

    host = EmbeddedReadHost(bindings=(binding(0), binding(1)), limits=LocalReadHostLimits(2, 1))
    first, another = EmbeddedConsumerTransport().connect(host), EmbeddedConsumerTransport().connect(host)
    try:
        a, b = first.available_scoped_selections()
        assert a.selection == b.selection == record_contract and a.scope != b.scope
        assert first.available_selections() == ()
        sa = first.host.attach(a)
        # Capacity is scoped across independent consumer connections. The
        # second owner still admits an unrelated scope.
        try:
            another.host.attach(a)
        except ConsumerRefusal as error:
            assert error.reason is ConsumerRefusalReason.LOCAL_SESSION_CAPACITY_REACHED
        else:
            raise AssertionError("second connection bypassed per-scope session capacity")
        sb = another.host.attach(b)
        assert sa.scoped_access.access_id != sb.scoped_access.access_id
        ra, rb = route(sa, record_contract), route(sb, record_contract)
        assert ra.read().world_ref == worlds[0].world_ref and rb.read().world_ref == worlds[1].world_ref
        sa.close()
        sa = another.host.attach(a)  # retiring an admitted session returns capacity
        ra = route(sa, record_contract)
        assert ra.read().world_ref == worlds[0].world_ref
        host.revoke_scope(a.scope)
        closed(ra.read)
        closed(lambda: another.host.attach(a))
        assert another.available_scoped_selections() == (b,)
        assert rb.read().text == "selected independent scope 1"
    finally:
        first.close()
        another.close()
        host.close()
    assert all(owner.is_current(endpoint.expected) for endpoint, owner in endpoints)

    runtime, _, (room_ref,) = fixtures._worlds(plan_path=plan_path)
    room = RoomTemperatureObservationOwner(runtime, runtime.runtime_entity_ref(runtime.read_room_temperature(room_ref)))
    contract = ROOM_TEMPERATURE_PUBLICATION_SERVICE
    publication = RoomTemperatureLatestPublicationAccess(
        room, contract_ref=contract.contract_ref, contract_version=contract.contract_version,
    )
    try:
        initial = publication.read_latest()
        assert initial.position.cursor.publication_index == 0
        assert initial.position.progress is PublicationProgress.BASELINE
        runtime.step_batch()
        one = publication.read_latest(cursor=initial.position.cursor)
        assert one.position.progress is PublicationProgress.NEXT
        runtime.step_batch()
        runtime.step_batch()
        latest = publication.read_latest(cursor=one.position.cursor)
        assert latest.position.cursor.publication_index == 3
        assert latest.position.progress is PublicationProgress.GAP and latest.position.skipped_publication_count == 1
        assert latest.temperature_kelvin == runtime.read_room_temperature(room_ref).source_temperature_kelvin
    finally:
        publication.close()
    closed(publication.read_latest)
    assert runtime.runtime_entity_ref_is_current(room.expected_room)

    branch, endpoint, owner = fixtures._branch_record()
    world = fixtures._selection(branch)
    checkpoint = capture_world_record_checkpoint(world, endpoint)
    metadata = describe_world_record_checkpoint(checkpoint)
    raw = metadata.canonical_bytes()
    pin = PinnedByteSelection(ContentPin("raw-file-sha256.v1", raw_sha256(raw)), len(raw))
    contract = NEUTRAL_RECORD_CHECKPOINT_EVIDENCE
    checkpoint_host = EmbeddedReadHost(contract, lambda: NeutralRecordCheckpointConsumerService(
        checkpoint, pin, contract_ref=contract.contract_ref, contract_version=contract.contract_version,
    ))
    try:
        reader = route(checkpoint_host.attach(contract), contract)
        evidence = reader.read()
        assert evidence.metadata == metadata and evidence.selection == pin
        assert metadata.historical_source_world != metadata.captured_state_world
        assert not hasattr(evidence, "restore") and b"record at capture" not in raw
        assert checkpoint.valid()
        checkpoint.close()
        try:
            reader.read()
        except ConsumerRefusal as error:
            assert error.reason is ConsumerRefusalReason.OWNER_REFUSED
        else:
            raise AssertionError("retired checkpoint metadata was reopened")
    finally:
        checkpoint_host.close()
        checkpoint.close()
    assert owner.is_current(endpoint.expected) and branch.valid()
    return {
        "actual_same_contract_scopes_and_local_revocation": "passed",
        "actual_local_host_scope_capacity": "passed",
        "actual_latest_publication_cursor_and_gap": "passed",
        "actual_selected_checkpoint_metadata": "passed",
        "general_session_authority_stream_or_restore_qualified": False,
    }


def exercise_round8_owner_adoption(fixtures, plan_path: Path, directory: Path) -> dict:
    """Actual owner-backed status, sampled retention, and offline artifact."""
    from echelon_forge_sdk.composition.byte_facts import raw_sha256
    from echelon_forge_sdk.composition.declarations import ContentPin
    from echelon_forge_sdk.contracts.consumer_bytes import PinnedByteSelection
    from echelon_forge_sdk.contracts.consumer_completion import ROOM_COMPLETION_STATUS_SERVICE
    from echelon_forge_sdk.contracts.consumer_host import OperationAdmission, OperationProgress
    from echelon_forge_sdk.contracts.consumer_publication import PublicationProgress
    from echelon_forge_sdk.contracts.consumer_sampled_publication import (
        ROOM_TEMPERATURE_SAMPLED_PUBLICATION_SERVICE, SampledPublicationRefusal, SampledPublicationRefusalCode,
    )
    from echelon_forge_sdk.contracts.consumer_checkpoint_artifacts import read_checkpoint_metadata_file
    from python.simulation.consumer_completion import create_room_completion_status_host
    from python.simulation.consumer_sampled_publication import RoomTemperatureSampledPublicationOwner
    from python.simulation.consumer_checkpoint import publish_neutral_record_checkpoint_metadata
    from python.simulation.neutral_record_transfer import capture_world_record_checkpoint, describe_world_record_checkpoint
    from python.simulation.room_temperature_observation import RoomTemperatureObservationOwner

    runtime, _, (room_ref,) = fixtures._worlds(plan_path=plan_path)
    initial = runtime.read_room_temperature(room_ref)
    entity = runtime.runtime_entity_ref(initial)
    runtime.runtime_episode_ref(initial)
    sampled = RoomTemperatureSampledPublicationOwner(RoomTemperatureObservationOwner(runtime, entity), capacity=2)
    contract = ROOM_TEMPERATURE_SAMPLED_PUBLICATION_SERVICE
    access = sampled.subscribe(contract_ref=contract.contract_ref, contract_version=contract.contract_version)
    baseline = sampled.sample()
    runtime.step_batch()
    current = runtime.runtime_result_ref(runtime.read_room_temperature(room_ref))
    selected = RoomTemperatureObservationOwner(runtime, entity, expected_result=current)
    host = create_room_completion_status_host(selected)
    contract = ROOM_COMPLETION_STATUS_SERVICE
    reader = host.attach(contract).service(contract.family, contract_ref=contract.contract_ref,
                                          contract_version=contract.contract_version)
    try:
        status = reader.read()
        assert status.admission is OperationAdmission.ADMITTED and status.progress is OperationProgress.TERMINAL
        one = sampled.sample()
        runtime.step_batch()
        runtime.step_batch()
        sampled.sample()
        stale = reader.read()
        assert stale.admission is OperationAdmission.UNKNOWN and stale.progress is OperationProgress.STATUS_UNAVAILABLE
        page = access.read_retained(limit=2, after=one)
        assert len(page.publications) == 1 and page.publications[0].position.progress is PublicationProgress.GAP
        assert page.evicted_sample_count == 1
        try:
            access.read_retained(limit=2, after=baseline)
        except SampledPublicationRefusal as error:
            assert error.code is SampledPublicationRefusalCode.CURSOR_EXPIRED
        else:
            raise AssertionError("evicted sampled cursor reopened")
    finally:
        host.close()
        sampled.close()

    branch, endpoint, owner = fixtures._branch_record()
    checkpoint = capture_world_record_checkpoint(fixtures._selection(branch), endpoint)
    path = directory / "selected-checkpoint-round8.json"
    try:
        metadata = describe_world_record_checkpoint(checkpoint)
        raw = metadata.canonical_bytes()
        pin = PinnedByteSelection(ContentPin("raw-file-sha256.v1", raw_sha256(raw)), len(raw))
        assert publish_neutral_record_checkpoint_metadata(checkpoint, path, selection=pin).metadata == metadata
    finally:
        checkpoint.close()
    assert read_checkpoint_metadata_file(path, selection=pin).metadata == metadata
    assert owner.is_current(endpoint.expected) and branch.valid()
    return {
        "actual_native_selected_completion_status": "passed",
        "actual_owner_sampled_publication_retention": "passed",
        "actual_owner_checkpoint_metadata_artifact": "passed",
        "checkpoint_artifact_pin": pin.pin.digest, "checkpoint_artifact_size": pin.size_bytes,
        "native_admission_reliable_events_or_restore_qualified": False,
    }


def exercise_round9_owner_adoption(fixtures, plan_path: Path, directory: Path) -> dict:
    """Native admission, record commit boundary and independently pinned state."""
    from dataclasses import replace
    from echelon_forge_sdk.composition.byte_facts import raw_sha256
    from echelon_forge_sdk.composition.declarations import ContentPin
    from echelon_forge_sdk.contracts.consumer_bytes import PinnedByteSelection
    from echelon_forge_sdk.contracts.consumer_completion import ROOM_STEP_STATUS_SERVICE, RoomStepRecordState
    from echelon_forge_sdk.contracts.consumer_host import OperationAdmission, OperationProgress
    from echelon_forge_sdk.contracts.consumer_record_journal import NEUTRAL_RECORD_JOURNAL_SERVICE, RecordCommitKind
    from echelon_forge_sdk.contracts.consumer_checkpoint_artifacts import read_checkpoint_text_state_file
    from python.simulation.consumer_completion import create_room_step_status_host
    from python.simulation.consumer_record_journal import NeutralRecordJournalService
    from python.simulation.consumer_checkpoint import publish_neutral_record_checkpoint_text_state
    from python.simulation.neutral_record_transfer import (
        capture_world_record_checkpoint, describe_world_record_checkpoint_text_state,
        import_world_record_checkpoint_text_state, record_world_text, read_world_record,
    )

    runtime, _, (ref,) = fixtures._worlds(plan_path=plan_path)
    initial = runtime.read_room_temperature(ref)
    room = runtime.runtime_entity_ref(initial)
    episode = runtime.runtime_episode_ref(initial)
    request = runtime.admit_selected_room_step(episode, room)
    host = create_room_step_status_host(runtime, room, request)
    route = ROOM_STEP_STATUS_SERVICE
    try:
        reader = host.attach(route).service(route.family, contract_ref=route.contract_ref,
                                           contract_version=route.contract_version)
        pending = reader.read()
        assert pending.admission is OperationAdmission.ADMITTED and pending.progress is OperationProgress.PENDING
        assert pending.state is RoomStepRecordState.ADMITTED
        assert runtime.read_room_temperature(ref).publication_index == initial.publication_index
        runtime.execute_admitted_room_step(request)
        published = reader.read()
        assert published.state is RoomStepRecordState.PUBLISHED and published.terminal_result_ref is not None
        assert runtime.read_room_temperature(ref).publication_index == initial.publication_index + 1
        assert runtime.runtime_result_ref(runtime.read_room_temperature(ref)).request == request
        runtime.reset_batch()
        assert reader.read() == published
        runtime.release_selected_room_step_status(request)
        assert reader.read().state is RoomStepRecordState.NOT_RETAINED
    finally:
        host.close()

    branch, source, owner = fixtures._branch_record()
    captured_world = fixtures._selection(branch)
    journal_route = NEUTRAL_RECORD_JOURNAL_SERVICE
    journal = NeutralRecordJournalService(source, contract_ref=journal_route.contract_ref,
                                          contract_version=journal_route.contract_version)
    baseline = journal.snapshot()
    # This owner write is not initiated by a consumer and is not sampled.
    source = replace(source, expected=record_world_text(source, captured_world, "selected neutral record state Ω"))
    committed = journal.snapshot()
    page = journal.read_events(after=baseline.cursor, limit=1)
    assert len(page.commits) == 1 and page.commits[0].kind is RecordCommitKind.WRITE
    assert committed.cursor == page.head and committed.value == page.commits[0]
    assert owner.is_current(source.expected)
    journal.close()
    checkpoint = capture_world_record_checkpoint(captured_world, source)
    artifact_path = directory / "selected-checkpoint-text-state-round9.json"
    try:
        state = describe_world_record_checkpoint_text_state(checkpoint)
        raw = state.canonical_bytes()
        pin = PinnedByteSelection(ContentPin("raw-file-sha256.v1", raw_sha256(raw)), len(raw))
        assert publish_neutral_record_checkpoint_text_state(checkpoint, artifact_path, selection=pin).state == state
    finally:
        checkpoint.close()

    inert = read_checkpoint_text_state_file(artifact_path, selection=pin)
    independent, _, _ = fixtures._branch_record()
    world = fixtures._selection(independent)
    assert world.world_ref != captured_world.world_ref
    destination, destination_owner = fixtures._endpoint()
    consumer = NeutralRecordJournalService(destination, contract_ref=journal_route.contract_ref,
                                           contract_version=journal_route.contract_version)
    empty = consumer.snapshot()
    assert empty.cursor.revision == 0 and empty.value is None
    result = import_world_record_checkpoint_text_state(inert.state.canonical_bytes(), world, destination, selection=pin)
    current = replace(destination, expected=result)
    assert destination_owner.is_current(result)
    assert read_world_record(world, current).text == state.text
    events = consumer.read_events(after=empty.cursor, limit=1)
    assert len(events.commits) == 1 and events.commits[0].kind is RecordCommitKind.WRITE
    assert events.head.revision == 1 and consumer.snapshot().value == events.commits[0]
    assert events.commits[0].copied_from is None
    consumer.close()
    return {
        "actual_native_pre_effect_admission_and_retained_result": "passed",
        "actual_coherent_record_snapshot_commit_cursor": "passed",
        "actual_checkpoint_text_state_import_and_commit": "passed",
        "checkpoint_text_state_pin": pin.pin.digest, "checkpoint_text_state_size": pin.size_bytes,
        "general_native_execution_event_stream_or_world_restore_qualified": False,
    }


def exercise_round10_batch_adoption(fixtures, plan_path: Path, directory: Path) -> dict:
    """Actual selected multi-World ordered bulk data and mixed retirement."""
    import ef_py
    from echelon_forge_sdk.client.transport import EmbeddedConsumerTransport
    from echelon_forge_sdk.composition.byte_facts import raw_sha256
    from echelon_forge_sdk.contracts.consumer_batch import ROOM_TEMPERATURE_BATCH_SERVICE, encode_owned_float64_rows
    from echelon_forge_sdk.contracts.consumer_host import ConsumerRefusalReason
    from python.simulation.consumer_batch import create_room_temperature_batch_read_host
    from python.simulation.room_temperature_observation import RoomTemperatureObservationOwner

    runtime, setup, _ = fixtures._worlds(3, plan_path=plan_path)
    setup.time_steps = [0.125, 0.25, 0.375]
    spawned = runtime.apply_world_setup(setup).typed_platform_spawn_results
    refs = []
    for member in spawned:
        assert member.admitted and member.materialized
        local = ef_py.WorldEntityRef()
        local.world_index = member.world_index
        local.entity_id = member.entity_id
        refs.append(local)
    refs = (refs[2], refs[0], refs[1])
    owners = tuple(RoomTemperatureObservationOwner(
        runtime, runtime.runtime_entity_ref(runtime.read_room_temperature(ref)),
    ) for ref in refs)
    route = ROOM_TEMPERATURE_BATCH_SERVICE
    host = create_room_temperature_batch_read_host(owners)
    connection = EmbeddedConsumerTransport().connect(host)
    try:
        reader = connection.host.attach(route).service(
            route.family, contract_ref=route.contract_ref, contract_version=route.contract_version,
        )
        initial = reader.read()
        assert initial.values.shape == (3, 2) and initial.values.validity == b"\1\0" * 3
        runtime.step_batch()
        later = reader.read()
        assert later.values.validity == b"\1\1" * 3
        assert tuple(later.values.row_values(i)[1] for i in range(3)) == (0.375, 0.125, 0.25)
        for i, ref in enumerate(refs):
            actual = runtime.read_room_temperature(ref)
            assert later.values.row_values(i) == (
                actual.source_temperature_kelvin, actual.source_publication_interval_seconds,
            )
        runtime.resize(2)
        mixed = reader.read()
        assert mixed.values.validity == b"\0\0\1\1\1\1"
        assert mixed.values.row_values(0) == (None, None)
        assert mixed.members[0].refusal is ConsumerRefusalReason.OWNER_REFUSED
        assert mixed.members[0].source == initial.members[0].source
        assert later.values.validity == b"\1\1" * 3
        assert initial.values.validity == b"\1\0" * 3
    finally:
        connection.close()
        host.close()
    raw = encode_owned_float64_rows(mixed.values)
    (directory / "selected-numeric-batch-round10.bin").write_bytes(raw)
    return {
        "batch_buffer_pin": raw_sha256(raw), "batch_buffer_size": len(raw),
        "actual_selected_multi_world_cpu_batch": "passed",
        "actual_batch_member_retirement_and_owned_buffer": "passed",
        "general_device_batch_execution_or_learning_qualified": False,
    }


def exercise_round10_agency_adoption(fixtures) -> dict:
    """Independently selected real member/Policy resource admission facts."""
    from echelon_forge_sdk.contracts.consumer_agency import AGENCY_MEMBER_ADMISSION_SERVICE, AgencyMemberAdmissionState
    from echelon_forge_sdk.contracts.consumer_host import ConsumerRefusal, ConsumerRefusalReason
    from python.simulation.consumer_agency import create_neutral_agency_admission_host

    first, _ = fixtures._endpoint()
    second, second_owner = fixtures._endpoint(role_id="independent-record-role")
    route = AGENCY_MEMBER_ADMISSION_SERVICE
    host = create_neutral_agency_admission_host((first, second), max_active_sessions=2)
    try:
        scopes = host.available_scoped_selections()
        sessions = tuple(host.attach(scope) for scope in scopes)
        readers = tuple(session.service(route.family, contract_ref=route.contract_ref,
                                        contract_version=route.contract_version) for session in sessions)
        facts = tuple(reader.read() for reader in readers)
        for index, selected in enumerate((first, second)):
            assert facts[index].source.scope == scopes[index]
            assert facts[index].source.descriptor_pin == selected.descriptor_pin
            assert facts[index].source.artifact_pin == selected.artifact_pin
            assert facts[index].admission_state is AgencyMemberAdmissionState.CURRENT_ADMITTED
        assert facts[0].source.owner_generation != facts[1].source.owner_generation
        assert facts[0].source.agent_id == facts[1].source.agent_id
        assert facts[1].role_id == "independent-record-role"
        first.roster.reset(episode_seed=4)
        try:
            readers[0].read()
        except ConsumerRefusal as error:
            assert error.reason is ConsumerRefusalReason.OWNER_REFUSED
        else:
            raise AssertionError("retired member admission remained readable")
        assert readers[1].read() == facts[1]
        sessions[0].close()
        assert readers[0].closed and not readers[1].closed
    finally:
        host.close()
    assert second_owner.is_current(second.expected)
    return {
        "actual_scoped_agency_member_admission": "passed",
        "actual_agency_retirement_and_surviving_scope": "passed",
        "general_agency_task_or_policy_execution_qualified": False,
    }


def exercise_round10_operation_adoption(fixtures, plan_path: Path, directory: Path) -> dict:
    """Actual shared Native slot, independent time read and durable owner evidence."""
    from uuid import uuid4
    from echelon_forge_sdk.composition.declarations import ContentPin
    from echelon_forge_sdk.contracts.consumer_completion import RoomStepRecordState
    from echelon_forge_sdk.contracts.consumer_durable_steps import DurableRoomStepPhase, RoomStepJournalSelection
    from echelon_forge_sdk.contracts.consumer_durable_step_files import RoomStepRecoveryReader
    from echelon_forge_sdk.contracts.consumer_host import ConsumerRefusal, ConsumerRefusalReason
    from echelon_forge_sdk.contracts.consumer_time import ROOM_TIME_FACTS_SERVICE, ROOM_TIME_FACTS_V2_SERVICE, ROOM_STEP_CONTROL_SERVICE
    from echelon_forge_sdk.contracts.runtime_identity_projection import (
        DIGEST_PROFILE, SCHEMA_VERSION, RuntimeIdentityArtifactSelection, read_verified_runtime_identity,
    )
    from python.simulation.consumer_durable_steps import DurableRoomStepOwner
    from python.simulation.consumer_time import acquire_room_fixed_step_control, create_room_time_facts_host
    from python.simulation.native_identity_projection import project_native_entity_ref
    from python.simulation.room_temperature_observation import RoomTemperatureObservationOwner

    runtime, _, (local,) = fixtures._worlds(plan_path=plan_path)
    initial = runtime.read_room_temperature(local)
    room = runtime.runtime_entity_ref(initial)
    episode = runtime.runtime_episode_ref(initial)
    selected_owner = RoomTemperatureObservationOwner(runtime, room)
    route = ROOM_TIME_FACTS_SERVICE
    host = create_room_time_facts_host(selected_owner)
    host_v2 = create_room_time_facts_host(selected_owner, contract_version="2")
    path = directory / "selected-durable-steps-round10.sqlite"
    data, digest = project_native_entity_ref(room)
    source = read_verified_runtime_identity(data, selection=RuntimeIdentityArtifactSelection(
        "runtime_entity_ref", SCHEMA_VERSION, ContentPin(DIGEST_PROFILE, digest),
    ))
    journal = RoomStepJournalSelection(uuid4(), source, 2)
    durable = DurableRoomStepOwner.create(path, selection=journal, runtime=runtime, source=room, episode=episode)

    def acquire(expected):
        control_route = ROOM_STEP_CONTROL_SERVICE
        return acquire_room_fixed_step_control(
            selected_owner, episode, expected=expected, contract_ref=control_route.contract_ref,
            contract_version=control_route.contract_version,
        )

    try:
        reader = host.attach(route).service(route.family, contract_ref=route.contract_ref,
                                            contract_version=route.contract_version)
        v2_route = ROOM_TIME_FACTS_V2_SERVICE
        count_reader = host_v2.attach(v2_route).service(
            v2_route.family, contract_ref=v2_route.contract_ref, contract_version=v2_route.contract_version,
        )
        before = reader.read()
        assert count_reader.read().world_step_index == 0
        assert before.configured_step_seconds == runtime.world_time_step(0)
        assert before.simulation_time_seconds == runtime.selected_room_elapsed_simulation_time_seconds(room, 0) == 0.0
        assert before.world_step_index is None
        reference = durable.admit()
        offline = RoomStepRecoveryReader(path, selection=journal)
        try:
            pending = offline.recover(reference)
            assert pending.phase is DurableRoomStepPhase.ADMISSION_DURABLE
            assert not pending.execution_intent_recorded and pending.terminal_status is None
            assert reader.read() == before
            # Both independently assembled interfaces share the actual Native
            # reservation, not competing Python owner registries.
            try:
                acquire(before)
            except ConsumerRefusal as error:
                assert error.reason is ConsumerRefusalReason.OWNER_REFUSED
            else:
                raise AssertionError("independent time control bypassed durable Native reservation")
            assert reader.read() == before
            terminal = durable.execute(reference)
            assert terminal.phase is DurableRoomStepPhase.TERMINAL_DURABLE
            assert terminal.terminal_status.state is RoomStepRecordState.PUBLISHED
            assert terminal.terminal_result_ref is not None
            assert offline.recover(reference) == terminal
            next_facts = reader.read()
            assert next_facts.publication_cursor.publication_index == 1
            assert next_facts.simulation_time_seconds == 0.25
            assert count_reader.read().world_step_index == 1
            assert next_facts.world_step_index is None
            assert next_facts.last_publication_interval_seconds == runtime.read_room_temperature(local).source_publication_interval_seconds
            control = acquire(next_facts)
            try:
                assert control.execute().state is RoomStepRecordState.PUBLISHED
                assert reader.read().publication_cursor.publication_index == 2
                assert reader.read().simulation_time_seconds == 0.5
                assert count_reader.read().world_step_index == 2
                assert control.release().state is RoomStepRecordState.PUBLISHED
            finally:
                control.close()
            runtime.reset_batch()
            assert offline.recover(reference) == terminal
        finally:
            offline.close()
    finally:
        durable.close()
        host.close()
        host_v2.close()

    def identity(artifact):
        return [artifact.data.decode("utf-8"), artifact.selection.pin.digest]

    # Pass the original independently selected facts to a standalone client,
    # never derive the expectations from the SQLite file being verified.
    return {
        "actual_durable_admission_terminal_ordering": "passed",
        "actual_time_control_shared_native_reservation": "passed",
        "actual_selected_world_step_position_v2": "passed",
        "actual_selected_time_facts": "passed",
        "general_world_clock_execution_receipt_or_durable_resume_qualified": False,
        "durable_recovery_selection": {
            "journal": journal.journal_id.hex, "capacity": journal.capacity,
            "source": identity(reference.selected.entity_ref),
            "request": identity(reference.selected.request_ref),
            "before": reference.selected.before_publication_index,
            "terminal_digest": terminal.terminal_result_ref.selection.pin.digest,
        },
    }


def exercise_round10_record_history_adoption(fixtures, directory: Path) -> dict:
    """Actual owner commit boundary and independent durable selected history."""
    from dataclasses import replace
    import ef_py
    from echelon_forge_sdk.contracts.consumer_record_history import NeutralRecordHistoryReader, RecordHistoryRetirement
    from echelon_forge_sdk.contracts.consumer_record_journal import RecordCommitKind
    from python.simulation.neutral_record_transfer import (
        SelectedNeutralRecordJournal, enable_neutral_record_durable_history, record_world_text,
    )

    endpoint, owner = fixtures._endpoint()
    world = fixtures._selection(ef_py.RuntimeFacade(1))
    path = directory / "selected-record-history-round10.sqlite"
    live = SelectedNeutralRecordJournal(endpoint)
    source = enable_neutral_record_durable_history(endpoint, path)
    offline = NeutralRecordHistoryReader(path, source=source)
    try:
        baseline = offline.recover()
        assert baseline.snapshot == live.snapshot()
        assert baseline.retirement is RecordHistoryRetirement.UNKNOWN
        for text in ("actual selected record", "actual durable selected record Ω"):
            endpoint = replace(endpoint, expected=record_world_text(endpoint, world, text))
        committed = offline.recover()
        assert committed.snapshot == live.snapshot()
        assert committed.snapshot.cursor.revision == 2
        assert tuple(commit.kind for commit in committed.commits) == (RecordCommitKind.WRITE,) * 2
        assert committed.commits[-1].text == "actual durable selected record Ω"
        assert owner.is_current(endpoint.expected)
        endpoint.roster.reset(episode_seed=4)
        retired = offline.recover()
        assert retired.retirement is RecordHistoryRetirement.RESET
        assert retired.snapshot == committed.snapshot and retired.commits == committed.commits
    finally:
        offline.close()
        endpoint.roster.close()
    return {
        "actual_neutral_record_durable_commit_history": "passed",
        "actual_record_history_retirement": "passed",
        "general_native_durable_event_stream_or_restore_qualified": False,
        "record_history_selection": {
            "generation": source.generation.hex, "agent_id": source.agent_id,
            "reset_index": source.reset_index,
            "descriptor": [source.descriptor_pin.profile, source.descriptor_pin.digest],
            "artifact": [source.artifact_pin.profile, source.artifact_pin.digest],
        },
    }


def exercise_byte_bounded_record_history_adoption(fixtures, directory: Path) -> dict:
    """Actual opt-in v2 retained owner history and separately selected recovery."""
    from dataclasses import replace
    from uuid import uuid4
    import ef_py
    from echelon_forge_sdk.contracts.consumer_record_history import (
        NeutralRecordHistoryReader, RecordDeliveryCheckpointSelection, RecordHistoryRetirement,
    )
    from echelon_forge_sdk.contracts.consumer_host import ConsumerRefusal, ConsumerRefusalReason
    from echelon_forge_sdk.contracts.consumer_record_journal import (
        NEUTRAL_RECORD_BYTE_JOURNAL_SERVICE, NEUTRAL_RECORD_DELIVERY_SERVICE, NEUTRAL_RECORD_DURABLE_DELIVERY_SERVICE,
        NEUTRAL_RECORD_RESUMABLE_DELIVERY_SERVICE, RecordDeliveryRefusal, RecordDeliveryRefusalCode, RecordJournalCursor, RecordJournalRefusal,
        RecordJournalRefusalCode,
    )
    from python.simulation.consumer_record_journal import NeutralRecordDeliveryService, NeutralRecordJournalService
    from python.simulation.neutral_record_transfer import enable_neutral_record_durable_history, record_world_text

    endpoint, _ = fixtures._endpoint()
    world = fixtures._selection(ef_py.RuntimeFacade(1))
    path = directory / "selected-byte-record-history.sqlite"
    source = enable_neutral_record_durable_history(endpoint, path, max_retained_bytes=4096)
    assert source.selection == NEUTRAL_RECORD_BYTE_JOURNAL_SERVICE
    route = source.selection
    live = NeutralRecordJournalService(endpoint, contract_ref=route.contract_ref, contract_version=route.contract_version)
    offline = NeutralRecordHistoryReader(path, source=source)
    baseline, tail_text = live.snapshot().cursor, ""
    delivery = other = durable = resumed = None
    try:
        for index in range(3):
            tail_text = f"selected neutral record {index}: " + "Ω" * 400
            endpoint = replace(endpoint, expected=record_world_text(endpoint, world, tail_text))
        actual = offline.recover()
        assert actual.snapshot == live.snapshot() and actual.snapshot.cursor.revision == 3
        assert tuple(c.revision for c in actual.commits) == (3,)
        assert 0 < actual.retained_body_bytes <= source.max_retained_bytes
        after = RecordJournalCursor(source, 2)
        page = actual.read_events(after=after, limit=1, max_bytes=4096)
        assert page == live.read_events(after=after, limit=1, max_bytes=4096)
        assert page.next_cursor == actual.snapshot.cursor and not page.has_more
        assert page.commits[0].text == tail_text
        try:
            live.read_events(after=baseline, limit=1, max_bytes=4096)
        except RecordJournalRefusal as error:
            assert error.code is RecordJournalRefusalCode.CURSOR_EXPIRED
        else:
            raise AssertionError("evicted commit reported as retained")
        delivery_route = NEUTRAL_RECORD_DELIVERY_SERVICE
        delivery_options = dict(contract_ref=delivery_route.contract_ref,
                                contract_version=delivery_route.contract_version,
                                after=after, limit=1, max_bytes=4096)
        delivery = NeutralRecordDeliveryService(endpoint, **delivery_options)
        other = NeutralRecordDeliveryService(endpoint, **delivery_options)
        staged, independent = delivery.poll(), other.poll()
        assert staged.page == independent.page == page and staged.receipt != independent.receipt
        assert delivery.poll() == staged and delivery.acknowledged_cursor == after
        try:
            delivery.acknowledge(independent.receipt)
        except RecordDeliveryRefusal as error:
            assert error.code is RecordDeliveryRefusalCode.WRONG_SUBSCRIPTION
        else:
            raise AssertionError("foreign subscription acknowledged")
        assert delivery.acknowledge(staged.receipt) == page.next_cursor
        assert delivery.acknowledge(staged.receipt) == page.next_cursor
        assert not delivery.poll().page.commits and other.acknowledged_cursor == after
        key = RecordDeliveryCheckpointSelection(uuid4(), after, 1, 4096)
        durable_route = NEUTRAL_RECORD_DURABLE_DELIVERY_SERVICE
        durable = NeutralRecordDeliveryService(endpoint, contract_ref=durable_route.contract_ref,
                                               contract_version=durable_route.contract_version,
                                               after=after, limit=1, max_bytes=4096,
                                               subscription_id=key.subscription_id)
        assert offline.recover_delivery_checkpoint(key).checkpoint.receipt is None
        pending = durable.poll()
        assert pending.page == page and durable.acknowledge(pending.receipt) == page.next_cursor
        accepted = offline.recover_delivery_checkpoint(key)
        assert accepted.checkpoint.receipt == pending.receipt and accepted.checkpoint.acknowledged_cursor == page.next_cursor
        resume_route = NEUTRAL_RECORD_RESUMABLE_DELIVERY_SERVICE
        def resume():
            return NeutralRecordDeliveryService.resume(endpoint, contract_ref=resume_route.contract_ref,
                                                       contract_version=resume_route.contract_version,
                                                       expected_checkpoint=accepted.checkpoint)
        try:
            resume()
        except RecordDeliveryRefusal as error:
            assert error.code is RecordDeliveryRefusalCode.CHECKPOINT_IN_USE
        else:
            raise AssertionError("duplicate live checkpoint access allowed")
        durable.close()
        resumed = resume()
        assert resumed.acknowledged_cursor == page.next_cursor
        assert resumed.acknowledge(pending.receipt) == page.next_cursor
        assert not resumed.poll().page.commits
        assert offline.recover_delivery_checkpoint(key).checkpoint == accepted.checkpoint
        endpoint.roster.reset(episode_seed=4)
        try:
            other.acknowledge(independent.receipt)
        except ConsumerRefusal as error:
            assert error.reason is ConsumerRefusalReason.OWNER_REFUSED
            assert other.closed and other.acknowledged_cursor == after
        else:
            raise AssertionError("retired owner acknowledged pending page")
        assert offline.recover().retirement is RecordHistoryRetirement.RESET
        assert offline.recover_delivery_checkpoint(key).checkpoint == accepted.checkpoint
    finally:
        for access in (delivery, other, durable, resumed):
            if access is not None:
                access.close()
        live.close()
        offline.close()
        endpoint.roster.close()
    return {
        "actual_byte_bounded_record_history": "passed",
        "actual_acknowledged_record_delivery": "passed",
        "actual_durable_record_delivery_checkpoint": "passed",
        "actual_live_record_delivery_checkpoint_resume": "passed",
        "byte_record_history_selection": {
            "generation": source.generation.hex, "agent_id": source.agent_id,
            "reset_index": source.reset_index, "max_retained_bytes": source.max_retained_bytes,
            "descriptor": [source.descriptor_pin.profile, source.descriptor_pin.digest],
            "artifact": [source.artifact_pin.profile, source.artifact_pin.digest],
            "tail_text": tail_text,
            "checkpoint_subscription": key.subscription_id.hex,
        },
    }


def exercise_process_installation(
    directory: Path, *, cmo_wheel: Path, cmo_receipt: Path, sdk_wheel: Path,
    sdk_receipt: Path, sdk_client_python: Path | None, checkpoint_pin: str, checkpoint_size: int,
    checkpoint_text_state_pin: str, checkpoint_text_state_size: int,
    batch_buffer_pin: str, batch_buffer_size: int, durable_recovery_selection: dict,
    read_metadata_recovery_selection: dict, record_history_selection: dict, presentation_selection: dict,
    byte_record_history_selection: dict, bounded_experiment_evidence_selection: dict,
) -> dict:
    # Prefer the previously verified SDK-only interpreter. A direct standalone
    # invocation can provision an exact SDK-only environment, never a paired
    # interpreter masquerading as a standalone consumer.
    if sdk_client_python is None:
        environment = directory / "sdk-only-client"
        venv.EnvBuilder(with_pip=True).create(environment)
        sdk_client_python = environment / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
        subprocess.run([str(sdk_client_python), "-I", "-m", "pip", "--disable-pip-version-check", "install",
                        "--no-deps", "--no-index", str(sdk_wheel.resolve(strict=True))],
                       cwd=directory, check=True, capture_output=True, timeout=90)
    script = Path(__file__).with_name("consumer_process_probe.py").resolve()
    if not sdk_client_python.is_file():
        raise ValueError("explicit SDK-only interpreter does not exist")
    # Preserve the venv executable path; resolving its symlink on POSIX
    # would silently select the base interpreter outside that environment.
    command = [str(sdk_client_python.absolute()), "-I", "-B", str(script), "client",
               "--server-python", sys.executable, "--server-evidence", str(directory / "pipe-server.json")]
    for name, path in (
        ("sdk-wheel", sdk_wheel), ("sdk-receipt", sdk_receipt),
        ("cmo-wheel", cmo_wheel), ("cmo-receipt", cmo_receipt),
    ):
        command += ["--" + name, str(path.resolve(strict=True))]
    result = subprocess.run(command, cwd=directory, check=True, capture_output=True, text=True, timeout=90)
    evidence = json.loads(result.stdout)
    assert evidence["actual_content_over_private_pipe"] == "passed"
    assert evidence["remote_authority_or_network_transport_qualified"] is False
    binary_command = [*command, "--profile", "binary"]
    binary_command[binary_command.index("--server-evidence") + 1] = str(directory / "binary-pipe-server.json")
    binary = json.loads(subprocess.run(binary_command, cwd=directory, check=True,
                                      capture_output=True, text=True, timeout=90).stdout)
    assert binary["actual_content_over_private_pipe"] == "passed"
    assert binary["payload_profile"] == "ef.consumer.presentation_resource_read.binary_chunks.v1"
    input_lock_selection_file = directory / "selected-input-lock-transport.json"
    input_lock_selection_file.write_text(json.dumps(bounded_experiment_evidence_selection), encoding="utf-8")
    input_lock_command = [*command, "--profile", "input-lock", "--input-lock-selection", str(input_lock_selection_file)]
    input_lock_command[input_lock_command.index("--server-evidence") + 1] = str(directory / "input-lock-pipe-server.json")
    input_lock_evidence = json.loads(subprocess.run(input_lock_command, cwd=directory, check=True,
                                                  capture_output=True, text=True, timeout=90).stdout)
    assert input_lock_evidence["actual_input_lock_over_private_pipe"] == "passed"
    input_lock_bulk_command = [*input_lock_command]
    input_lock_bulk_command[input_lock_bulk_command.index("--profile") + 1] = "input-lock-binary"
    input_lock_bulk_command[input_lock_bulk_command.index("--server-evidence") + 1] = str(directory / "input-lock-bulk-pipe-server.json")
    input_lock_bulk_evidence = json.loads(subprocess.run(input_lock_bulk_command, cwd=directory, check=True,
                                                       capture_output=True, text=True, timeout=90).stdout)
    assert input_lock_bulk_evidence["actual_input_lock_over_private_pipe"] == "passed"
    assert input_lock_bulk_evidence["payload_profile"] == "ef.consumer.input_lock_artifacts.binary_chunks.v1"
    artifact_worker = """
import importlib.util, json, pathlib, runpy, sys
from uuid import UUID
from echelon_forge_sdk.composition.declarations import ContentPin, DeclarationKey
from echelon_forge_sdk.contracts.consumer_bytes import PinnedByteSelection
from echelon_forge_sdk.contracts.consumer_checkpoint_artifacts import read_checkpoint_metadata_file, read_checkpoint_text_state_file
from echelon_forge_sdk.contracts.consumer_batch import read_owned_float64_rows
from echelon_forge_sdk.contracts.consumer_resources import PresentationResourceSelection, read_selected_presentation_resource_files
from echelon_forge_sdk.contracts.consumer_completion import SelectedRuntimeStep, RoomStepRecordState
from echelon_forge_sdk.contracts.consumer_durable_steps import DurableRoomStepRef, RoomStepJournalSelection, DurableRoomStepPhase
from echelon_forge_sdk.contracts.consumer_durable_step_files import RoomStepRecoveryReader
from echelon_forge_sdk.contracts.consumer_read_journal_files import LocalReadAttemptRecoveryReader
from echelon_forge_sdk.contracts.consumer_capabilities import ConsumerCapabilityFamily
from echelon_forge_sdk.contracts.consumer_host import ConsumerServiceSelection
from echelon_forge_sdk.contracts.consumer_operations import LocalReadAttemptRef, LocalReadAttemptState
from echelon_forge_sdk.contracts.consumer_record_history import NeutralRecordHistoryReader, RecordHistoryRetirement
from echelon_forge_sdk.contracts.consumer_record_journal import (NEUTRAL_RECORD_JOURNAL_SERVICE,
    NEUTRAL_RECORD_BYTE_JOURNAL_SERVICE, RecordJournalSource, RecordCommitKind, RecordJournalCursor,
    RecordJournalRefusal, RecordJournalRefusalCode)
from echelon_forge_sdk.contracts.runtime_identity_projection import (
    DIGEST_PROFILE, SCHEMA_VERSION, RuntimeIdentityArtifactSelection, read_verified_runtime_identity,
)
probe = runpy.run_path(sys.argv[1])
verifier = probe['_helper']('_checkpoint_wheel_verifier', pathlib.Path(sys.argv[1]).resolve().parents[3] /
                           'tests/architecture/build_system/source_only_sdist_probe.py')
root, receipt, _ = verifier.verify_installed_product(pathlib.Path(sys.argv[2]), pathlib.Path(sys.argv[3]), sdk=True)
assert all(importlib.util.find_spec(name) is None for name in ('python', 'ef_py', 'gym_envs'))
selection = PinnedByteSelection(ContentPin('raw-file-sha256.v1', sys.argv[5]), int(sys.argv[6]))
evidence = read_checkpoint_metadata_file(pathlib.Path(sys.argv[4]), selection=selection)
assert evidence.selection == selection
text_selection = PinnedByteSelection(ContentPin('raw-file-sha256.v1', sys.argv[8]), int(sys.argv[9]))
text_evidence = read_checkpoint_text_state_file(pathlib.Path(sys.argv[7]), selection=text_selection)
assert text_evidence.selection == text_selection and text_evidence.state.text == "selected neutral record state Ω"
batch_selection = PinnedByteSelection(ContentPin('raw-file-sha256.v1', sys.argv[11]), int(sys.argv[12]))
batch = read_owned_float64_rows(pathlib.Path(sys.argv[10]).read_bytes(), selection=batch_selection)
assert batch.shape == (3, 2) and batch.validity == b"\\0\\0\\1\\1\\1\\1"
assert batch.row_values(0) == (None, None)
assert all(value is not None for value in batch.row_values(1))
selected = json.loads(sys.argv[14])
def identity(kind, pair):
    return read_verified_runtime_identity(pair[0].encode("utf-8"), selection=RuntimeIdentityArtifactSelection(
        kind, SCHEMA_VERSION, ContentPin(DIGEST_PROFILE, pair[1])))
source = identity("runtime_entity_ref", selected["source"])
journal = RoomStepJournalSelection(UUID(hex=selected["journal"]), source, selected["capacity"])
ref = DurableRoomStepRef(journal, SelectedRuntimeStep(
    source, identity("runtime_request_ref", selected["request"]), selected["before"]))
recovery = RoomStepRecoveryReader(pathlib.Path(sys.argv[13]), selection=journal)
try:
    outcome = recovery.recover(ref)
    assert outcome.phase is DurableRoomStepPhase.TERMINAL_DURABLE
    assert outcome.terminal_status.state is RoomStepRecordState.PUBLISHED
    assert outcome.terminal_result_ref.selection.pin.digest == selected["terminal_digest"]
finally:
    recovery.close()
read_selected = json.loads(sys.argv[16])
route = ConsumerServiceSelection(ConsumerCapabilityFamily(read_selected["family"]), read_selected["contract_ref"],
                                 read_selected["contract_version"])
journal_id = UUID(hex=read_selected["journal"])
read_ref = LocalReadAttemptRef(UUID(hex=read_selected["scope"]), route, read_selected["key"], journal_id)
metadata_reader = LocalReadAttemptRecoveryReader(pathlib.Path(sys.argv[15]), journal_id=journal_id, selection=route,
                                                 capacity=read_selected["capacity"])
try:
    metadata = metadata_reader.recover_read_metadata(read_ref)
    assert metadata.state is LocalReadAttemptState.READ_RETURNED and metadata.correlation == read_selected["correlation"]
    assert not hasattr(metadata, "reading") and not hasattr(metadata_reader, "prepare_read")
finally:
    metadata_reader.close()
history_selected = json.loads(sys.argv[18])
history_source = RecordJournalSource(
    NEUTRAL_RECORD_JOURNAL_SERVICE, UUID(hex=history_selected["generation"]), history_selected["agent_id"],
    history_selected["reset_index"], ContentPin(*history_selected["descriptor"]), ContentPin(*history_selected["artifact"]),
)
history_reader = NeutralRecordHistoryReader(pathlib.Path(sys.argv[17]), source=history_source)
try:
    history = history_reader.recover()
    assert history.retirement is RecordHistoryRetirement.RESET and history.snapshot.cursor.revision == 2
    assert tuple(commit.kind for commit in history.commits) == (RecordCommitKind.WRITE,) * 2
    assert history.commits[-1].text == "actual durable selected record Ω"
finally:
    history_reader.close()
resource_selected = json.loads(sys.argv[19])
def resource_pin(pair):
    return PinnedByteSelection(ContentPin("raw-file-sha256.v1", pair[0]), pair[1])
resource = PresentationResourceSelection(
    DeclarationKey(*resource_selected["key"]), resource_selected["owner"], resource_selected["media"],
    resource_selected["version"], resource_pin(resource_selected["descriptor"]), resource_pin(resource_selected["content"]))
resource_options = {"selection": resource, "max_descriptor_bytes": resource.descriptor.size_bytes,
                    "max_content_bytes": resource.content.size_bytes}
descriptor_path, body_path = pathlib.Path(sys.argv[20]), pathlib.Path(sys.argv[21])
resource_reading = read_selected_presentation_resource_files(descriptor_path, body_path, **resource_options)
assert resource_reading.selection == resource and resource_reading.data.splitlines() == [b"P3", b"1 1", b"255", b"0 128 0"]
assert resource_reading.declared_license == "CC0-1.0"
# Refuse replay of a substituted body even when the descriptor is unchanged.
tampered = body_path.with_name("substituted-presentation-body.bin")
tampered.write_bytes(resource_reading.data + b"x")
try:
    read_selected_presentation_resource_files(descriptor_path, tampered, **resource_options)
except ValueError:
    pass
else:
    raise AssertionError("substituted body accepted")
byte_selected = json.loads(sys.argv[22])
byte_source = RecordJournalSource(NEUTRAL_RECORD_BYTE_JOURNAL_SERVICE,
    UUID(hex=byte_selected["generation"]), byte_selected["agent_id"], byte_selected["reset_index"],
    ContentPin(*byte_selected["descriptor"]), ContentPin(*byte_selected["artifact"]), byte_selected["max_retained_bytes"])
byte_reader = NeutralRecordHistoryReader(pathlib.Path(sys.argv[23]), source=byte_source)
try:
    retained = byte_reader.recover()
    assert retained.retirement is RecordHistoryRetirement.RESET
    assert retained.snapshot.cursor.revision == 3 and 0 < retained.retained_body_bytes <= byte_source.max_retained_bytes
    assert tuple(c.revision for c in retained.commits) == (3,)
    from echelon_forge_sdk.contracts.consumer_record_history import RecordDeliveryCheckpointSelection
    delivery_key = RecordDeliveryCheckpointSelection(UUID(hex=byte_selected["checkpoint_subscription"]), RecordJournalCursor(byte_source, 2), 1, 4096)
    delivered = byte_reader.recover_delivery_checkpoint(delivery_key)
    assert delivered.retirement is RecordHistoryRetirement.RESET
    assert delivered.checkpoint.acknowledged_cursor.revision == 3 and delivered.checkpoint.receipt is not None
    page = retained.read_events(after=RecordJournalCursor(byte_source, 2), limit=1, max_bytes=4096)
    assert page.commits[0].text == byte_selected["tail_text"] and not page.has_more
    try:
        retained.read_events(after=RecordJournalCursor(byte_source, 0), limit=1, max_bytes=4096)
    except RecordJournalRefusal as error:
        assert error.code is RecordJournalRefusalCode.CURSOR_EXPIRED
    else:
        raise AssertionError("historical gap concealment")
finally:
    byte_reader.close()
from echelon_forge_sdk.contracts.consumer_evidence import InputLockEvidenceSelectionV2, RecordedTraceSelectionV2
from echelon_forge_sdk.contracts.consumer_evidence_files import read_input_lock_artifact_bytes, read_recorded_trace_artifact_bytes
bounded_selected = json.loads(sys.argv[24])
bounded_pair = InputLockEvidenceSelectionV2(
    bounded_selected["lock_source"], resource_pin(bounded_selected["projection"]), resource_pin(bounded_selected["native"]))
bounded_trace = RecordedTraceSelectionV2(
    bounded_selected["trace_source"], resource_pin(bounded_selected["manifest"]),
    bounded_selected["manifest_digest"], bounded_selected["branch_digest"])
artifact_dir = pathlib.Path(sys.argv[4]).parent
lock_bytes = read_input_lock_artifact_bytes(
    bounded_pair, projection_path=artifact_dir / "selected-input-lock-projection.json",
    native_input_lock_path=artifact_dir / "selected-input-lock-native.json",
    max_projection_bytes=bounded_pair.projection.size_bytes, max_native_bytes=bounded_pair.native_input_lock.size_bytes)
trace_file = artifact_dir / "selected-trace-manifest.json"
trace_options = dict(selection=bounded_trace, manifest_path=trace_file, max_manifest_bytes=bounded_trace.manifest.size_bytes)
trace_bytes = read_recorded_trace_artifact_bytes(**trace_options)
assert lock_bytes.selection == bounded_pair and trace_bytes.selection == bounded_trace
assert not hasattr(lock_bytes, "declared_status") and not hasattr(trace_bytes, "evidence_label")
trace_file.write_bytes(trace_bytes.manifest + b" ")
try:
    read_recorded_trace_artifact_bytes(**trace_options)
except ValueError:
    pass
else:
    raise AssertionError("changed evidence artifact accepted")
finally:
    trace_file.write_bytes(trace_bytes.manifest)
origins = {}
for name, module in sys.modules.items():
    if name.partition('.')[0] == 'echelon_forge_sdk':
        member = pathlib.Path(module.__file__).resolve(strict=True).relative_to(root).as_posix()
        assert member in receipt['exact_sdk_source_members']
        origins[name] = member
assert 'echelon_forge_sdk.contracts.consumer_checkpoint_artifacts' in origins
print(json.dumps({'actual_sdk_only_checkpoint_artifact_reopen': 'passed', 'actual_sdk_only_checkpoint_text_state_reopen': 'passed', 'actual_sdk_only_numeric_buffer_reopen': 'passed', 'actual_sdk_only_durable_operation_recovery': 'passed', 'actual_sdk_only_read_attempt_recovery': 'passed', 'actual_sdk_only_record_commit_history': 'passed', 'actual_sdk_only_presentation_resource_reopen': 'passed', 'actual_sdk_only_byte_record_history_reopen': 'passed', 'actual_sdk_only_experiment_evidence_reopen': 'passed', 'actual_sdk_only_record_delivery_checkpoint_reopen': 'passed', 'origins': origins}))
"""
    artifact = json.loads(subprocess.run(
        [str(sdk_client_python.absolute()), "-I", "-B", "-c", artifact_worker, str(script),
         str(sdk_wheel.resolve()), str(sdk_receipt.resolve()), str(directory / "selected-checkpoint-round8.json"),
         checkpoint_pin, str(checkpoint_size), str(directory / "selected-checkpoint-text-state-round9.json"),
         checkpoint_text_state_pin, str(checkpoint_text_state_size), str(directory / "selected-numeric-batch-round10.bin"),
         batch_buffer_pin, str(batch_buffer_size), str(directory / "selected-durable-steps-round10.sqlite"),
         json.dumps(durable_recovery_selection), str(directory / "round6/owner-attempts.db"),
         json.dumps(read_metadata_recovery_selection), str(directory / "selected-record-history-round10.sqlite"),
         json.dumps(record_history_selection), json.dumps(presentation_selection),
         str(directory / "selected-presentation-descriptor.json"),
         str(directory / "selected-presentation-body.bin"), json.dumps(byte_record_history_selection),
         str(directory / "selected-byte-record-history.sqlite"), json.dumps(bounded_experiment_evidence_selection)], cwd=directory, check=True, capture_output=True, text=True, timeout=90,
    ).stdout)
    tls_probe = _load_test_helper("_installed_tls_resource_probe", script)
    tls = tls_probe.exercise_tls()
    tls.update(tls_probe.exercise_scoped_tls())
    tls.update(tls_probe.exercise_input_lock_tls(bounded_experiment_evidence_selection, directory))
    tls.update(tls_probe.exercise_input_lock_tls(bounded_experiment_evidence_selection, directory, "input-lock-binary"))
    return {
        "actual_independent_sdk_only_input_lock_binary_transport": "passed",
        "input_lock_binary_pipe_evidence": input_lock_bulk_evidence,
        "actual_independent_sdk_only_input_lock_transport": "passed",
        "input_lock_pipe_evidence": input_lock_evidence,
        **tls, **artifact,
        "actual_independent_sdk_only_binary_process_adoption": "passed",
        "binary_pipe_evidence": binary,
        "actual_independent_sdk_only_process_adoption": "passed",
        "private_pipe_evidence": evidence,
    }


def run_probe(cmo_wheel: Path, cmo_receipt: Path, sdk_wheel: Path,
              sdk_receipt: Path, source_archive: Path, *, sdk_client_python: Path | None = None) -> dict:
    verifier = _load_test_helper(
        "_explicit_installed_wheel_verifier",
        _ROOT / "tests/architecture/build_system/source_only_sdist_probe.py",
    )
    cmo_root, cmo, cmo_owned = verifier.verify_installed_product(cmo_wheel, cmo_receipt, sdk=False)
    sdk_root, sdk, sdk_owned = verifier.verify_installed_product(sdk_wheel, sdk_receipt, sdk=True)
    if (cmo_root != sdk_root or cmo_owned & sdk_owned
            or cmo["revision"] != sdk["revision"]
            or cmo["source_archive_sha256"] != sdk["source_archive_sha256"]):
        raise ValueError("installed products do not form an exact disjoint source pair")
    selected_plan = _plan_bytes(source_archive, cmo["source_archive_sha256"])
    initial_path = tuple(sys.path)
    initial_modules = frozenset(sys.modules)
    fixtures = _load_test_helper(
        "_explicit_neutral_owner_fixture", Path(__file__).with_name("consumer_neutral_owner_fixtures.py"),
    )
    with TemporaryDirectory(prefix="ef-installed-owner-") as directory:
        plan = Path(directory) / "selected-plan.json"
        plan.write_bytes(selected_plan)
        result = exercise_owner_adoption(fixtures, plan)
        passive_fixtures = _load_test_helper(
            "_explicit_passive_owner_fixture", Path(__file__).with_name("consumer_passive_owner_fixtures.py"),
        )
        result.update(exercise_extended_owner_adoption(passive_fixtures, Path(directory)))
        result.update(exercise_round6_owner_adoption(passive_fixtures, Path(directory) / "round6"))
        result.update(exercise_round7_owner_adoption(fixtures, plan))
        result.update(exercise_round8_owner_adoption(fixtures, plan, Path(directory)))
        result.update(exercise_round9_owner_adoption(fixtures, plan, Path(directory)))
        result.update(exercise_round10_batch_adoption(fixtures, plan, Path(directory)))
        result.update(exercise_round10_agency_adoption(fixtures))
        result.update(exercise_round10_operation_adoption(fixtures, plan, Path(directory)))
        result.update(exercise_round10_record_history_adoption(fixtures, Path(directory)))
        result.update(exercise_byte_bounded_record_history_adoption(fixtures, Path(directory)))
        result.update(exercise_process_installation(
            Path(directory), cmo_wheel=cmo_wheel, cmo_receipt=cmo_receipt, sdk_wheel=sdk_wheel,
            sdk_receipt=sdk_receipt, sdk_client_python=sdk_client_python,
            checkpoint_pin=result["checkpoint_artifact_pin"], checkpoint_size=result["checkpoint_artifact_size"],
            checkpoint_text_state_pin=result["checkpoint_text_state_pin"],
            checkpoint_text_state_size=result["checkpoint_text_state_size"],
            batch_buffer_pin=result["batch_buffer_pin"], batch_buffer_size=result["batch_buffer_size"],
            durable_recovery_selection=result["durable_recovery_selection"],
            read_metadata_recovery_selection=result["read_metadata_recovery_selection"],
            record_history_selection=result["record_history_selection"],
            presentation_selection=result["presentation_selection"],
            byte_record_history_selection=result["byte_record_history_selection"],
            bounded_experiment_evidence_selection=result["bounded_experiment_evidence_selection"],
        ))
    if tuple(sys.path) != initial_path:
        raise AssertionError("installed consumer changed its isolated import path")
    origins = {}
    for name, module in sys.modules.items():
        top = name.partition(".")[0]
        if top in ("echelon_forge_sdk", "python", "ef_py"):
            location = Path(module.__file__).resolve(strict=True)
            if not location.is_relative_to(cmo_root):
                raise AssertionError(f"project module not installed from verified products: {name}")
            member = location.relative_to(cmo_root).as_posix()
            expected = sdk["exact_sdk_source_members"] if top == "echelon_forge_sdk" else (
                cmo["native_artifacts"] if top == "ef_py" else cmo["exact_installed_source_members"]
            )
            if member not in expected:
                raise AssertionError(f"project import outside exact receipt: {name} {member}")
            origins[name] = member
        elif name not in initial_modules and top not in sys.stdlib_module_names:
            raise AssertionError(f"unexpected third-party runtime dependency: {name}")
    assert all(name in origins for name in (
        "ef_py", "echelon_forge_sdk.client.transport", "python.simulation.consumer_host",
        "python.simulation.consumer_room", "python.simulation.consumer_record",
        "python.simulation.consumer_authoring", "python.simulation.consumer_resources",
        "python.experiment.consumer_evidence", "echelon_forge_sdk.contracts.consumer_operations",
        "python.experiment.consumer_history", "python.simulation.consumer_read_journal",
        "python.scenario.environment_substrate.consumer_environment", "echelon_forge_sdk.contracts.consumer_environment",
        "python.scenario.compiler.prebound",
        "python.simulation.consumer_publication", "echelon_forge_sdk.contracts.consumer_publication",
        "python.simulation.consumer_checkpoint", "echelon_forge_sdk.contracts.consumer_checkpoint",
        "python.simulation.native_identity_projection",
        "python.simulation.consumer_record_journal", "echelon_forge_sdk.contracts.consumer_record_journal",
        "python.simulation.consumer_scoped_tls",
    ))
    return {
        **result, "installed_embedded_owner_adoption": "passed",
        "revision": cmo["revision"], "cmo_wheel_sha256": cmo["wheel_sha256"],
        "sdk_wheel_sha256": sdk["wheel_sha256"], "source_archive_sha256": cmo["source_archive_sha256"],
        "selected_plan_sha256": hashlib.sha256(selected_plan).hexdigest(),
        "loaded_verified_modules": dict(sorted(origins.items())),
        "remote_or_cross_release_abi_qualified": False,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("cmo-wheel", "cmo-receipt", "sdk-wheel", "sdk-receipt", "source-archive", "receipt"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--sdk-client-python", type=Path)
    args = parser.parse_args()
    result = run_probe(args.cmo_wheel, args.cmo_receipt, args.sdk_wheel,
                       args.sdk_receipt, args.source_archive, sdk_client_python=args.sdk_client_python)
    # Native logs use the process stdout; never mix them into the JSON receipt.
    args.receipt.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
