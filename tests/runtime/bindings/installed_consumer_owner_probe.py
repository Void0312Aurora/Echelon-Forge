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
import sys
import tarfile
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


def run_probe(cmo_wheel: Path, cmo_receipt: Path, sdk_wheel: Path,
              sdk_receipt: Path, source_archive: Path) -> dict:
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
    args = parser.parse_args()
    result = run_probe(args.cmo_wheel, args.cmo_receipt, args.sdk_wheel,
                       args.sdk_receipt, args.source_archive)
    # Native logs use the process stdout; never mix them into the JSON receipt.
    args.receipt.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
